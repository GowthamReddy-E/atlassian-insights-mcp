"""End-to-end tool tests: a real MCP client talks to the server in-process; Confluence and Jira
are mocked with respx (Cloud API shapes unless the test says datacenter)."""

import json

import httpx
import respx
from mcp import Client

from tests.conftest import C, J, server
from tests.helpers import body, call, call_error, tool_names

SPACE = {"id": "99", "key": "ENG", "name": "Engineering", "type": "global",
         "_links": {"webui": "/spaces/ENG"}}


def cloud_page(pid="1", title="Doc", storage="<p>old</p>", version=3, parent=None):
    return {"id": pid, "title": title, "spaceId": "99", "parentId": parent, "status": "current",
            "version": {"number": version, "createdAt": "2026-12-01T10:00:00Z"},
            "body": {"storage": {"value": storage, "representation": "storage"}},
            "_links": {"webui": f"/spaces/ENG/pages/{pid}"}}


def mock_space():
    respx.get(f"{C}/api/v2/spaces", params={"keys": "ENG"}).mock(
        return_value=httpx.Response(200, json={"results": [SPACE]}))
    respx.get(f"{C}/api/v2/spaces/99").mock(return_value=httpx.Response(200, json=SPACE))


# ---- registration / safety ----------------------------------------------------------------

async def test_read_only_mode_keeps_exactly_the_read_only_tools():
    async with Client(server()) as c:
        tools = (await c.list_tools()).tools
        prompts = (await c.list_prompts()).prompts
    read_tools = {t.name for t in tools if t.annotations.read_only_hint}
    assert {"confluence_write_doc", "jira_create_issue", "jira_delete_issue"}.isdisjoint(
        read_tools)
    assert await tool_names(atlassian_read_only=True) == read_tools
    assert {p.name for p in prompts} == {"write_design_doc", "meeting_notes",
                                        "file_bug_from_failure", "plan_to_tickets"}


async def test_annotations():
    async with Client(server()) as c:
        tools = {t.name: t.annotations for t in (await c.list_tools()).tools}
    assert all(a is not None and a.read_only_hint is not None for a in tools.values())
    assert tools["confluence_delete_page"].destructive_hint is True
    assert tools["confluence_write_doc"].idempotent_hint is True
    assert tools["jira_create_issue"].read_only_hint is False


async def test_unconfigured_product_has_no_tools():
    names = await tool_names(jira_url=None)
    assert names and not any(n.startswith("jira_") for n in names)
    assert "confluence_write_doc" in names


async def test_toolsets_filter():
    assert await tool_names(atlassian_toolsets="jira_search") == {"jira_search"}


@respx.mock
async def test_allow_list_refuses_other_spaces_and_projects():
    err = await call_error("confluence_write_doc", {"title": "X", "content": "y", "space": "HR"},
                           confluence_allowed_spaces="ENG")
    assert "not allowed" in err and "ENG" in err
    err = await call_error("jira_add_comment", {"key": "OPS-1", "comment": "hi"},
                           jira_allowed_projects="PLAT")
    assert "Writing to Jira project 'OPS' is not allowed" in err
    assert not respx.calls  # refused before any request


@respx.mock
async def test_errors_reach_the_model_with_hints():
    respx.get(f"{J}/rest/api/2/issue/PLAT-404").mock(return_value=httpx.Response(
        404, json={"errorMessages": ["Issue does not exist or you do not have permission."]}))
    err = await call_error("jira_get_issue", {"key": "plat-404"})
    assert "404 (not found, or the account cannot see it)" in err
    assert "Issue does not exist" in err


async def test_bad_issue_key_is_rejected():
    assert "not a Jira issue key" in await call_error("jira_get_issue", {"key": "../x"})


