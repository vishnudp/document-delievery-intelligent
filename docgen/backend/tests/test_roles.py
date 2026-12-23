"""What each role may do can be changed, for the organisation and for one project, and the server follows."""
import inspect
import re

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.models import Tenant, TenantMember, Workspace
from app.roles import DELIVERY_ROLES, KEYS, PERMISSIONS, STANDARD, roles_for
from tests.test_people import PW, login, team  # noqa: F401  (root: administrator, lena: lead, ravi: reader, zoe: in no project)
from tests.test_stage1_api import BODY

ORG = "/api/organisation/roles"


def role(r, title):
    assert r.status_code in (200, 201), r.text
    return next(x for x in r.json()["roles"] if x["title"] == title)


def put_in(root, ws, user, *roles):
    return root.put(f"/api/workspaces/{ws}/members", json={"user": user, "display_name": "x", "roles": list(roles)})


def test_the_standard_is_what_it_was():
    leads = {"admin", "documentation_lead"}
    everyone = leads | {"technical_reviewer", "product_reviewer"}
    # the roles of the documentation pipeline; the delivery roles (app/delivery) are checked below
    have = {p: {r for r, can in STANDARD.items() if p in can and r not in DELIVERY_ROLES} for p in KEYS}
    assert not any(p.startswith(("delivery_", "estimation_", "release_", "people_", "qa_", "finance_", "assistant_")) for r in everyone - {"admin"} for p in STANDARD[r])
    assert all(STANDARD[r] <= {p for p in KEYS if p == "see" or p.startswith(("delivery_", "estimation_", "release_", "people_", "qa_", "finance_", "assistant_"))} for r in DELIVERY_ROLES)
    assert all(have[p] == everyone for p in ("see", "work", "tickets", "gap_results", "approve_documents"))
    assert all(have[p] == leads for p in ("approve_sources", "publish", "site", "confluence", "settings", "delete_documents"))
    assert have["approve_requirements"] == leads | {"product_reviewer"}
    assert have["approve_architecture"] == have["repositories"] == leads | {"technical_reviewer"}
    assert have["people"] == have["delete_project"] == {"admin"} and not STANDARD["read_only"]
    # damaged or old values do no harm: nobody changes the administrator, unknown permissions are left out, and each one brings "see"
    t = roles_for(Tenant(roles={"admin": {"can": []}, "read_only": {"can": ["publish", "gone"]}, "r-1": {"can": ["work"]}}), Workspace(roles={}))
    assert t["admin"].can == set(KEYS) and t["read_only"].can == {"see", "publish"} and "r-1" not in t


def test_the_organisation_changes_a_role_and_the_server_follows(team):
    app, root, run_id, ws, docs = team
    lena = login(TestClient(app), "lena")
    edit = lambda: lena.put(f"/api/projects/{ws}/site/versions", json={"mode": "latest"})  # noqa: E731
    assert edit().status_code == 200
    can = [k for k in role(root.get(ORG), "Documentation lead")["can"] if k != "site"]
    r = role(root.put(f"{ORG}/documentation_lead", json={"can": can}), "Documentation lead")
    assert r["changed"] and r["used"] == 2 and "site" not in r["can"]
    no = edit()
    assert no.status_code == 403 and "This needs the role Administrator." in no.json()["detail"]
    assert "site" not in lena.get("/api/auth/me").json()["can"][ws] and lena.get(f"/api/projects/{ws}/site/versions").json()["may_change"] is False
    # the same again as the standard is no difference
    assert not role(root.put(f"{ORG}/documentation_lead", json={"can": [*can, "site"]}), "Documentation lead")["changed"] and edit().status_code == 200
    root.put(f"{ORG}/documentation_lead", json={"can": can})
    assert not role(root.delete(f"{ORG}/documentation_lead"), "Documentation lead")["changed"] and edit().status_code == 200
    # only for administrators of the organisation, and never the administrator role
    assert lena.get(ORG).status_code == 403 and lena.put(f"{ORG}/read_only", json={"can": KEYS}).status_code == 403
    assert root.put(f"{ORG}/admin", json={"can": ["see"]}).status_code == 409
    assert root.put(f"{ORG}/nothing", json={"can": []}).status_code == 404 and root.put(f"{ORG}/read_only", json={"can": ["fly"]}).status_code == 422
    assert "role.saved" in {e["action"] for e in root.get("/api/organisation/activity").json()["events"]}


