"""Confluence page comments."""

from __future__ import annotations

from mcp.server.mcpserver import Context

from atlassian_insights_mcp.formats.storage import markdown_to_storage
from atlassian_insights_mcp.formats.to_markdown import to_markdown
from atlassian_insights_mcp.tools._common import Registrar, check_space, confluence_from, truncate


def register(t: Registrar) -> None:
    @t.read
    async def confluence_list_comments(ctx: Context, page_id: str, limit: int = 25) -> list:
        """List a page's footer comments (Markdown bodies), oldest first."""
        comments = await confluence_from(ctx).list_comments(page_id, limit=limit)
        for c in comments:
            c["body"] = truncate(to_markdown(c.get("body")), 2000)
        return comments

    @t.write
    async def confluence_add_comment(ctx: Context, page_id: str, comment: str) -> dict:
        """Add a footer comment (Markdown) to a page."""
        client = confluence_from(ctx)
        page = await client.get_page(page_id, body=False)
        check_space(ctx, page.get("space_key"))
        return await client.add_comment(page_id, markdown_to_storage(comment))
