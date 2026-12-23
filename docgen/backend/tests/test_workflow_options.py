"""Quarters, the import checklist, repositories of several kinds, document types added by users, downloads and caching."""
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.api.sources import parse_repo
from app.cache import SqliteCache
from app.llm.router import WorkspaceLLMPolicy
from app.main import create_app
from tests.conftest import GOOD_PROBE
from tests.flow import approve, start, to_gate_b
from tests.test_stage2_api import ready_run


def _ws(client, run_id):
    return client.get(f"/api/runs/{run_id}").json()["workspace_id"]


# ------------------------------------------------------------------ cache

def test_cache_file_survives_a_restart(tmp_path):
    path = str(tmp_path / "c.db")
    SqliteCache(path, 60).set("k", {"a": [1]})
    again = SqliteCache(path, 60)
    assert again.get("k") == {"a": [1]}
    again.set("old", 1, ttl=-1)
    assert again.get("old") is None


@pytest.mark.asyncio
async def test_model_answers_are_reused_after_a_restart_and_after_a_fallback(make_container):
    def responder(alias, req):
        return GOOD_PROBE if alias == "online-x" else "__ERROR__"

    first = make_container(responder=responder)
    t = first.prompts.get("system.model_readiness_probe")
    args = ("system.model_readiness_probe", {"questions": t.fixtures["questions"]}, t.fixtures["sources"],
            WorkspaceLLMPolicy(allow_online=True))
    a = await first.runner.run(*args)
    assert not a.cache_hit and a.model_alias == "online-x"
    second = make_container(responder=responder)          # a new process: only the file is shared
    b = await second.runner.run(*args)
    assert b.cache_hit and b.data == a.data
    assert not (await second.runner.run(*args, refresh=True)).cache_hit


# ------------------------------------------------------------------ step 1 and 2

