"""The home page figures (app/delivery/home.py): runs by state, the running quarter and sprint, effort, deployments, blockers and risk."""
from __future__ import annotations

from datetime import date, timedelta

from app.delivery.models import DiDeployment, DiTestCase, DiTestRun, DiWorkItem
from app.models import Workspace
from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_hierarchy import item, period


def test_home_figures_across_projects(di):  # noqa: F811
    d = di
    today = date.today()
    q = period(d, kind="quarter", name="Now", starts_on=(today - timedelta(days=30)).isoformat(), ends_on=(today + timedelta(days=60)).isoformat())
    old = period(d, kind="sprint", name="Old", parent_id=q, starts_on=(today - timedelta(days=28)).isoformat(), ends_on=(today - timedelta(days=15)).isoformat())
    run = period(d, kind="sprint", name="Run", parent_id=q, starts_on=(today - timedelta(days=3)).isoformat(), ends_on=(today + timedelta(days=10)).isoformat())
    a = item(d, "Done one", "story", estimate_hours=10, period_id=run)
    b = item(d, "Waits", "story", estimate_hours=10, period_id=run)
    c = item(d, "Left over", "story", estimate_hours=5, period_id=old)
    item(d, "Blocked", "story", estimate_hours=5, period_id=run)
    with d.c.session_factory() as db:
        for i in db.query(DiWorkItem).filter(DiWorkItem.project_id == d.ws):
            i.status = {"Done one": "done", "Blocked": "blocked"}.get(i.title, i.status)
        tid = db.get(Workspace, d.ws).tenant_id
        for env, st in (("staging", "succeeded"), ("staging", "failed"), ("production", "succeeded")):
            db.add(DiDeployment(tenant_id=tid, project_id=d.ws, environment=env, status=st))
        for n, (on, res) in enumerate(((a["id"], "passed"), (b["id"], "failed"), (None, None))):
            tc = DiTestCase(tenant_id=tid, project_id=d.ws, key=f"T{n}", title=f"T{n}", item_id=on)
            db.add(tc)
            db.flush()
            if res:
                db.add(DiTestRun(tenant_id=tid, project_id=d.ws, case_id=tc.id, result=res, executed_on=today))
        db.add(DiWorkItem(tenant_id=tid, project_id=d.ws, key="BUG-1", kind="bug", title="Bug", priority="high", period_id=run))
        db.commit()
    post(d, f"/items/{b['id']}/dependencies", {"to_item_id": c["id"], "kind": "depends_on"}, DEV, 201)
    post(d, f"/items/{a['id']}/worklogs", {"hours": 4, "on_date": today.isoformat(), "person": "asha"}, DEV, 201)
    post(d, f"/items/{c['id']}/worklogs", {"hours": 9, "on_date": today.isoformat(), "person": "asha"}, DEV, 201)      # 5 h estimated: over

    h = d.client.get("/api/organisation/delivery/home").json()
    p = next(x for x in h["projects"] if x["id"] == d.ws)["delivery"]
    assert p["qa"]["tests"] == {"passed": 1, "failed": 1, "blocked": 0, "skipped": 0, "not_run": 1} and p["qa"]["pass_rate"] == 0.5
    assert [c["result"] for c in p["qa"]["cases"]] == ["passed", "failed", "not_run"] and p["qa"]["cases"][0]["item_key"] == a["key"]
    assert [b["key"] for b in p["qa"]["bugs"]] == ["BUG-1"]
    assert p["qa"]["open_bugs"]["high"] == 1 and p["qa"]["uat"] == {"approved": 0, "pending": 0, "rejected": 0}
    assert p["open"] == 4 and p["blocked"] == 2 and p["at_risk"] == 1           # Blocked and Waits; Left over is in an ended sprint
    assert p["blocked_share"] == 0.5 and p["risk_share"] == 0.25
    assert p["sprint"]["name"] == "Run" and p["sprint"]["progress"] == 0.4 and p["sprint"]["days_left"] == 10
    assert p["quarter"]["name"] == "Now" and p["quarter"]["estimate_h"] == 30
    assert p["effort"] == {"estimate_h": 30, "spent_h": 13, "remaining_h": 15}
    ov = p["overrun"]
    assert (ov["items"], ov["hours"], ov["unexplained"], ov["reasons"]) == (1, 4, 1, [])
    assert ov["list"][0]["key"] == c["key"] and ov["list"][0]["over_h"] == 4 and ov["list"][0]["reasons"] == []
    assert p["deployments"]["succeeded"] == 2 and p["deployments"]["failed"] == 1
    per = {x["name"]: x for x in p["periods"]}
    assert set(per) == {"Now", "Old", "Run"} and per["Run"]["running"] and per["Now"]["running"] and not per["Old"]["running"]
    assert per["Old"]["at_risk"] == 1 and per["Run"]["blocked"] == 2 and per["Now"]["open"] == 4 and per["Run"]["qa"]["tests"]["not_run"] == 0 and per["Run"]["qa"]["tests"]["failed"] == 1 and per["Run"]["effort"]["spent_h"] == 4
    assert per["Run"]["deployments"]["succeeded"] == 2 and per["Old"]["deployments"]["succeeded"] == 0    # deployed today: in Run and Now only
    t = h["totals"]
    assert t["deploy_success"] == round(2 / 3, 3) and t["runs"]["requirements"] == {"running": 0, "waiting": 0, "failed": 0, "completed": 0}
    assert {e["environment"] for e in h["environments"]} == {"production", "staging"} and "blocked_share" in h["formulas"]
    assert all("runs" in x and "latest_run" in x for x in h["projects"])
    assert PM
