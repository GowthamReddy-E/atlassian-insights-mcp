"""Generate the animated setup walkthroughs in docs/demo/ (one SVG per entry in DEMOS).
Pure Python, no dependencies; rerun after changing the scenes.

    python docs/demo/make_setup_demo.py                                   # writes all demos
    python docs/demo/make_setup_demo.py --demo setup-cloud --at 20 -o /tmp/f.svg  # static frame
"""

from __future__ import annotations

import argparse
from html import escape
from pathlib import Path

W, H = 900, 520
PAD_X, TOP, LINE_H = 24, 70, 22
CHAR_W = 8.6           # approx. width of one character; only used for the typing speed
FONT_SIZE = 14
TYPE_CPS = 38          # typing speed (chars/second)
OUT_GAP = 0.35         # pause before each output line
CODE_GAP = 0.12        # pause before each line of file content
SCENE_HOLD = 3.2       # time a finished scene stays on screen

COLORS = {"cmd": "#e6edf3", "prompt": "#3fb950", "out": "#8b949e", "ok": "#3fb950",
          "note": "#d2a8ff", "tool": "#79c0ff", "warn": "#e3b341", "dim": "#6e7681",
          "code": "#a5d6ff"}

# Each scene: (title, [(kind, text), ...]). kind "cmd" is typed after a "$ " prompt; "ask" is typed
# after "> "; everything else appears as output ("code" = file content).
# Placeholders only: your-site.atlassian.net, you@example.com, your-api-token. Never real values.
VERSION = "v0.2.0"  # keep in sync with the package version (tests/test_demo.py checks it)
REPO = "https://github.com/GowthamReddy-E/atlassian-insights-mcp"

TOKEN_SCENE = ("2/4  Create an Atlassian API token (Cloud)", [
    ("note", "# In the browser, logged in as the account the server should act as:"),
    ("note", "#   https://id.atlassian.com/manage-profile/security/api-tokens"),
    ("note", "#   Create API token  ->  name it 'claude-mcp'  ->  expiry  ->  Create  ->  Copy"),
    ("warn", "# Use the plain 'Create API token', NOT 'Create API token with scopes'."),
    ("dim", ""),
    ("note", "# One token works for Confluence AND Jira on the same site."),
    ("warn", "# Keep it secret: never commit it, never paste it in a chat. Revoke it on the same page."),
])

CLOUD_SCENES = [
    ("1/4  Install (Python 3.11+)", [
        ("cmd", f"git clone {REPO}.git"),
        ("cmd", "cd atlassian-insights-mcp"),
        ("cmd", "python3.12 -m venv .venv"),
        ("cmd", ".venv/bin/pip install -e ."),
        ("ok", "Successfully installed atlassian-insights-mcp-0.2.0"),
    ]),
    TOKEN_SCENE,
    ("3/4  Register with Claude Code (read-only to start)", [
        ("cmd", "claude mcp add atlassian --scope user \\"),
        ("cont", "    -e CONFLUENCE_URL=https://your-site.atlassian.net/wiki \\"),
        ("cont", "    -e JIRA_URL=https://your-site.atlassian.net \\"),
        ("cont", "    -e ATLASSIAN_EMAIL=you@example.com \\"),
        ("cont", "    -e ATLASSIAN_API_TOKEN=your-api-token \\"),
        ("cont", "    -e ATLASSIAN_READ_ONLY=true \\"),
        ("cont", '    -- "$(pwd)/.venv/bin/atlassian-insights-mcp"'),
        ("out", "Added stdio MCP server atlassian to user config"),
        ("cmd", "claude mcp list"),
        ("ok", "atlassian: ~/atlassian-insights-mcp/.venv/bin/atlassian-insights-mcp - ✔ Connected"),
    ]),
    ("4/4  Ask Claude (new session, any folder)", [
        ("cmd", "claude"),
        ("ask", "Summarize the 'Q1 plan' page in ENG and tell me which tickets are still open"),
        ("tool", "● atlassian - confluence_summarize_page (space: \"ENG\", title: \"Q1 plan\")"),
        ("out", "  ⎿  9 sections, 3 comments, mentions PLAT-12, PLAT-15, PLAT-21"),
        ("cmd2", "The plan covers the login rewrite and the new audit log. Still open:"),
        ("cmd2", "PLAT-15 (In Progress, Ann) and PLAT-21 (To Do, unassigned)."),
        ("dim", ""),
        ("dim", "Tip: /mcp__atlassian__write_design_doc and /mcp__atlassian__file_bug_from_failure"),
    ]),
]

