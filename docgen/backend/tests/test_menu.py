"""Docs site menu (order and parents), the default master prompt and the model of each task."""
from fastapi.testclient import TestClient

from app.domain.project import fill
from app.domain.publication import nav_snippet
from app.main import create_app
from tests.test_stage1_api import BODY


def _site(client, ws):
    return client.get(f"/api/projects/{ws}/site").json()


def test_order_and_parents(make_container):
    with TestClient(create_app(make_container())) as client:
        ws = client.post("/api/workspaces", json=BODY).json()["id"]
        client.post("/api/library/features", json={"workspace_id": ws, "category": "product", "lines": ["Alpha", "Beta", "Gamma", "Delta"]})
        ids = {f["name"]: f["id"] for f in client.get("/api/library/features", params={"workspace_id": ws}).json()["features"]}
        names = lambda: [e["name"] for e in _site(client, ws)["empty"] if e["category"] == "product"]  # noqa: E731
        assert names() == ["Alpha", "Beta", "Delta", "Gamma"]
        url = f"/api/projects/{ws}/site/menu"
        put = lambda *rows: client.put(url, json={"items": [{"id": ids[n], "parent_id": ids.get(p)} for n, p in rows]})  # noqa: E731
        assert put(("Gamma", None), ("Alpha", "Gamma"), ("Beta", "Alpha")).status_code == 200
        assert names() == ["Gamma", "Alpha", "Beta", "Delta"]        # not named: at the end
        parents = {e["name"]: e["parent_id"] for e in _site(client, ws)["empty"]}
        assert parents["Beta"] == ids["Alpha"] and parents["Gamma"] is None
        assert "itself" in put(("Gamma", "Beta"), ("Alpha", "Gamma"), ("Beta", "Alpha")).json()["detail"]
        assert "3 levels" in put(("Gamma", None), ("Alpha", "Gamma"), ("Beta", "Alpha"), ("Delta", "Beta")).json()["detail"]
        assert client.put(url, json={"items": [{"id": "nope"}]}).status_code == 422
        assert client.put(url, json={"items": []}, headers={"X-User": "bob"}).status_code == 403
        one = lambda n, p: client.put(f"/api/library/features/{ids[n]}/parent", json={"parent_id": ids.get(p)})  # noqa: E731
        assert one("Delta", "Gamma").status_code == 200 and one("Gamma", "Delta").status_code == 422
        assert names() == ["Gamma", "Alpha", "Beta", "Delta"]
        # removing a feature keeps the ones under it
        assert client.delete(f"/api/library/features/{ids['Alpha']}").status_code == 200
        assert {e["name"]: e["parent_id"] for e in _site(client, ws)["empty"]}["Beta"] == ids["Gamma"]


def test_navigation_snippet_is_nested():
    out = nav_snippet([{"name": "Learning", "level": 0, "docs": []}, {"name": "AI Tutor", "level": 1, "docs": [{"title": "SRS", "path": "docs/f/srs.md"}]}])
    assert out.endswith("- Features:\n    - Learning:\n        - AI Tutor:\n            - SRS: f/srs.md\n")


def test_placeholders():
    text = "<FeatureName> | <feature_name> | <Document Name> | <JiraKeys> | <Audience> | <b>"
    assert fill(text, "AI Tutor", "SRS", ["KB-1", "KB-2"]) == "AI Tutor | AI Tutor | SRS | KB-1, KB-2 | INPUTS.audience | <b>"


def test_every_task_has_a_choice_of_models(make_container):
    with TestClient(create_app(make_container())) as client:
        tasks = {t["route"]: t for t in client.get("/api/llm/models", params={"allow_online": True}).json()["tasks"]}
        assert list(tasks)[:6] == ["requirements", "diagrams", "long_document", "gap_analysis", "document:overview", "document:key_links"]
        assert all("local-good" in t["models"] and "local-guesser" in t["models"] and t["chain"] for t in tasks.values())
        body = {**BODY, "llm_policy": {"allow_online": False, "data_classification": "internal", "route_overrides": {"gap_analysis": "local-guesser"}}}
        assert client.post("/api/workspaces", json=body).status_code == 201
