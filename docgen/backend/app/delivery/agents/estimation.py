"""Estimation review: how well T-shirt sizes and hour estimates matched the effort that was recorded. Deterministic; no model.

For each size it takes the finished items of that size that have recorded effort, and compares the median effort with the sizing
table (setting estimation.tshirt_hours). Where a size has enough items and its median is off by more than the tolerance, it
proposes a new table: action estimation.calibrate, which always needs a person with estimation_approve and changes only the
project's own value of the setting. Nothing is learned or changed by itself.
"""
from __future__ import annotations

from datetime import datetime, timezone
from statistics import median

from pydantic import BaseModel, Field

from app.delivery import config, governance, hierarchy
from app.delivery.agents.base import Agent, AgentContext, AgentResult, DataQuality, Evidence, Finding, Metric, Proposal, register
from app.pipeline.engine import audit

config.register(config.Key("estimation.calibration_min_sample", "Finished items per size before it is calibrated", "int", 3,
                           ("platform", "tenant", "business_unit", "project"), "Estimation", minimum=1, maximum=1000,
                           help="A size with fewer finished, measured items keeps its hours; the review says the sample is too small."))


class Params(BaseModel):
    period_id: str | None = None          # a quarter (or sprint) to look at; none: all finished work of the project
    propose: bool = True


def _ev(nodes, n=20) -> list[Evidence]:
    return [Evidence(ref=f"work_item:{x['id']}", text=f"{x['key']} {x['title'][:60]}: {x['spent_h']:g} h") for x in nodes[:n]]


