# Atlassian MCP Server — Project Plan

An open-source [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server that lets AI
assistants (Claude Code, Claude Desktop, Cursor, ...) **write and maintain Confluence pages** and
**create, triage and update Jira tickets** — with a **read-only mode**, **space/project allow-lists**
and **toolset filtering** so it is safe and cheap to run.

Third server in the family, after `Jenkins_mcp` and `GitHub` (`gh-insights-mcp`). Same architecture,
same conventions, so all three feel identical to use and maintain.

---

## 0. Naming conventions

| Thing | Name | Pattern (shared with siblings) |
|-------|------|--------------------------------|
| Local folder | `Atlassian/` | product name |
| GitHub repo | `atlassian-insights-mcp` | `<product>-insights-mcp` (like `gh-insights-mcp`) |
| PyPI package | `atlassian-insights-mcp` | free on PyPI (checked 2026-12-19); `mcp-atlassian` / `atlassian-mcp` are taken |
| Python package | `atlassian_insights_mcp` | package name with `_` |
| Console script | `atlassian-insights-mcp` | same as PyPI name |
| MCP server name (`claude mcp add`) | `atlassian` | short product name, like `jenkins` |
| Env var prefix | `ATLASSIAN_*` shared, `CONFLUENCE_*` / `JIRA_*` per product | `<PRODUCT>_*` |
| Default branch | `atlassian-mcp-main` | `<product>-mcp-main` (like `jenkins-mcp-main`) |
| Toolset groups | `confluence_pages`, `confluence_search`, `jira_issues`, ... | `<product>_<area>` |
| Tool names | `confluence_create_page`, `jira_create_issue` | `<product>_<verb>_<noun>`, snake_case |
| Insight tools | `confluence_write_doc`, `jira_triage_issue` | `<product>_<outcome>` |
| Prompts | `write_design_doc`, `file_bug_from_failure` | `<verb>_<noun>` |
| Commits / PRs | Fixes / Description / Root Cause / Test Case / Reviewers | same as Jenkins MCP |

**Why product-prefixed tool names?** One server exposes two products. `create_page` and
`create_issue` are unambiguous today, but `search`, `get_comments`, `add_label`, `list_attachments`
exist in both, and prefixes keep them from colliding with the GitHub MCP's `create_issue` when
several servers are loaded in the same client.

**Verbs (fixed vocabulary):** `get` (one item), `list` (children/collection), `search` (query
language: CQL / JQL), `create`, `update`, `append`, `move`, `delete` 🛑, `add` / `remove` (labels,
watchers, links), `transition` (Jira workflow), `analyze` / `write` / `triage` (insight tools).

---

## 1. Goals and non-goals

### Goals
1. **A real page writer.** The model writes **Markdown**; the server converts it to Confluence
   storage format (tables, code blocks, info/warning panels, TOC, Jira-issue macros, status lozenges)
   and back. Section-level edits (`append`, replace one heading's section) instead of
   rewriting whole pages.
2. **Ticket workflows, not raw endpoints.** Create a bug with the right fields in one call,
   transition by status *name* ("In Review") instead of transition IDs, bulk-create from a list.
3. **Safe by default.** Every tool is read / write / destructive. `ATLASSIAN_READ_ONLY=true` hides
   writes. `CONFLUENCE_ALLOWED_SPACES` / `JIRA_ALLOWED_PROJECTS` restrict where it may write.
4. **Cloud and Data Center/Server.** Same tools, two backends (auth, API version, body format).
5. **Small outputs.** Page bodies returned as Markdown, truncated; Jira fields compacted to the
   ones that matter; custom fields mapped to names.
6. **Pairs with siblings.** File a Jira bug from a Jenkins failure; write a release page from a
   GitHub release.

### Non-goals (v1)
- Admin: space/project creation, permission schemes, workflows, user management.
- Jira Service Management queues/SLAs, Jira Align, Confluence whiteboards/databases.
- Full API coverage (`sooperset/mcp-atlassian` and Atlassian's remote MCP aim for breadth;
  this project aims for **writing quality and safety**).

---

## 2. Tech stack

| Concern | Choice |
|---------|--------|
| Language | Python 3.11+ (MCP SDK 2.4 needs it) |
| MCP | MCP Python SDK v2 (`MCPServer`), stdio first, Streamable HTTP later |
| HTTP | `httpx` (async), `truststore` for corporate CAs |
| Config | `pydantic-settings` |
| Markdown ⇄ storage | `markdown-it-py` (MD → XHTML storage) + `beautifulsoup4` (storage → MD) |
| ADF (Jira Cloud v3 descriptions) | small in-house MD → ADF converter (`adf.py`) |
| Tests | `pytest`, `pytest-asyncio`, `respx` |
| Lint | `ruff` (line length 100) |
| Packaging | `hatchling`, console script `atlassian-insights-mcp` |
| CI | GitHub Actions: lint + `test (3.11/3.12/3.13)` |

---

## 3. Repository layout

```
Atlassian/
├── .github/
│   ├── workflows/ci.yml
│   ├── workflows/release.yml
│   ├── ISSUE_TEMPLATE/{bug,feature}.yml
│   └── pull_request_template.md
├── docs/
│   ├── tools.md
│   ├── auth.md                     # Cloud API token vs DC PAT, scopes
│   └── formatting.md               # supported Markdown → Confluence macros
├── src/atlassian_insights_mcp/
│   ├── __init__.py
│   ├── __main__.py
│   ├── config.py                   # Settings (ATLASSIAN_/CONFLUENCE_/JIRA_ env vars)
│   ├── audit.py                    # write-action audit log (same as siblings)
│   ├── server.py                   # create_server(settings)
│   ├── prompts.py
│   ├── clients/
│   │   ├── __init__.py
│   │   ├── base.py                 # AtlassianClient: auth, retries, rate limits, errors
│   │   ├── confluence.py           # ConfluenceClient (v2 REST on Cloud, v1 on DC)
│   │   └── jira.py                 # JiraClient (v3 on Cloud, v2 on DC), field-name cache
│   ├── formats/
│   │   ├── __init__.py
│   │   ├── storage.py              # Markdown ⇄ Confluence storage format
│   │   ├── adf.py                  # Markdown → ADF (Jira Cloud)
│   │   └── wiki.py                 # Markdown → Jira wiki markup (Jira DC)
│   └── tools/
│       ├── __init__.py             # Registrar, groups, presets, read-only filtering
│       ├── _common.py              # compact(), truncate(), gather_limited(), allow-list checks
│       ├── confluence_pages.py
│       ├── confluence_search.py
│       ├── confluence_comments.py
│       ├── confluence_attachments.py
│       ├── jira_issues.py
│       ├── jira_search.py
│       ├── jira_workflow.py        # transitions, assign, links
│       ├── jira_agile.py           # boards, sprints, epics
│       ├── insights.py             # one-call writer/triage tools
│       └── users.py                # whoami, user search
├── tests/
│   ├── conftest.py
│   ├── test_config.py
│   ├── test_clients.py
│   ├── test_formats.py             # MD ⇄ storage / ADF round-trips (golden files)
│   ├── test_tools.py
│   └── test_efficiency.py
├── .env.example                    # placeholders only
├── .gitignore
├── CLAUDE.md
├── CONTRIBUTING.md
├── LICENSE                         # MIT
├── README.md
└── pyproject.toml
```

---

## 4. Configuration

| Variable | Default | Purpose |
|----------|---------|---------|
| `ATLASSIAN_DEPLOYMENT` | `cloud` | `cloud` or `datacenter` (selects auth + API versions) |
| `ATLASSIAN_EMAIL` | — | Cloud only: account email for Basic auth |
| `ATLASSIAN_API_TOKEN` | — | Cloud: API token shared by both products |
| `CONFLUENCE_URL` | — | e.g. `https://acme.atlassian.net/wiki` or `https://confluence.acme.com` |
| `CONFLUENCE_TOKEN` | — | DC: Personal Access Token (Bearer); overrides shared token |
| `JIRA_URL` | — | e.g. `https://acme.atlassian.net` or `https://jira.acme.com` |
| `JIRA_TOKEN` | — | DC: Personal Access Token (Bearer) |
| `ATLASSIAN_READ_ONLY` | `false` | Hide all ✏️ / 🛑 tools |
| `ATLASSIAN_TOOLSETS` | `all` | Presets or groups, comma-separated |
| `CONFLUENCE_ALLOWED_SPACES` | — | Write allow-list (`ENG,DOCS`); reads unrestricted unless `..._STRICT=true` |
| `JIRA_ALLOWED_PROJECTS` | — | Write allow-list (`PLAT,OPS`) |
| `CONFLUENCE_DEFAULT_SPACE` / `JIRA_DEFAULT_PROJECT` | — | So the model can omit them |
| `ATLASSIAN_TIMEOUT` | `30` | Request timeout (s) |
| `ATLASSIAN_MAX_CONCURRENCY` | `8` | Cap for `gather_limited` |
| `ATLASSIAN_VERIFY_SSL` / `ATLASSIAN_CA_BUNDLE` | `true` / — | TLS for internal DC servers |

Either product can be left unconfigured; its tools are then not registered.

**Toolset presets**
- `writer` — confluence_pages, confluence_search, confluence_comments, insights
- `tickets` — jira_issues, jira_search, jira_workflow, insights
- `agile` — jira_issues, jira_search, jira_workflow, jira_agile
- `all`

---

## 5. Tool catalogue (target v1.0)

✏️ = writes, 🛑 = destructive (client confirmation; hidden in read-only mode).

### Insights (start here)
| Tool | What it does |
|------|--------------|
| `confluence_write_doc` ✏️ | Create-or-update a page from Markdown by title + space + parent; idempotent (finds existing page, updates only if changed), optional template (design doc, RFC, runbook, release notes, meeting notes) |
| `confluence_update_section` ✏️ | Replace / append under one heading without touching the rest of the page; version-conflict safe |
| `confluence_summarize_page` | Page as compact Markdown + outline, labels, last editors, open inline comments, linked Jira issues with status |
| `jira_triage_issue` | Issue + comments + links + subtasks + history summary + "what's blocking", in one call |
| `jira_create_issues_bulk` ✏️ | Create many issues (e.g. from a plan) under an epic, with parent/child and links, in one call |
| `jira_my_work` | Assigned to me, reported by me, mentioned, in current sprint — grouped by status |
| `jira_sprint_report` | Current sprint: committed vs done, blocked, unassigned, carried-over |

### Confluence — pages
`confluence_get_page` (Markdown, by ID or space+title), `confluence_list_spaces`,
`confluence_list_child_pages`, `confluence_get_page_tree`, `confluence_get_page_history`,
`confluence_create_page` ✏️, `confluence_update_page` ✏️ (with version check),
`confluence_append_to_page` ✏️, `confluence_move_page` ✏️, `confluence_add_labels` ✏️,
`confluence_remove_labels` ✏️, `confluence_delete_page` 🛑 (moves to trash)

### Confluence — search / comments / attachments
`confluence_search` (CQL + plain-text helper), `confluence_list_comments`,
`confluence_add_comment` ✏️, `confluence_reply_to_comment` ✏️,
`confluence_list_attachments`, `confluence_upload_attachment` ✏️ (size-capped)

### Jira — issues
`jira_get_issue` (compact fields + rendered description as Markdown),
`jira_create_issue` ✏️ (type, summary, Markdown description, priority, labels, components,
assignee, parent/epic, custom fields by *name*), `jira_update_issue` ✏️,
`jira_add_comment` ✏️, `jira_list_comments`, `jira_add_watcher` ✏️,
`jira_add_attachment` ✏️, `jira_delete_issue` 🛑

### Jira — search / metadata
`jira_search` (JQL, field selection, limit), `jira_list_projects`,
`jira_get_create_fields` (required fields per project + issue type — called before create),
`jira_list_issue_types`, `jira_list_components`, `jira_list_versions`

### Jira — workflow
`jira_list_transitions`, `jira_transition_issue` ✏️ (by status name, with optional
comment/resolution), `jira_assign_issue` ✏️, `jira_link_issues` ✏️,
`jira_link_to_confluence` ✏️ (remote link to a page), `jira_log_work` ✏️

### Jira — agile
`jira_list_boards`, `jira_list_sprints`, `jira_get_sprint_issues`,
`jira_move_to_sprint` ✏️, `jira_get_epic_issues`

### Users
`whoami` (both products: account, deployment, version, which products are configured),
`jira_search_users`, `confluence_search_users`

### Prompts
- `write_design_doc` — interview → outline → `confluence_write_doc` with the design template
- `write_release_notes` — Jira fixVersion issues → Confluence page
- `file_bug_from_failure` — takes an error/log excerpt (e.g. from Jenkins MCP) → `jira_create_issue`
- `plan_to_tickets` — Markdown plan → epic + stories via `jira_create_issues_bulk`
- `meeting_notes` — notes → Confluence page + action items as Jira tasks

### Resources (phase 4)
`confluence://{space}/{title}`, `jira://{issueKey}`

---

## 6. Core design rules

1. **Decorator by effect:** `@t.read`, `@t.write`, `@t.destructive` → read-only mode + MCP
   annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`).
2. **Markdown in, Markdown out.** The model never sees raw storage XHTML or ADF unless it asks
   (`format="storage"`). Unknown macros survive round-trips as opaque placeholders so updating a
   page never silently deletes a macro.
3. **Optimistic locking:** every page update sends `version.number + 1`; on 409 return
   "page changed since you read it — re-read and retry" instead of overwriting.
4. **Allow-lists in one place:** `check_space()` / `check_project()` in `_common.py`, called
   by every write tool.
5. **Field names, not IDs:** Jira custom fields resolved via a cached `/field` lookup; transitions
   resolved by name.
6. **Errors:** `AtlassianError` with status, Atlassian's `errorMessages` / `errors`, and a hint
   (missing permission, required field). Never leak tokens.
7. **Rate limits:** honour `Retry-After` on 429 (Cloud) with capped backoff.
8. **Bounded output:** page bodies truncated with a marker; search returns key fields only;
   pagination with `limit` and `truncated: true`.
9. **Untrusted content:** page and ticket text can contain prompt-injection; returned as data.
10. **Audit log:** every write logged (tool, target, result) to stderr / file, like siblings.

---

## 7. Roadmap

### Phase 0 — Bootstrap (≈2 days)
- [ ] Skeleton, `pyproject.toml`, ruff, pytest, CI, `CLAUDE.md`, templates
- [ ] `config.py`, `clients/base.py` (Cloud Basic + DC Bearer auth), errors
- [ ] Registrar + read-only + toolsets; `whoami` end-to-end with test
- **Exit:** `claude mcp add atlassian -- .venv/bin/atlassian-insights-mcp` connects, `whoami` works.

### Phase 1 — Read MVP, v0.1.0 (≈1 week)
- [ ] `formats/storage.py` storage → Markdown with golden-file tests
- [ ] Confluence read tools, `confluence_search`, `confluence_summarize_page`
- [ ] Jira read tools, `jira_search`, `jira_triage_issue`, `jira_my_work`

### Phase 2 — Page writer + tickets, v0.2.0 (≈1.5 weeks)
- [ ] Markdown → storage (tables, code, panels, TOC, status, Jira macro), ADF, wiki markup
- [ ] Page create/update/append/section-update with version checks; `confluence_write_doc` + templates
- [ ] Jira create/update/comment/transition/assign/link; `jira_get_create_fields`
- [ ] Allow-lists enforced + tested; prompts `write_design_doc`, `file_bug_from_failure`
- **Exit:** every write tool has a test asserting the exact request body.

### Phase 3 — Agile & bulk, v0.3.0 (≈1 week)
- [ ] Boards/sprints/epics, `jira_sprint_report`, `jira_create_issues_bulk`, `plan_to_tickets`
- [ ] Attachments (size-capped), `jira_link_to_confluence`, `write_release_notes`

### Phase 4 — Polish, v1.0.0
- [ ] Streamable HTTP, resources, PyPI (`uvx atlassian-insights-mcp`), Docker, MCP registry
- [ ] `docs/formatting.md`, demo, Jenkins/GitHub cross-links

---

## 8. Testing strategy

| Layer | How |
|-------|-----|
| Config | Cloud vs DC auth selection, missing product → tools not registered |
| Formats | MD → storage → MD round-trips; unknown macros preserved; ADF/wiki snapshots |
| Clients | auth headers per deployment, 409 version conflict, 429 retry, error mapping |
| Tools | `mcp.Client` against the server, Atlassian mocked with `respx`; assert request bodies |
| Safety | read-only hides writes; allow-lists refuse other spaces/projects |
| Live (manual) | `pytest -m live` against a sandbox space + project |

---

## 9. Security checklist

- Recommend a **dedicated bot account** with access only to the target spaces/projects.
- Read-only mode documented as the starting point.
- No admin tools; delete tools are 🛑 and Confluence delete goes to trash only.
- `.env.example` placeholders only — review `git diff --staged` before every commit
  (a real token leaked once in Jenkins MCP via `.env.example`).

---

## 10. GitHub repo setup

- **Repo:** `GowthamReddy-E/atlassian-insights-mcp`
- **Default branch:** `atlassian-mcp-main`; ruleset: PR required, 1 approval (admin bypass),
  required checks `test (3.11/3.12/3.13)`, squash merge only
- **Labels:** `type:bug`, `type:feature`, `type:docs`, `area:confluence`, `area:jira`, `area:formats`
- **Milestones:** `v0.1.0` … `v1.0.0`
