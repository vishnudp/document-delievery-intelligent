"""Feature master, versions across runs, choosing features in step 5, and deleting documents."""
import io
import zipfile

from fastapi.testclient import TestClient

from app.main import create_app
from app.models import DocumentVersion
from app.pipeline import engine
from app.pipeline.handlers.stage13_generate import save_version
from tests.flow import start
from tests.test_branches_and_single_types import SECTIONS, _to_step5
from tests.test_stage1_api import BODY, wait_for

TOPICS = {"Platform Overview", "System Architecture", "Data Pipeline", "Monitoring"}


def _masters(client, ws=None):
    return {f["name"]: f for f in client.get("/api/library/features", params={"workspace_id": ws} if ws else {}).json()["features"]}


def _write(c, run_id, fid, code="C", status="draft"):
    with c.session_factory() as db:
        v = save_version(db, run_id, fid, code, f"Doc {code}", {"sections": [], "path": f"docs/x/{code}.md"}, [], "fp", status=status)
        db.commit()
        return v.id, v.version


def test_feature_master(make_container):
    with TestClient(create_app(make_container())) as client:
        ws = client.post("/api/workspaces", json={**BODY, "name": "Another project"}).json()["id"]
        assert set(_masters(client)) == TOPICS and all(f["category"] == "other" for f in _masters(client).values())
        r = client.post("/api/library/features", json={"workspace_id": ws, "category": "other", "lines": ["Security model", "monitoring", "x"]}).json()
        assert [a["name"] for a in r["added"]] == ["Security model"] and len(r["skipped"]) == 2
        r = client.post("/api/library/features", json={"workspace_id": ws, "category": "product", "lines": ["MOCK-101", "Certificates", "https://example.com/x"]}).json()
        assert [a["name"] for a in r["added"]] == ["Event Hub", "Certificates"] and "Not a feature" in r["skipped"][0]["reason"]
        m = _masters(client)
        assert m["Event Hub"]["jira_key"] == "MOCK-101"
        assert client.patch(f"/api/library/features/{m['Event Hub']['id']}", json={"name": "Other"}).status_code == 422
        assert client.patch(f"/api/library/features/{m['Certificates']['id']}", json={"name": "Certs"}).status_code == 200
        assert client.delete(f"/api/library/features/{m['Certificates']['id']}").status_code == 200
        run_id, ws = _to_step5(client)   # imported features join their project's master, without duplicates
        m = _masters(client, ws)
        assert m["Event Hub"]["runs"] == 1 and "AI Tutor" in m
        assert client.delete(f"/api/library/features/{m['Event Hub']['id']}").status_code == 409


def test_new_documents_for_a_topic_start_at_step_5(make_container):
    with TestClient(create_app(make_container())) as client:
        ws = client.post("/api/workspaces", json=BODY).json()
        first = ws["latest_run_id"]
        ids = [_masters(client)["System Architecture"]["id"]]
        body = {"workspace_id": ws["id"], "feature_ids": ids}
        assert client.post("/api/library/runs", json=body).status_code == 409   # step 1 is not done
        start(client, first, 1)
        r = client.post("/api/library/runs", json=body)
        assert r.status_code == 201 and r.json()["run_id"] == first   # nothing was imported: the empty run is used
        assert wait_for(client, first, 5)["status"] == "awaiting_review"
        f = client.get(f"/api/runs/{first}/features").json()["features"][0]
        assert (f["name"], f["doc_mode"], f["documents"]) == ("System Architecture", "recommended", ["A", "B", "C", "E", "F"])
        # a second request gets its own run; both stay reachable
        second = client.post("/api/library/runs", json=body).json()["run_id"]
        assert second != first and wait_for(client, second, 5)["status"] == "awaiting_review"
        assert [x["number"] for x in client.get(f"/api/library/workspaces/{ws['id']}/runs").json()["runs"]] == [2, 1]
        assert client.post(f"/api/runs/{second}/stages/5/confirm").status_code == 200
        start(client, second, 6)
        ex = {e["key"]: e for e in client.get(f"/api/runs/{second}/sources").json()["features"][0]["expectations"]}
        assert ex["requirements_doc"]["label"] == "Source document" and "jira_issue" not in ex


