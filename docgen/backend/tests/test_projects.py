"""Projects: own features, settings and master prompt, Jira by quarter, and the documentation site view."""
import json

from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import Settings
from app.domain.project import ProjectSettings, effective, scoped
from app.main import create_app
from app.migrate import alembic_config
from app.models import Workspace
from app.scheduler import due
from tests.conftest import default_responder
from tests.flow import start
from tests.test_library import _masters, _write
from tests.test_stage1_api import BODY, wait_for
from tests.test_without_jira import _wait


def _project(client, name="Project one", **kw):
    return client.post("/api/workspaces", json={**BODY, "name": name, **kw}).json()


def test_jira_queries_follow_the_project():
    assert scoped('project = KB AND issuetype = Epic', ["ABC"], False) == 'project = "ABC" AND issuetype = Epic'
    assert scoped('project in (KB, "X") AND a = b', ["A", "B"], False) == 'project in ("A", "B") AND a = b'
    assert scoped("issuetype = Epic OR x = y", ["ABC"], False) == 'project = "ABC" AND (issuetype = Epic OR x = y)'
    assert scoped("project = KB AND x = y", ["ABC"], True) == "project = KB AND x = y"   # written for this project
    base = Settings(_env_file=None, jira_feature_jql="project = KB AND issuetype = Epic", jira_extra_jql="", docs_repo="a/b")
    s = effective(base, ProjectSettings(jira_project_keys=["abc"], docs_repo="", analysis_max_files=10))
    assert (s.jira_feature_jql, s.jira_extra_jql, s.docs_repo, s.analysis_max_files) == ('project = "ABC" AND issuetype = Epic', "", None, 10)
    assert base.docs_repo == "a/b"   # the defaults are not changed


