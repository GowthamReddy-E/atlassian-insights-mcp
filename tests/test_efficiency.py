"""Budgets: how many HTTP requests the one-call tools make, and how big outputs get. These keep
the insight tools cheap and stop large pages / issues from flooding the model's context."""

import json

import httpx
import pytest
import respx

from atlassian_insights_mcp.clients.confluence import MAX_PAGE_STORAGE_CHARS
from atlassian_insights_mcp.tools._jira_shapes import sprint_name
from tests.conftest import C, J
from tests.helpers import call, call_error
from tests.test_tools import FIELDS, cloud_page, mock_space


def big_storage(sections: int = 400) -> str:
    return "".join(f"<h2>Section {i}</h2><p>{'word ' * 60}</p>" for i in range(sections))


# ---- request budgets ----------------------------------------------------------------------

@respx.mock
async def test_write_doc_unchanged_costs_two_requests():
    mock_space()
    respx.get(f"{C}/api/v2/pages").mock(return_value=httpx.Response(200, json={"results": [
        cloud_page(storage="<p>same</p>")]}))
    await call("confluence_write_doc", {"title": "Doc", "content": "same", "space": "ENG"})
    # space-id lookup + find page (space key -> id is cached for later calls)
    assert [c.request.method for c in respx.calls].count("GET") <= 3
    assert not any(c.request.method in ("PUT", "POST") for c in respx.calls)


@respx.mock
async def test_summarize_page_request_budget():
    mock_space()
    respx.get(f"{C}/api/v2/pages/1").mock(return_value=httpx.Response(200, json=cloud_page(
        storage="<p>PLAT-1 PLAT-2 PLAT-3</p>")))
    for path in ("/rest/api/content/1/label", "/api/v2/pages/1/children",
                 "/api/v2/pages/1/footer-comments"):
        respx.get(f"{C}{path}").mock(return_value=httpx.Response(200, json={"results": []}))
    search = respx.post(f"{J}/rest/api/2/search/jql").mock(return_value=httpx.Response(
        200, json={"issues": [], "isLast": True}))
    await call("confluence_summarize_page", {"page_id": "1"})
    assert search.call_count == 1  # all mentioned keys in one JQL query, not one per issue
    assert len(respx.calls) <= 6


@respx.mock
async def test_triage_request_budget():
    respx.get(f"{J}/rest/api/2/field").mock(return_value=httpx.Response(200, json=FIELDS))
    respx.get(f"{J}/rest/api/2/issue/P-1").mock(return_value=httpx.Response(200, json={
        "key": "P-1", "fields": {"summary": "s"}}))
    respx.get(f"{J}/rest/api/2/issue/P-1/remotelink").mock(return_value=httpx.Response(200,
                                                                                       json=[]))
    await call("jira_triage_issue", {"key": "P-1"})
    assert len(respx.calls) == 3


@respx.mock
async def test_field_list_is_cached_per_server():
    from mcp import Client

    from tests.conftest import server

    fields = respx.get(f"{J}/rest/api/2/field").mock(return_value=httpx.Response(200,
                                                                                 json=FIELDS))
    respx.get(f"{J}/rest/api/2/issue/P-1").mock(return_value=httpx.Response(200, json={
        "key": "P-1", "fields": {}}))
    async with Client(server()) as c:
        for _ in range(3):
            await c.call_tool("jira_get_issue", {"key": "P-1"})
    assert fields.call_count == 1


# ---- output budgets -----------------------------------------------------------------------

@respx.mock
async def test_get_page_output_is_bounded():
    mock_space()
    respx.get(f"{C}/api/v2/pages/1").mock(return_value=httpx.Response(200, json=cloud_page(
        storage=big_storage())))
    out = await call("confluence_get_page", {"page_id": "1", "max_chars": 5000})
    assert len(out["body"]) < 5200 and "[truncated" in out["body"]
    assert len(json.dumps(out)) < 20_000  # outline of 400 headings included


