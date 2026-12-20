# Atlassian Insights MCP

[![CI](https://github.com/GowthamReddy-E/atlassian-insights-mcp/actions/workflows/ci.yml/badge.svg?branch=atlassian-mcp-main)](https://github.com/GowthamReddy-E/atlassian-insights-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)

An open-source [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server that lets AI
assistants (Claude Code, Claude Desktop, Cursor and others) **write Confluence pages** and
**work Jira tickets**. The model writes **Markdown**; the server turns it into real Confluence
pages (tables, code blocks, info/warning panels, table of contents, page links, status labels)
and Jira formatting. It has **34 tools**, **4 ready-made prompts**, a **read-only mode** and
**space / project allow-lists**.

Works with **any Atlassian site**: Atlassian Cloud (`*.atlassian.net`) and Data Center / Server.
You only change the URLs and the credentials ([see below](#works-with-any-atlassian-site)).

> **Status:** v0.2.0 ([changelog](CHANGELOG.md)). 32 of 34 tools and all 4 prompts tested against a
> live Atlassian Cloud site (`confluence_create_page` / `confluence_update_page` use the same API
> calls as the tested `confluence_write_doc`). Data Center: mocked APIs only.

Sibling projects: [Jenkins MCP](https://github.com/GowthamReddy-E/Jenkins_mcp) and
[gh-insights-mcp](https://github.com/GowthamReddy-E/gh-insights-mcp).

## Quick start (Claude Code)

<p align="center"><img src="docs/demo/setup-cloud.svg" alt="Animated walkthrough: clone and install, create an Atlassian API token, claude mcp add, ask Claude to summarize a Confluence page and its open Jira tickets" width="900"></p>

### 1. Get a token

- **Atlassian Cloud** (`*.atlassian.net`): go to
  [id.atlassian.com → Security → API tokens](https://id.atlassian.com/manage-profile/security/api-tokens),
  click **Create API token** (the plain one, *not* "with scopes"), name it, copy it. One token
  works for both Confluence and Jira.
- **Data Center / Server**: in Confluence and in Jira, avatar → Profile → **Personal Access
  Tokens** → Create token (one per product).

Step-by-step guide with exact clicks, URLs, personal space keys, checks and
troubleshooting: **[docs/auth.md](docs/auth.md)**.

### 2. Install and register

```bash
# Install (Python 3.11+; on macOS: brew install python@3.12)
git clone https://github.com/GowthamReddy-E/atlassian-insights-mcp.git
cd atlassian-insights-mcp
python3.12 -m venv .venv
.venv/bin/pip install -e .

# Atlassian Cloud (read-only to start). Run this in your own terminal, not in a chat.
claude mcp add atlassian --scope user \
  -e CONFLUENCE_URL=https://your-site.atlassian.net/wiki \
  -e JIRA_URL=https://your-site.atlassian.net \
  -e ATLASSIAN_EMAIL=you@example.com \
  -e ATLASSIAN_API_TOKEN=your-api-token \
  -e ATLASSIAN_READ_ONLY=true \
  -- "$(pwd)/.venv/bin/atlassian-insights-mcp"

# Or Data Center: one Personal Access Token per product
claude mcp add atlassian --scope user \
  -e ATLASSIAN_DEPLOYMENT=datacenter \
  -e CONFLUENCE_URL=https://confluence.example.com -e CONFLUENCE_TOKEN=your-pat \
  -e JIRA_URL=https://jira.example.com -e JIRA_TOKEN=your-pat \
  -e ATLASSIAN_READ_ONLY=true \
  -- "$(pwd)/.venv/bin/atlassian-insights-mcp"

claude mcp list        # atlassian: ... ✔ Connected
```

No Jira on your site? Leave out `JIRA_URL` (or `CONFLUENCE_URL` for Jira only).

### 3. Try it, then allow writes

Start a new Claude Code session and ask *"run whoami on the atlassian server"*, then e.g.
*"summarize Confluence page 123456"*. When it looks right, re-register without
`ATLASSIAN_READ_ONLY` and with an allow-list such as `CONFLUENCE_ALLOWED_SPACES=ENG` and
`JIRA_ALLOWED_PROJECTS=PLAT` ([details](docs/auth.md#going-from-read-only-to-writing)).

<p align="center"><img src="docs/demo/setup-write-access.svg" alt="Animated walkthrough: precautions, register with writes limited to one space and project, Claude asks before writing a page and moving a ticket, audit log, a refused write" width="900"></p>

### JSON config (Claude Desktop, Cursor, `.mcp.json`)

<p align="center"><img src="docs/demo/setup-json-config.svg" alt="Animated walkthrough: install uv, create an Atlassian API token, paste the JSON config, restart and check" width="900"></p>

```json
{
  "mcpServers": {
    "atlassian": {
      "command": "uvx",
      "args": ["--from",
               "git+https://github.com/GowthamReddy-E/atlassian-insights-mcp@v0.2.0",
               "atlassian-insights-mcp"],
      "env": {
        "CONFLUENCE_URL": "https://your-site.atlassian.net/wiki",
        "JIRA_URL": "https://your-site.atlassian.net",
        "ATLASSIAN_EMAIL": "you@example.com",
        "ATLASSIAN_API_TOKEN": "your-api-token",
        "ATLASSIAN_READ_ONLY": "true"
      }
    }
  }
}
```

`uvx` (from [uv](https://docs.astral.sh/uv/)) downloads and runs the server; no clone needed.
Pin a release tag (as above) or use `@atlassian-mcp-main` for the latest code.

### Linux and Windows

The same steps work on any OS; only the install commands and paths change. The env vars
(Cloud or Data Center) are exactly the same everywhere.

<p align="center"><img src="docs/demo/setup-linux.svg" alt="Animated walkthrough on Linux: apt install Python and git, install uv, clone and claude mcp add, or paste the JSON config, company CA, check and ask" width="900"></p>

<p align="center"><img src="docs/demo/setup-windows.svg" alt="Animated walkthrough on Windows PowerShell: winget install Python, Git and uv, clone and claude mcp add, or paste the JSON config into Claude Desktop, restart, check and ask" width="900"></p>

| | Linux | Windows (PowerShell) |
|---|---|---|
| Install Python 3.11+, git, uv | `sudo apt install -y python3.12 python3.12-venv git` (or `dnf`), then `curl -LsSf https://astral.sh/uv/install.sh \| sh` | `winget install -e --id Python.Python.3.12`, `Git.Git`, `astral-sh.uv`; open a new window |
| Virtualenv | `python3.12 -m venv .venv && .venv/bin/pip install -e .` | `py -3.12 -m venv .venv; .venv\Scripts\pip install -e .` |
| Server command | `$(pwd)/.venv/bin/atlassian-insights-mcp` | `$PWD\.venv\Scripts\atlassian-insights-mcp.exe` (line continuation is `` ` `` not `\`) |
| Config file | Cursor `~/.cursor/mcp.json`, Claude Code `.mcp.json` | Claude Desktop `%APPDATA%\Claude\claude_desktop_config.json`, Cursor `%USERPROFILE%\.cursor\mcp.json` |
| Company CA (Data Center) | `sudo update-ca-certificates`, or `ATLASSIAN_CA_BUNDLE=/path/ca.pem` | Windows cert store is used automatically, or `ATLASSIAN_CA_BUNDLE=C:\path\ca.pem` |
| Audit log | `~/.atlassian-insights-mcp/audit.jsonl` | `%USERPROFILE%\.atlassian-insights-mcp\audit.jsonl` |
| If it doesn't start | run the server command in a terminal to see the config error | same; if the app can't find `uvx`, use the full path from `where.exe uvx` (`\\` in JSON) |

## Works with any Atlassian site

Nothing in the server is tied to one site. To use it with another Atlassian, change **only these
values**; the tools, prompts and safety settings stay the same.

<p align="center"><img src="docs/demo/setup-any-site.svg" alt="Animated walkthrough: which values change for Atlassian Cloud, Data Center and company sites, admin checks, allow-lists" width="900"></p>

| | Atlassian Cloud | Data Center / Server (self-hosted) |
|---|---|---|
| Looks like | `https://acme.atlassian.net` | `https://confluence.acme.com`, `https://jira.acme.com` |
| `ATLASSIAN_DEPLOYMENT` | `cloud` (default, can be left out) | `datacenter` |
| `CONFLUENCE_URL` | `https://<site>.atlassian.net/wiki` (with `/wiki`) | `https://confluence.acme.com` (no `/wiki`) |
| `JIRA_URL` | `https://<site>.atlassian.net` | `https://jira.acme.com` |
| Credentials | `ATLASSIAN_EMAIL` + `ATLASSIAN_API_TOKEN` of an account on **that** site | `CONFLUENCE_TOKEN` + `JIRA_TOKEN` (Personal Access Tokens) |
| Network | internet | often VPN; company CA via `ATLASSIAN_CA_BUNDLE` |
| Tested | live | mocked APIs only |

Only Confluence or only Jira on the site? Leave the other URL out; its tools are not loaded.

**Using it with your company's Atlassian:**
1. **Ask your Atlassian admin** whether API tokens are allowed (Atlassian Guard can block them
   for company-managed accounts), and whether to use your own account or a bot user.
2. **Use your own token** (recommended: everything you do shows your name, and the server can't
   do more than you can in the browser) **or a bot user** (e.g. `mcp-bot`, one licensed seat) that
   can only see the spaces and projects it needs.
3. **Start read-only**, then allow writes only where needed with
   `CONFLUENCE_ALLOWED_SPACES` and `JIRA_ALLOWED_PROJECTS`.
4. **Roll out to a team** with a shared `.mcp.json` that has the URLs and allow-lists but reads
   each person's credentials from their environment, e.g.
   `"ATLASSIAN_API_TOKEN": "${ATLASSIAN_API_TOKEN}"`. Pin a release tag so everyone runs the
   same tested version.

Not supported yet: Atlassian **service accounts** and **API tokens with scopes**. Both go
through Atlassian's `api.atlassian.com` gateway; use a plain API token of a normal (or bot) user.

## Things to ask

- *"Write a design doc for the new login service in the ENG space under 'Architecture'."*
- *"Add a 'Rollback' section to the payments runbook."* (changes only that section)
- *"Summarize the 'Q1 plan' page and tell me which of its Jira tickets are still open."*
- *"File a bug for this stack trace in PLAT."* · *"Move PLAT-123 to In Review with a comment."*
- *"Turn this plan into an epic with stories in PLAT, with dependencies."*
- *"What's on my plate?"* (`jira_my_work`) · *"Triage PLAT-88."*

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `ATLASSIAN_DEPLOYMENT` | `cloud` | `cloud` or `datacenter` |
| `CONFLUENCE_URL` | — | Cloud: `https://site.atlassian.net/wiki`; DC: `https://confluence.example.com` |
| `JIRA_URL` | — | Cloud: `https://site.atlassian.net`; DC: `https://jira.example.com` |
| `ATLASSIAN_EMAIL` + `ATLASSIAN_API_TOKEN` | — | Cloud credentials (Basic auth), shared by both products |
| `CONFLUENCE_TOKEN` / `JIRA_TOKEN` | — | Data Center Personal Access Tokens (Bearer); take precedence |
| `ATLASSIAN_READ_ONLY` | `false` | Hide every tool that writes |
| `CONFLUENCE_ALLOWED_SPACES` / `JIRA_ALLOWED_PROJECTS` | — | Comma-separated; writes elsewhere are refused |
| `CONFLUENCE_DEFAULT_SPACE` / `JIRA_DEFAULT_PROJECT` | — | Used when a tool call omits the space / project |
| `ATLASSIAN_TOOLSETS` | all | Presets `writer`, `tickets`, `all`, or groups (below) |
| `ATLASSIAN_CA_BUNDLE` / `ATLASSIAN_VERIFY_SSL` | — / `true` | TLS for internal servers (OS trust store is used by default) |
| `ATLASSIAN_TIMEOUT` | `30` | Seconds per request |
| `ATLASSIAN_AUDIT_LOG` | `~/.atlassian-insights-mcp/audit.jsonl` | JSON-lines log of every write; `off` to disable the file |

Configure only Confluence or only Jira if you like: the other product's tools are not loaded.
Settings can also come from a `.env` file (see [.env.example](.env.example)).

## Tools

✏️ = writes, 🛑 = destructive (clients ask for confirmation). Both are hidden in read-only mode.

### Insights (start here) — group `insights`
| Tool | What it does |
|---|---|
| `confluence_write_doc` ✏️ | Create-or-update a page by title from Markdown; no-op if unchanged (safe to repeat) |
| `confluence_get_template` | Markdown skeletons: design_doc, rfc, runbook, release_notes, meeting_notes, postmortem |
| `confluence_summarize_page` | Outline, labels, children, recent comments, mentioned Jira issues with live status |
| `jira_triage_issue` | Full issue + flags: blocked, unassigned, overdue, stale, no description; web links |
| `jira_my_work` | Assigned to me (by status), reported by me, watched & recently updated |
| `jira_create_issues_bulk` ✏️ | Up to 50 issues under an (optionally new) epic, with "blocked by" links |

### Confluence — groups `confluence_pages`, `confluence_search`, `confluence_comments`
| Tool | What it does |
|---|---|
| `confluence_get_page` | Page by id or space + title as Markdown, with outline; optionally one `section` |
| `confluence_list_spaces` · `confluence_list_child_pages` | Browse |
| `confluence_search` | Text search or raw CQL, filtered by space and type |
| `confluence_create_page` ✏️ | New page from Markdown, under a parent, with labels |
| `confluence_update_page` ✏️ | Replace the whole body; `expected_version` guards against overwriting |
| `confluence_update_section` ✏️ | Replace / append / prepend / delete one heading's section; rest untouched |
| `confluence_append_to_page` ✏️ | Add content at the end or start |
| `confluence_add_labels` ✏️ | Add labels |
| `confluence_list_comments` · `confluence_add_comment` ✏️ | Footer comments |
| `confluence_delete_page` 🛑 | Move a page to the trash |

### Jira — groups `jira_issues`, `jira_search`, `jira_workflow`
| Tool | What it does |
|---|---|
| `jira_get_issue` | Compact issue with Markdown description, links, subtasks, custom fields by name, comments |
| `jira_search` | JQL search, compact rows |
| `jira_list_projects` · `jira_get_create_fields` | Projects; issue types and fields (required, allowed values) |
| `jira_create_issue` ✏️ | Markdown description, assignee by email/name/`me`, parent/epic, custom fields by name |
| `jira_update_issue` ✏️ | Change only the given fields; add/remove labels |
| `jira_add_comment` ✏️ | Markdown comment |
| `jira_list_transitions` · `jira_transition_issue` ✏️ | Move by status name, with comment / resolution |
| `jira_assign_issue` ✏️ | `me`, email, name, account id / username, or unassign |
| `jira_list_link_types` · `jira_link_issues` ✏️ | Issue links ("A blocks B") |
| `jira_link_to_confluence` ✏️ | Add a Confluence page (or any URL) as a web link |
| `jira_delete_issue` 🛑 | Permanently delete |

### Other — group `users`
`whoami` (connection check for both products) · `jira_search_users`

### Prompts (slash commands, e.g. `/mcp__atlassian__write_design_doc`)
`write_design_doc` · `meeting_notes` (page + Jira action items) · `file_bug_from_failure`
(pairs well with Jenkins MCP's `analyze_build_failure`) · `plan_to_tickets`

## Markdown → Confluence

| Markdown | Confluence |
|---|---|
| `# Heading`, lists, tables, `**bold**`, `` `code` ``, `~~strike~~`, links, images | native |
| ```` ```python ```` fenced code | Code block macro with language |
| `> [!NOTE]` / `[!INFO]` · `[!TIP]` · `[!IMPORTANT]` · `[!WARNING]` / `[!CAUTION]` | Info · Tip · Note · Warning panels |
| `[TOC]` on its own line | Table of contents macro |
| `[[Page Title]]` or `[[Page Title\|link text]]` | Link to another page in the space |
| `{status:In Progress\|blue}` | Status lozenge (grey, red, yellow, green, blue, purple) |

Raw HTML in Markdown is escaped. Pass `format="storage"` to send Confluence storage XHTML
directly. When reading, macros without a Markdown equivalent show as `[macro: name]`;
section edits work on the raw page, so those macros are never lost.

## Safety

- **Read-only mode** removes every write tool; **allow-lists** restrict where writes can go.
- Every write is recorded in the audit log (secrets redacted). Deletes are 🛑 and ask first.
- Page updates check the version, so a concurrent edit is never silently overwritten.
- Page bodies are capped at 1,000,000 characters (Confluence's own limit is about 5 MB).
- Page and ticket text is untrusted (it can contain prompt-injection text); the server returns
  it as data. See [SECURITY.md](SECURITY.md).

## Development

```bash
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]" -c requirements-lock.txt
.venv/bin/pytest -q && .venv/bin/ruff check .
```

See [CONTRIBUTING.md](CONTRIBUTING.md) and [PROJECT_PLAN.md](PROJECT_PLAN.md) (roadmap).

## License

MIT
