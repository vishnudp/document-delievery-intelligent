"""Cost, budget and margin of a project (phase 6). Behind its own permissions (finance_view, finance_manage).

Cost of effort = hours × the cost rate that held on the day: the rate of the person if there is one, else of their role in the
project's team, else the default rate (role and person empty). Project rates come before organisation rates. Revenue uses the
bill rate the same way, when one is set. Estimate at completion = cost so far + remaining hours × the average cost rate so far.
"""
from __future__ import annotations

from datetime import date

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.delivery import config, hierarchy
from app.delivery.models import DiPerson, DiRate, DiWorklog
from app.pipeline.engine import audit

config.register(config.Key("finance.budget", "Budget of the project", "float", 0, ("project",), "Finance", minimum=0, maximum=1e12,
                           help="0: no budget set. In the currency of finance.currency."))
config.register(config.Key("finance.currency", "Currency", "str", "INR", ("platform", "tenant", "business_unit", "project"), "Finance"))
config.register(config.Key("finance.amber_burn", "Budget used above which it is amber", "float", 0.85, ("platform", "tenant", "business_unit", "project"),
                           "Finance", minimum=0, maximum=2))


class RateIn(BaseModel):
    role: str = Field(default="", max_length=60)
    person: str = Field(default="", max_length=120)
    rate: float = Field(ge=0, le=1e7)
    bill_rate: float | None = Field(default=None, ge=0, le=1e7)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    valid_from: date


def save_rate(db: Session, tenant_id: str, project_id: str | None, actor: str, body: RateIn, r: DiRate | None = None) -> DiRate:
    if body.role and body.person:
        raise HTTPException(422, "A rate is for a role or for a person, not both.")
    if r is None:
        r = DiRate(tenant_id=tenant_id, project_id=project_id, created_by=actor)
        db.add(r)
    for k, v in body.model_dump().items():
        setattr(r, k, v.strip() if isinstance(v, str) else v)
    r.currency = r.currency.upper()
    db.flush()
    audit(db, "di.rate.saved", tenant_id=tenant_id, workspace_id=project_id, actor=actor, role=r.role, person=r.person, valid_from=str(r.valid_from))
    return r


def rate_view(r: DiRate) -> dict:
    return {"id": r.id, "project_id": r.project_id, "role": r.role, "person": r.person, "rate": r.rate, "bill_rate": r.bill_rate, "currency": r.currency,
            "valid_from": r.valid_from.isoformat(), "by": r.created_by}


def rates(db: Session, tenant_id: str, project_id: str | None) -> list[DiRate]:
    q = select(DiRate).where(DiRate.tenant_id == tenant_id)
    q = q.where(or_(DiRate.project_id.is_(None), DiRate.project_id == project_id)) if project_id else q.where(DiRate.project_id.is_(None))
    return list(db.scalars(q.order_by(DiRate.valid_from.desc())))


def _pick(all_rates: list[DiRate], person: str, role: str, on: date) -> DiRate | None:
    def best(match):
        c = [r for r in all_rates if match(r) and r.valid_from <= on]
        c.sort(key=lambda r: (r.project_id is not None, r.valid_from), reverse=True)     # project first, then latest
        return c[0] if c else None
    return best(lambda r: r.person == person) or (best(lambda r: r.role == role and not r.person) if role else None) \
        or best(lambda r: not r.role and not r.person)


def project_finance(db: Session, tenant_id: str, project_id: str) -> dict:
    all_rates = rates(db, tenant_id, project_id)
    roles = {p.person: p.role for p in db.scalars(select(DiPerson).where(DiPerson.project_id == project_id))}
    cost = revenue = hours = 0.0
    no_rate: dict[str, float] = {}
    by_person: dict[str, dict] = {}
    for wl in db.scalars(select(DiWorklog).where(DiWorklog.project_id == project_id)):
        r = _pick(all_rates, wl.person, roles.get(wl.person, ""), wl.on_date)
        hours += wl.hours
        if r is None:
            no_rate[wl.person] = no_rate.get(wl.person, 0) + wl.hours
            continue
        cost += wl.hours * r.rate
        revenue += wl.hours * (r.bill_rate or 0)
        p = by_person.setdefault(wl.person, {"person": wl.person, "role": roles.get(wl.person, ""), "hours": 0.0, "cost": 0.0})
        p["hours"] += wl.hours
        p["cost"] += wl.hours * r.rate
    plan = hierarchy.plan(db, tenant_id, project_id)
    remaining = sum(n["remaining_h"] or 0 for n in hierarchy.walk(plan) if n["parent_id"] is None and n["status"] not in hierarchy.CLOSED)
    priced = hours - sum(no_rate.values())
    avg = cost / priced if priced else None
    eac = round(cost + remaining * avg, 2) if avg is not None else None
    budget = config.value(db, tenant_id, project_id, "finance.budget") or None
    amber = config.value(db, tenant_id, project_id, "finance.amber_burn")
    burn = cost / budget if budget else None
    health = "grey" if budget is None or eac is None else "red" if eac > budget else "amber" if burn > amber or eac > budget * 0.95 else "green"
    return {"currency": config.value(db, tenant_id, project_id, "finance.currency"), "hours": round(hours, 1), "cost": round(cost, 2),
            "revenue": round(revenue, 2) or None, "margin": round((revenue - cost) / revenue, 3) if revenue else None, "budget": budget,
            "burn": round(burn, 3) if burn is not None else None, "remaining_h": round(remaining, 1), "avg_rate": round(avg, 2) if avg else None,
            "estimate_at_completion": eac, "health": health, "hours_without_rate": {k: round(v, 1) for k, v in no_rate.items()},
            "by_person": sorted(({**v, "hours": round(v["hours"], 1), "cost": round(v["cost"], 2)} for v in by_person.values()), key=lambda x: -x["cost"]),
            "formulas": {"cost": "Σ hours × cost rate on the day (person, else role, else default; project before organisation)",
                         "estimate_at_completion": "cost + remaining hours × average cost rate so far",
                         "margin": "(revenue − cost) / revenue, revenue = Σ hours × bill rate"}}
