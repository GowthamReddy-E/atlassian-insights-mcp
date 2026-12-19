"""Shared async HTTP client for Confluence and Jira: auth, TLS, retries, error mapping."""

from __future__ import annotations

import asyncio
import ssl
from typing import Any

import httpx
import truststore
from mcp.server.mcpserver.exceptions import ToolError

from atlassian_insights_mcp.config import Product, Settings

MAX_RETRIES = 3
MAX_RETRY_WAIT = 20.0


class AtlassianError(ToolError):
    """Raised for expected failures; subclasses ToolError so the model sees the message."""

    def __init__(self, message: str, *, status: int | None = None, body: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.body = body


def _is_tls_error(exc: BaseException) -> bool:
    err: BaseException | None = exc
    while err is not None:
        msg = str(err).lower()
        if isinstance(err, ssl.SSLError) or "certificate" in msg or "ssl" in msg:
            return True
        err = err.__cause__ or err.__context__
    return False


def build_ssl_verify(settings: Settings) -> ssl.SSLContext | bool:
    """OS trust store (default), plus an optional CA bundle, or verification off."""
    if not settings.atlassian_verify_ssl:
        return False
    ctx = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    if settings.atlassian_ca_bundle:
        ctx.load_verify_locations(cafile=str(settings.atlassian_ca_bundle))
    return ctx


def error_message(resp: httpx.Response) -> str:
    """Pull the human-readable part out of Confluence / Jira error bodies."""
    try:
        data = resp.json()
    except ValueError:
        return resp.text[:300]
    if not isinstance(data, dict):
        return str(data)[:300]
    parts: list[str] = []
    parts += [str(m) for m in data.get("errorMessages") or []]
    errors = data.get("errors")
    if isinstance(errors, dict):  # Jira: {"field": "message"}
        parts += [f"{k}: {v}" for k, v in errors.items()]
    elif isinstance(errors, list):  # Confluence v2: [{"title": ..., "detail": ...}]
        parts += [str(e.get("detail") or e.get("title") or e) for e in errors if e]
    if data.get("message"):  # Confluence v1
        parts.append(str(data["message"]))
    return "; ".join(parts)[:500] or resp.text[:300]


_HINTS = {
    401: "check ATLASSIAN_EMAIL / ATLASSIAN_API_TOKEN (Cloud) or the {P}_TOKEN PAT (Data Center)",
    403: "the account lacks permission for this",
    404: "not found, or the account cannot see it",
    409: "conflict: the item changed since it was read; re-read it and retry",
}


class AtlassianClient:
    """One instance per product. Paths are relative to the product's base URL."""

    def __init__(self, product: Product, settings: Settings) -> None:
        self.product = product
        self.settings = settings
        self.is_cloud = settings.is_cloud
        self.base_url = settings.url_for(product)
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            auth=settings.auth_for(product),
            verify=build_ssl_verify(settings),
            timeout=settings.atlassian_timeout,
            follow_redirects=True,
            headers={"Accept": "application/json", "X-Atlassian-Token": "no-check"},
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        name = self.product.capitalize()
        for attempt in range(MAX_RETRIES + 1):
            try:
                resp = await self._client.request(method, path, **kwargs)
            except httpx.ConnectError as e:
                if _is_tls_error(e):
                    raise AtlassianError(
                        f"TLS certificate of {self.base_url} is not trusted. Install your company "
                        "CA in the OS trust store, set ATLASSIAN_CA_BUNDLE, or (last resort) "
                        "ATLASSIAN_VERIFY_SSL=false."
                    ) from e
                raise AtlassianError(
                    f"Cannot reach {name} at {self.base_url}. If it is an internal server, check "
                    f"that your VPN is connected. ({e})"
                ) from e
            except httpx.TimeoutException as e:
                raise AtlassianError(f"Timed out talking to {self.base_url} ({e})") from e
            if resp.status_code in (429, 503) and attempt < MAX_RETRIES:
                try:
                    wait = float(resp.headers.get("Retry-After", ""))
                except ValueError:
                    wait = 2.0**attempt
                await asyncio.sleep(min(max(wait, 0.5), MAX_RETRY_WAIT))
                continue
            break
        if resp.status_code >= 400:
            hint = _HINTS.get(resp.status_code, "").replace("{P}", self.product.upper())
            raise AtlassianError(
                f"{name} {method} {path} failed: {resp.status_code}"
                f"{f' ({hint})' if hint else ''}: {error_message(resp)}",
                status=resp.status_code,
                body=resp.text,
            )
        return resp

    async def get(self, path: str, **params: Any) -> Any:
        params = {k: v for k, v in params.items() if v is not None}
        resp = await self.request("GET", path, params=params or None)
        return resp.json() if resp.content else None

    async def post(self, path: str, json: Any = None, **kwargs: Any) -> Any:
        resp = await self.request("POST", path, json=json, **kwargs)
        return resp.json() if resp.content else None

    async def put(self, path: str, json: Any = None, **kwargs: Any) -> Any:
        resp = await self.request("PUT", path, json=json, **kwargs)
        return resp.json() if resp.content else None

    async def delete(self, path: str, **params: Any) -> None:
        await self.request("DELETE", path, params=params or None)