class EstimationReview(Agent):
    key = "estimation_review"
    title = "Estimation review"
    module = "estimation"
    description = "Estimate against actual by T-shirt size, development against QA, and a calibration proposal for the sizing table"
    Params = Params

    async def run(self, ctx: AgentContext, params: Params) -> AgentResult:
        db = ctx.db
        plan = hierarchy.plan(db, ctx.tenant_id, ctx.project_id)
        sizes: dict = plan["sizes"]
        tol = plan["tolerance"]
        per_size_min = config.value(db, ctx.tenant_id, ctx.project_id, "estimation.calibration_min_sample")
        min_sample = config.value(db, ctx.tenant_id, ctx.project_id, "data_quality.min_sample")
        pid = params.period_id
        done = [n for n in hierarchy.walk(plan) if n["status"] == "done"
                and (pid is None or pid in (n["period_id"], n["quarter_id"], n["release_id"]))]
        measured = [n for n in done if n["spent_h"]]
        res = AgentResult(data_as_of=datetime.now(timezone.utc).isoformat(), assumptions=[
            "Actual effort of an item is its own recorded effort plus that of its parts.",
            "A size is compared by the median effort of its finished items, so one outlier does not move it.",
            f"A size is called off when its median differs from the table by more than {tol:.0%} (setting estimation.size_tolerance)."],
            limitations=["Items finished without recorded effort cannot be used.",
                         "Calibration changes the project's sizing table only after a person with the permission to approve estimation approves it."])

        by_size: dict[str, list[dict]] = {}
        own_table: dict[tuple[str, str], list[dict]] = {}       # items sized by a kind's or a team's table
        for n in measured:
            if n["size"] and (n.get("size_table") or "project") != "project":
                own_table.setdefault((n["size_table"], n["size"]), []).append(n)
            elif n["size"]:
                by_size.setdefault(n["size"], []).append(n)
        table = []
        new = dict(sizes)
        off = 0
        for size, hours in sizes.items():
            got = by_size.get(size, [])
            actuals = [n["spent_h"] for n in got]
            med = round(median(actuals), 1) if actuals else None
            ratio = round(med / hours, 3) if med is not None and hours else None
            enough = len(got) >= per_size_min
            is_off = enough and ratio is not None and abs(ratio - 1) > tol
            off += is_off
            if is_off:
                new[size] = round(med)
            dev = sum(n["spent_dev_h"] or 0 for n in got)
            qa = sum(n["spent_qa_h"] or 0 for n in got)
            table.append({"size": size, "table_h": hours, "items": len(got), "median_h": med, "ratio": ratio, "enough": enough, "off": is_off,
                          "dev_h": round(dev, 1), "qa_h": round(qa, 1), "qa_share": round(qa / (dev + qa), 3) if dev + qa else None})
            res.metrics.append(Metric(key=f"estimation.size.{size}", title=f"Size {size}: median effort", value=med, unit="h",
                                      formula="median of the recorded effort of finished items of this size",
                                      inputs={"items": len(got), "table_h": hours, "ratio": ratio, "enough": enough}))
        for (tname, size), got in sorted(own_table.items()):
            th = got[0]["size_h"]
            med = round(median(n["spent_h"] for n in got), 1)
            ratio = round(med / th, 3) if th else None
            res.metrics.append(Metric(key=f"estimation.table.{tname}.{size}", title=f"Size {size} ({tname}): median effort", value=med, unit="h",
                                      formula="median of the recorded effort of finished items of this size and table",
                                      inputs={"items": len(got), "table_h": th, "ratio": ratio, "enough": len(got) >= per_size_min}))
            if len(got) >= per_size_min and ratio is not None and abs(ratio - 1) > tol:
                where = "estimation.tshirt_hours_by_team" if tname.startswith("team") else "estimation.tshirt_hours_by_kind"
                res.findings.append(Finding(statement=f"Size {size} of the table for {tname}: finished items took {med:g} h (median of {len(got)}), "
                                                      f"the table says {th:g} h. Change it in the setting {where}.", severity="warning", evidence=_ev(got)))
        # ordering: a calibrated table must still grow with the size
        order = list(sizes)
        broken = [order[k] for k in range(1, len(order)) if new[order[k]] < new[order[k - 1]]]
        if broken:
            for s in broken:
                new[s] = sizes[s]
            res.findings.append(Finding(statement=f"Calibrating {', '.join(broken)} would make a larger size cheaper than a smaller one; "
                                                  "those sizes keep their hours.", severity="warning"))

        estimated = [n for n in measured if n["estimate_h"]]
        within = [n for n in estimated if abs(n["spent_h"] - n["estimate_h"]) <= tol * n["estimate_h"]]
        est_h = sum(n["estimate_h"] for n in estimated)
        act_h = sum(n["spent_h"] for n in estimated)
        dev_all = sum(n["spent_dev_h"] or 0 for n in measured)
        qa_all = sum(n["spent_qa_h"] or 0 for n in measured)
        res.metrics[:0] = [
            Metric(key="estimation.sample", title="Finished items with effort", value=len(measured), unit="items", inputs={"finished": len(done)}),
            Metric(key="estimation.accuracy", title="Estimates met", value=round(len(within) / len(estimated), 3) if estimated else None, unit="share",
                   formula=f"items within {tol:.0%} of their estimate / items with an estimate and effort", inputs={"items": len(estimated)}),
            Metric(key="estimation.bias", title="Effort against estimate", value=round(act_h / est_h - 1, 3) if est_h else None, unit="share",
                   formula="sum of effort / sum of estimates - 1 (positive: work took longer)", inputs={"estimate_h": round(est_h, 1), "actual_h": round(act_h, 1)}),
            Metric(key="estimation.qa_share", title="QA share of effort", value=round(qa_all / (dev_all + qa_all), 3) if dev_all + qa_all else None,
                   unit="share", formula="QA effort / all effort", inputs={"dev_h": round(dev_all, 1), "qa_h": round(qa_all, 1)}),
            Metric(key="estimation.sizes_off", title="Sizes off the table", value=off, unit="sizes",
                   inputs={"tolerance": tol, "min_items_per_size": per_size_min}),
        ]
        res.data_quality = DataQuality(records=len(done), sample_size=len(measured), completeness=round(len(measured) / len(done), 3) if done else None,
                                       grade="unknown" if not done else "good" if len(measured) >= 0.9 * len(done) else "fair" if len(measured) >= 0.7 * len(done) else "poor",
                                       notes=[f"{len(done) - len(measured)} finished item(s) have no effort."] if len(done) > len(measured) else [])
        for row in table:
            if row["off"]:
                res.findings.append(Finding(statement=f"Size {row['size']}: finished items took {row['median_h']:g} h (median of {row['items']}), "
                                                      f"the table says {row['table_h']:g} h.", severity="warning", evidence=_ev(by_size[row["size"]])))
            elif row["items"] and not row["enough"]:
                res.findings.append(Finding(statement=f"Size {row['size']}: only {row['items']} measured item(s); {per_size_min} are needed to calibrate it.",
                                            severity="info", evidence=_ev(by_size[row["size"]])))
        res.ai_generated = []
        if len(measured) < min_sample:
            res.confidence, res.confidence_reason = "insufficient", f"Only {len(measured)} finished item(s) with effort; at least {min_sample} are needed."
            res.summary = f"Too few finished items with effort ({len(measured)}) to judge the estimates. Record effort, then review again."
            return res
        res.confidence = "high" if len(measured) >= 4 * min_sample else "medium"
        res.confidence_reason = f"{len(measured)} finished item(s) with effort; {sum(r['enough'] for r in table)} size(s) have enough items."
        bias = res.metrics[2].value
        res.summary = (f"{len(measured)} finished item(s): " + (f"effort {bias:+.0%} against the estimates, " if bias is not None else "")
                       + (f"{res.metrics[1].value:.0%} within {tol:.0%}; " if res.metrics[1].value is not None else "")
                       + (f"{off} size(s) off the sizing table." if off else "the sizing table holds."))
        changed = {s: h for s, h in new.items() if h != sizes.get(s)}
        if params.propose and changed:
            res.proposals.append(Proposal(
                action="estimation.calibrate", title="Calibrate the T-shirt sizes: " + ", ".join(f"{s} {sizes[s]:g} → {h:g} h" for s, h in changed.items()),
                summary="The median effort of finished items differs from the sizing table. Approving sets the project's sizing table "
                        "(setting estimation.tshirt_hours); new estimates use it, finished work keeps its figures.",
                payload={"sizes": new, "before": sizes, "basis": {r["size"]: {"items": r["items"], "median_h": r["median_h"]} for r in table if r["off"]}},
                evidence=[e for r in table if r["off"] for e in _ev(by_size[r["size"]], 5)], risk="high"))
        return res


