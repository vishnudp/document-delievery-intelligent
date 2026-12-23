"""Planning and review of a sprint or a quarter, the way Scrum and SAFe-like teams run them. Deterministic; no model.

* plan_check (before):  is the work estimated, and does what is committed fit the capacity?
    sprint:  the stories (with their tasks) in the sprint, against the sprint's capacity.
    quarter: the epics of the quarter, by their T-shirt size, against the capacity of the quarter's sprints.
* delivery_review (after): what was done of what was committed, what spilled over, what came in unplanned,
  how far recorded effort was from the estimate, and how much of it was QA.

Both read app/delivery/hierarchy.py's plan, so the figures are the same as on the Plan screen.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException
from pydantic import BaseModel

from app.delivery import config, hierarchy
from app.delivery.agents.base import Agent, AgentContext, AgentResult, DataQuality, Evidence, Finding, Metric, Proposal, register
from app.delivery.models import DiPeriod


class Params(BaseModel):
    period_id: str
    propose: bool = True


def _ev(nodes, n=20) -> list[Evidence]:
    return [Evidence(ref=f"work_item:{x['id']}", text=f"{x['key']} {x['title'][:80]}") for x in nodes[:n]]


def _period(ctx: AgentContext, pid: str) -> DiPeriod:
    p = ctx.db.get(DiPeriod, pid)
    if p is None or p.project_id != ctx.project_id:
        raise HTTPException(404, "Period not found.")
    return p


def _field(p: DiPeriod) -> str:
    return {"quarter": "quarter_id", "release": "release_id"}.get(p.kind, "period_id")


def _sum(xs) -> float:
    return round(sum(x or 0 for x in xs), 1)


def _confidence(res: AgentResult, share: float | None, n: int, has_capacity: bool) -> None:
    if n == 0:
        res.confidence, res.confidence_reason = "insufficient", "Nothing is planned in this period."
    elif share is not None and share >= 0.9 and has_capacity:
        res.confidence, res.confidence_reason = "high", f"{share:.0%} of the {n} item(s) are estimated and the capacity is known."
    elif share is not None and share >= 0.7:
        res.confidence, res.confidence_reason = "medium", f"{share:.0%} of the {n} item(s) are estimated" + ("" if has_capacity else "; the capacity is not set") + "."
    else:
        res.confidence, res.confidence_reason = "low", f"Only {share or 0:.0%} of the {n} item(s) are estimated" + ("" if has_capacity else "; the capacity is not set") + "."


class PlanCheck(Agent):
    key = "plan_check"
    title = "Plan check"
    module = "delivery"
    description = "Before a sprint or quarter: is the work estimated, and does it fit the capacity?"
    Params = Params

    async def run(self, ctx: AgentContext, params: Params) -> AgentResult:
        p = _period(ctx, params.period_id)
        plan = hierarchy.plan(ctx.db, ctx.tenant_id, ctx.project_id)
        tol = plan["tolerance"]
        res = AgentResult(data_as_of=datetime.now(timezone.utc).isoformat(), assumptions=[
            "Estimates roll up: an item's estimate is the sum of its parts when they are estimated, otherwise its own hours, "
            "otherwise its T-shirt size in hours (setting estimation.tshirt_hours).",
            "Capacity is what the period says (capacity hours); a quarter's capacity is the sum of its sprints'."],
            limitations=["Leave, holidays and part-time work are in the capacity figure only when people entered them there."])
        if p.kind == "quarter":
            return self._quarter(res, p, plan, tol, params)
        rows = [r for r in hierarchy.rows_of(plan, _field(p), p.id) if r["status"] != "cancelled"]
        unest = [r for r in rows if r["estimate_h"] is None]
        committed = _sum(r["estimate_h"] for r in rows)
        cap = p.capacity_hours
        load = round(committed / cap, 3) if cap else None
        share = round(1 - len(unest) / len(rows), 3) if rows else None
        off = [n for r in rows for n in [r, *r["children"]] if {"parts_over", "parts_under"} & set(n["flags"])]
        no_epic = [r for r in rows if r["parent_id"] is None and r["kind"] in ("story", "requirement")]
        res.metrics += [
            Metric(key="plan.committed_h", title="Committed hours", value=committed, unit="h", formula="sum of the estimates of the items in the period",
                   inputs={"items": len(rows)}),
            Metric(key="plan.capacity_h", title="Capacity", value=cap, unit="h", formula="capacity hours of the period"),
            Metric(key="plan.load", title="Load", value=load, unit="share", formula="committed hours / capacity",
                   inputs={"committed_h": committed, "capacity_h": cap}),
            Metric(key="plan.estimated_share", title="Estimated", value=share, unit="share", formula="estimated items / items",
                   inputs={"items": len(rows), "unestimated": len(unest)}),
            Metric(key="plan.unestimated", title="Without an estimate", value=len(unest), unit="items"),
        ]
        res.data_quality = DataQuality(records=len(rows), completeness=share, sample_size=len(rows),
                                       grade="unknown" if not rows else "good" if (share or 0) >= 0.9 else "fair" if (share or 0) >= 0.7 else "poor")
        if cap is None:
            res.findings.append(Finding(statement=f"{p.name} has no capacity, so the load cannot be worked out. Set its capacity hours.", severity="warning",
                                        evidence=[Evidence(ref=f"period:{p.id}", text=p.name)]))
        elif load is not None and load > 1:
            res.findings.append(Finding(statement=f"{p.name} commits {committed:g} h against a capacity of {cap:g} h ({load:.0%}).", severity="problem",
                                        evidence=_ev(rows)))
        elif load is not None and load < 0.6:
            res.findings.append(Finding(statement=f"{p.name} uses only {load:.0%} of its capacity ({committed:g} of {cap:g} h).", severity="info"))
        if unest:
            res.findings.append(Finding(statement=f"{len(unest)} item(s) in {p.name} have no estimate; they are not in the committed hours.",
                                        severity="warning", evidence=_ev(unest)))
        if off:
            res.findings.append(Finding(statement=f"{len(off)} item(s) differ by more than {tol:.0%} from what their parts add up to.",
                                        severity="warning", evidence=_ev(off)))
        if no_epic:
            res.findings.append(Finding(statement=f"{len(no_epic)} stor(y/ies) belong to no epic, so they count towards no quarter objective.",
                                        severity="info", evidence=_ev(no_epic)))
        _confidence(res, share, len(rows), cap is not None)
        res.summary = (f"{p.name}: {len(rows)} item(s), {committed:g} h committed" + (f" of {cap:g} h capacity ({load:.0%})" if cap else ", no capacity set")
                       + (f"; {len(unest)} without an estimate." if unest else "."))
        if params.propose and load is not None and load > 1:
            over = round(committed - cap, 1)
            res.proposals.append(Proposal(action="advice", title=f"Take about {over:g} h out of {p.name}",
                                          summary="The sprint commits more than its capacity. Move the lowest-priority stories to the next sprint "
                                                  "(Change scope on the Periods list), or raise the capacity if people were added.",
                                          payload={"kind": "over_capacity", "period": p.id, "over_h": over}, evidence=_ev(rows), risk="medium"))
        return res

    def _quarter(self, res: AgentResult, q: DiPeriod, plan: dict, tol: float, params: Params) -> AgentResult:
        block = next((b for b in plan["quarters"] if b["period"]["id"] == q.id), None)
        epics = [e for e in block["epics"] if e["status"] != "cancelled"] if block else []
        unsized = [e for e in epics if e["size_h"] is None and e["estimate_h"] is None]
        sized_h = _sum(e["size_h"] if e["size_h"] is not None else e["estimate_h"] for e in epics if e["status"] != "done")
        cap = block["capacity_h"] if block else None
        load = round(sized_h / cap, 3) if cap else None
        share = round(1 - len(unsized) / len(epics), 3) if epics else None
        off = [e for e in epics if {"parts_over", "parts_under"} & set(e["flags"])]
        no_cap = [s["period"] for s in (block["sprints"] if block else []) if s["period"]["capacity_hours"] is None]
        loose = block["not_in_a_sprint"] if block else []
        res.metrics += [
            Metric(key="plan.committed_h", title="Sized open work", value=sized_h, unit="h",
                   formula="sum over open epics of the size in hours (or the estimate when there is no size)", inputs={"epics": len(epics)}),
            Metric(key="plan.capacity_h", title="Capacity", value=cap, unit="h", formula="sum of the capacity hours of the quarter's sprints",
                   inputs={"sprints": len(block["sprints"]) if block else 0}),
            Metric(key="plan.load", title="Load", value=load, unit="share", formula="sized open work / capacity", inputs={"sized_h": sized_h, "capacity_h": cap}),
            Metric(key="plan.estimated_share", title="Epics sized", value=share, unit="share", formula="epics with a size / epics",
                   inputs={"epics": len(epics), "unsized": len(unsized)}),
            Metric(key="plan.unestimated", title="Epics without a size", value=len(unsized), unit="items"),
        ]
        res.data_quality = DataQuality(records=len(epics), completeness=share, sample_size=len(epics),
                                       grade="unknown" if not epics else "good" if (share or 0) >= 0.9 else "fair" if (share or 0) >= 0.7 else "poor")
        if not epics:
            res.findings.append(Finding(statement=f"{q.name} has no epics. Plan the quarter as epics with a T-shirt size, then split them into stories.",
                                        severity="warning"))
        if unsized:
            res.findings.append(Finding(statement=f"{len(unsized)} epic(s) have no T-shirt size.", severity="warning", evidence=_ev(unsized)))
        if load is not None and load > 1:
            res.findings.append(Finding(statement=f"The open epics of {q.name} come to {sized_h:g} h against {cap:g} h of sprint capacity ({load:.0%}).",
                                        severity="problem", evidence=_ev(epics)))
        if cap is None:
            res.findings.append(Finding(statement=f"{q.name} has no sprints with a capacity, so the load cannot be worked out.", severity="warning"))
        if no_cap:
            res.findings.append(Finding(statement=f"{len(no_cap)} sprint(s) have no capacity: {', '.join(s['name'] for s in no_cap)}.", severity="warning",
                                        evidence=[Evidence(ref=f"period:{s['id']}", text=s["name"]) for s in no_cap]))
        if off:
            res.findings.append(Finding(statement=f"{len(off)} epic(s) differ by more than {tol:.0%} from what their stories add up to: re-size them "
                                                  "or look at the stories.", severity="warning", evidence=_ev(off)))
        if loose:
            res.findings.append(Finding(statement=f"{len(loose)} open item(s) of {q.name} are in no sprint yet.", severity="info", evidence=_ev(loose)))
        _confidence(res, share, len(epics), cap is not None)
        res.summary = (f"{q.name}: {len(epics)} epic(s), {sized_h:g} h of open sized work" + (f" against {cap:g} h of capacity ({load:.0%})" if cap else ", no capacity")
                       + (f"; {len(unsized)} epic(s) without a size." if unsized else "."))
        if params.propose and unsized:
            res.proposals.append(Proposal(action="advice", title=f"Size {len(unsized)} epic(s) of {q.name}",
                                          summary="Give each epic a T-shirt size in quarter planning, so the quarter can be compared with its capacity.",
                                          payload={"kind": "unsized_epics", "items": [e["id"] for e in unsized]}, evidence=_ev(unsized), risk="low"))
        return res


class DeliveryReview(Agent):
    key = "delivery_review"
    title = "Sprint or quarter review"
    module = "delivery"
    description = "After a sprint or quarter: done against committed, spill-over, unplanned work, estimate against actual, QA share"
    Params = Params

    async def run(self, ctx: AgentContext, params: Params) -> AgentResult:
        p = _period(ctx, params.period_id)
        plan = hierarchy.plan(ctx.db, ctx.tenant_id, ctx.project_id)
        tol = plan["tolerance"]
        min_sample = config.value(ctx.db, ctx.tenant_id, ctx.project_id, "data_quality.min_sample")
        rows = [r for r in hierarchy.rows_of(plan, _field(p), p.id) if r["status"] != "cancelled"]
        res = AgentResult(data_as_of=datetime.now(timezone.utc).isoformat(), assumptions=[
            "Committed: the items in the period now, including what came in during it (marked unplanned).",
            f"An estimate counts as met when recorded effort is within {tol:.0%} of it (setting estimation.size_tolerance).",
            f"QA effort: effort in the categories {', '.join(plan['qa_categories']) or '(none)'} (setting estimation.qa_categories)."],
            limitations=["Effort that was never recorded is not seen; items done without effort are left out of estimate-versus-actual."])
        done = [r for r in rows if r["status"] == "done"]
        spill = [r for r in rows if r["status"] != "done"]
        unplanned = [r for r in rows if r["unplanned"]]
        committed = _sum(r["estimate_h"] for r in rows)
        done_h = _sum(r["estimate_h"] for r in done)
        measured = [r for r in done if r["estimate_h"] and r["spent_h"]]
        no_effort = [r for r in done if not r["spent_h"]]
        est = _sum(r["estimate_h"] for r in measured)
        act = _sum(r["spent_h"] for r in measured)
        within = [r for r in measured if abs(r["spent_h"] - r["estimate_h"]) <= tol * r["estimate_h"]]
        qa = _sum(r["spent_qa_h"] for r in rows)
        spent = _sum(r["spent_h"] for r in rows)
        completion = round(done_h / committed, 3) if committed else (round(len(done) / len(rows), 3) if rows else None)
        variance = round(act / est - 1, 3) if est else None
        res.metrics += [
            Metric(key="review.completion", title="Done of committed", value=completion, unit="share",
                   formula="estimate of done items / estimate of all items (by count when nothing is estimated)",
                   inputs={"done_h": done_h, "committed_h": committed, "done": len(done), "items": len(rows)}),
            Metric(key="review.spillover", title="Not finished", value=len(spill), unit="items"),
            Metric(key="review.unplanned", title="Came in during the period", value=len(unplanned), unit="items"),
            Metric(key="review.variance", title="Effort against estimate", value=variance, unit="share",
                   formula="recorded effort / estimate - 1, over done items with both", inputs={"estimate_h": est, "actual_h": act, "items": len(measured)}),
            Metric(key="review.accuracy", title="Estimates met", value=round(len(within) / len(measured), 3) if measured else None, unit="share",
                   formula=f"done items within {tol:.0%} of their estimate / done items with an estimate and effort", inputs={"items": len(measured)}),
            Metric(key="review.qa_share", title="QA share of effort", value=round(qa / spent, 3) if spent else None, unit="share",
                   formula="QA effort / all effort", inputs={"qa_h": qa, "all_h": spent}),
            Metric(key="review.done_without_effort", title="Done without effort", value=len(no_effort), unit="items"),
        ]
        res.data_quality = DataQuality(records=len(rows), sample_size=len(measured),
                                       completeness=round(len(measured) / len(done), 3) if done else None,
                                       grade="unknown" if not done else "good" if len(no_effort) <= len(done) * 0.1 else "fair" if len(no_effort) <= len(done) * 0.3 else "poor")
        if spill:
            res.findings.append(Finding(statement=f"{len(spill)} item(s) are not finished; at closing they go back to the backlog or to the next {p.kind}.",
                                        severity="warning", evidence=_ev(spill)))
        if unplanned:
            res.findings.append(Finding(statement=f"{len(unplanned)} item(s) came in after {p.name} started.", severity="info", evidence=_ev(unplanned)))
        if no_effort:
            res.findings.append(Finding(statement=f"{len(no_effort)} done item(s) have no recorded effort, so they are left out of estimate-versus-actual.",
                                        severity="warning", evidence=_ev(no_effort)))
        over = [r for r in measured if r["spent_h"] > r["estimate_h"] * (1 + tol)]
        if over:
            res.findings.append(Finding(statement=f"{len(over)} done item(s) took more than {1 + tol:.0%} of their estimate.", severity="info", evidence=_ev(over)))
        if not rows:
            res.confidence, res.confidence_reason = "insufficient", "Nothing was planned in this period."
        elif len(measured) < min_sample:
            res.confidence, res.confidence_reason = "low", f"Only {len(measured)} done item(s) have an estimate and effort; {min_sample} are needed for a firm figure."
        else:
            res.confidence, res.confidence_reason = ("high" if len(measured) >= 2 * min_sample else "medium"), f"{len(measured)} done item(s) measured."
        res.summary = (f"{p.name}: {len(done)} of {len(rows)} item(s) done" + (f" ({completion:.0%} of the committed hours)" if committed else "")
                       + (f"; effort {variance:+.0%} against the estimate" if variance is not None else "")
                       + (f"; {len(spill)} not finished." if spill else "."))
        if params.propose and no_effort:
            res.proposals.append(Proposal(action="advice", title=f"Record effort for {len(no_effort)} done item(s) of {p.name}",
                                          summary="Estimate-versus-actual and the calibration of T-shirt sizes can only learn from items with effort.",
                                          payload={"kind": "missing_actuals", "period": p.id, "items": [r["id"] for r in no_effort]},
                                          evidence=_ev(no_effort), risk="low"))
        return res


register(PlanCheck())
register(DeliveryReview())
