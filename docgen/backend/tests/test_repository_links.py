"""A repository that is added in step 6 belongs to the features at once, and step 11 says when no code was read."""
from fastapi.testclient import TestClient

from app.main import create_app
from tests.flow import approve, start
from tests.test_stage1_api import BODY, wait_for


def to_step_6(client):
    run_id = client.post("/api/workspaces", json=BODY).json()["latest_run_id"]
    ws = client.get(f"/api/runs/{run_id}").json()["workspace_id"]
    start(client, run_id, 1)
    client.post(f"/api/runs/{run_id}/imports", json={"name": "demo", "text": "Event Hub\nAI Tutor"})
    wait_for(client, run_id, 2)
    for n in (3, 4):
        start(client, run_id, n)
        assert client.post(f"/api/runs/{run_id}/stages/{n}/confirm").status_code == 200
    start(client, run_id, 5)
    fids = [f["id"] for f in client.get(f"/api/runs/{run_id}/features").json()["features"]]
    client.put(f"/api/runs/{run_id}/features/documents", json={"feature_ids": fids, "mode": "all"})
    client.post(f"/api/runs/{run_id}/stages/5/confirm")
    assert start(client, run_id, 6)["status"] == "awaiting_review"
    return run_id, ws, fids


def features(client, run_id):
    return client.get(f"/api/runs/{run_id}/sources").json()["features"]


def test_repository_added_after_discovery_is_linked(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, ws, fids = to_step_6(client)
        assert not any(f["repositories"] for f in features(client, run_id))
        r = client.post(f"/api/workspaces/{ws}/repositories/bulk", json={"kind": "backend", "links": ["https://github.com/mock-org/event-service"]})
        assert r.status_code == 201
        for f in features(client, run_id):
            assert [x["full_name"] if "full_name" in x else x["repo"]["full_name"] for x in f["repositories"]] == ["mock-org/event-service"]
            assert f["repositories"][0]["selected_branch"] and f["repositories"][0]["selected_sha"]
        client.post(f"/api/workspaces/{ws}/repositories", json={"full_name": "mock-org/igot-portal", "kind": "frontend"})
        assert all(len(f["repositories"]) == 2 for f in features(client, run_id))


def test_a_repository_link_is_no_reason_for_missing_code(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, ws, fids = to_step_6(client)
        ack = f"/api/runs/{run_id}/features/{fids[0]}/missing-acks"
        r = client.post(ack, json={"expectation": "repositories", "reason": "https://github.com/org/portal"})
        assert r.status_code == 422 and "Source repositories" in r.json()["detail"]
        assert client.post(ack, json={"expectation": "repositories", "reason": "The vendor keeps the code."}).status_code == 200


def test_step_11_says_when_no_code_was_read(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, ws, fids = to_step_6(client)
        for f in features(client, run_id):
            for e in f["expectations"]:
                if e["status"] == "missing" and e["mandatory"]:
                    client.post(f"/api/runs/{run_id}/features/{f['feature']['id']}/missing-acks", json={"expectation": e["key"], "reason": "Not available today."})
        r = client.post(f"/api/runs/{run_id}/stages/6/confirm")
        assert r.status_code == 200, r.text
        start(client, run_id, 7)
        approve(client, run_id, 7)
        for n in (8, 9, 10):
            start(client, run_id, n)
        for f in client.get(f"/api/runs/{run_id}/requirements").json()["features"]:
            for i, cf in enumerate(f["set"]["conflicts"] if f["set"] else []):
                client.post(f"/api/runs/{run_id}/features/{f['feature']['id']}/conflicts/{i}", json={"resolution": "prefer", "prefer": cf["requirements"][0]})
        approve(client, run_id, 10)
        st = start(client, run_id, 11)
        assert st["status"] == "completed" and sum("No repository is linked" in w for w in st["warnings"]) == 2, st


def test_release_branches_are_recognised_and_the_newest_is_used():
    from app.domain.branches import choose, classify, rank
    assert classify("cbrelease-4.8.42", []) == classify("release-1.2", []) == "integration"
    assert classify("cbrelease-4.8.42.1-KB-16056", []) == "other"
    assert rank(["cbrelease-4.8.9", "main", "cbrelease-4.8.42"], [])[1:] == ["cbrelease-4.8.42", "cbrelease-4.8.9"]

    def b(name, date):
        return {"name": name, "sha": "x", "date": date}
    rows = [b("main", "2023-01-16T05:43:57Z"), b("cbrelease-4.8.42", "2026-12-15T09:00:00Z"), b("ai-tutor-update-25", "2025-06-13T09:33:09Z")]
    assert choose(rows[:2], "main", ["event-hub"])["selected"]["name"] == "cbrelease-4.8.42"
    s = choose(rows, "main", ["ai-tutor"])
    assert s["selected"]["name"] == "cbrelease-4.8.42" and s["needs_choice"] and "ai-tutor-update-25" in s["rationale"]
    rows[2]["date"] = "2026-12-10T00:00:00Z"                                 # recent work on the feature: that branch
    assert choose(rows, "main", ["ai-tutor"])["selected"]["name"] == "ai-tutor-update-25"
