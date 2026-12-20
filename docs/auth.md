# Credentials: API tokens and Personal Access Tokens

The server signs in to Confluence and Jira **as you** (or as a bot account you create), with the
same permissions you have in the browser. Which credential you need depends on where your site runs:

| Your site | Example URL | Credential | Settings |
|---|---|---|---|
| **Atlassian Cloud** | `https://your-site.atlassian.net` | Account email + **API token** | `ATLASSIAN_EMAIL`, `ATLASSIAN_API_TOKEN` |
| **Data Center / Server** (self-hosted) | `https://confluence.your-company.com` | **Personal Access Token** per product | `CONFLUENCE_TOKEN`, `JIRA_TOKEN` |

Not sure? If the address ends in `.atlassian.net`, it's Cloud.

---

## Atlassian Cloud

### 1. Create the API token

1. Open **https://id.atlassian.com/manage-profile/security/api-tokens** and log in with the
   account the server should act as.
2. Click **Create API token**.
   - Use the plain **Create API token** button, **not "Create API token with scopes"**. Scoped
     tokens only work through Atlassian's `api.atlassian.com` gateway, which this server does not
     use yet; with a scoped token every request fails with 401.
3. Give it a name you will recognise later, e.g. `claude-mcp`, and pick an expiry date
   (Atlassian allows up to one year).
4. Click **Create**, then **Copy**. The token is shown **only once**; if you lose it, create a
   new one.

One token works for **both** Confluence and Jira on the same site. Create a separate token per
tool or machine, so you can revoke one without breaking the others.

### 2. Find your URLs and space key

| Setting | Value | Example |
|---|---|---|
| `CONFLUENCE_URL` | your site + `/wiki` | `https://your-site.atlassian.net/wiki` |
| `JIRA_URL` | your site, no path | `https://your-site.atlassian.net` |
| `ATLASSIAN_EMAIL` | the email you log in with | `you@example.com` |
| `CONFLUENCE_DEFAULT_SPACE` (optional) | the part after `/spaces/` in a page URL | `ENG` |

For a page at `https://your-site.atlassian.net/wiki/spaces/ENG/pages/123/My+Page`, the space key
is `ENG` and the page id is `123`.

**Personal spaces** have keys like `~5f1a2b3c4d5e6f70a1b2...` (a `~` followed by your account id).
They are case-sensitive and must be copied exactly, including the `~`. In a shell, quote them:
`CONFLUENCE_DEFAULT_SPACE='~5f1a2b3c...'`.

If your site has no Jira, leave `JIRA_URL` out; only the Confluence tools are loaded (and the
other way round).

### 3. Check the token works (optional)

```bash
curl -s -u 'you@example.com:YOUR_TOKEN' \
  https://your-site.atlassian.net/wiki/rest/api/user/current | head -c 300; echo
```

You should see your `displayName`. A `401` means the email or token is wrong (or it is a scoped
token); see [Troubleshooting](#troubleshooting).

### 4. Register the server

Run this in **your own terminal** (so the token does not end up in a chat or a shared log):

```bash
cd atlassian-insights-mcp            # the cloned repo, with .venv installed
claude mcp add atlassian --scope user \
  -e CONFLUENCE_URL=https://your-site.atlassian.net/wiki \
  -e JIRA_URL=https://your-site.atlassian.net \
  -e ATLASSIAN_EMAIL=you@example.com \
  -e ATLASSIAN_API_TOKEN=YOUR_TOKEN \
  -e ATLASSIAN_READ_ONLY=true \
  -- "$(pwd)/.venv/bin/atlassian-insights-mcp"
claude mcp list                      # atlassian: ... ✔ Connected
```

`--scope user` makes it available in every project. Claude Code stores the settings in
`~/.claude.json` on your machine; keep that file private.

Then start a new Claude Code session and ask *"run whoami on the atlassian server"*.

---

## Data Center / Server

1. In Confluence, click your avatar → **Settings** (or **Profile**) → **Personal Access Tokens**
   → **Create token**. Name it, set an expiry, and copy it (shown once).
2. Do the same in Jira: avatar → **Profile** → **Personal Access Tokens** → **Create token**.
   Confluence and Jira each need their own token.
3. Register:

```bash
claude mcp add atlassian --scope user \
  -e ATLASSIAN_DEPLOYMENT=datacenter \
  -e CONFLUENCE_URL=https://confluence.your-company.com -e CONFLUENCE_TOKEN=YOUR_CONFLUENCE_PAT \
  -e JIRA_URL=https://jira.your-company.com -e JIRA_TOKEN=YOUR_JIRA_PAT \
  -e ATLASSIAN_READ_ONLY=true \
  -- "$(pwd)/.venv/bin/atlassian-insights-mcp"
```

Personal Access Tokens need Confluence 7.9+ / Jira 8.14+. Internal servers often need the VPN,
and a company certificate: the OS trust store is used by default; otherwise set
`ATLASSIAN_CA_BUNDLE=/path/to/company-ca.pem`.

---

## Going from read-only to writing

Start with `ATLASSIAN_READ_ONLY=true`: only reading tools are loaded, so nothing can change.
When you are happy, allow writes **only where you want them**:

```bash
claude mcp remove atlassian --scope user
claude mcp add atlassian --scope user \
  ...same -e lines as before, without ATLASSIAN_READ_ONLY... \
  -e CONFLUENCE_ALLOWED_SPACES='ENG,~5f1a2b3c...' \
  -e JIRA_ALLOWED_PROJECTS=PLAT \
  -- "$(pwd)/.venv/bin/atlassian-insights-mcp"
```

Writes to any other space or project are refused, and every write is logged to
`~/.atlassian-insights-mcp/audit.jsonl`.

## Rotating and revoking

- **Revoke** a token at https://id.atlassian.com/manage-profile/security/api-tokens (Cloud) or in
  your profile's Personal Access Tokens page (Data Center). It stops working immediately.
- **Rotate**: create the new token, then `claude mcp remove atlassian --scope user` and add it
  again with the new value; then revoke the old token.
- **If a token was pasted anywhere public** (chat, issue, commit, screenshot): revoke it right
  away. Deleting the message or rewriting git history does not make it safe again.
- Never put a real token in `.env.example` or any committed file. A local `.env` is git-ignored.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `401 (check ATLASSIAN_EMAIL / ATLASSIAN_API_TOKEN ...)` | Wrong email or token, a token with scopes, or an expired / revoked token. Create a plain API token. |
| `403 (the account lacks permission for this)` | The account can't see or edit that space / project. Check permissions in the browser with the same account. |
| `Confluence space 'X' not found` | Space key typo, or a personal space key with wrong case / missing `~`. |
| `404` on every Confluence call | `CONFLUENCE_URL` is missing `/wiki` (Cloud). |
| `Cannot reach ... check that your VPN is connected` | Internal Data Center server: connect the VPN. |
| `TLS certificate ... is not trusted` | Install the company CA in the OS, or set `ATLASSIAN_CA_BUNDLE`. |
| `claude mcp list` shows ✘ Failed | Run the command after `--` yourself to see the error, e.g. a missing `CONFLUENCE_URL`. |
