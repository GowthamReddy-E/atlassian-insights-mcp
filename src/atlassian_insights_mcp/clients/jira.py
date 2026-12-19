"""Jira client: REST v2 on both Cloud and Data Center.

v2 accepts wiki-markup text for descriptions and comments on both deployments, so one Markdown ->
wiki converter covers writes; reads use `renderedFields` (HTML) converted back to Markdown.
Differences handled here: search endpoint (Cloud `search/jql` with page tokens) and user
identity (Cloud `accountId`, Data Center `name`).
"""

from __future__ import annotations

import re
from typing import Any

from atlassian_insights_mcp.clients.base import AtlassianClient, AtlassianError
from atlassian_insights_mcp.config import Settings

ISSUE_KEY_RX = re.compile(r"^[A-Z][A-Z0-9_]*-\d+$")
PROJECT_KEY_RX = re.compile(r"^[A-Z][A-Z0-9_]*$")
API = "/rest/api/2"


def check_issue_key(key: str) -> str:
    key = key.strip().upper()
    if not ISSUE_KEY_RX.match(key):
        raise AtlassianError(f"'{key}' is not a Jira issue key (expected e.g. PROJ-123).")
    return key


def check_project_key(key: str) -> str:
    key = key.strip().upper()
    if not PROJECT_KEY_RX.match(key):
        raise AtlassianError(f"'{key}' is not a Jira project key (expected e.g. PROJ).")
    return key