JSON_SCENES = [
    ("1/4  Install uv once (runs the server without cloning)", [
        ("cmd", "brew install uv"),
        ("dim", "# Linux / Windows: see https://docs.astral.sh/uv/getting-started/installation/"),
        ("cmd", "uvx --version"),
        ("ok", "uvx 0.14.0"),
    ]),
    TOKEN_SCENE,
    ("3/4  Paste this into your client's MCP config file", [
        ("note", "# Claude Desktop (macOS): ~/Library/Application Support/Claude/claude_desktop_config.json"),
        ("code", "{"),
        ("code", '  "mcpServers": {'),
        ("code", '    "atlassian": {'),
        ("code", '      "command": "uvx",'),
        ("code", '      "args": ["--from",'),
        ("code", f'               "git+{REPO}@{VERSION}",'),
        ("code", '               "atlassian-insights-mcp"],'),
        ("code", '      "env": {'),
        ("code", '        "CONFLUENCE_URL": "https://your-site.atlassian.net/wiki",'),
        ("code", '        "JIRA_URL": "https://your-site.atlassian.net",'),
        ("code", '        "ATLASSIAN_EMAIL": "you@example.com",'),
        ("code", '        "ATLASSIAN_API_TOKEN": "your-api-token",'),
        ("code", '        "ATLASSIAN_READ_ONLY": "true"'),
        ("code", "      }"),
        ("code", "    }"),
        ("code", "  }"),
        ("code", "}"),
    ]),
    ("4/4  Restart the client and check", [
        ("note", "# Save, then fully quit and reopen the app (Claude Desktop: Cmd+Q)."),
        ("note", "# First start downloads the server (~25 s); later starts are instant."),
        ("note", "# The same JSON works in Cursor (~/.cursor/mcp.json) and Claude Code (.mcp.json):"),
        ("cmd", "claude mcp list"),
        ("ok", f"atlassian: uvx --from git+.../atlassian-insights-mcp@{VERSION} ... - ✔ Connected"),
        ("ask", "What Jira work do I have?"),
        ("tool", "● atlassian - jira_my_work ()"),
        ("cmd2", "3 assigned to you: PLAT-15 In Progress, PLAT-18 and PLAT-21 To Do."),
    ]),
]

ANY_SITE_SCENES = [
    ("1/4  Works with any Atlassian site: only these values change", [
        ("note", "# Atlassian Cloud (address ends in .atlassian.net):"),
        ("code", "CONFLUENCE_URL=https://<your-site>.atlassian.net/wiki     # note the /wiki"),
        ("code", "JIRA_URL=https://<your-site>.atlassian.net"),
        ("code", "ATLASSIAN_EMAIL=<your login email on that site>"),
        ("code", "ATLASSIAN_API_TOKEN=<an API token of that account>"),
        ("dim", ""),
        ("note", "# Only Confluence or only Jira? Leave the other URL out; its tools are not loaded."),
    ]),
    ("2/4  Data Center / Server (self-hosted): two more settings", [
        ("code", "ATLASSIAN_DEPLOYMENT=datacenter"),
        ("code", "CONFLUENCE_URL=https://confluence.your-company.com     # no /wiki"),
        ("code", "JIRA_URL=https://jira.your-company.com"),
        ("code", "CONFLUENCE_TOKEN=<Confluence Personal Access Token>"),
        ("code", "JIRA_TOKEN=<Jira Personal Access Token>"),
        ("note", "# Tokens: avatar -> Profile -> Personal Access Tokens (Confluence 7.9+, Jira 8.14+)"),
        ("note", "# Internal server? Connect the VPN; company CA: ATLASSIAN_CA_BUNDLE=/path/ca.pem"),
    ]),
    ("3/4  Company site? Check with your Atlassian admin first", [
        ("warn", "# - Are API tokens allowed? (Atlassian Guard can block them for managed accounts)"),
        ("warn", "# - Whose account? Each person's own token (recommended), or a bot user"),
        ("warn", "#   (e.g. mcp-bot) that can only see the spaces / projects it needs"),
        ("warn", "# - Atlassian 'service accounts' (scoped tokens via api.atlassian.com): not supported yet"),
        ("dim", ""),
        ("note", "# Personal spaces have case-sensitive keys like '~5f1a2b3c...': copy them exactly."),
    ]),
    ("4/4  Limit where it can write, then check", [
        ("code", "ATLASSIAN_READ_ONLY=true                    # start here: nothing can change"),
        ("code", "CONFLUENCE_ALLOWED_SPACES=ENG,DEVOPS        # later: writes only in these spaces"),
        ("code", "JIRA_ALLOWED_PROJECTS=PLAT                  # ...and these projects"),
        ("cmd", "claude mcp list"),
        ("ok", "atlassian: ... - ✔ Connected"),
        ("ask", "run whoami on the atlassian server"),
        ("tool", "● atlassian - whoami ()"),
        ("out", "  ⎿  deployment: cloud, read_only: true, confluence + jira user: Your Name"),
    ]),
]

