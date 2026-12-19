# Contributing

Thanks for helping improve Atlassian Insights MCP!

1. Fork and create a branch from `atlassian-mcp-main` (the default branch):
   `git checkout -b feat/my-feature`
2. Install dev deps: `pip install -e ".[dev]" -c requirements-lock.txt`
3. Make changes and add tests under `tests/` (tools: assert the exact request body)
4. Run `ruff check .` and `pytest`
5. Open a pull request into `atlassian-mcp-main` and fill in every section of the PR template
   (Fixes, Description, Root Cause, Test Case, Reviewers). The first line of the description is
   added to the PR title automatically, e.g. `Fixes: JIRA-123 --> feat: ...`

Please open an issue first for large changes. Conventions for tool names, decorators and
formats are in [CLAUDE.md](CLAUDE.md).

## Automated review

Every PR gets an automatic GitHub Copilot review that follows
[.github/copilot-instructions.md](.github/copilot-instructions.md), plus path-specific rules in
[.github/instructions/](.github/instructions/). Claude Code uses [CLAUDE.md](CLAUDE.md). Keep these
files up to date when project conventions change.
