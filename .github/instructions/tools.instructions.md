---
applyTo: "src/atlassian_insights_mcp/tools/**"
---
# Tool module rules

- Each module exposes `register(t: Registrar)`. New modules must be added to `TOOLSETS` in
  `tools/__init__.py` with the product they need (the key is the `ATLASSIAN_TOOLSETS` group name).
- Name tools `<product>_<verb>_<noun>`; verbs: get, list, search, create, update, append, add,
  remove, transition, delete.
- Choose the decorator by effect, not by HTTP method:
  - `@t.read`: no side effects.
  - `@t.write`: changes that can be undone (create page, comment, transition, assign).
  - `@t.idempotent`: writes that are safe to repeat (create-or-update by title).
  - `@t.destructive`: irreversible or high-impact (delete page, delete issue).
  Read-only mode (`ATLASSIAN_READ_ONLY=true`) hides every non-read tool; a wrong decorator breaks
  that safety guarantee.
- Every write calls `check_space()` / `check_project()` before the first write request.
- Get clients with `confluence_from(ctx)` / `jira_from(ctx)`. Do not branch on Cloud vs Data
  Center in tools; add a method to the client instead.
- Inputs and outputs are Markdown: convert with `formats/` (`markdown_to_storage`,
  `markdown_to_wiki`, `to_markdown`). Edit page sections with `formats/sections.py`.
- Raise `AtlassianError` with a helpful message on bad input (list valid options when you can,
  e.g. available transitions or headings).
- Return JSON-serializable dicts/lists with only useful fields; `compact()` drops empty values
  automatically. Bound text with `truncate()`.
- Docstrings are user-facing for the model: say what it returns, and for write/destructive tools
  what changes and whether it's reversible.
