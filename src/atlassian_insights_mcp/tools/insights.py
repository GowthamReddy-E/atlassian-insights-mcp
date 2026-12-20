"""One-call tools for the common jobs: write a doc, summarize a page, triage an issue, see my
work, turn a plan into tickets. Tools for an unconfigured product are not registered."""

from __future__ import annotations

import datetime as dt
import re
from typing import Any, Literal

from mcp.server.mcpserver import Context
from pydantic import BaseModel, Field

from atlassian_insights_mcp.clients.base import AtlassianError
from atlassian_insights_mcp.clients.jira import ISSUE_KEY_RX, check_issue_key, check_project_key
from atlassian_insights_mcp.formats.sections import outline
from atlassian_insights_mcp.formats.to_markdown import to_markdown
from atlassian_insights_mcp.tools._common import (
    Registrar,
    app,
    check_project,
    check_space,
    confluence_from,
    gather_limited,
    jira_from,
    project_or_default,
    space_or_default,
    truncate,
)
from atlassian_insights_mcp.tools._jira_shapes import (
    LIST_FIELDS,
    build_fields,
    full_issue,
    short_issue,
)
from atlassian_insights_mcp.tools.confluence_pages import (
    Format,
    resolve_page,
    resolve_parent,
    summary,
    to_storage,
)

MAX_BULK_ISSUES = 50
STALE_DAYS = 14
_KEY_IN_TEXT_RX = re.compile(r"\b[A-Z][A-Z0-9_]{1,9}-\d{1,7}\b")
_JIRA_MACRO_KEY_RX = re.compile(
    r'<ac:structured-macro[^>]*ac:name="jira".*?<ac:parameter ac:name="key">([^<]+)</ac:parameter>',
    re.S,
)

TEMPLATES: dict[str, str] = {
    "design_doc": """[TOC]

## Summary
One paragraph: what is being built and why.

## Background
Context and links to prior work.

## Goals
- Goal 1

## Non-goals
- Out of scope 1

## Design
How it works. Diagrams, APIs, data model.

## Alternatives considered
| Option | Pros | Cons |
|---|---|---|
| A | | |

## Risks and mitigations
> [!WARNING]
> Biggest risk and how we handle it.

## Rollout plan
1. Step 1

## Open questions
- Question 1
""",
    "rfc": """## Status
{status:Draft|yellow}

## Problem

## Proposal

## Impact
Who and what is affected.

## Alternatives

## Decision
To be filled in after review.
""",
    "runbook": """> [!INFO]
> Owner: team / on-call rotation. Last tested: YYYY-MM-DD.

## Symptoms
What alerts or user reports look like.

## Diagnosis
1. Check ...

## Mitigation
```bash
# commands
```

## Escalation
Who to page, and when.

## Related
- Dashboards, logs, past incidents
""",
    "release_notes": """## Highlights
- Feature 1

## Changes
| Issue | Summary | Type |
|---|---|---|
| PROJ-1 | | |

## Fixes
- Fix 1

## Upgrade notes
> [!WARNING]
> Breaking changes, migrations.
""",
    "meeting_notes": """**Date:** YYYY-MM-DD
**Attendees:** names

## Agenda
1. Topic

## Notes
- Point

## Decisions
- Decision

## Action items
| Owner | Action | Due | Jira |
|---|---|---|---|
| | | | |
""",
    "postmortem": """## Summary
{status:Resolved|green} What happened, impact, duration.

## Timeline (UTC)
| Time | Event |
|---|---|
| 00:00 | |

## Root cause

## Impact
Users, requests, revenue, SLAs.

## What went well

## What went wrong

## Action items
| Action | Owner | Jira |
|---|---|---|
| | | |
""",
}


class IssueSpec(BaseModel):
    """One issue for jira_create_issues_bulk."""

    summary: str
    description: str = Field("", description="Markdown")
    issue_type: str = "Task"
    priority: str = ""
    labels: list[str] | None = None
    assignee: str = ""
    extra_fields: dict[str, Any] | None = None
    blocked_by: list[int] | None = Field(
        None, description="0-based indexes of earlier issues in this list that block this one")


