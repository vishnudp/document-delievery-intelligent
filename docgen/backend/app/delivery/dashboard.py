"""The project dashboard on Overview: a few figures and charts read from the hub by fixed rules (no model).

* sprints: the last eight sprints by date, with the estimate committed to each and the estimate of what was finished in it;
* status: work items by status (cancelled left out);
* kinds: open items by kind;
* deployments: the last 30 days per environment, succeeded and failed;
* quality: the latest value of each quality measure;
* tiles: share of the scope done, open decisions, open bugs (critical and high), deployment success rate.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.delivery import hierarchy
from app.delivery.models import DiDecision, DiDeployment, DiPeriod, DiQualityMeasure, DiWorkItem, utcnow

ORDER = ["todo", "in_progress", "in_review", "qa", "uat", "blocked", "done"]


def dashboard(db: Session, tenant_id: str, project_id: str) -> dict:
    items = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.archived.is_(False))))
    live = [i for i in items if i.status != "cancelled"]
    status = Counter(i.status for i in live)
    kinds = Counter(i.kind for i in live if i.status != "done")
    plan = hierarchy.plan(db, tenant_id, project_id)
    sprints = sorted([p for p in db.scalars(select(DiPeriod).where(DiPeriod.project_id == project_id, DiPeriod.kind.in_(("sprint", "phase"))))
                      if p.status != "planned" or p.starts_on and p.starts_on <= date.today()], key=lambda p: (p.starts_on or date.max, p.name))[-8:]
    srows = []
    for s in sprints:
        rows = hierarchy.rows_of(plan, "period_id", s.id)
        srows.append({"id": s.id, "name": s.name, "status": s.status, "starts_on": s.starts_on.isoformat() if s.starts_on else None,
                      "committed_h": round(sum(r["estimate_h"] or 0 for r in rows), 1),
                      "done_h": round(sum(r["estimate_h"] or 0 for r in rows if r["status"] == "done"), 1),
                      "spent_h": round(sum(r["spent_h"] or 0 for r in rows), 1), "items": len(rows)})
    since = utcnow() - timedelta(days=30)
    deps = list(db.scalars(select(DiDeployment).where(DiDeployment.project_id == project_id, DiDeployment.deployed_at >= since)))
    envs: dict[str, dict] = {}
    for d in deps:
        e = envs.setdefault(d.environment, {"environment": d.environment, "succeeded": 0, "failed": 0})
        e["succeeded" if d.status == "succeeded" else "failed"] += 1
    latest: dict[str, DiQualityMeasure] = {}
    for m in db.scalars(select(DiQualityMeasure).where(DiQualityMeasure.project_id == project_id).order_by(DiQualityMeasure.measured_at)):
        latest[m.metric] = m
    scope_h = sum(i.estimate_hours or 0 for i in live if i.kind != "epic")
    done_h = sum(i.estimate_hours or 0 for i in live if i.kind != "epic" and i.status == "done")
    open_dec = db.scalar(select(func.count()).select_from(DiDecision).where(DiDecision.project_id == project_id, DiDecision.status.in_(("proposed", "recommended")))) or 0
    bad_bugs = sum(1 for i in live if i.kind == "bug" and i.status != "done" and i.priority in ("critical", "high"))
    ok = sum(e["succeeded"] for e in envs.values())
    return {
        "tiles": [{"key": "done", "label": "Scope done (by estimate)", "value": round(100 * done_h / scope_h) if scope_h else None, "unit": "%",
                   "note": f"{done_h:g} of {scope_h:g} h"},
                  {"key": "decisions", "label": "Decisions waiting", "value": open_dec, "unit": ""},
                  {"key": "bugs", "label": "Open critical and high bugs", "value": bad_bugs, "unit": ""},
                  {"key": "deploys", "label": "Deployments succeeded (30 days)", "value": round(100 * ok / len(deps)) if deps else None, "unit": "%",
                   "note": f"{ok} of {len(deps)}"}],
        "status": [{"status": s, "count": status[s]} for s in [*ORDER, *sorted(set(status) - set(ORDER))] if status.get(s)],
        "kinds": [{"kind": k, "count": n} for k, n in kinds.most_common()],
        "sprints": srows,
        "deployments": sorted(envs.values(), key=lambda e: e["environment"]),
        "quality": [{"metric": k, "value": m.value, "source": m.source, "at": m.measured_at.isoformat()} for k, m in sorted(latest.items())],
        "formulas": {"committed_h": "estimate of the items in the sprint now", "done_h": "estimate of the finished items in the sprint",
                     "done": "estimate of finished items / estimate of all items (epics and cancelled items left out)"},
    }
