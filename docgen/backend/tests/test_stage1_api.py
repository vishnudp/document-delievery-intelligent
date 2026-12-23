import time

from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import GUESSING_PROBE

BODY = {
    "name": "iGOT Q2-Q14 documentation",
    "description": "Feature documentation for the iGOT Karmayogi platform.",
    "releases": ["q7", "Q2", "Q14", "Q7"],
    "docs_site_url": "https://kb-igot.github.io/igot-docs/",
    "enabled_integrations": ["jira", "confluence", "github", "postman"],
    "llm_policy": {"allow_online": False, "data_classification": "internal"},
}


def wait_for(client, run_id, stage_no, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        st = client.get(f"/api/runs/{run_id}").json()["stages"][stage_no - 1]
        if st["status"] not in ("running",):
            return st
        time.sleep(0.2)
    raise AssertionError("stage did not finish")


def test_stage1_end_to_end(make_container):
    with TestClient(create_app(make_container())) as client:
        r = client.post("/api/workspaces", json=BODY)
        assert r.status_code == 201, r.text
        ws = r.json()
        assert ws["releases"] == ["Q2", "Q7", "Q14"]
        run_id = ws["latest_run_id"]

        stages = client.get(f"/api/runs/{run_id}").json()["stages"]
        assert len(stages) == 19
        assert stages[0]["status"] == "ready" and stages[1]["status"] == "locked"

        blocked = client.post(f"/api/runs/{run_id}/stages/2/start", json={})
        assert blocked.status_code == 409

        assert client.post(f"/api/runs/{run_id}/stages/1/start", json={}).status_code == 202
        st = wait_for(client, run_id, 1)
        assert st["status"] == "completed", st
        out = st["output"]
        models = {m["alias"]: m for m in out["models"]}
        assert models["local-good"]["passed"] is True
        assert models["local-guesser"]["passed"] is False  # guessed instead of UNKNOWN
        assert "online-x" not in models                    # workspace is local-only
        assert out["effective_routes"]["default"] == "local-good"
        assert any("mock adapter" in w for w in st["warnings"])

        stages = client.get(f"/api/runs/{run_id}").json()["stages"]
        assert stages[1]["status"] == "ready"

        calls = client.get(f"/api/runs/{run_id}/llm-calls").json()
        assert calls and all(cl["prompt"].startswith("system.model_readiness_probe@") for cl in calls)
        actions = [a["action"] for a in client.get(f"/api/runs/{run_id}/audit").json()]
        assert actions[:2] == ["run.created", "stage.started"] and "stage.completed" in actions


def test_stage1_fails_when_no_model_is_grounded_then_retry_is_allowed(make_container):
    with TestClient(create_app(make_container(responder=lambda a, r: GUESSING_PROBE))) as client:
        run_id = client.post("/api/workspaces", json=BODY).json()["latest_run_id"]
        client.post(f"/api/runs/{run_id}/stages/1/start", json={})
        st = wait_for(client, run_id, 1)
        assert st["status"] == "failed" and "No model passed" in st["error"]
        assert st["output"]["models"]
        stages = client.get(f"/api/runs/{run_id}").json()["stages"]
        assert stages[1]["status"] == "locked"
        assert client.post(f"/api/runs/{run_id}/stages/1/start", json={}).status_code == 202


def test_on_demand_online_model_respects_policy(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id = client.post("/api/workspaces", json=BODY).json()["latest_run_id"]
        client.post(f"/api/runs/{run_id}/stages/1/start", json={"model_override": "online-x"})
        st = wait_for(client, run_id, 1)
        assert st["status"] == "failed" and "not allowed" in st["error"]

        body = {**BODY, "name": "online ok", "llm_policy": {"allow_online": True, "data_classification": "internal"}}
        run2 = client.post("/api/workspaces", json=body).json()["latest_run_id"]
        client.post(f"/api/runs/{run2}/stages/1/start", json={"model_override": "online-x"})
        st2 = wait_for(client, run2, 1)
        assert st2["status"] == "completed" and [m["alias"] for m in st2["output"]["models"]] == ["online-x"]


def test_validation_errors(make_container):
    with TestClient(create_app(make_container())) as client:
        assert client.post("/api/workspaces", json={**BODY, "releases": ["Q0"]}).status_code == 422
        assert client.post("/api/workspaces", json={**BODY, "releases": []}).status_code == 422
        assert client.post("/api/workspaces", json={**BODY, "docs_site_url": "ftp://x"}).status_code == 422
        assert client.post("/api/workspaces", json={**BODY, "enabled_integrations": ["slack"]}).status_code == 422
        assert client.post("/api/workspaces", json=BODY).status_code == 201
        assert client.post("/api/workspaces", json=BODY).status_code == 409


def test_local_models_are_checked_one_at_a_time(make_container, monkeypatch):
    """Probing several local models at once loads them all into memory and keeps every core busy, which can make a
    laptop overheat and hang. Step 1 checks local models in turn."""
    import asyncio

    from tests.conftest import FakeProvider
    state = {"now": 0, "most": 0}
    original = FakeProvider.complete

    async def slow(self, model, req, on_tokens=None):
        state["now"] += 1
        state["most"] = max(state["most"], state["now"])
        try:
            await asyncio.sleep(0.05)
            return await original(self, model, req, on_tokens)
        finally:
            state["now"] -= 1

    monkeypatch.setattr(FakeProvider, "complete", slow)
    with TestClient(create_app(make_container())) as client:
        run_id = client.post("/api/workspaces", json=BODY).json()["latest_run_id"]
        client.post(f"/api/runs/{run_id}/stages/1/start", json={})
        st = wait_for(client, run_id, 1)
        assert st["status"] == "completed", st
        assert {m["alias"] for m in st["output"]["models"]} == {"local-good", "local-guesser"}
        assert state["most"] == 1


def test_a_model_that_answers_but_fails_gets_its_own_message(make_container):
    with TestClient(create_app(make_container(responder=lambda a, r: GUESSING_PROBE))) as client:
        run_id = client.post("/api/workspaces", json=BODY).json()["latest_run_id"]
        client.post(f"/api/runs/{run_id}/stages/1/start", json={})
        st = wait_for(client, run_id, 1)
        assert st["status"] == "failed"
        assert "answered, but failed the check" in st["error"] and "pull a model" not in st["error"]


def test_no_reachable_model_still_says_to_start_ollama(make_container):
    with TestClient(create_app(make_container(healthy=False))) as client:
        run_id = client.post("/api/workspaces", json=BODY).json()["latest_run_id"]
        client.post(f"/api/runs/{run_id}/stages/1/start", json={})
        st = wait_for(client, run_id, 1)
        assert st["status"] == "failed" and "Start Ollama" in st["error"]


def test_a_running_step_can_be_stopped_and_run_again(make_container, monkeypatch):
    import asyncio
    import time

    from tests.conftest import FakeProvider
    original, gate = FakeProvider.complete, {"slow": True}

    async def slow(self, model, req, on_tokens=None):
        while gate["slow"]:
            await asyncio.sleep(0.05)
        return await original(self, model, req, on_tokens)

    monkeypatch.setattr(FakeProvider, "complete", slow)
    with TestClient(create_app(make_container())) as client:
        run_id = client.post("/api/workspaces", json=BODY).json()["latest_run_id"]
        assert client.post(f"/api/runs/{run_id}/stages/1/stop").status_code == 409        # not running
        client.post(f"/api/runs/{run_id}/stages/1/start", json={})
        time.sleep(0.3)
        r = client.post(f"/api/runs/{run_id}/stages/1/stop")
        assert r.status_code == 200 and r.json()["status"] == "failed"
        st = next(s for s in client.get(f"/api/runs/{run_id}").json()["stages"] if s["stage_no"] == 1)
        assert st["status"] == "failed" and st["error"].startswith("Stopped by")
        assert any(a["action"] == "stage.stopped" for a in client.get(f"/api/runs/{run_id}/audit").json())
        gate["slow"] = False
        client.post(f"/api/runs/{run_id}/stages/1/start", json={})
        assert wait_for(client, run_id, 1)["status"] == "completed"
