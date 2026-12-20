"""Confluence search (CQL)."""

from __future__ import annotations

from mcp.server.mcpserver import Context

from atlassian_insights_mcp.clients.base import AtlassianError
from atlassian_insights_mcp.config import space_key
from atlassian_insights_mcp.tools._common import Registrar, confluence_from


def cql_quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def register(t: Registrar) -> None:
    @t.read
    async def confluence_search(ctx: Context, query: str = "", space: str = "",
                                cql: str = "", content_type: str = "page",
                                limit: int = 25) -> dict:
        """Search Confluence. Plain `query` text searches titles and bodies; narrow with
        `space` (key) and `content_type` (page, blogpost, comment, attachment, or "" for all).
        Or pass raw `cql`, e.g. 'label = "runbook" and lastmodified > now("-30d")'.
        Returns id, title, space, excerpt and url per hit."""
        if not cql:
            parts = []
            if query:
                parts.append(f"(title ~ {cql_quote(query)} OR text ~ {cql_quote(query)})")
            if space:
                parts.append(f"space = {cql_quote(space_key(space))}")
            if content_type:
                parts.append(f"type = {cql_quote(content_type)}")
            if not parts:
                raise AtlassianError("Pass query, space or cql.")
            cql = " AND ".join(parts) + " ORDER BY lastmodified DESC"
        result = await confluence_from(ctx).search(cql, limit=limit)
        return {"cql": cql, **result}
