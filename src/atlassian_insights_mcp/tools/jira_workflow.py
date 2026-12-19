"""Jira workflow: transitions by status name, assignment, issue links, Confluence links."""

from __future__ import annotations

from mcp.server.mcpserver import Context

from atlassian_insights_mcp.clients.base import AtlassianError
from atlassian_insights_mcp.clients.jira import check_issue_key
from atlassian_insights_mcp.formats.wiki import markdown_to_wiki
from atlassian_insights_mcp.tools._common import Registrar, check_project, jira_from


def _norm(s: str) -> str:
    return " ".join(s.lower().split())


def pick_transition(transitions: list[dict], status: str) -> dict:
    """Match by target status name, then transition name; exact before prefix."""
    want = _norm(status)
    for key in (lambda t: _norm((t.get("to") or {}).get("name", "")),
                lambda t: _norm(t.get("name", ""))):
        exact = [t for t in transitions if key(t) == want]
        if exact:
            return exact[0]
    prefix = [t for t in transitions if _norm((t.get("to") or {}).get("name", "")).startswith(want)
              or _norm(t.get("name", "")).startswith(want)]
    if len(prefix) == 1:
        return prefix[0]
    options = [f"{t.get('name')} -> {(t.get('to') or {}).get('name')}" for t in transitions]
    raise AtlassianError(f"No transition to '{status}'. Available from the current status: "
                         f"{options or 'none'}")


def register(t: Registrar) -> None:
    @t.read
    async def jira_list_transitions(ctx: Context, key: str) -> list:
        """List the workflow transitions available for an issue right now, with their target
        status and any fields the transition asks for."""
        out = []
        for tr in await jira_from(ctx).transitions(key):
            fields = tr.get("fields") or {}
            out.append({
                "id": tr.get("id"), "name": tr.get("name"),
                "to": (tr.get("to") or {}).get("name"),
                "required_fields": [f.get("name") or fid for fid, f in fields.items()
                                    if f.get("required")] or None,
            })
        return out

    @t.write
    async def jira_transition_issue(ctx: Context, key: str, status: str, comment: str = "",
                                    resolution: str = "") -> dict:
        """Move an issue to another status by name (e.g. 'In Progress', 'In Review', 'Done'),
        optionally with a comment (Markdown) and a resolution (e.g. 'Fixed', "Won't Do")."""
        client = jira_from(ctx)
        key = check_issue_key(key)
        check_project(ctx, key)
        tr = pick_transition(await client.transitions(key), status)
        fields = {"resolution": {"name": resolution}} if resolution else None
        await client.transition(key, str(tr["id"]), fields=fields,
                                comment_wiki=markdown_to_wiki(comment) if comment else "")
        return {"key": key, "transition": tr.get("name"),
                "status": (tr.get("to") or {}).get("name"), "url": client.browse_url(key)}

    @t.write
    async def jira_assign_issue(ctx: Context, key: str, assignee: str) -> dict:
        """Assign an issue: 'me', an email, a display name, an account id (Cloud) or username
        (Data Center). Pass '' or 'unassigned' to unassign."""
        client = jira_from(ctx)
        key = check_issue_key(key)
        check_project(ctx, key)
        user = await client.resolve_user(assignee)
        await client.assign(key, user)
        return {"key": key, "assignee": next(iter(user.values())) if user else None}

    @t.read
    async def jira_list_link_types(ctx: Context) -> list:
        """List issue link types (name, inward and outward wording), e.g. Blocks:
        'is blocked by' / 'blocks'."""
        return [{"name": lt.get("name"), "inward": lt.get("inward"),
                 "outward": lt.get("outward")} for lt in await jira_from(ctx).link_types()]

    @t.write
    async def jira_link_issues(ctx: Context, from_key: str, to_key: str,
                               link_type: str = "Relates") -> dict:
        """Link two issues, read as '<from_key> <outward wording> <to_key>': with 'Blocks',
        from_key blocks to_key. See jira_list_link_types for the names."""
        client = jira_from(ctx)
        check_project(ctx, from_key)
        # Jira shows "<inwardIssue> <outward wording> <outwardIssue>" (e.g. A blocks B).
        await client.link(link_type, inward=from_key, outward=to_key)
        return {"linked": True, "from": from_key.upper(), "to": to_key.upper(),
                "type": link_type}

    @t.write
    async def jira_link_to_confluence(ctx: Context, key: str, page_url: str,
                                      title: str = "") -> dict:
        """Attach a Confluence page (or any URL) to an issue as a web link."""
        client = jira_from(ctx)
        key = check_issue_key(key)
        check_project(ctx, key)
        if not page_url.startswith(("https://", "http://")):
            raise AtlassianError("page_url must be an http(s) URL.")
        await client.add_remote_link(key, page_url, title or page_url)
        return {"key": key, "linked": page_url}