class JiraClient(AtlassianClient):
    def __init__(self, settings: Settings) -> None:
        super().__init__("jira", settings)
        self._fields: dict[str, dict] | None = None  # lower-cased name and id -> field

    def browse_url(self, key: str) -> str:
        return f"{self.base_url}/browse/{key}"

    # ---- fields ------------------------------------------------------------------------------

    async def fields(self) -> dict[str, dict]:
        """All fields keyed by lower-cased id and name (cached for the server's lifetime)."""
        if self._fields is None:
            out: dict[str, dict] = {}
            for f in await self.get(f"{API}/field") or []:
                out[f["id"].lower()] = f
                out.setdefault(f["name"].lower(), f)
            self._fields = out
        return self._fields

    async def field_id(self, name_or_id: str) -> str:
        f = (await self.fields()).get(name_or_id.lower())
        if not f:
            raise AtlassianError(
                f"Unknown Jira field '{name_or_id}'. Use jira_get_create_fields to see the "
                "fields of a project and issue type."
            )
        return f["id"]

    async def field_names(self) -> dict[str, str]:
        """id -> display name, for turning customfield_10042 into 'Story Points'."""
        return {f["id"]: f["name"] for f in (await self.fields()).values()}

    # ---- users -------------------------------------------------------------------------------

    async def myself(self) -> dict:
        return await self.get(f"{API}/myself")

    async def search_users(self, query: str, limit: int = 10) -> list[dict]:
        if self.is_cloud:
            users = await self.get(f"{API}/user/search", query=query, maxResults=limit)
        else:
            users = await self.get(f"{API}/user/search", username=query, maxResults=limit)
        return [
            {"name": u.get("displayName"), "account_id": u.get("accountId"),
             "username": u.get("name"), "email": u.get("emailAddress"),
             "active": u.get("active")}
            for u in users or []
        ]

    def user_ref(self, ident: str) -> dict:
        """The JSON Jira expects for a user in fields like assignee."""
        return {"accountId": ident} if self.is_cloud else {"name": ident}

    async def resolve_user(self, who: str) -> dict | None:
        """'me', '' (unassign), an account id / username, or an email / display name to look up."""
        who = who.strip()
        if not who or who.lower() in ("none", "unassigned"):
            return None
        if who.lower() == "me":
            me = await self.myself()
            return self.user_ref(me.get("accountId") if self.is_cloud else me.get("name"))
        looks_like_id = (self.is_cloud and re.fullmatch(r"[0-9a-f:\-]{20,}", who)) or (
            not self.is_cloud and " " not in who and "@" not in who
        )
        if looks_like_id:
            return self.user_ref(who)
        matches = [u for u in await self.search_users(who, 5) if u.get("active") is not False]
        if len(matches) != 1:
            names = ", ".join(f"{u['name']} ({u['email'] or u['account_id'] or u['username']})"
                              for u in matches) or "none"
            raise AtlassianError(f"'{who}' matches {len(matches)} Jira users: {names}. "
                                 "Pass an exact email, username or account id.")
        u = matches[0]
        return self.user_ref(u["account_id"] if self.is_cloud else u["username"])

    # ---- issues ------------------------------------------------------------------------------

    async def get_issue(self, key: str, fields: str = "*all", rendered: bool = True) -> dict:
        return await self.get(f"{API}/issue/{check_issue_key(key)}", fields=fields,
                              expand="renderedFields" if rendered else None)

    async def search(self, jql: str, fields: list[str], limit: int = 25) -> dict:
        """Run JQL and return {issues, truncated}; at most `limit` issues."""
        limit = max(1, min(limit, 200))
        issues: list[dict] = []
        if self.is_cloud:
            token: str | None = None
            while len(issues) < limit:
                body: dict[str, Any] = {"jql": jql, "fields": fields,
                                        "maxResults": min(100, limit - len(issues))}
                if token:
                    body["nextPageToken"] = token
                data = await self.post(f"{API}/search/jql", json=body)
                issues += data.get("issues") or []
                token = data.get("nextPageToken")
                if not token or data.get("isLast", True):
                    break
            more = bool(token) and len(issues) >= limit
            return {"issues": issues[:limit], "truncated": more}
        data = await self.post(f"{API}/search", json={"jql": jql, "fields": fields,
                                                      "maxResults": limit})
        issues = data.get("issues") or []
        total = data.get("total", len(issues))
        return {"issues": issues, "total": total, "truncated": total > len(issues)}

    async def create_issue(self, fields: dict) -> dict:
        return await self.post(f"{API}/issue", json={"fields": fields})

    async def update_issue(self, key: str, fields: dict | None = None,
                           update: dict | None = None) -> None:
        body: dict[str, Any] = {}
        if fields:
            body["fields"] = fields
        if update:
            body["update"] = update
        await self.put(f"{API}/issue/{check_issue_key(key)}", json=body)

    async def add_comment(self, key: str, wiki: str) -> dict:
        return await self.post(f"{API}/issue/{check_issue_key(key)}/comment", json={"body": wiki})

    async def transitions(self, key: str) -> list[dict]:
        data = await self.get(f"{API}/issue/{check_issue_key(key)}/transitions",
                              expand="transitions.fields")
        return data.get("transitions") or []

    async def transition(self, key: str, transition_id: str, fields: dict | None = None,
                         comment_wiki: str = "") -> None:
        body: dict[str, Any] = {"transition": {"id": transition_id}}
        if fields:
            body["fields"] = fields
        if comment_wiki:
            body["update"] = {"comment": [{"add": {"body": comment_wiki}}]}
        await self.post(f"{API}/issue/{check_issue_key(key)}/transitions", json=body)

    async def assign(self, key: str, user: dict | None) -> None:
        body = user or ({"accountId": None} if self.is_cloud else {"name": None})
        await self.put(f"{API}/issue/{check_issue_key(key)}/assignee", json=body)

    async def link(self, link_type: str, inward: str, outward: str) -> None:
        await self.post(f"{API}/issueLink", json={
            "type": {"name": link_type},
            "inwardIssue": {"key": check_issue_key(inward)},
            "outwardIssue": {"key": check_issue_key(outward)},
        })

    async def link_types(self) -> list[dict]:
        return (await self.get(f"{API}/issueLinkType")).get("issueLinkTypes") or []

    async def add_remote_link(self, key: str, url: str, title: str) -> dict:
        return await self.post(f"{API}/issue/{check_issue_key(key)}/remotelink", json={
            "object": {"url": url, "title": title},
        })

    async def delete_issue(self, key: str, delete_subtasks: bool = False) -> None:
        await self.delete(f"{API}/issue/{check_issue_key(key)}",
                          deleteSubtasks=str(delete_subtasks).lower())

    # ---- projects / metadata -----------------------------------------------------------------

    async def list_projects(self, query: str = "", limit: int = 50) -> list[dict]:
        if self.is_cloud:
            data = await self.get(f"{API}/project/search", query=query or None,
                                  maxResults=min(limit, 100))
            projects = data.get("values") or []
        else:
            projects = await self.get(f"{API}/project") or []
            if query:
                q = query.lower()
                projects = [p for p in projects
                            if q in p["key"].lower() or q in p.get("name", "").lower()]
        return [{"key": p["key"], "name": p.get("name"),
                 "type": p.get("projectTypeKey")} for p in projects[:limit]]

    async def issue_types(self, project: str) -> list[dict]:
        data = await self.get(f"{API}/issue/createmeta/{check_project_key(project)}/issuetypes")
        return data.get("issueTypes") or data.get("values") or []

    async def create_fields(self, project: str, issue_type_id: str) -> list[dict]:
        data = await self.get(
            f"{API}/issue/createmeta/{check_project_key(project)}/issuetypes/{issue_type_id}",
            maxResults=200,
        )
        return data.get("fields") or data.get("values") or []
