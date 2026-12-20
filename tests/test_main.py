import pytest

from atlassian_insights_mcp import __main__ as entry


def test_config_error_is_one_readable_message(monkeypatch, capsys):
    from atlassian_insights_mcp.config import get_settings

    get_settings.cache_clear()
    monkeypatch.chdir("/")  # no .env here
    with pytest.raises(SystemExit) as exc:
        entry.main()
    err = capsys.readouterr().err
    assert exc.value.code == 2
    assert "configuration error" in err and "Set CONFLUENCE_URL and/or JIRA_URL" in err
    assert "Traceback" not in err and "docs/auth.md" in err
    get_settings.cache_clear()
