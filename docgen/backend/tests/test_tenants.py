"""Several organisations in one installation: nothing of one can be reached from another."""
import asyncio
import dataclasses
import json
import os

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app import auth, tenancy
from app.api.auth import create
from app.llm.router import RoutingError, WorkspaceLLMPolicy
from app.main import create_app
from app.models import DocumentVersion, Feature, LLMCall, MasterFeature, Tenant, Workspace
from app.pipeline.jobs import JobManager
from tests.test_again import to_review
from tests.test_people import PW, login
from tests.test_stage1_api import BODY


@pytest.fixture
def two(make_container, settings, tmp_path):
    """The organisation that was here (root runs the platform, owen its administrator, with a finished run) and Acme (ada, its administrator, and ben)."""
    with TestClient(create_app(make_container())) as client:
        run_id, ws = to_review(client)
    settings.auth_mode = "password"
    settings.secrets_key_file = str(tmp_path / "secrets.key")
    auth._failed.clear()
    c = make_container()
    with c.session_factory() as db:
        create(db, "root", "Root", PW, False, "test", platform=True)
        create(db, "owen", "Owen", PW, True, "test")
    app = create_app(c)
    with TestClient(app) as root:
        login(root, "root")
        r = root.post("/api/platform/organisations", json={"name": "Acme", "admin": {"user": "ada", "display_name": "Ada", "password": PW}})
        assert r.status_code == 201, r.text
        ada = login(TestClient(app), "ada")
        assert ada.post("/api/accounts", json={"user": "ben", "display_name": "Ben", "password": PW}).status_code == 201
        theirs = ada.post("/api/workspaces", json=BODY).json()
        yield type("Two", (), dict(app=app, c=c, root=root, ada=ada, acme=r.json()["id"], run=run_id, ws=ws, theirs=theirs))


def ids(two):
    with two.c.session_factory() as db:
        f = db.scalar(select(Feature).where(Feature.run_id == two.run))
        v = db.scalar(select(DocumentVersion).where(DocumentVersion.run_id == two.run))
        return {"workspace_id": two.ws, "ws_id": two.ws, "project_id": two.ws, "run_id": two.run, "mid": f.master_id, "fid": f.id, "feature_id": f.id, "vid": v.id, "stage_no": "5"}


def test_every_address_of_a_project_is_closed_to_the_other_organisation(two):
    known, tried = ids(two), 0
    ben = login(TestClient(two.app), "ben")
    for route in two.app.routes:
        if not isinstance(route, APIRoute):
            continue
        path_names = {p.name for p in route.dependant.path_params}
        query_names = {p.name for p in route.dependant.query_params}
        about = {"workspace_id", "ws_id", "project_id", "run_id", "mid", "feature_id"}
        if not about & (path_names | query_names):
            continue
        path = route.path
        for n in path_names:
            path = path.replace("{%s}" % n, known.get(n, "1")).replace("{%s:path}" % n, known.get(n, "1"))
        query = {n: known[n] for n in query_names & about}
        for who in (two.root, two.ada, ben):       # running the platform opens no project either
            for method in route.methods - {"HEAD"}:
                r = who.request(method, path, params=query)
                assert r.status_code in (403, 404), (method, path, query, r.status_code, r.text[:200])
                assert who is not two.ada or r.status_code == 404, (method, path, r.text[:200])
                tried += 1
    assert tried > 300


def test_naming_an_own_project_as_well_opens_nothing(two):
    for path in (f"/api/runs/{two.run}", f"/api/runs/{two.run}/features", f"/api/runs/{two.run}/documents"):
        for name in ("ws_id", "workspace_id", "project_id"):
            assert two.ada.get(path, params={name: two.theirs["id"]}).status_code == 404, (path, name)
        assert two.ada.get(path, params={"run_id": two.theirs["latest_run_id"]}).status_code == 404