def test_choose_features_in_step_5(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, _ = _to_step5(client)
        m = _masters(client)
        url = f"/api/runs/{run_id}/features/selection"

        def scope():
            return {f["name"]: f for f in client.get(f"/api/runs/{run_id}/features").json()["features"]
                    if f["action"] in ("create", "update") and f["resolution"] in ("resolved", "manual")}

        before = scope()
        assert client.put(url, json={"add": [m["Monitoring"]["id"]], "remove": [before["AI Tutor"]["id"]]}).status_code == 200
        now = scope()
        assert set(now) == {"Event Hub", "Monitoring"} and now["Monitoring"]["documents"]
        assert client.put(url, json={"remove": [f["id"] for f in now.values()]}).status_code == 422
        client.put(url, json={"add": [m["AI Tutor"]["id"]]})   # back again: the same feature, not a second one
        assert scope()["AI Tutor"]["id"] == before["AI Tutor"]["id"]
        # running step 3 again keeps the added topic
        assert client.post(f"/api/runs/{run_id}/stages/3/reopen").status_code == 200
        start(client, run_id, 3)
        fs = {f["name"]: f for f in client.get(f"/api/runs/{run_id}/features").json()["features"]}
        assert fs["Monitoring"]["resolution"] == "manual" and fs["Monitoring"]["master_id"] == m["Monitoring"]["id"]


def test_versions_continue_across_runs_and_can_be_deleted(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        run1, ws = _to_step5(client)
        hub = _masters(client)["Event Hub"]["id"]
        fid = next(f["id"] for f in client.get(f"/api/runs/{run1}/features").json()["features"] if f["name"] == "Event Hub")
        v1, v2 = _write(c, run1, fid), _write(c, run1, fid)
        run2 = client.post("/api/library/runs", json={"workspace_id": ws, "feature_ids": [hub]}).json()["run_id"]
        wait_for(client, run2, 5)
        fid2 = client.get(f"/api/runs/{run2}/features").json()["features"][0]["id"]
        v3 = _write(c, run2, fid2)
        assert [v1[1], v2[1], v3[1]] == [1, 2, 3]

        def docs():
            return [(d["version"], d["latest"], d["status"]) for d in
                    client.get("/api/library/documents", params={"feature_id": hub}).json()["documents"]]

        assert docs() == [(3, True, "draft"), (2, False, "draft"), (1, False, "superseded")]
        assert len(client.get(f"/api/runs/{run2}/documents/{v3[0]}").json()["history"]) == 3
        z = zipfile.ZipFile(io.BytesIO(client.post("/api/library/documents/zip", json={"ids": [v1[0], v3[0]]}).content))
        assert sorted(z.namelist()) == ["event-hub/C-v1.md", "event-hub/C-v3.md"]
        # delete: the run falls back to its previous version, and a deleted number is never used again
        assert client.post("/api/library/documents/delete", json={"ids": [v2[0], v3[0]]}).json() == {"deleted": 2}
        assert docs() == [(1, True, "draft")]
        assert _write(c, run2, fid2)[1] == 4
        with c.session_factory() as db:
            assert db.get(DocumentVersion, v1[0]).is_latest
        assert client.get(f"/api/runs/{run2}/documents/{v3[0]}").status_code == 404
        assert client.delete(f"/api/library/features/{hub}").status_code == 409   # still has documents
        # not while a step is using the documents, and not for a reader
        assert client.post("/api/library/documents/delete", json={"ids": [v1[0]]}, headers={"X-User": "bob"}).status_code == 403
        with c.session_factory() as db:
            engine.get_stage(db, run1, 13).status = "running"
            db.commit()
        assert client.post("/api/library/documents/delete", json={"ids": [v1[0]]}).status_code == 409


def test_added_types_with_the_same_code_are_different_documents(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        run_id, _ = _to_step5(client)
        f = client.get(f"/api/runs/{run_id}/features").json()["features"][0]
        code = client.post(f"/api/runs/{run_id}/document-types", json={"title": "Runbook", "sections": SECTIONS}).json()["code"]
        _write(c, run_id, f["id"], code)
        d = client.get("/api/library/documents").json()["documents"]
        assert [(x["doc_key"], x["doc_title"], x["version"]) for x in d] == [("x-runbook", "Runbook", 1)]
