import httpx
import pytest
from pydantic import ValidationError

from atlassian_insights_mcp.config import BearerAuth, Settings
from tests.conftest import make_settings


def test_needs_a_product():
    with pytest.raises(ValidationError, match="CONFLUENCE_URL and/or JIRA_URL"):
        Settings(_env_file=None)


def test_needs_credentials():
    with pytest.raises(ValidationError, match="No credentials for jira"):
        Settings(_env_file=None, jira_url="https://j.test")


def test_email_and_token_go_together():
    with pytest.raises(ValidationError, match="both ATLASSIAN_EMAIL"):
        Settings(_env_file=None, jira_url="https://j.test", atlassian_email="a@b.c",
                 jira_token="pat")


def test_cloud_uses_basic_auth_and_dc_pat_uses_bearer():
    s = make_settings()
    assert isinstance(s.auth_for("jira"), httpx.BasicAuth)
    dc = Settings(_env_file=None, atlassian_deployment="datacenter",
                  confluence_url="https://wiki.corp/", confluence_token="pat")
    assert isinstance(dc.auth_for("confluence"), BearerAuth)
    assert dc.products == ["confluence"]
    assert dc.url_for("confluence") == "https://wiki.corp"
    assert not dc.is_cloud


def test_toolsets_and_allow_lists():
    s = make_settings(atlassian_toolsets="writer, jira_search",
                      confluence_allowed_spaces="eng, Docs", jira_allowed_projects="plat")
    assert "confluence_pages" in s.toolset_list and "jira_search" in s.toolset_list
    assert "jira_issues" not in s.toolset_list
    assert s.allowed_spaces == {"ENG", "DOCS"} and s.allowed_projects == {"PLAT"}
    with pytest.raises(ValidationError, match="Unknown ATLASSIAN_TOOLSETS"):
        make_settings(atlassian_toolsets="nope")


def test_env_vars(monkeypatch):
    monkeypatch.setenv("JIRA_URL", "https://jira.corp")
    monkeypatch.setenv("JIRA_TOKEN", "pat")
    monkeypatch.setenv("ATLASSIAN_DEPLOYMENT", "datacenter")
    monkeypatch.setenv("ATLASSIAN_READ_ONLY", "true")
    s = Settings(_env_file=None)
    assert s.products == ["jira"] and s.atlassian_read_only and not s.is_cloud
