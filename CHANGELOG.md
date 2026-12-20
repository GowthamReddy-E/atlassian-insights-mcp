# Changelog

All notable changes to this project. The format follows [Keep a Changelog](https://keepachangelog.com/),
and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Docs
- Linux and Windows setup videos (`setup-linux.svg`, `setup-windows.svg`) and a Linux vs Windows
  table in the README (install, virtualenv, server command, config file, company CA, audit log).

## [0.2.0] - 2026-12-20

32 of 34 tools and all 4 prompts have now run against a live Atlassian Cloud site (not called
directly: `confluence_create_page`, `confluence_update_page`, which use the same API calls as
`confluence_write_doc`). New in this round: `jira_create_issues_bulk` (epic + tasks with a "blocked by" link) and the prompts
`plan_to_tickets`, `file_bug_from_failure`, `write_design_doc`, `meeting_notes`.

### Added
- `tests/test_audit.py` (writes logged on success / failure / refusal, reads not logged, secrets
  masked, file mode 0600) and `tests/test_efficiency.py` (request budgets for the one-call tools,
  output-size budgets for pages, issues and search).
- Page bodies over 1,000,000 characters are refused before sending, with a hint to split the page.

### Fixed
- Configuration errors at startup print one readable message per problem (and exit code 2)
  instead of a Python traceback.
- Sprint names on Data Center (sent as `...Sprint@1a2b[...,name=Sprint 4,...]` strings) are
  parsed; the active sprint is preferred on both deployments.
- Audit log also masks arguments named like `authorization`, `cookie` or `bearer`.
- `meeting_notes` prompt no longer tells the model to pass `space=''` when no space is given
  (found in the live test); the default space is used.

## [0.1.1] - 2026-12-20

First run against a live Atlassian Cloud site: every read tool, and the write tools on a test
page and two test issues (create, write twice, section edit, append, comment, labels, create
issue, link, transition, update, assign, web link, delete).

### Fixed
- Personal space keys (`~5f1a2b3c...`) kept their case: they were upper-cased and "not found".
- `confluence_write_doc` re-writing identical content no longer creates a new version: the
  attributes Confluence adds on save (`ac:macro-id`, `ac:schema-version`, `ri:version-at-save`)
  are ignored when comparing.
- `jira_triage_issue` age and "days since update" honour the site's timezone offset
  (showed `-1` days).
- Internal Jira fields `Rank` and `Development` are no longer listed as custom fields.

### Docs
- `docs/auth.md`: step-by-step API token / Personal Access Token guide, setup, read-only to
  writes, rotating and revoking, troubleshooting.
- README quick start reorganised; JSON config no longer points at a tag that did not exist.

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
