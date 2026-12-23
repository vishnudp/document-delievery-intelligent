"""Tickets from the GAP analysis: a person sends them, nothing else does; links and dismissed results are there in the next run."""
import asyncio
import json
import types

import httpx
import pytest
from fastapi.testclient import TestClient

from app.domain import tickets
from app.main import create_app
from app.models import Feature, GapAction
from app.tools import mock_data
from app.tools.base import ToolPermissionError, ToolRegistry
from app.tools.http import HttpClient
from app.tools.jira import JiraIntegration
from app.tools.ticket_tool import TicketToolIntegration
from tests.test_gap_check import sdd, wait, with_documents


def served(integration, answer):
    """The integration with a made-up server behind it."""
    integration.http = HttpClient(integration.http.base_url, transport=httpx.MockTransport(answer))
    return integration


def test_the_text_becomes_what_jira_stores():
    text = tickets.compose("What is missing.\nSecond line.", ["  It works\n twice ", " "], "Code:\n- a.ts, line 3 https://github.com/o/r/blob/abc/a.ts#L3-L3\n```\nif (x) {\n  y()\n```", "anna")
    d = tickets.to_adf(text)
    kinds = [b["type"] for b in d["content"]]
    assert kinds == ["paragraph", "heading", "bulletList", "heading", "paragraph", "bulletList", "codeBlock", "paragraph"]
    assert d["content"][2]["content"][0]["content"][0]["content"] == [{"type": "text", "text": "It works twice"}] and len(d["content"][2]["content"]) == 1
    link = d["content"][5]["content"][0]["content"][0]["content"][-1]
    assert link["marks"] == [{"type": "link", "attrs": {"href": "https://github.com/o/r/blob/abc/a.ts#L3-L3"}}]
    assert d["content"][6]["content"][0]["text"] == "if (x) {\n  y()" and {"type": "hardBreak"} in d["content"][0]["content"]
    assert "sent by anna" in text and '"text": ""' not in json.dumps(d)


def test_required_fields_of_jira():
    rows = [{"fieldId": "summary", "required": True}, {"fieldId": "priority", "required": True, "hasDefaultValue": True},
            {"fieldId": "c1", "name": "Severity", "required": True, "schema": {"type": "option"}, "allowedValues": [{"id": "1", "value": "High"}]},
            {"fieldId": "components", "name": "Components", "required": True, "schema": {"type": "array"}, "allowedValues": [{"id": "7", "name": "Web"}]},
            {"fieldId": "c2", "name": "Steps", "required": True, "schema": {"type": "string", "custom": "x:textarea"}}, {"fieldId": "c3", "name": "Who", "required": True, "schema": {"type": "user"}}]
    asked = tickets.asked_fields(rows)
    assert [(f["id"], f["kind"]) for f in asked] == [("c1", "one"), ("components", "many"), ("c2", "long"), ("c3", "unknown")] and asked[0]["options"] == [{"id": "1", "name": "High"}]
    assert tickets.field_value("many", "7") == [{"id": "7"}] and tickets.field_value("number", "3") == 3 and tickets.field_value("long", "a")["type"] == "doc"


def test_jira_creates_only_with_permission_and_says_why_not():
    seen = []

    def answer(r):
        seen.append(r)
        if r.url.path.endswith("/attachments"):
            return httpx.Response(200, json=[{}])
        body = json.loads(r.content)["fields"]
        if body["summary"] == "bad":
            return httpx.Response(400, json={"errorMessages": ["No."], "errors": {"priority": "Priority is required."}})
        if body["summary"] == "slow":
            raise httpx.ReadTimeout("late")
        if body["summary"] == "broken":
            return httpx.Response(503)
        return httpx.Response(201, json={"id": "1", "key": "KB-7", "self": "x"})
    reg = ToolRegistry(types.SimpleNamespace(get=lambda k: None, set=lambda *a: None))
    reg.register(served(JiraIntegration("https://jira.example", "a", "b"), answer))
    ask = lambda title, **k: asyncio.run(reg.call("jira.create_issue", {"fields": {"project": {"key": "KB"}, "issuetype": {"id": "1"}, "summary": title}}, **k))  # noqa: E731
    with pytest.raises(ToolPermissionError):
        ask("x")
    assert not seen
    r = ask("ok", allow_write=True)
    assert r.ok and r.data == {"key": "KB-7", "url": "https://jira.example/browse/KB-7"}
    r = ask("bad", allow_write=True)
    assert not r.ok and r.data == {"unknown": False} and "No. priority: Priority is required." in r.error
    n = len(seen)
    assert ask("slow", allow_write=True).data == {"unknown": True} and ask("broken", allow_write=True).data == {"unknown": True}
    assert len(seen) == n + 2                       # nobody knows whether it was created, so it is not sent twice
    assert asyncio.run(reg.call("jira.attach_file", {"key": "KB-7", "name": "s.jpg", "mime": "image/jpeg", "base64_content": "YWJj"}, allow_write=True)).ok
    up = seen[-1]
    assert up.method == "POST" and up.headers["x-atlassian-token"] == "no-check" and b'name="file"; filename="s.jpg"' in up.content and b"minorEdit" not in up.content