def test_lists_and_requests_with_a_body(two):
    known, ada = ids(two), two.ada
    assert [w["id"] for w in ada.get("/api/workspaces").json()] == [two.theirs["id"]]
    assert set(ada.get("/api/projects/overview").json()["projects"]) == {two.theirs["id"]}
    assert ada.get("/api/library/documents").json()["documents"] == []
    assert {f["workspace_id"] for f in ada.get("/api/library/features").json()["features"]} <= {two.theirs["id"]}
    assert ada.get("/api/admin/metrics").json()["total"]["requests"] == 0
    assert two.ws not in json.dumps(ada.get("/api/auth/me").json())
    with two.c.session_factory() as db:
        db.get(Workspace, two.ws).releases = ["Q77"]
        db.commit()
    assert "Q77" not in ada.get("/api/stages").json()["releases"] and "Q77" in login(TestClient(two.app), "owen").get("/api/stages").json()["releases"]
    assert {a["user"] for a in ada.get("/api/accounts").json()["accounts"]} == {"ada", "ben"}
    assert not any(two.ws in json.dumps(e) or e["project"] == "Event docs" for e in ada.get("/api/organisation/activity").json()["events"] if e["actor"] != "ada")
    doc = {"ids": [known["vid"]]}
    for path, body in (("library/features", {"workspace_id": two.ws, "category": "other", "lines": ["x y"]}), ("library/documents/delete", doc), ("library/documents/regenerate", doc),
                       ("library/documents/regenerate/preview", doc), ("library/documents/zip", doc), ("library/runs", {"workspace_id": two.ws, "feature_ids": [known["mid"]]}),
                       ("library/runs", {"workspace_id": two.theirs["id"], "feature_ids": [known["mid"]]}),
                       ("library/quick", {"workspace_id": two.ws, "name": "topic", "documents": ["A"], "notes": "x"})):
        r = ada.post(f"/api/{path}", json=body)
        assert r.status_code in (403, 404, 422), (path, r.status_code, r.text[:200])
    with two.c.session_factory() as db:
        assert db.get(DocumentVersion, known["vid"]) is not None
    # and the other way round: the organisation that runs the server sees nothing of Acme
    owen = login(TestClient(two.app), "owen")
    assert [w["id"] for w in owen.get("/api/workspaces").json()] == [two.ws]
    assert owen.get("/api/admin/metrics").json()["total"]["requests"] > 0 and owen.get(f"/api/workspaces/{two.theirs['id']}").status_code == 404
    assert owen.get("/api/platform").status_code == 403 and ada.get("/api/platform").status_code == 403


def test_names_belong_to_an_organisation(two):
    with two.c.session_factory() as db:      # the fixture gave both projects the same name
        assert {w.tenant_id for w in db.scalars(select(Workspace).where(Workspace.name == BODY["name"]))} >= {two.acme}
    assert two.ada.post("/api/workspaces", json=BODY).status_code == 409
    owen = login(TestClient(two.app), "owen")
    assert owen.post("/api/workspaces", json={**BODY, "name": "Only Acme has it"}).status_code == 201
    assert two.ada.post("/api/workspaces", json={**BODY, "name": "Only Acme has it"}).status_code == 201


# ------------------------------------------------------------------ people

def test_nobody_gets_more_by_managing_people(two):
    ada, root = two.ada, two.root
    # names are unique in the installation; a person of another organisation is not added by guessing the name
    assert ada.post("/api/accounts", json={"user": "owen", "display_name": "x", "password": PW}).status_code == 409
    r = ada.put(f"/api/workspaces/{two.theirs['id']}/members", json={"user": "owen", "display_name": "x", "roles": ["admin"]})
    nobody = ada.put(f"/api/workspaces/{two.theirs['id']}/members", json={"user": "nobody", "display_name": "x", "roles": ["admin"]})
    assert r.status_code == nobody.status_code == 422 and r.json()["detail"].replace("owen", "nobody") == nobody.json()["detail"]
    for method, body in (("PATCH", {"password": "a-new-password"}), ("PATCH", {"is_admin": False}), ("DELETE", None)):
        assert ada.request(method, "/api/accounts/owen", json=body).status_code == 404
    # ben is in two organisations now: whoever sets his password could enter the other one
    assert root.post("/api/platform/organisations/default/people", json={"user": "ben"}).status_code == 201
    assert ada.patch("/api/accounts/ben", json={"password": "a-new-password"}).status_code == 403
    assert ada.patch("/api/accounts/ben", json={"active": False}).status_code == 403
    # and the person who runs the platform
    owen = login(TestClient(two.app), "owen")
    assert owen.patch("/api/accounts/root", json={"password": "a-new-password"}).status_code == 403
    assert owen.put("/api/platform/admins", json={"user": "owen", "on": True}).status_code == 403
    assert root.put("/api/platform/admins", json={"user": "root", "on": False}).status_code == 409       # the last one
    assert ada.patch("/api/accounts/ada", json={"is_admin": False}).status_code == 409 and ada.delete("/api/accounts/ada").status_code == 409


