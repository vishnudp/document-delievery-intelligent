"""Estimation over time: the editable estimate sheet, the history of estimates quarter by quarter, and the deviation report.

The sheet lists every item that is estimated, or should be, with its own figures (size, points, hours), the figures it started
with and the status of its sprint, so the estimate can be changed in place; a change goes through the item update, which records
the revision and asks for a reason once the item is committed.

History, per quarter: how many items were estimated, what they were first estimated at (the original, which never changes), what
they are estimated at now, and every re-estimate after that with its reason, so re-planning can be told from mis-estimation.

Deviation, per quarter, per T-shirt size and per item: effort against estimate for finished items (and for open items that
already took more than their estimate), as hours and as a share of the estimate, inside or outside the tolerance (setting
estimation.size_tolerance), with the variance reasons people gave. Formulas are returned with the figures.
"""
from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import config, estimates, hierarchy  # noqa: F401  (estimates registers the reason settings)
from app.delivery.models import DiEstimate, DiPeriod, DiVarianceReason, DiWorkItem

NO_QUARTER = "none"


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 1)


def _hours(e: DiEstimate | None) -> float | None:
    if e is None:
        return None
    return e.estimate_hours if e.estimate_hours is not None else e.size_hours


def _quarters(db: Session, project_id: str) -> tuple[list[DiPeriod], dict[str, DiPeriod]]:
    periods = list(db.scalars(select(DiPeriod).where(DiPeriod.project_id == project_id)))
    by_id = {p.id: p for p in periods}
    qs = sorted([p for p in periods if p.kind == "quarter"], key=lambda p: (p.starts_on or date.max, p.name))
    return qs, by_id


def _quarter_of(n: dict, periods: dict[str, DiPeriod]) -> str:
    if n.get("quarter_id"):
        return n["quarter_id"]
    p = periods.get(n.get("period_id") or "")
    seen = set()
    while p is not None and p.id not in seen:
        seen.add(p.id)
        if p.kind == "quarter":
            return p.id
        p = periods.get(p.parent_id or "")
    return NO_QUARTER


def _estimates(db: Session, project_id: str) -> dict[str, list[DiEstimate]]:
    out: dict[str, list[DiEstimate]] = defaultdict(list)
    for e in db.scalars(select(DiEstimate).where(DiEstimate.project_id == project_id).order_by(DiEstimate.created_at, DiEstimate.id)):
        out[e.item_id].append(e)
    return out


def sheet(db: Session, tenant_id: str, project_id: str) -> dict:
    """Every item with its own estimate figures, ready to be changed in place."""
    plan = hierarchy.plan(db, tenant_id, project_id)
    qs, periods = _quarters(db, project_id)
    items = {i.id: i for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.archived.is_(False)))}
    hist = _estimates(db, project_id)
    rows = []
    for n in hierarchy.walk(plan):
        i = items.get(n["id"])
        if i is None:
            continue
        h = hist.get(i.id, [])
        sprint = periods.get(i.period_id or "")
        q = _quarter_of(n, periods)
        rows.append({"id": i.id, "key": i.key, "title": i.title, "kind": i.kind, "status": i.status, "assignee": i.assignee,
                     "quarter_id": q, "quarter": periods[q].name if q in periods else None, "sprint_id": i.period_id, "sprint": sprint.name if sprint else None,
                     "sprint_status": sprint.status if sprint else None, "committed": bool(sprint and sprint.status in ("active", "closed")),
                     "tshirt_size": i.tshirt_size or "", "story_points": i.story_points, "estimate_hours": i.estimate_hours, "revision": i.revision,
                     "size_h": n["size_h"], "size_table": n.get("size_table"),
                     "estimate_h": n["estimate_h"], "basis": n["basis"], "spent_h": n["spent_h"], "has_parts": n["children_total"] > 0,
                     "original_h": _r(_hours(h[0])) if h else None, "revisions": max(len(h) - 1, 0)})
    order = [q.id for q in qs] + [NO_QUARTER]
    rows.sort(key=lambda r: order.index(r["quarter_id"]) if r["quarter_id"] in order else len(order))
    return {"items": rows, "sizes": config.value(db, tenant_id, project_id, "estimation.tshirt_hours") or {},
            "quarters": [{"id": q.id, "name": q.name, "status": q.status} for q in qs],
            "revision_reasons": config.value(db, tenant_id, project_id, "estimation.revision_reasons") or [],
            "variance_reasons": config.value(db, tenant_id, project_id, "estimation.variance_reasons") or []}


