"""Delivery Intelligence, phase 1: modules and plans, inherited settings, native work, the decision register, agents and workflows.

Acceptance scenarios of the master prompt covered here: 5 (switched-off modules run nothing), 7 (a person modifies and approves a scope
change before it is carried out) and 9 (records of one project are not reached through another; organisations: tests/test_tenants.py).
"""
from __future__ import annotations

import ast
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import Base
from app.delivery.models import DiAgentRun, DiDecision
from app.main import create_app
from app.models import AuditEvent
from tests.test_stage1_api import BODY

PM, DEV, LEAD = "pia", "dev", "lena"


def as_(client: TestClient, user: str) -> dict:
    return {"X-User": user}


@pytest.fixture
def di(make_container):
    """A project with Delivery switched on, a project manager (pia), a team member (dev) and a documentation lead (lena)."""
    c = make_container()
    with TestClient(create_app(c)) as client:
        ws = client.post("/api/workspaces", json={**BODY, "name": "Delivery test"}).json()["id"]
        for user, roles in ((PM, ["project_manager"]), (DEV, ["team_member"]), (LEAD, ["documentation_lead"])):
            assert client.put(f"/api/workspaces/{ws}/members", json={"user": user, "display_name": user, "roles": roles}).status_code == 200
        base = f"/api/projects/{ws}/delivery"
        r = client.put(f"{base}/config/module.delivery.enabled", json={"value": True})
        assert r.status_code == 200, r.text
        yield type("DI", (), dict(c=c, client=client, ws=ws, base=base))


def post(d, path, body, user="local-user", status=None):
    r = d.client.post(f"{d.base}{path}", json=body, headers=as_(d.client, user))
    if status is not None:
        assert r.status_code == status, (path, r.status_code, r.text)
    return r


# ------------------------------------------------------------------ modules, plans, settings

def test_delivery_is_off_until_switched_on_and_planned_modules_cannot_be(make_container):
    with TestClient(create_app(make_container())) as client:
        ws = client.post("/api/workspaces", json=BODY).json()["id"]
        base = f"/api/projects/{ws}/delivery"
        o = client.get(base).json()
        assert o["on"] is False and "switched off" in next(m for m in o["modules"] if m["key"] == "delivery")["reason"]
        r = client.post(f"{base}/items", json={"title": "x"})
        assert r.status_code == 409 and "switched off" in r.json()["detail"]
        # nothing runs for a module that is off, also not an agent asked for directly
        r = client.post(f"{base}/agents/data_health/runs", json={})
        assert r.status_code == 409
        r = client.put(f"{base}/config/module.knowledge.enabled", json={"value": True})
        assert r.status_code == 409 and "not built yet" in r.json()["detail"]
        assert client.put(f"{base}/config/module.delivery.enabled", json={"value": True}).status_code == 200
        assert client.get(base).json()["on"] is True
        assert client.post(f"{base}/items", json={"title": "x"}).status_code == 201
        # the documentation pipeline is untouched by all this
        assert client.get(f"/api/workspaces/{ws}").status_code == 200


def test_the_plan_of_the_organisation_comes_before_the_switch(di):
    d = di
    r = d.client.get("/api/platform/delivery")
    assert r.status_code == 200 and {p["key"] for p in r.json()["plans"]} >= {"basic", "professional", "enterprise"}
    assert d.client.put("/api/platform/delivery/plans/tiny", json={"title": "Tiny", "modules": ["estimation"]}).status_code == 200
    assert d.client.put("/api/platform/delivery/entitlements/default", json={"plan": "tiny"}).json()["modules"] == ["estimation"]
    o = d.client.get(d.base).json()
    assert o["on"] is False and "not in your organisation's plan" in next(m for m in o["modules"] if m["key"] == "delivery")["reason"]
    run = post(d, "/agents/data_health/runs", {}, status=409)
    assert "plan" in run.json()["detail"]
    with d.c.session_factory() as db:      # the refusal is on record, and no work was done
        r = db.scalar(select(DiAgentRun).where(DiAgentRun.project_id == d.ws))
        assert r.status == "skipped" and "plan" in r.error and r.output is None
    assert d.client.put("/api/platform/delivery/entitlements/default", json={"plan": "tiny", "extra_modules": ["delivery"]}).status_code == 200
    assert d.client.get(d.base).json()["on"] is True
    d.client.put("/api/platform/delivery/entitlements/default", json={"unrestricted": True})
    assert d.client.get("/api/organisation/delivery").json()["entitlement"]["restricted"] is False


