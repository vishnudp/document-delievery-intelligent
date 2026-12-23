"""Delivery Intelligence: the industry hierarchy (quarter → sprint, epic → story → task), the estimate roll-up, the planning and
review agents, the standard workflows that ask for a period, and calibration of T-shirt sizes, which always needs approval."""
from __future__ import annotations

import pytest

from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: F401  (di is a fixture)


def get(d, path):
    r = d.client.get(f"{d.base}{path}")
    assert r.status_code == 200, r.text
    return r.json()


def patch(d, path, body, user="local-user", status=200):
    r = d.client.patch(f"{d.base}{path}", json=body, headers={"X-User": user})
    assert r.status_code == status, (path, r.status_code, r.text)
    return r.json()


def period(d, **b):
    return post(d, "/periods", b, user=PM, status=201).json()["id"]


def item(d, title, kind, parent=None, status=201, **more):
    r = post(d, "/items", {"title": title, "kind": kind, "parent_id": parent, **more}, user=DEV)
    assert r.status_code == status, (title, r.status_code, r.text)
    return r.json() if status == 201 else r.json()["detail"]


@pytest.fixture
def plan(di):  # noqa: F811
    d = di
    d.q = period(d, kind="quarter", name="Q1", starts_on="2026-01-01", ends_on="2026-03-31")
    d.q2 = period(d, kind="quarter", name="Q2", starts_on="2026-04-01", ends_on="2026-06-30")
    d.s1 = period(d, kind="sprint", name="S1", parent_id=d.q, starts_on="2026-01-05", ends_on="2026-01-30", capacity_hours=40)
    d.s2 = period(d, kind="sprint", name="S2", parent_id=d.q, starts_on="2026-02-02", ends_on="2026-02-27", capacity_hours=40)
    d.s3 = period(d, kind="sprint", name="S3", parent_id=d.q2, starts_on="2026-04-06", ends_on="2026-04-30", capacity_hours=40)
    return d


def test_periods_nest_as_in_the_industry(plan):
    d = plan
    r = post(d, "/periods", {"kind": "release", "name": "R", "parent_id": d.s1}, user=PM)
    assert r.status_code == 422
    r = post(d, "/periods", {"kind": "sprint", "name": "S9", "parent_id": d.q, "starts_on": "2026-03-20", "ends_on": "2026-04-10"}, user=PM)
    assert r.status_code == 422 and "within Q1" in r.json()["detail"]
    r = post(d, "/periods", {"kind": "quarter", "name": "Q9", "parent_id": d.q}, user=PM)
    assert r.status_code == 422


def test_items_nest_and_follow_their_parent(plan):
    d = plan
    assert "spans sprints" in item(d, "Epic in a sprint", "epic", period_id=d.s1, status=422)
    e = item(d, "Sign-in", "epic", tshirt_size="L", quarter_id=d.q)
    assert "belong to a story" in item(d, "Task under an epic", "task", e["id"], status=422)
    s = item(d, "OTP", "story", e["id"], tshirt_size="M", period_id=d.s1)
    assert s["quarter_id"] == d.q                                  # from the sprint (and the epic)
    t = item(d, "Service", "task", s["id"], estimate_hours=8)
    assert (t["period_id"], t["quarter_id"]) == (d.s1, d.q)        # a task is in its story's sprint
    assert "planned with its story" in item(d, "Elsewhere", "task", s["id"], period_id=d.s2, status=422)
    done = item(d, "Done part", "task", s["id"], estimate_hours=2, status=201)
    patch(d, f"/items/{done['id']}", {"status": "done"})
    # a story whose sprint changes (both sprints planned) takes its open tasks along; finished work stays where it was done
    patch(d, f"/items/{s['id']}", {"period_id": d.s2})
    assert get(d, f"/items/{t['id']}")["period_id"] == d.s2
    assert get(d, f"/items/{done['id']}")["period_id"] == d.s1
    # no circles, no story under a task
    r = d.client.patch(f"{d.base}/items/{e['id']}", json={"parent_id": s["id"]})
    assert r.status_code == 422
    assert "belong to a epic" in item(d, "Story under a task", "story", t["id"], status=422)
    # quarter must be a quarter, and agree with the sprint
    assert item(d, "Wrong quarter", "story", period_id=d.s1, quarter_id=d.q2, status=422)