@respx.mock
async def test_writes_are_audited(_isolated_env):
    respx.post(f"{J}/rest/api/2/issue/PLAT-1/comment").mock(
        return_value=httpx.Response(201, json={"id": "10"}))
    await call("jira_add_comment", {"key": "PLAT-1", "comment": "hello"})
    entry = json.loads(_isolated_env.read_text().splitlines()[-1])
    assert entry["tool"] == "jira_add_comment" and entry["outcome"] == "ok"
    assert entry["user"] == "me@acme.test"


# ---- Confluence ---------------------------------------------------------------------------

@respx.mock
async def test_get_page_as_markdown_with_outline():
    mock_space()
    respx.get(f"{C}/api/v2/pages/1").mock(return_value=httpx.Response(200, json=cloud_page(
        storage="<h2>Goals</h2><p>Be <strong>fast</strong></p><h2>Risks</h2><p>none</p>")))
    page = await call("confluence_get_page", {"page_id": "1"})
    assert page["space_key"] == "ENG" and page["version"] == 3
    assert page["outline"] == ["  Goals", "  Risks"]
    assert page["body"] == "## Goals\n\nBe **fast**\n\n## Risks\n\nnone"
    assert page["url"] == f"{C}/spaces/ENG/pages/1"
    part = await call("confluence_get_page", {"page_id": "1", "section": "risks"})
    assert part["body"] == "## Risks\n\nnone"


@respx.mock
async def test_write_doc_creates_under_parent():
    mock_space()
    find = respx.get(f"{C}/api/v2/pages")
    find.side_effect = lambda req: httpx.Response(200, json={"results": (
        [cloud_page("7", "Parent")] if req.url.params["title"] == "Parent" else [])})
    create = respx.post(f"{C}/api/v2/pages").mock(
        return_value=httpx.Response(200, json=cloud_page("8", "New", version=1, parent="7")))
    labels = respx.post(f"{C}/rest/api/content/8/label").mock(
        return_value=httpx.Response(200, json={"results": [{"name": "design"}]}))
    out = await call("confluence_write_doc", {"title": "New", "content": "# Hi\n\n[TOC]",
                                              "space": "eng", "parent_title": "Parent",
                                              "labels": ["Design"]})
    assert out["action"] == "created" and out["id"] == "8"
    sent = body(create)
    assert sent["spaceId"] == "99" and sent["parentId"] == "7" and sent["title"] == "New"
    assert sent["body"] == {"representation": "storage",
                            "value": '<h1>Hi</h1>\n<ac:structured-macro ac:name="toc" />'}
    assert body(labels) == [{"prefix": "global", "name": "design"}]


@respx.mock
async def test_write_doc_updates_or_skips():
    mock_space()
    respx.get(f"{C}/api/v2/pages").mock(return_value=httpx.Response(200, json={"results": [
        cloud_page(storage="<p>same</p>")]}))
    update = respx.put(f"{C}/api/v2/pages/1").mock(
        return_value=httpx.Response(200, json=cloud_page(storage="<p>new</p>", version=4)))
    out = await call("confluence_write_doc", {"title": "Doc", "content": "same", "space": "ENG"})
    assert out["action"] == "unchanged" and not update.called
    out = await call("confluence_write_doc", {"title": "Doc", "content": "new", "space": "ENG",
                                              "version_message": "via MCP"})
    assert out["action"] == "updated" and out["version"] == 4
    assert body(update)["version"] == {"number": 4, "message": "via MCP"}


@respx.mock
async def test_update_section_changes_only_that_section():
    mock_space()
    storage = ('<h2>Goals</h2><p>g</p><ac:structured-macro ac:name="gliffy" />'
               '<h2>Status</h2><p>old</p>')
    respx.get(f"{C}/api/v2/pages/1").mock(return_value=httpx.Response(
        200, json=cloud_page(storage=storage)))
    update = respx.put(f"{C}/api/v2/pages/1").mock(
        return_value=httpx.Response(200, json=cloud_page(version=4)))
    out = await call("confluence_update_section", {"page_id": "1", "heading": "status",
                                                   "content": "{status:Done|green}"})
    assert out["mode"] == "replace"
    new = body(update)["body"]["value"]
    assert new.startswith('<h2>Goals</h2><p>g</p><ac:structured-macro ac:name="gliffy" />'
                          "<h2>Status</h2><p><ac:structured-macro ac:name=\"status\">")
    await call("confluence_update_section", {"page_id": "1", "heading": "Open questions",
                                             "content": "- none"})
    assert body(update)["body"]["value"] == storage + (
        "<h2>Open questions</h2><ul>\n<li>none</li>\n</ul>")


