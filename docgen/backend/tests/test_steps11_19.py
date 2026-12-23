"""Steps 11-19 end to end through the API, with mock integrations, the deterministic fake model and the
real Mermaid CLI when it is installed."""
import shutil

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import create_app
from app.models import StageEvent
from app.pipeline.handlers import stage17_publish
from app.tools import mock_code
from tests.flow import approve, start, to_gate_b


def doc(client, run_id, label, code):
    d = next(x for x in client.get(f"/api/runs/{run_id}/documents").json()["documents"]
             if label in x["feature"] and x["code"] == code)
    return client.get(f"/api/runs/{run_id}/documents/{d['id']}").json()


def test_steps_11_to_21(make_container, monkeypatch):
    with TestClient(create_app(make_container())) as client:
        run_id, ws_id = to_gate_b(client)

        # ---- 11: analysis from pinned code
        st = start(client, run_id, 11)
        assert st["status"] == "completed", st
        an = {a["feature"]["label"]: a for a in client.get(f"/api/runs/{run_id}/analysis").json()["features"]}
        hub = next(v for k, v in an.items() if "Event Hub" in k)
        assert {f"{e['method']} {e['path']}" for e in hub["endpoints"]} == {
            "GET /api/events", "POST /api/events/publish", "GET /api/events/{id}", "DELETE /api/events/{id}"}
        assert all(e["code_section"] for e in hub["endpoints"])
        rec = hub["reconciliation"]
        assert len(rec["matched"]) == 2 and len(rec["only_in_code"]) == 2 and rec["only_in_postman"] == []
        assert hub["openapi_valid"] and "/api/events/publish" in hub["openapi"]["paths"]
        assert "requestBody" in hub["openapi"]["paths"]["/api/events/publish"]["post"]  # example from Postman
        comp = hub["diagrams"][0]
        assert "mock_org_igot_portal -->" in comp["mermaid"] and "MongoDB" in comp["mermaid"]
        assert hub["change_impact"]["api_added"]  # existing api.md only documented GET /api/events

        # ---- 12: Gate C (technical review)
        assert start(client, run_id, 12)["status"] == "awaiting_review"
        approve(client, run_id, 12)

        # ---- 13: generation
        st = start(client, run_id, 13)
        assert st["status"] == "completed", st
        assert st["output"]["generated"] == 18 and st["output"]["failed"] == 0
        srs = doc(client, run_id, "Event Hub", "C")
        reqs = client.get(f"/api/runs/{run_id}/requirements").json()["features"]
        hub_reqs = next(f for f in reqs if "Event Hub" in f["feature"]["label"])["requirements"]
        assert all(r["req_id"] in srs["markdown"] for r in hub_reqs if r["status"] != "rejected")
        api = doc(client, run_id, "Event Hub", "D")
        assert "`/api/events/publish`" in api["markdown"] and '"openapi": "3.0.3"' in api["markdown"]
        hld = doc(client, run_id, "Event Hub", "F")
        assert "[^1]:" in hld["markdown"] and hld["citations"] > 0
        assert "J" not in {d["code"] for d in client.get(f"/api/runs/{run_id}/documents").json()["documents"]}
        assert "Not assessed" not in doc(client, run_id, "Event Hub", "H")["markdown"]

        # ---- 14: draws the diagrams, and validation passes
        st = start(client, run_id, 14)
        assert st["status"] == "completed", st["output"]["errors"] if st["output"] else st
        e = doc(client, run_id, "Event Hub", "E")
        if shutil.which("mmdc"):
            assert st["output"]["diagrams"]["rendered"] >= 2 and "![" in e["markdown"] and "```mermaid" not in e["markdown"]
            svg = e["diagrams"][0]["svg"]
            assert client.get(f"/api/runs/{run_id}/diagrams/{svg}").headers["content-type"].startswith("image/svg")
        assert client.get(f"/api/runs/{run_id}/diagrams/..%2Fsecret.svg").status_code in (400, 404)

        # ---- 15: Gate D. Per-document review, an edit, a change request round trip
        assert start(client, run_id, 15)["status"] == "awaiting_review"
        docs = client.get(f"/api/runs/{run_id}/documents").json()["documents"]
        assert client.post(f"/api/runs/{run_id}/gates/15/decision", json={"decision": "approve"}).status_code == 422
        overview = next(d for d in docs if "Event Hub" in d["feature"] and d["code"] == "A")
        full = client.get(f"/api/runs/{run_id}/documents/{overview['id']}").json()
        bad = client.put(f"/api/runs/{run_id}/documents/{overview['id']}/markdown",
                         json={"markdown": full["markdown"] + "\nAlso see DELETE /api/nowhere.\n"}).json()
        assert any("DELETE /api/nowhere" in i["message"] for i in bad["issues"])
        assert client.post(f"/api/runs/{run_id}/documents/{bad['id']}/review", json={"decision": "approve"}).status_code == 422
        good = client.put(f"/api/runs/{run_id}/documents/{bad['id']}/markdown",
                          json={"markdown": full["markdown"] + "\nReviewed by the documentation team.\n"}).json()
        assert good["origin"] == "human" and good["version"] == 3
        # approving the rest together with the gate never passes over an error or a requested change, and changes nothing then
        broken = client.put(f"/api/runs/{run_id}/documents/{good['id']}/markdown",
                            json={"markdown": full["markdown"] + "\nAlso see DELETE /api/nowhere.\n"}).json()
        ids = [d["id"] for d in client.get(f"/api/runs/{run_id}/documents").json()["documents"]]
        r = client.post(f"/api/runs/{run_id}/gates/15/decision", json={"decision": "approve", "documents": ids})
        assert r.status_code == 422 and "1 document(s)" in r.json()["detail"], r.text
        assert all(d["status"] == "draft" for d in client.get(f"/api/runs/{run_id}/documents").json()["documents"])
        good = client.put(f"/api/runs/{run_id}/documents/{broken['id']}/markdown",
                          json={"markdown": full["markdown"] + "\nReviewed by the documentation team.\n"}).json()
        user_manual = next(d for d in docs if "AI Tutor" in d["feature"] and d["code"] == "I")
        assert client.post(f"/api/runs/{run_id}/documents/{user_manual['id']}/review",
                           json={"decision": "request_changes"}).status_code == 422
        client.post(f"/api/runs/{run_id}/documents/{user_manual['id']}/review",
                    json={"decision": "request_changes", "comment": "Add the sign-in step."})
        rc = client.post(f"/api/runs/{run_id}/gates/15/decision",
                         json={"decision": "request_changes", "comment": "AI Tutor manual needs work"})
        assert rc.json()["returned_to"] == 13
        st = start(client, run_id, 13)
        assert st["output"]["generated"] == 1 and st["output"]["kept"] == 17, st["output"]
        assert start(client, run_id, 14)["status"] == "completed"
        assert start(client, run_id, 15)["status"] == "awaiting_review"
        docs = client.get(f"/api/runs/{run_id}/documents").json()["documents"]
        first, rest = docs[0], [d["id"] for d in docs[1:]]
        assert client.post(f"/api/runs/{run_id}/documents/{first['id']}/review", json={"decision": "approve"}).status_code == 200
        r = client.post(f"/api/runs/{run_id}/gates/15/decision", json={"decision": "approve", "documents": rest})  # one click
        assert r.status_code == 200, r.text
        docs = client.get(f"/api/runs/{run_id}/documents").json()["documents"]
        assert {(d["status"], d["reviewed_by"]) for d in docs} == {("approved", "local-user")}

        # ---- 16: preview
        st = start(client, run_id, 16)
        assert st["status"] == "completed", st
        pub = client.get(f"/api/runs/{run_id}/publication").json()
        actions = {f["path"]: f["action"] for f in pub["files"]}
        assert actions["features/event-hub/srs.md"] == "update" and "features/event-hub/gap-analysis.md" not in actions
        upd = next(f for f in pub["files"] if f["path"] == "features/event-hub/srs.md")
        assert upd["diff"].startswith("--- a/features/event-hub/srs.md")
        assert pub["links"]["broken"] == []
        assert client.get(f"/api/runs/{run_id}/publication/bundle.zip").status_code == 200
        assert "Reviewed by the documentation team" in client.get(
            f"/api/runs/{run_id}/publication/file", params={"path": "features/event-hub/overview.md"}).text

        # ---- 17: Gate E publishes through a pull request (documentation lead only)
        assert start(client, run_id, 17)["status"] == "awaiting_review"
        client.put(f"/api/workspaces/{ws_id}/members", json={"user": "ravi", "display_name": "Ravi",
                                                             "roles": ["technical_reviewer"]})
        assert client.post(f"/api/runs/{run_id}/gates/17/decision", json={"decision": "approve"},
                           headers={"X-User": "ravi"}).status_code == 403
        from tests.test_stage1_api import wait_for
        # somebody changed a file in the docs repository after the preview: nothing is published, and the steps it names work
        real = stage17_publish.moved_since

        async def moved(*_):
            return ["features/event-hub/srs.md"], None
        monkeypatch.setattr(stage17_publish, "moved_since", moved)
        approve(client, run_id, 17)
        st = wait_for(client, run_id, 17, timeout=60)
        assert st["status"] == "failed" and "features/event-hub/srs.md" in st["error"] and "Nothing was published" in st["error"]
        assert mock_code.STATE["refs"] == {} and mock_code.STATE["prs"] == {}
        monkeypatch.setattr(stage17_publish, "moved_since", real)
        r = client.post(f"/api/runs/{run_id}/stages/16/reopen")
        assert r.status_code == 200, r.text
        assert start(client, run_id, 16)["status"] == "completed"
        assert start(client, run_id, 17)["status"] == "awaiting_review"
        approve(client, run_id, 17)
        st = wait_for(client, run_id, 17, timeout=60)
        assert st["status"] == "completed", st
        assert st["output"]["pr_url"].startswith("https://github.com/mock-org/igot-docs/pull/")
        pub = client.get(f"/api/runs/{run_id}/publication").json()
        assert pub["status"] == "published" and pub["branch"].startswith("docs/") and pub["rollback"]["commit_sha"]

        # ---- 18: completion report; merging marks documents published
        st = start(client, run_id, 18)
        assert st["status"] == "completed" and st["output"]["publication"]["pr_state"] == "open"
        mr = client.post(f"/api/dev/mock/merge-pr/{pub['pr_number']}")
        assert mr.status_code == 200, mr.text
        assert client.post(f"/api/runs/{run_id}/publication/refresh").json()["pr_state"] == "merged"
        assert all(d["status"] == "published" for d in client.get(f"/api/runs/{run_id}/documents").json()["documents"])
        assert "Completion report" in client.get(f"/api/runs/{run_id}/report.md").text
        # every step from 9 to 18 says where each feature is
        with client.app.state.container.session_factory() as db:
            shown = {e.stage_no for e in db.scalars(select(StageEvent).where(StageEvent.run_id == run_id)) if (e.data or {}).get("item")}
        want = set(range(9, 19))
        assert want <= shown, sorted(want - shown)

        # ---- 19: monitoring. Nothing changed, then a simulated change
        st = start(client, run_id, 19)
        assert st["status"] == "awaiting_review" and st["output"]["events"] == 0
        client.post("/api/dev/mock/simulate-change")
        import time
        time.sleep(2.2)  # mock tool cache expiry
        st = start(client, run_id, 19)
        ev = client.get(f"/api/runs/{run_id}/changes").json()["events"]
        verdicts = {(e["source_kind"], e["title"].split("/")[-1].split(" ")[0], e["verdict"]) for e in ev}
        assert ("code", "event-service", "relevant") in verdicts
        assert ("code", "igot-portal", "not_relevant") in verdicts
        assert any(e["source_kind"] == "confluence" and e["verdict"] == "relevant" for e in ev)
        assert any(e["source_kind"] == "jira" and e["verdict"] == "not_relevant" for e in ev)  # AI Tutor: date only
        code_ev = next(e for e in ev if e["source_kind"] == "code" and e["verdict"] == "relevant")
        assert {d["code"] for d in code_ev["affected_docs"]} & {"D", "G"}
        stale = [d for d in client.get(f"/api/runs/{run_id}/documents").json()["documents"] if d["stale"]]
        assert stale and all(d["status"] == "published" for d in stale)  # published docs are left as they are
        again = start(client, run_id, 19)
        assert again["output"]["events"] == 0  # the same changes are not recorded twice

        relevant = [e["id"] for e in ev if e["verdict"] == "relevant" and "Event Hub" in e["feature"]]
        nr = client.post(f"/api/runs/{run_id}/update-run", json={"event_ids": relevant})
        assert nr.status_code == 201, nr.text
        new_run = nr.json()["run_id"]
        assert wait_for(client, new_run, 2)["status"] == "completed"
        stages = client.get(f"/api/runs/{new_run}").json()["stages"]
        assert stages[0]["status"] == "completed" and stages[2]["status"] == "ready"
        assert start(client, new_run, 3)["status"] == "awaiting_review"
        client.post(f"/api/runs/{new_run}/stages/3/confirm")
        start(client, new_run, 4)
        f4 = client.get(f"/api/runs/{new_run}/features").json()["features"][0]
        assert f4["action"] == "update"
        client.post(f"/api/runs/{new_run}/stages/4/confirm")
        start(client, new_run, 5)
        f5 = client.get(f"/api/runs/{new_run}/features").json()["features"][0]
        reasons = {r["code"]: r["reason"] for r in f5["recommendations"] if r["recommended"]}
        assert any(v.startswith("Source change:") for v in reasons.values())
        assert {e["status"] for e in client.get(f"/api/runs/{run_id}/changes").json()["events"]
                if e["id"] in relevant} == {"queued"}