WRITE_SCENES = [
    ("1/4  Decide what to enable (read-only is the safe default)", [
        ("note", "# Without ATLASSIAN_READ_ONLY=true, tools that CHANGE Confluence / Jira load too:"),
        ("note", "#   write pages, edit sections, comment, create / update / transition / delete issues"),
        ("warn", "# Precautions:"),
        ("warn", "#   - allow-list where writes may go (CONFLUENCE_ALLOWED_SPACES, JIRA_ALLOWED_PROJECTS)"),
        ("warn", "#   - use an account that can only edit what it should"),
        ("warn", "#   - never 'always allow' delete tools; read each request before approving"),
        ("warn", "#   - try it on a sandbox space / project first"),
    ]),
    ("2/4  Register with writes, limited to one space and one project", [
        ("cmd", "claude mcp remove atlassian --scope user"),
        ("cmd", "claude mcp add atlassian --scope user \\"),
        ("cont", "    -e CONFLUENCE_URL=https://your-site.atlassian.net/wiki \\"),
        ("cont", "    -e JIRA_URL=https://your-site.atlassian.net \\"),
        ("cont", "    -e ATLASSIAN_EMAIL=you@example.com \\"),
        ("cont", "    -e ATLASSIAN_API_TOKEN=your-api-token \\"),
        ("cont", "    -e CONFLUENCE_ALLOWED_SPACES=ENG -e JIRA_ALLOWED_PROJECTS=PLAT \\"),
        ("cont", '    -- "$(pwd)/.venv/bin/atlassian-insights-mcp"'),
        ("dim", "# note: no ATLASSIAN_READ_ONLY=true"),
    ]),
    ("3/4  Claude writes Markdown; the server makes real Confluence pages", [
        ("ask", "Write a runbook for the payments API in ENG under 'Runbooks'"),
        ("tool", "● atlassian - confluence_get_template (name: \"runbook\")"),
        ("tool", "● atlassian - confluence_write_doc (title: \"Payments API runbook\", space: \"ENG\")"),
        ("warn", "  Allow this tool call?   1. Yes   2. No"),
        ("cmd2", "  > 1. Yes"),
        ("ok", "  ⎿  action: created, version 1 (panels, code blocks, table, TOC)"),
        ("ask", "Move PLAT-15 to In Review with a comment"),
        ("tool", "● atlassian - jira_transition_issue (key: \"PLAT-15\", status: \"In Review\")"),
        ("ok", "  ⎿  PLAT-15: In Progress -> In Review"),
    ]),
    ("4/4  Check the audit log (and what is refused)", [
        ("cmd", "tail -1 ~/.atlassian-insights-mcp/audit.jsonl"),
        ("out", '{"ts": "2026-12-20T10:15:02+00:00", "tool": "jira_transition_issue",'),
        ("out", ' "args": {"key": "PLAT-15", "status": "In Review"}, "outcome": "ok", ...}'),
        ("dim", ""),
        ("ask", "Comment on OPS-3"),
        ("out", "  ⎿  Writing to Jira project 'OPS' is not allowed (JIRA_ALLOWED_PROJECTS=PLAT)."),
        ("note", "# Back to safe mode: re-register with -e ATLASSIAN_READ_ONLY=true"),
    ]),
]