@respx.mock
async def test_update_page_refuses_stale_version():
    mock_space()
    respx.get(f"{C}/api/v2/pages/1").mock(return_value=httpx.Response(200, json=cloud_page()))
    err = await call_error("confluence_update_page", {"page_id": "1", "content": "x",
                                                      "expected_version": 2})
    assert "changed since you read it" in err


@respx.mock
async def test_version_conflict_from_confluence_is_explained():
    mock_space()
    respx.get(f"{C}/api/v2/pages/1").mock(return_value=httpx.Response(200, json=cloud_page()))
    respx.put(f"{C}/api/v2/pages/1").mock(return_value=httpx.Response(
        409, json={"errors": [{"title": "Version must be incremented"}]}))
    err = await call_error("confluence_append_to_page", {"page_id": "1", "content": "more"})
    assert "re-read it and retry" in err and "Version must be incremented" in err


@respx.mock
async def test_search_builds_cql():
    route = respx.get(f"{C}/rest/api/search").mock(return_value=httpx.Response(200, json={
        "results": [{"content": {"id": "5", "type": "page", "title": "Runbook"},
                     "resultGlobalContainer": {"title": "Engineering"},
                     "excerpt": "the @@@hl@@@db@@@endhl@@@ failover",
                     "url": "/spaces/ENG/pages/5", "lastModified": "2026-12-01"}],
        "totalSize": 3}))
    out = await call("confluence_search", {"query": 'db "failover"', "space": "eng"})
    cql = route.calls[0].request.url.params["cql"]
    assert cql == ('(title ~ "db \\"failover\\"" OR text ~ "db \\"failover\\"") AND '
                   'space = "ENG" AND type = "page" ORDER BY lastmodified DESC')
    assert out["truncated"] is True
    assert out["results"][0]["excerpt"] == "the db failover"


@respx.mock
async def test_summarize_page_links_jira_status():
    mock_space()
    respx.get(f"{C}/api/v2/pages/1").mock(return_value=httpx.Response(200, json=cloud_page(
        storage="<h1>Plan</h1><p>Tracked in PLAT-12.</p>")))
    respx.get(f"{C}/rest/api/content/1/label").mock(
        return_value=httpx.Response(200, json={"results": [{"name": "plan"}]}))
    respx.get(f"{C}/api/v2/pages/1/children").mock(
        return_value=httpx.Response(200, json={"results": [{"id": "2", "title": "Child"}]}))
    respx.get(f"{C}/api/v2/pages/1/footer-comments").mock(
        return_value=httpx.Response(200, json={"results": []}))
    respx.post(f"{J}/rest/api/2/search/jql").mock(return_value=httpx.Response(200, json={
        "issues": [{"key": "PLAT-12", "fields": {"summary": "Do it",
                                                 "status": {"name": "In Progress"}}}],
        "isLast": True}))
    out = await call("confluence_summarize_page", {"page_id": "1"})
    assert out["labels"] == ["plan"] and out["children"] == [{"id": "2", "title": "Child"}]
    assert out["jira_issues"] == [{"key": "PLAT-12", "summary": "Do it",
                                   "status": "In Progress"}]


