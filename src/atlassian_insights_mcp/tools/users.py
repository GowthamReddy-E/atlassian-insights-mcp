"""Identity and user lookup."""

from __future__ import annotations

from mcp.server.mcpserver import Context

from atlassian_insights_mcp import __version__
from atlassian_insights_mcp.tools._common import Registrar, app, gather_limited, jira_from


def register(t: Registrar) -> None:
    @t.read
    async def whoami(ctx: Context) -> dict:
        """Connection check: which products are configured, the deployment type, and the
        account this server acts as in each. Also shows read-only mode and allow-lists."""
        a = app(ctx)
        s = a.settings
        out: dict = {"server_version": __version__, "deployment": s.atlassian_deployment,
                     "read_only": s.atlassian_read_only,
                     "allowed_spaces": sorted(s.allowed_spaces) or None,
                     "allowed_projects": sorted(s.allowed_projects) or None}
        clients = [(name, c) for name, c in (("confluence", a.confluence), ("jira", a.jira)) if c]

        async def probe(name: str, client) -> dict:
            if name == "confluence":
                return await client.current_user()
            me = await client.myself()
            return {"name": me.get("displayName"), "account_id": me.get("accountId"),
                    "username": me.get("name"), "email": me.get("emailAddress")}

        results = await gather_limited([probe(n, c) for n, c in clients], return_exceptions=True)
        for (name, client), res in zip(clients, results, strict=True):
            entry = {"url": client.base_url}
            if isinstance(res, BaseException):
                entry["error"] = str(res)[:300]
            else:
                entry["user"] = res
            out[name] = entry
        return out

    if t.has("jira"):
        @t.read
        async def jira_search_users(ctx: Context, query: str, limit: int = 10) -> list:
            """Find Jira users by name or email (to get an account id / username)."""
            return await jira_from(ctx).search_users(query, limit)
