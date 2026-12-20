"""MCP prompts: ready-made workflows that clients show as slash commands
(in Claude Code: /mcp__atlassian__write_design_doc etc.)."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from atlassian_insights_mcp.config import Product


def register_prompts(mcp: MCPServer, products: list[Product]) -> None:
    if "confluence" in products:
        @mcp.prompt(title="Write a design doc in Confluence")
        def write_design_doc(topic: str, space: str = "", parent_title: str = "") -> str:
            """Interview the user, then write a design doc page in Confluence."""
            where = f" in space '{space}'" if space else ""
            under = f" under the page '{parent_title}'" if parent_title else ""
            return (
                f"Write a design document about: {topic}.\n"
                "1. Call confluence_get_template(name='design_doc') for the structure.\n"
                "2. Ask me up to 5 short questions about anything you cannot infer (goals, "
                "constraints, alternatives, rollout). Wait for the answers.\n"
                "3. Fill in every section in Markdown. Keep it concise; use tables for "
                "comparisons and a [!WARNING] panel for the main risk.\n"
                "4. Show me the title and outline and ask for a go-ahead.\n"
                f"5. Then call confluence_write_doc{where}{under} and give me the page URL."
            )

        @mcp.prompt(title="Meeting notes to Confluence (+ Jira actions)")
        def meeting_notes(notes: str, space: str = "", project: str = "") -> str:
            """Turn raw meeting notes into a Confluence page; action items into Jira tasks."""
            jira = (
                f"4. For each action item with an owner, offer to create a Jira task in project "
                f"'{project}' with jira_create_issues_bulk; after creating, update the page's "
                "'Action items' section with the keys using confluence_update_section.\n"
                if project and "jira" in products else ""
            )
            return (
                "Turn these meeting notes into a tidy page.\n"
                "1. Use confluence_get_template(name='meeting_notes') as the structure.\n"
                "2. Extract decisions and action items (owner, action, due date).\n"
                f"3. Call confluence_write_doc({f'space={space!r}, ' if space else ''}title="
                "'YYYY-MM-DD <topic>', ...).\n"
                f"{jira}"
                f"Notes:\n{notes}"
            )

    if "jira" in products:
        @mcp.prompt(title="File a Jira bug from an error")
        def file_bug_from_failure(error: str, project: str = "") -> str:
            """Turn an error, stack trace or failed CI log excerpt into a well-formed Jira bug."""
            return (
                "File a Jira bug for the failure below.\n"
                f"1. Search for duplicates first: jira_search with a JQL text search "
                f"(project = {project or '<project>'} AND text ~ \"<key error words>\" AND "
                "statusCategory != Done). If one matches, show it and ask whether to comment "
                "on it instead.\n"
                "2. Otherwise draft: a specific summary (component + symptom), and a Markdown "
                "description with sections Environment, Steps to reproduce, Expected, Actual, "
                "Logs (in a fenced code block, trimmed to the relevant lines).\n"
                "3. Show me the draft, then create it with jira_create_issue(issue_type='Bug'"
                f"{f', project={project!r}' if project else ''}) and give me the key and URL.\n"
                "Never paste credentials or tokens from the logs.\n\n"
                f"Failure:\n{error}"
            )

        @mcp.prompt(title="Plan to Jira tickets")
        def plan_to_tickets(plan: str, project: str = "", epic: str = "") -> str:
            """Break a plan or spec into an epic with stories/tasks and dependencies."""
            target = f"under the existing epic {epic}" if epic else "under a new epic"
            return (
                f"Turn this plan into Jira tickets {target}"
                f"{f' in project {project}' if project else ''}.\n"
                "1. Split it into independently shippable issues (1-3 days each), each with a "
                "clear summary, a Markdown description with acceptance criteria as a checklist, "
                "and blocked_by indexes for real dependencies only.\n"
                "2. Show me the list as a table (index, type, summary, blocked by) and wait for "
                "approval or edits.\n"
                "3. Then call jira_create_issues_bulk once and report the created keys.\n\n"
                f"Plan:\n{plan}"
            )