JSON_BLOCK = [
    ("code", "{"),
    ("code", '  "mcpServers": {'),
    ("code", '    "atlassian": {'),
    ("code", '      "command": "uvx",'),
    ("code", '      "args": ["--from",'),
    ("code", f'               "git+{REPO}@{VERSION}",'),
    ("code", '               "atlassian-insights-mcp"],'),
    ("code", '      "env": {'),
    ("code", '        "CONFLUENCE_URL": "https://your-site.atlassian.net/wiki",'),
    ("code", '        "JIRA_URL": "https://your-site.atlassian.net",'),
    ("code", '        "ATLASSIAN_EMAIL": "you@example.com",'),
    ("code", '        "ATLASSIAN_API_TOKEN": "your-api-token",'),
    ("code", '        "ATLASSIAN_READ_ONLY": "true"'),
    ("code", "      }"),
    ("code", "    }"),
    ("code", "  }"),
    ("code", "}"),
]

LINUX_SCENES = [
    ("1/4  Install Python 3.11+, git and uv (Linux)", [
        ("cmd", "sudo apt install -y python3.12 python3.12-venv git"),
        ("dim", "# Fedora / RHEL: sudo dnf install -y python3.12 git    older distros: uv python install 3.12"),
        ("cmd", "curl -LsSf https://astral.sh/uv/install.sh | sh"),
        ("cmd", "uvx --version"),
        ("ok", "uvx 0.14.0"),
        ("dim", ""),
        ("note", "# API token: https://id.atlassian.com/manage-profile/security/api-tokens"),
        ("note", "#   'Create API token' (not 'with scopes')  ->  copy it"),
    ]),
    ("2/4  Option A: clone + claude mcp add", [
        ("cmd", f"git clone {REPO}.git"),
        ("cmd", "cd atlassian-insights-mcp"),
        ("cmd", "python3.12 -m venv .venv && .venv/bin/pip install -e ."),
        ("cmd", "claude mcp add atlassian --scope user \\"),
        ("cont", "    -e CONFLUENCE_URL=https://your-site.atlassian.net/wiki \\"),
        ("cont", "    -e JIRA_URL=https://your-site.atlassian.net \\"),
        ("cont", "    -e ATLASSIAN_EMAIL=you@example.com \\"),
        ("cont", "    -e ATLASSIAN_API_TOKEN=your-api-token \\"),
        ("cont", "    -e ATLASSIAN_READ_ONLY=true \\"),
        ("cont", '    -- "$(pwd)/.venv/bin/atlassian-insights-mcp"'),
        ("out", "Added stdio MCP server atlassian to user config"),
    ]),
    ("3/4  Option B: JSON config, no clone (Cursor, Claude Code .mcp.json)", [
        ("note", "# Cursor: ~/.cursor/mcp.json        Claude Code: .mcp.json in your project"),
        *JSON_BLOCK,
    ]),
    ("4/4  Check it and ask a question", [
        ("cmd", "claude mcp list"),
        ("ok", "atlassian: ~/atlassian-insights-mcp/.venv/bin/atlassian-insights-mcp - ✔ Connected"),
        ("note", "# Data Center with a company CA? Add it to the system trust store once:"),
        ("note", "#   sudo cp company-ca.crt /usr/local/share/ca-certificates/ && sudo update-ca-certificates"),
        ("note", "# Audit log of writes: ~/.atlassian-insights-mcp/audit.jsonl"),
        ("ask", "What Jira work do I have?"),
        ("tool", "● atlassian - jira_my_work ()"),
    ]),
]

