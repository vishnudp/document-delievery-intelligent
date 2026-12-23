"""Documents linked in Jira fields, descriptions and comments, and documents added by hand."""
import json

import pytest
from fastapi.testclient import TestClient

from app.domain.links import document_links, links_in, long_text, page_id_from
from app.main import create_app
from app.pipeline.handlers.stage06_sources import doc_type_of
from tests.flow import start
from tests.test_stage2_api import ready_run
from tests.test_stage1_api import wait_for

SITE = "https://x.atlassian.net"
EXTRA = [{"id": "c1", "name": "Business Requirements Document", "kind": "url"},
         {"id": "c2", "name": "Epic Solution", "kind": "textarea"}, {"id": "c3", "name": "UAT Test Cases", "kind": "textarea"}]


def _adf(*nodes):
    return {"type": "doc", "content": [{"type": "paragraph", "content": list(nodes)}]}


@pytest.mark.parametrize("url,expected", [
    (f"{SITE}/wiki/spaces/T/pages/1473118224/Q14+BRD", "1473118224"), (f"{SITE}/wiki/x/BwD7Vg", "1459290119"),
    (f"{SITE}/wiki/x/LYDXF", "349667373"), (f"{SITE}/wiki/x/AQA-S?atl=1", "1212088321"),
    (f"{SITE}/wiki/pages/resumedraft.action?draftId=971276289", "971276289"),
    (f"{SITE}/wiki/pages/viewpage.action?pageId=42", "42"), (f"{SITE}/wiki/spaces/T/overview", None),
])
def test_page_id(url, expected):
    assert page_id_from(url) == expected


def test_links_are_found_wherever_people_put_them():
    issue = {"fields": {
        "c1": f"{SITE}/wiki/x/BwD7Vg",
        "c2": _adf({"type": "text", "text": "Scope: learners can retry."}, {"type": "inlineCard", "attrs": {"url": f"{SITE}/wiki/x/LYDXF"}}),
        "c3": _adf({"type": "text", "text": "Open the page"}),
        "description": _adf({"type": "text", "text": "FRS", "marks": [{"type": "link", "attrs": {"href": f"{SITE}/wiki/x/DoBnRQ"}}]},
                            {"type": "text", "text": f" see {SITE}/wiki/x/AYDgOQ."}),
        "comment": {"comments": [{"body": _adf({"type": "text", "text": "https://a.sharepoint.com/d/1"})}]}}}
    found = {d["url"].rsplit("/", 1)[-1]: d for d in document_links(issue, EXTRA)}
    assert list(found) == ["BwD7Vg", "LYDXF", "DoBnRQ", "AYDgOQ", "1"]
    assert found["BwD7Vg"]["field"] == "Business Requirements Document" and found["LYDXF"]["field"] is None
    assert found["DoBnRQ"]["text"] == "FRS" and found["1"]["where"] == "a comment"
    assert long_text(issue, EXTRA) == [{"heading": "Epic Solution", "text": "Scope: learners can retry."}]
    assert links_in("https://NA") == links_in("http://Not_Required") == []


@pytest.mark.parametrize("title,expected", [("Business Requirements Document", "brd"), ("SRS_Marketplace Phase III", "srs"),
                                            ("KB_FRS_AITutor", "frs"), ("Functional Requirements Specs Document", "frs"),
                                            ("Software Requirement Specifications", "srs"), ("Release plan", "other")])
def test_doc_type(title, expected):
    assert doc_type_of(title) == expected


