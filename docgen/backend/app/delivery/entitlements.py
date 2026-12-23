"""Plans and what an organisation has bought. Kept apart from switching a module on (app/delivery/config.py) and from permissions.

An organisation without an entitlement row may use every module that is built, as before plans existed: nothing that worked stops.
With a row, it may use the modules of its plan, plus extra_modules, minus removed_modules, until valid_until.
"""
from __future__ import annotations

from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery.models import DiEntitlement, DiPlan, utcnow
from app.delivery.modules import BY_KEY

# Offered when the platform has no plans yet. They are rows like any other: change or delete them in the app.
STARTER_PLANS = [
    ("basic", "Basic", ["delivery", "spreadsheets", "estimation", "documents"]),
    ("professional", "Professional", ["delivery", "spreadsheets", "ticketing", "estimation", "forecasting", "qa", "uat", "release", "documents"]),
    ("enterprise", "Enterprise", list(BY_KEY)),
]


def modules_of(db: Session, tenant_id: str, today: date | None = None) -> set[str] | None:
    """None: no restriction."""
    e = db.get(DiEntitlement, tenant_id)
    if e is None:
        return None
    if e.valid_until and e.valid_until < (today or date.today()):
        return set()
    plan = db.get(DiPlan, e.plan_key) if e.plan_key else None
    return (set(plan.modules if plan else []) | set(e.extra_modules or [])) - set(e.removed_modules or [])


def includes(db: Session, tenant_id: str, module: str) -> bool:
    have = modules_of(db, tenant_id)
    return have is None or module in have


def describe(db: Session, tenant_id: str) -> dict:
    e = db.get(DiEntitlement, tenant_id)
    have = modules_of(db, tenant_id)
    return {"restricted": e is not None, "plan": e.plan_key if e else None, "extra_modules": e.extra_modules if e else [],
            "removed_modules": e.removed_modules if e else [], "valid_until": e.valid_until.isoformat() if e and e.valid_until else None,
            "modules": sorted(have) if have is not None else sorted(BY_KEY)}


def plans(db: Session) -> list[dict]:
    return [{"key": p.key, "title": p.title, "modules": p.modules, "limits": p.limits} for p in db.scalars(select(DiPlan).order_by(DiPlan.key))]


def ensure_starter_plans(db: Session) -> None:
    if db.scalar(select(DiPlan.key).limit(1)) is None:
        for key, title, mods in STARTER_PLANS:
            db.add(DiPlan(key=key, title=title, modules=mods))
        db.flush()


def _known(mods: list[str]) -> list[str]:
    if unknown := [m for m in mods if m not in BY_KEY]:
        raise HTTPException(422, f"There is no module called {unknown[0]}.")
    return sorted(set(mods))


def save_plan(db: Session, key: str, title: str, mods: list[str], limits: dict | None = None) -> DiPlan:
    p = db.get(DiPlan, key) or DiPlan(key=key)
    p.title, p.modules, p.limits = title, _known(mods), limits or {}
    db.add(p)
    db.flush()
    return p


def set_entitlement(db: Session, actor: str, tenant_id: str, plan_key: str | None, extra: list[str], removed: list[str],
                    valid_until: date | None, unrestricted: bool = False) -> None:
    e = db.get(DiEntitlement, tenant_id)
    if unrestricted:
        if e is not None:
            db.delete(e)
        db.flush()
        return
    if plan_key and db.get(DiPlan, plan_key) is None:
        raise HTTPException(404, "Plan not found.")
    e = e or DiEntitlement(tenant_id=tenant_id)
    e.plan_key, e.extra_modules, e.removed_modules, e.valid_until = plan_key, _known(extra), _known(removed), valid_until
    e.set_by, e.set_at = actor, utcnow()
    db.add(e)
    db.flush()