@respx.mock
async def test_datacenter_create_page_uses_v1_and_bearer():
    respx.get(f"{C}/rest/api/content").mock(return_value=httpx.Response(200, json={
        "results": []}))
    create = respx.post(f"{C}/rest/api/content").mock(return_value=httpx.Response(200, json={
        "id": "42", "title": "T", "space": {"key": "ENG"}, "version": {"number": 1},
        "ancestors": [{"id": "7"}], "_links": {"webui": "/display/ENG/T"}}))
    out = await call("confluence_create_page",
                     {"title": "T", "content": "hi", "space": "ENG", "parent_id": "7"},
                     atlassian_deployment="datacenter", atlassian_email=None,
                     atlassian_api_token=None, confluence_token="pat", jira_url=None)
    assert out["id"] == "42" and out["url"] == f"{C}/display/ENG/T"
    req = create.calls[0].request
    assert req.headers["Authorization"] == "Bearer pat"
    assert json.loads(req.content) == {
        "type": "page", "title": "T", "space": {"key": "ENG"}, "ancestors": [{"id": "7"}],
        "body": {"storage": {"value": "<p>hi</p>", "representation": "storage"}}}


# ---- Jira ---------------------------------------------------------------------------------

FIELDS = [{"id": "summary", "name": "Summary"},
          {"id": "customfield_10019", "name": "Rank"},
          {"id": "customfield_10016", "name": "Story Points"},
          {"id": "customfield_10020", "name": "Sprint"}]


def mock_fields():
    respx.get(f"{J}/rest/api/2/field").mock(return_value=httpx.Response(200, json=FIELDS))


@respx.mock
async def test_create_issue_sends_wiki_and_custom_fields():
    mock_fields()
    respx.get(f"{J}/rest/api/2/user/search").mock(return_value=httpx.Response(200, json=[
        {"accountId": "abc123", "displayName": "Ann", "emailAddress": "ann@acme.test",
         "active": True}]))
    create = respx.post(f"{J}/rest/api/2/issue").mock(
        return_value=httpx.Response(201, json={"id": "1", "key": "PLAT-9"}))
    out = await call("jira_create_issue", {
        "summary": "Login fails", "project": "plat", "issue_type": "Bug",
        "description": "## Steps\n\n1. Open **login**", "priority": "High",
        "labels": ["auth"], "assignee": "ann@acme.test", "parent": "plat-1",
        "extra_fields": {"Story Points": 3}})
    assert out == {"key": "PLAT-9", "url": f"{J}/browse/PLAT-9", "summary": "Login fails"}
    assert body(create) == {"fields": {
        "project": {"key": "PLAT"}, "issuetype": {"name": "Bug"}, "summary": "Login fails",
        "description": "h2. Steps\n\n# Open *login*", "priority": {"name": "High"},
        "labels": ["auth"], "assignee": {"accountId": "abc123"}, "parent": {"key": "PLAT-1"},
        "customfield_10016": 3}}


@respx.mock
async def test_get_issue_is_compact_markdown():
    mock_fields()
    respx.get(f"{J}/rest/api/2/issue/PLAT-1").mock(return_value=httpx.Response(200, json={
        "key": "PLAT-1",
        "fields": {
            "summary": "S", "status": {"name": "To Do", "statusCategory": {"key": "new"}},
            "issuetype": {"name": "Story"}, "assignee": None, "created": "2026-12-01T00:00:00",
            "description": "h2. raw", "customfield_10016": 5, "customfield_10019": "0|i0000w:",
            "customfield_10020": [{"name": "Sprint 4"}],
            "issuelinks": [{"type": {"inward": "is blocked by", "outward": "blocks"},
                            "inwardIssue": {"key": "PLAT-2", "fields": {
                                "summary": "Dep", "status": {"name": "Open"}}}}],
            "comment": {"comments": [{"id": "1", "author": {"displayName": "Bo"},
                                      "body": "raw", "created": "2026-12-02T10:00:00.000"}]},
        },
        "renderedFields": {"description": "<h2>Why</h2><p>Because</p>",
                           "comment": {"comments": [{"body": "<p>LGTM <b>!</b></p>"}]}},
    }))
    out = await call("jira_get_issue", {"key": "PLAT-1"})
    assert out["description"] == "## Why\n\nBecause"
    assert out["custom_fields"] == {"Story Points": 5} and out["sprint"] == "Sprint 4"
    assert out["links"] == [{"relation": "is blocked by", "key": "PLAT-2", "summary": "Dep",
                             "status": "Open"}]
    assert out["comments"][0]["body"] == "LGTM **!**"
    assert "assignee" not in out  # nulls are dropped