def test_one_person_in_two_organisations(two):
    root, ada = two.root, two.ada
    ada.put(f"/api/workspaces/{two.theirs['id']}/members", json={"user": "ben", "display_name": "Ben", "roles": ["documentation_lead"]})
    root.post("/api/platform/organisations/default/people", json={"user": "ben", "is_admin": True})
    ben = login(TestClient(two.app), "ben")
    look = lambda id_: ben.post("/api/auth/organisation", json={"id": id_}).status_code  # noqa: E731
    assert look("default") == 200 and [w["id"] for w in ben.get("/api/workspaces").json()] == [two.ws] and ben.get("/api/auth/me").json()["is_admin"]
    assert look(two.acme) == 200 and [w["id"] for w in ben.get("/api/workspaces").json()] == [two.theirs["id"]] and not ben.get("/api/auth/me").json()["is_admin"]
    assert ben.get(f"/api/workspaces/{two.ws}").status_code == 200          # a link to a project of the other one still opens
    assert ben.get("/api/admin/metrics").status_code == 403                 # but gives no rights here
    assert ada.post("/api/auth/organisation", json={"id": "default"}).status_code == 404
    assert ada.delete("/api/accounts/ben").status_code == 200
    assert look(two.acme) == 404 and ben.get(f"/api/workspaces/{two.theirs['id']}").status_code == 404
    assert [w["id"] for w in ben.get("/api/workspaces").json()] == [two.ws]


# ------------------------------------------------------------------ connections, cache, models

