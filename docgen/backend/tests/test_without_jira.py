"""Documents created without Jira: reading whole repositories, the system diagram, and the one-form flow."""
import time

from fastapi.testclient import TestClient

from app.domain import code as cd
from app.domain import system
from app.main import create_app
from app.models import SourceDocument
from app.tools import mock_code
from tests.conftest import default_responder
from tests.flow import start
from tests.test_stage1_api import BODY

PLAY = """# User routes
GET     /v1/user/read/:uid      @controllers.usermanagement.UserController.getUserById(uid: String, req: play.mvc.Http.Request)
POST    /v1/user/search         controllers.SearchController.search(req: Request)
GET     /v1/file/$id<[0-9]+>    controllers.FileController.get(id)
"""
ANGULAR = """
const PROXY = '/apis/proxies/v8'
const API_END_POINTS = {
  SEARCH: `${PROXY}/user/v1/search`,
  READ: (id: string) => `${PROXY}/user/v1/read/${id}`,
}
export class UserService {
  search(req: any): Observable<any> { return this.http.post<any>(API_END_POINTS.SEARCH, req) }
  read(id: string) { return this.http.get<NsUser.IUser[]>(API_END_POINTS.READ(id)) }
  other() { return this.http.get(`/assets/config.json`) }
}
"""
COMPOSE = "services:\n  db:\n    image: cassandra:3.11\n    environment:\n      PASSWORD: hunter2\n  # kafka is gone\n  cache:\n    image: redis\n"


def test_reads_play_routes_and_angular_constants():
    eps = cd.endpoints_in("service/conf/routes", PLAY)
    assert [(e["method"], e["path"], e["line"]) for e in eps] == [
        ("GET", "/v1/user/read/{uid}", 2), ("POST", "/v1/user/search", 3), ("GET", "/v1/file/{id}", 4)]
    calls = [(c["method"], c["path"]) for c in cd.client_calls_in("user.service.ts", ANGULAR)]
    assert calls == [("POST", "/apis/proxies/v8/user/v1/search"), ("GET", "/apis/proxies/v8/user/v1/read")]


def test_configuration_is_scanned_but_never_kept():
    files = [{"path": "docker-compose.yml", "text": COMPOSE, "why": ""}, {"path": "src/a.py", "text": "x = 1\n", "why": ""}]
    r = cd.analyze_repo_files("o/svc", "backend", files, [], True)
    assert [(t["name"], t["line"]) for t in r["tech"]] == [("Cassandra", 3), ("Redis", 8)]
    assert [f["path"] for f in r["files"]] == ["src/a.py"] and "hunter2" not in str(r)


def test_files_are_spread_over_a_large_repository():
    files = [{"path": p} for p in [*(f"src/services/s{i}.ts" for i in range(50)), "conf/routes", "package.json", "src/models/user.ts",
                                   "src/services/a.spec.ts", "node_modules/x/index.js", "logo.png"]]
    picked = [f["path"] for f in system.select_files(files, [], 6)]
    assert {"conf/routes", "package.json", "src/models/user.ts"} <= set(picked) and len(picked) == 6
    assert not any("spec" in p or "node_modules" in p for p in picked)


def test_a_connection_needs_both_ends_in_the_source():
    item = {"from": "Portal", "to": "Kong", "citations": ["D1#1"]}
    assert system.grounded([item, {**item, "to": "Oracle"}], {"D1#1": "The portal calls Kong."}) == [item]


def _setup(client):
    ws = client.post("/api/workspaces", json=BODY).json()
    start(client, ws["latest_run_id"], 1)
    repos = {}
    for kind, names in (("frontend", ["mock-org/igot-portal"]), ("backend", ["mock-org/event-service"])):
        for r in client.post(f"/api/workspaces/{ws['id']}/repositories/bulk", json={"kind": kind, "links": names}).json()["added"]:
            repos[r["kind"]] = r["id"]
    return ws, repos


def _wait(client, run_id):
    for _ in range(600):
        q = client.get(f"/api/library/quick/{run_id}").json()
        if q["status"] != "working":
            return q
        time.sleep(0.05)
    raise AssertionError(q)


