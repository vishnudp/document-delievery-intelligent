"""The history of estimates, and why effort differed from them.

The first estimate of an item is its original and is never changed. A later change of size, points or hours is a revision that
points to the one before. Once an item is committed (its sprint or phase is active or closed), a revision needs a reason, so
that estimate against actual can tell re-planning from mis-estimation. The item itself keeps only the current figures.

Variance reasons say why effort differed from the estimate, in the organisation's categories (setting estimation.variance_reasons).
"""
from __future__ import annotations

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import config
from app.delivery.models import DiEstimate, DiPeriod, DiVarianceReason, DiWorkItem
from app.pipeline.engine import audit

config.register(config.Key("estimation.revision_reasons", "Reasons for changing a committed estimate", "list",
                           ["scope_change", "requirement_clarified", "underestimated", "overestimated", "technical_discovery", "dependency", "split_or_merged", "other"],
                           group="Estimation", help="Asked when the estimate of an item in an active or closed sprint changes."))
config.register(config.Key("estimation.variance_reasons", "Reasons why effort differed from the estimate", "list",
                           ["scope_change", "requirement_unclear", "technical_complexity", "rework", "defects", "dependency_delay", "environment_issue",
                            "skill_gap", "estimation_error", "other"], group="Estimation"))
FIELDS = ("tshirt_size", "story_points", "estimate_hours")


def _period_status(db: Session, i: DiWorkItem) -> str:
    p = db.get(DiPeriod, i.period_id) if i.period_id else None
    return p.status if p else ""


def latest(db: Session, item_id: str) -> DiEstimate | None:
    return db.scalar(select(DiEstimate).where(DiEstimate.item_id == item_id).order_by(DiEstimate.created_at.desc(), DiEstimate.id.desc()).limit(1))


def committed(db: Session, i: DiWorkItem) -> bool:
    return _period_status(db, i) in ("active", "closed")


def check_reason(db: Session, i: DiWorkItem, data: dict, reason: str | None) -> None:
    """Refuse a change of a committed estimate without a reason from the list."""
    if not any(f in data and data[f] != getattr(i, f) for f in FIELDS):
        return
    if latest(db, i.id) is None or not committed(db, i):
        return
    allowed = config.value(db, i.tenant_id, i.project_id, "estimation.revision_reasons")
    if not reason:
        raise HTTPException(422, f"{i.key} is committed in a running or closed sprint: say why its estimate changes ({', '.join(allowed)}).")
    if reason not in allowed:
        raise HTTPException(422, f"Reason {reason!r} is not one of {', '.join(allowed)} (setting estimation.revision_reasons).")


def record(db: Session, i: DiWorkItem, actor: str, reason: str = "", note: str = "", source: str = "native") -> DiEstimate | None:
    """Store the item's current figures as the original or as a revision. Nothing is stored when nothing changed."""
    before = latest(db, i.id)
    now = (i.tshirt_size or "", i.story_points, i.estimate_hours)
    if before is not None and (before.tshirt_size or "", before.story_points, before.estimate_hours) == now:
        return None
    if before is None and not now[0] and now[1] is None and now[2] is None:
        return None
    from app.delivery.sizes import sizer
    size_h, _ = sizer(db, i.tenant_id, i.project_id).hours(now[0], i.kind, i.assignee)
    e = DiEstimate(tenant_id=i.tenant_id, project_id=i.project_id, item_id=i.id, kind="original" if before is None else "revision",
                   tshirt_size=now[0], story_points=now[1], estimate_hours=now[2], size_hours=size_h,
                   previous_id=before.id if before else None, reason=reason or ("" if before is None else "refinement"), note=note[:2000],
                   period_status=_period_status(db, i), source=source, created_by=actor)
    db.add(e)
    db.flush()
    return e


def view(e: DiEstimate) -> dict:
    return {"id": e.id, "kind": e.kind, "tshirt_size": e.tshirt_size or None, "story_points": e.story_points, "estimate_hours": e.estimate_hours,
            "size_hours": e.size_hours, "reason": e.reason, "note": e.note, "period_status": e.period_status, "source": e.source,
            "by": e.created_by, "at": e.created_at.isoformat()}


def history(db: Session, item_id: str) -> list[dict]:
    return [view(e) for e in db.scalars(select(DiEstimate).where(DiEstimate.item_id == item_id).order_by(DiEstimate.created_at, DiEstimate.id))]


def originals(db: Session, project_id: str) -> dict[str, DiEstimate]:
    return {e.item_id: e for e in db.scalars(select(DiEstimate).where(DiEstimate.project_id == project_id, DiEstimate.kind == "original"))}


# ------------------------------------------------------------------ variance reasons

class VarianceIn(BaseModel):
    category: str = Field(min_length=1, max_length=40)
    hours: float | None = Field(default=None, ge=0, le=100_000)
    note: str = Field(default="", max_length=4000)


def add_variance(db: Session, i: DiWorkItem, actor: str, body: VarianceIn) -> DiVarianceReason:
    allowed = config.value(db, i.tenant_id, i.project_id, "estimation.variance_reasons")
    if body.category not in allowed:
        raise HTTPException(422, f"Choose one of {', '.join(allowed)} (setting estimation.variance_reasons).")
    v = DiVarianceReason(tenant_id=i.tenant_id, project_id=i.project_id, item_id=i.id, category=body.category, hours=body.hours, note=body.note,
                         created_by=actor)
    db.add(v)
    db.flush()
    audit(db, "di.variance.added", tenant_id=i.tenant_id, workspace_id=i.project_id, actor=actor, item=i.key, category=body.category)
    return v


def variance_view(v: DiVarianceReason) -> dict:
    return {"id": v.id, "category": v.category, "hours": v.hours, "note": v.note, "by": v.created_by, "at": v.created_at.isoformat()}
