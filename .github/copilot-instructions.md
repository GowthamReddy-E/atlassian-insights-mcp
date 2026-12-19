# Review instructions: Atlassian Insights MCP server

Python 3.11+ MCP server (official MCP SDK v2, `MCPServer`) for Confluence page writing and Jira
tickets, on Atlassian Cloud and Data Center. Code: `src/atlassian_insights_mcp/`. Tests: `tests/`.
Default branch: `atlassian-mcp-main`.

## Block the PR (comment as must-fix) if you see
- **Secrets**: real site URLs, emails, API tokens or PATs in any file, especially `.env.example`,
  which must contain placeholders only (`https://your-site.atlassian.net`, `you@example.com`,
  `your-api-token`, `your-pat`). A `.env` file must never be committed.
- A tool that changes Confluence or Jira registered with `@t.read`. Anything that POSTs, PUTs or
  DELETEs must be `@t.write` / `@t.idempotent`; irreversible or high-impact actions (delete page,
  delete issue) must be `@t.destructive`.
- A write tool that does not call `check_space()` (Confluence) or `check_project()` (Jira) before
  sending the request: that bypasses `CONFLUENCE_ALLOWED_SPACES` / `JIRA_ALLOWED_PROJECTS`.
- Expected failures raised as plain `Exception`/`ValueError` inside tools. Use
  `atlassian_insights_mcp.clients.base.AtlassianError`; other exceptions are hidden from the model.
- Logging, returning or echoing tokens or the `Authorization` header.
- A page update that skips the version check (`update_page` sends `version + 1`), or that edits a
  page by converting it to Markdown and back: section edits must use `formats/sections.py` on the
  raw storage XHTML so macros are not lost.
- User input put into URLs without validation (issue keys go through `check_issue_key()`, project
  keys through `check_project_key()`), or raw HTML from Markdown passed through to Confluence.
- `verify=False` or TLS checks disabled by default (only via `ATLASSIAN_VERIFY_SSL=false`).
- Admin tools (space/project creation, permissions, user management).

## Also check
- Tool names follow `<product>_<verb>_<noun>` (`confluence_create_page`, `jira_transition_issue`).
- New tools have a clear docstring: the model reads it to choose the tool. Mention side effects,
  Markdown support and whether the action is reversible.
- Cloud vs Data Center differences live in `clients/`, which return the same shapes on both;
  tools must not branch on the deployment.
- Large outputs are bounded (`truncate()`, `limit` / `max_*` parameters). Never return unbounded
  page bodies, comment lists or search results.
- Text sent to Confluence goes through `markdown_to_storage`, to Jira through `markdown_to_wiki`;
  text shown to the model through `to_markdown`.
- Every new tool has a test in `tests/test_tools.py`, and behavior changes update `README.md`
  (tool tables, ✏️/🛑 markers, env vars) and `.env.example` when settings change.
- Python 3.11 compatible (CI runs 3.11–3.13): no 3.12+ only syntax; no `"` reused inside f-strings.
- Async all the way: no blocking `requests`/`time.sleep` in tools; use the shared clients.
  Independent requests must run via `gather_limited` (not sequential awaits in a loop).
- `ruff` rules pass (line length 100).

- `.github/workflows/ci.yml`: the `test` job's name/matrix is bound to required status checks;
  renaming it blocks every PR. Dependency changes: update `pyproject.toml` ranges and
  `requirements-lock.txt`.

## PR conventions
- The description follows the template: Fixes / Description / Root Cause / Test Case / Reviewers.
  Flag empty or placeholder sections.
- Commits: conventional style (`feat:`, `fix:`, `docs:`, `chore:`, `ci:`).
- Changes under `.github/workflows/` must not use `pull_request_target` (blocked on public repos)
  or check out and run PR code with write permissions.

Keep comments specific and actionable; skip pure style nits that ruff would catch.