def test_system_diagram_from_code_only(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        ws, repos = _setup(client)
        body = {"workspace_id": ws["id"], "name": "System Diagram", "documents": ["E", "F"],
                "repositories": [{"id": repos["frontend"], "branch": "develop"}, {"id": repos["backend"], "branch": "main"}]}
        r = client.post("/api/library/quick", json=body)
        assert r.status_code == 201, r.text
        run_id = r.json()["run_id"]
        q = _wait(client, run_id)
        assert q["status"] == "ready", q
        docs = {d["code"]: d for d in q["documents"]}
        assert set(docs) == {"E", "F"} and docs["E"]["version"] == 1 and docs["E"]["status"] == "draft"
        e = client.get(f"/api/runs/{run_id}/documents/{docs['E']['id']}").json()
        mm = client.get(f"/api/runs/{run_id}/analysis").json()["features"][0]["diagrams"][0]["mermaid"]
        assert 'subgraph g_frontend["Frontend"]' in mm and "igot-portal<br/>branch develop" in mm and "event-service<br/>branch main" in mm
        assert "-->|" in mm and "t_MongoDB" in mm and 'users(["Users"])' in mm
        assert "x_apis" in mm and "-.->" in mm   # the tutor API is in no chosen repository
        assert "| mock-org/event-service | Backend | main |" in e["markdown"] and "Created without Jira by local-user" in e["markdown"]
        assert "made-up example data" in e["markdown"]
        assert q["documents"][0]["feature"] == "System Diagram"

        # the gates were passed by the system, not in the user's name, and the documents still wait for a review
        stages = {s["stage_no"]: s["status"] for s in client.get(f"/api/runs/{run_id}").json()["stages"]}
        assert stages[15] == "awaiting_review" and stages[17] == "locked"
        ap = client.get(f"/api/runs/{run_id}/approvals").json()
        assert [a["stage_no"] for a in ap] == [7, 10, 12] and {a["actor"] for a in ap} == {"system"}
        # it stays beside the pipeline's own run, and can be created again as the next version
        assert client.get(f"/api/workspaces/{ws['id']}").json()["latest_run_id"] == ws["latest_run_id"]
        assert {x["quick"] for x in client.get(f"/api/library/workspaces/{ws['id']}/runs").json()["runs"]} == {True, False}
        again = client.post("/api/library/quick", json={**body, "documents": ["E"]}).json()["run_id"]
        assert _wait(client, again)["documents"][0]["version"] == 2
        items = client.get("/api/library/quick", params={"workspace_id": ws["id"]}).json()["items"]
        assert [i["run_id"] for i in items] == [again, run_id] and items[0]["request"]["repositories"][0]["branch"] == "develop"


NOTES = """# How it fits together

The Web Portal calls Kong.
Kong calls the User Service.
The User Service stores profiles in Cassandra.
"""


def test_notes_only_and_notes_with_code(make_container):
    with TestClient(create_app(make_container())) as client:
        ws, repos = _setup(client)
        body = {"workspace_id": ws["id"], "name": "Login flow", "documents": ["E", "A", "C"], "notes": NOTES + "\nUsers must sign in again after 30 minutes.\n"}
        run_id = client.post("/api/library/quick", json=body).json()["run_id"]
        q = _wait(client, run_id)
        assert q["status"] == "ready" and len(q["documents"]) == 3, q
        mm = client.get(f"/api/runs/{run_id}/analysis").json()["features"][0]["diagrams"][0]["mermaid"]
        assert mm.count("-.->") == 3 and "-->" not in mm and 't_Cassandra[("Cassandra")]' in mm and 'd_userservice["User Service"]' in mm
        text = {d["code"]: client.get(f"/api/runs/{run_id}/documents/{d['id']}").json()["markdown"] for d in q["documents"]}
        assert "Dotted lines" in text["E"] and 'described in Notes' in text["E"]
        assert "sign in again after 30 minutes" in text["C"] and "Not stated" not in text["A"]
        # a name in the notes that is a chosen repository is the same box
        body = {**body, "documents": ["E"], "notes": "The event-service calls Keycloak.", "repositories": [{"id": repos["backend"], "branch": "main"}]}
        run_id = client.post("/api/library/quick", json=body).json()["run_id"]
        assert _wait(client, run_id)["status"] == "ready"
        mm = client.get(f"/api/runs/{run_id}/analysis").json()["features"][0]["diagrams"][0]["mermaid"]
        assert 'r_mock_org_event_service -.->|"calls"| t_Keycloak' in mm


def test_problems_are_reported_together_before_anything_is_created(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        ws, repos = _setup(client)
        body = {"workspace_id": ws["id"], "name": "System Diagram", "documents": ["E"]}
        post = lambda **k: client.post("/api/library/quick", json={**body, **k})  # noqa: E731
        assert "at least one repository" in str(post().json())
        be = [{"id": repos["backend"], "branch": "no-such-branch"}]
        p = post(repositories=be, links=["https://example.com/x"], documents=["E", "C"]).json()["detail"]["problems"]
        assert len(p) == 2 and "no-such-branch" in p[0] or "branches" in p[0]
        assert "cannot be written from code alone" in str(post(repositories=[{"id": repos["backend"], "branch": "main"}], documents=["C"]).json())
        assert "describes code" in str(post(notes="Some notes.", documents=["D"]).json())
        assert client.post("/api/library/quick", json={**body, "notes": "x"}, headers={"X-User": "bob"}).status_code == 403
        # live integrations without a GitHub token: example code only when asked for
        c.settings.use_mock_integrations = False
        ok = [{"id": repos["backend"], "branch": "main"}]
        assert "GitHub is not connected" in str(post(repositories=ok).json())
        assert client.get("/api/library/quick", params={"workspace_id": ws["id"]}).json()["items"] == []
        r = post(repositories=ok, allow_example=True)
        assert r.status_code == 201 and _wait(client, r.json()["run_id"])["status"] == "ready"


def test_a_stopped_run_can_be_continued(make_container, monkeypatch):
    broken = {"on": True}

    def files_for(repo, tick, real=mock_code.files_for):
        if broken["on"]:
            raise RuntimeError("GitHub is down")
        return real(repo, tick)

    c = make_container(default_responder)
    with TestClient(create_app(c)) as client:
        ws, repos = _setup(client)
        import app.tools.mock as mock
        target = mock if hasattr(mock, "files_for") else mock_code
        monkeypatch.setattr(target, "files_for", files_for)
        run_id = client.post("/api/library/quick", json={"workspace_id": ws["id"], "name": "System Diagram", "documents": ["E"],
                             "repositories": [{"id": repos["backend"], "branch": "main"}]}).json()["run_id"]
        q = _wait(client, run_id)
        assert q["status"] == "stopped" and q["stage_no"] == 11 and q["error"], q
        broken["on"] = False
        time.sleep(0.1)
        assert client.post(f"/api/library/quick/{run_id}/resume").status_code == 202
        q = _wait(client, run_id)
        assert q["status"] == "ready" and len(q["documents"]) == 1, q
        assert client.post(f"/api/library/quick/{run_id}/resume").status_code == 409
        with c.session_factory() as db:
            assert all("docker-compose" not in d.title and "package.json" not in d.title for d in db.query(SourceDocument))


def test_a_topic_with_code_only_passes_gate_b_in_the_pipeline(make_container):
    """System Architecture in the normal pipeline used to stop at Gate B: it has no requirements."""
    from tests.flow import approve
    with TestClient(create_app(make_container())) as client:
        ws, repos = _setup(client)
        topic = next(f["id"] for f in client.get("/api/library/features").json()["features"] if f["name"] == "System Architecture")
        run = client.post("/api/library/runs", json={"workspace_id": ws["id"], "feature_ids": [topic]}).json()["run_id"]
        from tests.test_stage1_api import wait_for
        wait_for(client, run, 5)
        client.post(f"/api/runs/{run}/stages/5/confirm")
        start(client, run, 6)
        f = client.get(f"/api/runs/{run}/sources").json()["features"][0]
        for fr in f["repositories"]:
            client.put(f"/api/runs/{run}/feature-repos/{fr['id']}", json={"branch": "develop"})
        client.post(f"/api/runs/{run}/features/{f['feature']['id']}/missing-acks", json={"expectation": "requirements_doc", "reason": "Only code"})
        sus = [s["id"] for s in f["sources"]]
        if sus:
            client.patch(f"/api/runs/{run}/sources", json={"ids": sus, "included": False})
        assert client.post(f"/api/runs/{run}/stages/6/confirm").status_code == 200
        start(client, run, 7)
        approve(client, run, 7)
        for n in (8, 9):
            assert start(client, run, n)["status"] == "completed", n
        assert start(client, run, 10)["status"] == "awaiting_review"
        approve(client, run, 10)
        st = start(client, run, 11)
        assert st["status"] == "completed" and st["output"]["endpoints"] == 4, st
