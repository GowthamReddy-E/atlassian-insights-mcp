"""Jira search (JQL)."""

from __future__ import annotations

from mcp.server.mcpserver import Context

from atlassian_insights_mcp.tools._common import Registrar, jira_from
from atlassian_insights_mcp.tools._jira_shapes import LIST_FIELDS, short_issue


def register(t: Registrar) -> None:
    @t.read
    async def jira_search(ctx: Context, jql: str, limit: int = 25) -> dict:
        """Search issues with JQL, e.g. 'project = PLAT AND status != Done ORDER BY updated
        DESC' or 'assignee = currentUser() AND sprint in openSprints()'. Returns compact rows
        (key, summary, type, status, priority, assignee, updated, due, labels, parent)."""
        result = await jira_from(ctx).search(jql, LIST_FIELDS, limit=limit)
        return {"jql": jql, **result,
                "issues": [short_issue(i) for i in result["issues"]]}
