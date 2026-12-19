import httpx
import pytest
import respx

from atlassian_insights_mcp.clients import base
from atlassian_insights_mcp.clients.base import AtlassianError, error_message
from atlassian_insights_mcp.clients.jira import JiraClient
from tests.conftest import J, make_settings


@pytest.fixture
def no_sleep(monkeypatch):
    waits = []

    async def fake_sleep(s):
        waits.append(s)

    monkeypatch.setattr(base.asyncio, "sleep", fake_sleep)
    return waits


@respx.mock
async def test_retries_429_honouring_retry_after(no_sleep):
    route = respx.get(f"{J}/rest/api/2/myself")
    route.side_effect = [httpx.Response(429, headers={"Retry-After": "3"}),
                         httpx.Response(200, json={"name": "me"})]
    client = JiraClient(make_settings())
    assert (await client.myself())["name"] == "me"
    assert no_sleep == [3.0]
    assert route.calls[0].request.headers["Authorization"].startswith("Basic ")


@respx.mock
async def test_gives_up_after_max_retries(no_sleep):
    respx.get(f"{J}/rest/api/2/myself").mock(return_value=httpx.Response(429))
    with pytest.raises(AtlassianError, match="429"):
        await JiraClient(make_settings()).myself()
    assert len(no_sleep) == base.MAX_RETRIES


@respx.mock
async def test_connect_error_mentions_vpn():
    respx.get(f"{J}/rest/api/2/myself").mock(side_effect=httpx.ConnectError("nodename"))
    with pytest.raises(AtlassianError, match="VPN"):
        await JiraClient(make_settings()).myself()


@respx.mock
async def test_tls_error_hint():
    respx.get(f"{J}/rest/api/2/myself").mock(
        side_effect=httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED]"))
    with pytest.raises(AtlassianError, match="ATLASSIAN_CA_BUNDLE"):
        await JiraClient(make_settings()).myself()


def test_error_message_shapes():
    def msg(payload):
        return error_message(httpx.Response(400, json=payload))

    assert msg({"errorMessages": ["bad"], "errors": {"summary": "required"}}) == \
        "bad; summary: required"
    assert msg({"errors": [{"title": "Conflict", "detail": "stale version"}]}) == "stale version"
    assert msg({"message": "No space"}) == "No space"
    assert error_message(httpx.Response(502, text="<html>gateway</html>")) == \
        "<html>gateway</html>"


def test_token_never_in_errors():
    s = make_settings(atlassian_api_token="supersecret")
    assert "supersecret" not in repr(s) and "supersecret" not in str(s.model_dump())