def _days_since(iso: str | None) -> int | None:
    """Whole days since a Jira timestamp such as 2026-12-20T08:29:42.842+0530 (keeps the
    offset: Jira sends times in the site's timezone)."""
    if not iso:
        return None
    text = iso.strip().replace("Z", "+00:00")
    text = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", text)  # +0530 -> +05:30
    try:
        when = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.UTC)
    return max(0, (dt.datetime.now(dt.UTC) - when).days)


# Attributes Confluence adds when it saves a page; they must not count as a content change.
_SAVE_ATTRS_RX = re.compile(
    r'\s(?:ac:schema-version|ac:macro-id|ac:local-id|local-id|ri:version-at-save|data-[\w-]+)'
    r'="[^"]*"'
)


def _norm_storage(s: str) -> str:
    s = _SAVE_ATTRS_RX.sub("", s or "")
    s = re.sub(r">\s+<", "><", s)
    return re.sub(r"\s+", " ", s).strip()


def same_content(existing: str, new: str) -> bool:
    """True if writing `new` would not change the page (ignoring Confluence's save-time
    attributes and whitespace; falls back to comparing the Markdown rendering)."""
    if _norm_storage(existing) == _norm_storage(new):
        return True
    return to_markdown(existing).strip() == to_markdown(new).strip()


def register(t: Registrar) -> None:
    if t.has("confluence"):
        _register_confluence(t)
    if t.has("jira"):
        _register_jira(t)


def _register_confluence(t: Registrar) -> None:
    @t.read
    async def confluence_get_template(
        ctx: Context,
        name: Literal["design_doc", "rfc", "runbook", "release_notes", "meeting_notes",
                      "postmortem"],
    ) -> str:
        """Get a Markdown skeleton for a common page type, to fill in and pass to
        confluence_write_doc."""
        return TEMPLATES[name]

    @t.idempotent
    async def confluence_write_doc(ctx: Context, title: str, content: str, space: str = "",
                                   parent_title: str = "", parent_id: str = "",
                                   labels: list[str] | None = None,
                                   version_message: str = "",
                                   format: Format = "markdown") -> dict:
        """Create or update a page by title, in one call: creates it (under the parent, if
        given) when missing, writes a new version when the content differs, and does nothing
        when it is already identical. Safe to repeat. `content` is Markdown (GFM tables, fenced
        code, `> [!NOTE]`/`[!WARNING]` panels, `[TOC]`, `[[Page]]` links, `{status:X|green}`).
        For a skeleton see confluence_get_template. This replaces the whole body of an existing
        page; use confluence_update_section to change one part."""
        client = confluence_from(ctx)
        space = space_or_default(ctx, space)
        check_space(ctx, space)
        storage = to_storage(content, format)
        page = await client.find_page(space, title.strip())
        if page is None:
            parent = await resolve_parent(ctx, client, space, parent_id, parent_title)
            page = await client.create_page(space, title.strip(), storage, parent)
            action = "created"
        elif same_content(page.get("body") or "", storage):
            action = "unchanged"
        else:
            page = await client.update_page(page, storage=storage, message=version_message)
            action = "updated"
        if labels:
            await client.add_labels(page["id"], [lbl.strip().lower() for lbl in labels])
        return {"action": action, **summary(page)}

    @t.read
    async def confluence_summarize_page(ctx: Context, page_id: str = "", space: str = "",
                                        title: str = "", max_chars: int = 6000) -> dict:
        """Everything about a page in one call: metadata, outline, labels, child pages, recent
        comments, Jira issues it mentions (with their current status, when Jira is configured)
        and the start of the body as Markdown."""
        client = confluence_from(ctx)
        page = await resolve_page(ctx, page_id, space, title)
        labels, children, comments = await gather_limited([
            client.get_labels(page["id"]),
            client.list_children(page["id"], limit=25),
            client.list_comments(page["id"], limit=50),
        ])
        body = page.get("body") or ""
        markdown = to_markdown(body)
        keys = list(dict.fromkeys(_JIRA_MACRO_KEY_RX.findall(body) +
                                  _KEY_IN_TEXT_RX.findall(markdown)))
        keys = [k.strip() for k in keys if ISSUE_KEY_RX.match(k.strip())][:20]
        issues: list[dict] | list[str] = keys
        jira = app(ctx).jira
        if keys and jira is not None:
            try:
                found = await jira.search(f"key in ({','.join(keys)})",
                                          ["summary", "status", "assignee"], limit=len(keys))
                issues = [short_issue(i) for i in found["issues"]]
            except AtlassianError:  # e.g. a mentioned key that does not exist: keep the keys
                issues = keys
        return {
            **summary(page),
            "updated": page.get("updated"), "updated_by": page.get("updated_by"),
            "words": len(markdown.split()),
            "outline": [("  " * (h["level"] - 1)) + h["heading"] for h in outline(body)],
            "labels": labels,
            "children": children,
            "comment_count": len(comments),
            "recent_comments": [truncate(to_markdown(c.get("body")), 400)
                                for c in comments[-3:]],
            "jira_issues": issues,
            "body": truncate(markdown, max(1000, max_chars)),
        }