def test_connections_are_the_organisations_own_and_tokens_stay_secret(two, settings, monkeypatch):
    async def fine(*a, **k):
        return None
    monkeypatch.setattr("app.api.organisations.check_address", fine)
    c, ada = two.c, two.ada
    settings.use_mock_integrations = False
    settings.jira_base_url, settings.jira_email, settings.jira_api_token, settings.github_token = "https://server.example", "s@server.example", "server-secret", "server-github"
    settings.docs_repo, settings.swagger_private_hosts = "server/docs", "inside.server"
    c.tools = __import__("app.tools.factory", fromlist=["x"]).build_tool_registry(settings, c.cache)
    one = lambda: {x["kind"]: x for x in ada.get("/api/organisation").json()["connections"]}  # noqa: E731
    # nothing of the server, neither used nor shown
    assert not any(x["connected"] or x["from"] for x in one().values()) and "server" not in json.dumps([x["values"] for x in one().values()])
    put = lambda **k: ada.put("/api/organisation/connections/jira", json=k)  # noqa: E731
    assert put(address="http://acme.atlassian.net", email="a@acme.example", token="t").status_code == 422
    assert put(address="https://acme.atlassian.net", email="a@acme.example").status_code == 422                 # no token
    r = put(address="https://acme.atlassian.net/wiki/", email="a@acme.example", token="acme-secret-1")
    assert r.status_code == 200 and "acme-secret-1" not in r.text and one()["jira"]["connected"] and one()["jira"]["token"] is True
    assert one()["jira"]["values"] == {"address": "https://acme.atlassian.net", "email": "a@acme.example"}
    with c.session_factory() as db:
        t = db.get(Tenant, two.acme)
        assert "acme-secret-1" not in json.dumps([t.connections, t.secrets, t.limits])
        mine, server = tenancy.container_of(c, t), tenancy.container_for_id(c, db, "default")
        assert server is c and mine.settings.jira_api_token == "acme-secret-1" and mine.settings.public_hosts_only
        assert (mine.settings.github_token, mine.settings.docs_repo, mine.settings.swagger_private_hosts) == (None, None, "")
        assert mine.tools.integrations()["github"].mock and not mine.tools.integrations()["jira"].mock and mine.tools.integrations()["jira"].base_url == "https://acme.atlassian.net"
        from app.domain.project import container_for
        assert container_for(c, db.get(Workspace, two.theirs["id"])).settings.jira_api_token == "acme-secret-1"
        assert container_for(mine, db.get(Workspace, two.ws)).settings.jira_api_token == "server-secret"       # whoever asks, the project decides
        # a row copied to another organisation does not open
        other = Tenant(id="x", name="x", connections=t.connections, secrets=t.secrets, uses_server=False, revision=1)
        assert tenancy.settings_of(settings, other).jira_api_token is None
    assert oct(os.stat(settings.secrets_key_file).st_mode)[-3:] == "600"
    # the token only goes to the address it was entered for
    assert put(address="https://evil.example", email="a@acme.example").status_code == 422
    assert put(address="https://acme.atlassian.net", email="b@acme.example").status_code == 200 and one()["jira"]["values"]["email"] == "b@acme.example"
    assert not any("secret" in json.dumps(e) for e in ada.get("/api/organisation/activity").json()["events"])
    # ben is no administrator
    ben = login(TestClient(two.app), "ben")
    assert ben.get("/api/organisation").status_code == 403 and ben.put("/api/organisation/connections/jira", json={}).status_code == 403
    # another key: not readable, and said so
    settings.secrets_keys = __import__("cryptography.fernet", fromlist=["x"]).Fernet.generate_key().decode()
    c.tenants.clear()
    assert "cannot be read" in one()["jira"]["problem"] and not one()["jira"]["connected"]
    settings.secrets_keys = ""
    c.tenants.clear()
    assert ada.delete("/api/organisation/connections/jira").status_code == 200 and not one()["jira"]["connected"]


async def test_addresses_do_not_lead_into_the_network_of_the_server(settings):
    from app.cache import MemoryTTLCache
    from app.tools.factory import build_tool_registry
    s = settings.model_copy(update={"use_mock_integrations": False, "public_hosts_only": True, "jira_base_url": "https://127.0.0.1:8000", "jira_email": "a@b.c", "jira_api_token": "t",
                                    "ticket_tool_url": "https://10.0.0.1/x"})
    tools = build_tool_registry(s, MemoryTTLCache())
    h = await tools.health("jira")
    assert not h.ok and "private network" in h.detail
    r = await tools.call("ticket_tool.create", {"title": "t", "description": "d"}, allow_write=True)
    assert not r.ok and "private network" in r.error


def test_the_address_is_checked_when_it_is_saved(two):
    for address in ("https://127.0.0.1", "https://localhost", "https://169.254.169.254"):
        r = two.ada.put("/api/organisation/connections/jira", json={"address": address, "email": "a@b.cd", "token": "t"})
        assert r.status_code == 422 and "private network" in r.json()["detail"]


async def test_cache_and_models_are_apart(two):
    c = two.c
    with c.session_factory() as db:
        acme = tenancy.container_for_id(c, db, two.acme)
        c.cache.set("k", 1)
        assert acme.cache.get("k") is None
        acme.cache.set("k", 2)
        assert c.cache.get("k") == 1 and acme.runner.cache is acme.cache and acme.tools.cache is acme.cache
        # a new organisation gets the models of this server only
        assert [m.alias for m in acme.router.allowed_models(WorkspaceLLMPolicy(allow_online=True))] == ["local-good", "local-guesser"]
        with pytest.raises(RoutingError, match="not released"):
            acme.router.resolve("default", WorkspaceLLMPolicy(allow_online=True), "online-x")
    assert {m["alias"] for m in two.ada.get("/api/llm/models").json()["models"]} == {"local-good", "local-guesser"}
    assert two.root.patch(f"/api/platform/organisations/{two.acme}", json={"models": ["online-x"]}).json()["models"] == ["online-x"]
    assert {m["alias"] for m in two.ada.get("/api/llm/models").json()["models"]} == {"online-x"}
    assert two.root.patch(f"/api/platform/organisations/{two.acme}", json={"models": ["nope"]}).status_code == 422