@respx.mock
async def test_transition_by_status_name_with_comment():
    respx.get(f"{J}/rest/api/2/issue/PLAT-1/transitions").mock(return_value=httpx.Response(
        200, json={"transitions": [{"id": "11", "name": "Start", "to": {"name": "In Progress"}},
                                   {"id": "31", "name": "Finish", "to": {"name": "Done"}}]}))
    post = respx.post(f"{J}/rest/api/2/issue/PLAT-1/transitions").mock(
        return_value=httpx.Response(204))
    out = await call("jira_transition_issue", {"key": "PLAT-1", "status": "done",
                                               "comment": "Fixed in **#12**",
                                               "resolution": "Fixed"})
    assert out["status"] == "Done"
    assert body(post) == {"transition": {"id": "31"}, "fields": {"resolution": {"name": "Fixed"}},
                          "update": {"comment": [{"add": {"body": "Fixed in *#12*"}}]}}
    err = await call_error("jira_transition_issue", {"key": "PLAT-1", "status": "Review"})
    assert "Start -> In Progress" in err


@respx.mock
async def test_search_follows_cloud_page_tokens():
    route = respx.post(f"{J}/rest/api/2/search/jql")
    route.side_effect = [
        httpx.Response(200, json={"issues": [{"key": f"P-{i}", "fields": {}} for i in range(2)],
                                  "nextPageToken": "t2", "isLast": False}),
        httpx.Response(200, json={"issues": [{"key": "P-2", "fields": {}}], "isLast": True}),
    ]
    out = await call("jira_search", {"jql": "project = P", "limit": 5})
    assert [i["key"] for i in out["issues"]] == ["P-0", "P-1", "P-2"]
    assert body(route, 1)["nextPageToken"] == "t2" and out["truncated"] is False


@respx.mock
async def test_datacenter_search_and_assign_me():
    route = respx.post(f"{J}/rest/api/2/search").mock(return_value=httpx.Response(200, json={
        "issues": [{"key": "P-1", "fields": {"summary": "x"}}], "total": 40}))
    respx.get(f"{J}/rest/api/2/myself").mock(return_value=httpx.Response(200, json={
        "name": "jdoe", "displayName": "J Doe"}))
    assign = respx.put(f"{J}/rest/api/2/issue/P-1/assignee").mock(
        return_value=httpx.Response(204))
    dc = dict(atlassian_deployment="datacenter", atlassian_email=None, atlassian_api_token=None,
              jira_token="pat", confluence_url=None)
    out = await call("jira_search", {"jql": "project = P", "limit": 1}, **dc)
    assert out["truncated"] is True and body(route)["maxResults"] == 1
    await call("jira_assign_issue", {"key": "P-1", "assignee": "me"}, **dc)
    assert body(assign) == {"name": "jdoe"}


@respx.mock
async def test_update_issue_labels_and_fields():
    mock_fields()
    put = respx.put(f"{J}/rest/api/2/issue/PLAT-1").mock(return_value=httpx.Response(204))
    out = await call("jira_update_issue", {"key": "PLAT-1", "description": "*new*",
                                           "labels_add": ["a"], "labels_remove": ["b"]})
    assert out["updated"] == ["description", "labels"]
    assert body(put) == {"fields": {"description": "_new_"},
                         "update": {"labels": [{"add": "a"}, {"remove": "b"}]}}


@respx.mock
async def test_link_issues_direction():
    link = respx.post(f"{J}/rest/api/2/issueLink").mock(return_value=httpx.Response(201))
    await call("jira_link_issues", {"from_key": "P-1", "to_key": "P-2", "link_type": "Blocks"})
    assert body(link) == {"type": {"name": "Blocks"}, "inwardIssue": {"key": "P-1"},
                          "outwardIssue": {"key": "P-2"}}


