"""Project Data Health: how far the hub's records of a project can be trusted, and why. Deterministic; no model.

The score is an average of five checks with fixed weights, each shown with its formula and the records behind it. Below the
configured sample size the result is "insufficient data" with no score, because a score from a handful of records misleads.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel
from sqlalchemy import select

from app.delivery import config
from app.delivery.agents.base import Agent, AgentContext, AgentResult, DataQuality, Evidence, Finding, Metric, Proposal, register
from app.delivery.models import DiDependency, DiWorkItem, DiWorklog

WEIGHTS = {"completeness": 0.35, "actuals": 0.2, "freshness": 0.2, "duplicates": 0.15, "dependencies": 0.1}
ESTIMATED_KINDS = ("story", "task", "bug", "subtask", "requirement", "spike", "support")
CLOSED = ("done", "cancelled")


class Params(BaseModel):
    period_id: str | None = None
    propose: bool = True


def pct(v: float) -> str:
    """A share as a whole percent, rounded half up exactly as the pages do (Math.round(v * 100)), so the big figure, the sentence and the
    assistant say the same number. Pass the stored (rounded) metric value, not the raw score."""
    return f"{math.floor(v * 100 + 0.5)}%"


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def _ev(items, n=20) -> list[Evidence]:
    return [Evidence(ref=f"work_item:{i.id}", text=f"{i.key} {i.title[:80]}") for i in items[:n]]


class DataHealth(Agent):
    key = "data_health"
    title = "Project data health"
    module = "delivery"
    description = "Completeness, actual effort, freshness, duplicates and dependencies of the project's records"
    Params = Params

    async def run(self, ctx: AgentContext, params: Params) -> AgentResult:
        db = ctx.db
        q = select(DiWorkItem).where(DiWorkItem.project_id == ctx.project_id, DiWorkItem.archived.is_(False))
        if params.period_id:
            q = q.where((DiWorkItem.period_id == params.period_id) | (DiWorkItem.quarter_id == params.period_id) | (DiWorkItem.release_id == params.period_id))
        items = list(db.scalars(q))
        min_sample = config.value(db, ctx.tenant_id, ctx.project_id, "data_quality.min_sample")
        stale_days = config.value(db, ctx.tenant_id, ctx.project_id, "data_quality.stale_days")
        floor = config.value(db, ctx.tenant_id, ctx.project_id, "data_quality.min_completeness")
        now = datetime.now(timezone.utc)
        res = AgentResult(data_as_of=now.isoformat(), assumptions=[
            "An item counts as estimated when it has story points, a T-shirt size or hours.",
            "An item counts as planned when it belongs to a sprint, phase, quarter or release.",
            f"Open items not changed for {stale_days} days count as stale (setting data_quality.stale_days).",
            "Epics are not expected to carry their own estimate or effort.",
        ], limitations=["Conflicts between sources are counted from phase 2, when imports exist; until then the count is 0.",
                        "Only records in the hub are checked; what was never entered cannot be detected."])
        if not items:
            res.summary = "There are no work items yet, so nothing can be said about the data."
            res.confidence_reason = "No records."
            return res

        # 1 completeness of the fields that analyses need
        missing: dict[str, list] = {"assignee": [], "estimate": [], "plan": []}
        checks = filled = 0
        for i in items:
            needs_est = i.kind in ESTIMATED_KINDS
            fields = {"assignee": bool(i.assignee) or i.status in ("todo", "cancelled"), "plan": bool(i.period_id or i.quarter_id or i.release_id)}
            if needs_est:
                fields["estimate"] = i.story_points is not None or bool(i.tshirt_size) or i.estimate_hours is not None
            for f, ok in fields.items():
                checks += 1
                filled += ok
                if not ok:
                    missing[f].append(i)
        completeness = filled / checks if checks else 1.0

        # 2 actual effort for finished work
        done = [i for i in items if i.status == "done" and i.kind != "epic"]
        logged = set(db.scalars(select(DiWorklog.item_id).where(DiWorklog.project_id == ctx.project_id).distinct()))
        parent_of = dict(db.execute(select(DiWorkItem.id, DiWorkItem.parent_id).where(DiWorkItem.project_id == ctx.project_id)).all())
        for iid in list(logged):            # effort recorded on a task counts for its story and epic too
            seen = set()
            while (iid := parent_of.get(iid)) and iid not in seen:
                seen.add(iid)
                logged.add(iid)
        no_actuals = [i for i in done if i.id not in logged]
        actuals = 1 - len(no_actuals) / len(done) if done else None

        # 3 freshness of open work
        open_items = [i for i in items if i.status not in CLOSED]
        limit = now - timedelta(days=stale_days)
        stale = [i for i in open_items if (i.updated_at if i.updated_at.tzinfo else i.updated_at.replace(tzinfo=timezone.utc)) < limit]
        freshness = 1 - len(stale) / len(open_items) if open_items else None

        # 4 duplicates: the same title and kind
        seen: dict[tuple, list] = {}
        for i in items:
            seen.setdefault((i.kind, _norm(i.title)), []).append(i)
        dup_groups = [g for g in seen.values() if len(g) > 1]
        dup_items = sum(len(g) - 1 for g in dup_groups)
        duplicates = 1 - dup_items / len(items)

        # 5 dependencies that point at nothing useful, and dates that cannot be
        by_id = {i.id: i for i in items}
        deps = list(db.scalars(select(DiDependency).where(DiDependency.project_id == ctx.project_id)))
        all_ids = set(db.scalars(select(DiWorkItem.id).where(DiWorkItem.project_id == ctx.project_id, DiWorkItem.archived.is_(False))))
        broken = [d for d in deps if d.from_item_id not in all_ids or d.to_item_id not in all_ids
                  or (d.kind == "blocks" and by_id.get(d.from_item_id) and by_id[d.from_item_id].status == "cancelled"
                      and by_id.get(d.to_item_id) and by_id[d.to_item_id].status not in CLOSED)]
        bad_dates = [i for i in items if i.starts_on and i.due_on and i.due_on < i.starts_on]
        dependencies = 1 - len(broken) / len(deps) if deps else None

        parts = {"completeness": completeness, "actuals": actuals, "freshness": freshness, "duplicates": duplicates, "dependencies": dependencies}
        used = {k: v for k, v in parts.items() if v is not None}
        weight = sum(WEIGHTS[k] for k in used)
        score = sum(WEIGHTS[k] * v for k, v in used.items()) / weight if weight else None
        for k, v in parts.items():
            res.metrics.append(Metric(key=f"data_health.{k}", title=k.capitalize(), value=None if v is None else round(v, 3), unit="share",
                                      formula={"completeness": "filled required fields / required fields",
                                               "actuals": "finished items with effort (their own or their parts') / finished items",
                                               "freshness": "open items changed recently / open items",
                                               "duplicates": "1 - extra items with the same kind and title / items",
                                               "dependencies": "1 - broken dependencies / dependencies"}[k],
                                      inputs={"weight": WEIGHTS[k], **({"not_used": "no records to check"} if v is None else {})}))
        enough = len(items) >= min_sample
        res.metrics.insert(0, Metric(key="data_health.score", title="Data health", value=round(score, 3) if score is not None and enough else None, unit="share",
                                     formula="weighted average of the checks that have records; weights " + ", ".join(f"{k} {w}" for k, w in WEIGHTS.items()),
                                     inputs={"items": len(items), "min_sample": min_sample}))
        grade = "unknown" if not enough or score is None else "good" if score >= 0.8 else "fair" if score >= 0.6 else "poor"
        res.data_quality = DataQuality(records=len(items), completeness=round(completeness, 3), sample_size=len(items),
                                       stale_share=round(1 - freshness, 3) if freshness is not None else None, conflicts=0, grade=grade)

        def say(n, text, sev, ev):
            if n:
                res.findings.append(Finding(statement=text, severity=sev, evidence=_ev(ev)))
        say(len(missing["estimate"]), f"{len(missing['estimate'])} item(s) have no estimate.", "problem" if len(missing["estimate"]) > len(items) / 4 else "warning", missing["estimate"])
        say(len(missing["assignee"]), f"{len(missing['assignee'])} started item(s) have nobody assigned.", "warning", missing["assignee"])
        say(len(missing["plan"]), f"{len(missing['plan'])} item(s) belong to no sprint, phase, quarter or release.", "warning", missing["plan"])
        say(len(no_actuals), f"{len(no_actuals)} of {len(done)} finished item(s) have no recorded effort, so estimate-versus-actual cannot use them.", "problem", no_actuals)
        say(len(stale), f"{len(stale)} open item(s) were not changed for more than {stale_days} days.", "warning", stale)
        for g in dup_groups[:10]:
            say(len(g), f"{len(g)} {g[0].kind} items share the title \"{g[0].title[:60]}\": possible duplicates.", "warning", g)
        say(len(broken), f"{len(broken)} dependency(ies) point to archived or cancelled work.", "warning", [by_id[d.to_item_id] for d in broken if d.to_item_id in by_id])
        say(len(bad_dates), f"{len(bad_dates)} item(s) are due before they start.", "problem", bad_dates)

        if not enough:
            res.confidence, res.confidence_reason = "insufficient", f"Only {len(items)} item(s); at least {min_sample} are needed (setting data_quality.min_sample)."
            res.summary = f"Too few records ({len(items)}) for a data health score. The checks are listed, without a score."
            return res
        res.confidence = "high" if len(items) >= 4 * min_sample else "medium"
        res.confidence_reason = f"{len(items)} items checked; the score uses {', '.join(used)}."
        res.summary = f"Data health {pct(round(score, 3))} ({grade}) over {len(items)} items." + (
            f" Completeness {pct(round(completeness, 3))} is below the floor of {floor:.0%}: forecasts and estimation analyses will say the data is insufficient." if completeness < floor else "")
        if params.propose and missing["estimate"]:
            res.proposals.append(Proposal(action="advice", title=f"Add estimates to {len(missing['estimate'])} item(s)",
                                          summary="Estimation analysis can only learn from items that were estimated before the work started.",
                                          payload={"kind": "missing_estimates", "items": [i.id for i in missing["estimate"][:200]]},
                                          evidence=_ev(missing["estimate"]), risk="low"))
        if params.propose and no_actuals:
            res.proposals.append(Proposal(action="advice", title=f"Record effort for {len(no_actuals)} finished item(s)",
                                          summary="Without actual effort, estimate-versus-actual leaves these items out.",
                                          payload={"kind": "missing_actuals", "items": [i.id for i in no_actuals[:200]]}, evidence=_ev(no_actuals), risk="low"))
        return res


register(DataHealth())
