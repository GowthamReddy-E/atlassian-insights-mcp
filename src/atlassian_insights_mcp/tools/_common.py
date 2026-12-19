"""Shared helpers for tool modules."""

from __future__ import annotations

import asyncio
import functools
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any, TypeVar

from mcp.server.mcpserver import Context, MCPServer
from mcp_types import ToolAnnotations

from atlassian_insights_mcp.audit import AuditLog
from atlassian_insights_mcp.clients.base import AtlassianError
from atlassian_insights_mcp.clients.confluence import ConfluenceClient
from atlassian_insights_mcp.clients.jira import JiraClient
from atlassian_insights_mcp.config import Product, Settings

MAX_TEXT_CHARS = 20_000
MAX_PARALLEL_REQUESTS = 8

_READ = ToolAnnotations(read_only_hint=True, open_world_hint=True)
_WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=True)
_IDEMPOTENT_WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False,
                                    idempotent_hint=True, open_world_hint=True)
_DESTRUCTIVE = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=True)

T = TypeVar("T")


@dataclass
class AppContext:
    settings: Settings
    confluence: ConfluenceClient | None = None
    jira: JiraClient | None = None


def app(ctx: Context) -> AppContext:
    return ctx.request_context.lifespan_context


def confluence_from(ctx: Context) -> ConfluenceClient:
    client = app(ctx).confluence
    if client is None:
        raise AtlassianError("Confluence is not configured (set CONFLUENCE_URL).")
    return client


def jira_from(ctx: Context) -> JiraClient:
    client = app(ctx).jira
    if client is None:
        raise AtlassianError("Jira is not configured (set JIRA_URL).")
    return client


# ---- safety ---------------------------------------------------------------------------------

def space_or_default(ctx: Context, space: str) -> str:
    space = (space or app(ctx).settings.confluence_default_space or "").strip().upper()
    if not space:
        raise AtlassianError("Pass a space key (or set CONFLUENCE_DEFAULT_SPACE).")
    return space


def project_or_default(ctx: Context, project: str) -> str:
    project = (project or app(ctx).settings.jira_default_project or "").strip().upper()
    if not project:
        raise AtlassianError("Pass a project key (or set JIRA_DEFAULT_PROJECT).")
    return project


def check_space(ctx: Context, space_key: str | None) -> None:
    """Refuse writes outside CONFLUENCE_ALLOWED_SPACES (when set)."""
    allowed = app(ctx).settings.allowed_spaces
    if allowed and (space_key or "").upper() not in allowed:
        raise AtlassianError(
            f"Writing to Confluence space '{space_key}' is not allowed "
            f"(CONFLUENCE_ALLOWED_SPACES={','.join(sorted(allowed))})."
        )


def check_project(ctx: Context, issue_or_project: str) -> None:
    """Refuse writes outside JIRA_ALLOWED_PROJECTS (when set). Accepts PROJ or PROJ-123."""
    allowed = app(ctx).settings.allowed_projects
    project = issue_or_project.strip().upper().rsplit("-", 1)[0] if "-" in issue_or_project \
        else issue_or_project.strip().upper()
    if allowed and project not in allowed:
        raise AtlassianError(
            f"Writing to Jira project '{project}' is not allowed "
            f"(JIRA_ALLOWED_PROJECTS={','.join(sorted(allowed))})."
        )


# ---- output ---------------------------------------------------------------------------------

def truncate(text: str, max_chars: int = MAX_TEXT_CHARS) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + f"\n\n...[truncated {len(text) - max_chars} chars]..."


def compact(value: Any) -> Any:
    """Drop null / empty values so outputs stay small."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            v = compact(v)
            if v is None or v == "" or v == {} or v == []:
                continue
            out[k] = v
        return out
    if isinstance(value, list):
        return [compact(v) for v in value if v is not None]
    return value


def _compacting(fn: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
    @functools.wraps(fn)
    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        result = await fn(*args, **kwargs)
        return compact(result) if isinstance(result, (dict, list)) else result

    return wrapper


def _audited(fn: Callable[..., Awaitable[Any]], audit: AuditLog) -> Callable[..., Awaitable[Any]]:
    @functools.wraps(fn)
    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        call_args = {k: v for k, v in kwargs.items() if not isinstance(v, Context)}
        start = time.monotonic()
        try:
            result = await fn(*args, **kwargs)
        except Exception as e:
            audit.record(fn.__name__, call_args, outcome="error", error=str(e),
                         duration_ms=round((time.monotonic() - start) * 1000))
            raise
        audit.record(fn.__name__, call_args, outcome="ok",
                     duration_ms=round((time.monotonic() - start) * 1000))
        return result

    return wrapper


async def gather_limited(
    coros: Iterable[Awaitable[T]], limit: int = MAX_PARALLEL_REQUESTS,
    return_exceptions: bool = False,
) -> list[T | BaseException]:
    sem = asyncio.Semaphore(limit)

    async def run(c: Awaitable[T]) -> T:
        async with sem:
            return await c

    return await asyncio.gather(*(run(c) for c in coros), return_exceptions=return_exceptions)


# ---- registration ---------------------------------------------------------------------------

class Registrar:
    """Registers tools with the right annotations and compact output; skips write tools in
    read-only mode; audits every write/destructive call."""

    def __init__(self, mcp: MCPServer, read_only: bool, products: list[Product],
                 audit: AuditLog | None = None) -> None:
        self._mcp = mcp
        self._read_only = read_only
        self._audit = audit
        self.products = products

    def has(self, product: Product) -> bool:
        return product in self.products

    def _add(self, fn: Callable[..., Any], annotations: ToolAnnotations,
             audited: bool = False) -> Callable[..., Any]:
        wrapped = _audited(fn, self._audit) if audited and self._audit else fn
        self._mcp.tool(annotations=annotations)(_compacting(wrapped))
        return fn

    def read(self, fn: Callable[..., Any]) -> Callable[..., Any]:
        return self._add(fn, _READ)

    def write(self, fn: Callable[..., Any]) -> Callable[..., Any]:
        return fn if self._read_only else self._add(fn, _WRITE, audited=True)

    def idempotent(self, fn: Callable[..., Any]) -> Callable[..., Any]:
        """A write that is safe to repeat (e.g. create-or-update by title)."""
        return fn if self._read_only else self._add(fn, _IDEMPOTENT_WRITE, audited=True)

    def destructive(self, fn: Callable[..., Any]) -> Callable[..., Any]:
        return fn if self._read_only else self._add(fn, _DESTRUCTIVE, audited=True)