WINDOWS_SCENES = [
    ("1/4  Install Python 3.11+, git and uv (Windows, PowerShell)", [
        ("ps", "winget install -e --id Python.Python.3.12"),
        ("ps", "winget install -e --id Git.Git"),
        ("ps", "winget install -e --id astral-sh.uv"),
        ("dim", "# open a new PowerShell window so the new commands are on PATH"),
        ("ps", "py -3.12 --version"),
        ("ok", "Python 3.12.10"),
        ("dim", ""),
        ("note", "# API token: https://id.atlassian.com/manage-profile/security/api-tokens"),
        ("note", "#   'Create API token' (not 'with scopes')  ->  copy it"),
    ]),
    ("2/4  Option A: clone + claude mcp add", [
        ("ps", f"git clone {REPO}.git"),
        ("ps", "cd atlassian-insights-mcp"),
        ("ps", "py -3.12 -m venv .venv; .venv\\Scripts\\pip install -e ."),
        ("ps", "claude mcp add atlassian --scope user `"),
        ("cont", "    -e CONFLUENCE_URL=https://your-site.atlassian.net/wiki `"),
        ("cont", "    -e JIRA_URL=https://your-site.atlassian.net `"),
        ("cont", "    -e ATLASSIAN_EMAIL=you@example.com `"),
        ("cont", "    -e ATLASSIAN_API_TOKEN=your-api-token `"),
        ("cont", "    -e ATLASSIAN_READ_ONLY=true `"),
        ("cont", '    -- "$PWD\\.venv\\Scripts\\atlassian-insights-mcp.exe"'),
        ("out", "Added stdio MCP server atlassian to user config"),
    ]),
    ("3/4  Option B: JSON config, no clone (Claude Desktop, Cursor)", [
        ("note", "# Claude Desktop: %APPDATA%\\Claude\\claude_desktop_config.json"),
        *JSON_BLOCK,
    ]),
    ("4/4  Restart the app, check it and ask", [
        ("note", "# Cursor: same JSON in %USERPROFILE%\\.cursor\\mcp.json"),
        ("note", "# Fully quit the app (tray icon -> Quit) and start it again."),
        ("note", "# App can't find uvx? Run  where.exe uvx  and put that full path in \"command\" (use \\\\ in JSON)."),
        ("ps", "claude mcp list"),
        ("ok", "atlassian: ...\\.venv\\Scripts\\atlassian-insights-mcp.exe - ✔ Connected"),
        ("note", "# Audit log of writes: %USERPROFILE%\\.atlassian-insights-mcp\\audit.jsonl"),
        ("ask", "What Jira work do I have?"),
        ("tool", "● atlassian - jira_my_work ()"),
    ]),
]

# file stem -> (window title, scenes)
DEMOS = {
    "setup-cloud": ("Atlassian MCP: clone + claude mcp add (Cloud)", CLOUD_SCENES),
    "setup-json-config": ("Atlassian MCP: JSON config, no clone (uvx)", JSON_SCENES),
    "setup-any-site": ("Atlassian MCP: any Atlassian site (Cloud, Data Center, company)",
                       ANY_SITE_SCENES),
    "setup-write-access": ("Atlassian MCP: turning on writes (with allow-lists)", WRITE_SCENES),
    "setup-linux": ("Atlassian MCP on Linux", LINUX_SCENES),
    "setup-windows": ("Atlassian MCP on Windows (PowerShell)", WINDOWS_SCENES),
}


TYPED = ("cmd", "ask", "cont", "ps")
PROMPTS = {"cmd": "$ ", "ask": "> ", "ps": "PS> "}


def timeline(scenes: list) -> tuple[list[dict], float]:
    """Compute start/end times of every line and scene."""
    items, t = [], 0.6
    for si, (title, lines) in enumerate(scenes):
        scene_start, y = t, TOP
        scene_items = [{"kind": "title", "text": title, "scene": si, "y": H - 22,
                        "start": scene_start, "type_end": scene_start}]
        for kind, text in lines:
            typed = kind in TYPED
            start = t + (0.25 if typed else CODE_GAP if kind == "code" else OUT_GAP)
            dur = len(text) / TYPE_CPS if typed else 0
            scene_items.append({"kind": kind, "text": text, "scene": si, "y": y,
                                "start": start, "type_end": start + dur})
            t = start + dur + (0.15 if kind == "cont" else 0.3 if typed else 0.1)
            y += LINE_H
        t += SCENE_HOLD
        for it in scene_items:
            it["end"] = t
        items += scene_items
        t += 0.4  # blank screen between scenes
    return items, t


def line_svg(it: dict, idx: int) -> tuple[str, str]:
    """Return (defs, body) for one line."""
    kind, text, y = it["kind"], it["text"], it["y"]
    if kind == "title":
        body = (f'<text x="{W / 2}" y="{y}" text-anchor="middle" class="t title">'
                f'{escape(text)}</text>')
        return "", body
    prefix = PROMPTS.get(kind, "")
    color = COLORS.get({"cont": "cmd", "ask": "cmd", "cmd2": "cmd", "ps": "cmd"}.get(kind, kind), COLORS["cmd"])
    parts = []
    if prefix:
        pc = COLORS["prompt"] if kind in ("cmd", "ps") else COLORS["tool"]
        parts.append(f'<tspan fill="{pc}">{escape(prefix)}</tspan>')
    parts.append(f'<tspan fill="{color}">{escape(text)}</tspan>')
    if kind not in TYPED:  # output appears at once: no clip, so no font can ever cut it off
        return "", f'<text x="{PAD_X}" y="{y}" class="t l{idx}">{"".join(parts)}</text>'
    # Typed lines are revealed by a growing clip at ~CHAR_W per character, which opens to the full
    # window width when typing ends, so wider fonts are never truncated.
    clip = (f'<clipPath id="c{idx}"><rect class="r{idx}" x="{PAD_X - 2}" y="{y - 16}" height="22" '
            f'width="{W}"/></clipPath>')
    body = f'<text x="{PAD_X}" y="{y}" class="t l{idx}" clip-path="url(#c{idx})">{"".join(parts)}</text>'
    return clip, body


