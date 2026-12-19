---
applyTo: "tests/**"
---
# Test rules

- Never call a real Confluence or Jira: mock HTTP with `respx` (`@respx.mock`) against the test
  URLs in `tests/conftest.py` (`C` = Confluence, `J` = Jira).
- Test tools end to end through the MCP client: `call(...)`, `call_error(...)` and
  `tool_names(...)` in `tests/helpers.py` use `mcp.Client` against `server(...)`.
- Build settings with `make_settings(...)` (it passes `_env_file=None`), so a developer's local
  `.env` or environment variables can't leak in.
- Cloud API shapes are the default; for Data Center pass `atlassian_deployment="datacenter"` and a
  `*_token` PAT, and assert the v1 / Bearer request.
- For write tools, assert the exact request (path, query params, JSON body), not just that it
  succeeded. For errors, assert the helpful message reaches the client.
- Format changes need a test in `tests/test_formats.py` (Markdown -> storage / wiki, storage ->
  Markdown round trip, section edits keep the rest of the page byte-for-byte).
- No real credentials, site names, space keys or issue keys from real systems in fixtures.
