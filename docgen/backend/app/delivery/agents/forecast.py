"""Delivery forecast: when the remaining work of a quarter, release or the whole project is likely to be done. Deterministic.

Velocity is the estimate of the work finished in each closed sprint (the last N, setting forecast.velocity_sprints). The
remaining hours of open work are divided by the average velocity, and by the best and worst sprint for a range. The result is
compared with the end of the quarter or release: green when it fits with a margin, amber when it is tight, red when it does not
fit, grey when there is not enough data (fewer than two closed sprints, or too much work without an estimate). Grey is said
openly instead of a colour that the data cannot carry.

Advanced level:
* Monte Carlo: many possible futures are drawn by picking, sprint after sprint, the velocity of one of the closed sprints at random
  (setting forecast.simulations, 2000; 0 switches it off). The share of futures finished by a date gives the likely range (50%, 85%
  and 95% sure) and the chance to be done by the end date. The draw is seeded from the inputs, so the same data gives the same answer.
* What-if per item and per person: take named items out of the open work, or change the time a person gives (−100% = leaves the
  project, +50% = half more) or add a person. A person's share of the velocity is their hours per day × allocation against the team's.
"""
from __future__ import annotations

import hashlib
import random
from datetime import date, datetime, timedelta, timezone

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.delivery import config, hierarchy
from app.delivery.agents.base import Agent, AgentContext, AgentResult, DataQuality, Evidence, Finding, Metric, Proposal, register
from app.delivery.models import DiPeriod, DiPerson

config.register(config.Key("forecast.velocity_sprints", "Closed sprints the velocity is taken from", "int", 3, ("platform", "tenant", "business_unit", "project"),
                           "Forecast", minimum=1, maximum=26, help="The forecast uses the average of the last this many closed sprints."))
config.register(config.Key("forecast.amber_margin", "Margin below which a forecast is amber", "float", 0.1, ("platform", "tenant", "business_unit", "project"),
                           "Forecast", minimum=0, maximum=1, help="0.1: finishing in the last 10% of the time left is amber."))


config.register(config.Key("forecast.simulations", "Simulated futures of the Monte Carlo forecast", "int", 2000, ("platform", "tenant", "business_unit", "project"),
                           "Forecast", minimum=0, maximum=20000, help="0 switches the Monte Carlo range off; the best, average and worst sprint stay."))


class PersonChange(BaseModel):
    person: str = Field(min_length=1, max_length=120)
    change_pct: float = Field(ge=-100, le=400)               # -100: leaves the project; 50: gives half more time; a new name: joins
    hours_per_day: float | None = Field(default=None, gt=0, le=24)    # for a person who joins; default 8


class Params(BaseModel):
    period_id: str | None = None      # a quarter or release; none: the whole project
    propose: bool = True
    add_hours: float = Field(default=0, ge=-100_000, le=100_000)      # what-if: work added (or, negative, taken out)
    velocity_factor: float = Field(default=1.0, gt=0, le=5)          # what-if: 1.2 = 20% more capacity, 0.8 = a fifth less
    without: list[str] = Field(default_factory=list, max_length=300)     # what-if: keys of items taken out
    people: list[PersonChange] = Field(default_factory=list, max_length=50)
    simulations: int | None = Field(default=None, ge=0, le=20000)        # none: setting forecast.simulations


