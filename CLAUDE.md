# Atlassian Insights MCP server

Python 3.11+ MCP server (MCP SDK v2 `MCPServer`, httpx, pydantic-settings, markdown-it-py,
beautifulsoup4) for Confluence page writing and Jira tickets: 34 tools plus 4 prompts.
Works with Atlassian Cloud and Data Center. Default branch: `atlassian-mcp-main`.

## Commands
- Setup: `python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]" -c requirements-lock.txt`
- Test: `.venv/bin/pytest -q`. Lint: `.venv/bin/ruff check .`
- Run (stdio): `.venv/bin/atlassian-insights-mcp` (reads `ATLASSIAN_*`, `CONFLUENCE_*`, `JIRA_*`)

## Layout
- `config.py`: settings, per-product auth (Cloud Basic / DC Bearer PAT); `server.py`: `create_server`
- `clients/base.py`: `AtlassianClient`, `AtlassianError`, retries, error mapping.
  `clients/confluence.py` (v2 on Cloud, v1 on DC) and `clients/jira.py` (REST v2 on both) return
  the same normalized shapes on both deployments, so tools never branch on deployment.
- `formats/storage.py` Markdown -> storage; `formats/to_markdown.py` storage/HTML -> Markdown
  (read only); `formats/wiki.py` Markdown -> Jira wiki; `formats/sections.py` heading-based edits
  on raw storage (never round-trip a page through Markdown to edit it).
- `docs/demo/make_setup_demo.py`: generates the README setup videos (SVG); rerun it after editing
  scenes, and bump its `VERSION` on release (`tests/test_demo.py` checks both). Placeholders only.
- `tools/<group>.py`: `register(t: Registrar)`; groups, presets and the product each group needs
  are in `tools/__init__.py`. `tools/insights.py`: one-call tools; `prompts.py`: prompts.

## Rules
- Tool names: `<product>_<verb>_<noun>` (`confluence_create_page`, `jira_transition_issue`);
  verbs get / list / search / create / update / append / add / remove / transition / delete.
- Pick the decorator by effect: `@t.read`, `@t.write`, `@t.idempotent` (safe to repeat),
  `@t.destructive`. Read-only mode relies on it. Raise `AtlassianError` for expected failures.
- Every write tool calls `check_space()` / `check_project()` before sending anything.
- Text in and out is Markdown; convert with `formats/`. Bound outputs (`truncate`, limits);
  fan out with `gather_limited`. Validate keys that go into URLs (`check_issue_key`).
- Every new tool: test in `tests/test_tools.py` asserting the request body + README table row.
- **Secrets:** `.env.example` placeholders only; never commit `.env`. Review `git diff --staged`
  before committing. Tests must not write to the real audit log (`tests/conftest.py`).
- CI job `test` is bound to required checks `test (3.11|3.12|3.13)`: never rename it or add
  matrix keys. Bump the version in `pyproject.toml` and `__init__.py`, add a CHANGELOG entry.
- Commits: title `Fixes: <user or Jira> --> <type>: <summary>` (conventional type: `feat:`,
  `fix:`, `docs:`, `ci:` ...); body `Fixes: ...`, then Description / Root Cause / Test Case /
  Reviewers. PRs into `atlassian-mcp-main` use the PR template; squash-merge keeps the PR title.
- Copilot review rules live in `.github/copilot-instructions.md` and `.github/instructions/`;
  update them when conventions change.
