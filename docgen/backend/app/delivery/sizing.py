"""Versions of the sizing table, and baselines of what a quarter, sprint or release committed to.

* A sizing version is added whenever the table a project uses differs from its last version: after a calibration (with the
  decision), after a change of the setting, or when a person restores an older version (action sizing.restore, always approved).
* A baseline freezes the items of a period with their estimates at the moment of commitment (action baseline.freeze). Later the
  baseline is compared with what is in the period now: added, removed, re-estimated, delivered.
"""
from __future__ import annotations

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.delivery import config, governance, hierarchy
from app.delivery.models import DiBaseline, DiPeriod, DiSizingVersion
from app.pipeline.engine import audit


def _norm(t: dict) -> dict:
    return {k: float(v) for k, v in sorted((t or {}).items())}


def latest(db: Session, project_id: str) -> DiSizingVersion | None:
    return db.scalar(select(DiSizingVersion).where(DiSizingVersion.project_id == project_id).order_by(DiSizingVersion.version.desc()).limit(1))


def ensure(db: Session, tenant_id: str, project_id: str, actor: str, origin: str = "setting", reason: str = "", decision_id: str | None = None) -> DiSizingVersion:
    """The version of the table in use now; added when it differs from the last one."""
    table = _norm(config.value(db, tenant_id, project_id, "estimation.tshirt_hours"))
    last = latest(db, project_id)
    if last is not None and _norm(last.table) == table:
        return last
    v = DiSizingVersion(tenant_id=tenant_id, project_id=project_id, version=(last.version + 1) if last else 1, table=table,
                        origin=origin if last else "first", reason=reason, decision_id=decision_id, created_by=actor)
    db.add(v)
    db.flush()
    audit(db, "di.sizing.version", tenant_id=tenant_id, workspace_id=project_id, actor=actor, version=v.version, origin=v.origin, table=table)
    return v


def version_view(v: DiSizingVersion) -> dict:
    return {"id": v.id, "version": v.version, "table": v.table, "origin": v.origin, "reason": v.reason, "decision_id": v.decision_id,
            "by": v.created_by, "at": v.created_at.isoformat()}


def versions(db: Session, tenant_id: str, project_id: str, actor: str) -> list[dict]:
    ensure(db, tenant_id, project_id, actor)
    return [version_view(v) for v in db.scalars(select(DiSizingVersion).where(DiSizingVersion.project_id == project_id).order_by(DiSizingVersion.version.desc()))]


class Restore(BaseModel):
    version: int = Field(ge=1)


def _restore(ctx: governance.Context, payload: dict) -> dict:
    v = ctx.db.scalar(select(DiSizingVersion).where(DiSizingVersion.project_id == ctx.project_id, DiSizingVersion.version == payload["version"]))
    if v is None:
        raise governance.Stale("That version does not exist.")
    config.set_value(ctx.db, ctx.actor, ctx.tenant_id, "project", ctx.project_id, "estimation.tshirt_hours", v.table, False, ctx.project_id)
    new = ensure(ctx.db, ctx.tenant_id, ctx.project_id, ctx.actor, "restore", f"restored version {v.version}", ctx.decision_id)
    return {"restored": v.version, "now": new.version, "table": v.table}


governance.register(governance.Action("sizing.restore", "Go back to an earlier sizing table", "estimation", "estimation_approve", Restore, _restore,
                                      risk="high", always_approval=True))


# ------------------------------------------------------------------ baselines

def _field(p: DiPeriod) -> str:
    return {"quarter": "quarter_id", "release": "release_id"}.get(p.kind, "period_id")


def _snapshot(db: Session, tenant_id: str, project_id: str, p: DiPeriod) -> tuple[list[dict], dict]:
    plan = hierarchy.plan(db, tenant_id, project_id)
    f = _field(p)
    nodes = [n for n in hierarchy.walk(plan) if n[f] == p.id]
    ids = {n["id"] for n in nodes}
    top = [n for n in nodes if n["parent_id"] not in ids]
    items = [{"id": n["id"], "key": n["key"], "title": n["title"], "kind": n["kind"], "status": n["status"], "size": n["size"], "points": n["points"],
              "estimate_h": n["estimate_h"], "spent_h": n["spent_h"]} for n in top]
    totals = {"items": len(items), "estimate_h": round(sum(i["estimate_h"] or 0 for i in items), 1), "points": sum(i["points"] or 0 for i in items),
              "unestimated": sum(1 for i in items if i["estimate_h"] is None)}
    return items, totals


class Freeze(BaseModel):
    period_id: str
    name: str = Field(default="", max_length=160)


def _freeze(ctx: governance.Context, payload: dict) -> dict:
    db = ctx.db
    p = db.get(DiPeriod, payload["period_id"])
    if p is None or p.project_id != ctx.project_id:
        raise governance.Stale("The period is gone.")
    items, totals = _snapshot(db, ctx.tenant_id, ctx.project_id, p)
    n = db.scalar(select(func.count()).select_from(DiBaseline).where(DiBaseline.period_id == p.id)) or 0
    v = ensure(db, ctx.tenant_id, ctx.project_id, ctx.actor)
    b = DiBaseline(tenant_id=ctx.tenant_id, project_id=ctx.project_id, period_id=p.id, name=payload.get("name") or f"{p.name} baseline {n + 1}",
                   items=items, totals=totals, sizing_version=v.version, decision_id=ctx.decision_id, created_by=ctx.actor)
    db.add(b)
    db.flush()
    audit(db, "di.baseline.frozen", tenant_id=ctx.tenant_id, workspace_id=ctx.project_id, actor=ctx.actor, baseline=b.id, period=p.id, totals=totals)
    return {"baseline": b.name, **totals}


governance.register(governance.Action("baseline.freeze", "Freeze the committed scope and estimates of a period", "estimation", "delivery_approve",
                                      Freeze, _freeze, risk="medium", allow_auto=True))


def compare(db: Session, tenant_id: str, project_id: str, b: DiBaseline) -> dict:
    p = db.get(DiPeriod, b.period_id)
    now, totals = _snapshot(db, tenant_id, project_id, p)
    then = {i["id"]: i for i in b.items}
    cur = {i["id"]: i for i in now}
    added = [i for k, i in cur.items() if k not in then]
    removed = [i for k, i in then.items() if k not in cur]
    changed = [{"key": cur[k]["key"], "title": cur[k]["title"], "before_h": then[k]["estimate_h"], "now_h": cur[k]["estimate_h"]}
               for k in then if k in cur and (then[k]["estimate_h"] or 0) != (cur[k]["estimate_h"] or 0)]
    delivered = [i for i in now if i["status"] == "done" and i["id"] in then]
    base_h = b.totals.get("estimate_h") or 0
    done_h = sum(then[i["id"]]["estimate_h"] or 0 for i in delivered)
    return {"baseline": baseline_view(b), "now": totals, "added": added, "removed": removed, "re_estimated": changed,
            "delivered": len(delivered), "say_do": round(done_h / base_h, 3) if base_h else None,
            "scope_change_h": round(sum(i["estimate_h"] or 0 for i in added) - sum(i["estimate_h"] or 0 for i in removed), 1),
            "formula": "say/do = estimate of baseline items now done / estimate of the baseline"}


def baseline_view(b: DiBaseline) -> dict:
    return {"id": b.id, "period_id": b.period_id, "name": b.name, "totals": b.totals, "sizing_version": b.sizing_version, "decision_id": b.decision_id,
            "by": b.created_by, "at": b.created_at.isoformat(), "items": len(b.items)}
