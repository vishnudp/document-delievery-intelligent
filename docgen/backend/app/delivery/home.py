"""The home page figures: the state of every part of the platform across the projects a person may see. Read only, no model.

Each project gives:

* requirement and documentation runs, by state (running, waiting for a person, failed, completed);
* the running quarter and sprint, with the estimate planned in them and the share of it finished;
* effort: estimate, effort logged and remaining;
* deployments of the last 30 days, by status and environment;
* the same figures for each quarter and sprint (deployments: those made between its dates), so the page can be narrowed to one;
* blockers: open items that are blocked, or that wait on an item not finished (a "blocks" or "depends on" link);
* at risk: open items past their due date, or still open in a sprint that has ended;
* overrun: items whose effort went past their estimate (the Plan page's deviation report), how many have no reason recorded yet,
  and the reasons given;
* QA: the latest result of each test case (passed, failed, blocked, skipped, not run yet), open bugs by priority, UAT sign-offs;
* the latest forecast health (green, amber, red) and the decisions waiting.

The running period is the one marked active; else the one whose dates hold today; else, for a quarter, the parent of the running
sprint. Epics are left out of hours (their stories carry them) and cancelled items are left out everywhere.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.delivery import estimation_report, hierarchy, modules
from app.delivery.hierarchy import SPANS_SPRINTS
from app.delivery.models import (DiAgentRun, DiDecision, DiDependency, DiDeployment, DiPeriod, DiTestCase, DiTestRun, DiUatSignoff, DiWorkItem,
                                 utcnow)
from app.models import PipelineRun, StageRun, Workspace
from app.roles import can, roles_of

RUN_STATES = ["running", "waiting", "failed", "completed"]
LIST = 50                       # items over their estimate listed per project and period
TEST_RESULTS = ["passed", "failed", "blocked", "skipped", "not_run"]
BUG_PRIORITY = ["critical", "high", "medium", "low", "none"]
FORMULAS = {
    "blocked_share": "open items blocked, or waiting on an unfinished item / open items",
    "risk_share": "open items past their due date, or open in a sprint that has ended / open items",
    "progress": "estimate of the finished items / estimate of all items in the period, as on the Plan page (epics left out of a quarter or sprint)",
    "overrun": "items whose effort passed their estimate by more than the tolerance (Plan, Estimation, Deviation report); unexplained: no reason recorded",
    "effort": "as on the Plan page: estimate from hours, else size, else the sum of the parts; effort and remaining roll up to the parent",
    "deploy_success": "deployments succeeded / all deployments of the last 30 days",
    "pass_rate": "test cases whose latest run passed / those whose latest run passed or failed",
}


def _run_state(stages: list[StageRun], status: str) -> str:
    if status == "completed":
        return "completed"
    s = {x.status for x in stages}
    if "awaiting_review" in s:
        return "waiting"
    if "failed" in s or status in ("failed", "timed_out"):
        return "failed"
    return "running"


def _running(periods: list[DiPeriod], kind: str, today: date, child: DiPeriod | None = None) -> DiPeriod | None:
    of = [p for p in periods if p.kind == kind]
    return (next((p for p in of if p.status == "active"), None)
            or next((p for p in of if p.starts_on and p.ends_on and p.starts_on <= today <= p.ends_on), None)
            or (next((p for p in of if child and p.id == child.parent_id), None)))


def _scope(items: list[DiWorkItem], waits: set[str], ended: set[str], nodes: dict[str, dict], today: date, tests: dict[str, list[dict]],
           whole: bool = False) -> dict:
    """Figures of a set of items: the whole project, a quarter or a sprint. tests: item id (or "" for a case on no item) -> its test cases
    with their latest result.

    Hours follow the Plan page (app/delivery/hierarchy.py): an item's estimate is its own hours, else the hours of its size, else the sum of
    its parts; effort logged and remaining roll up to the parent. So only the top of each tree in the set is counted. For a quarter or
    sprint, epics are left out (they span sprints; their stories count), as on the Plan page."""
    open_ = [i for i in items if i.status != "done"]
    blocked = sum(1 for i in open_ if i.status == "blocked" or i.id in waits)
    late = sum(1 for i in open_ if (i.due_on and i.due_on < today) or i.period_id in ended)
    ids_ = {i.id for i in items if whole or i.kind not in SPANS_SPRINTS}
    tops = [nodes[i] for i in ids_ if i in nodes and nodes[i]["parent_id"] not in ids_ and nodes[i]["status"] != "cancelled"]
    est = sum(n["estimate_h"] or 0 for n in tops)
    done = sum(n["estimate_h"] or 0 for n in tops if n["status"] == "done")
    ids = {i.id for i in items} | ({""} if whole else set())
    cases = [c for k, cs in tests.items() if k in ids for c in cs]
    results = Counter(c["result"] for c in cases)
    bug_rows = sorted((i for i in open_ if i.kind == "bug"), key=lambda i: (BUG_PRIORITY.index(i.priority) if i.priority in BUG_PRIORITY else 4, i.key))
    bugs = Counter((i.priority or "none") for i in open_ if i.kind == "bug")
    return {"items": len(items), "open": len(open_), "done": len(items) - len(open_), "by_status": dict(Counter(i.status for i in items)),
            "blocked": blocked, "at_risk": late,
            "blocked_share": round(blocked / len(open_), 3) if open_ else None, "risk_share": round(late / len(open_), 3) if open_ else None,
            "qa": {"tests": {k: results.get(k, 0) for k in TEST_RESULTS}, "open_bugs": {k: bugs.get(k, 0) for k in BUG_PRIORITY},
                   "pass_rate": round(results["passed"] / (results["passed"] + results["failed"]), 3) if results["passed"] + results["failed"] else None,
                   # the lists behind the figures, for the home page's popups (at most LIST of each)
                   "cases": sorted(cases, key=lambda c: (TEST_RESULTS.index(c["result"]) if c["result"] in TEST_RESULTS else 9, c["key"]))[:LIST * 4],
                   "bugs": [{"id": i.id, "key": i.key, "title": i.title, "priority": i.priority or "none", "status": i.status, "assignee": i.assignee}
                            for i in bug_rows[:LIST]]},
            "estimate_h": round(est, 1), "done_h": round(done, 1), "progress": round(done / est, 3) if est else None,
            "unestimated": sum(1 for n in tops if n["estimate_h"] is None),
            "effort": {"estimate_h": round(est, 1), "spent_h": round(sum(n["spent_h"] or 0 for n in tops), 1),
                       "remaining_h": round(sum(n["remaining_h"] or 0 for n in tops), 1)}}


def _overrun(rows: list[dict], ids: set[str]) -> dict:
    """Items over their estimate (beyond the tolerance), from estimation_report.deviation, limited to a set of items."""
    over = [r for r in rows if r["id"] in ids and r["direction"] == "over"]
    cats = Counter(v["category"] for r in over for v in r["variance_reasons"])
    over.sort(key=lambda r: (r["explained"], -r["deviation_h"]))         # without a reason first, then the largest
    return {"items": len(over), "hours": round(sum(r["deviation_h"] for r in over), 1), "unexplained": sum(1 for r in over if not r["explained"]),
            "reasons": [{"reason": k, "count": n} for k, n in cats.most_common(5)],
            "list": [{"id": r["id"], "key": r["key"], "title": r["title"], "kind": r["kind"], "status": r["status"], "sprint": r["sprint"],
                      "estimate_h": r["estimate_h"], "spent_h": r["spent_h"], "over_h": r["deviation_h"], "over": r["deviation"],
                      "reasons": [{"reason": v["category"], "hours": v["hours"], "note": v["note"]} for v in r["variance_reasons"]]} for r in over[:LIST]]}


def _deploys(deps: list[DiDeployment]) -> dict:
    envs: dict[str, Counter] = defaultdict(Counter)
    last: dict[str, DiDeployment] = {}
    for d in sorted(deps, key=lambda d: d.deployed_at):
        envs[d.environment][d.status if d.status in ("succeeded", "failed", "rolled_back") else "failed"] += 1
        last[d.environment] = d
    return {k: sum(c[k] for c in envs.values()) for k in ("succeeded", "failed", "rolled_back")} | {
        "environments": [{"environment": e, "succeeded": c["succeeded"], "failed": c["failed"], "rolled_back": c["rolled_back"],
                          "last_status": last[e].status, "last_version": last[e].version or "", "last_at": last[e].deployed_at.isoformat()}
                         for e, c in sorted(envs.items())]}


def _delivery(db: Session, ws: Workspace, today: date) -> dict:
    items = [i for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == ws.id, DiWorkItem.archived.is_(False))) if i.status != "cancelled"]
    by_id = {i.id: i for i in items}
    nodes = {n["id"]: n for n in hierarchy.walk(hierarchy.plan(db, ws.tenant_id, ws.id))}
    periods = sorted(db.scalars(select(DiPeriod).where(DiPeriod.project_id == ws.id, DiPeriod.kind.in_(("quarter", "sprint")))),
                     key=lambda p: (p.starts_on or date.max, p.name))
    ended = {p.id for p in periods if p.kind == "sprint" and (p.status == "closed" or p.ends_on and p.ends_on < today)}
    waits: set[str] = set()
    for d in db.scalars(select(DiDependency).where(DiDependency.project_id == ws.id, DiDependency.kind.in_(("blocks", "depends_on")))):
        first, then = (d.from_item_id, d.to_item_id) if d.kind == "blocks" else (d.to_item_id, d.from_item_id)
        if first in by_id and by_id[first].status != "done":
            waits.add(then)
    tests: dict[str, list[dict]] = defaultdict(list)
    latest: dict[str, DiTestRun] = {}
    for r in db.scalars(select(DiTestRun).where(DiTestRun.project_id == ws.id).order_by(DiTestRun.executed_on, DiTestRun.created_at)):
        latest[r.case_id] = r
    for c in db.scalars(select(DiTestCase).where(DiTestCase.project_id == ws.id, DiTestCase.archived.is_(False))):
        run = latest.get(c.id)
        item = by_id.get(c.item_id) if c.item_id else None
        tests[c.item_id or ""].append({"id": c.id, "key": c.key, "title": c.title, "result": run.result if run else "not_run",
                                       "on": run.executed_on.isoformat() if run else None, "environment": run.environment if run else None,
                                       "item_id": item.id if item else None, "item_key": item.key if item else None,
                                       "defect_id": run.defect_id if run else None,
                                       "defect_key": by_id[run.defect_id].key if run and run.defect_id in by_id else None})
    uat = Counter(db.scalars(select(DiUatSignoff.status).where(DiUatSignoff.project_id == ws.id)))
    sprint = _running(periods, "sprint", today)
    quarter = _running(periods, "quarter", today, sprint)
    deps = list(db.scalars(select(DiDeployment).where(DiDeployment.project_id == ws.id)))
    since = utcnow() - timedelta(days=30)

    def members(p: DiPeriod) -> list[DiWorkItem]:
        if p.kind == "sprint":
            return [i for i in items if i.period_id == p.id]
        sprints = {s.id for s in periods if s.parent_id == p.id}
        return [i for i in items if i.quarter_id == p.id or i.period_id in sprints]

    def in_dates(p: DiPeriod) -> list[DiDeployment]:
        if not p.starts_on:
            return []
        return [d for d in deps if p.starts_on <= d.deployed_at.date() <= (p.ends_on or today)]

    rows = [{"id": p.id, "kind": p.kind, "name": p.name, "parent_id": p.parent_id, "status": p.status,
             "starts_on": p.starts_on.isoformat() if p.starts_on else None, "ends_on": p.ends_on.isoformat() if p.ends_on else None,
             "days_left": (p.ends_on - today).days if p.ends_on and p.ends_on >= today else None,
             "running": p is quarter or p is sprint, **_scope(members(p), waits, ended, nodes, today, tests), "deployments": _deploys(in_dates(p))}
            for p in periods]
    fc = db.scalar(select(DiAgentRun).where(DiAgentRun.project_id == ws.id, DiAgentRun.agent == "delivery_forecast", DiAgentRun.status == "succeeded")
                   .order_by(DiAgentRun.created_at.desc()).limit(1))
    fh = next((m for m in ((fc.output or {}).get("metrics") or []) if m.get("key") == "forecast.health"), None) if fc else None
    whole = _scope(items, waits, ended, nodes, today, tests, whole=True)
    dev = estimation_report.deviation(db, ws.tenant_id, ws.id)["items"]
    whole["overrun"] = _overrun(dev, {i.id for i in items})
    for r, p in zip(rows, periods):
        r["overrun"] = _overrun(dev, {i.id for i in members(p)})
    whole["qa"]["uat"] = {k: uat.get(k, 0) for k in ("approved", "pending", "rejected")}
    return {
        **whole,
        "quarter": next((r for r in rows if quarter and r["id"] == quarter.id), None),
        "sprint": next((r for r in rows if sprint and r["id"] == sprint.id), None),
        "periods": rows,
        "deployments": _deploys([d for d in deps if d.deployed_at >= since]),
        "forecast": (fh or {}).get("inputs", {}).get("health") if fh else None,
        "forecast_at": fc.created_at.isoformat() if fc else None,
        "decisions_waiting": db.scalar(select(func.count()).select_from(DiDecision).where(
            DiDecision.project_id == ws.id, DiDecision.status.in_(("proposed", "recommended", "deferred")))) or 0,
    }


def home(db: Session, settings, tenant_id: str, user: str, admin: bool) -> dict:
    today = date.today()
    projects = []
    runs_total = {k: Counter() for k in ("requirements", "documentation")}
    for ws in db.scalars(select(Workspace).where(Workspace.tenant_id == tenant_id).order_by(Workspace.name)):
        if not admin and not roles_of(db, ws.id, user):
            continue
        runs = {k: Counter() for k in ("requirements", "documentation")}
        latest: dict[str, dict] = {}
        for r in db.scalars(select(PipelineRun).where(PipelineRun.workspace_id == ws.id).order_by(PipelineRun.created_at)):
            k = r.kind if r.kind in runs else "documentation"
            state = _run_state(list(r.stages), r.status)
            runs[k][state] += 1
            runs_total[k][state] += 1
            latest[k] = {"id": r.id, "state": state, "at": r.created_at.isoformat()}
        on = modules.state(db, settings, tenant_id, ws.id, "delivery").on and (admin or "delivery_work" in can(db, ws.id, user))
        projects.append({"id": ws.id, "name": ws.name, "runs": {k: dict(v) for k, v in runs.items()}, "latest_run": latest,
                         "delivery": _delivery(db, ws, today) if on else None})

    deliv = [p["delivery"] for p in projects if p["delivery"]]
    open_ = sum(d["open"] for d in deliv)
    deps = [d["deployments"] for d in deliv]
    ran = sum(x["succeeded"] + x["failed"] + x["rolled_back"] for x in deps)
    envs: dict[str, Counter] = defaultdict(Counter)
    for d in deps:
        for e in d["environments"]:
            for k in ("succeeded", "failed", "rolled_back"):
                envs[e["environment"]][k] += e[k]
    return {
        "as_of": today.isoformat(),
        "totals": {
            "projects": len(projects), "delivery_projects": len(deliv), "items": sum(d["items"] for d in deliv), "open": open_,
            "blocked": sum(d["blocked"] for d in deliv), "at_risk": sum(d["at_risk"] for d in deliv),
            "blocked_share": round(sum(d["blocked"] for d in deliv) / open_, 3) if open_ else None,
            "risk_share": round(sum(d["at_risk"] for d in deliv) / open_, 3) if open_ else None,
            "decisions_waiting": sum(d["decisions_waiting"] for d in deliv),
            "estimate_h": round(sum(d["effort"]["estimate_h"] for d in deliv), 1), "spent_h": round(sum(d["effort"]["spent_h"] for d in deliv), 1),
            "remaining_h": round(sum(d["effort"]["remaining_h"] for d in deliv), 1),
            "deployments": ran, "deploy_success": round(sum(x["succeeded"] for x in deps) / ran, 3) if ran else None,
            "forecast": dict(Counter(d["forecast"] or "none" for d in deliv)),
            "runs": {k: {s: v.get(s, 0) for s in RUN_STATES} for k, v in runs_total.items()},
        },
        "environments": [{"environment": e, **{k: c[k] for k in ("succeeded", "failed", "rolled_back")}} for e, c in sorted(envs.items())],
        "projects": projects,
        "formulas": FORMULAS,
    }
