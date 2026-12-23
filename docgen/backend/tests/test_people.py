"""Signing in, roles, and the public documentation site."""
import json

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.api.auth import create
from app.domain.public_site import clean
from app.main import create_app
from tests.test_again import library, settle, to_review

PW = "correct horse"


@pytest.fixture
def team(make_container, settings):
    """A finished run made in local mode, then the same database with sign-in: root (administrator), lena (lead), ravi (reader), zoe (no project)."""
    with TestClient(create_app(make_container())) as client:
        run_id, ws = to_review(client)
        client.put(f"/api/projects/{ws}/site/versions", json={"mode": "latest"})
        docs = {d["code"]: d for d in library(client, ws)}
        for code in ("A", "I"):
            client.post(f"/api/runs/{run_id}/documents/{docs[code]['id']}/review", json={"decision": "approve", "accept_problems": True})
    settings.auth_mode = "password"
    auth._failed.clear()
    c = make_container()
    with c.session_factory() as db:
        for user, admin in (("root", True), ("lena", False), ("ravi", False), ("zoe", False)):
            create(db, user, user.title(), PW, admin, "test")
    app = create_app(c)
    with TestClient(app) as root:
        login(root, "root")
        for user, role in (("lena", "documentation_lead"), ("ravi", "read_only")):
            assert root.put(f"/api/workspaces/{ws}/members", json={"user": user, "display_name": "x", "roles": [role]}).status_code == 200
        yield app, root, run_id, ws, docs


def login(client, user, password=PW):
    r = client.post("/api/auth/login", json={"user": user, "password": password})
    assert r.status_code == 200, r.text
    return client


def test_nothing_is_readable_without_signing_in(team):
    app, root, run_id, ws, docs = team
    anon = TestClient(app)
    for route in app.routes:
        if not getattr(route, "methods", None):
            continue
        path = route.path
        for k, v in {"{workspace_id}": ws, "{ws_id}": ws, "{run_id}": run_id, "{vid}": docs["A"]["id"]}.items():
            path = path.replace(k, v)
        method = sorted(route.methods - {"HEAD"})[0]
        r = anon.request(method, path.replace("{", "").replace("}", ""), headers={"X-User": "root"})      # the header of local mode means nothing here
        if route.path in auth.OPEN:
            assert r.status_code != 401
        elif route.path in auth.SIGNED:          # GitHub's webhook: no sign-in, but refused without its signature (404 while no secret is set)
            assert r.status_code in (401, 404), (method, route.path, r.status_code)
        else:
            assert r.status_code == 401, (method, route.path, r.status_code)
    assert anon.get("/openapi.json").status_code == 404
    assert anon.get("/api/auth/me").json()["user"] is None


def test_roles_decide_what_can_be_opened(team):
    app, root, run_id, ws, docs = team
    ravi, lena, zoe = (login(TestClient(app), u) for u in ("ravi", "lena", "zoe"))
    # a reader: the docs site, approved only
    site = ravi.get(f"/api/projects/{ws}/site").json()
    assert {d["code"] for d in site["features"][0]["documents"]} == {"A", "I"}
    a, draft = docs["A"], docs["F"]
    assert ravi.get(f"/api/runs/{run_id}/documents/{a['id']}").json()["history"] == []
    assert ravi.get(f"/api/runs/{run_id}/documents/{draft['id']}").status_code == 404
    assert ravi.get(f"/api/runs/{run_id}/documents/{draft['id']}/download").status_code == 404
    assert [w["id"] for w in ravi.get("/api/workspaces").json()] == [ws]
    for url in (f"/api/runs/{run_id}", f"/api/runs/{run_id}/sources", f"/api/projects/{ws}/settings", f"/api/workspaces/{ws}/members", "/api/library/documents",
                f"/api/library/documents?workspace_id={ws}", "/api/accounts", "/api/llm/models"):
        assert ravi.get(url).status_code == 403, url
    assert ravi.post("/api/library/documents/zip", json={"ids": [draft["id"]]}).status_code == 403
    # a lead works, but does not manage people
    assert lena.get(f"/api/runs/{run_id}").status_code == 200 and lena.get("/api/library/documents").json()["documents"]
    assert lena.put(f"/api/workspaces/{ws}/members", json={"user": "zoe", "display_name": "z", "roles": ["admin"]}).status_code == 403
    assert lena.delete(f"/api/projects/{ws}").status_code == 403 and lena.get("/api/accounts").status_code == 403
    # nobody from outside sees that the project exists
    assert zoe.get("/api/workspaces").json() == [] and zoe.get("/api/projects/overview").json()["projects"] == {}
    assert zoe.get(f"/api/projects/{ws}/site").status_code == 404 and zoe.get(f"/api/runs/{run_id}").status_code == 404
    assert zoe.get("/api/auth/me").json()["roles"] == {} and ravi.get("/api/auth/me").json()["roles"] == {ws: ["read_only"]}


