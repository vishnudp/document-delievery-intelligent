"""Drives a run through steps 1-10 with mock integrations, for tests of later steps."""
from tests.test_stage1_api import BODY, wait_for

COLLECTION = "https://www.postman.com/team/workspace/w/collection/12345-0f0e8c1a-1111-2222-3333-444455556666"


def start(client, run_id, n, **body):
    r = client.post(f"/api/runs/{run_id}/stages/{n}/start", json=body)
    assert r.status_code == 202, r.text
    return wait_for(client, run_id, n, timeout=120)


def approve(client, run_id, n, headers=None, comment="ok"):
    r = client.post(f"/api/runs/{run_id}/gates/{n}/decision", json={"decision": "approve", "comment": comment},
                    headers=headers or {})
    assert r.status_code == 200, r.text
    return r.json()


def to_gate_b(client, text="Event Hub\nAI Tutor", decide=None) -> tuple[str, str]:
    run_id = client.post("/api/workspaces", json=BODY).json()["latest_run_id"]
    ws_id = client.get(f"/api/runs/{run_id}").json()["workspace_id"]
    assert start(client, run_id, 1)["status"] == "completed"
    client.post(f"/api/runs/{run_id}/imports", json={"name": "demo", "text": text})
    assert wait_for(client, run_id, 2)["status"] == "completed"
    for n in (3, 4):
        assert start(client, run_id, n)["status"] == "awaiting_review"
        if n == 3 and decide:
            decide(run_id)
        assert client.post(f"/api/runs/{run_id}/stages/{n}/confirm").status_code == 200, n
    start(client, run_id, 5)
    fids = [f["id"] for f in client.get(f"/api/runs/{run_id}/features").json()["features"]]
    client.put(f"/api/runs/{run_id}/features/documents", json={"feature_ids": fids, "mode": "all"})
    assert client.post(f"/api/runs/{run_id}/stages/5/confirm").status_code == 200
    for name, kind in (("mock-org/igot-portal", "frontend"), ("mock-org/event-service", "backend")):
        client.post(f"/api/workspaces/{ws_id}/repositories", json={"full_name": name, "kind": kind})
    start(client, run_id, 6)
    view = client.get(f"/api/runs/{run_id}/sources").json()
    for f in view["features"]:
        for fr in f["repositories"]:
            client.put(f"/api/runs/{run_id}/feature-repos/{fr['id']}", json={"branch": "develop"})
    hub = next(f for f in view["features"] if "Event Hub" in f["feature"]["label"])
    client.post(f"/api/runs/{run_id}/postman", json={"feature_id": hub["feature"]["id"], "url": COLLECTION})
    suggested = [s["id"] for f in view["features"] for s in f["sources"] if s["verification"] == "suggested"]
    if suggested:
        client.patch(f"/api/runs/{run_id}/sources", json={"ids": suggested, "included": False})
    assert client.post(f"/api/runs/{run_id}/stages/6/confirm").status_code == 200
    assert start(client, run_id, 7)["status"] == "awaiting_review"
    approve(client, run_id, 7)
    assert start(client, run_id, 8)["status"] == "completed"
    assert start(client, run_id, 9)["status"] == "completed"
    assert start(client, run_id, 10)["status"] == "awaiting_review"
    for f in client.get(f"/api/runs/{run_id}/requirements").json()["features"]:
        for i, cf in enumerate(f["set"]["conflicts"] if f["set"] else []):
            client.post(f"/api/runs/{run_id}/features/{f['feature']['id']}/conflicts/{i}",
                        json={"resolution": "prefer", "prefer": cf["requirements"][0]})
    approve(client, run_id, 10)
    return run_id, ws_id


def published_run(client, text="Event Hub\nAI Tutor") -> tuple[str, str]:
    """A run taken through every step to published documents (steps 11-18, the pull request merged)."""
    from tests.test_stage1_api import wait_for
    run_id, ws_id = to_gate_b(client, text)
    assert start(client, run_id, 11)["status"] == "completed"
    assert start(client, run_id, 12)["status"] == "awaiting_review"
    approve(client, run_id, 12)
    assert start(client, run_id, 13)["status"] == "completed"
    assert start(client, run_id, 14)["status"] == "completed"
    assert start(client, run_id, 15)["status"] == "awaiting_review"
    ids = [d["id"] for d in client.get(f"/api/runs/{run_id}/documents").json()["documents"]]
    r = client.post(f"/api/runs/{run_id}/gates/15/decision", json={"decision": "approve", "documents": ids})
    assert r.status_code == 200, r.text
    assert start(client, run_id, 16)["status"] == "completed"
    assert start(client, run_id, 17)["status"] == "awaiting_review"
    approve(client, run_id, 17)
    assert wait_for(client, run_id, 17, timeout=60)["status"] == "completed"
    assert start(client, run_id, 18)["status"] == "completed"
    pub = client.get(f"/api/runs/{run_id}/publication").json()
    client.post(f"/api/dev/mock/merge-pr/{pub['pr_number']}")
    client.post(f"/api/runs/{run_id}/publication/refresh")
    return run_id, ws_id