def _register_jira(t: Registrar) -> None:
    @t.read
    async def jira_triage_issue(ctx: Context, key: str) -> dict:
        """Triage an issue in one call: the full issue plus derived signals - open blockers,
        open subtasks, age, days since last update, overdue / stale / unassigned / missing
        description flags, and linked web pages (e.g. Confluence)."""
        client = jira_from(ctx)
        key = check_issue_key(key)
        issue, names, remote = await gather_limited([
            client.get_issue(key), client.field_names(),
            client.get(f"/rest/api/2/issue/{key}/remotelink"),
        ], return_exceptions=True)
        if isinstance(issue, BaseException):
            raise issue
        names = names if isinstance(names, dict) else {}
        out = full_issue(issue, client, names, max_comments=5)
        f = issue.get("fields") or {}
        done = (out.get("category") == "done")
        blockers = [lnk for lnk in out.get("links") or []
                    if "blocked by" in (lnk.get("relation") or "").lower()]
        open_blockers = [b for b in blockers if (b.get("status") or "").lower()
                         not in ("done", "closed", "resolved")]
        open_subtasks = [s for s in out.get("subtasks") or []
                         if (s.get("status") or "").lower() not in ("done", "closed", "resolved")]
        idle = _days_since(f.get("updated"))
        flags = []
        if not done:
            if open_blockers:
                flags.append(f"blocked by {', '.join(b['key'] for b in open_blockers)}")
            if not f.get("assignee"):
                flags.append("unassigned")
            if not out.get("description"):
                flags.append("no description")
            if f.get("duedate") and f["duedate"] < dt.date.today().isoformat():
                flags.append(f"overdue (due {f['duedate']})")
            if idle is not None and idle >= STALE_DAYS:
                flags.append(f"stale: no update for {idle} days")
        out["triage"] = {
            "flags": flags or ["none"],
            "age_days": _days_since(f.get("created")),
            "days_since_update": idle,
            "open_blockers": open_blockers or None,
            "open_subtasks": len(open_subtasks) if out.get("subtasks") else None,
        }
        if isinstance(remote, list):
            out["web_links"] = [
                {"title": (r.get("object") or {}).get("title"),
                 "url": (r.get("object") or {}).get("url")} for r in remote
            ] or None
        return out

    @t.read
    async def jira_my_work(ctx: Context, project: str = "", limit: int = 30) -> dict:
        """What needs my attention: open issues assigned to me (grouped by status), open issues
        I reported that others own, and watched issues updated in the last 7 days. Optionally
        limited to one project."""
        client = jira_from(ctx)
        scope = f"project = {check_project_key(project)} AND " if project else ""
        open_ = "statusCategory != Done"
        queries = {
            "assigned": f"{scope}assignee = currentUser() AND {open_} "
                        "ORDER BY priority DESC, updated DESC",
            "reported": f"{scope}reporter = currentUser() AND {open_} AND "
                        "(assignee is EMPTY OR assignee != currentUser()) ORDER BY updated DESC",
            "watching": f"{scope}watcher = currentUser() AND updated >= -7d AND "
                        "assignee != currentUser() ORDER BY updated DESC",
        }
        results = await gather_limited(
            [client.search(q, LIST_FIELDS, limit=limit) for q in queries.values()],
            return_exceptions=True,
        )
        out: dict[str, Any] = {}
        for name, res in zip(queries, results, strict=True):
            if isinstance(res, BaseException):
                out[name] = {"error": str(res)[:200]}
                continue
            rows = [short_issue(i) for i in res["issues"]]
            if name == "assigned":
                grouped: dict[str, list] = {}
                for r in rows:
                    grouped.setdefault(r.get("status") or "?", []).append(
                        {k: v for k, v in r.items() if k not in ("status", "assignee")})
                out[name] = {"count": len(rows), "truncated": res.get("truncated"),
                             "by_status": grouped}
            else:
                out[name] = {"count": len(rows), "truncated": res.get("truncated"),
                             "issues": rows}
        return out

    @t.write
    async def jira_create_issues_bulk(ctx: Context, issues: list[IssueSpec], project: str = "",
                                      epic: str = "", epic_summary: str = "",
                                      epic_description: str = "") -> dict:
        """Create up to 50 issues in one call, e.g. from a plan. Put them under an existing
        `epic` (key), or create a new epic first with `epic_summary`. Each issue may list
        `blocked_by` indexes of earlier issues in the list; those links are created too.
        Failures are reported per issue; the others are still created."""
        client = jira_from(ctx)
        project = check_project_key(project_or_default(ctx, project))
        check_project(ctx, project)
        if not issues:
            raise AtlassianError("Pass at least one issue.")
        if len(issues) > MAX_BULK_ISSUES:
            raise AtlassianError(f"At most {MAX_BULK_ISSUES} issues per call.")
        for i, spec in enumerate(issues):
            for b in spec.blocked_by or []:
                if not 0 <= b < len(issues) or b == i:
                    raise AtlassianError(f"issues[{i}].blocked_by has invalid index {b}.")
        out: dict[str, Any] = {}
        parent = check_issue_key(epic) if epic else ""
        if epic_summary and not parent:
            fields = await build_fields(client, project=project, issue_type="Epic",
                                        summary=epic_summary,
                                        description=epic_description or None)
            created = await client.create_issue(fields)
            parent = created["key"]
            out["epic"] = {"key": parent, "url": client.browse_url(parent), "created": True}
        elif parent:
            out["epic"] = {"key": parent}

        async def create(spec: IssueSpec) -> str:
            fields = await build_fields(
                client, project=project, issue_type=spec.issue_type, summary=spec.summary,
                description=spec.description or None, priority=spec.priority or None,
                labels=spec.labels, assignee=spec.assignee or None, parent=parent or None,
                extra_fields=spec.extra_fields,
            )
            return (await client.create_issue(fields))["key"]

        results = await gather_limited([create(s) for s in issues], limit=4,
                                       return_exceptions=True)
        rows: list[dict] = []
        for spec, res in zip(issues, results, strict=True):
            if isinstance(res, BaseException):
                rows.append({"summary": spec.summary, "error": str(res)[:300]})
            else:
                rows.append({"key": res, "summary": spec.summary, "url": client.browse_url(res)})
        links = []
        for i, spec in enumerate(issues):
            for b in spec.blocked_by or []:
                blocker, blocked = rows[b].get("key"), rows[i].get("key")
                if not blocker or not blocked:
                    continue
                try:
                    await client.link("Blocks", inward=blocker, outward=blocked)
                    links.append(f"{blocker} blocks {blocked}")
                except AtlassianError as e:
                    links.append(f"{blocker} blocks {blocked}: failed ({str(e)[:120]})")
        out["issues"] = rows
        out["created"] = sum(1 for r in rows if "key" in r)
        out["failed"] = sum(1 for r in rows if "error" in r)
        out["links"] = links or None
        return out