def test_accounts(team):
    app, root, _, ws, _ = team
    lena = login(TestClient(app), "lena")
    assert root.post("/api/accounts", json={"user": "Max", "display_name": "Max", "password": "short"}).status_code == 422
    assert root.post("/api/accounts", json={"user": "Max", "display_name": "Max", "password": PW}).json()["user"] == "max"
    assert "password" not in json.dumps(root.get("/api/accounts").json())
    assert root.put(f"/api/workspaces/{ws}/members", json={"user": "nobody", "display_name": "n", "roles": ["admin"]}).status_code == 422
    assert root.patch("/api/accounts/root", json={"is_admin": False}).status_code == 409       # the last one
    assert root.patch("/api/accounts/lena", json={"active": False}).status_code == 200
    assert lena.get("/api/workspaces").status_code == 401                                       # signed out at once
    max_ = login(TestClient(app), "max")
    other = login(TestClient(app), "max")
    assert max_.post("/api/auth/password", json={"old": "wrong", "new": "another password"}).status_code == 422
    assert max_.post("/api/auth/password", json={"old": PW, "new": "another password"}).status_code == 200
    assert max_.get("/api/workspaces").status_code == 200 and other.get("/api/workspaces").status_code == 401
    assert root.post("/api/workspaces/x/nothing", headers={"Origin": "https://evil.example"}).status_code in (403, 404)
    assert root.post("/api/auth/logout", headers={"Origin": "https://evil.example"}).status_code == 403
    for _ in range(5):
        assert TestClient(app).post("/api/auth/login", json={"user": "max", "password": "x"}).status_code == 401
    assert TestClient(app).post("/api/auth/login", json={"user": "max", "password": "another password"}).status_code == 429
    root.post("/api/auth/logout")
    assert root.get("/api/workspaces").status_code == 401


def test_a_project_keeps_an_administrator(make_container):
    from tests.test_stage1_api import BODY
    with TestClient(create_app(make_container())) as client:
        ws = client.post("/api/workspaces", json=BODY).json()["id"]
        url = f"/api/workspaces/{ws}/members"
        assert client.put(url, json={"user": "local-user", "display_name": "Me", "roles": ["product_reviewer"]}).status_code == 409
        assert client.put(url, json={"user": "asha", "display_name": "Asha", "roles": ["admin"]}).status_code == 200
        assert client.delete(f"{url}/local-user").status_code == 200
        assert client.delete(f"{url}/asha", headers={"X-User": "asha"}).status_code == 409


# ------------------------------------------------------------------ public site

