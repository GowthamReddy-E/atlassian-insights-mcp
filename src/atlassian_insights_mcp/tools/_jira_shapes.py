"""Turn Jira issue JSON into compact dicts for the model, and Markdown inputs into Jira fields."""

from __future__ import annotations

import re
from typing import Any

from atlassian_insights_mcp.clients.base import AtlassianError
from atlassian_insights_mcp.clients.jira import JiraClient
from atlassian_insights_mcp.formats.to_markdown import to_markdown
from atlassian_insights_mcp.formats.wiki import markdown_to_wiki
from atlassian_insights_mcp.tools._common import truncate

MAX_DESCRIPTION_CHARS = 8_000
MAX_COMMENT_CHARS = 2_000
MAX_CUSTOM_FIELDS = 25
# Internal custom fields that mean nothing to a reader (Rank is a LexoRank string, Development
# is an "{}" summary of linked branches/PRs).
SKIP_CUSTOM_FIELDS = {"rank", "development", "[chart] date of first response",
                      "[chart] time in status"}
# Fields fetched for list views (search, my_work, ...).
LIST_FIELDS = ["summary", "status", "issuetype", "priority", "assignee", "updated", "duedate",
               "labels", "parent"]


_DC_SPRINT_RX = re.compile(r"[\[,]name=([^,\]]*)")
_DC_STATE_RX = re.compile(r"[\[,]state=([^,\]]*)")


def sprint_name(value: Any) -> str | None:
    """Current sprint name from the Sprint field: a list of dicts on Cloud, a list of
    'com.atlassian.greenhopper...Sprint@1a2b[id=1,state=ACTIVE,name=Sprint 4,...]' strings on
    Data Center. Prefers the active sprint, else the last one."""
    sprints = value if isinstance(value, list) else [value]
    parsed: list[tuple[str, str]] = []  # (name, state)
    for s in sprints:
        if isinstance(s, dict) and s.get("name"):
            parsed.append((s["name"], str(s.get("state", "")).lower()))
        elif isinstance(s, str):
            name = _DC_SPRINT_RX.search(s)
            if name:
                state = _DC_STATE_RX.search(s)
                parsed.append((name.group(1), state.group(1).lower() if state else ""))
    active = [n for n, st in parsed if st == "active"]
    if active:
        return active[-1]
    return parsed[-1][0] if parsed else None


def user_name(u: dict | None) -> str | None:
    return (u or {}).get("displayName") or (u or {}).get("name") if u else None


def short_issue(issue: dict) -> dict:
    f = issue.get("fields") or {}
    status = f.get("status") or {}
    return {
        "key": issue.get("key"),
        "summary": f.get("summary"),
        "type": (f.get("issuetype") or {}).get("name"),
        "status": status.get("name"),
        "category": (status.get("statusCategory") or {}).get("key"),  # new / indeterminate / done
        "priority": (f.get("priority") or {}).get("name"),
        "assignee": user_name(f.get("assignee")),
        "updated": (f.get("updated") or "")[:10] or None,
        "due": f.get("duedate"),
        "labels": f.get("labels") or None,
        "parent": (f.get("parent") or {}).get("key"),
    }


def _simple_value(v: Any) -> Any:
    """Custom field values -> something readable, or None to skip."""
    if v is None or v == [] or v == "":
        return None
    if isinstance(v, (str, int, float, bool)):
        return v if not isinstance(v, str) or len(v) <= 300 else v[:300] + "..."
    if isinstance(v, dict):
        for k in ("value", "name", "displayName", "key"):
            if k in v:
                child = v.get("child")
                return f"{v[k]} / {child['value']}" if isinstance(child, dict) and \
                    "value" in child else v[k]
        return None
    if isinstance(v, list):
        items = [_simple_value(x) for x in v]
        items = [x for x in items if x is not None]
        return items or None
    return None