def test_a_role_of_its_own(team):
    """The client approves documents, sees drafts and changes nothing else."""
    app, root, run_id, ws, docs = team
    client = role(root.post(ORG, json={"title": "  Client   reviewer ", "can": ["approve_documents"]}), "Client reviewer")
    assert client["can"] == ["see", "approve_documents"] and client["since"] == "organisation"
    assert root.post(ORG, json={"title": "client reviewer", "can": []}).status_code == 409 and root.post(ORG, json={"title": " ", "can": []}).status_code == 422
    assert put_in(root, ws, "zoe", client["key"]).status_code == 200
    zoe = login(TestClient(app), "zoe")
    me = zoe.get("/api/auth/me").json()
    assert me["titles"] == {ws: ["Client reviewer"]} and me["can"] == {ws: ["approve_documents", "see"]}
    draft = docs["F"]
    d = zoe.get(f"/api/runs/{run_id}/documents/{draft['id']}").json()
    assert d["can_approve"] and not d["can_edit"]
    assert zoe.post(f"/api/runs/{run_id}/documents/{draft['id']}/review", json={"decision": "approve", "accept_problems": True}).status_code == 200
    for method, url, body in (("post", f"/api/runs/{run_id}/stages/13/start", {}), ("post", f"/api/runs/{run_id}/regenerate", {"items": []}), ("put", f"/api/runs/{run_id}/documents/{draft['id']}/markdown", {"markdown": "x" * 20}),
                              ("delete", f"/api/projects/{ws}", None), ("post", f"/api/runs/{run_id}/imports", {"text": "A", "name": "A"})):
        r = zoe.request(method, url, json=body)
        assert r.status_code == 403, (url, r.status_code)
    assert "Client reviewer" in zoe.post(f"/api/runs/{run_id}/stages/13/start", json={}).json()["detail"]
    # rename; deleting waits until nobody has it
    assert role(root.put(f"{ORG}/{client['key']}", json={"title": "Client", "can": ["see"]}), "Client")["can"] == ["see"]
    r = zoe.post(f"/api/runs/{run_id}/documents/{docs['G']['id']}/review", json={"decision": "approve"})
    assert r.status_code == 403 and "change nothing" in r.json()["detail"]
    busy = root.delete(f"{ORG}/{client['key']}")
    assert busy.status_code == 409 and "Zoe" in busy.json()["detail"]
    assert put_in(root, ws, "zoe", "read_only").status_code == 200 and root.delete(f"{ORG}/{client['key']}").status_code == 200
    assert put_in(root, ws, "zoe", client["key"]).status_code == 422


def test_a_project_differs_and_the_rest_follows_the_organisation(team):
    app, root, run_id, ws, docs = team
    other = root.post("/api/workspaces", json={**BODY, "name": "Second"}).json()["id"]
    lena, url = login(TestClient(app), "lena"), f"/api/projects/{ws}/roles"
    assert put_in(root, other, "lena", "documentation_lead").status_code == 200
    r = role(root.put(f"{url}/documentation_lead", json={"can": ["see", "work"]}), "Documentation lead")
    assert r["changed"] and r["since"] == "standard"
    may = lambda: {w: set(c) for w, c in lena.get("/api/auth/me").json()["can"].items()}  # noqa: E731
    assert may()[ws] == {"see", "work"} and may()[other] == STANDARD["documentation_lead"]
    # a change in the organisation reaches the project that did not change the role, and not the other one
    root.put(f"{ORG}/documentation_lead", json={"can": ["see", "publish"]})
    assert may() == {ws: {"see", "work"}, other: {"see", "publish"}} and root.get(ORG).json()["projects_that_differ"] == [root.get(f"/api/workspaces/{ws}").json()["name"]]
    root.delete(f"{url}/documentation_lead")
    assert may()[ws] == {"see", "publish"}
    # a role of this project is unknown elsewhere
    own = role(root.post(url, json={"title": "Auditor", "can": ["see"]}), "Auditor")
    assert own["since"] == "project" and put_in(root, other, "lena", own["key"]).status_code == 422 and put_in(root, ws, "lena", own["key"]).status_code == 200
    assert root.put(f"{ORG}/{own['key']}", json={"can": []}).status_code == 404
    # somebody who is no administrator looks at the roles and changes none
    assert lena.get(url).json()["may_change"] is False and lena.put(f"{url}/{own['key']}", json={"can": KEYS}).status_code == 403
    # deleting a role of the organisation also takes away what a project changed about it
    org = role(root.post(ORG, json={"title": "Guest", "can": []}), "Guest")["key"]
    root.put(f"{url}/{org}", json={"can": ["see"]})
    root.delete(f"{ORG}/{org}")
    assert "Guest" not in {x["title"] for x in root.get(url).json()["roles"]}