def test_settings_belong_to_one_project(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        a, b = _project(client), _project(client, "Project two")
        url = f"/api/projects/{a['id']}/settings"
        for bad in ({"jira_release_jql": "fixVersion = Q7"}, {"jira_project_keys": ["not a key"]}, {"github_token": "x"},
                    {"docs_repo": "no slash"}, {"jira_feature_jql": "x = y ORDER BY z"}, {"jira_child_jql": " "}):
            assert client.put(url, json=bad).status_code == 422, bad
        assert client.put(url, json={}, headers={"X-User": "bob"}).status_code == 403
        r = client.put(url, json={"architecture_review_required": False, "monitor_interval_minutes": 5, "docs_features_path": "guides"}).json()
        assert r["own"]["monitor_interval_minutes"] == 5 and r["effective"]["docs_features_path"] == "guides"
        assert r["defaults"]["docs_features_path"] == "features" and "token" not in json.dumps(r).lower()
        assert client.get(f"/api/projects/{b['id']}/settings").json()["effective"]["docs_features_path"] == "features"
        last = {}
        assert due(c, last, 0) == [] and set(last) == {a["id"]}
        # general values can be edited, names stay unique
        body = {k: a[k] for k in ("name", "platform", "description", "releases", "docs_site_url", "enabled_integrations", "llm_policy")}
        assert client.put(f"/api/workspaces/{a['id']}", json={**body, "platform": "Other platform"}).json()["platform"] == "Other platform"
        assert client.put(f"/api/workspaces/{a['id']}", json={**body, "name": "Project two"}).status_code == 409
        assert client.post(f"/api/projects/{b['id']}/archive", json={"archived": True}).json() == {"archived": True}
        assert {w["name"]: w["archived"] for w in client.get("/api/workspaces").json()} == {"Project one": False, "Project two": True}


def test_features_by_project_and_quarter(make_container):
    with TestClient(create_app(make_container())) as client:
        a, b = _project(client), _project(client, "Project two")
        start(client, a["latest_run_id"], 1)
        url = f"/api/projects/{a['id']}/jira-features"
        assert client.get(url, params={"release": "Q9"}).status_code == 422   # not in scope
        items = client.get(url, params={"release": "Q7"}).json()["items"]
        assert [(i["key"], i["in_list"]) for i in items] == [("MOCK-101", False)]
        r = client.post(url, json={"release": "Q7", "keys": ["MOCK-101"]}).json()
        assert r["added"] == 1 and client.post(url, json={"release": "Q7", "keys": ["MOCK-101"]}).json() == {"ids": r["ids"], "added": 0}
        assert client.post(url, json={"release": "Q7", "keys": ["MOCK-999"]}).status_code == 409
        assert client.get(url, params={"release": "Q7"}).json()["items"][0]["in_list"]
        hub = _masters(client, a["id"])["Event Hub"]
        assert hub["releases"] == ["Q7"] and "Event Hub" not in _masters(client, b["id"])
        # documents for them, in their own project only
        assert client.post("/api/library/runs", json={"workspace_id": b["id"], "feature_ids": r["ids"]}).status_code == 422
        run = client.post("/api/library/runs", json={"workspace_id": a["id"], "feature_ids": r["ids"]}).json()["run_id"]
        assert wait_for(client, run, 5)["status"] == "awaiting_review"
        other = client.put(f"/api/runs/{run}/features/selection", json={"add": [_masters(client, b["id"])["Monitoring"]["id"]]})
        assert other.status_code == 404
        check = client.post(f"/api/projects/{a['id']}/settings/check-jira", json={"release": "Q7", "settings": {"jira_project_keys": ["KB"]}}).json()
        assert 'project = "KB" AND' in check["jql"] and check["error"] is None


def _quick(client, ws, name="System Diagram", docs=("A",)):
    run = client.post("/api/library/quick", json={"workspace_id": ws["id"], "name": name, "documents": list(docs),
                                                  "notes": "# Parts\n\nThe portal calls Kong. Kong routes to the event service."}).json()["run_id"]
    assert _wait(client, run)["status"] == "ready"
    return run


def test_master_prompt_is_used_and_versioned(make_container):
    seen = []

    def record(alias, req):
        if "Write the section" in req.system:
            seen.append(req.system)
        return default_responder(alias, req)

    c = make_container(record)
    with TestClient(create_app(c)) as client:
        ws = _project(client)
        start(client, ws["latest_run_id"], 1)
        url = f"/api/projects/{ws['id']}/prompt"
        p = client.get(url).json()
        assert p["version"] == 0 and p["text"] == p["default"] and "Never invent endpoints" in p["fixed"]["before"]
        assert "{{" not in p["fixed"]["before"] + p["fixed"]["after"] and "iGOT Karmayogi platform" in p["fixed"]["before"]
        _quick(client, ws)
        assert seen and all("EVOLUTION" in s and "Senior Product Analyst" in s and "PROJECT INSTRUCTIONS" in s and "<FeatureName>" not in s and "INPUTS.audience" in s for s in seen)
        assert any("– Evolution and Consumption Overview Summary\n" in s for s in seen)
        assert client.put(url, json={"text": p["default"]}).json()["version"] == 0   # nothing changed
        assert client.put(url, json={"text": "x" * 20, "documents": {"nope": "y"}}).status_code == 422
        assert client.put(url, json={"text": "x" * 20}, headers={"X-User": "bob"}).status_code == 403
        mine = "Write in British English. Keep {braces} as they are."
        p = client.put(url, json={"text": mine, "documents": {"overview": "Start with the users.", "hld": " "}}).json()
        assert p["version"] == 1 and p["documents"] == {"overview": "Start with the users."}
        seen.clear()
        run = _quick(client, ws, docs=("A", "F"))
        assert seen and all(mine in s and "Every statement" not in mine and "END OF PROJECT INSTRUCTIONS" in s for s in seen)
        assert {"Start with the users." in s for s in seen} == {True, False}   # only for the overview
        doc = next(d for d in client.get(f"/api/runs/{run}/documents").json()["documents"] if d["code"] == "A")
        assert "version 1 of the project's master prompt" in client.get(f"/api/runs/{run}/documents/{doc['id']}").json()["markdown"]
        p = client.put(url, json={"text": p["default"]}).json()   # back to the default is a version too
        assert p["version"] == 2 and p["text"] == p["default"] and [h["version"] for h in p["history"]] == [2, 1]


def test_platform_name_comes_from_the_project(make_container):
    c = make_container()
    t = c.prompts.get("requirements.extract")
    assert "for the Diksha platform." in c.prompts.system_for(t, "Diksha") and "{{" not in c.prompts.system_for(t, "Diksha")


def test_documentation_site(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        ws, other = _project(client), _project(client, "Project two")
        start(client, ws["latest_run_id"], 1)
        run = _quick(client, ws, docs=("A", "E"))
        url = f"/api/projects/{ws['id']}/site"
        assert client.get(url).json()["features"] == [] and client.get(url).json()["waiting"] == 2       # nobody has chosen a version yet
        client.put(url + "/versions", json={"mode": "latest"})
        s = client.get(url).json()
        f = s["features"][0]
        assert f["name"] == "System Diagram" and [d["key"] for d in f["documents"]] == ["overview", "context"] and f["summary"]
        assert s["totals"]["topics"] == 1 and s["totals"]["documents"] == 2 and "Monitoring" in [e["name"] for e in s["empty"]]
        assert f["documents"][0]["path"].endswith("overview.md")
        assert client.get(f"/api/projects/{other['id']}/site").json()["features"] == []
        hits = client.get(url + "/search", params={"q": "kong portal"}).json()["hits"]
        assert hits and all(h["feature_id"] == f["id"] for h in hits) and "[^" not in hits[0]["text"]
        assert client.get(url + "/search", params={"q": "zebra"}).json()["hits"] == []
        # approved only: the newest accepted version, even when a newer draft exists
        assert client.get(url, params={"approved": True}).json()["features"] == []
        fid = client.get(f"/api/runs/{run}/features").json()["features"][0]["id"]
        vid, n = _write(c, run, fid, "A", "published")
        _write(c, run, fid, "A")
        assert [(d["id"], d["version"]) for d in client.get(url, params={"approved": True}).json()["features"][0]["documents"]] == [(vid, n)]
        o = client.get("/api/projects/overview").json()["projects"]
        assert o[ws["id"]]["documents"] == 2 and o[other["id"]] == {"features": 0, "documents": 0, "latest_at": None}


def test_shared_features_are_split_by_project(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with eng.begin() as conn:
        cfg = alembic_config(eng)
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0008")
        for w in "12":
            conn.execute(text("INSERT INTO workspaces (id, name, platform, description, releases, docs_site_url, enabled_integrations, "
                              f"llm_policy, created_by, created_at, updated_at) VALUES ('w{w}', 'P{w}', 'x', '', '[]', 'https://x', '[]', '{{}}', 'u', "
                              f"'2026-01-0{w}', '2026-01-01')"))
            conn.execute(text(f"INSERT INTO pipeline_runs (id, workspace_id, status, created_at) VALUES ('r{w}', 'w{w}', 'active', '2026-01-01')"))
        conn.execute(text("INSERT INTO master_features (id, name, canon, category, jira_key, counters, created_by, created_at) VALUES "
                          "('m1', 'Q7 | Event Hub', 'q7eventhub', 'product', 'KB-1', '{\"srs\": 4}', 'u', '2026-01-01'), "
                          "('m2', 'Only two', 'onlytwo', 'product', 'KB-2', '{}', 'u', '2026-01-01')"))
        cols = ("id, run_id, position, entry_ids, input_label, resolution, fix_versions, candidates, notes, mock, action_ack, existing_docs, "
                "documents, recommendations, master_id")
        for i, (run, m) in enumerate([("r1", "m1"), ("r2", "m1"), ("r2", "m2")]):
            conn.execute(text(f"INSERT INTO features ({cols}) VALUES ('f{i}', '{run}', 1, '[]', 'x', 'resolved', '[\"iGOT Q9\"]', '[]', '[]', 0, 0, "
                              f"'{{}}', '[]', '[]', '{m}')"))
        command.upgrade(cfg, "head")
        rows = conn.execute(text("SELECT workspace_id, id, name, category, releases, counters FROM master_features")).fetchall()
        product = {(r[0], r[2]): r for r in rows if r[3] == "product"}
        assert set(product) == {("w1", "Q7 | Event Hub"), ("w2", "Q7 | Event Hub"), ("w2", "Only two")}
        assert json.loads(product["w2", "Q7 | Event Hub"][4]) == ["Q7"] and json.loads(product["w2", "Only two"][4]) == ["Q9"]
        assert json.loads(product["w2", "Q7 | Event Hub"][5]) == {"srs": 4}
        assert sorted(r[2] for r in rows if r[3] == "other" and r[0] == "w2") == sorted(r[2] for r in rows if r[3] == "other" and r[0] == "w1")
        links = dict(conn.execute(text("SELECT id, master_id FROM features")).fetchall())
        assert links == {"f0": "m1", "f1": product["w2", "Q7 | Event Hub"][1], "f2": "m2"}


def test_delete_project(make_container, tmp_path, monkeypatch):
    from app.config import settings
    from app.models import Base
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path / "st"))
    c = make_container()
    with TestClient(create_app(c)) as client:
        a, b = _project(client), _project(client, "Project two")
        runs = [_quick(client, a), _quick(client, b)]

        def count(t, where=""):
            with c.session_factory() as db:
                return db.execute(text(f'select count(*) from "{t}" {where}')).scalar()

        tables = [t.name for t in Base.metadata.sorted_tables if t.name not in ("audit_events", "tenants")]
        before = {t: count(t) for t in tables}
        from app.domain.storage import run_dir
        (run_dir(runs[0], "diagrams") / "x.svg").write_text("x")
        keep = run_dir(runs[1])
        url = f"/api/projects/{a['id']}"
        assert client.delete(url, headers={"X-User": "bob"}).status_code == 403
        monkeypatch.setattr(c.jobs, "busy", lambda ids: True)
        assert client.delete(url).status_code == 409 and count("workspaces") == 2
        monkeypatch.undo()
        monkeypatch.setattr(settings, "storage_dir", str(tmp_path / "st"))
        assert client.delete(url).json() == {"deleted": a["id"]}
        # both projects held the same, so exactly half of every table is left and nothing points to the deleted one
        assert before["document_versions"] and before["features"] and before["stage_events"]
        assert {t: count(t) for t in tables} == {t: n // 2 for t, n in before.items()}
        with c.session_factory() as db:
            assert db.execute(text("pragma foreign_key_check")).all() == []
        assert not (tmp_path / "st" / runs[0]).exists() and keep.exists()
        assert client.delete(url).status_code == 404 and client.get(f"/api/runs/{runs[0]}/events").status_code == 404
        assert [w["name"] for w in client.get("/api/workspaces").json()] == ["Project two"]
        assert count("audit_events", "where action = 'workspace.deleted'") == 1
        assert _project(client)["name"] == "Project one"   # the name is free again


def test_changed_env_file_is_reported(make_container, tmp_path, monkeypatch):
    from app import config
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("A=1")
    monkeypatch.setattr(config, "_loaded", config._env_state())
    with TestClient(create_app(make_container())) as client:
        assert client.get("/api/health").json() == {"ok": True, "env_changed": False}
        import os
        os.utime(tmp_path / ".env", (1, 1))
        assert client.get("/api/health").json()["env_changed"] is True
