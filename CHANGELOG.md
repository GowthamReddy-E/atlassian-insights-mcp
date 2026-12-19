# Changelog

All notable changes to this project. The format follows [Keep a Changelog](https://keepachangelog.com/),
and versions follow [Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-19

### Added
- **34 tools** for Confluence and Jira, on Atlassian Cloud and Data Center:
  - Confluence page writer: `confluence_write_doc` (create-or-update by title),
    `confluence_update_section` (edit one heading's section, rest of the page untouched),
    create / update / append / labels / comments / search / delete, page templates.
  - Jira: get / search / create / update / comment / transition by status name / assign /
    link / delete, create-field metadata, `jira_create_issues_bulk` with epics and dependencies.
  - Insights: `confluence_summarize_page`, `jira_triage_issue`, `jira_my_work`.
- Markdown in and out: Markdown -> Confluence storage (code, panels, TOC, page links, status
  lozenges), Markdown -> Jira wiki markup, storage / HTML -> Markdown.
- **4 prompts**: `write_design_doc`, `meeting_notes`, `file_bug_from_failure`, `plan_to_tickets`.
- Read-only mode, write allow-lists for spaces and projects, toolsets with presets `writer`,
  `tickets`, `all`, audit log of every write, version-checked page updates, 429 retries.
- CI on Python 3.11–3.13 plus macOS and Windows; Dependabot; `requirements-lock.txt`.