@respx.mock
async def test_bulk_create_with_epic_and_dependencies():
    keys = iter(["PLAT-100", "PLAT-101", "PLAT-102"])
    create = respx.post(f"{J}/rest/api/2/issue")
    create.side_effect = lambda req: httpx.Response(201, json={"key": next(keys)})
    link = respx.post(f"{J}/rest/api/2/issueLink").mock(return_value=httpx.Response(201))
    out = await call("jira_create_issues_bulk", {
        "project": "PLAT", "epic_summary": "Auth revamp",
        "issues": [{"summary": "Schema"}, {"summary": "API", "blocked_by": [0],
                                           "issue_type": "Story"}]})
    assert out["epic"]["key"] == "PLAT-100" and out["created"] == 2
    sent = [json.loads(c.request.content)["fields"] for c in create.calls]
    assert sent[0]["issuetype"] == {"name": "Epic"}
    assert all(f["parent"] == {"key": "PLAT-100"} for f in sent[1:])
    assert out["links"] == ["PLAT-101 blocks PLAT-102"]
    assert body(link)["inwardIssue"] == {"key": "PLAT-101"}


@respx.mock
async def test_bulk_create_reports_partial_failure():
    create = respx.post(f"{J}/rest/api/2/issue")
    create.side_effect = [httpx.Response(201, json={"key": "P-1"}),
                          httpx.Response(400, json={"errors": {"summary": "too long"}})]
    out = await call("jira_create_issues_bulk", {"project": "P", "issues": [
        {"summary": "ok"}, {"summary": "bad"}]})
    assert out["created"] == 1 and out["failed"] == 1
    assert "summary: too long" in out["issues"][1]["error"]


@respx.mock
async def test_triage_flags():
    mock_fields()
    respx.get(f"{J}/rest/api/2/issue/PLAT-1").mock(return_value=httpx.Response(200, json={
        "key": "PLAT-1", "fields": {
            "summary": "S", "status": {"name": "In Progress",
                                       "statusCategory": {"key": "indeterminate"}},
            "created": "2026-01-01T00:00:00.000+0000", "updated": "2026-01-02T00:00:00.000+0000",
            "duedate": "2026-02-01", "assignee": None,
            "issuelinks": [{"type": {"inward": "is blocked by", "outward": "blocks"},
                            "inwardIssue": {"key": "PLAT-2", "fields": {
                                "status": {"name": "Open"}}}}]}}))
    respx.get(f"{J}/rest/api/2/issue/PLAT-1/remotelink").mock(return_value=httpx.Response(
        200, json=[{"object": {"title": "Design", "url": "https://acme.test/wiki/x"}}]))
    out = await call("jira_triage_issue", {"key": "PLAT-1"})
    flags = out["triage"]["flags"]
    assert flags[:4] == ["blocked by PLAT-2", "unassigned", "no description",
                         "overdue (due 2026-02-01)"]
    assert flags[4].startswith("stale: no update for")
    assert out["web_links"] == [{"title": "Design", "url": "https://acme.test/wiki/x"}]


@respx.mock
async def test_my_work_groups_by_status():
    route = respx.post(f"{J}/rest/api/2/search/jql")
    route.side_effect = lambda req: httpx.Response(200, json={"isLast": True, "issues": [
        {"key": "P-1", "fields": {"summary": "a", "status": {"name": "To Do"}}},
        {"key": "P-2", "fields": {"summary": "b", "status": {"name": "In Progress"}}},
    ] if "assignee = currentUser()" in json.loads(req.content)["jql"] else []})
    out = await call("jira_my_work", {"project": "p"})
    assert out["assigned"]["count"] == 2
    assert out["assigned"]["by_status"] == {"To Do": [{"key": "P-1", "summary": "a"}],
                                            "In Progress": [{"key": "P-2", "summary": "b"}]}
    jqls = [json.loads(c.request.content)["jql"] for c in route.calls]
    assert all(q.startswith("project = P AND ") for q in jqls)


