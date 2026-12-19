"""Tool modules. Each module exposes `register(t: Registrar)`; add new ones to TOOLSETS."""

from __future__ import annotations

from types import ModuleType

from mcp.server.mcpserver import MCPServer

from atlassian_insights_mcp.audit import AuditLog
from atlassian_insights_mcp.config import Product
from atlassian_insights_mcp.tools import (
    confluence_comments,
    confluence_pages,
    confluence_search,
    insights,
    jira_issues,
    jira_search,
    jira_workflow,
    users,
)
from atlassian_insights_mcp.tools._common import Registrar

# Toolset name (used in ATLASSIAN_TOOLSETS) -> (module, product it needs or None for any)
TOOLSETS: dict[str, tuple[ModuleType, Product | None]] = {
    "insights": (insights, None),
    "confluence_pages": (confluence_pages, "confluence"),
    "confluence_search": (confluence_search, "confluence"),
    "confluence_comments": (confluence_comments, "confluence"),
    "jira_issues": (jira_issues, "jira"),
    "jira_search": (jira_search, "jira"),
    "jira_workflow": (jira_workflow, "jira"),
    "users": (users, None),
}

PRESETS = {
    "writer": ["insights", "confluence_pages", "confluence_search", "confluence_comments",
               "users"],
    "tickets": ["insights", "jira_issues", "jira_search", "jira_workflow", "users"],
    "all": list(TOOLSETS),
}


def expand_toolsets(names: list[str]) -> list[str]:
    out: list[str] = []
    for n in names:
        for g in PRESETS.get(n, [n]):
            if g not in out:
                out.append(g)
    return out


def register_all(mcp: MCPServer, *, products: list[Product], read_only: bool = False,
                 toolsets: list[str] | None = None, audit: AuditLog | None = None) -> None:
    t = Registrar(mcp, read_only, products, audit)
    for name, (module, product) in TOOLSETS.items():
        if toolsets and name not in toolsets:
            continue
        if product is not None and product not in products:
            continue
        module.register(t)
