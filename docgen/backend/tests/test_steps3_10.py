"""Steps 3-10 end to end through the API, with labelled mock integrations and the deterministic fake model."""
import json
from urllib.parse import quote

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.prompts.guard import check_output
from app.prompts.registry import PromptRegistry
from tests.test_stage1_api import BODY, wait_for

PASTE = "Event Hub\nMOCK-101\nAI Tutor\nDiscussion Forum\nAI Assesment Tools\nAccess Control"
COLLECTION = "https://www.postman.com/team/workspace/w/collection/12345-0f0e8c1a-1111-2222-3333-444455556666"


def start(client, run_id, n, **body):
    r = client.post(f"/api/runs/{run_id}/stages/{n}/start", json=body)
    assert r.status_code == 202, r.text
    return wait_for(client, run_id, n)


def by_label(features, text):
    return next(f for f in features if text in f["label"] or text == f["input_label"])


def test_steps_3_to_10(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id = client.post("/api/workspaces", json=BODY).json()["latest_run_id"]
        ws_id = client.get(f"/api/runs/{run_id}").json()["workspace_id"]
        assert start(client, run_id, 1)["status"] == "completed"
        client.post(f"/api/runs/{run_id}/imports", json={"name": "demo", "text": PASTE})
        assert wait_for(client, run_id, 2)["status"] == "completed"

        # ---- step 3: resolve in Jira; ambiguous and unmatched wait for a person
        st = start(client, run_id, 3)
        assert st["status"] == "awaiting_review", st
        assert st["output"]["counts"] == {"resolved": 3, "manual": 0, "ambiguous": 1, "unmatched": 1}
        assert st["output"]["merged"] == 1  # 'Event Hub' and 'MOCK-101' are the same issue
        fs = client.get(f"/api/runs/{run_id}/features").json()["features"]
        forum, typo = by_label(fs, "Discussion Forum"), by_label(fs, "AI Assesment Tools")
        assert forum["resolution"] == "ambiguous" and {c["key"] for c in forum["candidates"]} == {"MOCK-108", "MOCK-109"}
        assert typo["resolution"] == "unmatched"
        assert client.post(f"/api/runs/{run_id}/stages/3/confirm").status_code == 422
        assert client.post(f"/api/runs/{run_id}/features/{forum['id']}/resolve",
                           json={"action": "pick", "key": "MOCK-101"}).status_code == 422  # not a candidate
        client.post(f"/api/runs/{run_id}/features/{forum['id']}/resolve", json={"action": "pick", "key": "MOCK-108"})
        dup = client.post(f"/api/runs/{run_id}/features/{typo['id']}/resolve", json={"action": "set_key", "key": "MOCK-101"})
        assert dup.status_code == 409  # would document Event Hub twice
        client.post(f"/api/runs/{run_id}/features/{typo['id']}/resolve", json={"action": "set_key", "key": "MOCK-102"})
        assert client.post(f"/api/runs/{run_id}/stages/3/confirm").status_code == 200

        # ---- step 4: existing docs found for Event Hub and AI Tutor -> Update; the rest -> Create
        st = start(client, run_id, 4)
        assert st["status"] == "awaiting_review"
        fs = client.get(f"/api/runs/{run_id}/features").json()["features"]
        hub, tutor, access = by_label(fs, "Event Hub"), by_label(fs, "AI Tutor"), by_label(fs, "Access Control")
        assert hub["action"] == "update" and set(hub["existing_docs"]["documents"]) == {"A", "C", "F", "D"}
        assert tutor["action"] == "update" and by_label(fs, "Discussion Forum")["action"] == "create"
        client.patch(f"/api/runs/{run_id}/features/actions", json={"feature_ids": [access["id"]], "action": "skip"})
        assert client.post(f"/api/runs/{run_id}/stages/4/confirm").status_code == 200

        # ---- step 5: recommendations with reasons; dependency checks
        st = start(client, run_id, 5)
        assert st["status"] == "awaiting_review", st
        fs = client.get(f"/api/runs/{run_id}/features").json()["features"]
        hub, forum = by_label(fs, "Event Hub"), by_label(fs, "Discussion Forum")
        assert forum["documents"] == list("ABCDEFGHI")
        rec = {r["code"]: r for r in hub["recommendations"]}
        assert rec["B"]["reason"] == "Not in the current documentation." and "Jira issue changed" in rec["C"]["reason"]
        client.put(f"/api/runs/{run_id}/features/documents",
                   json={"feature_ids": [forum["id"]], "mode": "custom", "documents": ["H"]})
        bad = client.post(f"/api/runs/{run_id}/stages/5/confirm")
        assert bad.status_code == 422 and "SDD needs" in json.dumps(bad.json())
        fixed = client.put(f"/api/runs/{run_id}/features/documents", json={
            "feature_ids": [forum["id"]], "mode": "custom", "documents": ["H"], "add_dependencies": True}).json()
        assert fixed[forum["id"]]["documents"] == ["C", "D", "F", "G", "H"]
        assert client.post(f"/api/runs/{run_id}/stages/5/confirm").status_code == 200

        # ---- step 6: repositories, discovery, branches, Postman, manual source
        for name, kind in (("mock-org/igot-portal", "frontend"), ("mock-org/event-service", "backend")):
            assert client.post(f"/api/workspaces/{ws_id}/repositories", json={"full_name": name, "kind": kind}).status_code == 201
        st = start(client, run_id, 6)
        assert st["status"] == "awaiting_review", st
        view = client.get(f"/api/runs/{run_id}/sources").json()
        hubv = next(f for f in view["features"] if "Event Hub" in f["feature"]["label"])
        kinds = {(s["category"], s["doc_type"], s["verification"]) for s in hubv["sources"]}
        assert ("confluence_page", "prd", "verified") in kinds and ("confluence_page", "frs", "suggested") in kinds
        assert ("jira_issue", "story", "verified") in kinds and ("attachment", "frs", "verified") in kinds
        hub_repo = hubv["repositories"][0]
        assert hub_repo["needs_choice"] is True and hub_repo["selected_branch"].startswith("feature/MOCK-101")
        other = next(f for f in view["features"] if "AI Tutor" in f["feature"]["label"])["repositories"][0]
        assert other["selected_branch"] == "develop" and not other["needs_choice"]
        assert "experiment/spike-cache" in other["rationale"]
        blocked = client.post(f"/api/runs/{run_id}/stages/6/confirm")
        assert blocked.status_code == 422 and "Choose the branch" in json.dumps(blocked.json())
        for fr in hubv["repositories"]:
            client.put(f"/api/runs/{run_id}/feature-repos/{fr['id']}", json={"branch": "develop"})
        pm = client.post(f"/api/runs/{run_id}/postman", json={"feature_id": hubv["feature"]["id"], "url": COLLECTION}).json()
        assert pm["request_count"] == 2 and pm["redactions"] >= 1
        assert client.post(f"/api/runs/{run_id}/postman", json={"url": "https://example.com/x"}).status_code == 422
        tut = next(f for f in view["features"] if "AI Tutor" in f["feature"]["label"])
        add = client.post(f"/api/runs/{run_id}/features/{tut['feature']['id']}/sources",
                          json={"url": "https://mock.atlassian.net/wiki/spaces/MOCK/pages/91033"})
        assert add.status_code == 201 and add.json()["doc_type"] == "frs" and add.json()["verification"] == "verified"
        again = client.post(f"/api/runs/{run_id}/features/{tut['feature']['id']}/sources",
                            json={"url": "https://mock.atlassian.net/wiki/spaces/MOCK/pages/91033"})
        assert again.status_code == 409
        assert client.post(f"/api/runs/{run_id}/stages/6/confirm").status_code == 200

        # ---- step 7: Gate A. Roles, comments, request changes, re-run, approve
        st = start(client, run_id, 7)
        assert st["status"] == "awaiting_review" and st["output"]["suggested_sources"] >= 1
        bob = {"X-User": "bob"}
        assert client.post(f"/api/runs/{run_id}/gates/7/decision", json={"decision": "approve"}, headers=bob).status_code == 403
        assert client.post(f"/api/runs/{run_id}/gates/7/decision", json={"decision": "request_changes"}).status_code == 422
        rc = client.post(f"/api/runs/{run_id}/gates/7/decision",
                         json={"decision": "request_changes", "comment": "Exclude the suggested FRS pages."})
        assert rc.json()["returned_to"] == 6
        stages = client.get(f"/api/runs/{run_id}").json()["stages"]
        assert stages[5]["status"] == "ready" and stages[6]["status"] == "stale"
        st = start(client, run_id, 6)  # rediscovery keeps manual branch choices and manual sources
        view = client.get(f"/api/runs/{run_id}/sources").json()
        hubv = next(f for f in view["features"] if "Event Hub" in f["feature"]["label"])
        assert all(r["selection_method"] == "manual" and r["selected_branch"] == "develop" for r in hubv["repositories"])
        suggested = [s["id"] for f in view["features"] for s in f["sources"] if s["verification"] == "suggested"]
        client.patch(f"/api/runs/{run_id}/sources", json={"ids": suggested, "included": False})
        assert client.post(f"/api/runs/{run_id}/stages/6/confirm").status_code == 200
        st = start(client, run_id, 7)
        assert st["output"]["suggested_sources"] == 0 and st["output"]["version"] == 2
        ok = client.post(f"/api/runs/{run_id}/gates/7/decision", json={"decision": "approve", "comment": "Looks right"})
        assert ok.status_code == 200, ok.text
        base = client.get(f"/api/runs/{run_id}/baselines/{st['output']['baseline_id']}").json()
        assert base["status"] == "approved" and base["decided_by"] == "local-user"
        pinned = [r for f in base["snapshot"]["features"] for r in f["repositories"]]
        assert pinned and all(len(r["sha"]) == 40 for r in pinned)

        # ---- step 8: extraction
        st = start(client, run_id, 8)
        assert st["status"] == "completed", st
        ex = client.get(f"/api/runs/{run_id}/extracted").json()
        hub_docs = next(f for f in ex["features"] if "Event Hub" in f["feature"]["label"])["documents"]
        by_ext = {d["extractor"] for d in hub_docs}
        assert {"jira-adf", "confluence-storage", "pypdf", "python-docx", "postman"} <= by_ext
        assert any(d["status"] in ("needs_review", "unsupported") and d["title"].endswith(".png") for d in hub_docs)
        full = json.dumps(client.get(f"/api/runs/{run_id}/extracted", params={"with_text": "true"}).json())
        assert "mock-secret-token" not in full and "abc.def.ghi" not in full  # Postman secrets never stored

        # ---- step 9: grounded requirements with a conflict (5 vs 15 minutes)
        st = start(client, run_id, 9)
        assert st["status"] == "completed", st
        reqs = client.get(f"/api/runs/{run_id}/requirements").json()["features"]
        hub = next(f for f in reqs if "Event Hub" in f["feature"]["label"])
        assert hub["requirements"] and hub["set"]["status"] == "done"
        r0 = hub["requirements"][0]
        assert r0["req_id"].startswith("MOCK-101-")
        sn = client.get(f"/api/runs/{run_id}/snippets/{quote(r0['evidence'][0]['snippet'], safe='')}").json()
        assert r0["evidence"][0]["quote"].lower() in sn["text"].lower()
        conflict = hub["set"]["conflicts"][0]
        assert len(conflict["requirements"]) == 2

        # ---- step 10: Gate B. Product reviewer decides the conflict, edits a requirement, approves
        st = start(client, run_id, 10)
        assert st["status"] == "awaiting_review" and st["output"]["open_conflicts"] >= 1
        client.put(f"/api/workspaces/{ws_id}/members",
                   json={"user": "priya", "display_name": "Priya", "roles": ["product_reviewer"]})
        pri = {"X-User": "priya"}
        blocked = client.post(f"/api/runs/{run_id}/gates/10/decision", json={"decision": "approve"}, headers=pri)
        assert blocked.status_code == 422 and "conflict" in blocked.text
        for f in reqs:
            for i, cf in enumerate(f["set"]["conflicts"] if f["set"] else []):
                assert client.post(f"/api/runs/{run_id}/features/{f['feature']['id']}/conflicts/{i}",
                                   json={"resolution": "prefer", "prefer": cf["requirements"][0]}, headers=pri).status_code == 200
        target = hub["requirements"][1]
        client.patch(f"/api/runs/{run_id}/requirements",
                     json={"ids": [target["id"]], "statement": target["statement"] + " (reviewed)"}, headers=pri)
        ok = client.post(f"/api/runs/{run_id}/gates/10/decision", json={"decision": "approve"}, headers=pri)
        assert ok.status_code == 200, ok.text
        rb = client.get(f"/api/runs/{run_id}/baselines/{ok.json()['baseline_id']}").json()
        snap_hub = next(f for f in rb["snapshot"]["features"] if "Event Hub" in f["label"])
        assert any(r["origin"] == "human" and r["statement"].endswith("(reviewed)") for r in snap_hub["requirements"])
        assert len(snap_hub["rejected"]) >= 1
        stages = client.get(f"/api/runs/{run_id}").json()["stages"]
        assert stages[9]["status"] == "completed" and stages[10]["status"] == "ready"
        approvals = client.get(f"/api/runs/{run_id}/approvals").json()
        assert [a["decision"] for a in approvals] == ["request_changes", "approve", "approve"]

        # item-level progress was streamed for the per-feature board
        body = client.get(f"/api/runs/{run_id}/events", params={"follow": "false"}).text
        assert '"item": {"id"' in body and "model is writing" not in body  # token ticks are not logged


def test_quote_check_rejects_invented_evidence():
    t = PromptRegistry(Settings().prompts_dir).get("requirements.extract")
    src = {"D1#1": "Administrators shall be able to publish items."}
    good = {"requirements": [{"statement": "Admins can publish items", "type": "functional", "citations": ["D1#1"],
                              "evidence_quote": "shall be able to publish items", "acceptance_criteria": [],
                              "confidence": "high"}], "open_questions": []}
    _, rep = check_output(json.dumps(good), t, set(src), src)
    assert rep.ok
    bad = json.loads(json.dumps(good))
    bad["requirements"][0]["evidence_quote"] = "shall be able to publish and archive items"
    _, rep = check_output(json.dumps(bad), t, set(src), src)
    assert not rep.ok and "does not appear word for word" in rep.errors[0]
