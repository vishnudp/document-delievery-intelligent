"""What the planning insights share: choosing the sprint a report is about, the people of the project and the items with their parents."""
from __future__ import annotations

from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery.models import DiPeriod, DiPerson, DiWorkItem

DONE = ("done", "cancelled")
L = ("platform", "tenant", "business_unit", "project")


def sprints(db: Session, project_id: str) -> list[DiPeriod]:
    return list(db.scalars(select(DiPeriod).where(DiPeriod.project_id == project_id, DiPeriod.kind == "sprint")
                          .order_by(DiPeriod.starts_on, DiPeriod.name)))


def running(rows: list[DiPeriod], today: date) -> DiPeriod | None:
    return (next((p for p in rows if p.status == "active"), None)
            or next((p for p in rows if p.status != "closed" and p.starts_on and p.ends_on and p.starts_on <= today <= p.ends_on), None))


def next_planned(rows: list[DiPeriod], today: date) -> DiPeriod | None:
    planned = [p for p in rows if p.status == "planned"]
    return next((p for p in planned if p.starts_on and p.starts_on >= today), None) or (planned[0] if planned else None)


def last_closed(rows: list[DiPeriod]) -> DiPeriod | None:
    closed = [p for p in rows if p.status == "closed"]
    return max(closed, key=lambda p: (p.ends_on or date.min, p.name)) if closed else None


def pick(db: Session, project_id: str, period_id: str | None, today: date, order: tuple[str, ...]) -> DiPeriod | None:
    """The sprint asked for (404 when it is not a sprint of the project), else the first that exists of `order`
    (next = the next planned sprint, running = the running one, closed = the last closed one, any = the latest). None: no sprint."""
    if period_id:
        p = db.get(DiPeriod, period_id)
        if p is None or p.project_id != project_id:
            raise HTTPException(404, "Sprint not found.")
        return p
    rows = sprints(db, project_id)
    for o in order:
        p = {"next": lambda: next_planned(rows, today), "running": lambda: running(rows, today), "closed": lambda: last_closed(rows),
             "any": lambda: rows[-1] if rows else None}[o]()
        if p is not None:
            return p
    return None


def people(db: Session, project_id: str, active: bool = True) -> list[DiPerson]:
    sel = select(DiPerson).where(DiPerson.project_id == project_id)
    if active:
        sel = sel.where(DiPerson.active.is_(True))
    return list(db.scalars(sel.order_by(DiPerson.person)))


def all_items(db: Session, project_id: str) -> dict[str, DiWorkItem]:
    return {i.id: i for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.archived.is_(False)))}


def epic_of(items: dict[str, DiWorkItem], i: DiWorkItem) -> DiWorkItem | None:
    """The epic (or feature) above an item, following its parents."""
    x, hops = items.get(i.parent_id or ""), 0
    while x is not None and hops < 10:
        if x.kind in ("epic", "feature"):
            return x
        x, hops = items.get(x.parent_id or ""), hops + 1
    return None


def period_label(p: DiPeriod | None) -> str:
    return p.name if p is not None else "the backlog"