def test_who_adds_people_gives_no_more_than_they_have(team):
    app, root, run_id, ws, docs = team
    key = role(root.post(ORG, json={"title": "Team lead", "can": ["work", "people"]}), "Team lead")["key"]
    put_in(root, ws, "zoe", key)
    zoe = login(TestClient(app), "zoe")
    assert put_in(zoe, ws, "ravi", key).status_code == 200      # what zoe may do, ravi may do
    for user, roles in (("zoe", ["admin"]), ("zoe", [key, "documentation_lead"]), ("ravi", ["technical_reviewer"]), ("lena", ["read_only"])):
        assert put_in(zoe, ws, user, *roles).status_code == 403, (user, roles)
    assert zoe.delete(f"/api/workspaces/{ws}/members/lena").status_code == 403 and zoe.delete(f"/api/workspaces/{ws}/members/ravi").status_code == 200
    assert zoe.put(f"/api/projects/{ws}/roles/{key}", json={"can": KEYS}).status_code == 403


def test_roles_in_every_project_and_all_roles_of_a_person_at_once(team):
    app, root, run_id, ws, docs = team
    other = root.post("/api/workspaces", json={**BODY, "name": "Second"}).json()["id"]
    zoe, url = login(TestClient(app), "zoe"), "/api/accounts/zoe/roles"
    r = root.put(url, json={"everywhere": ["read_only"], "projects": {ws: ["technical_reviewer"]}})
    assert r.status_code == 200 and r.json()["roles"] == ["read_only"] and r.json()["projects"] == {ws: ["technical_reviewer"]}
    assert zoe.get("/api/auth/me").json()["roles"] == {ws: ["technical_reviewer", "read_only"], other: ["read_only"]}
    assert {m["user"]: m["roles"] for m in root.get(f"/api/workspaces/{other}/members").json()["everywhere"]} == {"root": [], "zoe": ["read_only"]}
    # one thing wrong: nothing is saved
    assert root.put(url, json={"everywhere": [], "projects": {ws: ["nothing"]}}).status_code == 422
    assert root.put(url, json={"everywhere": [], "projects": {"elsewhere": ["admin"]}}).status_code == 404
    with app.state.container.session_factory() as db:
        assert db.get(TenantMember, ("default", "zoe")).roles == ["read_only"]
    root.put(url, json={"everywhere": [], "projects": {ws: []}})
    assert zoe.get("/api/auth/me").json()["roles"] == {} and zoe.put(url, json={"everywhere": ["admin"]}).status_code == 403
    table = root.get("/api/accounts").json()
    assert "Second" in {p["name"] for p in table["projects"]} and {x["key"] for x in table["roles"]} == set(STANDARD)


def test_every_change_in_a_project_asks_for_a_permission(team):
    """A new endpoint that forgets to ask would be open to everybody who may see the project."""
    asks = re.compile(r"\brequire\(|_editable\(|_reviewable\(|_can_edit\(|_lead\(|_again\(|_mine\(|_save_project\(|_administrator\(|_gate\(")
    harmless = {"refresh", "check_jira", "close",      # read again, try a query, end a sign-in of their own
                "estimation_suggest",                  # reads only; other projects only where the person may work
                "github_hook",                         # GitHub, not a person: checks the signature of GITHUB_WEBHOOK_SECRET
                "alert_hook"}                          # a monitoring tool, not a person: checks the token of ALERT_WEBHOOK_SECRET
    open_ones = [r.path for r in team[0].routes if isinstance(r, APIRoute) and r.methods & {"POST", "PUT", "PATCH", "DELETE"} and re.search(r"\{(ws_id|workspace_id|run_id|batch_id|mid)\}", r.path)
                 and not asks.search(inspect.getsource(r.endpoint)) and r.endpoint.__name__ not in harmless]
    assert open_ones == []
    assert len({p[0] for p in PERMISSIONS}) == len(PERMISSIONS)
