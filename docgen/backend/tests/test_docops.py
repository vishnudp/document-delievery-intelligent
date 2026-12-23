"""Continuous documentation: a merged pull request becomes an impact analysis and an update proposal; nothing is regenerated until a
person approves it, and approving starts the usual update run (steps 2-17 with review and approval)."""
import hashlib
import hmac
import json
import time

from fastapi.testclient import TestClient

from app.main import create_app
from app.tools import mock_code
from tests.flow import published_run
from tests.test_stage1_api import wait_for


def test_pull_request_to_proposal_to_update_run(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, ws = published_run(client)
        base = f"/api/projects/{ws}/docops"
        ov = client.get(base).json()
        assert ov["run"]["id"] == run_id and "mock-org/event-service" in ov["repos"] and ov["may"]["decide"]

        # the merged pull request adds PATCH /api/events/{id}/archive to the event service
        mock_code.simulate_change()
        time.sleep(2.2)
        r = client.post(f"{base}/impact", json={"repo": "mock-org/event-service", "number": 41})
        assert r.status_code == 200, r.text
        imp = r.json()["impact"]
        assert r.json()["proposal"] is None          # a preview proposes nothing
        hub = next(f for f in imp["features"] if "Event Hub" in f["label"])
        assert "src/routes/events.js" in hub["files"] and "api" in hub["kinds"]
        assert {"api": "PATCH /api/events/{id}/archive", "change": "added", "file": "src/routes/events.js",
                "feature": hub["label"]} in imp["apis"]
        codes = {d["code"] for d in imp["documents"]}
        assert {"D", "G"} <= codes and {"E", "F"} <= codes     # API docs, LLD; context diagrams, HLD (the calls changed)
        assert imp["untraced"] == [{"api": "PATCH /api/events/{id}/archive", "feature": hub["label"]}]   # no requirement mentions archiving
        assert "C" in codes and imp["severity"] == "high"
        assert any(d["sections"] for d in imp["documents"] if d["code"] == "D")
        assert any(x["name"] == "mock-org/event-service" for x in imp["components"])

        # a README-only pull request affects nothing
        r = client.post(f"{base}/impact", json={"repo": "mock-org/igot-portal", "number": 42, "propose": True})
        assert r.json()["impact"]["documents"] == [] and r.json()["proposal"] is None

        # proposing records it once; the documents stay as they are
        r = client.post(f"{base}/impact", json={"repo": "mock-org/event-service", "number": 41, "propose": True})
        p = r.json()["proposal"]
        assert p["status"] == "proposed" and p["trigger"] == "pull_request" and p["source_ref"] == "mock-org/event-service#41"
        again = client.post(f"{base}/impact", json={"repo": "mock-org/event-service", "number": 41, "propose": True}).json()
        assert again["proposal"] is None
        docs = client.get(f"/api/runs/{run_id}/documents").json()["documents"]
        assert not any(d["stale"] for d in docs)
        assert client.get(f"{base}/checks/{r.json()['check']['id']}/report.md").text.startswith("# Change impact")

        # only someone who may handle source changes decides; a rejection needs a reason
        client.put(f"/api/workspaces/{ws}/members", json={"user": "ravi", "display_name": "Ravi", "roles": ["technical_reviewer"]})
        assert client.post(f"{base}/proposals/{p['id']}/decision", json={"decision": "approve"},
                           headers={"X-User": "ravi"}).status_code == 403
        assert client.post(f"{base}/proposals/{p['id']}/decision", json={"decision": "reject"}).status_code == 422

        # approving the API documentation and the LLD starts an update run for Event Hub with them recommended
        d = client.post(f"{base}/proposals/{p['id']}/decision", json={"decision": "approve", "note": "ok", "codes": ["D", "G"]})
        assert d.status_code == 200, d.text
        new_run = d.json()["run_id"]
        assert wait_for(client, new_run, 2)["status"] == "completed"
        full = client.get(f"{base}/proposals/{p['id']}").json()
        assert full["status"] == "approved" and full["update"]["run_id"] == new_run and not full["update"]["published"]
        assert {x["code"] for x in full["documents"] if x.get("chosen")} == {"D", "G"}
        stale = {(x["feature"], x["code"]) for x in client.get(f"/api/runs/{run_id}/documents").json()["documents"] if x["stale"]}
        assert {c for _, c in stale} == {"D", "G"}
        ev = [e for e in client.get(f"/api/runs/{run_id}/changes").json()["events"] if e["status"] == "queued"]
        assert ev and ev[0]["update_run_id"] == new_run
        assert client.post(f"{base}/proposals/{p['id']}/decision", json={"decision": "reject", "note": "too late"}).status_code == 409


def test_templates_and_webhook(make_container, settings, monkeypatch):
    with TestClient(create_app(make_container())) as client:
        run_id, ws = published_run(client, "Event Hub")
        base = f"/api/projects/{ws}/docops"
        t = client.get(f"{base}/templates").json()["templates"]
        assert {x["group"] for x in t} == {"test", "security", "release", "operations", "debt"}
        r = client.post(f"{base}/templates", json={"keys": ["test-strategy", "runbook"]})
        assert r.status_code == 201 and [a["code"] for a in r.json()["added"]] == ["K", "L"]
        assert client.post(f"{base}/templates", json={"keys": ["runbook"]}).json()["added"] == []
        assert {x["key"]: x["code"] for x in client.get(f"{base}/templates").json()["templates"] if x["added"]} == {"test-strategy": "K", "runbook": "L"}

        # the webhook is off without a secret, refuses a wrong signature, and ignores what is not a merged pull request
        assert client.post(f"/api/hooks/github/{ws}", content=b"{}").status_code == 404
        client.app.state.container.settings.github_webhook_secret = "s3cret"
        body = json.dumps({"action": "closed", "pull_request": {"number": 41, "merged": True},
                           "repository": {"full_name": "mock-org/event-service"}}).encode()
        sig = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
        assert client.post(f"/api/hooks/github/{ws}", content=body, headers={"X-Hub-Signature-256": "sha256=00"}).status_code == 401
        other = json.dumps({"action": "opened", "pull_request": {"number": 41}}).encode()
        assert client.post(f"/api/hooks/github/{ws}", content=other, headers={
            "X-Hub-Signature-256": "sha256=" + hmac.new(b"s3cret", other, hashlib.sha256).hexdigest(), "X-GitHub-Event": "pull_request"}).json() == {"ignored": True}
        mock_code.simulate_change()
        time.sleep(2.2)
        r = client.post(f"/api/hooks/github/{ws}", content=body, headers={"X-Hub-Signature-256": sig, "X-GitHub-Event": "pull_request"})
        assert r.status_code == 202 and r.json() == {"accepted": "mock-org/event-service#41"}
        for _ in range(100):
            props = client.get(f"{base}/proposals").json()["proposals"]
            if props:
                break
            time.sleep(0.1)
        assert props and props[0]["source_ref"] == "mock-org/event-service#41" and props[0]["created_by"] == "github"


def test_checks_graph_and_packs_through_the_api(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, ws = published_run(client)
        base = f"/api/projects/{ws}/docops"
        ok = client.post(f"{base}/checks/drift", json={}).json()
        assert ok["check"]["status"] == "ok" and ok["proposal"] is None
        mock_code.simulate_change()
        time.sleep(2.2)
        r = client.post(f"{base}/checks/drift", json={})
        assert r.status_code == 200, r.text
        chk, p = r.json()["check"], r.json()["proposal"]
        assert chk["status"] == "findings" and p["trigger"] == "architecture_drift" and {d["code"] for d in p["documents"]} >= {"D", "G"}
        assert client.post(f"{base}/checks/drift", json={}).json()["proposal"] is None     # the same drift is proposed once
        assert client.get(f"{base}/checks/{chk['id']}/report.md").status_code == 200
        assert client.post(f"{base}/checks/contract", json={}).status_code == 422
        bad = client.post(f"{base}/checks/contract", json={"spec": "not: [valid"}).json()["check"]
        assert bad["status"] == "failed"
        debt = client.post(f"{base}/checks/debt", json={"propose": False}).json()
        assert debt["proposal"] is None and debt["check"]["result"]["findings"]
        assert "Technical debt" in client.get(f"{base}/packs/tech-debt.md").text
        for kind in ("traceability", "release-notes", "operations"):
            assert client.get(f"{base}/packs/{kind}.md").status_code == 200, kind
        g = client.get(f"{base}/graph").json()
        assert g["counts"]["requirement"] and g["counts"]["api"]
        api = next(n["id"] for n in g["nodes"] if n["type"] == "api")
        focus = client.get(f"{base}/graph", params={"focus": api, "depth": 1}).json()
        assert 1 < len(focus["nodes"]) < len(g["nodes"])
        assert client.get(f"{base}/traceability").json()["rows"]
        ov = client.get(base).json()
        assert ov["counts"]["proposed"] == 1 and ov["last_checks"]["drift"]["status"] == "findings"
        agents = client.get("/api/reference/agents").json()
        assert {a["mcp"]["name"] for a in agents["docs_agents"]} >= {"docs_change_impact", "docs_architecture_drift", "docs_knowledge_graph"}


def test_the_webhook_needs_no_sign_in_but_a_signature(make_container, settings):
    settings.auth_mode = "password"
    settings.github_webhook_secret = "s3cret"
    with TestClient(create_app(make_container())) as client:
        r = client.post("/api/hooks/github/nowhere", content=b"{}", headers={"Origin": "https://github.com"})
        assert r.status_code == 401 and r.json()["detail"] == "Signature does not match."   # from the route, not "Sign in first."
        assert client.post("/api/projects/nowhere/docops/scan").status_code in (401, 403)      # everything else still needs a sign-in