def test_settings_are_inherited_with_their_origin_and_locks_hold(di):
    d = di
    org = d.client.get("/api/organisation/delivery/config").json()["settings"]
    stale = next(s for s in org if s["key"] == "data_quality.stale_days")
    assert stale["value"] == 14 and stale["origin"] == "default"
    # a business unit in between: the organisation sets 10, the unit 7, the project inherits 7 from the unit
    unit = d.client.post("/api/organisation/delivery/units", json={"name": "Public sector"}).json()
    d.client.put("/api/organisation/delivery/config/data_quality.stale_days", json={"value": 10, "level": "tenant"})
    d.client.put("/api/organisation/delivery/config/data_quality.stale_days", json={"value": 7, "level": "business_unit", "scope_id": unit["id"]})
    assert d.client.put(f"{d.base}/profile", json={"business_unit_id": unit["id"], "operating_model": "hybrid"}).status_code == 200
    s = next(x for x in d.client.get(f"{d.base}/config").json()["settings"] if x["key"] == "data_quality.stale_days")
    assert (s["value"], s["origin"], s["set_here"]) == (7, "business_unit", False) and [c["level"] for c in s["chain"]] == ["tenant", "business_unit"]
    # the project overrides it; then the organisation locks its value and the project's no longer counts, nor can it be set again
    assert d.client.put(f"{d.base}/config/data_quality.stale_days", json={"value": 3}).json()["settings"]
    d.client.put("/api/organisation/delivery/config/data_quality.stale_days", json={"value": 10, "level": "tenant", "locked": True})
    s = next(x for x in d.client.get(f"{d.base}/config").json()["settings"] if x["key"] == "data_quality.stale_days")
    assert (s["value"], s["origin"], s["locked_above"]) == (10, "tenant", "tenant")
    r = d.client.put(f"{d.base}/config/data_quality.stale_days", json={"value": 2})
    assert r.status_code == 409 and "locked" in r.json()["detail"]
    # values are checked, and only people with the permission change them
    assert d.client.put(f"{d.base}/config/data_quality.min_completeness", json={"value": 3}).status_code == 422
    r = d.client.put(f"{d.base}/config/data_quality.min_sample", json={"value": 4}, headers=as_(d.client, DEV))
    assert r.status_code == 403 and "delivery" in r.json()["detail"].lower()
    with d.c.session_factory() as db:
        assert db.scalar(select(AuditEvent).where(AuditEvent.action == "di.config.changed", AuditEvent.workspace_id == d.ws)) is not None


# ------------------------------------------------------------------ native work