class Calibrate(BaseModel):
    sizes: dict[str, float]
    before: dict[str, float] = Field(default_factory=dict)       # the table when it was proposed
    basis: dict = Field(default_factory=dict)


def _calibrate(ctx: governance.Context, payload: dict) -> dict:
    now = config.value(ctx.db, ctx.tenant_id, ctx.project_id, "estimation.tshirt_hours")
    if payload.get("before") and {k: float(v) for k, v in now.items()} != {k: float(v) for k, v in payload["before"].items()}:
        raise governance.Stale("The sizing table was changed after the proposal. Review the estimates again.")
    from app.delivery import sizing
    sizing.ensure(ctx.db, ctx.tenant_id, ctx.project_id, ctx.actor)          # keep the table in use before, as a version
    before, after = config.set_value(ctx.db, ctx.actor, ctx.tenant_id, "project", ctx.project_id, "estimation.tshirt_hours", payload["sizes"],
                                     False, ctx.project_id)
    sizing.ensure(ctx.db, ctx.tenant_id, ctx.project_id, ctx.actor, "calibration", "calibrated from finished work", ctx.decision_id)
    audit(ctx.db, "di.estimation.calibrated", tenant_id=ctx.tenant_id, workspace_id=ctx.project_id, actor=ctx.actor, decision=ctx.decision_id,
          before=now, after=payload["sizes"])
    return {"sizes": payload["sizes"], "before": now}


governance.register(governance.Action("estimation.calibrate", "Change the hours per T-shirt size", "estimation", "estimation_approve", Calibrate,
                                      _calibrate, risk="high", always_approval=True))
register(EstimationReview())