@respx.mock
async def test_whoami_reports_both_products():
    respx.get(f"{C}/rest/api/user/current").mock(return_value=httpx.Response(200, json={
        "displayName": "Me", "accountId": "a1"}))
    respx.get(f"{J}/rest/api/2/myself").mock(return_value=httpx.Response(401))
    out = await call("whoami")
    assert out["confluence"]["user"] == {"name": "Me", "account_id": "a1"}
    assert "401" in out["jira"]["error"] and out["deployment"] == "cloud"


@respx.mock
async def test_personal_space_keys_keep_their_case():
    key = "~5f1a2b3cabcdef"
    personal = {**SPACE, "id": "77", "key": key}
    spaces = respx.get(f"{C}/api/v2/spaces", params={"keys": key}).mock(
        return_value=httpx.Response(200, json={"results": [personal]}))
    respx.get(f"{C}/api/v2/pages").mock(return_value=httpx.Response(200, json={"results": []}))
    create = respx.post(f"{C}/api/v2/pages").mock(return_value=httpx.Response(
        200, json={**cloud_page("9", "Notes", version=1), "spaceId": "77"}))
    respx.get(f"{C}/api/v2/spaces/77").mock(return_value=httpx.Response(200, json=personal))
    out = await call("confluence_write_doc", {"title": "Notes", "content": "x", "space": key},
                     confluence_allowed_spaces=f"eng,{key}")
    assert spaces.called and body(create)["spaceId"] == "77"
    assert out["space_key"] == key
    err = await call_error("confluence_write_doc", {"title": "N", "content": "x",
                                                    "space": "~OTHER"},
                           confluence_allowed_spaces=key)
    assert "not allowed" in err


@respx.mock
async def test_write_doc_ignores_confluence_save_attributes():
    """Confluence adds macro ids / schema versions on save: re-writing the same Markdown must
    not create a new version (found on a live Cloud site)."""
    mock_space()
    saved = ('<ac:structured-macro ac:name="toc" ac:schema-version="1" ac:macro-id="321f" />\n'
             '<h2>A</h2>\n<ul>\n<li><ac:link>'
             '<ri:page ri:content-title="P" ri:version-at-save="1" /></ac:link></li>\n</ul>')
    respx.get(f"{C}/api/v2/pages").mock(return_value=httpx.Response(200, json={"results": [
        cloud_page(storage=saved)]}))
    update = respx.put(f"{C}/api/v2/pages/1")
    out = await call("confluence_write_doc", {"title": "Doc", "space": "ENG",
                                              "content": "[TOC]\n\n## A\n\n- [[P]]"})
    assert out["action"] == "unchanged" and not update.called


def test_days_since_keeps_the_timezone_offset():
    import datetime as dt

    from atlassian_insights_mcp.tools.insights import _days_since

    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30)))
    assert _days_since(now.strftime("%Y-%m-%dT%H:%M:%S.000%z")) == 0
    assert _days_since((now - dt.timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%S.000%z")) == 3
    assert _days_since("2026-01-01") is not None and _days_since("garbage") is None


async def test_prompts_render_without_empty_arguments():
    async with Client(server()) as c:
        notes = (await c.get_prompt("meeting_notes", {"notes": "n"})).messages[0].content.text
        with_space = (await c.get_prompt("meeting_notes", {"notes": "n", "space": "ENG"})
                      ).messages[0].content.text
        bug = (await c.get_prompt("file_bug_from_failure", {"error": "boom"})
               ).messages[0].content.text
    assert "space=''" not in notes and "confluence_write_doc(title=" in notes
    assert "confluence_write_doc(space='ENG', title=" in with_space
    assert "jira_create_issue(issue_type='Bug')" in bug and "boom" in bug