def test_only_released_approved_documents_become_public(make_container, settings, tmp_path):
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "docs.html").write_text("<title>docs</title>")
    (web / "assets" / "a.js").write_text("1")
    settings.public_frontend_dir = str(tmp_path / "not-built")
    with TestClient(create_app(make_container())) as client:
        run_id, ws = to_review(client)
        docs = {d["code"]: d for d in library(client, ws)}
        url = f"/api/projects/{ws}/public-site"
        assert client.post(f"/api/projects/{ws}/site/show", json={"ids": [d["id"] for d in docs.values()]}).json()["shown"] == len(docs)
        for code in ("A", "C"):
            client.post(f"/api/runs/{run_id}/documents/{docs[code]['id']}/review", json={"decision": "approve", "accept_problems": True})
        st = client.get(url).json()
        assert st["on"] is False and st["published_at"] is None and "key_links" not in [t["key"] for t in st["types"]]
        assert "No documents have been released yet" in client.get("/public/").text
        assert client.put(url, json={"on": True, "documents": ["overview", "user_manual"]}).status_code == 409     # the reading part is not built
        assert client.get(url).json()["on"] is False
        settings.public_frontend_dir = str(web)
        assert client.put(url, json={"on": True, "documents": ["overview"]}, headers={"X-User": "bob"}).status_code == 403
        st = client.put(url, json={"on": True, "documents": ["overview", "user_manual", "key_links"], "address": "docs-a"}).json()
        assert [p["title"] for p in st["pages"]] == ["Overview summary"] and st["published_at"] and not st["changed"]   # the manual is a draft
        assert st["url"] == "/public/docs-a/" and "url=docs-a/" in client.get("/public/").text      # the only project
        assert "docs" in client.get("/public/docs-a/").text and client.get("/public/docs-a/assets/a.js").status_code == 200
        site = client.get("/public/docs-a/data/site.json").json()
        assert [d["key"] for f in site["features"] for d in f["documents"]] == ["overview"] and site["features"][0]["jira_key"] is None
        everything = "".join(p.read_text() for p in (tmp_path / "public" / "current" / "data").rglob("*.json"))
        assert docs["C"]["id"] not in everything and docs["I"]["id"] not in everything and run_id not in everything
        assert "[^1]" not in everything and "Generated from approved" not in everything
        assert client.get(f"/public/docs-a/data/docs/{docs['A']['id']}.json").json()["markdown"].startswith("# ")
        # a second project: its own address, and neither site nor the page above them names the other
        from tests.test_stage1_api import BODY
        two = client.post("/api/workspaces", json={**BODY, "name": "Second"}).json()["id"]
        url2 = f"/api/projects/{two}/public-site"
        assert client.get(url2).json()["address"] == "second"
        assert client.put(url2, json={"on": True, "documents": ["overview"], "address": "docs-a"}).status_code == 409
        assert client.put(url2, json={"on": True, "documents": ["overview"], "address": "../x"}).status_code == 422
        assert client.put(url2, json={"on": True, "documents": ["overview"]}).json()["url"] == "/public/second/"
        front = client.get("/public/").text
        assert "second" not in front and "docs-a" not in front and "own address" in front
        assert "Second" not in client.get("/public/docs-a/data/site.json").text and client.get("/public/second/data/site.json").json()["features"] == []
        # another address: the old one leads to it, the other project stays
        assert client.put(url2, json={"on": True, "documents": ["overview"], "address": "two"}).json()["url"] == "/public/two/"
        assert 'data-to="../two/"' in client.get("/public/second/").text and "location.hash" in client.get("/public/second/go.js").text
        assert client.get("/public/second/data/site.json").status_code == 404 and client.get("/public/docs-a/data/site.json").json() == site
        assert client.delete(f"/api/projects/{two}").status_code == 200 and client.get("/public/two/").status_code == 404
        assert client.get("/public/second/").status_code == 404
        # an edit or a new version is not public before somebody updates the site
        client.post(f"/api/runs/{run_id}/documents/{docs['I']['id']}/review", json={"decision": "approve", "accept_problems": True})
        assert client.get(url).json()["changed"] is True
        assert "user_manual" not in client.get("/public/docs-a/data/site.json").text
        assert client.get(f"{url}/site.zip").content[:2] == b"PK"
        client.put(url, json={"on": False, "documents": ["overview"]})
        assert client.get("/public/docs-a/data/site.json").status_code == 404 and "No documents" in client.get("/public/").text


