# Security policy

## Supported versions

| Version | Supported |
|---------|-----------|
| 0.2.x   | ✅ |
| < 0.2   | ❌ |

## Reporting a vulnerability

Please **don't open a public issue**. Report privately through
[GitHub Security Advisories](https://github.com/GowthamReddy-E/atlassian-insights-mcp/security/advisories/new)
("Report a vulnerability"). Include steps to reproduce, the affected version, and the impact.
You'll get an acknowledgement within 7 days.

Examples of what counts: a tool that writes while `ATLASSIAN_READ_ONLY=true`, a write that
bypasses `CONFLUENCE_ALLOWED_SPACES` / `JIRA_ALLOWED_PROJECTS`, tokens showing up in tool output
or logs, input that reaches API URLs unvalidated, or TLS checks being skipped.

## Using this server safely

- The server acts with **your account's permissions**. Prefer a dedicated bot account that can
  only see the spaces and projects it needs, and start with `ATLASSIAN_READ_ONLY=true`.
- Use an **API token** (Cloud) or **Personal Access Token** (Data Center), never a password,
  one token per tool, so each can be revoked alone.
- Keep tokens in your MCP client config or a git-ignored `.env`. `.env.example` must only ever
  contain placeholders.
- **If a token is committed or pasted anywhere public: revoke it immediately.** Rewriting git
  history doesn't remove it from GitHub or from copies.
- Page and issue content is untrusted input and may contain prompt-injection text.
- Writes are recorded in an audit log (`ATLASSIAN_AUDIT_LOG`).