def test_native_work_items_periods_effort_and_dependencies(di):
    d = di
    q = post(d, "/periods", {"kind": "quarter", "name": "Q1", "starts_on": "2026-01-01", "ends_on": "2026-03-31"}, PM, 201).json()
    s1 = post(d, "/periods", {"kind": "sprint", "name": "Sprint 1", "parent_id": q["id"]}, PM, 201).json()
    post(d, "/periods", {"kind": "sprint", "name": "Sprint 1"}, PM, 409)
    post(d, "/periods", {"kind": "sprint", "name": "bad", "starts_on": "2026-02-01", "ends_on": "2026-01-01"}, PM, 422)
    a = post(d, "/items", {"title": "Login page", "tshirt_size": "M", "period_id": s1["id"], "quarter_id": q["id"]}, DEV, 201).json()
    b = post(d, "/items", {"title": "Login API", "kind": "task", "estimate_hours": 8}, DEV, 201).json()
    assert a["key"] == "DT-1" and b["key"] == "DT-2"         # made from the name "Delivery test"
    post(d, "/items", {"title": "x", "status": "almost"}, DEV, 422)
    post(d, "/items", {"title": "x", "tshirt_size": "XXXL"}, DEV, 422)
    post(d, "/items", {"title": "x", "period_id": q["id"]}, DEV, 422)          # a quarter is not a sprint
    post(d, "/items", {"title": "x"}, LEAD, 403)                                # the documentation lead has no delivery rights
    post(d, f"/items/{a['id']}/dependencies", {"to_item_id": b["id"], "kind": "depends_on"}, DEV, 201)
    r = post(d, f"/items/{b['id']}/dependencies", {"to_item_id": a["id"], "kind": "depends_on"}, DEV, 422)
    assert "circle" in r.json()["detail"]
    post(d, f"/items/{a['id']}/worklogs", {"hours": 3, "on_date": date.today().isoformat(), "category": "development"}, DEV, 201)
    post(d, f"/items/{a['id']}/worklogs", {"hours": 1.5, "on_date": date.today().isoformat(), "category": "manual_qa"}, DEV, 201)
    post(d, f"/items/{a['id']}/worklogs", {"hours": 1, "on_date": date.today().isoformat(), "category": "dreaming"}, DEV, 422)
    post(d, f"/items/{a['id']}/worklogs", {"hours": 1, "on_date": (date.today() + timedelta(days=2)).isoformat()}, DEV, 422)
    one = d.client.get(f"{d.base}/items/{a['id']}").json()
    assert one["spent_hours"] == 4.5 and len(one["worklogs"]) == 2 and one["dependencies"][0]["to_key"] == "DT-2"
    # a change made on an old copy is refused instead of overwriting somebody else's
    r = d.client.patch(f"{d.base}/items/{a['id']}", json={"status": "in_progress", "revision": a["revision"]}, headers=as_(d.client, DEV))
    assert r.status_code == 200 and r.json()["revision"] == a["revision"] + 1
    r = d.client.patch(f"{d.base}/items/{a['id']}", json={"title": "Stale edit", "revision": a["revision"]}, headers=as_(d.client, DEV))
    assert r.status_code == 409
    periods = d.client.get(f"{d.base}/periods").json()["periods"]
    assert next(p for p in periods if p["id"] == s1["id"])["items"] == {"in_progress": 1}
    # an item of another project is not found through this one
    other = d.client.post("/api/workspaces", json={**BODY, "name": "Other"}).json()["id"]
    d.client.put(f"/api/projects/{other}/delivery/config/module.delivery.enabled", json={"value": True})
    assert d.client.get(f"/api/projects/{other}/delivery/items/{a['id']}").status_code == 404
    assert d.client.patch(f"/api/projects/{other}/delivery/items/{a['id']}", json={"title": "hijack"}).status_code == 404


# ------------------------------------------------------------------ governance

def test_scenario_7_a_scope_change_is_modified_and_approved_before_anything_changes(di):
    d = di
    sprint = post(d, "/periods", {"kind": "sprint", "name": "Sprint 4"}, PM, 201).json()
    items = [post(d, "/items", {"title": f"Story {n}", "tshirt_size": "S", "period_id": sprint["id"]}, DEV, 201).json() for n in range(3)]
    urgent = post(d, "/items", {"title": "Production fix", "kind": "bug"}, DEV, 201).json()
    d.client.patch(f"{d.base}/periods/{sprint['id']}", json={"status": "active"}, headers=as_(d.client, PM))
    # the sprint is active: moving work in or out directly is refused
    r = d.client.patch(f"{d.base}/items/{urgent['id']}", json={"period_id": sprint["id"]}, headers=as_(d.client, DEV))
    assert r.status_code == 409 and "Propose" in r.json()["detail"]
    # a team member proposes: take the fix in, push two stories out
    prop = post(d, "/decisions", {"action": "work.scope_change", "title": "Take the production fix into Sprint 4",
                                  "payload": {"period_id": sprint["id"], "add": [urgent["id"]], "remove": [items[0]["id"], items[1]["id"]]}}, DEV, 201).json()
    assert prop["status"] == "proposed" and prop["mode"] == "approval" and prop["number"] == 1
    with d.c.session_factory() as db:          # nothing has changed yet
        assert db.get(DiDecision, prop["id"]).executed_at is None
    assert d.client.get(f"{d.base}/items/{urgent['id']}").json()["period_id"] is None
    # the team member cannot approve it; the project manager modifies it (push only one story out) and approves
    post(d, f"/decisions/{prop['id']}/decide", {"verdict": "approve"}, DEV, 403)
    done = post(d, f"/decisions/{prop['id']}/decide", {"verdict": "modify", "reason": "Story 1 is nearly done; keep it",
                                                      "payload": {"period_id": sprint["id"], "add": [urgent["id"]], "remove": [items[0]["id"]]}}, PM, 200).json()
    assert done["status"] == "executed" and done["outcome"] == "modified" and done["result"] == {"added": 1, "removed": 1, "period": "Sprint 4"}
    assert done["payload"]["remove"] == [items[0]["id"], items[1]["id"]] and done["approved_payload"]["remove"] == [items[0]["id"]]
    now = {i["key"]: i for i in d.client.get(f"{d.base}/items").json()["items"]}
    assert now[urgent["key"]]["period_id"] == sprint["id"] and now[urgent["key"]]["unplanned"] is True
    assert now[items[0]["key"]]["period_id"] is None and now[items[1]["key"]]["period_id"] == sprint["id"]
    full = d.client.get(f"{d.base}/decisions/{prop['id']}").json()
    assert [e["kind"] for e in full["events"]] == ["proposed", "modified", "executed"]
    post(d, f"/decisions/{prop['id']}/decide", {"verdict": "approve"}, PM, 409)          # decided once
    # later: how did it turn out
    assert post(d, f"/decisions/{prop['id']}/outcome", {"rating": "as_expected", "note": "Fix shipped"}, PM, 200).json()["outcome_rating"] == "as_expected"