def history(db: Session, tenant_id: str, project_id: str) -> dict:
    """Estimates quarter by quarter: first estimate, estimate now, and each re-estimate with its reason."""
    plan = hierarchy.plan(db, tenant_id, project_id)
    qs, periods = _quarters(db, project_id)
    nodes = {n["id"]: n for n in hierarchy.walk(plan)}
    hist = _estimates(db, project_id)
    groups: dict[str, dict] = {}
    for q in [*qs, None]:
        qid = q.id if q else NO_QUARTER
        groups[qid] = {"quarter_id": qid, "quarter": q.name if q else "Not in a quarter", "status": q.status if q else "", "items": 0, "estimated": 0,
                       "original_h": 0.0, "current_h": 0.0, "revisions": 0, "committed_revisions": 0, "revised_items": 0, "increased": 0, "decreased": 0,
                       "reasons": Counter(), "changes": []}
    for item_id, es in hist.items():
        n = nodes.get(item_id)
        if n is None:
            continue
        g = groups[_quarter_of(n, periods)]
        g["items"] += 1
        first, last = _hours(es[0]), _hours(es[-1])
        if first is not None:
            g["estimated"] += 1
            g["original_h"] += first
        if last is not None:
            g["current_h"] += last
        revs = es[1:]
        if revs:
            g["revised_items"] += 1
            if first is not None and last is not None and last != first:
                g["increased" if last > first else "decreased"] += 1
        prev = es[0]
        for e in revs:
            g["revisions"] += 1
            if e.period_status in ("active", "closed"):
                g["committed_revisions"] += 1
            g["reasons"][e.reason or "refinement"] += 1
            g["changes"].append({"item_id": item_id, "key": n["key"], "title": n["title"], "at": e.created_at.isoformat(), "by": e.created_by,
                                 "from": {"size": prev.tshirt_size or None, "points": prev.story_points, "hours": _r(_hours(prev))},
                                 "to": {"size": e.tshirt_size or None, "points": e.story_points, "hours": _r(_hours(e))},
                                 "change_h": _r(_hours(e) - _hours(prev)) if _hours(e) is not None and _hours(prev) is not None else None,
                                 "reason": e.reason or "refinement", "note": e.note, "sprint_status": e.period_status or "not committed"})
            prev = e
    out = []
    for g in groups.values():
        if g["quarter_id"] == NO_QUARTER and not g["items"]:
            continue
        o, c = round(g["original_h"], 1), round(g["current_h"], 1)
        g.update(original_h=o, current_h=c, change_h=round(c - o, 1), change=round(c / o - 1, 3) if o else None,
                 reasons=[{"reason": k, "count": v} for k, v in g["reasons"].most_common()], changes=sorted(g["changes"], key=lambda x: x["at"]))
        out.append(g)
    return {"quarters": out, "formulas": {"original_h": "sum of the first estimate of each item (hours, or the size's hours when no hours were given)",
                                          "current_h": "sum of the latest estimate of each item", "change": "current / original − 1",
                                          "committed_revisions": "re-estimates made while the item's sprint was running or closed"}}