@respx.mock
async def test_summarize_page_output_is_bounded():
    mock_space()
    respx.get(f"{C}/api/v2/pages/1").mock(return_value=httpx.Response(200, json=cloud_page(
        storage=big_storage())))
    for path in ("/rest/api/content/1/label", "/api/v2/pages/1/children"):
        respx.get(f"{C}{path}").mock(return_value=httpx.Response(200, json={"results": []}))
    respx.get(f"{C}/api/v2/pages/1/footer-comments").mock(return_value=httpx.Response(
        200, json={"results": [{"id": str(i), "body": {"storage": {"value": "<p>" + "c" * 3000
                                                                    + "</p>"}}}
                               for i in range(50)]}))
    out = await call("confluence_summarize_page", {"page_id": "1"})
    assert out["comment_count"] == 50 and len(out["recent_comments"]) == 3
    assert all(len(c) < 500 for c in out["recent_comments"])
    assert len(json.dumps(out)) < 25_000


@respx.mock
async def test_issue_output_is_bounded():
    respx.get(f"{J}/rest/api/2/field").mock(return_value=httpx.Response(200, json=FIELDS))
    comments = [{"id": str(i), "body": "b" * 5000, "author": {"displayName": "x"}}
                for i in range(100)]
    respx.get(f"{J}/rest/api/2/issue/P-1").mock(return_value=httpx.Response(200, json={
        "key": "P-1", "fields": {"summary": "s", "description": "d" * 50_000,
                                 "comment": {"comments": comments},
                                 **{f"customfield_{i}": f"v{i}" for i in range(100)}}}))
    out = await call("jira_get_issue", {"key": "P-1"})
    assert len(out["comments"]) == 10 and out["comment_count"] == 100
    assert len(out["custom_fields"]) <= 25
    assert len(json.dumps(out)) < 40_000


@respx.mock
async def test_search_rows_are_compact():
    respx.post(f"{J}/rest/api/2/search/jql").mock(return_value=httpx.Response(200, json={
        "isLast": True, "issues": [{"key": f"P-{i}", "fields": {
            "summary": "s", "status": {"name": "To Do", "self": "https://...",
                                       "statusCategory": {"key": "new", "colorName": "blue"}},
            "assignee": {"displayName": "A", "avatarUrls": {"48x48": "https://..."}},
        }} for i in range(25)]}))
    out = await call("jira_search", {"jql": "x"})
    assert set(out["issues"][0]) == {"key", "summary", "status", "category", "assignee"}
    assert len(json.dumps(out)) < 4_000


# ---- write limits ---------------------------------------------------------------------------

@respx.mock
async def test_oversized_page_is_refused_before_sending():
    mock_space()
    respx.get(f"{C}/api/v2/pages").mock(return_value=httpx.Response(200, json={"results": []}))
    create = respx.post(f"{C}/api/v2/pages")
    err = await call_error("confluence_create_page", {
        "title": "Huge", "space": "ENG", "format": "storage",
        "content": "<p>" + "x" * MAX_PAGE_STORAGE_CHARS + "</p>"})
    assert "Split it into child pages" in err and not create.called


@pytest.mark.parametrize("value, expected", [
    ([{"name": "Sprint 3", "state": "closed"}, {"name": "Sprint 4", "state": "active"}],
     "Sprint 4"),
    ([{"name": "Sprint 3", "state": "closed"}], "Sprint 3"),
    (["com.atlassian.greenhopper.service.sprint.Sprint@1a2b[id=1,rapidViewId=2,state=CLOSED,"
      "name=Sprint 1,startDate=2026-01-01]",
      "com.atlassian.greenhopper.service.sprint.Sprint@3c4d[id=2,rapidViewId=2,state=ACTIVE,"
      "name=Sprint 2,startDate=2026-01-15]"], "Sprint 2"),
    (["garbage"], None),
])
def test_sprint_name_cloud_and_datacenter(value, expected):
    assert sprint_name(value) == expected