def test_estimates_roll_up_and_sizes_are_compared_with_their_parts(plan):
    d = plan
    e = item(d, "Payments", "epic", tshirt_size="L", quarter_id=d.q)                # L = 40 h by default
    s1 = item(d, "Gateway", "story", e["id"], tshirt_size="M", period_id=d.s1)       # M = 16 h, its tasks say 30
    item(d, "Bank API", "task", s1["id"], estimate_hours=20)
    t2 = item(d, "Tests", "task", s1["id"], estimate_hours=10)
    item(d, "Receipts", "story", e["id"], estimate_hours=6, period_id=d.s1)
    item(d, "Loose", "story", period_id=d.s1)                                      # no epic, no estimate
    post(d, f"/items/{t2['id']}/worklogs", {"hours": 7, "on_date": "2026-01-10", "category": "manual_qa"}, user=DEV, status=201)
    p = get(d, "/plan")
    epic = next(n for n in p["epics"] if n["id"] == e["id"])
    gateway = next(c for c in epic["children"] if c["id"] == s1["id"])
    assert (gateway["estimate_h"], gateway["basis"], gateway["size_h"]) == (30, "parts", 16)
    assert "parts_over" in gateway["flags"]
    assert (epic["estimate_h"], epic["size_h"], epic["spent_qa_h"]) == (36, 40, 7)
    q = next(b for b in p["quarters"] if b["period"]["id"] == d.q)
    sprint = next(s for s in q["sprints"] if s["period"]["id"] == d.s1)
    assert sprint["totals"]["committed_h"] == 36 and sprint["totals"]["unestimated"] == 1 and sprint["totals"]["load"] == 0.9
    assert [r["title"] for r in sprint["items"]] == ["Gateway", "Receipts", "Loose"]   # tasks sit under their story, epics are not in a sprint
    assert q["epic_size_h"] == 40 and q["capacity_h"] == 80


def test_scope_changes_move_stories_not_epics_or_tasks_and_keep_the_quarter(plan):
    d = plan
    e = item(d, "E", "epic", quarter_id=d.q)
    s = item(d, "S", "story", e["id"], estimate_hours=5, period_id=d.s2)
    t = item(d, "T", "task", s["id"], estimate_hours=5)
    patch(d, f"/periods/{d.s2}", {"status": "active"}, user=PM)
    for x, why in ((e, "epic"), (t, "parent")):
        r = post(d, "/decisions", {"action": "work.scope_change", "title": "Move it", "payload": {"period_id": d.s2, "remove": [x["id"]]}}, user=DEV)
        assert r.status_code == 422 and why in r.json()["detail"]
    dec = post(d, "/decisions", {"action": "work.scope_change", "title": "Move S to Q2", "payload": {"period_id": d.s2, "remove": [s["id"]], "move_removed_to": d.s3}},
               user=DEV, status=201).json()
    post(d, f"/decisions/{dec['id']}/decide", {"verdict": "approve"}, status=200)
    moved = get(d, f"/items/{s['id']}")
    assert (moved["period_id"], moved["quarter_id"]) == (d.s3, d.q2)
    assert get(d, f"/items/{t['id']}")["period_id"] == d.s3
    names = [i["title"] for i in get(d, f"/items?free_of=sprint")["items"]]
    assert "E" not in names and "T" not in names


def test_the_sizing_table_is_a_checked_map(plan):
    d = plan
    r = d.client.put(f"{d.base}/config/estimation.tshirt_hours", json={"value": {"S": "eight"}})
    assert r.status_code == 422
    r = d.client.put(f"{d.base}/config/estimation.tshirt_hours", json={"value": {"S": 6, "M": 12}})
    assert r.status_code == 200
    assert get(d, "/plan")["sizes"] == {"S": 6, "M": 12}


def test_sprint_planning_asks_for_a_sprint_checks_capacity_and_waits_for_a_person(plan):
    d = plan
    r = post(d, "/workflows/runs", {"workflow": "sprint_planning"}, user=PM)
    assert r.status_code == 422 and "sprint" in r.json()["detail"]
    r = post(d, "/workflows/runs", {"workflow": "sprint_planning", "period_id": d.q}, user=PM)
    assert r.status_code == 422 and "quarter" in r.json()["detail"]
    item(d, "Big", "story", estimate_hours=50, period_id=d.s1)
    run = post(d, "/workflows/runs", {"workflow": "sprint_planning", "period_id": d.s1}, user=PM, status=201).json()
    assert run["status"] == "waiting" and run["context"]["metrics"]["plan.load"] == 1.25
    assert "plan.load" in run["history"][-2]["text"] or "Waiting" in run["history"][-1]["text"]
    ds = get(d, "/decisions")["decisions"]
    assert any(x["action"] == "advice" and "Take about 10" in x["title"] for x in ds)       # the over-commitment as advice
    assert any(x["action"] == "workflow.continue" and "plan.load" in x["title"] for x in ds)


