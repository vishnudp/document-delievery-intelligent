"""Waiting for me (app/delivery/inbox.py): approvals across the parts, only those the person may give, never their own proposals."""
from __future__ import annotations

from app.delivery.models import DiDecision
from app.models import PipelineRun, StageRun, Workspace
from tests.test_delivery_foundation import DEV, LEAD, PM, as_, di  # noqa: F401  (di is a fixture)


def test_waiting_for_me(di):  # noqa: F811
    d = di
    with d.c.session_factory() as db:
        ws = db.get(Workspace, d.ws)
        run = PipelineRun(workspace_id=ws.id, status="active", kind="documentation")
        db.add(run)
        db.flush()
        db.add(StageRun(run_id=run.id, stage_no=7, stage_key="approve_sources", status="awaiting_review"))   # gate: approve_sources
        common = dict(tenant_id=ws.tenant_id, project_id=ws.id, action="work.scope_change", status="proposed", mode="approval", fingerprint="x")
        db.add(DiDecision(number=1, title="Add two stories", proposed_by=DEV, **common))
        db.add(DiDecision(number=2, title="Own proposal", proposed_by=PM, **common))
        db.add(DiDecision(number=3, title="Already done", proposed_by=DEV, **{**common, "status": "executed"}))
        db.commit()

    get = lambda user: d.client.get("/api/organisation/delivery/home/waiting", headers=as_(d.client, user)).json()  # noqa: E731
    pm = get(PM)
    assert [i["title"] for i in pm["items"]] == ["Decision 1: Add two stories"]          # not their own, not a closed one, no gate
    assert pm["items"][0]["href"].endswith("/delivery/decisions") and pm["by_part"] == {"Delivery Intelligence": 1}
    lead = get(LEAD)
    assert [i["kind"] for i in lead["items"]] == ["documentation"]                          # the documentation lead approves sources
    assert lead["items"][0]["title"].startswith("Step 7")
    assert get(DEV)["count"] == 0                                                           # a team member approves neither


def test_first_steps_tick_from_what_is_recorded(di):  # noqa: F811
    r = di.client.get("/api/organisation/delivery/home/start", headers=as_(di.client, DEV))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 6 and [s["key"] for s in body["steps"]] == ["connect", "people", "project", "requirements", "documentation", "sprint"]
    assert all(s["href"].startswith("#") for s in body["steps"])
    assert body["done"] == sum(s["done"] for s in body["steps"])
    steps = {s["key"]: s["done"] for s in body["steps"]}
    assert steps["project"] and steps["people"] and not steps["requirements"]          # the fixture has a project and several people, no runs


def test_my_work_puts_work_first_for_people_who_do_it(di):  # noqa: F811
    from app.delivery.models import DiWorkItem
    with di.c.session_factory() as db:
        ws = db.get(Workspace, di.ws)
        db.add(DiWorkItem(tenant_id=ws.tenant_id, project_id=ws.id, key="T-1", title="Fix the upload", kind="task", status="blocked", assignee=DEV))
        db.add(DiWorkItem(tenant_id=ws.tenant_id, project_id=ws.id, key="T-2", title="Write the tests", kind="task", status="todo", assignee=DEV))
        db.add(DiWorkItem(tenant_id=ws.tenant_id, project_id=ws.id, key="T-3", title="Finished", kind="task", status="done", assignee=DEV))
        db.commit()
    get = lambda user: di.client.get("/api/organisation/delivery/home/mywork", headers=as_(di.client, user)).json()  # noqa: E731
    dev = get(DEV)
    assert [i["key"] for i in dev["items"]] == ["T-1", "T-2"] and dev["lead"] == "work"       # blocked first, done left out
    pm = get(PM)
    assert pm["count"] == 0 and pm["lead"] == "approvals"
