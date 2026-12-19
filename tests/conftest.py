import pytest

from atlassian_insights_mcp.config import Settings
from atlassian_insights_mcp.server import create_server

C = "https://acme.test/wiki"  # Confluence (Cloud-style /wiki base)
J = "https://acme.test"  # Jira


@pytest.fixture(autouse=True)
def _isolated_env(tmp_path, monkeypatch):
    """Never write into the developer's real audit log or read their .env / env vars."""
    import os

    for k in list(os.environ):
        if k.startswith(("ATLASSIAN_", "CONFLUENCE_", "JIRA_")):
            monkeypatch.delenv(k)
    path = tmp_path / "audit.jsonl"
    monkeypatch.setenv("ATLASSIAN_AUDIT_LOG", str(path))
    return path


def make_settings(**kw) -> Settings:
    base = dict(_env_file=None, confluence_url=C, jira_url=J, atlassian_email="me@acme.test",
                atlassian_api_token="tok")
    base.update(kw)
    return Settings(**base)


def server(**kw):
    return create_server(make_settings(**kw))