def test_versions_shown_in_the_docs_site(team):
    """Project, feature and document level; a reader never gets a draft, and cannot open a version that is not shown."""
    app, root, run_id, ws, docs = team
    ravi, lena = (login(TestClient(app), u) for u in ("ravi", "lena"))
    url, a, f = f"/api/projects/{ws}/site/versions", docs["A"], docs["F"]
    shown = lambda c, code: next((d["id"] for x in c.get(f"/api/projects/{ws}/site").json()["features"] for d in x["documents"] if d["code"] == code), None)  # noqa: E731
    st = lena.get(url).json()
    assert st["mode"] == "latest" and st["may_change"] and ravi.get(url).status_code == 403
    mid = st["features"][0]["id"]
    assert shown(lena, "F") == f["id"] and shown(ravi, "F") is None and shown(ravi, "A") == a["id"]
    # the project: approved only, also for the team
    lena.put(url, json={"mode": "approved"})
    assert shown(lena, "F") is None and shown(lena, "A") == a["id"]
    # a feature with its own rule
    lena.put(f"{url}/{mid}", json={"mode": "latest"})
    assert shown(lena, "F") == f["id"]
    # a newer version of the overview, which is a draft
    new = lena.put(f"/api/runs/{run_id}/documents/{a['id']}/markdown", json={"markdown": "# New\n\nText.", "comment": ""})
    assert new.status_code == 200, new.text
    new = next(d for d in lena.get(url).json()["features"][0]["documents"] if d["key"] == "overview")["versions"][0]
    assert new["version"] == 2 and shown(lena, "A") == new["id"] and shown(ravi, "A") == a["id"]
    lena.put(f"{url}/{mid}", json={"mode": "latest", "documents": {"overview": a["id"]}})
    assert shown(lena, "A") == a["id"]
    # a fixed draft is not shown to readers; the newest approved version is
    st = lena.put(f"{url}/{mid}", json={"mode": None, "documents": {"overview": new["id"]}}).json()
    d = next(d for d in st["features"][0]["documents"] if d["key"] == "overview")
    assert (d["team"]["version"], d["readers"]["version"]) == (2, 1) and shown(ravi, "A") == a["id"]
    # hidden: not listed, not found, not readable by its address; another document can still be shown
    page = f"/api/runs/{run_id}/documents/{a['id']}"
    assert ravi.get(page).status_code == 200
    lena.put(f"{url}/{mid}", json={"mode": None, "documents": {"overview": "hidden"}})
    assert shown(ravi, "A") is None and shown(lena, "A") is None and ravi.get(page).status_code == 404 and lena.get(page).status_code == 200
    lena.put(f"{url}/{mid}", json={"mode": "hidden", "documents": {"overview": a["id"]}})
    assert shown(ravi, "A") == a["id"] and shown(ravi, "I") is None
    assert lena.put(f"{url}/{mid}", json={"documents": {"overview": f["id"]}}).status_code == 422
    assert lena.put(f"{url}/nothing", json={}).status_code == 404 and lena.put(url, json={"mode": "x"}).status_code == 422


def test_only_a_choice_changes_the_docs_site(team):
    """The normal rule: writing and approving newer versions changes nothing, neither for the team nor for readers."""
    app, root, run_id, ws, docs = team
    ravi, lena = (login(TestClient(app), u) for u in ("ravi", "lena"))
    url, a = f"/api/projects/{ws}/site/versions", docs["A"]
    version = lambda c: next((d["version"] for x in c.get(f"/api/projects/{ws}/site").json()["features"] for d in x["documents"] if d["code"] == "A"), None)  # noqa: E731
    listed = lambda: {d["version"]: d["on_site"] for d in library(lena, ws) if d["code"] == "A"}  # noqa: E731
    write = lambda text: lena.put(f"/api/runs/{run_id}/documents/{newest()}/markdown", json={"markdown": text, "comment": ""})  # noqa: E731
    newest = lambda: next(d["id"] for d in library(lena, ws) if d["code"] == "A" and d["latest"])  # noqa: E731
    # going over to the normal rule keeps what is shown
    drafts = version(lena), len(lena.get(f"/api/projects/{ws}/site").json()["features"][0]["documents"])
    assert lena.put(url, json={"mode": "chosen"}).json()["mode"] == "chosen"
    assert (version(lena), len(lena.get(f"/api/projects/{ws}/site").json()["features"][0]["documents"])) == drafts and version(ravi) == 1
    assert write("# Two\n\nText.").status_code == 200
    assert version(lena) == version(ravi) == 1 and listed() == {2: False, 1: True} and lena.get(f"/api/projects/{ws}/site").json()["waiting"] == 1
    two = newest()
    lena.post(f"/api/runs/{run_id}/documents/{two}/review", json={"decision": "approve", "accept_problems": True})
    assert version(lena) == version(ravi) == 1
    assert ravi.post(f"/api/projects/{ws}/site/show", json={"ids": [two]}).status_code == 403
    assert lena.post(f"/api/projects/{ws}/site/show", json={"ids": [two]}).json() == {"shown": 1}
    assert version(lena) == version(ravi) == 2
    # a draft is chosen: readers keep what they had until it is approved
    write("# Three\n\nText.")
    three = newest()
    lena.post(f"/api/projects/{ws}/site/show", json={"ids": [three, two, a["id"]]})
    assert (version(lena), version(ravi)) == (3, 2)
    lena.post(f"/api/runs/{run_id}/documents/{three}/review", json={"decision": "approve", "accept_problems": True})
    assert version(ravi) == 3
    # back to an older one
    lena.post(f"/api/projects/{ws}/site/show", json={"ids": [a["id"]]})
    assert version(lena) == version(ravi) == 1