def full_issue(issue: dict, client: JiraClient, names: dict[str, str],
               max_comments: int = 10) -> dict:
    f = issue.get("fields") or {}
    rendered = issue.get("renderedFields") or {}
    out = short_issue(issue)
    out["url"] = client.browse_url(issue["key"])
    out["reporter"] = user_name(f.get("reporter"))
    out["created"] = (f.get("created") or "")[:10] or None
    out["resolution"] = (f.get("resolution") or {}).get("name")
    out["components"] = [c["name"] for c in f.get("components") or []] or None
    out["fix_versions"] = [v["name"] for v in f.get("fixVersions") or []] or None
    out["sprint"] = None
    desc_html = rendered.get("description")
    description = to_markdown(desc_html) if desc_html else (f.get("description") or "")
    out["description"] = truncate(description, MAX_DESCRIPTION_CHARS) if description else None
    out["subtasks"] = [
        {"key": s["key"], "summary": (s.get("fields") or {}).get("summary"),
         "status": ((s.get("fields") or {}).get("status") or {}).get("name")}
        for s in f.get("subtasks") or []
    ] or None
    links = []
    for link in f.get("issuelinks") or []:
        t = link.get("type") or {}
        other, label = (link["outwardIssue"], t.get("outward")) if "outwardIssue" in link \
            else (link.get("inwardIssue") or {}, t.get("inward"))
        of = other.get("fields") or {}
        links.append({"relation": label, "key": other.get("key"), "summary": of.get("summary"),
                      "status": (of.get("status") or {}).get("name")})
    out["links"] = links or None
    custom: dict[str, Any] = {}
    for fid, value in f.items():
        if not fid.startswith("customfield_") or len(custom) >= MAX_CUSTOM_FIELDS:
            continue
        name = names.get(fid, fid)
        if name.lower() == "sprint" and value:
            out["sprint"] = sprint_name(value)
            continue
        if name.lower() in SKIP_CUSTOM_FIELDS:
            continue
        simple = _simple_value(value)
        if simple is not None and simple != "{}":
            custom[name] = simple
    out["custom_fields"] = custom or None
    comments = (f.get("comment") or {}).get("comments") or []
    rendered_comments = (rendered.get("comment") or {}).get("comments") or []
    if max_comments and comments:
        shown = []
        start = max(0, len(comments) - max_comments)
        for i in range(start, len(comments)):
            c = comments[i]
            html = rendered_comments[i].get("body") if i < len(rendered_comments) else None
            body = to_markdown(html) if html else (c.get("body") or "")
            if isinstance(body, dict):  # ADF from a v3-shaped payload: show plain text only
                body = ""
            shown.append({"id": c.get("id"), "author": user_name(c.get("author")),
                          "created": (c.get("created") or "")[:16],
                          "body": truncate(body, MAX_COMMENT_CHARS)})
        out["comments"] = shown
        out["comment_count"] = len(comments)
    return out


async def build_fields(
    client: JiraClient, *, project: str | None = None, issue_type: str | None = None,
    summary: str | None = None, description: str | None = None, priority: str | None = None,
    labels: list[str] | None = None, components: list[str] | None = None,
    assignee: str | None = None, parent: str | None = None, due_date: str | None = None,
    fix_versions: list[str] | None = None, extra_fields: dict[str, Any] | None = None,
) -> dict:
    """Build the `fields` object for create/update. `description` is Markdown; `extra_fields`
    may use field names ("Story Points") or ids ("customfield_10016")."""
    fields: dict[str, Any] = {}
    if project:
        fields["project"] = {"key": project}
    if issue_type:
        fields["issuetype"] = {"name": issue_type}
    if summary is not None:
        if not summary.strip():
            raise AtlassianError("summary must not be empty.")
        fields["summary"] = summary.strip()[:255]
    if description is not None:
        fields["description"] = markdown_to_wiki(description)
    if priority:
        fields["priority"] = {"name": priority}
    if labels is not None:
        bad = [lbl for lbl in labels if " " in lbl]
        if bad:
            raise AtlassianError(f"Jira labels cannot contain spaces: {bad}")
        fields["labels"] = labels
    if components is not None:
        fields["components"] = [{"name": c} for c in components]
    if fix_versions is not None:
        fields["fixVersions"] = [{"name": v} for v in fix_versions]
    if assignee is not None:
        fields["assignee"] = await client.resolve_user(assignee)
    if parent:
        fields["parent"] = {"key": parent.strip().upper()}
    if due_date:
        fields["duedate"] = due_date
    for name, value in (extra_fields or {}).items():
        fields[await client.field_id(name)] = value
    return fields
