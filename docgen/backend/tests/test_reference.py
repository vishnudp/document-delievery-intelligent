"""Help → API reference and Agents: signed-in only, read from the registries, and an MCP tool for each reusable piece."""
from fastapi.testclient import TestClient

from app import auth
from app.api.auth import create
from app.main import create_app

PW = "a long enough password"


def test_the_reference_needs_an_account_and_follows_the_code(settings, make_container):
    settings.auth_mode = "password"
    auth._failed.clear()
    c = make_container()
    with c.session_factory() as db:
        create(db, "lena", "Lena", PW, True, "test")      # an administrator; an account without any role is refused, as elsewhere
    app = create_app(c)
    with TestClient(app) as anon:
        assert anon.get("/api/reference/openapi").status_code == 401
        assert anon.get("/api/reference/agents").status_code == 401
        assert anon.get("/openapi.json").status_code == 404           # the public schema stays off in password mode
        assert anon.post("/api/auth/login", json={"user": "lena", "password": PW}).status_code == 200

        r = anon.get("/api/reference/openapi")
        assert r.status_code == 200, r.text[:300]
        spec = r.json()
        assert spec["openapi"].startswith("3.") and "/api/reference/agents" in spec["paths"]

        cat = anon.get("/api/reference/agents").json()
        keys = {a["key"] for a in cat["delivery_agents"]}
        assert {"data_health", "delivery_forecast", "estimation_review", "plan_check", "delivery_review", "release_readiness"} <= keys
        for a in cat["delivery_agents"]:
            assert a["how"] and a["runs"] and a["proposes"], a["key"]          # every agent is explained in plain words
            assert not a["uses_model"], a["key"]                                # the agents work by rules
            assert a["mcp"]["input_schema"]["required"] == ["project_id"]
            assert a["http"]["path"].endswith(f"/agents/{a['key']}/runs")
        assert {p["id"] for p in cat["prompts"]} == {t["id"] for t in c.prompts.list()}
        assert all(p["http"] for p in cat["prompts"])                           # each template names the call that runs it
        assert all(set(p["local_chain"]) <= set(p["chain"]) for p in cat["prompts"])
        assert any(k["kind"] == "action" for k in cat["capabilities"]) and cat["assistant"]["mcp"]["name"] == "assistant_ask"
        assert {t["name"] for t in cat["tools"]} == {s["name"] for s in c.tools.specs()}
        text = str(cat)
        assert "PROJECT INSTRUCTIONS" not in text and "api_key" not in text.lower()   # no system prompt, no secret