def test_an_approval_of_something_that_changed_since_does_nothing(di):
    d = di
    sprint = post(d, "/periods", {"kind": "sprint", "name": "S"}, PM, 201).json()
    it = post(d, "/items", {"title": "Story", "period_id": sprint["id"]}, DEV, 201).json()
    prop = post(d, "/decisions", {"action": "work.scope_change", "title": "Drop the story", "payload": {"period_id": sprint["id"], "remove": [it["id"]]}}, DEV, 201).json()
    d.client.patch(f"{d.base}/items/{it['id']}", json={"title": "Story, renamed"}, headers=as_(d.client, DEV))
    r = post(d, f"/decisions/{prop['id']}/decide", {"verdict": "approve"}, PM, 200).json()
    assert r["status"] == "failed" and r["result"]["stale"] is True
    assert d.client.get(f"{d.base}/items/{it['id']}").json()["period_id"] == sprint["id"]
    # rejecting needs a reason; the setting lets a proposer approve their own proposals when an organisation wants that
    p2 = post(d, "/decisions", {"action": "period.close", "title": "Close S", "payload": {"period_id": sprint["id"]}}, PM, 201).json()
    post(d, f"/decisions/{p2['id']}/decide", {"verdict": "approve"}, PM, 403)
    d.client.put(f"{d.base}/config/governance.self_approval", json={"value": True})
    closed = post(d, f"/decisions/{p2['id']}/decide", {"verdict": "approve"}, PM, 200).json()
    assert closed["status"] == "executed" and closed["result"]["moved"] == 1
    assert next(p for p in d.client.get(f"{d.base}/periods").json()["periods"] if p["id"] == sprint["id"])["status"] == "closed"
    r = d.client.patch(f"{d.base}/periods/{sprint['id']}", json={"status": "active"}, headers=as_(d.client, PM))
    assert r.status_code == 409


def test_policies_manual_and_auto_and_what_can_never_be_automatic(di):
    d = di
    acts = {a["key"]: a for a in d.client.get(f"{d.base}/actions").json()["actions"]}
    assert acts["workflow.continue"]["always_approval"] and acts["work.scope_change"]["mode"] == "approval"
    # auto is not offered for a scope change; manual is
    assert d.client.put(f"{d.base}/config/autonomy.work.scope_change", json={"value": "auto"}).status_code == 422
    assert d.client.put(f"{d.base}/config/autonomy.workflow.continue", json={"value": "manual"}).status_code == 422
    assert d.client.put(f"{d.base}/config/autonomy.work.scope_change", json={"value": "manual"}).status_code == 200
    sprint = post(d, "/periods", {"kind": "sprint", "name": "S"}, PM, 201).json()
    it = post(d, "/items", {"title": "Story"}, DEV, 201).json()
    rec = post(d, "/decisions", {"action": "work.scope_change", "title": "Add it", "payload": {"period_id": sprint["id"], "add": [it["id"]]}}, DEV, 201).json()
    assert rec["status"] == "recommended"
    post(d, f"/decisions/{rec['id']}/decide", {"verdict": "dismiss"}, PM, 422)        # needs a reason
    applied = post(d, f"/decisions/{rec['id']}/decide", {"verdict": "apply"}, PM, 200).json()
    assert applied["status"] == "executed"