def test_jira_types_come_page_by_page():
    def answer(r):
        p = r.url.path
        if p.endswith("/project/KB"):
            return httpx.Response(200, json={"key": "KB", "name": "Kb"})
        if p.endswith("/mypermissions"):
            assert r.url.params["permissions"] == "CREATE_ISSUES" and r.url.params["projectKey"] == "KB"
            return httpx.Response(200, json={"permissions": {"CREATE_ISSUES": {"havePermission": True}}})
        at = int(r.url.params["startAt"])
        return httpx.Response(200, json={"issueTypes": [{"id": str(at), "name": f"T{at}", "subtask": at == 1}], "total": 3})
    r = asyncio.run(served(JiraIntegration("https://jira.example", "a", "b"), answer).ticket_types("KB"))
    assert r.data["may_create"] and [t["id"] for t in r.data["types"]] == ["0", "2"]


def test_another_tool():
    got = []

    def answer(r):
        got.append(r)
        return httpx.Response(201, json={"result": {"number": "INC 1"}})
    t = TicketToolIntegration("NetOps", "https://desk.example/api/incident", "X-Key", "abc", '{"short": "{title}", "more": {"text": ["{description}"]}, "kind": 3}', "result.number",
                              "https://desk.example/i?n={key}", transport=httpx.MockTransport(answer))
    r = asyncio.run(t.create('A "quoted" {description}', "Line\nnext"))
    assert r.data == {"key": "INC 1", "url": "https://desk.example/i?n=INC%201"} and got[0].headers["x-key"] == "abc"
    assert json.loads(got[0].content) == {"short": 'A "quoted" {description}', "more": {"text": ["Line\nnext"]}, "kind": 3} and str(got[0].url) == "https://desk.example/api/incident"
    t.key_at = "id"
    assert asyncio.run(t.create("a", "b")).data == {"unknown": True}
    with pytest.raises(ValueError):
        TicketToolIntegration("x", "https://desk.example", body="[]")