def build(demo: str, at: float | None = None) -> str:
    window_title, scenes = DEMOS[demo]
    items, total = timeline(scenes)
    defs, bodies, css = [], [], []

    def p(seconds: float) -> str:  # time -> keyframe percentage of the loop
        return f"{100 * seconds / total:.3f}%"

    for i, it in enumerate(items):
        d, b = line_svg(it, i)
        typed = it["kind"] in TYPED
        prefix_chars = len(PROMPTS.get(it["kind"], ""))
        full = (prefix_chars + len(it["text"])) * CHAR_W + 4  # end of typing (approx.)
        if at is not None:  # static frame
            if not (it["start"] <= at < it["end"]):
                continue
            if typed and at < it["type_end"]:
                frac = (at - it["start"]) / max(it["type_end"] - it["start"], 1e-6)
                d = d.replace(f'width="{W}"', f'width="{prefix_chars * CHAR_W + frac * (full - prefix_chars * CHAR_W):.1f}"')
            defs.append(d)
            bodies.append(b)
            continue
        defs.append(d)
        bodies.append(b)
        css.append(f"@keyframes v{i}{{0%,{p(it['start'] - 0.001)}{{opacity:0}}{p(it['start'])},"
                   f"{p(it['end'] - 0.001)}{{opacity:1}}{p(it['end'])},100%{{opacity:0}}}}"
                   f".l{i}{{opacity:0;animation:v{i} {total:.2f}s linear infinite}}")
        if typed:
            w0 = prefix_chars * CHAR_W
            css.append(f"@keyframes w{i}{{0%,{p(it['start'])}{{width:{w0:.1f}px}}"
                       f"{p(it['type_end'] - 0.001)}{{width:{full:.1f}px}}"
                       f"{p(it['type_end'])},100%{{width:{W}px}}}}"
                       f".r{i}{{animation:w{i} {total:.2f}s linear infinite}}")
    style = (
        ".t{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,'Liberation Mono',monospace;"
        f"font-size:{FONT_SIZE}px;white-space:pre}}"
        ".title{fill:#e6edf3;font-weight:600;font-size:15px}" + "".join(css)
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="Animated walkthrough: {escape(window_title)}">
<title>{escape(window_title)}: {escape(" / ".join(t for t, _ in scenes))}</title>
<style>{style}</style>
<defs>{"".join(defs)}</defs>
<rect width="{W}" height="{H}" rx="10" fill="#0d1117"/>
<rect width="{W}" height="36" rx="10" fill="#161b22"/><rect y="26" width="{W}" height="10" fill="#161b22"/>
<circle cx="22" cy="18" r="6" fill="#ff5f57"/><circle cx="42" cy="18" r="6" fill="#febc2e"/><circle cx="62" cy="18" r="6" fill="#28c840"/>
<text x="{W / 2}" y="23" text-anchor="middle" class="t" fill="#8b949e" style="font-size:13px">{escape(window_title)}</text>
<rect x="0" y="{H - 44}" width="{W}" height="44" fill="#161b22"/><rect x="0" y="{H - 44}" width="{W}" height="1" fill="#30363d"/>
{chr(10).join(bodies)}
</svg>
"""


def out_path(demo: str) -> Path:
    return Path(__file__).with_name(f"{demo}.svg")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", choices=list(DEMOS), help="only this demo (default: all)")
    ap.add_argument("--at", type=float, help="write a static frame at this time (seconds)")
    ap.add_argument("-o", "--out", help="output file (with --demo)")
    a = ap.parse_args()
    for demo in [a.demo] if a.demo else DEMOS:
        out = Path(a.out) if a.out and a.demo else out_path(demo)
        out.write_text(build(demo, a.at), encoding="utf-8")
        _, total = timeline(DEMOS[demo][1])
        print(f"wrote {out} ({out.stat().st_size} bytes, loop {total:.1f}s)")
