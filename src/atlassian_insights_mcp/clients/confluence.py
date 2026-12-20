"""Confluence client: REST v2 on Cloud (v1 where v2 has no equivalent), REST v1 on Data Center.

Every method returns the same normalized shapes on both deployments, so tools never branch:
page = {id, title, space_key, parent_id, version, status, body (storage XHTML), url, updated}.
"""

from __future__ import annotations

from typing import Any

from atlassian_insights_mcp.clients.base import AtlassianClient, AtlassianError
from atlassian_insights_mcp.config import Settings, space_key

# Confluence Cloud rejects page bodies over roughly 5 MB; stay well below so the model gets a clear
# message instead of a 413 / 500, and huge generated pages don't happen by accident.
MAX_PAGE_STORAGE_CHARS = 1_000_000


def check_storage_size(storage: str) -> None:
    if len(storage) > MAX_PAGE_STORAGE_CHARS:
        raise AtlassianError(
            f"Page body is {len(storage):,} characters; the limit is {MAX_PAGE_STORAGE_CHARS:,}. "
            "Split it into child pages."
        )


class ConfluenceClient(AtlassianClient):
    def __init__(self, settings: Settings) -> None:
        super().__init__("confluence", settings)
        self._space_ids: dict[str, str] = {}  # Cloud: key -> id
        self._space_keys: dict[str, str] = {}  # Cloud: id -> key

    def web_url(self, webui: str | None) -> str | None:
        return f"{self.base_url}{webui}" if webui else None

    # ---- spaces ------------------------------------------------------------------------------

    async def space_id(self, key: str) -> str:
        """Cloud only: v2 endpoints take a numeric space id."""
        key = space_key(key)
        if key not in self._space_ids:
            data = await self.get("/api/v2/spaces", keys=key, limit=1)
            results = data.get("results") or []
            if not results:
                raise AtlassianError(f"Confluence space '{key}' not found (or not visible).")
            self._remember_space(results[0])
        return self._space_ids[key]

    async def space_key(self, space_id: str) -> str:
        if space_id not in self._space_keys:
            self._remember_space(await self.get(f"/api/v2/spaces/{space_id}"))
        return self._space_keys[space_id]

    def _remember_space(self, s: dict) -> None:
        self._space_ids[space_key(s["key"])] = str(s["id"])
        self._space_keys[str(s["id"])] = s["key"]

    async def list_spaces(self, limit: int = 50, query: str = "") -> list[dict]:
        if self.is_cloud:
            data = await self.get("/api/v2/spaces", limit=min(limit, 250), status="current")
            spaces = [
                {"key": s["key"], "name": s.get("name"), "type": s.get("type"),
                 "url": self.web_url((s.get("_links") or {}).get("webui"))}
                for s in data.get("results") or []
            ]
            for s in data.get("results") or []:
                self._remember_space(s)
        else:
            data = await self.get("/rest/api/space", limit=min(limit, 500))
            spaces = [
                {"key": s["key"], "name": s.get("name"), "type": s.get("type"),
                 "url": self.web_url((s.get("_links") or {}).get("webui"))}
                for s in data.get("results") or []
            ]
        if query:
            q = query.lower()
            spaces = [s for s in spaces if q in s["key"].lower() or q in (s["name"] or "").lower()]
        return spaces[:limit]

    # ---- pages -------------------------------------------------------------------------------

    async def _cloud_page(self, p: dict) -> dict:
        return {
            "id": str(p["id"]),
            "title": p.get("title"),
            "space_key": await self.space_key(str(p["spaceId"])) if p.get("spaceId") else None,
            "parent_id": str(p["parentId"]) if p.get("parentId") else None,
            "version": (p.get("version") or {}).get("number"),
            "status": p.get("status"),
            "body": ((p.get("body") or {}).get("storage") or {}).get("value"),
            "url": self.web_url((p.get("_links") or {}).get("webui")),
            "updated": (p.get("version") or {}).get("createdAt"),
        }

    def _dc_page(self, p: dict) -> dict:
        ancestors = p.get("ancestors") or []
        version = p.get("version") or {}
        return {
            "id": str(p["id"]),
            "title": p.get("title"),
            "space_key": (p.get("space") or {}).get("key"),
            "parent_id": str(ancestors[-1]["id"]) if ancestors else None,
            "version": version.get("number"),
            "status": p.get("status"),
            "body": ((p.get("body") or {}).get("storage") or {}).get("value"),
            "url": self.web_url((p.get("_links") or {}).get("webui")),
            "updated": version.get("when"),
            "updated_by": (version.get("by") or {}).get("displayName"),
        }

    _DC_EXPAND = "body.storage,version,space,ancestors"

    async def get_page(self, page_id: str, *, body: bool = True) -> dict:
        if self.is_cloud:
            p = await self.get(f"/api/v2/pages/{page_id}",
                               **({"body-format": "storage"} if body else {}))
            return await self._cloud_page(p)
        return self._dc_page(await self.get(f"/rest/api/content/{page_id}",
                                            expand=self._DC_EXPAND))

    async def find_page(self, space_key: str, title: str) -> dict | None:
        """Exact-title lookup inside a space; None if there is no such page."""
        if self.is_cloud:
            data = await self.get("/api/v2/pages", **{
                "space-id": await self.space_id(space_key), "title": title,
                "body-format": "storage", "limit": 1,
            })
            results = data.get("results") or []
            return await self._cloud_page(results[0]) if results else None
        data = await self.get("/rest/api/content", spaceKey=space_key, title=title,
                              type="page", expand=self._DC_EXPAND, limit=1)
        results = data.get("results") or []
        return self._dc_page(results[0]) if results else None

    async def create_page(self, space_key: str, title: str, storage: str,
                          parent_id: str | None = None) -> dict:
        check_storage_size(storage)
        if self.is_cloud:
            body: dict[str, Any] = {
                "spaceId": await self.space_id(space_key), "status": "current", "title": title,
                "body": {"representation": "storage", "value": storage},
            }
            if parent_id:
                body["parentId"] = parent_id
            return await self._cloud_page(await self.post("/api/v2/pages", json=body))
        body = {
            "type": "page", "title": title, "space": {"key": space_key},
            "body": {"storage": {"value": storage, "representation": "storage"}},
        }
        if parent_id:
            body["ancestors"] = [{"id": parent_id}]
        return self._dc_page(await self.post("/rest/api/content", json=body))

    async def update_page(self, page: dict, *, storage: str, title: str | None = None,
                          message: str = "") -> dict:
        """Write a new version of `page` (as returned by get_page). Confluence rejects the update
        with 409 if someone saved a newer version in between, so nothing is overwritten blindly."""
        check_storage_size(storage)
        version: dict[str, Any] = {"number": int(page["version"]) + 1}
        if message:
            version["message"] = message
        if self.is_cloud:
            body = {
                "id": page["id"], "status": "current", "title": title or page["title"],
                "body": {"representation": "storage", "value": storage}, "version": version,
            }
            return await self._cloud_page(await self.put(f"/api/v2/pages/{page['id']}", json=body))
        body = {
            "id": page["id"], "type": "page", "title": title or page["title"],
            "space": {"key": page["space_key"]},
            "body": {"storage": {"value": storage, "representation": "storage"}},
            "version": version,
        }
        return self._dc_page(await self.put(f"/rest/api/content/{page['id']}", json=body))

    async def delete_page(self, page_id: str) -> None:
        """Moves the page to the space trash (restorable by a space admin)."""
        if self.is_cloud:
            await self.delete(f"/api/v2/pages/{page_id}")
        else:
            await self.delete(f"/rest/api/content/{page_id}")

    async def list_children(self, page_id: str, limit: int = 50) -> list[dict]:
        if self.is_cloud:
            data = await self.get(f"/api/v2/pages/{page_id}/children", limit=min(limit, 250))
        else:
            data = await self.get(f"/rest/api/content/{page_id}/child/page",
                                  limit=min(limit, 200))
        return [{"id": str(c["id"]), "title": c.get("title")} for c in data.get("results") or []]

    # ---- labels / comments -------------------------------------------------------------------

    async def add_labels(self, page_id: str, labels: list[str]) -> list[str]:
        data = await self.post(f"/rest/api/content/{page_id}/label",
                               json=[{"prefix": "global", "name": n} for n in labels])
        return [lbl["name"] for lbl in (data or {}).get("results") or []]

    async def get_labels(self, page_id: str) -> list[str]:
        data = await self.get(f"/rest/api/content/{page_id}/label", limit=100)
        return [lbl["name"] for lbl in data.get("results") or []]

    async def list_comments(self, page_id: str, limit: int = 25) -> list[dict]:
        """Footer comments with storage bodies, oldest first."""
        if self.is_cloud:
            data = await self.get(f"/api/v2/pages/{page_id}/footer-comments",
                                  **{"body-format": "storage", "limit": min(limit, 250)})
            return [
                {"id": str(c["id"]),
                 "body": ((c.get("body") or {}).get("storage") or {}).get("value"),
                 "author_id": (c.get("version") or {}).get("authorId"),
                 "created": (c.get("version") or {}).get("createdAt")}
                for c in data.get("results") or []
            ]
        data = await self.get(f"/rest/api/content/{page_id}/child/comment",
                              expand="body.storage,version", limit=min(limit, 200))
        return [
            {"id": str(c["id"]),
             "body": ((c.get("body") or {}).get("storage") or {}).get("value"),
             "author": ((c.get("version") or {}).get("by") or {}).get("displayName"),
             "created": (c.get("version") or {}).get("when")}
            for c in data.get("results") or []
        ]

    async def add_comment(self, page_id: str, storage: str) -> dict:
        check_storage_size(storage)
        if self.is_cloud:
            c = await self.post("/api/v2/footer-comments", json={
                "pageId": page_id, "body": {"representation": "storage", "value": storage},
            })
        else:
            c = await self.post("/rest/api/content", json={
                "type": "comment", "container": {"id": page_id, "type": "page"},
                "body": {"storage": {"value": storage, "representation": "storage"}},
            })
        return {"id": str(c["id"]), "url": self.web_url((c.get("_links") or {}).get("webui"))}

    # ---- search / users ----------------------------------------------------------------------

    async def search(self, cql: str, limit: int = 25) -> dict:
        data = await self.get("/rest/api/search", cql=cql, limit=min(limit, 100),
                              excerpt="highlight")
        results = []
        for r in data.get("results") or []:
            content = r.get("content") or {}
            results.append({
                "id": str(content["id"]) if content.get("id") else None,
                "type": content.get("type") or r.get("entityType"),
                "title": content.get("title") or r.get("title"),
                "space": (r.get("resultGlobalContainer") or {}).get("title"),
                "excerpt": (r.get("excerpt") or "").replace("@@@hl@@@", "").replace(
                    "@@@endhl@@@", "")[:300],
                "updated": r.get("lastModified") or r.get("friendlyLastModified"),
                "url": self.web_url(r.get("url")),
            })
        total = data.get("totalSize", data.get("size", len(results)))
        return {"total": total, "truncated": total > len(results), "results": results}

    async def current_user(self) -> dict:
        u = await self.get("/rest/api/user/current")
        return {"name": u.get("displayName"), "account_id": u.get("accountId"),
                "username": u.get("username"), "email": u.get("email")}