# ------------------------------------------------------------------ agents and workflows

def _fill(d, n, **extra):
    return [post(d, "/items", {"title": f"Item {i}", **extra}, DEV, 201).json() for i in range(n)]


def test_data_health_says_insufficient_for_few_records_and_explains_its_score(di):
    d = di
    _fill(d, 3)
    r = post(d, "/agents/data_health/runs", {}, DEV, 201).json()
    out = r["output"]
    assert r["status"] == "succeeded" and out["confidence"] == "insufficient" and out["metrics"][0]["value"] is None
    assert out["proposals"] == [] and "Too few records" in out["summary"]
    q = post(d, "/periods", {"kind": "quarter", "name": "Q2"}, PM, 201).json()
    for i in _fill(d, 9, quarter_id=q["id"], assignee="dev"):
        d.client.patch(f"{d.base}/items/{i['id']}", json={"status": "done"}, headers=as_(d.client, DEV))
    r = post(d, "/agents/data_health/runs", {"params": {"propose": True}}, DEV, 201).json()
    out = r["output"]
    score = out["metrics"][0]
    assert score["value"] is not None and "weighted average" in score["formula"] and out["confidence"] in ("medium", "high")
    texts = " ".join(f["statement"] for f in out["findings"])
    assert "no estimate" in texts and "no recorded effort" in texts and "possible duplicates" in texts      # "Item 0" to "Item 2" were made twice
    assert out["data_quality"]["records"] == 12 and out["assumptions"] and out["limitations"]
    assert all(f["evidence"] for f in out["findings"])
    decs = d.client.get(f"{d.base}/decisions", params={"status": "open"}).json()["decisions"]
    assert {x["origin"] for x in decs} == {"agent:data_health"} and len(decs) == 2 and all(x["action"] == "advice" for x in decs)
    # run again: the same advice is not proposed twice
    post(d, "/agents/data_health/runs", {}, DEV, 201)
    assert len(d.client.get(f"{d.base}/decisions", params={"status": "open"}).json()["decisions"]) == 2


def test_workflow_waits_for_a_person_and_goes_on_or_stops(di):
    d = di
    _fill(d, 10)       # poor data: no estimates, no plan
    tpl = d.client.get(f"{d.base}/workflows").json()["templates"]
    assert tpl[0]["key"] == "data_health_review" and tpl[0]["blocked"] is None
    run = post(d, "/workflows/runs", {"workflow": "data_health_review"}, DEV, 201).json()
    assert run["status"] == "waiting" and run["step_index"] == 1
    gate = d.client.get(f"{d.base}/decisions/{run['waiting_for']}").json()
    assert gate["action"] == "workflow.continue" and gate["title"].startswith("Go on although data_health.score")
    post(d, f"/decisions/{gate['id']}/decide", {"verdict": "approve"}, DEV, 403)            # a team member cannot let it go on
    post(d, f"/decisions/{gate['id']}/decide", {"verdict": "approve", "reason": "Known gaps"}, PM, 200)
    run = next(r for r in d.client.get(f"{d.base}/workflows").json()["runs"] if r["id"] == run["id"])
    assert run["status"] == "waiting" and run["step_index"] == 2                          # the closing approval step
    post(d, f"/decisions/{run['waiting_for']}/decide", {"verdict": "approve"}, PM, 200)
    run = next(r for r in d.client.get(f"{d.base}/workflows").json()["runs"] if r["id"] == run["id"])
    assert run["status"] == "succeeded" and len(run["history"]) >= 4
    # a second run, rejected at the first question: it stops
    run2 = post(d, "/workflows/runs", {"workflow": "data_health_review"}, DEV, 201).json()
    post(d, f"/decisions/{run2['waiting_for']}/decide", {"verdict": "reject", "reason": "Fix the data first"}, PM, 200)
    assert next(r for r in d.client.get(f"{d.base}/workflows").json()["runs"] if r["id"] == run2["id"])["status"] == "stopped"
    # switched off for the project: refused, and the refusal is recorded
    d.client.put(f"{d.base}/config/workflows.disabled", json={"value": ["data_health_review"]})
    r = post(d, "/workflows/runs", {"workflow": "data_health_review"}, DEV, 409)
    assert "switched off" in r.json()["detail"]
    with d.c.session_factory() as db:
        assert db.scalar(select(AuditEvent).where(AuditEvent.action == "di.workflow.refused")) is not None


