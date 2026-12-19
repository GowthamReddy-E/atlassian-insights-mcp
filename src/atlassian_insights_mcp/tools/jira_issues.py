"""Jira issues: read, create, update, comment, delete; projects and create-field metadata."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import Context

from atlassian_insights_mcp.clients.base import AtlassianError
from atlassian_insights_mcp.clients.jira import check_issue_key, check_project_key
from atlassian_insights_mcp.formats.wiki import markdown_to_wiki
from atlassian_insights_mcp.tools._common import (
    Registrar,
    check_project,
    jira_from,
    project_or_default,
)
from atlassian_insights_mcp.tools._jira_shapes import build_fields, full_issue


async def find_issue_type(ctx: Context, project: str, issue_type: str) -> dict:
    types = await jira_from(ctx).issue_types(project)
    for it in types:
        if it.get("name", "").lower() == issue_type.lower() or str(it.get("id")) == issue_type:
            return it
    raise AtlassianError(f"Issue type '{issue_type}' not in project {project}. Available: "
                         f"{[it.get('name') for it in types]}")


def register(t: Registrar) -> None:
    @t.read
    async def jira_get_issue(ctx: Context, key: str, max_comments: int = 10) -> dict:
        """Get a Jira issue: summary, status, people, dates, description (Markdown), links,
        subtasks, non-empty custom fields (by name) and the latest comments."""
        client = jira_from(ctx)
        issue = await client.get_issue(key)
        return full_issue(issue, client, await client.field_names(), max_comments=max_comments)

    @t.read
    async def jira_list_projects(ctx: Context, query: str = "", limit: int = 50) -> list:
        """List Jira projects (key, name, type), optionally filtered by key/name text."""
        return await jira_from(ctx).list_projects(query=query, limit=limit)

    @t.read
    async def jira_get_create_fields(ctx: Context, project: str = "",
                                     issue_type: str = "") -> dict:
        """What can be set when creating an issue. Without issue_type: the project's issue types.
        With it: every field (name, id, required, allowed values) for that type. Call this before
        jira_create_issue when a project has required custom fields."""
        project = check_project_key(project_or_default(ctx, project))
        client = jira_from(ctx)
        if not issue_type:
            types = await client.issue_types(project)
            return {"project": project, "issue_types": [
                {"id": it.get("id"), "name": it.get("name"), "subtask": it.get("subtask")}
                for it in types]}
        it = await find_issue_type(ctx, project, issue_type)
        fields = await client.create_fields(project, str(it["id"]))
        out = []
        for f in fields:
            allowed = [a.get("name") or a.get("value") for a in f.get("allowedValues") or []]
            out.append({
                "name": f.get("name"), "id": f.get("fieldId") or f.get("key"),
                "required": f.get("required") or None,
                "type": (f.get("schema") or {}).get("type"),
                "allowed": allowed[:30] or None,
            })
        out.sort(key=lambda f: (not f["required"], f["name"] or ""))
        return {"project": project, "issue_type": it.get("name"), "fields": out}

    @t.write
    async def jira_create_issue(
        ctx: Context, summary: str, project: str = "", issue_type: str = "Task",
        description: str = "", priority: str = "", labels: list[str] | None = None,
        components: list[str] | None = None, assignee: str = "", parent: str = "",
        due_date: str = "", fix_versions: list[str] | None = None,
        extra_fields: dict[str, Any] | None = None,
    ) -> dict:
        """Create a Jira issue. `description` is Markdown (converted to Jira format).
        assignee: 'me', an email, a name, or an account id / username. parent: the parent issue
        key (sub-tasks; epics on Cloud and newer Data Center). On older Data Center projects set
        the epic with extra_fields={"Epic Link": "PROJ-1"}. extra_fields takes custom fields by
        name or id, e.g. {"Story Points": 3}. due_date: YYYY-MM-DD."""
        client = jira_from(ctx)
        project = check_project_key(project_or_default(ctx, project))
        check_project(ctx, project)
        fields = await build_fields(
            client, project=project, issue_type=issue_type, summary=summary,
            description=description or None, priority=priority or None, labels=labels,
            components=components, assignee=assignee or None, parent=parent or None,
            due_date=due_date or None, fix_versions=fix_versions, extra_fields=extra_fields,
        )
        created = await client.create_issue(fields)
        return {"key": created["key"], "url": client.browse_url(created["key"]),
                "summary": fields["summary"]}

    @t.write
    async def jira_update_issue(
        ctx: Context, key: str, summary: str | None = None, description: str | None = None,
        priority: str = "", labels_add: list[str] | None = None,
        labels_remove: list[str] | None = None, components: list[str] | None = None,
        due_date: str = "", fix_versions: list[str] | None = None,
        extra_fields: dict[str, Any] | None = None,
    ) -> dict:
        """Update fields of an issue; only the given ones change. description is Markdown and
        replaces the old one. Labels are added/removed without touching others. Use
        jira_transition_issue for status and jira_assign_issue for the assignee."""
        client = jira_from(ctx)
        key = check_issue_key(key)
        check_project(ctx, key)
        fields = await build_fields(
            client, summary=summary, description=description, priority=priority or None,
            components=components, due_date=due_date or None, fix_versions=fix_versions,
            extra_fields=extra_fields,
        )
        update: dict[str, Any] = {}
        label_ops = [{"add": lbl} for lbl in labels_add or []] + \
            [{"remove": lbl} for lbl in labels_remove or []]
        if label_ops:
            update["labels"] = label_ops
        if not fields and not update:
            raise AtlassianError("Nothing to update: pass at least one field.")
        await client.update_issue(key, fields=fields, update=update)
        return {"key": key, "updated": sorted(set(fields) | set(update)),
                "url": client.browse_url(key)}

    @t.write
    async def jira_add_comment(ctx: Context, key: str, comment: str) -> dict:
        """Add a comment (Markdown) to an issue."""
        client = jira_from(ctx)
        key = check_issue_key(key)
        check_project(ctx, key)
        c = await client.add_comment(key, markdown_to_wiki(comment))
        return {"key": key, "comment_id": c.get("id"), "url": client.browse_url(key)}

    @t.destructive
    async def jira_delete_issue(ctx: Context, key: str, delete_subtasks: bool = False) -> dict:
        """Permanently delete an issue (cannot be undone). Confirm with the user first; prefer
        transitioning it to a closed / won't-do status."""
        client = jira_from(ctx)
        key = check_issue_key(key)
        check_project(ctx, key)
        await client.delete_issue(key, delete_subtasks)
        return {"deleted": True, "key": key}