# ------------------------------------------------------------------ the platform

def test_limits(two):
    root, ada = two.root, two.ada
    assert root.patch(f"/api/platform/organisations/{two.acme}", json={"limits": {"projects": 1, "people": 2, "tokens_month": 100}}).status_code == 200
    assert "may have 1 projects" in ada.post("/api/workspaces", json={**BODY, "name": "Second"}).json()["detail"].replace("project,", "projects,")
    assert ada.post("/api/accounts", json={"user": "cleo", "display_name": "C", "password": PW}).status_code == 409
    with two.c.session_factory() as db:
        acme = tenancy.container_for_id(two.c, db, two.acme)
        acme.router.before()
        row = dict(stage_no=13, prompt_id="p", prompt_version="1", model_alias="m", provider="x", input_tokens=60, output_tokens=40)
        db.add(LLMCall(tenant_id="default", **row))
        db.add(LLMCall(tenant_id=two.acme, cache_hit=True, **row))
        db.commit()
        acme.router.before()
        db.add(LLMCall(tenant_id=two.acme, run_id=two.theirs["latest_run_id"], **row))
        db.commit()
        with pytest.raises(RoutingError, match="100 tokens of this month"):
            acme.router.before()
        with pytest.raises(RoutingError, match="100 tokens"):
            asyncio.run(acme.router.complete(None, "default", WorkspaceLLMPolicy()))
    assert ada.get("/api/organisation").json()["used"] == {"projects": 1, "people": 2, "tokens_month": 100}
    # deleting the project does not give the tokens back
    assert ada.delete(f"/api/projects/{two.theirs['id']}").status_code == 200
    assert ada.get("/api/organisation").json()["used"]["tokens_month"] == 100


async def test_steps_wait_their_turn():
    running, most, order = {}, {}, []

    def work(org, n):
        async def go():
            running[org] = running.get(org, 0) + 1
            most[org], most["all"] = max(most.get(org, 0), running[org]), max(most.get("all", 0), sum(running.values()))
            order.append(org)
            await asyncio.sleep(0.01)
            running[org] -= 1
        return go
    jobs = JobManager(at_once=2)
    a, b = jobs.of("a", 1), jobs.of("b", None)
    for n in range(4):
        assert a.submit(f"a{n}", work("a", n))
    for n in range(4):
        assert b.submit(f"b{n}", work("b", n))
    assert a.is_running("a3") and not a.submit("a3", work("a", 9))
    assert await a.cancel("a3")                       # one that waits can be stopped
    while any(jobs.is_running(f"{o}{n}") for o in "ab" for n in range(4)):
        await asyncio.sleep(0.01)
    assert most == {"a": 1, "b": 2, "all": 2} and order.count("a") == 3 and order.count("b") == 4
    assert "a" in order[:3] and "b" in order[:3]      # nobody waits for all of the other's


def test_pause_and_delete(two):
    root, ada = two.root, two.ada
    url = f"/api/platform/organisations/{two.acme}"
    assert root.patch(url, json={"status": "paused"}).json()["status"] == "paused"
    r = ada.get("/api/workspaces")
    assert r.status_code == 403 and "paused" in r.json()["detail"]
    assert ada.get(f"/api/workspaces/{two.theirs['id']}").status_code == 403 and ada.get("/api/auth/me").json()["organisation"]["active"] is False
    from app.scheduler import due
    with two.c.session_factory() as db:
        db.get(Workspace, two.theirs["id"]).settings = {"monitor_interval_minutes": 1}
        db.commit()
    last = {}
    due(two.c, last, 0)
    assert two.theirs["id"] not in last
    assert root.patch(url, json={"status": "active"}).status_code == 200 and ada.get("/api/workspaces").status_code == 200
    assert root.patch("/api/platform/organisations/default", json={"status": "paused"}).status_code == 409 and root.delete("/api/platform/organisations/default").status_code == 409
    assert root.delete(url).status_code == 409                                    # it has a project
    ada.delete(f"/api/projects/{two.theirs['id']}")
    assert root.delete(url).status_code == 200
    assert ada.get("/api/workspaces").json() == [] and ada.get("/api/organisation").status_code == 403
    assert login(TestClient(two.app), "ada").get("/api/auth/me").json()["organisation"] is None


