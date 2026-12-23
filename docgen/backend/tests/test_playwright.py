"""Playwright MCP: optional, beside the steps. The tests with a browser use a small portal on this computer and are left out where
Playwright MCP is not installed."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from app.config import settings as env
from app.domain import catalog, ui_check
from app.domain.portals import FeatureConfig, Portal, Step
from app.main import create_app
from app.models import DocumentVersion, Feature, StageRun
from app.tools.playwright_mcp import why_not
from tests.flow import start
from tests.test_gap_check import sdd, wait, with_documents

browser = pytest.mark.skipif(why_not(env) is not None, reason=str(why_not(env)))

TREE = '''- generic [ref=e2]:
  - heading "Event Hub" [level=1] [ref=e3]
  - link "Yoga \\"Day\\"" [ref=e4] [cursor=pointer]:
    - /url: /app/events/1
  - link "Log out" [ref=e5]:
    - /url: /app/events/logout
  - link "Elsewhere" [ref=e6]:
    - /url: https://example.org/events
  - textbox "Search events" [ref=e7]: asha@example.com
  - button "Register" [ref=e8]
  - button "Closed" [disabled] [ref=e9]
  - paragraph [ref=e10]: Write to asha.k@example.com or +91 98765 43210 | <b>now</b>
'''


def portal(url="https://portal.example.org/", roles=({"name": "Learner"},)):
    return Portal(id="web", name="Portal", url=url, roles=list(roles))


# ---------------------------------------------------------------- rules

def test_reading_a_page_keeps_names_and_hides_people():
    p = ui_check.read(TREE)
    assert p["headings"] == ["Event Hub"] and p["buttons"] == ["Register"]
    assert p["fields"] == [{"name": "Search events", "kind": "text field"}]          # what is typed in it is not kept
    text = json.dumps(p, ensure_ascii=False)
    assert "asha" not in text and "98765" not in text and "<b>" not in text and "|" not in p["text"][0]


def test_only_links_about_the_feature_on_the_same_site_are_followed():
    p = ui_check.read(TREE)
    at = "https://portal.example.org/app"
    assert ui_check.follow(p, at, portal(), ["event"], []) == ["https://portal.example.org/app/events/1"]      # not log out, not the other site
    assert ui_check.follow(p, at, portal(), ["zebra"], []) == []
    assert ui_check.follow(p, at, portal(), ["zebra"], ["https://portal.example.org/app/events"]) == ["https://portal.example.org/app/events/1"]


def test_settings_are_checked():
    assert not FeatureConfig().enabled
    for bad in ("ftp://x.org", "https://me:pw@x.org", "x.org", "https://x.org/a b"):
        with pytest.raises(ValueError):
            portal(bad)
    with pytest.raises(ValueError):
        FeatureConfig(paths=["javascript:alert(1)"])
    with pytest.raises(ValueError):
        Portal(id="web", name="P", url="https://x.org", roles=[{"name": "A", "sign_in": "../../etc/passwd"}])
    with pytest.raises(ValueError):
        ui_check.address(portal(), "https://example.org/x")


def test_a_step_finds_what_it_names():
    p = ui_check.read(TREE)
    assert ui_check.find(p, Step(do="click", on="Register"))["ref"] == "e8"
    assert ui_check.find(p, Step(do="type", on="search"))["ref"] == "e7"
    assert ui_check.find(p, Step(do="click", on="Search events")) is None


def test_on_screen_is_about_words_and_says_nothing_about_speed():
    page = {**ui_check.read(TREE), "ok": True, "title": "Events", "path": "/app/events", "role": "Learner", "portal": "Portal"}
    reqs = [{"req_id": "R1", "type": "functional", "statement": "A learner can register and search"}, {"req_id": "R2", "type": "functional", "statement": "Print certificates in Hindi"},
            {"req_id": "R3", "type": "non_functional", "statement": "Search answers fast"}]
    r = ui_check.on_screen(reqs, [page], set())
    assert r["R1"]["seen"] and r["R1"]["path"] == "/app/events" and not r["R2"]["seen"] and "R3" not in r
    assert not ui_check.on_screen(reqs, [{**page, "ok": False}], set())["R1"]["seen"]
    assert "not opened" in ui_check.gap_note({"used": False}) and "does not prove" in ui_check.gap_note({"used": True, "at": "2026-12-17", "screens": 2})


def test_calls_are_compared_with_the_code():
    assert ui_check._matches("/apis/proxies/v8/events/1", "/events/{param}") and not ui_check._matches("/events", "/users")


def test_the_manual_is_not_a_document_a_step_can_write():
    c = catalog.BUILTIN
    assert catalog.MANUAL_UI not in c.codes and catalog.MANUAL_UI not in c.standard()
    assert c.shown.index(catalog.MANUAL_UI) == c.shown.index("I") + 1 and c.title(catalog.MANUAL_UI) == "User Manual/Gap Analysis with Playwright"


# ---------------------------------------------------------------- with a browser

PAGES = {
    "/app/events": """<title>Events</title><h1>Event Hub</h1><label>Search events <input></label><button onclick="document.title='Pressed';fetch('/pressed')">Register</button>
        <p>Learners receive a notification within minutes when an event starts.</p><a href="/app/events/1">Yoga Day</a> <a href="/app/events/logout">Log out</a>
        <a href="/app/other">Other</a><script>fetch('/api/v1/events'); fetch('/api/missing')</script>""",
    "/app/events/1": "<title>Yoga Day</title><h1>Yoga Day</h1><button>Join live session</button>",
    "/app/events/logout": "<h1>Bye</h1>", "/app/other": "<h1>Other</h1>",
    "/private": "<script>location='/login'</script>", "/login": "<h1>Sign in</h1><label>Password <input type=password></label>"}


@pytest.fixture
def site():
    hits = []

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            body = PAGES.get(self.path)
            ok = body is not None or self.path == "/api/v1/events"
            self.send_response(200 if ok else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write((f"<!doctype html><body>{body}" if body else "{}").encode())

        def log_message(self, *a): ...
    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}/", hits
    s.shutdown()


def opened(client, run_id, fid, *states):
    for _ in range(600):
        f = client.get(f"/api/runs/{run_id}/playwright/progress").json()["features"].get(fid, {})
        if f.get("status") in states:
            return f
        time.sleep(0.1)
    raise AssertionError(f)


@browser
def test_screens_manual_and_gap(make_container, site, tmp_path):
    url, hits = site
    c = make_container()
    c.settings.playwright_sign_ins = str(tmp_path)
    with TestClient(create_app(c)) as client:
        run_id, ws, repos, hub = with_documents(client, c)
        fid, base = hub["feature_id"], f"/api/runs/{run_id}/playwright"
        steps = lambda: [(s["stage_no"], s["status"]) for s in client.get(f"/api/runs/{run_id}").json()["stages"]]  # noqa: E731
        docs = lambda: {d["code"]: d for d in client.get(f"/api/runs/{run_id}/documents").json()["documents"] if d["feature_id"] == fid}  # noqa: E731
        before, calls, old = steps(), len(c.router.providers["fake_local"].calls), docs()

        # off until somebody turns it on
        f = next(x for x in client.get(base).json()["features"] if x["feature_id"] == fid)
        assert not f["config"]["enabled"] and "no portal" in f["blocked"] and f["user_manual"]["version"] == 1
        assert client.post(f"{base}/{fid}/explore", json={}).status_code == 422
        own = client.get(f"/api/projects/{ws}/settings").json()["own"]
        own["portals"] = [{"id": "web", "name": "Portal", "url": url, "roles": [{"name": "Visitor"}, {"name": "Admin", "sign_in": "admin"}]}]
        assert client.put(f"/api/projects/{ws}/settings", json=own).status_code == 200
        cfg = {"enabled": True, "where": [{"portal": "web", "roles": ["Admin"]}], "paths": ["/app/events"], "networkCapture": True}
        assert "Nobody has signed in yet as Admin" in client.put(f"{base}/{fid}/config", json=cfg).json()["blocked"]
        cfg["where"][0]["roles"] = ["Visitor"]
        assert client.put(f"{base}/{fid}/config", json=cfg).json()["blocked"] is None

        # an address inside the own network needs the permission of the server
        client.post(f"{base}/{fid}/explore", json={})
        assert "PLAYWRIGHT_PRIVATE_HOSTS" in opened(client, run_id, fid, "failed")["error"] and not hits
        c.settings.playwright_private_hosts = "127.0.0.1"

        assert client.post(f"{base}/{fid}/explore", json={"manual": True}).status_code == 202
        assert opened(client, run_id, fid, "done", "failed")["error"] is None
        r = client.get(f"{base}/{fid}").json()
        assert [p["path"] for p in r["pages"]] == ["/app/events", "/app/events/1"]
        assert "/pressed" not in hits and "/app/events/logout" not in hits and "/app/other" not in hits      # it looks, it does not press
        assert any("request(s) of the page failed" in x for x in r["pages"][0]["problems"])
        assert {"/api/v1/events", "/api/missing"} <= {x["path"] for x in r["check"]["calls"]}

        # the manual is a new document; nothing else moved and no model was asked
        now = docs()
        v = now.pop("IP")
        assert now == old and steps() == before and len(c.router.providers["fake_local"].calls) == calls
        assert v["doc_title"] == "User Manual/Gap Analysis with Playwright" and v["status"] == "draft" and not [i for i in v["issues"] if i["severity"] == "error"], v["issues"]
        md = client.get(f"/api/runs/{run_id}/documents/{v['id']}").json()["markdown"]
        assert "No GAP analysis with Playwright was finished" in md and "## Screen: Event Hub" in md and "## Screen: Yoga Day" in md and "](diagrams/screen-" in md and "How to" in md
        name = md.split("](diagrams/")[1].split(")")[0]
        assert "data:image/jpeg" in client.get(f"/api/runs/{run_id}/diagrams/{name}").text
        assert "data:image/svg+xml;base64," in client.get(f"/api/runs/{run_id}/documents/{v['id']}/download").text
        assert client.post(f"/api/runs/{run_id}/documents/{v['id']}/review", json={"decision": "approve"}).json()["status"] == "approved"
        client.put(f"/api/projects/{ws}/site/versions", json={"mode": "latest"})
        page = next(x for x in client.get(f"/api/projects/{ws}/site", params={"approved": True}).json()["features"] if "Event Hub" in x["name"])
        assert [d["code"] for d in page["documents"]][-4:].count("IP") == 1
        assert client.post(f"{base}/{fid}/manual").json()["manual"]["version"] == v["version"] + 1

        # GAP analysis without and with it
        gap, one = f"/api/runs/{run_id}/gap", [{"id": repos["event-service"], "branch": "develop"}]
        n = len(hits)
        client.post(f"{gap}/{fid}", json={"repositories": one, "limit": 0, "playwright": False})
        wait(client, run_id, fid, "done")
        g = next(x for x in client.get(gap).json()["features"] if x["feature_id"] == fid)
        assert g["playwright"]["used"] is False and g["playwright_blocked"] is None and len(hits) == n
        assert "without Playwright" in client.get(f"{gap}/{fid}/report.md").text
        plain = [(i["requirement"], i["classification"]) for i in client.get(f"{gap}/{fid}").json()["items"]]
        client.post(f"{gap}/{fid}", json={"repositories": one, "limit": 0, "playwright": True})
        for _ in range(600):
            if client.get(f"{gap}/progress").json()["features"][fid]["status"] != "running":
                break
            time.sleep(0.1)
        g = next(x for x in client.get(gap).json()["features"] if x["feature_id"] == fid)
        assert g["playwright"]["used"] and g["playwright"]["screens"] == 2 and not g["playwright"]["error"], g["playwright"]
        items = client.get(f"{gap}/{fid}").json()["items"]
        assert [(i["requirement"], i["classification"]) for i in items] == plain          # the result from the code is the same
        assert any(i["screen"] for i in items)
        assert "What the running portal shows" in client.get(f"{gap}/{fid}/report.md").text
        new = client.post(f"{base}/{fid}/manual").json()["manual"]
        md = client.get(f"/api/runs/{run_id}/documents/{new['id']}").json()["markdown"]
        part = md.split("## GAP analysis")[1]
        assert "| Requirement | Statement | In the code | On the portal |" in part and "opened with Playwright on" in part, part
        assert ("Its words are on a screen: " in part) == any(i["screen"]["seen"] for i in items if i["screen"]) and "Not on the opened screens" in part, part
        assert sdd(client, run_id, fid)

        # writing documents again leaves this one alone
        with c.session_factory() as db:
            assert "IP" not in db.get(Feature, fid).documents
            assert db.query(DocumentVersion).filter_by(run_id=run_id, code="IP", is_latest=True).count() == 1
            db.query(StageRun).filter(StageRun.run_id == run_id, StageRun.stage_no > 13).update({"status": "ready"})
            db.commit()
        st = start(client, run_id, 14)
        assert st["status"] == "completed", st


@browser
def test_a_page_behind_a_sign_in_and_steps(make_container, site):
    url, hits = site
    c = make_container()
    c.settings.playwright_private_hosts = "127.0.0.1"
    with TestClient(create_app(c)) as client:
        run_id, ws, _, hub = with_documents(client, c)
        fid, base = hub["feature_id"], f"/api/runs/{run_id}/playwright"
        own = client.get(f"/api/projects/{ws}/settings").json()["own"]
        own["portals"] = [{"id": "web", "name": "Portal", "url": url, "roles": [{"name": "Visitor"}]}]
        client.put(f"/api/projects/{ws}/settings", json=own)
        client.put(f"{base}/{fid}/config", json={"enabled": True, "paths": ["/private"]})
        client.post(f"{base}/{fid}/explore", json={"manual": True})
        assert "asks Visitor to sign in" in opened(client, run_id, fid, "failed")["error"]
        assert client.get(base).json()["features"][0]["manual"] is None
        # steps press what a person named, and end where something is missing
        client.put(f"{base}/{fid}/config", json={"enabled": True, "paths": ["/app/events"], "max_pages": 1,
                                                 "steps": [{"do": "type", "on": "Search events", "value": "yoga"}, {"do": "click", "on": "Register"}, {"do": "click", "on": "Nowhere"}]})
        client.post(f"{base}/{fid}/explore", json={"manual": True})
        assert opened(client, run_id, fid, "done", "failed")["error"] is None
        pages = client.get(f"{base}/{fid}").json()["pages"]
        assert "/pressed" in hits and [bool(p["step"]) for p in pages] == [True, True, True, False] and not pages[2]["ok"]
        d = next(d for d in client.get(f"/api/runs/{run_id}/documents").json()["documents"] if d["code"] == "IP")
        md = client.get(f"/api/runs/{run_id}/documents/{d['id']}").json()["markdown"]
        assert "## Step by step, with pictures" in md and "2. Choose “Register”." in md and "Nowhere" not in md
        client.put(f"/api/workspaces/{ws}/members", json={"user": "ravi", "display_name": "Ravi", "roles": ["read_only"]})
        assert client.post(f"{base}/{fid}/explore", json={}, headers={"X-User": "ravi"}).status_code == 403


# ---------------------------------------------------------------- signing in from the app

def test_visitors_may_be_sent_to_the_address_above():
    p = portal("https://portal.dev.example.org/")
    empty = ui_check.read("")
    assert not ui_check.sign_in_asked("https://dev.example.org/#/", p, empty, False)
    assert ui_check.sign_in_asked("https://accounts.example.org/", p, empty, False) and ui_check.sign_in_asked("https://evil-dev.example.org/", p, empty, False)
    assert ui_check.sign_in_asked("https://portal.dev.example.org/auth/realms/x/protocol", p, empty, False)


@pytest.fixture
def members():
    """A portal with a sign-in that has a tick box a person must use, and a page only for members."""
    got = []

    class H(BaseHTTPRequestHandler):
        def out(self, body, code=200, **headers):
            self.send_response(code)
            for k, v in {"Content-Type": "text/html; charset=utf-8", **headers}.items():
                self.send_header(k.replace("_", "-"), v)
            self.end_headers()
            self.wfile.write(f"<!doctype html><body style='margin:0'>{body}".encode())

        def do_GET(self):
            inside = "session=ok" in (self.headers.get("Cookie") or "")
            if self.path == "/":
                self.out("<h1>Hello</h1>" if inside else "<h1>Welcome</h1><a href='/login'>Log in</a>")
            elif self.path == "/login":
                self.out("""<form method=post><input name=user style='display:block'><input name=pw type=password style='display:block'>
                    <div id=robot onclick="b.disabled=false" style='position:absolute;left:300px;top:300px;width:100px;height:40px;background:#ccc'>robot</div>
                    <button id=b disabled style='position:absolute;left:300px;top:400px;width:100px;height:40px'>Login</button></form>""")
            elif inside:
                self.out("<h1>My courses</h1><button>Continue</button>")
            else:
                self.out("", 302, Location="/login")

        def do_POST(self):
            got.append(self.rfile.read(int(self.headers["Content-Length"])).decode())
            self.out("", 302, Location="/", Set_Cookie="session=ok; HttpOnly")

        def log_message(self, *a): ...
    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}/", got
    s.shutdown()


@browser
def test_signing_in_from_the_app(make_container, members, tmp_path, caplog):
    url, got = members
    c = make_container()
    c.settings.playwright_sign_ins, c.settings.playwright_private_hosts = str(tmp_path / "s"), "127.0.0.1"
    with TestClient(create_app(c)) as client:
        run_id, ws, _, hub = with_documents(client, c)
        fid, base, si = hub["feature_id"], f"/api/runs/{run_id}/playwright", f"/api/projects/{ws}/sign-in"
        own = client.get(f"/api/projects/{ws}/settings").json()["own"]
        own["portals"] = [{"id": "web", "name": "Portal", "url": url, "roles": [{"name": "Learner", "sign_in": "learner"}]}]
        client.put(f"/api/projects/{ws}/settings", json=own)
        assert client.get(si).json()["roles"][0]["state"] == "missing"
        assert client.post(f"{si}/visitor", json={"portal": "web", "role": "Learner"}).json()["roles"][0]["state"] == "visitor"
        assert "Nobody" not in (client.get(base).json()["features"][0]["blocked"] or "")

        who = {"portal": "web", "role": "Learner"}
        v = client.post(si, json=who).json()
        assert v["asks"] == "password" and v["image"]                          # it pressed "Log in" on the first page by itself
        one = f"{si}/{v['id']}"
        assert client.get(one, params={"seen": v["seen"]}).json()["image"] is None
        assert client.get(one, headers={"X-User": "ravi"}).status_code == 410                  # only for the person who opened it
        v = client.post(f"{one}/act", json={"do": "fill", "user": "asha", "password": "S3cret\"'\\x"}).json()
        assert v["filled"] == {"user": True, "password": True} and not got
        assert "still asks" in client.post(f"{one}/save", json={}).json()["detail"]
        client.post(f"{one}/act", json={"do": "click", "x": 350, "y": 320})
        v = client.post(f"{one}/act", json={"do": "click", "x": 350, "y": 420}).json()
        v = client.get(one).json()
        assert v["asks"] is None and "S3cret%22%27%5Cx" in got[0] and "asha" in got[0]
        assert client.post(f"{one}/act", json={"do": "key", "text": "F12"}).status_code == 422
        assert client.post(f"{one}/save", json={}).json()["roles"][0]["state"] == "saved"
        assert client.get(one).status_code == 410
        file = next((tmp_path / "s").iterdir())
        assert file.name == f"{ws[:8]}-web-1.json" and file.stat().st_mode & 0o777 == 0o600 and "S3cret" not in file.read_text() + caplog.text
        assert "session" not in json.dumps(client.get(si).json())

        # the portal is opened as that person
        client.put(f"{base}/{fid}/config", json={"enabled": True, "paths": ["/courses"]})
        client.post(f"{base}/{fid}/explore", json={"manual": True})
        assert opened(client, run_id, fid, "done", "failed")["error"] is None
        assert client.get(f"{base}/{fid}").json()["pages"][0]["headings"] == ["My courses"]

        other = client.post("/api/workspaces", json={"name": "Other"})
        if other.status_code < 300:
            assert client.put(f"/api/projects/{other.json()['id']}/settings", json={**own, "portals": [{**own["portals"][0], "roles": [{"name": "X", "sign_in": file.stem}]}]}).status_code == 422
        assert client.post(f"{si}/visitor", json=who).json()["roles"][0]["state"] == "visitor" and not file.exists()
        client.put(f"/api/workspaces/{ws}/members", json={"user": "ravi", "display_name": "Ravi", "roles": ["read_only"]})
        assert client.post(si, json=who, headers={"X-User": "ravi"}).status_code == 403


def test_hash_routes_are_pages_of_their_own_and_anchors_are_not():
    from app.domain.ui_check import same_page
    a, b = same_page("https://portal.example/app/#ws-1/pipeline/3"), same_page("https://portal.example/app/#ws-1/delivery/plan")
    assert a != b and a.endswith("#ws-1/pipeline/3")
    assert same_page("https://portal.example/app/#/users") != same_page("https://portal.example/app/#/roles")
    assert same_page("https://portal.example/doc#section-2") == same_page("https://portal.example/doc") == same_page("https://portal.example/doc/#top")


def test_links_to_html_pages_are_followed_but_not_files():
    from app.domain.portals import Portal
    from app.domain.ui_check import follow
    portal = Portal(id="web", name="Web portal", url="http://portal.example/", roles=[{"name": "Learner"}])
    page = {"links": [{"name": "Digital Services Webinar", "url": "1.html"}, {"name": "Help", "url": "help.htm"}, {"name": "Brochure", "url": "brochure.pdf"},
                      {"name": "Log out", "url": "/logout.html"}]}
    got = follow(page, "http://portal.example/app/event-hub/", portal, ["event hub"], ["http://portal.example/app/event-hub"])
    assert got == ["http://portal.example/app/event-hub/1.html", "http://portal.example/app/event-hub/help.htm"]