def test_public_text():
    md = """# AI Tutor: Overview

_Generated from approved source baseline 1. Every statement links to its evidence below._

## Purpose

Guides learners.[^1][^2] See [the manual](user_manual.md), [the SRS](srs.md#x), [KB-1](https://x.atlassian.net/browse/KB-1) and [WHO](https://who.int).
Raw https://x.atlassian.net/wiki/1 here.
![Flow](diagrams/f.svg)

## Releases and status

| | |
|---|---|
| Jira issue | KB-1 |

## Roles

_Not stated in the approved sources._

## Open questions

- Who?

[^1]: Requirement R-1
[^2]: KB-1
"""
    content = {"provenance": "x", "sections": [{"key": "facts", "title": "Releases and status", "llm": False}]}
    out = clean(md, content, "features/ai/overview.md", {"features/ai/user_manual.md"}, {"x.atlassian.net"})
    assert out == """# AI Tutor: Overview

## Purpose

Guides learners. See [the manual](user_manual.md), the SRS, KB-1 and [WHO](https://who.int).
Raw (internal link) here.
![Flow](diagrams/f.svg)
"""


def test_gap_results_of_the_playwright_document_stay_in_the_team():
    from app.domain import docbuild, ui_check
    content = {"sections": [{"key": "ui-home", "title": "Home", "llm": False, "blocks": [docbuild.para("The start page.")]}, ui_check.gap_section([], None)]}
    md = docbuild.render("AI Tutor", content)
    assert "## GAP analysis" in md
    out = clean(md, content, "features/ai/manual.md", set(), set())
    assert "The start page." in out and "GAP" not in out


def test_first_administrator_from_the_command_line(tmp_path):
    import os, subprocess, sys
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path}/new.db", "AUTH_MODE": "password"}
    run = lambda pw: subprocess.run([sys.executable, "-m", "app.create_admin", "Asha"], input=pw + "\n", text=True, capture_output=True, env=env)  # noqa: E731
    assert run("short").returncode == 1
    ok = run("a-long-password")
    assert ok.returncode == 0 and "Created the administrator 'asha'." in ok.stdout
    again = run("a-long-password")
    assert again.returncode == 1 and "taken" in again.stderr and "Traceback" not in again.stderr


def test_gap_results_stay_out_of_the_public_sdd():
    from app.domain import docbuild
    from app.domain.public_site import clean
    from app.pipeline.gap_sdd import NOTE
    ev = type("E", (), {"requirements": [{"req_id": "R1", "statement": "Notify learners"}], "items": {}})()
    g = {"requirement": "REQ:R1", "classification": "not_found", "method": "model", "override": None, "citations": ["REQ:R1"], "dismissed": {"why": "false_positive", "reason": "internal words"}}
    md = docbuild.render("SDD", {"sections": [{"key": "traceability", "title": "Requirement traceability", "blocks": docbuild.h_traceability(ev, [g], f"{NOTE} org/repo (commit abc).")}]})
    assert "internal words" in md and "| Implementation |" in md
    out = clean(md, {"sections": []}, "a.md", set(), set())
    assert "Notify learners" in out and not any(x in out for x in ("internal words", "Implementation", "Code evidence", "org/repo")), out