def test_sprint_review_closes_the_sprint_only_when_a_person_approves(plan):
    d = plan
    s = item(d, "Done story", "story", tshirt_size="S", period_id=d.s1)
    patch(d, f"/items/{s['id']}", {"status": "done"})
    post(d, f"/items/{s['id']}/worklogs", {"hours": 8, "on_date": "2026-01-10", "category": "development"}, user=DEV, status=201)
    left = item(d, "Open story", "story", estimate_hours=2, period_id=d.s1)
    run = post(d, "/workflows/runs", {"workflow": "sprint_review", "period_id": d.s1}, user=PM, status=201).json()
    assert run["status"] == "waiting"                     # completion 8 of 10 h is enough; it waits at closing
    dec = next(x for x in get(d, "/decisions")["decisions"] if x["action"] == "period.close")
    assert next(p for p in get(d, "/periods")["periods"] if p["id"] == d.s1)["status"] != "closed"
    post(d, f"/decisions/{dec['id']}/decide", {"verdict": "approve"}, status=200)
    assert next(p for p in get(d, "/periods")["periods"] if p["id"] == d.s1)["status"] == "closed"
    assert get(d, f"/items/{left['id']}")["period_id"] is None
    assert get(d, "/workflows")["runs"][0]["status"] == "succeeded"


def _finished(d, size, hours, n):
    for k in range(n):
        s = item(d, f"{size} {k}", "story", tshirt_size=size)
        patch(d, f"/items/{s['id']}", {"status": "done"})
        post(d, f"/items/{s['id']}/worklogs", {"hours": hours, "on_date": "2026-01-10", "category": "development"}, user=DEV, status=201)


def test_estimation_review_proposes_a_calibration_that_needs_estimation_approval(plan):
    d = plan
    assert d.client.put(f"{d.base}/config/module.estimation.enabled", json={"value": True}).status_code == 200
    _finished(d, "M", 24, 4)          # M is 16 h in the table; finished M work took 24 h
    _finished(d, "S", 8, 4)
    run = post(d, "/agents/estimation_review/runs", {"params": {}}, user=DEV, status=201).json()
    metrics = {m["key"]: m["value"] for m in run["output"]["metrics"]}
    assert metrics["estimation.sizes_off"] == 1 and metrics["estimation.size.M"] == 24
    dec = next(x for x in get(d, "/decisions")["decisions"] if x["action"] == "estimation.calibrate")
    assert dec["status"] == "proposed" and dec["payload"]["sizes"]["M"] == 24 and dec["payload"]["sizes"]["S"] == 8
    r = post(d, f"/decisions/{dec['id']}/decide", {"verdict": "approve"}, user=PM)
    assert r.status_code == 403                           # a project manager may not change the sizing model
    post(d, f"/decisions/{dec['id']}/decide", {"verdict": "approve"}, status=200)
    assert get(d, "/plan")["sizes"]["M"] == 24


def test_a_calibration_is_stale_when_the_table_changed_meanwhile(plan):
    d = plan
    assert d.client.put(f"{d.base}/config/module.estimation.enabled", json={"value": True}).status_code == 200
    _finished(d, "M", 24, 4)
    _finished(d, "S", 8, 4)           # at least data_quality.min_sample (8) finished items, or nothing is proposed
    post(d, "/agents/estimation_review/runs", {"params": {}}, user=DEV, status=201)
    dec = next(x for x in get(d, "/decisions")["decisions"] if x["action"] == "estimation.calibrate")
    assert d.client.put(f"{d.base}/config/estimation.tshirt_hours", json={"value": {"S": 8, "M": 20}}).status_code == 200
    out = post(d, f"/decisions/{dec['id']}/decide", {"verdict": "approve"}, status=200).json()
    assert out["status"] == "failed" and get(d, "/plan")["sizes"]["M"] == 20


def test_quarter_planning_asks_when_epics_are_not_sized(plan):
    d = plan
    item(d, "Sized", "epic", tshirt_size="M", quarter_id=d.q2)
    item(d, "Unsized", "epic", quarter_id=d.q2)
    for k in range(8):
        item(d, f"Story {k}", "story", estimate_hours=4, period_id=d.s3, assignee="dev")
    run = post(d, "/workflows/runs", {"workflow": "quarter_planning", "period_id": d.q2}, user=PM, status=201).json()
    assert run["status"] == "waiting" and run["context"]["metrics"]["plan.estimated_share"] == 0.5
    assert any("plan.estimated_share" in x["title"] for x in get(d, "/decisions")["decisions"])