def test_create_link_dismiss_and_the_next_run(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        run_id, ws, repos, hub = with_documents(client, c)
        fid, gap = hub["feature_id"], f"/api/runs/{run_id}/gap"
        client.post(f"{gap}/{fid}", json={"repositories": [{"id": repos["event-service"], "branch": "develop"}]})
        wait(client, run_id, fid, "done")
        sent = len(mock_data.SENT)
        items = {i["requirement"][4:]: i for i in client.get(f"{gap}/{fid}").json()["items"]}
        a, b, *_ = [k for k, i in items.items()]
        one = f"{gap}/{fid}/{a}"
        before = next(f for f in client.get(gap).json()["features"] if f["feature_id"] == fid)
        assert before["actions"] == {"gaps": before["counts"]["partial"] + before["counts"]["not_found"] + before["counts"]["cannot_verify"], "with_ticket": 0, "dismissed": 0}

        # prepared from the requirement and the result, but not possible before somebody allowed it
        d = client.get(f"{one}/ticket").json()
        assert items[a]["text"][:60] in d["title"] and items[a]["text"] in d["description"] and d["criteria"] and not d["where"]["ready"]
        assert "mock-org/event-service" in d["description"] and "github.com" not in d["evidence"]         # made-up code has no address
        new = {"title": d["title"] + " now", "description": d["description"], "criteria": ["First", "Second"], "evidence": d["evidence"], "parent": None}
        assert client.post(f"{one}/ticket", json=new).status_code == 409 and len(mock_data.SENT) == sent

        put = lambda **k: client.put(f"/api/projects/{ws}/tickets", json={"on": True, "project": "mock", "type_id": "10001", "labels": ["gap"], **k})  # noqa: E731
        assert put(project="NOPE").status_code == 422 and "may not create" in put(project="LOCKED").json()["detail"] and put(labels=["a b"]).status_code == 422 and put(type_id="").status_code == 422
        assert "Severity" in put(type_id="10004").json()["detail"] and "cannot fill in" in put(type_id="10009").json()["detail"] and put(tool="other").status_code == 422
        assert put(type_id="10004", fields={"customfield_1": "2"}).json()["fields"]["customfield_1"]["value"] == "2"
        assert client.get(f"/api/projects/{ws}/tickets/jira/MOCK", params={"type_id": "10004"}).json()["asked"][0]["options"][0] == {"id": "1", "name": "High"}

        d = client.get(f"{one}/ticket").json()
        assert d["where"]["ready"] and d["parents"][0]["key"] == "MOCK-101" and d["parent"] == "MOCK-101"
        assert client.post(f"{one}/ticket", json={**new, "parent": "MOCK-102"}).status_code == 422
        r = client.post(f"{one}/ticket", json={**new, "parent": "MOCK-101"})
        assert r.status_code == 201, r.text
        f = mock_data.SENT[-1]["fields"]
        assert len(mock_data.SENT) == sent + 1 and f["summary"] == new["title"] and f["parent"] == {"key": "MOCK-101"} and f["labels"] == ["gap"] and f["customfield_1"] == {"id": "2"}
        assert "First" in json.dumps(f["description"]) and "Evidence" in json.dumps(f["description"])
        t = r.json()["item"]["tickets"][0]
        assert t["origin"] == "created" and t["status"] == "To Do" and not t["closed"] and t["mock"]
        assert client.post(f"{one}/ticket", json=new).status_code == 409 and len(mock_data.SENT) == sent + 1      # not twice by mistake

        # a ticket that is being created holds the place
        with c.session_factory() as db:
            row = db.query(GapAction).filter_by(requirement=a).one()
            db.add(GapAction(**{k: getattr(row, k) for k in ("workspace_id", "feature_key", "text_key", "run_of", "requirement", "text", "kind", "found", "origin", "tool", "title", "why", "reason", "by")}, key=""))
            db.commit()
        assert "right now" in client.post(f"{one}/ticket", json={**new, "again": True}).json()["detail"]
        assert len(client.get(f"{gap}/{fid}").json()["items"][0]["tickets"]) == 1
        with c.session_factory() as db:
            db.query(GapAction).filter_by(key="").delete()
            db.commit()

        # a ticket that exists
        two = f"{gap}/{fid}/{b}"
        s = client.get(f"{two}/similar", params={"words": "notify learners"}).json()
        assert [x["key"] for x in s["rows"]][:1] == ["MOCK-901"] and s["mock"] and not any(x["closed"] for x in s["rows"])
        found = lambda **k: [x["key"] for x in client.get(f"{two}/similar", params={"words": "department", **k}).json()["rows"]]  # noqa: E731
        assert "MOCK-902" not in found() and "MOCK-902" in found(closed=True)
        assert "was not found" in client.get(f"{two}/similar", params={"words": "mock-404"}).json()["error"]
        assert client.post(f"{two}/link", json={"key": "nothing"}).status_code == 422
        g = client.post(f"{two}/link", json={"key": "https://x.atlassian.net/browse/MOCK-901?x=1"}).json()
        assert g["tickets"][0]["key"] == "MOCK-901" and g["tickets"][0]["origin"] == "linked" and g["tickets"][0]["status"] == "To Do"
        assert client.post(f"{two}/link", json={"key": "MOCK-901"}).status_code == 409
        assert client.post(f"{two}/link", json={"key": "INC-9", "other": True, "url": "javascript:alert(1)"}).status_code == 422
        assert len(client.post(f"{two}/link", json={"key": "INC-9", "other": True, "url": "https://desk.example/9"}).json()["tickets"]) == 2
        mock_data.TICKETS["MOCK-901"]["status"] = ("Done", "done")
        try:
            now = {i["requirement"][4:]: i for i in client.post(f"{gap}/{fid}/tickets/refresh").json()["items"]}
        finally:
            mock_data.TICKETS["MOCK-901"]["status"] = ("To Do", "new")
        assert now[b]["tickets"][0]["closed"] and now[a]["tickets"][0]["status"] == "To Do"
        assert len(client.delete(f"{two}/actions/{g['tickets'][0]['id']}").json()["tickets"]) == 1 and client.delete(f"{two}/actions/{g['tickets'][0]['id']}").status_code == 404

        # dismissed: no longer counted, but shown with the reason, also in the SDD and the report
        x = next(k for k, i in now.items() if i["classification"] in ("partial", "not_found", "cannot_verify") and k not in (a, b))
        assert client.post(f"{gap}/{fid}/{x}/dismiss", json={"why": "false_positive", "reason": "  "}).status_code == 422
        version = sdd(client, run_id, fid)["version"]
        g = client.post(f"{gap}/{fid}/{x}/dismiss", json={"why": "false_positive", "reason": "It is in the shared library."}).json()
        assert g["dismissed"]["reason"] == "It is in the shared library." and not g["dismissed"]["earlier_run"] and g["classification"] == now[x]["classification"]
        assert client.post(f"{gap}/{fid}/{x}/dismiss", json={"why": "not_needed", "reason": "again"}).status_code == 409
        after = next(f for f in client.get(gap).json()["features"] if f["feature_id"] == fid)
        assert after["actions"]["dismissed"] == 1 and after["actions"]["gaps"] == before["actions"]["gaps"] - 1 and sum(after["counts"][k] for k in ("implemented", "partial", "not_found", "cannot_verify", "unchecked")) == len(items) - 1
        doc = sdd(client, run_id, fid)
        assert "Dismissed as a false positive: It is in the shared library." in doc["markdown"] and doc["version"] >= version and doc["status"] == "draft"
        md = client.get(f"{gap}/{fid}/report.md").text
        assert "Dismissed as a false positive: It is in the shared library" in md and f"Ticket {t['key']} (To Do)" in md and "1 result(s) were dismissed" in md

        # the next run has other features and GAP checks, but the same feature of the project and the same wording
        with c.session_factory() as db:
            f = db.get(Feature, fid)
            assert f.master_id and {r.feature_key for r in db.query(GapAction)} == {f.master_id}
            again = [{"text": items[x]["text"], "requirement": "REQ:NEW-1", "classification": "not_found", "override": None},
                     {"text": items[a]["text"].rstrip(".") + " soon.", "requirement": "REQ:NEW-2", "classification": "not_found", "override": None}, {"text": "Something else entirely.", "requirement": "REQ:NEW-3", "classification": "partial", "override": None}]
            tickets.attach(db, ws, f.master_id, "another-run", again)
        assert again[0]["dismissed"]["reason"] == "It is in the shared library." and again[0]["dismissed"]["earlier_run"]
        assert not again[1]["tickets"] and again[1]["earlier"][0]["key"] == t["key"]      # another wording: a hint only
        assert not again[2]["earlier"] and tickets.actions(again) == {"gaps": 2, "with_ticket": 0, "dismissed": 1}

        g = client.delete(f"{gap}/{fid}/{x}/actions/{g['dismissed']['id']}").json()
        assert g["dismissed"] is None and "Dismissed as" not in sdd(client, run_id, fid)["markdown"]
        client.put(f"/api/projects/{ws}/tickets", json={"on": False})
        assert client.post(f"{two}/ticket", json={**new, "again": True}).status_code == 409 and len(mock_data.SENT) == sent + 1
        with c.session_factory() as db:      # a deleted project leaves nothing here
            from app.domain.delete_project import delete_rows
            delete_rows(db, ws)
            db.commit()
            assert db.query(GapAction).count() == 0


def test_a_failed_ticket_leaves_nothing_behind(make_container, monkeypatch):
    c = make_container()
    with TestClient(create_app(c)) as client:
        run_id, ws, repos, hub = with_documents(client, c)
        fid, gap = hub["feature_id"], f"/api/runs/{run_id}/gap"
        client.post(f"{gap}/{fid}", json={"repositories": [{"id": repos["event-service"], "branch": "develop"}], "limit": 0})
        wait(client, run_id, fid, "done")
        client.put(f"/api/projects/{ws}/tickets", json={"on": True, "project": "MOCK", "type_id": "10001"})
        a = client.get(f"{gap}/{fid}").json()["items"][0]["requirement"][4:]
        body = {"title": "A title", "description": "Text"}
        call = c.tools.call

        async def fails(name, args, **k):
            r = await call(name, args, **k)
            if name == "jira.create_issue":
                r.ok, r.data, r.error = False, {"unknown": unknown}, "Jira said so."
            return r
        monkeypatch.setattr(c.tools, "call", fails)
        for unknown, code, text in ((False, 422, "No ticket was created. Jira said so."), (True, 502, "do not send it again")):
            r = client.post(f"{gap}/{fid}/{a}/ticket", json=body)
            assert r.status_code == code and text in r.json()["detail"]
        with c.session_factory() as db:
            assert db.query(GapAction).count() == 0


def test_a_wrong_setting_does_not_stop_the_app():
    from app.config import Settings
    from app.tools.factory import build_tool_registry
    s = Settings(_env_file=None, use_mock_integrations=True, ticket_tool_url="https://desk.example", ticket_tool_body="{title}")
    assert "ticket_tool" not in build_tool_registry(s, None).integrations()
    s = s.model_copy(update={"ticket_tool_body": '{"a": "{title}"}'})
    assert build_tool_registry(s, None).integrations()["ticket_tool"].mock
