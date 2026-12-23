"""Sprint burndown and burn-up (advanced level). Deterministic, from the records.

For each working day of a sprint (Monday to Friday) up to today:

* scope: estimate of the items committed to the sprint (the top of each tree, as in hierarchy.rows_of); an item added after the
  sprint started (unplanned) counts from the day it was created;
* done: estimate of those items finished on or before that day (their done date; without one, the day they last changed);
* remaining: scope − done (the burndown line);
* spent: effort recorded on the items and their parts up to that day;
* ideal: the scope of the first day, falling in a straight line to zero on the last working day.

The burn-up shows scope and done together, so a growing scope is visible instead of hidden in a flat burndown.
"""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import hierarchy
from app.delivery.models import DiPeriod, DiWorkItem, DiWorklog


def _workdays(start: date, end: date) -> list[date]:
    out, d = [], start
    while d <= end:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def _below(n: dict) -> list[str]:
    out, todo = [], [n]
    while todo:
        x = todo.pop()
        out.append(x["id"])
        todo += x["children"]
    return out


def sprint(db: Session, tenant_id: str, project_id: str, per: DiPeriod, today: date | None = None) -> dict:
    if per.kind != "sprint":
        raise HTTPException(422, "A burndown is of a sprint.")
    if not per.starts_on or not per.ends_on or per.ends_on < per.starts_on:
        raise HTTPException(422, f"{per.name} needs a start and an end date for a burndown.")
    today = today or date.today()
    days = _workdays(per.starts_on, per.ends_on)
    if not days:
        raise HTTPException(422, f"{per.name} has no working days.")
    plan = hierarchy.plan(db, tenant_id, project_id)
    rows = hierarchy.rows_of(plan, "period_id", per.id)
    items = {i.id: i for i in db.scalars(select(DiWorkItem).where(DiWorkItem.id.in_([r["id"] for r in rows])))} if rows else {}
    ids = {r["id"]: _below(r) for r in rows}
    every = [x for v in ids.values() for x in v]
    logs: list[tuple[str, date, float]] = list(db.execute(select(DiWorklog.item_id, DiWorklog.on_date, DiWorklog.hours)
                                                          .where(DiWorklog.item_id.in_(every)))) if every else []
    owner = {x: top for top, v in ids.items() for x in v}
    guessed = []

    def added_on(r: dict) -> date:
        i = items.get(r["id"])
        if i is not None and i.unplanned and i.created_at:
            return max(i.created_at.date(), per.starts_on)
        return per.starts_on

    def finished_on(r: dict) -> date | None:
        if r["status"] != "done":
            return None
        i = items.get(r["id"])
        if i is None:
            return None
        if i.done_on:
            return i.done_on
        guessed.append(r["key"])
        return i.updated_at.date() if i.updated_at else today

    est = {r["id"]: r["estimate_h"] or 0 for r in rows}
    start_on = {r["id"]: added_on(r) for r in rows}
    done_on = {r["id"]: finished_on(r) for r in rows}
    committed = round(sum(est[k] for k in est if start_on[k] <= per.starts_on), 1)
    out = []
    n = len(days)
    for k, d in enumerate(days):
        ideal = round(committed * (1 - k / (n - 1)), 1) if n > 1 else 0.0
        if d > today:
            out.append({"date": d.isoformat(), "ideal": ideal, "scope": None, "done": None, "remaining": None, "spent": None})
            continue
        scope = sum(est[x] for x in est if start_on[x] <= d)
        done = sum(est[x] for x in est if done_on[x] and done_on[x] <= d and start_on[x] <= d)
        spent = sum(h for item_id, on, h in logs if on <= d and owner.get(item_id))
        out.append({"date": d.isoformat(), "ideal": ideal, "scope": round(scope, 1), "done": round(done, 1), "remaining": round(scope - done, 1),
                    "spent": round(spent, 1)})
    last = next((x for x in reversed(out) if x["remaining"] is not None), None)
    unest = [r["key"] for r in rows if r["estimate_h"] is None]
    limitations = []
    if unest:
        limitations.append(f"{len(unest)} item(s) have no estimate and count as 0 h: {', '.join(unest[:10])}.")
    if guessed:
        limitations.append(f"{len(set(guessed))} finished item(s) have no done date; the day they last changed is used: {', '.join(sorted(set(guessed))[:10])}.")
    if per.starts_on > today:
        limitations.append(f"{per.name} has not started yet; only the ideal line is drawn.")
    return {"period_id": per.id, "period": per.name, "status": per.status, "starts_on": per.starts_on.isoformat(), "ends_on": per.ends_on.isoformat(),
            "unit": "h", "committed_h": committed, "scope_h": last["scope"] if last else committed, "done_h": last["done"] if last else 0,
            "remaining_h": last["remaining"] if last else committed, "added_h": round((last["scope"] if last else committed) - committed, 1),
            "items": len(rows), "days": out, "limitations": limitations, "data_as_of": today.isoformat(),
            "formulas": {"scope": "estimate of the items of the sprint; an item added later counts from the day it was created",
                         "done": "estimate of the items finished by that day", "remaining": "scope − done",
                         "ideal": "scope of the first day, falling evenly to 0 on the last working day", "spent": "effort recorded up to that day"}}