def test_quarters_can_be_added_and_drive_the_checklist(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id = ready_run(client)
        ws_id = _ws(client, run_id)
        r = client.put(f"/api/workspaces/{ws_id}/releases", json={"releases": ["Q15", "Q14"]})
        assert r.status_code == 200 and r.json()["releases"] == ["Q14", "Q15"]
        assert "Q15" in client.get("/api/stages").json()["releases"]
        assert client.put(f"/api/workspaces/{ws_id}/releases", json={"releases": ["Quarter 15"]}).status_code == 422

        body = client.get(f"/api/runs/{run_id}/imports/by-release").json()
        assert [x["release"] for x in body["releases"]] == ["Q14", "Q15"] and body["mock"] is True
        assert all(x["error"] is None for x in body["releases"])
        listed = {i["key"] for x in body["releases"] for i in x["items"]}
        single = {i["key"] for q in ("Q14", "Q15") for i in
                  client.get(f"/api/runs/{run_id}/imports/browse", params={"release": q}).json()["items"]}
        assert listed == single


# ------------------------------------------------------------------ step 6

@pytest.mark.parametrize("text,expected", [
    ("org/repo", "org/repo"), ("https://github.com/org/repo", "org/repo"), ("https://github.com/org/repo.git", "org/repo"),
    ("git@github.com:org/my.repo.git", "org/my.repo"), ("https://github.com/org/repo/tree/develop/src", "org/repo"),
    ("https://gitlab.com/org/repo", None), ("just words", None), ("", None),
])
def test_parse_repo(text, expected):
    assert parse_repo(text) == expected


def test_many_repositories_per_kind(make_container):
    with TestClient(create_app(make_container())) as client:
        ws_id = _ws(client, ready_run(client))
        url = f"/api/workspaces/{ws_id}/repositories/bulk"
        r = client.post(url, json={"kind": "frontend", "links": [
            "https://github.com/mock-org/igot-portal", "mock-org/igot-portal", "not a link", "mock-org/event-service"]}).json()
        assert [x["full_name"] for x in r["added"]] == ["mock-org/igot-portal", "mock-org/event-service"]
        assert len(r["skipped"]) == 2
        again = client.post(url, json={"kind": "mobile", "links": ["mock-org/igot-portal"]}).json()
        assert again["added"] == [] and "frontend" in again["skipped"][0]["reason"]


def test_removing_a_mapped_repository_keeps_step_6_working(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, ws_id = to_gate_b(client, "Event Hub")
        repos = client.get(f"/api/workspaces/{ws_id}/repositories").json()
        repos = repos["repositories"] if isinstance(repos, dict) else repos
        before = len(client.get(f"/api/runs/{run_id}/sources").json()["features"][0]["repositories"])
        assert client.delete(f"/api/workspaces/{ws_id}/repositories/{repos[0]['id']}").status_code < 300
        after = client.get(f"/api/runs/{run_id}/sources")
        assert after.status_code == 200 and len(after.json()["features"][0]["repositories"]) == before - 1


# ------------------------------------------------------------------ steps 5 and 13

def test_added_document_type_is_generated_and_everything_can_be_downloaded(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        run_id, _ = to_gate_b(client, "Event Hub")
        new = {"title": "Support runbook", "sections": [{"title": "Common problems", "guidance": "Problems and what to do."}]}
        assert client.post(f"/api/runs/{run_id}/stages/5/reopen").status_code == 200
        assert start(client, run_id, 5)["status"] == "awaiting_review"
        made = client.post(f"/api/runs/{run_id}/document-types", json=new)
        assert made.status_code == 201, made.text
        assert made.json()["code"] == "K" and made.json()["custom"] is True
        assert client.post(f"/api/runs/{run_id}/document-types", json=new).status_code == 409   # same title
        feats = client.get(f"/api/runs/{run_id}/features").json()
        assert "K" in [t["code"] for t in feats["document_types"]] and "K" in feats["features"][0]["documents"]

        assert client.post(f"/api/runs/{run_id}/stages/5/confirm").status_code == 200
        start(client, run_id, 6)
        ids = [s["id"] for f in client.get(f"/api/runs/{run_id}/sources").json()["features"] for s in f["sources"]
               if s["verification"] == "suggested"]
        if ids:
            client.patch(f"/api/runs/{run_id}/sources", json={"ids": ids, "included": False})
        r = client.post(f"/api/runs/{run_id}/stages/6/confirm")
        assert r.status_code == 200, r.text
        start(client, run_id, 7); approve(client, run_id, 7)
        for n in (8, 9):
            assert start(client, run_id, n)["status"] == "completed", n
        start(client, run_id, 10)
        for f in client.get(f"/api/runs/{run_id}/requirements").json()["features"]:
            for i, cf in enumerate(f["set"]["conflicts"] if f["set"] else []):
                client.post(f"/api/runs/{run_id}/features/{f['feature']['id']}/conflicts/{i}",
                            json={"resolution": "prefer", "prefer": cf["requirements"][0]})
        approve(client, run_id, 10)
        assert start(client, run_id, 11)["status"] == "completed"
        start(client, run_id, 12); approve(client, run_id, 12)
        st = start(client, run_id, 13)
        assert st["status"] == "completed" and st["output"]["failed"] == 0, st

        docs = client.get(f"/api/runs/{run_id}/documents").json()["documents"]
        mine = next(d for d in docs if d["code"] == "K")
        assert "Common problems" in client.get(f"/api/runs/{run_id}/documents/{mine['id']}").json()["markdown"]

        e = next(d for d in docs if d["diagrams"])
        dl = client.get(f"/api/runs/{run_id}/documents/{e['id']}/download")
        assert dl.status_code == 200 and "attachment" in dl.headers["content-disposition"] and "```mermaid" in dl.text
        z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/runs/{run_id}/documents.zip").content))
        assert len([n for n in z.namelist() if n.endswith(".md")]) == len(docs)
        assert any(n.endswith("support-runbook.md") for n in z.namelist())


def test_sections_of_a_document_share_the_start_of_the_prompt(make_container):
    """Local models can then reuse the part of the prompt they have already read."""
    c = make_container()
    with TestClient(create_app(c)) as client:
        run_id, _ = to_gate_b(client, "Event Hub")
        start(client, run_id, 11); start(client, run_id, 12); approve(client, run_id, 12)
        fake = c.router.providers["fake_local"]
        fake.calls.clear()
        start(client, run_id, 13)
        users = [r.messages[0]["content"] for _, r in fake.calls if '"section"' in r.messages[0]["content"]]
        heads = {u.split("INPUTS")[0] for u in users}
        assert users and len(heads) < len(users)


def test_checklist_lists_stories_and_tasks_under_each_epic(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id = ready_run(client)
        items = {i["key"]: i for r in client.get(f"/api/runs/{run_id}/imports/by-release").json()["releases"] for i in r["items"]}
        hub = items["MOCK-101"]
        assert hub["adhoc"] is False and [k["key"] for k in hub["children"]] == ["MOCK-1011", "MOCK-1012"]
        assert all(k["type"] == "Story" and k["status"] for k in hub["children"])


@pytest.mark.parametrize("title,parent,expected", [
    ("Q5 | Ad-Hoc Requests | AI Tools", None, True), ("Q5 | Ad - Hoc | Survey", None, True), ("Adhoc fix", None, True),
    ("Q4 | Privacy Policy", "Q4 | Ad-Hoc Requests | UI", True), ("Q4 | Add-On | Roles", "Q4 | Tech Debt", False), (None, None, False),
])
def test_is_adhoc(title, parent, expected):
    from app.api.imports import is_adhoc
    assert is_adhoc({"fields": {"summary": title, "parent": {"fields": {"summary": parent}} if parent else None}}) is expected


@pytest.mark.asyncio
async def test_jira_page_marker_survives_secret_redaction():
    """A key containing "token" would be blanked, and every page after the first would fail."""
    from app.security import redact
    from app.tools.jira import JiraIntegration

    class Http:
        async def get(self, url, params):
            return type("R", (), {"json": lambda self: {"issues": [], "nextPageToken": "abc123"}})()

    jira = JiraIntegration("https://x", "e", "t")
    jira.http = Http()
    assert redact((await jira.search("project = X")).data)["next_page"] == "abc123"


def _ticket(summary, kind="Improvement", versions=(), parent=None):
    return {"fields": {"summary": summary, "issuetype": {"name": kind}, "fixVersions": [{"name": v} for v in versions],
                       "parent": {"key": "KB-1", "fields": {"summary": parent}} if parent else None}}


def test_kind_and_quarter_of_a_ticket():
    from app.api.imports import kind_of, quarters_of
    assert kind_of(_ticket("Hot Fixes - NLW")) == kind_of(_ticket("Q6 | HotFix | Admin", "Task")) == "hotfix"
    assert kind_of(_ticket("Link missing", "Defect", ["Hotfixes web 18.02.26"])) == "hotfix"
    assert kind_of(_ticket("CA flag", versions=["32.1 Adhoc and HF 17.02.26"])) == "hotfix"
    assert kind_of(_ticket("Avoid transactions")) == "improvement" and kind_of(_ticket("x", "Defect")) == "other"
    assert quarters_of(_ticket("Q8 & Q9 | Chatbot", parent="Q7 | AI")) == {"Q8", "Q9"}   # its own title wins
    assert quarters_of(_ticket("Fix", parent="Q7 | AI")) == {"Q7"} and quarters_of(_ticket("FAQ1 page")) == set()
