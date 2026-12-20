"""Audit log: every write is recorded (success and failure), reads are not, secrets are masked."""

import json
import os
import stat
import sys

import httpx
import respx

from atlassian_insights_mcp.audit import AuditLog, redact
from tests.conftest import J
from tests.helpers import call, call_error


def entries(path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_redact_masks_secrets_and_hashes_long_values():
    out = redact({"api_token": "abc", "nested": {"password": "p"}, "body": "x" * 600,
                  "labels": ["a"]})
    assert out["api_token"] == "***" and out["nested"]["password"] == "***"
    assert out["body"].startswith("<600 chars, sha256:") and out["labels"] == ["a"]


def test_file_is_private(tmp_path):
    path = tmp_path / "sub" / "audit.jsonl"
    AuditLog(str(path), "https://x", "me").record("t", {}, outcome="ok", duration_ms=1)
    if sys.platform != "win32":  # Windows has no POSIX permission bits
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert entries(path)[0]["sites"] == "https://x"


def test_off_writes_no_file(tmp_path):
    log = AuditLog("off", "https://x", None)
    assert log.path is None
    assert log.record("t", {}, outcome="ok", duration_ms=1)["user"] == "anonymous"


@respx.mock
async def test_successful_and_failed_writes_are_logged(_isolated_env):
    respx.post(f"{J}/rest/api/2/issue/PLAT-1/comment").mock(
        return_value=httpx.Response(201, json={"id": "1"}))
    respx.post(f"{J}/rest/api/2/issue/PLAT-2/comment").mock(
        return_value=httpx.Response(403, json={"errorMessages": ["no"]}))
    await call("jira_add_comment", {"key": "PLAT-1", "comment": "ok"})
    await call_error("jira_add_comment", {"key": "PLAT-2", "comment": "x" * 700})
    ok, bad = entries(_isolated_env)
    assert ok["outcome"] == "ok" and ok["args"] == {"key": "PLAT-1", "comment": "ok"}
    assert bad["outcome"] == "error" and "403" in bad["error"]
    assert bad["args"]["comment"].startswith("<700 chars")  # long bodies are not stored


async def test_refused_writes_are_logged(_isolated_env):
    await call_error("jira_add_comment", {"key": "OPS-1", "comment": "x"},
                     jira_allowed_projects="PLAT")
    assert entries(_isolated_env)[0]["outcome"] == "error"
    assert "not allowed" in entries(_isolated_env)[0]["error"]


@respx.mock
async def test_reads_are_not_logged(_isolated_env):
    respx.post(f"{J}/rest/api/2/search/jql").mock(return_value=httpx.Response(
        200, json={"issues": [], "isLast": True}))
    await call("jira_search", {"jql": "project = PLAT"})
    assert entries(_isolated_env) == []


def test_token_is_never_logged(_isolated_env):
    log = AuditLog(str(_isolated_env), "s", "me")
    log.record("t", {"token": "SECRET-VALUE", "authorization": "Bearer SECRET-VALUE"},
               outcome="ok", duration_ms=1)
    assert "SECRET-VALUE" not in _isolated_env.read_text()
