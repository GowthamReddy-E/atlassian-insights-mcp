"""Confluence pages: read, create, update (whole page, append, one section), labels, delete."""

from __future__ import annotations

from typing import Literal

from mcp.server.mcpserver import Context

from atlassian_insights_mcp.clients.base import AtlassianError
from atlassian_insights_mcp.clients.confluence import ConfluenceClient
from atlassian_insights_mcp.formats.sections import edit_section, outline, section_storage
from atlassian_insights_mcp.formats.storage import markdown_to_storage
from atlassian_insights_mcp.formats.to_markdown import to_markdown
from atlassian_insights_mcp.tools._common import (
    MAX_TEXT_CHARS,
    Registrar,
    check_space,
    confluence_from,
    space_or_default,
    truncate,
)

Format = Literal["markdown", "storage"]

def to_storage(content: str, fmt: Format) -> str:
    return content if fmt == "storage" else markdown_to_storage(content)


def page_view(page: dict, *, fmt: Format = "markdown", max_chars: int = MAX_TEXT_CHARS,
              section: str = "") -> dict:
    body = page.get("body") or ""
    if section:
        part = section_storage(body, section)
        if part is None:
            raise AtlassianError(
                f"No section '{section}' on page {page['id']}. Headings: "
                f"{[h['heading'] for h in outline(body)]}"
            )
        body = part
    text = body if fmt == "storage" else to_markdown(body)
    view = {k: page.get(k) for k in ("id", "title", "space_key", "version", "url", "updated",
                                     "updated_by", "parent_id")}
    view["outline"] = None if section else [
        ("  " * (h["level"] - 1)) + h["heading"] for h in outline(page.get("body") or "")
    ] or None
    view["body"] = truncate(text, max(1000, max_chars))
    return view


def summary(page: dict) -> dict:
    return {k: page.get(k) for k in ("id", "title", "space_key", "version", "url")}


async def resolve_page(ctx: Context, page_id: str = "", space: str = "",
                       title: str = "") -> dict:
    client = confluence_from(ctx)
    if page_id:
        return await client.get_page(page_id.strip())
    if title:
        page = await client.find_page(space_or_default(ctx, space), title.strip())
        if page is None:
            raise AtlassianError(f"No page titled '{title}' in space "
                                 f"{space_or_default(ctx, space)}.")
        return page
    raise AtlassianError("Pass page_id, or space + title.")


async def resolve_parent(ctx: Context, client: ConfluenceClient, space: str, parent_id: str,
                         parent_title: str) -> str | None:
    if parent_id:
        return parent_id.strip()
    if parent_title:
        parent = await client.find_page(space, parent_title.strip())
        if parent is None:
            raise AtlassianError(f"Parent page '{parent_title}' not found in space {space}.")
        return parent["id"]
    return None


async def write_new_version(ctx: Context, page: dict, storage: str, *, title: str = "",
                            message: str = "") -> dict:
    check_space(ctx, page.get("space_key"))
    updated = await confluence_from(ctx).update_page(page, storage=storage, title=title or None,
                                                     message=message)
    return summary(updated)


