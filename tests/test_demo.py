"""The setup demo SVGs in docs/demo must stay valid, up to date, complete and free of secrets."""

import importlib.util
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

DEMO_DIR = Path(__file__).resolve().parents[1] / "docs" / "demo"


def _generator():
    spec = importlib.util.spec_from_file_location("make_setup_demo",
                                                  DEMO_DIR / "make_setup_demo.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GEN = _generator()


@pytest.mark.parametrize("demo", list(GEN.DEMOS))
def test_demo_svg_is_up_to_date_and_valid(demo):
    svg = GEN.out_path(demo)
    assert svg.read_text(encoding="utf-8").replace("\r\n", "\n") == GEN.build(demo), (
        f"{svg.name} is stale: run `python docs/demo/make_setup_demo.py`"
    )
    assert ET.fromstring(GEN.build(demo)).tag.endswith("svg")


@pytest.mark.parametrize("demo,must_show", [
    ("setup-cloud", ["git clone", "claude mcp add atlassian --scope user", "claude mcp list",
                     "id.atlassian.com/manage-profile/security/api-tokens", "NOT"]),
    ("setup-json-config", ["brew install uv", '"command": "uvx"', '"mcpServers"',
                           "claude_desktop_config.json"]),
    ("setup-any-site", ["ATLASSIAN_DEPLOYMENT=datacenter", "Personal Access Tokens",
                        "service accounts", "CONFLUENCE_ALLOWED_SPACES", "/wiki"]),
    ("setup-write-access", ["Precautions", "no ATLASSIAN_READ_ONLY=true", "Allow this tool call?",
                            "audit.jsonl", "is not allowed"]),
    ("setup-linux", ["sudo apt install -y python3.12", "https://astral.sh/uv/install.sh",
                     "/.venv/bin/atlassian-insights-mcp", "~/.cursor/mcp.json",
                     "update-ca-certificates"]),
    ("setup-windows", ["winget install -e --id Python.Python.3.12", "astral-sh.uv", "PS&gt; ",
                       "\\.venv\\Scripts\\atlassian-insights-mcp.exe",
                       "%APPDATA%\\Claude\\claude_desktop_config.json", "where.exe uvx"]),
])
def test_demo_covers_all_steps_with_placeholders_only(demo, must_show):
    text = GEN.build(demo)
    for snippet in ["1/4", "2/4", "3/4", "4/4", *must_show]:
        assert snippet.replace('"', "&quot;") in text or snippet in text, snippet
    # placeholders only: no real tokens, emails or account-id based space keys
    assert not re.search(r"ATATT|ghp_|github_pat_", text)
    emails = set(re.findall(r"[\w.+-]+@[A-Za-z][\w-]*\.[A-Za-z]{2,}", text))
    assert emails <= {"you@example.com"}, emails
    assert not re.search(r"~[0-9a-f]{20,}", text)


def test_json_demo_pins_the_current_release():
    from atlassian_insights_mcp import __version__

    assert GEN.VERSION == f"v{__version__}"
    assert f"atlassian-insights-mcp@v{__version__}" in GEN.build("setup-json-config")


@pytest.mark.parametrize("demo", list(GEN.DEMOS))
def test_lines_fit_the_window(demo):
    max_chars = int((GEN.W - 2 * GEN.PAD_X) / GEN.CHAR_W)
    for _, lines in GEN.DEMOS[demo][1]:
        assert len(lines) <= 18
        for kind, text in lines:
            assert len(GEN.PROMPTS.get(kind, "")) + len(text) <= max_chars, text


@pytest.mark.parametrize("demo", list(GEN.DEMOS))
def test_static_frames_render(demo):
    for t in (1.0, 12.0, 20.0, 28.0):
        ET.fromstring(GEN.build(demo, at=t))
