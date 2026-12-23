import time

from fastapi.testclient import TestClient

from app.main import create_app
from tests.test_stage1_api import BODY, wait_for

PASTE = """Event Hub
AI Assessment Tools
KB-9854
KB-9854 Event Hub
https://karmayogibharat.atlassian.net/browse/KB-12640
AI Assesment Tools
https://karmayogibharat.atlassian.net/wiki/spaces/K/pages/1
Samuhik Charcha (KB-14834)"""


def ready_run(client):
    run_id = client.post("/api/workspaces", json=BODY).json()["latest_run_id"]
    client.post(f"/api/runs/{run_id}/stages/1/start", json={})
    assert wait_for(client, run_id, 1)["status"] == "completed"
    return run_id


def test_step2_flow(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id = ready_run(client)
        ws_id = client.get(f"/api/runs/{run_id}").json()["workspace_id"]

        # live preview is stateless and does not start the step
        pv = client.post(f"/api/runs/{run_id}/imports/preview", json={"text": PASTE}).json()
        assert pv["stats"]["features"] == 5 and pv["stats"]["not_a_feature"] == 1
        assert client.get(f"/api/runs/{run_id}").json()["stages"][1]["status"] == "ready"

        # browse Jira (mock adapter, clearly labelled)
        br = client.get(f"/api/runs/{run_id}/imports/browse", params={"q": "tutor"}).json()
        assert br["mock"] is True and [i["key"] for i in br["items"]] == ["MOCK-103"]
        assert client.get(f"/api/runs/{run_id}/imports/browse", params={"release": "Q1"}).status_code == 422

        # the generic start endpoint refuses step 2 without a saved batch
        assert client.post(f"/api/runs/{run_id}/stages/2/start", json={}).status_code == 422

        r = client.post(f"/api/runs/{run_id}/imports", json={
            "name": "Q2-Q14 features", "text": PASTE,
            "browse_items": [{"key": "MOCK-103", "summary": "AI Tutor"}]})
        assert r.status_code == 202, r.text
        batch_id = r.json()["batch_id"]
        st = wait_for(client, run_id, 2)
        assert st["status"] == "completed", st
        assert st["output"]["stats"]["features"] == 6 and st["progress"]["pct"] == 100
        assert st["started_at"].endswith(("Z", "+00:00")), "times must carry UTC so browsers do not shift them"
        assert any("review" in w for w in st["warnings"])

        b = client.get(f"/api/imports/{batch_id}").json()
        assert b["status"] == "saved" and b["raw_text"] == PASTE
        hub = next(e for e in b["entries"] if e["jira_key"] == "KB-9854")
        assert hub["name"] == "Event Hub" and hub["merged_count"] == 2
        conf = next(e for e in b["entries"] if e["status"] == "not_a_feature")

        assert client.patch(f"/api/imports/{batch_id}/entries",
                            json={"entry_ids": [conf["id"]], "included": True}).status_code == 422
        t = client.patch(f"/api/imports/{batch_id}/entries", json={"entry_ids": [hub["id"]], "included": False})
        assert t.status_code == 200 and t.json()["included_total"] == 5

        # progress was streamed as an activity log with percentages
        events = client.get(f"/api/runs/{run_id}/events", params={"follow": "false"})
        assert events.headers["content-type"].startswith("text/event-stream")
        body = events.text
        assert "event: stage_event" in body and "event: run" in body
        assert "Merging exact duplicates" in body and "Saved 7 of 7 entries" in body
        assert "local-good: passed" in body  # step 1 progress too

        # step 3 is unlocked; reopening step 2 locks it again and keeps the batch for reuse
        assert client.get(f"/api/runs/{run_id}").json()["stages"][2]["status"] == "ready"
        ro = client.post(f"/api/runs/{run_id}/stages/2/reopen").json()
        stages = client.get(f"/api/runs/{run_id}").json()["stages"]
        assert stages[1]["status"] == "ready" and stages[2]["status"] == "locked" and ro["stale"] == []
        saved = client.get(f"/api/workspaces/{ws_id}/imports").json()
        assert saved[0]["id"] == batch_id and saved[0]["stats"]["features"] == 6

        # importing again supersedes the earlier batch
        client.post(f"/api/runs/{run_id}/imports", json={"name": "second", "text": "AI Tutor"})
        assert wait_for(client, run_id, 2)["status"] == "completed"
        assert client.get(f"/api/imports/{batch_id}").json()["status"] == "superseded"


def test_step2_fails_cleanly_when_nothing_is_a_feature(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id = ready_run(client)
        client.post(f"/api/runs/{run_id}/imports", json={"name": "junk", "text": "1234\n5678"})
        st = wait_for(client, run_id, 2)
        assert st["status"] == "failed" and "Nothing in the list" in st["error"]
        assert st["output"]["stats"]["not_a_feature"] == 2
        assert client.get(f"/api/runs/{run_id}").json()["stages"][2]["status"] == "locked"


def test_step2_validation(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id = client.post("/api/workspaces", json=BODY).json()["latest_run_id"]
        locked = client.post(f"/api/runs/{run_id}/imports", json={"name": "x", "text": "Event Hub"})
        assert locked.status_code == 409 and "Finish step 1" in locked.json()["detail"]
        client.post(f"/api/runs/{run_id}/stages/1/start", json={})
        wait_for(client, run_id, 1)
        assert client.post(f"/api/runs/{run_id}/imports", json={"name": "x", "text": "  "}).status_code == 422
        big = "\n".join(f"Feature {i}" for i in range(5001))
        assert client.post(f"/api/runs/{run_id}/imports/preview", json={"text": big}).status_code == 422