def test_add_many_documents_upload_and_set_type(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id = ready_run(client)
        client.post(f"/api/runs/{run_id}/imports", json={"name": "d", "text": "Event Hub"})
        wait_for(client, run_id, 2)
        for n in (3, 4, 5):
            start(client, run_id, n)
            assert client.post(f"/api/runs/{run_id}/stages/{n}/confirm").status_code == 200
        start(client, run_id, 6)

        def feature():
            return client.get(f"/api/runs/{run_id}/sources").json()["features"][0]

        base = f"/api/runs/{run_id}/features/{feature()['feature']['id']}"
        r = client.post(f"{base}/sources/bulk", json={"links": ["MOCK-104", "MOCK-105", "https://example.com/doc"]}).json()
        assert len(r["added"]) == 2 and [s["input"] for s in r["skipped"]] == ["https://example.com/doc"]

        up = client.post(f"{base}/source-files", params={"name": "Event scope.txt", "doc_type": "srs"},
                         content=b"Learners must be able to register for an event.")
        assert up.status_code == 201 and up.json()["doc_type"] == "srs" and up.json()["included"]
        assert client.post(f"{base}/source-files", params={"name": "copy.txt"},
                           content=b"Learners must be able to register for an event.").status_code == 409
        assert client.post(f"{base}/source-files", params={"name": "x.exe"}, content=b"x").status_code == 422
        need = next(e for e in feature()["expectations"] if e["key"] == "requirements_doc")
        assert need["status"] == "met" and "SRS" in need["detail"]

        # a corrected type survives another discovery; uploaded files do too
        page = next(s for s in feature()["sources"] if s["category"] == "confluence_page")
        assert client.put(f"/api/runs/{run_id}/sources/{page['id']}/type", json={"doc_type": "hld"}).json()["doc_type"] == "hld"
        start(client, run_id, 6)
        rows = {s["id"]: s for s in feature()["sources"]}
        assert client.get(f"/api/runs/{run_id}").json()["stages"][5]["output"]["failed"] == 0
        assert rows[page["id"]]["doc_type"] == "hld" and up.json()["id"] in rows

        # step 8 reads the uploaded file
        for e in feature()["expectations"]:
            if not e["can_continue"]:
                client.post(f"{base}/missing-acks", json={"expectation": e["key"], "reason": "not needed here"})
        c = client.post(f"/api/runs/{run_id}/stages/6/confirm")
        assert c.status_code == 200, c.text
        start(client, run_id, 7)
        assert client.post(f"/api/runs/{run_id}/gates/7/decision", json={"decision": "approve", "comment": "ok"}).status_code == 200
        assert start(client, run_id, 8)["status"] == "completed"
        assert "register for an event" in json.dumps(client.get(f"/api/runs/{run_id}/extracted", params={"with_text": True}).json())


def test_documents_on_jira_issues_become_sources_and_can_be_refreshed(make_container, monkeypatch):
    """Field, description and unreadable links, found twice in a row (the second time updates existing rows)."""
    from app.tools import mock_data as md
    real = md.issue

    def issue(key):
        i = real(key)
        page = next(iter(md.PAGES))
        i["document_links"] = [
            {"url": f"{SITE}/wiki/spaces/M/pages/{page}/x", "text": "", "where": "the field 'Software Requirement Specifications'",
             "field": "Software Requirement Specifications"},
            {"url": "https://a.sharepoint.com/d/1", "text": "BRD v2", "where": "the description", "field": None}]
        return i

    monkeypatch.setattr(md, "issue", issue)
    with TestClient(create_app(make_container())) as client:
        run_id = ready_run(client)
        client.post(f"/api/runs/{run_id}/imports", json={"name": "d", "text": "AI Tutor"})
        wait_for(client, run_id, 2)
        for n in (3, 4, 5):
            start(client, run_id, n)
            client.post(f"/api/runs/{run_id}/stages/{n}/confirm")
        for _ in range(2):
            assert start(client, run_id, 6)["output"]["failed"] == 0
            rows = client.get(f"/api/runs/{run_id}/sources").json()["features"][0]["sources"]
            link = next(s for s in rows if s["category"] == "link")
            assert link["status"] == "not_readable" and link["doc_type"] == "brd" and not link["included"]
            assert any("Software Requirement Specifications" in s["relation"] for s in rows if s["category"] == "confluence_page")