def test_creating_an_organisation_is_all_or_nothing(two):
    add = lambda **k: two.root.post("/api/platform/organisations", json=k)  # noqa: E731
    assert add(name="Beta").status_code == 422
    assert add(name="Beta", admin={"user": "owen", "password": PW}).status_code == 409       # taken: the existing account is meant without a password
    assert add(name="ACME ", admin={"user": "new", "password": PW}).status_code == 409
    assert [o["name"] for o in two.root.get("/api/platform").json()["organisations"]] == ["My organisation", "Acme"]
    r = add(name="Beta", admin={"user": "owen"})
    assert r.status_code == 201 and r.json()["admins"] == [{"user": "owen", "display_name": "Owen"}]


def test_without_sign_in_one_person_can_try_it(make_container):
    with TestClient(create_app(make_container())) as client:
        a = client.post("/api/workspaces", json=BODY).json()
        t = client.post("/api/platform/organisations", json={"name": "Acme"}).json()
        assert client.post("/api/auth/organisation", json={"id": t["id"]}).status_code == 200
        assert client.get("/api/workspaces").json() == [] and client.get("/api/auth/me").json()["organisation"]["name"] == "Acme"
        b = client.post("/api/workspaces", json=BODY).json()
        assert [w["id"] for w in client.get("/api/workspaces").json()] == [b["id"]]
        client.post("/api/auth/organisation", json={"id": "default"})
        assert [w["id"] for w in client.get("/api/workspaces").json()] == [a["id"]]


def test_what_was_there_goes_to_one_organisation(tmp_path):
    from alembic import command
    from sqlalchemy import create_engine
    from app.migrate import alembic_config, upgrade_to_head
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    upgrade_to_head(eng)
    cfg = alembic_config(eng)
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "0022")
    with eng.begin() as conn:
        for user, admin in (("boss", 1), ("ann", 0)):
            conn.execute(text("INSERT INTO accounts (user, display_name, password_hash, is_admin, active, created_at) VALUES (:u, :u, 'x', :a, 1, '2026-01-01')"), {"u": user, "a": admin})
    upgrade_to_head(eng)
    with eng.connect() as conn:
        assert conn.execute(text("SELECT tenant_id, user, is_admin FROM tenant_members ORDER BY user")).all() == [("default", "ann", 0), ("default", "boss", 1)]
        assert conn.execute(text("SELECT user FROM accounts WHERE is_platform_admin = 1")).scalars().all() == ["boss"]
        assert conn.execute(text("SELECT uses_server FROM tenants")).scalars().all() == [1]


def test_moving_to_another_database(two, tmp_path):
    from sqlalchemy import create_engine
    from app.copy_database import copy
    old = two.c.session_factory.kw["bind"]
    new = create_engine(os.environ["TEST_POSTGRES_COPY"]) if os.environ.get("TEST_POSTGRES_COPY") else create_engine(f"sqlite:///{tmp_path / 'new.db'}")
    done = copy(old, new)
    assert done["tenants"] == 2 and done["workspaces"] == 2 and done["document_versions"] > 3 and done["accounts"] == 4
    with old.connect() as a, new.connect() as b:
        for table, order in (("document_versions", "id"), ("tenant_members", "tenant_id"), ("llm_calls", "id")):
            q = text(f"SELECT count(*) FROM {table}")
            assert a.execute(q).scalar() == b.execute(q).scalar()
        assert a.execute(select(DocumentVersion.markdown, DocumentVersion.content, DocumentVersion.created_at).order_by(DocumentVersion.id)).all() == \
            b.execute(select(DocumentVersion.markdown, DocumentVersion.content, DocumentVersion.created_at).order_by(DocumentVersion.id)).all()
    with pytest.raises(ValueError, match="not empty"):
        copy(old, new)