def _percentile(xs: list[float], p: float) -> float:
    k = (len(xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def simulate(remaining: float, speeds: list[float], n: int, seed: str) -> list[float]:
    """Sprints needed in each of n futures, each sprint's velocity drawn from the closed sprints. Sorted, fractional."""
    rng = random.Random(int(hashlib.sha256(seed.encode()).hexdigest()[:16], 16))
    out = []
    for _ in range(n):
        left, k = remaining, 0.0
        while left > 1e-9 and k < 520:
            v = rng.choice(speeds)
            if v >= left:
                k += left / v
                left = 0
            else:
                left -= v
                k += 1
        out.append(k)
    return sorted(out)


class Forecast(Agent):
    key = "delivery_forecast"
    title = "Delivery forecast"
    module = "forecasting"
    description = "When the remaining work is likely to be done, from the velocity of closed sprints; green, amber, red or grey"
    Params = Params

    async def run(self, ctx: AgentContext, params: Params) -> AgentResult:
        db = ctx.db
        plan = hierarchy.plan(db, ctx.tenant_id, ctx.project_id)
        n_last = config.value(db, ctx.tenant_id, ctx.project_id, "forecast.velocity_sprints")
        margin = config.value(db, ctx.tenant_id, ctx.project_id, "forecast.amber_margin")
        floor = config.value(db, ctx.tenant_id, ctx.project_id, "data_quality.min_completeness")
        target = db.get(DiPeriod, params.period_id) if params.period_id else None
        sprints = [p for p in db.scalars(select(DiPeriod).where(DiPeriod.project_id == ctx.project_id, DiPeriod.kind == "sprint"))]
        closed = sorted([p for p in sprints if p.status == "closed" and p.ends_on], key=lambda p: p.ends_on)[-n_last:]
        velocity = []
        for p in closed:
            rows = hierarchy.rows_of(plan, "period_id", p.id)
            velocity.append((p, round(sum(r["estimate_h"] or 0 for r in rows if r["status"] == "done"), 1)))
        field = {"quarter": "quarter_id", "release": "release_id"}.get(target.kind if target else "", None)
        nodes = list(hierarchy.walk(plan))
        scope = [n for n in nodes if n["kind"] not in hierarchy.SPANS_SPRINTS and n["status"] not in hierarchy.CLOSED
                 and (field is None or n[field] == target.id)]
        ids = {n["id"] for n in scope}
        top = [n for n in scope if n["parent_id"] not in ids]          # count a story with its tasks once
        by_key = {n["key"].lower(): n for n in scope}
        by_id = {n["id"]: n for n in scope}
        chosen, not_open = {}, []
        for k in dict.fromkeys(x.strip().lower() for x in params.without if x.strip()):
            if k in by_key:
                chosen[by_key[k]["id"]] = by_key[k]
            else:
                not_open.append(k.upper())

        def inside_chosen(n: dict) -> bool:          # its parent (or theirs) is taken out too: counted with it
            p = by_id.get(n["parent_id"])
            while p is not None:
                if p["id"] in chosen:
                    return True
                p = by_id.get(p["parent_id"])
            return False
        taken = [n for n in chosen.values() if not inside_chosen(n)]
        cut_h = round(sum(n["remaining_h"] or 0 for n in taken), 1)
        remaining = round(max(sum(n["remaining_h"] or 0 for n in top) + params.add_hours - cut_h, 0), 1)
        team = {p.person.lower(): p for p in db.scalars(select(DiPerson).where(DiPerson.project_id == ctx.project_id, DiPerson.active.is_(True)))}
        per_day = sum(p.hours_per_day * p.allocation for p in team.values())
        people_note, delta = [], 0.0
        for ch in params.people:
            p = team.get(ch.person.strip().lower())
            base = p.hours_per_day * p.allocation if p else (ch.hours_per_day or 8)
            delta += base * ch.change_pct / 100
            people_note.append(f"{ch.person} {ch.change_pct:+g}%" + ("" if p else f" (joins, {base:g} h a day)"))
        people_factor = (per_day + delta) / per_day if params.people and per_day > 0 else 1.0
        people_factor = max(people_factor, 0.05)
        factor = params.velocity_factor * people_factor
        what_if = params.add_hours != 0 or params.velocity_factor != 1.0 or bool(params.without) or bool(params.people)
        unest = [n for n in top if n["estimate_h"] is None]
        share = 1 - len(unest) / len(top) if top else 1.0
        today = datetime.now(timezone.utc).date()
        res = AgentResult(data_as_of=datetime.now(timezone.utc).isoformat(), assumptions=[
            f"Velocity: estimate of the work done in each of the last {len(velocity)} closed sprint(s) (setting forecast.velocity_sprints).",
            "Remaining: remaining hours of open items, or their estimate less recorded effort.",
            "Future sprints are as long as the closed ones and the team stays the same.",
            "Work without an estimate is not in the remaining hours; it makes the forecast too early."],
            limitations=["Holidays, new people and scope that is not in the hub yet are not seen."])
        lens = [(p.ends_on - p.starts_on).days + 1 for p, _ in velocity if p.starts_on] or [14]
        sprint_days = round(sum(lens) / len(lens))
        speeds = [v * factor for _, v in velocity if v > 0]
        if what_if:
            parts = [f"{params.add_hours:+g} h of work", f"velocity × {params.velocity_factor:g}"]
            if taken:
                parts.append(f"{len(taken)} item(s) out ({', '.join(n['key'] for n in taken[:8])}, {cut_h:g} h)")
            if people_note:
                parts.append("people: " + ", ".join(people_note) + f" (velocity × {people_factor:.2f})")
            res.assumptions.insert(0, "What-if: " + "; ".join(parts) + ". Nothing is changed in the project.")
        if params.people and per_day <= 0:
            res.findings.append(Finding(statement="The team has no active people, so changes per person could not be weighed and were left out.", severity="warning"))
        if not_open:
            res.findings.append(Finding(statement=f"Not in the open work of this scope, so not taken out: {', '.join(not_open[:10])}.", severity="warning"))
        avg = sum(speeds) / len(speeds) if speeds else None
        start = max(today, max((p.ends_on for p in sprints if p.status in ("active", "closed") and p.ends_on), default=today))

        def finish(v):
            return None if not v else start + timedelta(days=round(remaining / v * sprint_days))
        likely, early, late = finish(avg), finish(max(speeds) if speeds else None), finish(min(speeds) if speeds else None)
        deadline = target.ends_on if target and target.ends_on else None
        if len(speeds) < 2 or share < floor:
            health, why = "grey", ("fewer than two closed sprints with finished work" if len(speeds) < 2 else f"only {share:.0%} of the open work is estimated")
        elif deadline is None:
            health, why = "grey", "there is no end date to compare with" if target else "no quarter or release chosen; the date is shown without a colour"
        elif late and late <= deadline:
            health, why = "green", "it fits even at the slowest sprint's pace"
        elif likely and likely <= deadline - timedelta(days=round((deadline - today).days * margin)):
            health, why = "green", "it fits at the average pace"
        elif likely and likely <= deadline:
            health, why = "amber", "it fits at the average pace, but only just"
        else:
            health, why = "red", "at the average pace it does not fit"
        res.metrics += [
            Metric(key="forecast.remaining_h", title="Remaining work", value=remaining, unit="h", inputs={"items": len(top), "unestimated": len(unest)}),
            Metric(key="forecast.velocity_h", title="Velocity", value=round(avg, 1) if avg else None, unit="h per sprint",
                   formula="average estimate of the work done per closed sprint", inputs={p.name: v for p, v in velocity}),
            Metric(key="forecast.sprints_left", title="Sprints of work left", value=round(remaining / avg, 1) if avg else None, unit="sprints",
                   formula="remaining / velocity", inputs={"sprint_days": sprint_days}),
            Metric(key="forecast.estimated_share", title="Open work estimated", value=round(share, 3), unit="share"),
            Metric(key="forecast.days_late", title="Days after the end date", value=(likely - deadline).days if likely and deadline else None, unit="days",
                   formula="likely finish - end of the quarter or release"),
        ]
        res.findings.append(Finding(statement=f"Health {health}: {why}.", severity={"green": "info", "amber": "warning", "red": "problem", "grey": "warning"}[health]))
        runs = params.simulations if params.simulations is not None else config.value(db, ctx.tenant_id, ctx.project_id, "forecast.simulations")
        mc = None
        if runs and len(speeds) >= 2 and remaining > 0:
            need = simulate(remaining, speeds, runs, f"{ctx.project_id}|{remaining}|{sorted(speeds)}|{runs}")
            at = lambda k: start + timedelta(days=round(k * sprint_days))  # noqa: E731
            p50, p85, p95 = (at(_percentile(need, q)) for q in (0.5, 0.85, 0.95))
            on_time = round(sum(1 for k in need if at(k) <= deadline) / len(need), 3) if deadline else None
            weeks: dict[str, int] = {}
            for k in need:
                d = at(k)
                wk = (d - timedelta(days=d.weekday())).isoformat()
                weeks[wk] = weeks.get(wk, 0) + 1
            mc = {"runs": runs, "p50": p50.isoformat(), "p85": p85.isoformat(), "p95": p95.isoformat(), "on_time": on_time,
                  "weeks": sorted(weeks.items())}
            res.metrics.append(Metric(key="forecast.monte_carlo", title="Done by (85% sure)", value=round(_percentile(need, 0.85), 2), unit="sprints",
                                      formula=f"{runs} simulated futures; each sprint's velocity drawn at random from the closed sprints", inputs=mc))
            if on_time is not None:
                res.metrics.append(Metric(key="forecast.on_time_probability", title="Chance to be done by the end date", value=on_time, unit="share",
                                          formula="futures finished by the end date / all futures", inputs={"deadline": deadline.isoformat()}))
            res.assumptions.append(f"Monte Carlo: {runs} futures; the past sprints are a fair sample of the coming ones (setting forecast.simulations).")
        if unest:
            res.findings.append(Finding(statement=f"{len(unest)} open item(s) have no estimate and are not counted.", severity="warning",
                                        evidence=[Evidence(ref=f"work_item:{n['id']}", text=f"{n['key']} {n['title'][:60]}") for n in unest[:20]]))
        res.data_quality = DataQuality(records=len(top), completeness=round(share, 3), sample_size=len(speeds),
                                       grade="unknown" if health == "grey" else "good" if share >= 0.9 else "fair")
        res.confidence = "insufficient" if health == "grey" and len(speeds) < 2 else "high" if len(speeds) >= 3 and share >= 0.9 else "medium" if len(speeds) >= 2 else "low"
        res.confidence_reason = f"{len(speeds)} closed sprint(s) with finished work; {share:.0%} of the open work estimated."
        scope_name = target.name if target else "the project"
        res.summary = (f"{scope_name}: {remaining:g} h of open work" + (f", about {remaining / avg:.1f} sprint(s) at {avg:.0f} h per sprint; likely done "
                       f"{likely.isoformat()} (between {early.isoformat()} and {late.isoformat()})" if avg else ", no velocity yet")
                       + (f"; end date {deadline.isoformat()}" if deadline else "") + f". Health {health}."
                       + (f" In {mc['runs']} simulated futures it is done by {mc['p50']} in half of them and by {mc['p85']} in 85%"
                          + (f"; {round(mc['on_time'] * 100)}% finish by the end date." if mc['on_time'] is not None else ".") if mc else ""))
        res.metrics.append(Metric(key="forecast.health", title="Health", value={"green": 3, "amber": 2, "red": 1, "grey": 0}[health], unit="3 green, 2 amber, 1 red, 0 grey",
                                  inputs={"health": health, "likely": likely.isoformat() if likely else None, "early": early.isoformat() if early else None,
                                          "late": late.isoformat() if late else None, "deadline": deadline.isoformat() if deadline else None}))
        if params.propose and not what_if and health == "red" and avg and deadline:
            fits = max((deadline - start).days, 0) / sprint_days * avg
            cut = round(remaining - fits, 1)
            res.proposals.append(Proposal(action="advice", title=f"{scope_name} does not fit: take out about {cut:g} h or add capacity",
                                          summary=f"At {avg:.0f} h per sprint, about {fits:.0f} h fit before {deadline.isoformat()}. Move lower-priority stories "
                                                  "to the next quarter or release, or add people (and their capacity) to the sprints.",
                                          payload={"kind": "forecast_red", "period": target.id if target else None, "cut_h": cut}, risk="high"))
        return res


register(Forecast())