def deviation(db: Session, tenant_id: str, project_id: str) -> dict:
    """Effort against estimate, by quarter, by size and by item."""
    plan = hierarchy.plan(db, tenant_id, project_id)
    tol: float = config.value(db, tenant_id, project_id, "estimation.size_tolerance")
    qs, periods = _quarters(db, project_id)
    hist = _estimates(db, project_id)
    reasons: dict[str, list[DiVarianceReason]] = defaultdict(list)
    for v in db.scalars(select(DiVarianceReason).where(DiVarianceReason.project_id == project_id).order_by(DiVarianceReason.created_at)):
        reasons[v.item_id].append(v)
    nodes = {n["id"]: n for n in hierarchy.walk(plan)}
    rows = []
    for n in nodes.values():
        if n["kind"] in hierarchy.SPANS_SPRINTS or n["estimate_h"] is None or not n["estimate_h"]:
            continue
        parent = nodes.get(n["parent_id"]) if n["parent_id"] else None
        if parent is not None and parent["kind"] not in hierarchy.SPANS_SPRINTS and parent["estimate_h"]:
            continue                       # counted with its parent, as in the plan's roll-up
        spent = n["spent_h"] or 0.0
        done = n["status"] == "done"
        if not done and spent <= n["estimate_h"]:
            continue                       # open and not over yet: nothing to say
        es = hist.get(n["id"], [])
        dev_h = spent - n["estimate_h"]
        share = dev_h / n["estimate_h"]
        q = _quarter_of(n, periods)
        rows.append({"id": n["id"], "key": n["key"], "title": n["title"], "kind": n["kind"], "status": n["status"], "assignee": n["assignee"],
                     "quarter_id": q, "quarter": periods[q].name if q in periods else "Not in a quarter", "sprint": n["sprint"], "size": n["size"],
                     "original_h": _r(_hours(es[0])) if es else None, "estimate_h": n["estimate_h"], "spent_h": _r(spent), "deviation_h": _r(dev_h),
                     "deviation": round(share, 3), "within": abs(share) <= tol, "finished": done,
                     "direction": "over" if share > tol else "under" if share < -tol else "within", "revisions": max(len(es) - 1, 0),
                     "variance_reasons": [{"category": v.category, "hours": v.hours, "note": v.note} for v in reasons.get(n["id"], [])],
                     "explained": bool(reasons.get(n["id"]))})

    def summary(rs: list[dict]) -> dict:
        fin = [r for r in rs if r["finished"]]
        e = sum(r["estimate_h"] for r in fin)
        s = sum(r["spent_h"] for r in fin)
        cats = Counter(v["category"] for r in rs for v in r["variance_reasons"])
        return {"finished": len(fin), "open_over": len(rs) - len(fin), "estimate_h": round(e, 1), "spent_h": round(s, 1), "deviation_h": round(s - e, 1),
                "deviation": round(s / e - 1, 3) if e else None, "within": sum(1 for r in fin if r["within"]),
                "within_share": round(sum(1 for r in fin if r["within"]) / len(fin), 3) if fin else None,
                "over": sum(1 for r in rs if r["direction"] == "over"), "under": sum(1 for r in fin if r["direction"] == "under"),
                "unexplained": sum(1 for r in rs if not r["within"] and not r["explained"]),
                "reasons": [{"reason": k, "count": v} for k, v in cats.most_common()]}

    order = [q.id for q in qs] + [NO_QUARTER]
    by_q = [{"quarter_id": qid, "quarter": periods[qid].name if qid in periods else "Not in a quarter",
             "status": periods[qid].status if qid in periods else "", **summary([r for r in rows if r["quarter_id"] == qid])}
            for qid in order if qid != NO_QUARTER or any(r["quarter_id"] == NO_QUARTER for r in rows)]
    sizes = config.value(db, tenant_id, project_id, "estimation.tshirt_hours") or {}
    by_size = [{"size": s, "table_h": sizes.get(s), **summary([r for r in rows if (r["size"] or "") == s])}
               for s in [*sizes, ""] if any((r["size"] or "") == s for r in rows)]
    rows.sort(key=lambda r: (order.index(r["quarter_id"]), -abs(r["deviation"])))
    return {"tolerance": tol, "overall": summary(rows), "quarters": by_q, "sizes": by_size, "items": rows,
            "formulas": {"deviation_h": "effort − estimate (effort of the item and its parts)", "deviation": "effort / estimate − 1",
                         "within": f"|deviation| ≤ tolerance ({round(tol * 100)}%, setting estimation.size_tolerance)",
                         "unexplained": "outside the tolerance and no variance reason given",
                         "counted": "finished items with an estimate, and open items whose effort already passed their estimate; "
                                    "a task is counted with its story when the story has an estimate"}}


def _reason(v: dict) -> str:
    return v["category"] if v["hours"] is None else f"{v['category']} ({v['hours']:g} h)"


def deviation_csv(d: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Quarter", "Item", "Title", "Kind", "Status", "Sprint", "Size", "Original h", "Estimate h", "Effort h", "Deviation h", "Deviation %",
                "Within tolerance", "Re-estimates", "Variance reasons"])
    for r in d["items"]:
        w.writerow([r["quarter"], r["key"], r["title"], r["kind"], r["status"], r["sprint"] or "", r["size"] or "", r["original_h"] if r["original_h"] is not None else "",
                    r["estimate_h"], r["spent_h"], r["deviation_h"], round(r["deviation"] * 100), "yes" if r["within"] else "no", r["revisions"],
                    "; ".join(_reason(v) for v in r["variance_reasons"])])
    return buf.getvalue()