def test_an_organisation_can_write_its_own_workflow(di):
    d = di
    bad = d.client.put("/api/organisation/delivery/workflows/mine", json={"title": "Mine", "steps": [{"type": "agent", "agent": "nobody"}]})
    assert bad.status_code == 422
    ok = d.client.put("/api/organisation/delivery/workflows/mine", json={"title": "Mine", "steps": [
        {"type": "agent", "agent": "data_health"}, {"type": "condition", "metric": "data_health.score", "op": ">=", "value": 0.99, "otherwise": "stop"}]})
    assert ok.status_code == 200 and ok.json()["own"] is True
    _fill(d, 10)
    run = post(d, "/workflows/runs", {"workflow": "mine"}, DEV, 201).json()
    assert run["status"] == "stopped"


# ------------------------------------------------------------------ the boundary

def test_the_pipeline_does_not_know_delivery_and_every_table_names_its_organisation():
    root = Path(__file__).resolve().parent.parent / "app" / "pipeline"
    for f in root.rglob("*.py"):
        for node in ast.walk(ast.parse(f.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            assert not any(n.startswith("app.delivery") for n in names), f
    tables = [t for name, t in Base.metadata.tables.items() if name.startswith("di_") and name != "di_plans"]      # plans belong to the platform
    assert len(tables) >= 14
    for t in tables:
        assert "tenant_id" in t.c or "project_id" in t.c, t.name
        if t.name not in ("di_config", "di_workflow_templates"):      # these also have rows of the platform, with tenant_id None
            assert "tenant_id" in t.c and not t.c.tenant_id.nullable, t.name


def test_switched_off_for_the_installation_has_no_addresses(make_container, settings):
    settings.delivery_intelligence = False
    with TestClient(create_app(make_container())) as client:
        ws = client.post("/api/workspaces", json=BODY).json()["id"]
        assert client.get(f"/api/projects/{ws}/delivery").status_code == 404
        assert client.get(f"/api/workspaces/{ws}").status_code == 200


def test_scope_of_a_quarter_uses_the_quarter_and_not_the_sprint(di):
    d = di
    q = post(d, "/periods", {"kind": "quarter", "name": "Q3"}, PM, 201).json()
    s = post(d, "/periods", {"kind": "sprint", "name": "S9"}, PM, 201).json()
    it = post(d, "/items", {"title": "Ad-hoc security fix", "kind": "bug", "period_id": s["id"]}, DEV, 201).json()
    d.client.patch(f"{d.base}/periods/{q['id']}", json={"status": "active"}, headers=as_(d.client, PM))
    assert d.client.patch(f"{d.base}/items/{it['id']}", json={"quarter_id": q["id"]}, headers=as_(d.client, DEV)).status_code == 409
    free = d.client.get(f"{d.base}/items", params={"free_of": "quarter"}).json()["items"]
    assert [x["id"] for x in free] == [it["id"]]
    p = post(d, "/decisions", {"action": "work.scope_change", "title": "Take the fix into Q3", "payload": {"period_id": q["id"], "add": [it["id"]]}}, DEV, 201).json()
    assert post(d, f"/decisions/{p['id']}/decide", {"verdict": "approve"}, PM, 200).json()["status"] == "executed"
    now = d.client.get(f"{d.base}/items/{it['id']}").json()
    assert now["quarter_id"] == q["id"] and now["period_id"] == s["id"] and now["unplanned"] is True