def register(t: Registrar) -> None:
    @t.read
    async def confluence_get_page(ctx: Context, page_id: str = "", space: str = "",
                                  title: str = "", section: str = "",
                                  format: Format = "markdown",
                                  max_chars: int = MAX_TEXT_CHARS) -> dict:
        """Read a Confluence page by id, or by space key + exact title. Returns metadata, the
        heading outline and the body as Markdown (format='storage' for raw XHTML).
        Pass `section` (a heading) to read only that section of a long page."""
        page = await resolve_page(ctx, page_id, space, title)
        return page_view(page, fmt=format, max_chars=max_chars, section=section)

    @t.read
    async def confluence_list_spaces(ctx: Context, query: str = "", limit: int = 50) -> list:
        """List Confluence spaces (key, name, type), optionally filtered by key/name text."""
        return await confluence_from(ctx).list_spaces(limit=limit, query=query)

    @t.read
    async def confluence_list_child_pages(ctx: Context, page_id: str, limit: int = 50) -> list:
        """List the direct child pages (id, title) of a page."""
        return await confluence_from(ctx).list_children(page_id, limit=limit)

    @t.write
    async def confluence_create_page(ctx: Context, title: str, content: str, space: str = "",
                                     parent_id: str = "", parent_title: str = "",
                                     labels: list[str] | None = None,
                                     format: Format = "markdown") -> dict:
        """Create a new Confluence page from Markdown (or storage XHTML with format='storage').
        Place it under a parent by parent_id or parent_title. Fails if a page with the same
        title already exists in the space; use confluence_write_doc to create-or-update.
        Markdown supports GFM tables, fenced code, `> [!NOTE]` / `[!TIP]` / `[!WARNING]`
        panels, a `[TOC]` line, `[[Page Title]]` links and `{status:Done|green}` lozenges."""
        client = confluence_from(ctx)
        space = space_or_default(ctx, space)
        check_space(ctx, space)
        if await client.find_page(space, title.strip()):
            raise AtlassianError(f"A page titled '{title}' already exists in {space}. Use "
                                 "confluence_update_page or confluence_write_doc.")
        parent = await resolve_parent(ctx, client, space, parent_id, parent_title)
        page = await client.create_page(space, title.strip(), to_storage(content, format),
                                        parent)
        if labels:
            await client.add_labels(page["id"], labels)
        return {"created": True, **summary(page)}

    @t.write
    async def confluence_update_page(ctx: Context, page_id: str, content: str,
                                     title: str = "", version_message: str = "",
                                     expected_version: int | None = None,
                                     format: Format = "markdown") -> dict:
        """Replace the whole body of a page (and optionally its title). Pass expected_version
        (from confluence_get_page) to refuse the update if someone edited the page since.
        Prefer confluence_update_section or confluence_append_to_page for partial edits:
        they keep everything else on the page untouched."""
        page = await confluence_from(ctx).get_page(page_id)
        if expected_version is not None and page["version"] != expected_version:
            raise AtlassianError(f"Page {page_id} is at version {page['version']}, not "
                                 f"{expected_version}: it changed since you read it. Re-read it.")
        return await write_new_version(ctx, page, to_storage(content, format), title=title,
                                       message=version_message)

    @t.write
    async def confluence_append_to_page(ctx: Context, page_id: str, content: str,
                                        position: Literal["end", "start"] = "end",
                                        version_message: str = "",
                                        format: Format = "markdown") -> dict:
        """Add content at the end (or start) of a page without changing the rest."""
        page = await confluence_from(ctx).get_page(page_id)
        new = to_storage(content, format)
        body = page.get("body") or ""
        storage = body + new if position == "end" else new + body
        return await write_new_version(ctx, page, storage, message=version_message)

    @t.write
    async def confluence_update_section(ctx: Context, page_id: str, heading: str,
                                        content: str,
                                        mode: Literal["replace", "append", "prepend",
                                                      "delete"] = "replace",
                                        create_if_missing: bool = True, heading_level: int = 2,
                                        version_message: str = "",
                                        format: Format = "markdown") -> dict:
        """Edit one section of a page, identified by its heading text: replace its content
        (the heading stays), append/prepend to it, or delete it. Everything outside the section
        is kept byte-for-byte. If the heading does not exist and create_if_missing is true, a
        new section (heading of `heading_level`) is added at the end of the page."""
        page = await confluence_from(ctx).get_page(page_id)
        body = page.get("body") or ""
        new = to_storage(content, format) if mode != "delete" else ""
        try:
            storage = edit_section(body, heading, new, mode)
            created = False
        except KeyError:
            if not create_if_missing or mode == "delete":
                raise AtlassianError(
                    f"No section '{heading}' on page {page_id}. Headings: "
                    f"{[h['heading'] for h in outline(body)]}"
                ) from None
            level = min(max(heading_level, 1), 6)
            storage = body + markdown_to_storage("#" * level + " " + heading) + new
            created = True
        result = await write_new_version(ctx, page, storage, message=version_message)
        return {"section": heading, "mode": "created" if created else mode, **result}

    @t.write
    async def confluence_add_labels(ctx: Context, page_id: str, labels: list[str]) -> dict:
        """Add labels to a page (lower-case, no spaces). Returns all labels on the page."""
        client = confluence_from(ctx)
        page = await client.get_page(page_id, body=False)
        check_space(ctx, page.get("space_key"))
        bad = [lbl for lbl in labels if " " in lbl.strip()]
        if bad:
            raise AtlassianError(f"Confluence labels cannot contain spaces: {bad}")
        names = await client.add_labels(page_id, [lbl.strip().lower() for lbl in labels])
        return {"page_id": page_id, "labels": names}

    @t.destructive
    async def confluence_delete_page(ctx: Context, page_id: str) -> dict:
        """Delete a page (it moves to the space trash, where a space admin can restore it).
        Child pages move up to the parent. Confirm with the user first."""
        client = confluence_from(ctx)
        page = await client.get_page(page_id, body=False)
        check_space(ctx, page.get("space_key"))
        await client.delete_page(page_id)
        return {"deleted": True, "id": page_id, "title": page.get("title"),
                "space_key": page.get("space_key")}
