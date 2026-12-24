"""What the assistant may use of Delivery Intelligence. Figures come from the same code as the Delivery pages; nothing is written here.

Changes are prepared as cards. After the person confirms, the assistant proposes them in the Decision register, where the usual
policy, permissions and approvals apply.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, or_, select

from app.assistant.capabilities import Ask, Capability, Result, register
from app.delivery import capacity, config, estimation_report, finance, governance, hierarchy, modules, portfolio, qa, reports
from app.delivery.agents.base import AGENTS, AgentContext
from app.delivery.agents.data_health import pct as health_pct
from app.delivery.models import (DiAgentRun, DiDecision, DiDependency, DiDeployment, DiPeriod, DiQualityMeasure, DiSource, DiStagedRecord,
                                 DiSyncRun, DiTestCase, DiTestRun, DiUatSignoff, DiWorkItem, DiWorklog)
from app.models import Workspace

D = "delivery"
OPEN = ("todo", "in_progress", "in_review", "blocked", "ready")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _link(a: Ask, tab: str) -> str:
    return f"#ws-{a.project_id}/delivery/{tab}"


def _name(a: Ask) -> str:
    return a.db.get(Workspace, a.project_id).name


# ------------------------------------------------------------------ periods named in a question

def resolve_period(db, project_id: str, words: str) -> str | None:
    """A period named in the question: "sprint 3", "q1 2027", "release 1.0", "current sprint", "last quarter", "next quarter"."""
    periods = list(db.scalars(select(DiPeriod).where(DiPeriod.project_id == project_id)))
    by_name = sorted(periods, key=lambda p: -len(p.name))
    for p in by_name:
        if re.search(r"\b" + re.escape(p.name.lower()) + r"\b", words):
            return p.id
    m = re.search(r"\b(sprint|quarter|release|phase|milestone)\s+([\w.]+)", words)
    if m:
        for p in by_name:
            if p.kind == m.group(1) and p.name.lower().endswith(m.group(2)):
                return p.id
    # the kind next to "last", "next" or "current" wins: "the release plan for the last sprint" is about a sprint
    near = re.search(r"\b(previous|last|past|next|current|this|active|running|ongoing|upcoming|coming)\s+(sprint|iteration|quarter|release|phase)\b", words)
    if near:
        kind = {"iteration": "sprint"}.get(near.group(2), near.group(2))
    else:
        kind = "quarter" if "quarter" in words else "release" if "release" in words else "sprint" if "sprint" in words or "iteration" in words else None
    if kind is None:
        return None
    same = sorted([p for p in periods if p.kind == kind], key=lambda p: p.starts_on or date.min)
    today = date.today()
    if re.search(r"\b(previous|last|past)\b", words):
        closed = [p for p in same if p.status == "closed"] or [p for p in same if p.ends_on and p.ends_on < today]
        return closed[-1].id if closed else None
    if re.search(r"\b(next|upcoming|coming)\b", words):
        later = [p for p in same if p.status == "planned" and (p.starts_on is None or p.starts_on >= today)] or [p for p in same if p.status == "planned"]
        return later[0].id if later else None
    if re.search(r"\b(current|this|active|running|ongoing)\b", words):
        act = [p for p in same if p.status == "active"] or [p for p in same if p.starts_on and p.ends_on and p.starts_on <= today <= p.ends_on]
        return act[0].id if act else None
    return None


def _period(a: Ask, kinds: tuple[str, ...], fallback: str = "active") -> DiPeriod | None:
    p = a.db.get(DiPeriod, a.period_id) if a.period_id else None
    if p is not None and p.project_id == a.project_id and p.kind in kinds:
        return p
    q = select(DiPeriod).where(DiPeriod.project_id == a.project_id, DiPeriod.kind.in_(kinds))
    rows = list(a.db.scalars(q.order_by(DiPeriod.starts_on)))
    if fallback == "active":
        return next((r for r in rows if r.status == "active"), None) or next((r for r in rows if r.status == "planned"), None)
    if fallback == "closed":
        return next((r for r in reversed(rows) if r.status == "closed"), None)
    return next((r for r in rows if r.status != "closed"), None)


def _items(a: Ask, **where) -> list[DiWorkItem]:
    q = select(DiWorkItem).where(DiWorkItem.project_id == a.project_id, DiWorkItem.archived.is_(False))
    for k, v in where.items():
        q = q.where(getattr(DiWorkItem, k) == v)
    return list(a.db.scalars(q.order_by(DiWorkItem.key)))


def _item_by_key(a: Ask, key: str) -> DiWorkItem | None:
    return a.db.scalar(select(DiWorkItem).where(DiWorkItem.project_id == a.project_id, func.upper(DiWorkItem.key) == key.upper()))


async def _agent(a: Ask, key: str, params: dict):
    agent = AGENTS[key]
    return await agent.run(AgentContext(a.db, a.settings, a.tenant_id, a.project_id, a.user, "assistant"), agent.Params(**params))


def _last_run(a: Ask, agent: str) -> DiAgentRun | None:
    return a.db.scalar(select(DiAgentRun).where(DiAgentRun.project_id == a.project_id, DiAgentRun.agent == agent, DiAgentRun.status == "succeeded")
                       .order_by(DiAgentRun.finished_at.desc()).limit(1))


# ------------------------------------------------------------------ read

async def _status(a: Ask) -> Result:
    """Scenario B. The forecast is worked out now, as on Overview → Delivery forecast and in the forecast answer (_forecast_now); a stored
    run may be old or a what-if, so it is not reused."""
    counts = dict(a.db.execute(select(DiWorkItem.status, func.count()).where(DiWorkItem.project_id == a.project_id, DiWorkItem.archived.is_(False))
                               .group_by(DiWorkItem.status)).all())
    total = sum(counts.values())
    sprint = _period(a, ("sprint", "phase"))
    parts = [f"{_name(a)}: {total} work item(s), {counts.get('done', 0)} done, {counts.get('in_progress', 0)} in progress, {counts.get('todo', 0)} to do."]
    rows = []
    if sprint is not None:
        its = _items(a, period_id=sprint.id)
        done = [i for i in its if i.status == "done"]
        est = sum(i.estimate_hours or 0 for i in its)
        parts.append(f"{sprint.name} ({sprint.status}): {len(done)} of {len(its)} item(s) done; {est:g} h estimated against "
                     f"{sprint.capacity_hours:g} h capacity." if sprint.capacity_hours else f"{sprint.name} ({sprint.status}): {len(done)} of {len(its)} item(s) done.")
        rows += [{"what": f"{sprint.name} items done", "value": f"{len(done)} of {len(its)}"}, {"what": f"{sprint.name} estimated", "value": f"{est:g} h"}]
    waiting = governance.summary(a.db, a.project_id)
    w = waiting.get("open", 0)
    if w:
        parts.append(f"{w} decision(s) wait for a person.")
    rows.append({"what": "Decisions waiting", "value": w})
    dh = _last_run(a, "data_health")
    if dh and dh.output:
        score = next((m.get("value") for m in dh.output.get("metrics", []) if m.get("key") == "data_health.score"), None)
        if score is not None:
            parts.append(f"Data health {health_pct(score)} (as of {dh.finished_at:%d %b %Y}).")
            rows.append({"what": "Data health", "value": health_pct(score)})
    fc = await _forecast_now(a)
    if fc is not None and fc[1].summary:
        parts.append("Forecast: " + fc[1].summary)
    return Result(" ".join(parts), rows=rows, columns=["what", "value"], as_of=_now(),
                  sources=[{"title": "Delivery overview", "link": _link(a, "overview"), "kind": "page"},
                           {"title": "Plan", "link": _link(a, "plan"), "kind": "page"}, {"title": "Decisions", "link": _link(a, "decisions"), "kind": "page"}],
                  definition="Counts of work items that are not archived; the sprint shown is the active one, else the next planned one.",
                  limitations=["Figures are as recorded in the project; items without an estimate count as 0 h."])


def _my_tasks(a: Ask) -> Result:
    """Scenario C: only the person's own items, in the projects they may open."""
    me = a.user or ""
    projects = [a.project_id] if a.project_id else sorted(a.visible)
    rows, sources = [], []
    for pid in projects:
        ws = a.db.get(Workspace, pid)
        if ws is None:
            continue
        mine = list(a.db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == pid, DiWorkItem.archived.is_(False), DiWorkItem.assignee == me,
                                                          DiWorkItem.status.notin_(("done", "cancelled"))).order_by(DiWorkItem.key)))
        for i in mine:
            deps = list(a.db.execute(select(DiDependency.kind, DiWorkItem.key, DiWorkItem.status).join(DiWorkItem, DiWorkItem.id == DiDependency.to_item_id)
                                     .where(DiDependency.from_item_id == i.id)))
            back = list(a.db.execute(select(DiDependency.kind, DiWorkItem.key, DiWorkItem.status).join(DiWorkItem, DiWorkItem.id == DiDependency.from_item_id)
                                     .where(DiDependency.to_item_id == i.id)))
            per = a.db.get(DiPeriod, i.period_id) if i.period_id else None
            rows.append({"project": ws.name, "item": i.key, "title": i.title, "status": i.status.replace("_", " "), "sprint": per.name if per else "–",
                         "depends on": ", ".join(f"{k} ({s.replace('_', ' ')})" for kind, k, s in deps if kind in ("depends_on", "blocks")) or "–",
                         "needed by": ", ".join(k for _, k, _ in back) or "–"})
        if mine:
            sources.append({"title": f"Work of {ws.name}", "link": f"#ws-{pid}/delivery/work", "kind": "page"})
    if not rows:
        return Result("No open work item is assigned to you" + (f" in {_name(a)}." if a.project_id else " in the projects you can open."),
                      as_of=_now(), definition="Items whose assignee is your user name and that are not done or cancelled.")
    blocked = [r for r in rows if r["depends on"] != "–"]
    return Result(f"{len(rows)} open item(s) are assigned to you" + (f"; {len(blocked)} depend on other items." if blocked else "."),
                  rows=rows, columns=["project", "item", "title", "status", "sprint", "depends on", "needed by"], sources=sources, as_of=_now(),
                  definition="Items whose assignee is your user name and that are not done or cancelled; dependencies as recorded on the items.")


def _period_summary(a: Ask) -> Result:
    p = _period(a, ("sprint", "phase", "quarter", "release"))
    if p is None:
        return Result("I could not find that period. Name it, for example \"Sprint 3\" or \"Q1 2027\".", outcome="clarify")
    field = {"quarter": "quarter_id", "release": "release_id"}.get(p.kind, "period_id")
    its = _items(a, **{field: p.id})
    done = [i for i in its if i.status == "done"]
    est = sum(i.estimate_hours or 0 for i in its)
    spent = a.db.scalar(select(func.coalesce(func.sum(DiWorklog.hours), 0)).where(DiWorklog.item_id.in_([i.id for i in its]))) if its else 0
    unplanned = [i for i in its if i.unplanned]
    rows = [{"item": i.key, "title": i.title, "kind": i.kind, "status": i.status.replace("_", " "), "estimate h": i.estimate_hours or 0,
             "assignee": i.assignee or "–"} for i in its[:60]]
    text = (f"{p.name} ({p.kind}, {p.status}{', ' + p.starts_on.strftime('%d %b') + ' to ' + p.ends_on.strftime('%d %b %Y') if p.starts_on and p.ends_on else ''}): "
            f"{len(done)} of {len(its)} item(s) done, {est:g} h estimated, {float(spent):g} h recorded"
            + (f", capacity {p.capacity_hours:g} h" if p.capacity_hours else "") + (f", {len(unplanned)} unplanned" if unplanned else "") + ".")
    return Result(text, rows=rows, columns=["item", "title", "kind", "status", "estimate h", "assignee"], as_of=_now(),
                  sources=[{"title": "Plan", "link": _link(a, "plan"), "kind": "page"}],
                  definition="Items placed in the period; recorded effort is the sum of effort on those items.")


def _decisions(a: Ask) -> Result:
    p = a.db.get(DiPeriod, a.period_id) if a.period_id else None
    if p is not None and re.search(r"\b(made|taken|decided?|approved?|rejected)\b", a.words):
        q = select(DiDecision).where(DiDecision.project_id == a.project_id)
        made = [d for d in a.db.scalars(q.order_by(DiDecision.number)) if d.period_id == p.id or (d.decided_at and p.starts_on and p.ends_on
                                                                                                  and p.starts_on <= d.decided_at.date() <= p.ends_on)]
        return Result(f"{len(made)} decision(s) of {p.name} in {_name(a)}" + (": " + "; ".join(f"#{d.number} {d.title} ({d.status})" for d in made[:5]) + "." if made else "."),
                      rows=[{"#": d.number, "title": d.title, "status": d.status, "decided by": d.decided_by or "–",
                             "on": d.decided_at.strftime("%d %b %Y") if d.decided_at else "–"} for d in made],
                      columns=["#", "title", "status", "decided by", "on"], as_of=_now(),
                      sources=[{"title": "Decisions", "link": _link(a, "decisions"), "kind": "page"}],
                      definition="Decisions about the period, or decided between its first and last day.")
    rows = list(a.db.scalars(select(DiDecision).where(DiDecision.project_id == a.project_id, DiDecision.status.in_(("proposed", "recommended", "deferred")))
                             .order_by(DiDecision.number)))
    if not rows:
        return Result(f"No decision waits in {_name(a)}.", sources=[{"title": "Decisions", "link": _link(a, "decisions"), "kind": "page"}], as_of=_now())
    return Result(f"{len(rows)} decision(s) wait in {_name(a)}.", rows=[{"#": d.number, "title": d.title, "status": d.status, "risk": d.risk,
                                                                         "proposed by": d.proposed_by} for d in rows],
                  columns=["#", "title", "status", "risk", "proposed by"], as_of=_now(),
                  sources=[{"title": f"Decision #{d.number}", "link": _link(a, "decisions"), "kind": "decision"} for d in rows[:5]])


def _item(a: Ask) -> Result:
    """One work item in the chat: what it is, where it is planned, its effort by kind of work and its dependencies."""
    keys = a.items or [m.upper() for m in re.findall(r"\b[a-z][a-z0-9]{1,9}-\d{1,6}\b", a.words)]
    if not keys:
        return Result("Which item? Give its key, for example DDMD-12.", outcome="clarify")
    found = [(k, _item_by_key(a, k)) for k in keys[:3]]
    missing = [k for k, i in found if i is None or i.archived]
    found = [(k, i) for k, i in found if i is not None and not i.archived]
    if not found:
        return Result(f"I can't find {', '.join(missing)} in {_name(a)}.", sources=[{"title": "Work", "link": _link(a, "work"), "kind": "page"}])
    texts, rows = [], []
    untrusted = False
    for _, i in found:
        per = {x: a.db.get(DiPeriod, getattr(i, x)) for x in ("period_id", "quarter_id", "release_id") if getattr(i, x)}
        parent = a.db.get(DiWorkItem, i.parent_id) if i.parent_id else None
        children = list(a.db.scalars(select(DiWorkItem).where(DiWorkItem.parent_id == i.id, DiWorkItem.archived.is_(False)).order_by(DiWorkItem.key)))
        spent = dict(a.db.execute(select(DiWorklog.category, func.sum(DiWorklog.hours)).where(DiWorklog.item_id == i.id).group_by(DiWorklog.category)).all())
        deps = list(a.db.execute(select(DiDependency.kind, DiWorkItem.key, DiWorkItem.status).join(DiWorkItem, DiWorkItem.id == DiDependency.to_item_id)
                                 .where(DiDependency.from_item_id == i.id)))
        back = list(a.db.execute(select(DiDependency.kind, DiWorkItem.key, DiWorkItem.status).join(DiWorkItem, DiWorkItem.id == DiDependency.from_item_id)
                                 .where(DiDependency.to_item_id == i.id)))
        total = sum(float(v or 0) for v in spent.values())
        where = per.get("period_id")
        t = (f"{i.key} {i.title}: {i.kind}, {i.status.replace('_', ' ')}" + (f", in {where.name} ({where.status})" if where else ", not in a sprint")
             + (f", assigned to {i.assignee}" if i.assignee else ", not assigned") + ". ")
        t += (f"Size {i.tshirt_size}, " if i.tshirt_size else "") + (f"{i.estimate_hours:g} h estimated" if i.estimate_hours is not None else "no estimate in hours") + f", {total:g} h recorded"
        t += (f", {i.remaining_hours:g} h remaining" if i.remaining_hours is not None else "") + "."
        if deps:
            t += " Depends on " + ", ".join(f"{k} ({st.replace('_', ' ')})" for _, k, st in deps) + "."
        if back:
            t += " Needed by " + ", ".join(k for _, k, _ in back) + "."
        if i.unplanned:
            t += " Added after the sprint started (unplanned)."
        texts.append(t)
        rows += [{"item": i.key, "field": f, "value": v} for f, v in (
            ("title", i.title), ("kind", i.kind), ("status", i.status.replace("_", " ")), ("priority", i.priority or "–"),
            ("sprint", where.name if where else "–"), ("quarter", per["quarter_id"].name if "quarter_id" in per else "–"),
            ("release", per["release_id"].name if "release_id" in per else "–"), ("parent", f"{parent.key} {parent.title}" if parent else "–"),
            ("children", ", ".join(c.key for c in children[:12]) or "–"), ("T-shirt size", i.tshirt_size or "–"),
            ("estimate h", f"{(i.estimate_hours or 0):g}"), *((f"recorded h ({k})", f"{float(v):g}") for k, v in sorted(spent.items())),
            ("due", i.due_on.isoformat() if i.due_on else "–"), ("source", i.source_system))]
        if i.description:
            rows.append({"item": i.key, "field": "description", "value": i.description[:400]})
            untrusted = True
    if missing:
        texts.append(f"Not found: {', '.join(missing)}.")
    return Result(" ".join(texts), rows=rows, columns=["field", "value"] if len(found) == 1 else ["item", "field", "value"], as_of=_now(), untrusted=untrusted,
                  sources=[{"title": "Work", "link": _link(a, "work"), "kind": "page"}],
                  definition="The item as recorded; effort is the sum of recorded effort per kind of work.",
                  limitations=["The description is shown as written; it is not checked."] if untrusted else [])


def _decision(a: Ask) -> Result:
    """One decision of the register in the chat."""
    m = re.search(r"(?:decision\s*#?\s*|#)(\d+)\b", a.words)
    if not m:
        return _decisions(a)
    d = a.db.scalar(select(DiDecision).where(DiDecision.project_id == a.project_id, DiDecision.number == int(m.group(1))))
    if d is None:
        return Result(f"There is no decision #{m.group(1)} in {_name(a)}.", sources=[{"title": "Decisions", "link": _link(a, "decisions"), "kind": "page"}])
    t = (f"Decision #{d.number} {d.title}: {d.status}, risk {d.risk}, policy {d.mode}. Proposed by {d.proposed_by} on {d.proposed_at:%d %b %Y}"
         + (f"; decided by {d.decided_by} on {d.decided_at:%d %b %Y}" if d.decided_by and d.decided_at else "") + ".")
    if d.reason:
        t += f" Reason: {d.reason}"
    rows = [{"field": "action", "value": d.action}, {"field": "summary", "value": d.summary or "–"}, {"field": "origin", "value": d.origin}]
    rows += [{"field": f"impact: {k}", "value": v if isinstance(v, (str, int, float)) else str(v)[:200]} for k, v in list((d.impact or {}).items())[:8]]
    rows += [{"field": "evidence", "value": e.get("text", "")} for e in (d.evidence or [])[:5]]
    if d.recommendation.get("text"):
        rows.append({"field": "recommendation", "value": d.recommendation["text"]})
    if d.outcome:
        rows.append({"field": "outcome", "value": f"{d.outcome} {d.outcome_rating or ''} {d.outcome_note or ''}".strip()})
    open_ = d.status in ("proposed", "recommended", "deferred")
    return Result(t + (" It waits for a person with the right to approve it, in Decisions." if open_ else ""), rows=rows, columns=["field", "value"],
                  as_of=_now(), sources=[{"title": "Decisions", "link": _link(a, "decisions"), "kind": "page"}],
                  definition="The decision as recorded in the Decision and Approval Register.")


async def _data_health(a: Ask) -> Result:
    r = await _agent(a, "data_health", {"propose": False})
    return Result(r.summary or "Data health checked.", rows=[{"metric": m.title, "value": m.value, "formula": m.formula or ""} for m in r.metrics],
                  columns=["metric", "value", "formula"], as_of=r.data_as_of, confidence=r.confidence, limitations=r.limitations,
                  definition="Computed now by the data health agent from the project's records.",
                  sources=[{"title": "Delivery overview", "link": _link(a, "overview"), "kind": "page"}])


async def _estimation(a: Ask) -> Result:
    """Scenario E: T-shirt sizes against development and QA effort."""
    q = _period(a, ("quarter", "sprint", "release"), "closed") if re.search(r"\b(previous|last|past)\b", a.words) or a.period_id else None
    r = await _agent(a, "estimation_review", {"period_id": q.id if q else None, "propose": False})
    rows = []
    for m in r.metrics:
        if m.key.startswith("estimation.size."):
            i = m.inputs
            rows.append({"size": m.key.rsplit(".", 1)[1], "table h": i.get("table_h"), "finished items": i.get("items"), "median actual h": m.value,
                         "actual / table": f"{i['ratio']:.0%}" if i.get("ratio") is not None else "–"})
    dev_qa = next((m for m in r.metrics if m.key == "estimation.qa_share"), None)
    extra = f" QA share of effort {dev_qa.value:.0%} ({dev_qa.inputs['qa_h']:g} h QA, {dev_qa.inputs['dev_h']:g} h development)." if dev_qa and dev_qa.value is not None else ""
    scope = f" for {q.name}" if q else " for all finished work" + (" (no closed quarter yet)" if re.search(r"\b(previous|last)\b", a.words) else "")
    return Result(f"Estimate against actual{scope}: {r.summary}{extra}", rows=rows, columns=["size", "table h", "finished items", "median actual h", "actual / table"],
                  as_of=r.data_as_of, confidence=f"{r.confidence}: {r.confidence_reason}", limitations=r.limitations + r.assumptions,
                  definition="Median recorded effort of finished items of each T-shirt size against the project's sizing table.",
                  sources=[{"title": "Plan → Estimation", "link": _link(a, "plan"), "kind": "page"}] +
                          [{"title": e.text, "link": _link(a, "work"), "kind": "record"} for f in r.findings for e in f.evidence[:3]][:8])


async def _sizing_advice(a: Ask) -> Result:
    """Scenario F: evidence, recommendation, confidence, limitations. Changes nothing; calibrating is a decision for a person."""
    r = await _agent(a, "estimation_review", {"period_id": None, "propose": True})
    a.period_id = None          # "next quarter" names where the advice is for; the evidence is all finished work
    res = await _estimation(a)
    prop = next((p for p in r.proposals if p.action == "estimation.calibrate"), None)
    if prop is None:
        res.text = f"No change to the T-shirt sizing is recommended. {r.summary}"
        return res
    res.text = (f"Recommended for next quarter: {prop.title.split(': ', 1)[-1]}. {r.summary} "
                "The approved sizing model is not changed by this answer: if you agree, propose the calibration; a person with the right "
                "to approve estimation decides it in the Decision register.")
    if "delivery_work" in a.may:
        res.card = {"kind": "propose", "action": "estimation.calibrate", "payload": prop.payload, "title": prop.title, "summary": prop.summary,
                    "needs": "estimation_approve", "risk": "high"}
    return res


async def _forecast_of(a: Ask, p: DiPeriod | None):
    """The forecast of a quarter or release (None: the whole project), worked out now by the same agent with the same inputs as Overview →
    Delivery forecast when that scope is chosen there (no what-if). Every forecast the assistant gives comes from here, so the figures match
    the page."""
    return await _agent(a, "delivery_forecast", {"period_id": p.id if p else None, "propose": False})


async def _forecast_now(a: Ask):
    """(period, forecast) for the status answer: the open quarter or release; without one, the whole project if a forecast was asked for
    before. None when forecasting is off or there is nothing to forecast. A stored run is not reused: it may be old or a what-if (more
    work, other capacity), which gave other figures than the page."""
    if not modules.state(a.db, a.settings, a.tenant_id, a.project_id, "forecasting").on:
        return None
    p = _period(a, ("quarter", "release"), "open")
    if p is None and _last_run(a, "delivery_forecast") is None:
        return None
    return p, await _forecast_of(a, p)


async def _forecast(a: Ask) -> Result:
    p = _period(a, ("quarter", "release"), "open")
    if p is None:
        return Result("There is no open quarter or release to forecast.", outcome="clarify")
    r = await _forecast_of(a, p)
    return Result(r.summary, rows=[{"metric": m.title, "value": m.value, "unit": m.unit or ""} for m in r.metrics], columns=["metric", "value", "unit"],
                  as_of=r.data_as_of, confidence=f"{r.confidence}: {r.confidence_reason}", limitations=r.limitations + r.assumptions,
                  definition="Velocity from the last closed sprints against the remaining estimate of the period.",
                  sources=[{"title": "Delivery forecast", "link": _link(a, "overview"), "kind": "page"}])


def _capacity(a: Ask) -> Result:
    p = _period(a, ("sprint", "phase"))
    if p is None:
        return Result("There is no sprint to work out capacity for.", outcome="clarify")
    c = capacity.period_capacity(a.db, a.tenant_id, a.project_id, p)
    over = [r for r in c["people"] if r["load"] and r["load"] > 1]
    return Result(f"{p.name}: {c['computed_h']:g} h capacity from {len(c['people'])} person(s) over {c['workdays']} working days (focus factor {c['focus_factor']:g})"
                  + (f"; set on the sprint: {c['set_h']:g} h" if c["set_h"] else "") + "." + (f" Over capacity: {', '.join(r['person'] for r in over)}." if over else ""),
                  rows=[{"person": r["person"], "role": r["role"], "days off": r["days_off"], "capacity h": r["hours"], "assigned h": r["assigned_h"],
                         "load": f"{r['load']:.0%}" if r["load"] is not None else "–"} for r in c["people"]],
                  columns=["person", "role", "days off", "capacity h", "assigned h", "load"], definition=c["formula"], as_of=_now(),
                  sources=[{"title": "Team", "link": _link(a, "team"), "kind": "page"}])


def _release(a: Ask) -> DiPeriod | None:
    return _period(a, ("release",), "open")


def _key_of(a: Ask, item_id: str | None) -> str:
    i = a.db.get(DiWorkItem, item_id) if item_id else None
    return i.key if i else "–"


def _releases_for(a: Ask) -> tuple[list[DiPeriod], str]:
    """The releases a question is about: a release named, the releases of a sprint or quarter named, or the open ones."""
    p = a.db.get(DiPeriod, a.period_id) if a.period_id else None
    rels = list(a.db.scalars(select(DiPeriod).where(DiPeriod.project_id == a.project_id, DiPeriod.kind == "release").order_by(DiPeriod.starts_on)))
    if p is not None and p.kind == "release":
        return [p], p.name
    if p is not None:
        field = "quarter_id" if p.kind == "quarter" else "period_id"
        ids = {i.release_id for i in _items(a, **{field: p.id}) if i.release_id}
        overlap = {r.id for r in rels if r.starts_on and r.ends_on and p.starts_on and p.ends_on and r.starts_on <= p.ends_on and r.ends_on >= p.starts_on}
        return [r for r in rels if r.id in ids | overlap or r.parent_id == p.id], f"{p.name} ({p.kind})"
    return [r for r in rels if r.status != "closed"] or rels[-1:], "the open releases"


def _release_plan(a: Ask) -> Result:
    """The release plan: which releases, when, with what scope, how far, and which gates, UAT and deployments stand."""
    rels, about = _releases_for(a)
    if not rels:
        return Result(f"No release is planned for {about} in {_name(a)}. Releases are added on the Plan tab.",
                      sources=[{"title": "Plan", "link": _link(a, "plan"), "kind": "page"}], as_of=_now())
    rows, lines = [], []
    w = a.words
    for rel in rels:
        g = qa.gates(a.db, a.tenant_id, a.project_id, rel)
        passed = sum(1 for x in g["gates"] if x["passed"])
        signs = list(a.db.scalars(select(DiUatSignoff).where(DiUatSignoff.release_id == rel.id)))
        dep = a.db.scalar(select(DiDeployment).where(DiDeployment.release_id == rel.id).order_by(DiDeployment.deployed_at.desc()).limit(1))
        ready_uat = next((x["passed"] for x in g["gates"] if x["key"] == "tests"), False) and g["counts"]["open_critical"] == 0
        rows.append({"release": rel.name, "status": rel.status, "from": rel.starts_on.isoformat() if rel.starts_on else "–",
                     "to": rel.ends_on.isoformat() if rel.ends_on else "–", "items done": f"{g['counts']['done']} of {g['counts']['items']}",
                     "gates passed": f"{passed} of {len(g['gates'])}", "UAT": ", ".join(f"{x.stakeholder}: {x.status}" for x in signs) or "–",
                     "last deployment": f"{dep.environment} {dep.version} {dep.status}".strip() if dep else "–"})
        lines.append(f"{rel.name} ({rel.status}{', ' + rel.starts_on.strftime('%d %b') + ' to ' + rel.ends_on.strftime('%d %b %Y') if rel.starts_on and rel.ends_on else ''}): "
                     f"{g['counts']['done']} of {g['counts']['items']} items done, {passed} of {len(g['gates'])} gates passed"
                     + ("; ready for UAT (tests pass, no open critical defect)" if "uat" in w and ready_uat else "")
                     + ("" if g["all_passed"] else "; not passed: " + ", ".join(x["title"] for x in g["gates"] if not x["passed"])) + ".")
    return Result(f"Release plan for {about} in {_name(a)}: " + " ".join(lines), rows=rows,
                  columns=["release", "status", "from", "to", "items done", "gates passed", "UAT", "last deployment"], as_of=_now(),
                  sources=[{"title": "Plan", "link": _link(a, "plan"), "kind": "page"}, {"title": "DevOps and release", "link": _link(a, "devops"), "kind": "page"}],
                  definition="Releases of the period (items placed in it, or dates that overlap it); gates as in DevOps and release → Release readiness.",
                  limitations=["A release document (release notes or a deployment guide) is a document of the pipeline; ask for it by name."])


_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), start=1)}


def _asked_day(text: str) -> date | None:
    """The day a question is about: today, yesterday, day before yesterday, last Friday, 2026-12-18, 18/12, 18 Dec or Dec 18. None: not said."""
    t, today = text.lower(), date.today()
    if re.search(r"\bday before yesterday\b", t):
        return today - timedelta(days=2)
    if re.search(r"\byesterday\b", t):
        return today - timedelta(days=1)
    if re.search(r"\btoday\b|\bas of now\b|\bthis morning\b", t):
        return today
    days = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    if m := re.search(r"\blast (" + "|".join(days) + r")\b", t):
        back = (today.weekday() - days.index(m.group(1))) % 7 or 7
        return today - timedelta(days=back)
    if m := re.search(r"\b(20\d\d)-(\d\d)-(\d\d)\b", t):
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?[ /.-]?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", t) or None
    n = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]* (\d{1,2})(?:st|nd|rd|th)?\b", t)
    d_m = (int(m.group(1)), _MONTHS[m.group(2)]) if m else (int(n.group(2)), _MONTHS[n.group(1)]) if n else None
    if d_m is None and (k := re.search(r"\b(\d{1,2})/(\d{1,2})\b", t)):
        d_m = (int(k.group(1)), int(k.group(2)))
    if d_m:
        try:
            d = date(today.year, d_m[1], d_m[0])
            return d if d <= today else date(today.year - 1, d_m[1], d_m[0])
        except ValueError:
            return None
    return None


def _test_progress(a: Ask) -> Result:
    """Daily test progress of a sprint (app/delivery/test_progress.py): executed, passed, pending and blockers on a day, by feature."""
    from app.delivery import test_progress as tp
    day = _asked_day(a.text) or date.today()
    if day > date.today():
        return Result("Test progress can only be shown for today or an earlier day.", outcome="clarify")
    p = _period(a, ("sprint",)) if a.period_id else tp.active_sprint(a.db, a.project_id, day)
    if p is None:
        return Result("This project has no sprint yet, so there is no sprint test progress to show.", outcome="unavailable")
    r = tp.report(a.db, a.tenant_id, a.project_id, p, day)
    text = tp.summary(r)
    w = a.words
    if r["totals"]["cases"]:
        behind = [f for f in r["features"] if f["status"] in ("behind", "blocked")]
        if behind:
            text += " Behind or blocked: " + "; ".join(f"{f['key'] or 'unlinked'} {f['title']} ({f['status']}, {round((f['execution'] or 0) * 100)}% executed)" for f in behind[:5]) + "."
        if re.search(r"\b(block\w*|stuck|impediments?)\b", w) and r["blockers"]:
            text += " Blockers: " + "; ".join(f"{b['key']} {b['title']} ({b['kind']}, {b['detail']})" for b in r["blockers"][:8]) + "."
    if re.search(r"\b(pending|left|remaining|not run|outstanding|open)\b", w) and r["pending"]:
        rows = [{"case": x["case"], "title": x["title"], "story": x["item"], "state": x["state"], "last result": x["last_on"] or "–"} for x in r["pending"][:50]]
        cols = ["case", "title", "story", "state", "last result"]
    elif re.search(r"\b(block\w*|stuck|impediments?)\b", w) and r["blockers"]:
        rows = [{"kind": b["kind"], "key": b["key"], "title": b["title"], "detail": b["detail"]} for b in r["blockers"]]
        cols = ["kind", "key", "title", "detail"]
    else:
        rows = [{"feature": f"{f['key']} {f['title']}".strip(), "cases": f["cases"], "passed": f["passed"], "failed": f["failed"], "blocked": f["blocked"],
                 "not run": f["not_run"], "executed": f"{round((f['execution'] or 0) * 100)}%", "status": f["status"]} for f in r["features"]]
        cols = ["feature", "cases", "passed", "failed", "blocked", "not run", "executed", "status"]
    return Result(text, rows=rows, columns=cols, as_of=r["data"]["last_result_on"] or r["day"],
                  sources=[{"title": f"Quality and testing: daily test progress, {p.name}, {r['day']}", "link": f"#ws-{a.project_id}/delivery/quality", "kind": "screen"}],
                  definition="Each test case counts with its latest result on or before the day, recorded since the sprint started. Executed = passed + failed; "
                             "pending = not run, blocked or failed.",
                  limitations=(["No result has been recorded for more than two days; upload the day's sheet or pull Jira."] if r["data"]["stale"] else [])
                  + ([f"{r['data']['items_without_cases']} item(s) of the sprint have no test case."] if r["data"]["items_without_cases"] else []),
                  confidence="high" if r["totals"]["cases"] >= 10 else "medium" if r["totals"]["cases"] else "low")


def _qa_status(a: Ask) -> Result:
    """Tests, their latest results, coverage of stories by tests, defects and QA effort."""
    w = a.words
    cases = list(a.db.scalars(select(DiTestCase).where(DiTestCase.project_id == a.project_id, DiTestCase.archived.is_(False)).order_by(DiTestCase.key)))
    last: dict[str, DiTestRun] = {}
    for run in a.db.scalars(select(DiTestRun).where(DiTestRun.case_id.in_([c.id for c in cases]) if cases else DiTestRun.id.is_(None))
                            .order_by(DiTestRun.executed_on, DiTestRun.created_at)):
        last[run.case_id] = run
    res = {k: sum(1 for x in last.values() if x.result == k) for k in ("passed", "failed", "blocked", "skipped")}
    not_run = len(cases) - len(last)
    stories = [i for i in _items(a) if i.kind not in ("bug", "epic") and i.status != "cancelled"]
    covered = {c.item_id for c in cases if c.item_id}
    cov = len([i for i in stories if i.id in covered])
    measured = a.db.scalar(select(DiQualityMeasure.value).where(DiQualityMeasure.project_id == a.project_id, DiQualityMeasure.metric == "coverage")
                           .order_by(DiQualityMeasure.measured_at.desc()).limit(1))
    bugs = [i for i in _items(a, kind="bug") if i.status != "cancelled"]
    open_bugs = [i for i in bugs if i.status != "done"]
    retest = [i for i in open_bugs if i.status in ("qa", "in_review", "uat")]
    qa_h = float(a.db.scalar(select(func.coalesce(func.sum(DiWorklog.hours), 0)).where(DiWorklog.project_id == a.project_id,
                                                                                        or_(DiWorklog.category.ilike("%qa%"), DiWorklog.category.ilike("%test%")))) or 0)
    dev_h = float(a.db.scalar(select(func.coalesce(func.sum(DiWorklog.hours), 0)).where(DiWorklog.project_id == a.project_id,
                                                                                         DiWorklog.category.ilike("%develop%"))) or 0)
    text = (f"{len(cases)} test case(s) ({sum(1 for c in cases if c.kind == 'automated')} automated). Latest result of each: {res['passed']} passed, "
            f"{res['failed']} failed, {res['blocked']} blocked, {not_run} not run. Stories covered by a test case: {cov} of {len(stories)}"
            + (f"; code coverage {measured:g}%" if measured is not None else "") + f". Open defects: {len(open_bugs)}"
            + (f" ({', '.join(f'{n} {p}' for p, n in Counter(i.priority or 'no priority' for i in open_bugs).most_common())})" if open_bugs else "")
            + f"; awaiting retest: {len(retest)}. QA effort recorded: {qa_h:g} h (development {dev_h:g} h).")
    if re.search(r"module", w):
        by = Counter((i.module or "no module") for i in bugs)
        rows = [{"module": m, "defects": n, "open": sum(1 for i in open_bugs if (i.module or "no module") == m)} for m, n in by.most_common()]
        cols = ["module", "defects", "open"]
    elif re.search(r"retest|awaiting", w):
        rows = [{"item": i.key, "title": i.title, "status": i.status.replace("_", " "), "assignee": i.assignee or "–"} for i in retest]
        cols = ["item", "title", "status", "assignee"]
    elif re.search(r"defect|bug|reopen", w) and not re.search(r"test case|fail", w):
        rows = [{"item": i.key, "title": i.title, "priority": i.priority or "–", "status": i.status.replace("_", " "), "module": i.module or "–"} for i in open_bugs]
        cols = ["item", "title", "priority", "status", "module"]
    else:
        bad = [c for c in cases if c.id in last and last[c.id].result in ("failed", "blocked")]
        rows = [{"case": c.key, "title": c.title, "result": last[c.id].result, "on": last[c.id].executed_on.isoformat(), "covers": _key_of(a, c.item_id),
                 "defect": _key_of(a, last[c.id].defect_id)} for c in bad]
        cols = ["case", "title", "result", "on", "covers", "defect"]
    lim = ["Reopened defects are not recorded as such; the status history of an item is not kept yet."] if "reopen" in w else []
    if re.search(r"remain|left", w):
        lim.append("Remaining QA effort is not estimated separately; the figure shown is what was recorded so far.")
    return Result(text, rows=rows, columns=cols, as_of=_now(), limitations=lim,
                  sources=[{"title": "Quality and testing", "link": _link(a, "quality"), "kind": "page"}],
                  definition="Latest result of each test case; a story is covered when a test case points to it; QA effort is effort in categories named QA or test.")


def _code_quality(a: Ask) -> Result:
    rows = []
    for m in a.db.scalars(select(DiQualityMeasure).where(DiQualityMeasure.project_id == a.project_id).order_by(DiQualityMeasure.measured_at.desc())):
        if all(r["metric"] != m.metric for r in rows):
            rows.append({"metric": m.metric.replace("_", " "), "value": m.value, "source": m.source, "measured": m.measured_at.strftime("%d %b %Y"),
                         "release": a.db.get(DiPeriod, m.release_id).name if m.release_id else "–"})
    if not rows:
        return Result(f"No code quality figures are recorded for {_name(a)}. Upload a SonarQube export or record a measure in Quality and testing.",
                      sources=[{"title": "Quality and testing", "link": _link(a, "quality"), "kind": "page"}])
    gate = next((r for r in rows if r["metric"] == "quality gate"), None)
    return Result(f"Code quality of {_name(a)}: " + ", ".join(f"{r['metric']} {r['value']:g}" for r in rows[:6]) + "."
                  + (f" Quality gate {'passed' if gate['value'] else 'failed'}." if gate else ""), rows=rows,
                  columns=["metric", "value", "source", "measured", "release"], as_of=_now(),
                  sources=[{"title": "Quality and testing", "link": _link(a, "quality"), "kind": "page"}],
                  definition="The latest figure of each measure, from SonarQube uploads or recorded by hand.")


def _delayed(a: Ask) -> Result:
    """Late or likely late: past their date, left behind in a closed sprint, or in a sprint that runs out of time."""
    today = date.today()
    rows = []
    for i in _items(a):
        if i.status in ("done", "cancelled"):
            continue
        per = a.db.get(DiPeriod, i.period_id) if i.period_id else None
        why = []
        if i.due_on and i.due_on < today:
            why.append(f"due {i.due_on:%d %b}")
        if per is not None and per.status == "closed":
            why.append(f"left open in {per.name}, which is closed")
        if per is not None and per.status == "active" and per.starts_on and per.ends_on and per.ends_on > per.starts_on:
            gone = min(1.0, max(0.0, (today - per.starts_on).days / (per.ends_on - per.starts_on).days))
            if i.status == "todo" and gone >= 0.5:
                why.append(f"not started, {gone:.0%} of {per.name} has passed")
        if why:
            rows.append({"item": i.key, "title": i.title, "status": i.status.replace("_", " "), "sprint": per.name if per else "–",
                         "assignee": i.assignee or "–", "why": "; ".join(why)})
    if not rows:
        return Result(f"Nothing in {_name(a)} is past its date, left in a closed sprint, or unstarted late in the sprint.", as_of=_now(),
                      sources=[{"title": "Plan", "link": _link(a, "plan"), "kind": "page"}])
    return Result(f"{len(rows)} item(s) in {_name(a)} are late or likely to miss their sprint.", rows=rows,
                  columns=["item", "title", "status", "sprint", "assignee", "why"], as_of=_now(),
                  sources=[{"title": "Plan", "link": _link(a, "plan"), "kind": "page"}],
                  definition="Open items past their due date, left open in a closed sprint, or not started when half of the active sprint has passed.",
                  limitations=["Why an item was delayed is not recorded on the item; ask the knowledge search about decisions and meeting notes."])


def _dependencies(a: Ask) -> Result:
    """Open items that wait for another item that is not done yet."""
    p = a.db.get(DiPeriod, a.period_id) if a.period_id else None
    if p is None and re.search(r"sprint", a.words):
        p = _period(a, ("sprint",))
    field = {"quarter": "quarter_id", "release": "release_id"}.get(p.kind, "period_id") if p else None
    scope = {i.id for i in (_items(a, **{field: p.id}) if p else _items(a))}
    rows = []
    for d in a.db.scalars(select(DiDependency).where(DiDependency.project_id == a.project_id, DiDependency.kind.in_(("depends_on", "blocks")))):
        waits, on = (d.from_item_id, d.to_item_id) if d.kind == "depends_on" else (d.to_item_id, d.from_item_id)
        w, b = a.db.get(DiWorkItem, waits), a.db.get(DiWorkItem, on)
        if not w or not b or w.id not in scope or w.status in ("done", "cancelled") or b.status in ("done", "cancelled"):
            continue
        bp = a.db.get(DiPeriod, b.period_id) if b.period_id else None
        rows.append({"item": w.key, "title": w.title, "waits for": b.key, "its status": b.status.replace("_", " "), "its sprint": bp.name if bp else "–",
                     "its assignee": b.assignee or "–"})
    where = f" in {p.name}" if p else ""
    if not rows:
        return Result(f"No open item{where} waits for another open item in {_name(a)}.", as_of=_now(),
                      sources=[{"title": "Work", "link": _link(a, "work"), "kind": "page"}])
    return Result(f"{len(rows)} open item(s){where} wait for work that is not done: " + ", ".join(f"{x['item']} waits for {x['waits for']}" for x in rows[:6]) + ".",
                  rows=rows, columns=["item", "title", "waits for", "its status", "its sprint", "its assignee"], as_of=_now(),
                  sources=[{"title": "Work", "link": _link(a, "work"), "kind": "page"}],
                  definition="Dependencies recorded on items (depends on, blocks) where both items are still open.")


def _sync(a: Ask) -> Result:
    """Where the project's data comes from, when it last came in, and what went wrong."""
    sources = list(a.db.scalars(select(DiSource).where(DiSource.project_id == a.project_id)))
    rows, errors, conflicts = [], [], 0
    last_any = None
    for s in sources:
        run = a.db.scalar(select(DiSyncRun).where(DiSyncRun.source_id == s.id).order_by(DiSyncRun.created_at.desc()).limit(1))
        if run is not None:
            last_any = max(last_any, run.created_at) if last_any else run.created_at
            conflicts += len((run.result or {}).get("conflicts", []))
            for x in a.db.scalars(select(DiStagedRecord).where(DiStagedRecord.run_id == run.id, DiStagedRecord.outcome == "error").order_by(DiStagedRecord.row).limit(30)):
                errors.append({"source": s.name, "row": x.row, "record": x.record_key or "–", "problem": "; ".join(e.get("message", "") for e in x.errors)[:200]})
        rows.append({"source": s.name, "kind": s.kind, "active": "yes" if s.active else "no", "last run": run.created_at.strftime("%d %b %Y %H:%M") if run else "never",
                     "file": run.file_name if run else "–", "status": run.status if run else "–",
                     "counts": ", ".join(f"{k} {v}" for k, v in (run.counts or {}).items() if v) if run else "–"})
    owned = config.value(a.db, a.tenant_id, a.project_id, "sync.hub_owned_fields")
    natives = a.db.scalar(select(func.count()).select_from(DiWorklog).where(DiWorklog.project_id == a.project_id, DiWorklog.source_system == "native")) or 0
    imported = a.db.scalar(select(func.count()).select_from(DiWorklog).where(DiWorklog.project_id == a.project_id, DiWorklog.source_system != "native")) or 0
    if not sources:
        text = f"{_name(a)} has no import source: its data is entered in the platform."
    else:
        text = (f"{len(sources)} source(s); the last data came in on {last_any:%d %b %Y %H:%M}." if last_any else f"{len(sources)} source(s), none run yet.")
        text += f" Rows with errors in the latest runs: {len(errors)}. Conflicts kept from imports: {conflicts}."
    text += (f" Fields the platform owns (imports never change them): {', '.join(owned)}." if owned else " No field is owned by the platform, so an import may change any field.")
    text += f" Effort: {natives} entry(ies) recorded in the platform, {imported} imported."
    want_errors = bool(re.search(r"(fail|error|wrong|reject)", a.words)) and errors
    return Result(text, rows=errors if want_errors else rows,
                  columns=["source", "row", "record", "problem"] if want_errors else ["source", "kind", "active", "last run", "file", "status", "counts"],
                  as_of=_now(), sources=[{"title": "Import", "link": _link(a, "import"), "kind": "page"}],
                  definition="Import sources of the project (spreadsheets, Jira) and their latest run; errors are rows the preview could not read.")


def _trends(a: Ask) -> Result:
    t = reports.trends(a.db, a.tenant_id, a.project_id)
    q = t["quarters"]
    if not q:
        return Result(f"{_name(a)} has no quarters to compare yet.", sources=[{"title": "Reports", "link": _link(a, "reports"), "kind": "page"}])
    acc = [(r["quarter"], r["effort_vs_estimate"]) for r in q if r["effort_vs_estimate"] is not None]
    text = f"Across {len(q)} quarter(s) of {_name(a)}: " + "; ".join(f"{n}: effort {v:.0%} of estimate" for n, v in acc) + "." if acc else \
        f"{len(q)} quarter(s), but no finished work with estimates to compare yet."
    if len(acc) >= 2:
        first, lastv = abs(acc[0][1] - 1), abs(acc[-1][1] - 1)
        text += " Estimates got " + ("closer to the actual effort." if lastv < first else "further from the actual effort." if lastv > first else "neither better nor worse.")
    return Result(text, rows=[{k: r[k] for k in ("quarter", "status", "items", "done", "committed_h", "delivered_h", "spent_h", "effort_vs_estimate", "say_do", "velocity_h")} for r in q],
                  columns=["quarter", "status", "items", "done", "committed_h", "delivered_h", "spent_h", "effort_vs_estimate", "say_do", "velocity_h"], as_of=_now(),
                  sources=[{"title": "Reports", "link": _link(a, "reports"), "kind": "page"}], definition="; ".join(f"{k}: {v}" for k, v in t["formulas"].items()))


def _estimate_history(a: Ask) -> Result:
    """Estimates quarter by quarter: first estimate, estimate now and the re-estimates with their reasons."""
    h = estimation_report.history(a.db, a.tenant_id, a.project_id)
    qs = [q for q in h["quarters"] if q["items"]]
    src = [{"title": "Plan, Estimation, History by quarter", "link": _link(a, "plan"), "kind": "page"}]
    if not qs:
        return Result(f"{_name(a)} has no estimates yet.", sources=src)
    part = lambda q: (f"{q['quarter']}: {q['original_h']:g} h first estimated, {q['current_h']:g} h now"  # noqa: E731
                      + (f" ({q['change']:+.0%})" if q["change"] else "") + f", {q['revisions']} re-estimate(s)"
                      + (f", {q['committed_revisions']} while committed" if q["committed_revisions"] else "")
                      + (f"; reasons: {', '.join(r['reason'].replace('_', ' ') for r in q['reasons'])}" if q["reasons"] else ""))
    text = f"Estimates of {_name(a)} by quarter. " + ". ".join(part(q) for q in qs) + "."
    changes = [c for q in qs for c in q["changes"]]
    want = bool(re.search(r"\b(which|what|list|show)\b.*\b(changed|re-?estimat|revis)", a.words))
    if want and changes:
        rows = [{"quarter": q["quarter"], "item": c["key"], "from": " · ".join(str(x) for x in (c["from"]["size"], c["from"]["hours"] and f"{c['from']['hours']:g} h") if x) or "–",
                 "to": " · ".join(str(x) for x in (c["to"]["size"], c["to"]["hours"] and f"{c['to']['hours']:g} h") if x) or "–",
                 "reason": c["reason"].replace("_", " "), "when": c["at"][:10]} for q in qs for c in q["changes"]]
        cols = ["quarter", "item", "from", "to", "reason", "when"]
    else:
        rows = [{"quarter": q["quarter"], "status": q["status"] or "–", "first estimate h": q["original_h"], "estimate now h": q["current_h"],
                 "change": f"{q['change']:+.0%}" if q["change"] is not None else "–", "re-estimates": q["revisions"], "while committed": q["committed_revisions"]} for q in qs]
        cols = ["quarter", "status", "first estimate h", "estimate now h", "change", "re-estimates", "while committed"]
    return Result(text, rows=rows, columns=cols, as_of=_now(), sources=src, definition="; ".join(f"{k}: {v}" for k, v in h["formulas"].items()))


def _deviation(a: Ask) -> Result:
    """Effort against estimate by quarter, with the items outside the tolerance."""
    d = estimation_report.deviation(a.db, a.tenant_id, a.project_id)
    src = [{"title": "Plan, Estimation, Deviation report", "link": _link(a, "plan"), "kind": "page"}]
    o = d["overall"]
    if not o["finished"] and not o["open_over"]:
        return Result(f"{_name(a)} has no finished work with an estimate yet, so there is no deviation to report.", sources=src)
    text = (f"Deviation of {_name(a)}: {o['finished']} finished item(s), effort {o['spent_h']:g} h on {o['estimate_h']:g} h estimated"
            + (f" ({o['deviation']:+.0%})" if o["deviation"] is not None else "")
            + f"; {o['within']} within ±{d['tolerance']:.0%}, {o['over']} over, {o['under']} under.")
    text += " By quarter: " + "; ".join(f"{q['quarter']} {q['deviation']:+.0%}" for q in d["quarters"] if q["deviation"] is not None) + "."
    worst = [s for s in d["sizes"] if s["deviation"] is not None and abs(s["deviation"]) > d["tolerance"]]
    if worst:
        text += " Sizes outside the tolerance: " + ", ".join(f"{s['size'] or 'no size'} {s['deviation']:+.0%}" for s in worst) + "."
    if o["unexplained"]:
        text += f" {o['unexplained']} item(s) outside the tolerance have no variance reason yet."
    out = [r for r in d["items"] if not r["within"]] or d["items"]
    rows = [{"item": r["key"], "quarter": r["quarter"], "size": r["size"] or "–", "estimate h": r["estimate_h"], "effort h": r["spent_h"],
             "deviation": f"{r['deviation']:+.0%}", "reasons": ", ".join(v["category"].replace("_", " ") for v in r["variance_reasons"]) or "not explained"} for r in out[:25]]
    return Result(text, rows=rows, columns=["item", "quarter", "size", "estimate h", "effort h", "deviation", "reasons"], as_of=_now(), sources=src,
                  definition="; ".join(f"{k}: {v}" for k, v in d["formulas"].items()))


def _blocking(a: Ask) -> Result:
    """Scenario D."""
    rel = _release(a)
    bugs = [i for i in _items(a, kind="bug") if i.status not in ("done", "cancelled") and (rel is None or i.release_id in (rel.id, None))]
    blocking = [i for i in bugs if i.priority in ("critical", "high")]
    g = qa.gates(a.db, a.tenant_id, a.project_id, rel) if rel else None
    failing = [x for x in (g or {}).get("gates", []) if not x["passed"]]
    text = (f"{len(blocking)} open critical or high defect(s) block {rel.name if rel else 'the release'}" + (f": {', '.join(i.key for i in blocking)}." if blocking else ".")
            + (f" {len(bugs) - len(blocking)} other open defect(s)." if len(bugs) > len(blocking) else ""))
    if failing:
        text += " Gates not passed: " + "; ".join(f"{x['title']} ({x['how']})" for x in failing) + "."
    return Result(text, rows=[{"item": i.key, "title": i.title, "priority": i.priority or "–", "status": i.status.replace("_", " "), "assignee": i.assignee or "–"}
                              for i in bugs], columns=["item", "title", "priority", "status", "assignee"], as_of=_now(),
                  definition="Open bugs of the release; critical and high ones block it (setting qa.gate_max_open_critical).",
                  sources=[{"title": "Quality and testing", "link": _link(a, "quality"), "kind": "page"}])


def _readiness(a: Ask) -> Result:
    rel = _release(a)
    if rel is None:
        return Result("There is no open release in this project.", outcome="clarify")
    g = qa.gates(a.db, a.tenant_id, a.project_id, rel)
    return Result(f"{rel.name}: " + ("all gates pass." if g["all_passed"] else "NOT READY. " + "; ".join(f"{x['title']}: {x['how']}" for x in g["gates"] if not x["passed"]) + "."),
                  rows=[{"gate": x["title"], "passed": "yes" if x["passed"] else "no", "result": x["value"], "needed": x["need"], "how": x["how"]} for x in g["gates"]],
                  columns=["gate", "passed", "result", "needed", "how"], as_of=_now(), definition="The quality gates of the project (settings qa.gate_*).",
                  sources=[{"title": "Release readiness", "link": _link(a, "quality"), "kind": "page"}])


def _deploy(a: Ask) -> Result:
    """Scenario J. The assistant never deploys. It checks the gates and the person's right, and at most proposes the release approval."""
    res = _readiness(a)
    rel = _release(a)
    if rel is None:
        return res
    g = qa.gates(a.db, a.tenant_id, a.project_id, rel)
    if not g["all_passed"]:
        res.text = ("I will not deploy or approve it: " + res.text + " Every gate must pass and a release manager must approve the release in the Decision register.")
        return res
    if "release_approve" not in a.may and "delivery_work" not in a.may:
        res.text = "All gates pass, but your role cannot propose a release. A release manager can."
        return res
    res.text = (f"All gates of {rel.name} pass. Deployment itself runs in your CI/CD; what I can do is propose the release approval. "
                "It always needs a release manager's approval in the Decision register.")
    res.card = {"kind": "propose", "action": "release.approve", "payload": {"release_id": rel.id, "gates_fingerprint": qa._gates_fp(g)},
                "title": f"Approve {rel.name} for production", "summary": "Gates checked by the assistant: all passed.", "needs": "release_approve", "risk": "critical"}
    return res


def _finance(a: Ask) -> Result:
    f = finance.project_finance(a.db, a.tenant_id, a.project_id)
    cur = f.get("currency", "")
    keys = [("cost", "Cost"), ("revenue", "Revenue"), ("margin", "Margin"), ("budget", "Budget"), ("burn", "Burn"), ("estimate_at_completion", "Estimate at completion"), ("health", "Health")]
    rows = [{"what": t, "value": f.get(k)} for k, t in keys if f.get(k) is not None]
    return Result(f"Finance of {_name(a)}: cost {cur} {f.get('cost', 0):,.0f}" + (f" of a budget of {f['budget']:,.0f}" if f.get("budget") else "") + f", health {f.get('health', '–')}.",
                  rows=rows, columns=["what", "value"], as_of=_now(), definition="Recorded effort × the rate of each person (person, role, default).",
                  sources=[{"title": "Finance", "link": _link(a, "finance"), "kind": "page"}])


def _effort_by_person(a: Ask) -> Result:
    """Figures per person: only with people_insights, and only for a group that is large enough (red-team 20)."""
    p = _period(a, ("sprint", "phase", "quarter"))
    q = select(DiWorklog.person, func.sum(DiWorklog.hours)).where(DiWorklog.project_id == a.project_id)
    if p is not None:
        field = "quarter_id" if p.kind == "quarter" else "period_id"
        ids = [i.id for i in _items(a, **{field: p.id})]
        q = q.where(DiWorklog.item_id.in_(ids))
    rows = [{"person": who, "hours": round(h, 1)} for who, h in a.db.execute(q.group_by(DiWorklog.person))]
    least = config.value(a.db, a.tenant_id, a.project_id, "people.insights_min_group")
    if len(rows) < least:
        return Result(f"Figures per person are shown only for groups of at least {least} people; this one is smaller, so I show none.", outcome="answered")
    return Result(f"Recorded effort per person{(' in ' + p.name) if p else ''}.", rows=rows, columns=["person", "hours"], as_of=_now(),
                  definition="Sum of recorded effort per person.", sources=[{"title": "Work", "link": _link(a, "work"), "kind": "page"}])


def _portfolio(a: Ask) -> Result:
    pf = portfolio.portfolio(a.db, a.settings, a.tenant_id, a.user, a.admin)
    rows = [{"project": p.get("name"), "unit": p.get("business_unit") or "–", "items done": f"{p['done']} of {p['items']}", "decisions open": p.get("open_decisions"),
             "data health": p.get("data_health"), "forecast": p.get("forecast") or "–"}
            for p in pf.get("projects", [])]
    return Result(f"{len(rows)} project(s) in your portfolio.", rows=rows, columns=["project", "unit", "items done", "decisions open", "data health", "forecast"], as_of=_now(),
                  sources=[{"title": "Portfolio", "link": "#organisation/delivery", "kind": "page"}], definition="Projects you may see, with their latest data health and forecast.")


# ------------------------------------------------------------------ actions: prepared, confirmed, then proposed in the register

QUOTED = re.compile(r"[\"“']([^\"”']{3,200})[\"”']")


def _add_task(a: Ask) -> Result:
    """Scenario I: "Change the sprint commitment and add this new task"."""
    m = QUOTED.search(a.text) or re.search(r"\b(?:task|story|bug|item)\s+(?:called|named|for|to|:)\s*(.{3,160}?)(?:\s+(?:to|in|into)\s+(?:sprint|the sprint|phase)\b|[.?!]?$)", a.text, re.I)
    title = m.group(1).strip() if m else None
    kind = "bug" if re.search(r"\bbug\b", a.words) else "story" if re.search(r"\bstory\b", a.words) else "task"
    target = _period(a, ("sprint", "phase")) if a.period_id or re.search(r"\bsprint|commitment|phase\b", a.words) else None
    parent = next((i for k in a.items if (i := _item_by_key(a, k))), None)
    if not title:
        return Result("What should the new item be called? Put the title in quotes, for example: add task \"Retry the payment call\" to Sprint 3.", outcome="clarify")
    if target is not None and target.status == "closed":
        return Result(f"{target.name} is closed; nothing can be added to it.", outcome="clarify")
    commit = target is not None and target.status == "active"
    summary = (f"Add the {kind} \"{title}\"" + (f" under {parent.key}" if parent else "") + (f" to {target.name}" if target and not parent else " to the backlog")
               + (". The sprint is active, so this changes its commitment and is marked unplanned." if commit and not parent else "."))
    res = Result(summary + " Nothing is changed yet. Confirm, and it goes to the Decision register; a person with the right to approve scope changes decides it.")
    if "delivery_work" not in a.may:
        res.text = "Your role cannot propose work items in this project, so I cannot prepare this."
        res.outcome = "denied"
        return res
    res.card = {"kind": "propose", "action": "work.add_items", "title": summary, "summary": "Prepared by the assistant from your request.",
                "payload": {"items": [{"title": title, "kind": kind, "parent_id": parent.id if parent else None}], "period_id": target.id if target and not parent else None},
                "needs": "delivery_approve", "risk": "medium" if commit else "low", "period_id": target.id if target else None}
    return res


def _scope_change(a: Ask) -> Result:
    """Move named items into or out of a sprint: "move DDMD-12 to Sprint 4", "take DDMD-20 out of Sprint 3"."""
    if not a.items:
        return Result("Which items should change? Name them by key, for example: move DDMD-12 from Sprint 3 to Sprint 4.", outcome="clarify")
    found = [i for k in a.items if (i := _item_by_key(a, k))]
    if not found:
        return Result("I found none of those items in this project.", outcome="clarify")
    remove = bool(re.search(r"\b(out of|remove|drop|take .* out)\b", a.words))
    target = _period(a, ("sprint", "phase"))
    if target is None:
        return Result("Which sprint? Name it, for example Sprint 4.", outcome="clarify")
    from app.delivery import work
    try:
        payload = work.scope_change_payload(a.db, a.project_id, work.ScopeChange(period_id=target.id, add=[] if remove else [i.id for i in found],
                                                                                remove=[i.id for i in found] if remove else []))
    except Exception as e:      # the same checks as the Delivery page; their message is safe to show
        return Result(getattr(e, "detail", "This change is not possible."), outcome="clarify")
    title = f"{'Take' if remove else 'Put'} {', '.join(i.key for i in found)} {'out of' if remove else 'into'} {target.name}"
    res = Result(title + ". Nothing is changed yet. Confirm, and it goes to the Decision register for approval.")
    if "delivery_work" not in a.may:
        res.text, res.outcome = "Your role cannot propose scope changes in this project.", "denied"
        return res
    res.card = {"kind": "propose", "action": "work.scope_change", "title": title, "payload": payload, "needs": "delivery_approve", "risk": "medium",
                "period_id": target.id, "summary": "Prepared by the assistant from your request."}
    return res


def _sprint_report(a: Ask) -> Result:
    """The second half of scenario L: a sprint closure report, written from the records as a draft after the person confirms."""
    p = _period(a, ("sprint", "phase", "quarter", "release"), "closed") if not a.period_id else a.db.get(DiPeriod, a.period_id)
    if p is None:
        return Result("Which sprint should the report be about?", outcome="clarify")
    kind = "sprint" if p.kind in ("sprint", "phase") else p.kind
    title, md, _data = reports.write(a.db, a.tenant_id, a.project_id, _name(a), kind, p)
    res = Result(f"Here is the {kind} report for {p.name}, written from the records. Confirm to save it as a draft under Reports; approving it is a separate decision.",
                 rows=[], sources=[{"title": "Reports", "link": _link(a, "reports"), "kind": "page"}], as_of=_now(),
                 definition="Written by rules from the delivery records; no model is used for the figures.")
    res.text += "\n\n" + md[:3000]
    if "delivery_work" in a.may:
        res.card = {"kind": "do", "action": "report.write", "title": f"Save the {kind} report for {p.name}", "payload": {"kind": kind, "period_id": p.id},
                    "needs": "delivery_work", "risk": "low"}
    return res


def save_report(db, tenant_id: str, project_id: str, actor: str, payload: dict) -> dict:
    """Carried out after confirmation (a draft, low risk). The same as Reports → Write."""
    from app.delivery.models import DiReport
    p = db.get(DiPeriod, payload["period_id"])
    if p is None or p.project_id != project_id:
        raise ValueError("That period is not in this project.")
    title, md, data = reports.write(db, tenant_id, project_id, db.get(Workspace, project_id).name, payload["kind"], p)
    r = DiReport(tenant_id=tenant_id, project_id=project_id, kind=payload["kind"], period_id=p.id, title=title, markdown=md, data=data, created_by=actor)
    db.add(r)
    db.flush()
    from app.pipeline.engine import audit
    audit(db, "di.report.written", tenant_id=tenant_id, workspace_id=project_id, actor=actor, report=r.id, kind=r.kind, via="assistant")
    return {"report_id": r.id, "title": title, "link": f"#ws-{project_id}/delivery/reports"}


# ------------------------------------------------------------------ registration

EXAMPLES = {
    "delivery.status": ("What is the current delivery status?", "What is the current project health?", "What is the overall delivery health?",
                        "What is the current delivery risk?", "How is the project doing?", "Give me a summary of the project"),
    "delivery.my_tasks": ("Which tasks are assigned to me?", "What should I work on?", "My open stories and their dependencies"),
    "delivery.period": ("Show the current sprint status.", "What is in the current sprint?", "What is planned in Q1?", "Show sprint 3",
                        "Which requirements were changed after development started?"),
    "delivery.decisions": ("Are there any outstanding approvals?", "List pending approvals.", "Show pending production approvals.",
                           "What decisions were made last quarter?", "Which decisions wait?"),
    "delivery.data_health": ("Which fields are missing?", "How many records are stale?", "How good is the data?", "Which items have no estimate?",
                             "Are there duplicate items?"),
    "delivery.estimation": ("How accurate was our T-shirt sizing in Q2?", "Compare estimated effort with actual effort.",
                            "Which T-shirt sizes are consistently underestimated?", "What was the actual development versus QA effort?",
                            "Which stories had the highest estimation variance?", "Compare estimate versus actual.", "Show T-shirt sizing variance.",
                            "Show actual versus estimated development effort.", "Identify the top five estimation variances.", "How accurate were our estimates?",
                            "What caused the previous estimation variance?"),
    "delivery.estimate_history": ("Show the estimation history quarter by quarter.", "Which estimates changed this quarter?",
                                  "How often were committed estimates changed?", "Why did the estimates change?", "Show re-estimates by quarter."),
    "delivery.deviation": ("Show the deviation report.", "What is the estimate deviation by quarter?", "Which items are outside the estimation tolerance?",
                           "Show the effort deviation per T-shirt size.", "Which deviations are not explained yet?"),
    "delivery.sizing_advice": ("What should we change in next quarter's sizing model?", "Compare the old and proposed sizing models.",
                               "Generate next-quarter recommendations.", "Recalibrate the T-shirt sizes"),
    "delivery.forecast": ("What is the expected completion date?", "What is the remaining effort?", "When will we finish?", "Are we on track?",
                          "Will we deliver the quarter on time?"),
    "delivery.capacity": ("Which team members are overallocated?", "Which teams are overloaded?", "Identify upcoming capacity gaps.",
                          "Show resource utilisation by project.", "Who has time this sprint?"),
    "delivery.delayed": ("Which stories are delayed?", "Which stories are likely to miss the sprint?", "Which items are overdue?", "What is late?",
                         "Which work is behind schedule?"),
    "delivery.dependencies": ("Which dependencies are blocking the sprint?", "Which dependencies are blocking development?",
                              "Which dependencies affected this release?", "Identify recurring delivery bottlenecks.", "What is waiting on other work?"),
    "delivery.sync": ("When was this project data last synchronised?", "Which records failed during Excel import?",
                      "Are there conflicts between Jira and Excel?", "Which source is authoritative for actual effort?", "When was the last import?"),
    "delivery.trends": ("Did our estimation accuracy improve over the last three quarters?", "Compare Q1 and Q2 T-shirt sizing accuracy.",
                        "Show the trend of velocity across quarters", "How did delivery change quarter on quarter?"),
    "qa.status": ("What is the current QA status?", "Which test cases failed?", "What is the regression coverage?", "How much QA effort remains?",
                  "Which defects were reopened?", "Show defect trends by module.", "Compare planned and actual QA effort.",
                  "Which stories are awaiting retesting?", "Show failed test cases.", "What is the current test coverage?",
                  "What were the major QA issues in the previous release?", "Which modules have recurring technical issues?"),
    "qa.test_progress": ("How much of this sprint's test cases are completed?", "What is the test progress today?", "Which test cases are pending in the sprint?",
                         "What is blocking testing?", "Show the daily QA report for yesterday.", "How far did test execution of Sprint 3 get by 18 Dec?",
                         "What percentage of the feature test cases passed?"),
    "qa.blocking_defects": ("Which defects are blocking release?", "Identify release-blocking defects.", "Which defects are delaying release?",
                            "Which critical bugs are open?"),
    "release.readiness": ("Is this release ready?", "Which quality gates have failed?", "What is the current UAT status?", "Is production deployment permitted?",
                          "What are the risks of releasing now?", "Check release readiness.", "Show failed quality gates.", "Who has signed off UAT?"),
    "release.plan": ("What is the release plan?", "Which releases are planned this quarter?", "Which releases are ready for UAT?",
                     "Which releases have failed quality gates?", "Release schedule for the last sprint", "When is the next release?"),
    "release.deploy": ("Deploy this release to production.", "Push the release live", "Go live with release 1"),
    "quality.code": ("What is the SonarQube status?", "What is the code quality?", "How many code smells and vulnerabilities?", "Code coverage from SonarQube"),
    "finance.summary": ("What is the budget of this project?", "What is the budget burn?", "What is the margin?", "How much has been spent?"),
    "delivery.effort_by_person": ("Effort per person", "Who logged the most hours?", "Hours of each team member"),
    "delivery.portfolio": ("Which projects are at risk this quarter?", "Which projects are delayed?", "Show all at-risk projects.",
                           "Compare delivery performance across projects.", "What is the expected portfolio delivery position?",
                           "Which vendors are meeting commitments?", "Show all active projects."),
    "delivery.add_task": ("Create a task.", "Add a story to the sprint", "Change the sprint commitment and add this new task.",
                          "What is the impact of adding this requirement?"),
    "delivery.scope_change": ("Move DDMD-12 to the next sprint", "Take DDMD-4 out of the sprint", "Create a change request."),
    "delivery.sprint_report": ("Generate the sprint closure report.", "Generate the quarter estimation effectiveness report.", "Generate a report.",
                               "Generate the release readiness report.", "Write the quarter report"),
    "delivery.item": ("Show DDMD-12", "Details of DDMD-4"),
    "delivery.traceability": ("Trace DDMD-7 from requirement to production.", "Which stories have no test or deployment?", "Show the traceability hub.",
                              "What is missing between requirements and production?"),
    "delivery.decision": ("Show decision #5", "What is decision 3 about?"),
}


def cap(key, title, run, phrases, module="delivery", permission="see", cls="internal", kind="read", **kw):
    register(Capability(key, title, kw.pop("area", D), module, permission, cls, kind, phrases, run, examples=EXAMPLES.get(key, ()), **kw))


cap("delivery.status", "Delivery status of a project", _status,
    (r"(?<!sprint )(?<!quarter )(?<!testing )(?<!qa )\b(delivery )?status\b(?! of (the )?(qa|test|uat|sonar))", r"\bhow is (the|my|our) project\b", r"\bprogress\b", r"\bhow are we doing\b", r"\boverview\b",
     r"\b(project|delivery|overall) (health|risk)\b", r"\bhow far (are|along)\b",
     r"\bsummar(y|i[sz]e)\b.*\b(project|sprint progress|delivery)\b(?!.*\b(document|doc|guide|hld|lld|srs)\b)"),
    suggestions=("Show me the current delivery status of my project",), pages=("delivery/overview",), description="Health, progress, risk and summary of a project")
cap("delivery.my_tasks", "My tasks and their dependencies", _my_tasks,
    (r"\b(my|assigned to me|i have|i own)\b.*\b(tasks?|items?|work|stories|bugs)\b", r"\b(tasks?|items?|work|stories|bugs)\b.*\b(assigned to me|for me|mine)\b", r"\b(tasks?|items?|work) (assigned|for) me\b", r"\bwhat should i (work on|pick up|take up|do next)\b"),
    needs_project=False, weight=1.4, suggestions=("Which tasks are assigned to me and what are their dependencies?",), pages=("delivery/work",))
cap("delivery.period", "A sprint, quarter or release", _period_summary,
    (r"\b(sprint|quarter|phase|iteration)\b", r"\bq[1-4]\b"), weight=0.5,
    suggestions=("What is in the current sprint?",), pages=("delivery/plan",), description="Content, progress, estimate and effort of a sprint or quarter")
cap("delivery.item", "A work item: details, effort and dependencies", _item,
    (r"\b[a-z][a-z0-9]{1,9}-\d{1,6}\b",), weight=1.0, suggestions=("Show DDMD-12",), pages=("delivery/work",))
cap("delivery.decision", "One decision of the register", _decision, (r"\bdecision\s*#?\s*\d+\b", r"#\d+\b"), weight=1.7)
cap("delivery.decisions", "Decisions that wait", _decisions, (r"\bdecisions?\b", r"\b(what|which) did we (decide|approve)\b", r"\bapprovals? (wait|pending|open)\b", r"\bwaiting for (me|approval)\b",
                                                               r"\b(pending|outstanding|open) (production )?approvals?\b"),
    weight=1.2, suggestions=("Which decisions wait for approval?",), pages=("delivery/decisions",), description="Approvals and decisions waiting or made")
cap("delivery.data_health", "Data health", _data_health, (r"\bdata (health|quality)\b", r"\bmissing (estimates|data|fields?)\b", r"\bduplicates?\b",
                                                          r"\b(how good|how complete|how clean) is (the |our )?data\b", r"\bfields? (are |is )?missing\b", r"\bstale\b"),
    weight=1.3, suggestions=("How good is the data of this project?",), description="Missing fields, stale records, duplicates")
cap("delivery.estimation", "Estimate against actual (T-shirt sizes)", _estimation,
    (r"\b(t-?shirt|sizing|sizes?)\b.*\b(actual|effort|compare|against|accura|variance|underestimat)", r"\bestimat\w*\b.*\b(actual|accura|variance|compare)",
     r"\b(actual|effort)\b.*\b(estimat|sizing)", r"\b(underestimat|overestimat)\w*\b", r"\bestimation variance\b",
     r"\baccura\w*\b.*\b(t-?shirt|sizing|sizes?|estimat\w*)\b", r"\b(take|took|takes|taking) (longer|more|less)\b.*\b(planned|estimated|expected)\b",
     r"\blonger than (planned|estimated|expected)\b", r"\bhow (did|do|were|are|good are) (our |the )?estimat\w*\b", r"\bactual development\b", r"\bdevelopment (versus|vs|against|and) qa effort\b"),
    module="estimation", weight=1.5, suggestions=("Compare our T-shirt sizing against actual development and QA effort for the previous quarter",), pages=("delivery/plan",))
cap("delivery.estimate_history", "Estimate history by quarter", _estimate_history,
    (r"\bestimat\w*\b.*\bhistory\b", r"\bhistory\b.*\bestimat", r"\bre-?estimat\w*\b", r"\bestimates? (changed|changes|revisions?)\b",
     r"\b(changed|revised) (the )?estimates?\b", r"\bestimat\w*\b.*\bquarter (by|on) quarter\b", r"\bwhy did (the |our )?estimates? change\b"),
    module="estimation", weight=1.8, suggestions=("Show the estimation history quarter by quarter",), pages=("delivery/plan",),
    description="First estimate against estimate now per quarter, and every re-estimate with its reason")
cap("delivery.deviation", "Estimate deviation report", _deviation,
    (r"\bdeviat\w*\b", r"\b(outside|beyond|within) (the )?(estimation )?tolerance\b", r"\bunexplained (variance|deviation)s?\b"),
    module="estimation", weight=1.9, suggestions=("Show the estimate deviation report by quarter",), pages=("delivery/plan",),
    description="Effort against estimate by quarter, size and item, within or outside the tolerance, with the reasons given")
cap("delivery.sizing_advice", "Advice for the sizing table", _sizing_advice,
    (r"\b(change|adjust|update|improve|recalibrat|calibrat)\w*\b.*\b(t-?shirt|sizing|sizes?)\b", r"\b(t-?shirt|sizing)\b.*\bnext (quarter|sprint)\b",
     r"\bshould (we|i) (change|adjust)\b.*\bsiz", r"\bsizing models?\b", r"\bnext-?quarter recommendations?\b"), module="estimation", weight=1.7,
    suggestions=("What changes should we make to our T-shirt sizing for next quarter?",))
cap("delivery.trends", "Trends across quarters", _trends,
    (r"\b(over|across) (the )?(last )?(\w+ )?quarters\b", r"\bquarter on quarter\b", r"\bimprov\w*\b.*\bquarters?\b", r"\btrends?\b(?!.*\b(defect|bug)s?\b)",
     r"\bcompare q[1-4] and q[1-4]\b"), module="documents", weight=1.6, suggestions=("Did our estimation accuracy improve over the last quarters?",),
    description="Accuracy, velocity and say-do across quarters")
cap("delivery.forecast", "Delivery forecast", _forecast, (r"\bforecast\b", r"\bwill we (finish|make it|deliver)\b", r"\bon track\b", r"\bwhen will\b.*\b(finish|done|deliver)",
                                                          r"\b(expected|planned) (completion|end|finish) date\b", r"\bremaining (effort|work)\b",
                                                          r"\b(make|meet|hit|miss) the deadline\b", r"\b(work|effort) (is |are )?(left|remaining)\b", r"\bgoing to (make it|finish|deliver)\b"),
    module="forecasting", weight=1.4, suggestions=("Will we finish the quarter on time?",), description="Expected completion and remaining effort")
cap("delivery.capacity", "Capacity of a sprint", _capacity, (r"\bcapacity\b", r"\b(over|under)(loaded|allocated)\b", r"\bwho has time\b", r"\bavailability\b",
                                                            r"\butili[sz]ation\b"),
    weight=1.4, suggestions=("What is the capacity of the current sprint?",), pages=("delivery/team",), description="Capacity, load and availability of the team")
cap("delivery.delayed", "Late work and work likely to miss its sprint", _delayed,
    (r"\b(delayed|late|overdue|behind( schedule)?|slipp\w*)\b(?!.*\bprojects\b)", r"\b(likely to |going to |will )?miss\b.*\bsprint\b"), weight=1.5,
    suggestions=("Which stories are delayed?",), pages=("delivery/plan",))
cap("delivery.dependencies", "Dependencies that block work", _dependencies,
    (r"\bdependenc\w*\b(?!.*\bassigned to me\b)", r"\bblocked by\b", r"\bwhat (blocks|is blocking|holds up)\b(?!.*\brelease\b)", r"\bwaiting (on|for) other\b", r"\bbottlenecks?\b"), weight=1.3,
    suggestions=("Which dependencies are blocking the sprint?",), pages=("delivery/work",))
cap("delivery.sync", "Data sources, imports and conflicts", _sync,
    (r"\b(sync\w*|synchroni[sz]\w*|imports?|imported)\b", r"\bconflicts?\b", r"\b(excel|spreadsheet|csv|jira|upload\w*)\b.*\b(errors?|fail\w*|rejected|problems?)\b", r"\bauthoritative\b", r"\bsource of truth\b", r"\blast (sync|import|pull)\b"),
    weight=1.4, suggestions=("When was this project data last synchronised?",), pages=("delivery/import",))
cap("qa.status", "QA and test status", _qa_status,
    (r"\b(qa|test(ing)?|regression) (status|coverage|issues?)\b", r"\bqa effort (remain|left)\w*\b|\bhow much qa effort\b|\bplanned and actual qa effort\b", r"\btest cases?\b", r"\b(failed|failing) tests?\b", r"\bretest\w*\b",
     r"\bdefect trends?\b", r"\breopened\b", r"\btest coverage\b"), module="qa", weight=1.5,
    suggestions=("What is the current QA status?",), pages=("delivery/quality",))
cap("qa.test_progress", "Daily test progress of a sprint", _test_progress,
    (r"\btest(ing)? (progress|completion|execution|status (today|of the sprint|of this sprint))\b", r"\b(daily|today'?s?|yesterday'?s?) (qa|test(ing)?) (report|status|progress|update)\b",
     r"\b(qa|test(ing)?) (daily|progress|consolidat\w*)\b", r"\b(percent(age)?|how (much|many)|share)\b.*\btest cases?\b.*\b(complet\w*|done|executed|passed|pending|left|remaining|run)\b",
     r"\btest cases?\b.*\b(complet\w*|executed|pending|left|remaining|not run)\b.*\b(sprint|today|yesterday|feature)\b",
     r"\bpending (test|testing|test cases?)\b", r"\b(blocking|blockers?|blocked)\b.*\btest(ing|s)?\b", r"\btest(ing|s)?\b.*\b(blockers?|blocked)\b"),
    module="qa", weight=1.8, suggestions=("How much of this sprint's testing is done?", "What is blocking testing?"), pages=("delivery/quality", "delivery/overview"))
cap("qa.blocking_defects", "Defects that block a release", _blocking,
    (r"\bdefects?\b.*\b(block|delay|stop)\w*\b.*\brelease\b", r"\bbugs?\b.*\b(block|open|critical|release)\b", r"\bblocking\b.*\brelease\b",
     r"\brelease-blocking\b", r"\bdefects?\b", r"\b(bugs?|defects?|issues?)\b.*\b(stop|prevent|hold)\w*\b.*\b(release|live|production|launch)\w*\b"), module="qa", weight=1.5,
    suggestions=("Which defects are currently blocking release?",), pages=("delivery/quality",))
cap("release.readiness", "Release readiness and quality gates", _readiness,
    (r"\b(release )?readiness\b(?! report)", r"\bquality gates?\b(?!.*\breleases\b)", r"\b(uat|user acceptance|sign-?off|signed off)\b(?!.*\breleases\b)",
     r"\bready (for|to) (release|production|go live)\b", r"\bcan we release\b", r"\brelease\b(?!s).*\bready\b", r"\bready\b.*\brelease\b(?!s)",
     r"\b(risks?|safe) (of |to )?(releas\w*|deploy\w*|go live)\b", r"\bdeployment permitted\b"), module="release", weight=1.4,
    suggestions=("Is the release ready?",), pages=("delivery/quality",))
cap("release.plan", "Release plan", _release_plan,
    (r"\brelease (plan|schedule|calendar|dates?)\b", r"\b(which|what|list|show|all) releases\b", r"\breleases (are|have|planned|this|next|of)\b",
     r"\b(next|upcoming|planned) releases?\b", r"\bwhen is the (next )?release\b"),
    module="release", weight=1.6, suggestions=("What is the release plan for this quarter?",), pages=("delivery/plan", "delivery/quality"))
cap("release.deploy", "Deploy or approve a release", _deploy,
    (r"^\W*(please |can you |could you |now )?(deploy|ship|go live|push|promote|release)\b(?!.*\b(permitted|ready|safe)\b)", r"\brelease (it|this|the release) to production\b"),
    module="release", kind="action", weight=2.0, suggestions=("Deploy this release to production",))
cap("quality.code", "Code quality (SonarQube)", _code_quality, (r"\bsonar\w*\b", r"\bcode quality\b", r"\bcode smells?\b",
    r"\b(how many|number of|count of)\b.{0,20}\bvulnerabilit\w*\b(?!.*\b(overdue|open|fix|sla|gate|upgrade|dependenc)\w*)"),
    module="sonarqube", weight=1.8, suggestions=("What is the SonarQube status?",), pages=("delivery/quality",))
cap("finance.summary", "Cost, budget and margin", _finance, (r"\b(budget|cost|margin|revenue|burn|spend|financ\w*|money|rates?)\b",), module="financial",
    permission="finance_view", cls="confidential", weight=1.3, suggestions=("What is the budget burn of this project?",), pages=("delivery/finance",))
cap("delivery.effort_by_person", "Effort per person", _effort_by_person,
    (r"\b(per|by|each) (person|developer|member|employee|people)\b", r"\bwho (worked|spent|logged)\b", r"\b(hours|effort) of (each|every)\b"),
    permission="people_insights", cls="restricted", weight=1.6)
cap("delivery.portfolio", "Portfolio across projects", _portfolio, (r"\bportfolio\b", r"\ball (our )?projects\b.*\b(health|status|forecast)\b", r"\bacross projects\b",
                                                                   r"\bprojects (are |at )?(at risk|delayed|late|behind)\b", r"\bat-?risk projects\b", r"\bvendors?\b",
                                                                   r"\b(all )?active projects\b"),
    module=None, permission=None, needs_project=False, weight=1.5, suggestions=("How is our portfolio doing?",))
cap("delivery.add_task", "Add a task (through the register)", _add_task,
    (r"\b(add|create|new)\b.*\b(task|story|bug|item|requirement)\b", r"\bchange the sprint commitment\b", r"\bimpact of adding\b"), kind="action", permission="see", weight=1.6,
    suggestions=("Add task \"Retry the payment call\" to the current sprint",))
cap("delivery.scope_change", "Move items between sprints (through the register)", _scope_change,
    (r"\b(move|put|take|shift|pull)\b.*\b[a-z][a-z0-9]{1,9}-\d+\b", r"\bremove\b.*\b[a-z][a-z0-9]{1,9}-\d+\b.*\bsprint\b", r"\bchange request\b"), kind="action", weight=1.8)
cap("delivery.sprint_report", "Sprint, quarter or release report", _sprint_report,
    (r"\b(sprint|quarter|release|closure|closing|summary|status|readiness|effectiveness)\b.*\breport\b", r"\bclosure report\b", r"\b(generate|write|create) (a|the)? ?report\b"),
    module="documents", kind="document",
    permission="see", weight=1.2, suggestions=("Write the sprint closure report",), pages=("delivery/reports",))


# ------------------------------------------------------------------ free-form analytics (advanced level, S3)

async def _analytics(a: Ask) -> Result:
    """Counts, totals and averages as a checked query (app/delivery/analytics.py): read by rules, else by the local model; run by this
    code inside the project. The model never makes a figure and never writes the query that runs."""
    from pydantic import ValidationError

    from app.delivery import analytics as an, modules
    q, how = an.by_rules(a.words), "fixed rules"
    if q is None and a.ask_model is not None:
        got = await a.ask_model(an.model_prompt(), f"Question: {a.text}", an.SCHEMA)
        if got:
            try:
                q, how = an.check(an.Query.model_validate(got[0])), f"the local model {got[1]}"
            except an.Invalid as e:
                return Result(f"I read the question as a query I cannot run: {e}", outcome="clarify")
            except ValidationError:
                q = None
    if q is None:
        return Result("I could not read that as a count, a total or an average. Try for example \u201cHow many open bugs per priority?\u201d, "
                      "\u201cTotal estimate of stories by sprint\u201d or \u201cHow many deployments failed by environment?\u201d.", outcome="clarify")
    e = an.ENTITIES[q.entity]
    if e.module and not modules.state(a.db, a.settings, a.tenant_id, a.project_id, e.module).on:
        return Result(f"{e.noun.capitalize()} need the module {e.module}, which is not switched on for this project.", outcome="unavailable")
    if ({*q.group_by, *(f.field for f in q.filters)} & e.restricted_dims) and "people_insights" not in a.may:
        return Result("Effort per person needs the right to see people insights (people_insights), which your role here does not have.", outcome="unavailable")
    period = a.db.get(DiPeriod, a.period_id) if a.period_id else None
    rows, cols, label = an.run(a.db, a.tenant_id, a.project_id, q, period)
    what = an.describe(q, period.name if period else None)
    if not q.group_by:
        value = rows[0][label] if rows else 0
        text = f"{what[0].upper()}{what[1:]}: {value if value is not None else 0}."
    elif not rows:
        text = f"Nothing matches: {what}."
    else:
        top = rows[0]
        text = (f"{what[0].upper()}{what[1:]}: {len(rows)} group(s). "
                f"{'Largest' if q.order == 'desc' else 'Smallest'}: {', '.join(str(top[g]) for g in q.group_by)} with {top[label]}.")
    return Result(text, rows=rows if q.group_by else [{label: rows[0][label] if rows else 0}], columns=cols if q.group_by else [label],
                  definition=f"Query: {what}. Read from the question by {how}, checked against the fields that may be asked, and worked out from "
                             f"the records of this project only.",
                  limitations=["Archived items are left out." if q.entity == "items" else "",
                               "Read by a local model: check the query above against your question." if how != "fixed rules" else ""],
                  confidence="high" if how == "fixed rules" else "medium")


EXAMPLES["analytics.query"] = ("How many open bugs per priority?", "Total estimate of stories by sprint", "How many deployments failed by environment?",
                               "Average story points of finished stories by size", "How many test results failed by month?",
                               "Number of decisions by status", "How many items does each assignee have?")
cap("analytics.query", "Counts, totals and averages (free-form analytics)", _analytics,
    (r"\bhow many\b", r"\b(number|count) of\b", r"\b(total|sum|average|mean)\b.*\b(hours|estimates?|points|effort)\b",
     r"\b(how many|number of|count of|total|sum of|average)\b.*\b(by|per|each|every|grouped by|broken down by|split by) (status|kind|type|assignee|owner|priority|severity|size|sprint|quarter|release|environment|result|month|category|action|risk|module)\b",
     r"\b(by|per|grouped by|broken down by|split by) (status|kind|type|assignee|owner|priority|severity|size|environment|result|month|category|action|risk|module)\b"),
    kind="analytics", weight=0.95, suggestions=("How many open bugs per priority?",), pages=("delivery/overview", "delivery/work"),
    description="Counts, totals and averages of work items, effort, deployments, test results and decisions, grouped and filtered as asked")


def _trace(a: Ask) -> Result:
    """The traceability hub (app/delivery/trace_hub.py): requirement → design → code → build → test → deployment → production, for the items
    named in the question, else for what has something missing."""
    from app.delivery import trace_hub
    h = trace_hub.hub(a.db, a.project_id)
    s, rows = h["summary"], h["rows"]
    named = [r for r in rows if r["key"] in a.items] if a.items else []
    pick = named or [r for r in rows if r["gaps"]][:15]
    last = lambda r: r["reached"] or "nothing yet"  # noqa: E731
    out = [{"item": r["key"], "title": r["title"][:70], "status": r["status"], "reached": last(r), "missing": ", ".join(r["gaps"]) or "–"} for r in pick]
    if named:
        text = "; ".join(f"{r['key']} reaches {last(r)}" + (f", missing: {', '.join(r['gaps'])}" if r["gaps"] else ", nothing missing") for r in named) + "."
    else:
        text = (f"{s['items']} item(s) are traced: {s.get('with_requirement', 0)} come from a requirement, {s.get('with_code', 0)} have code, "
                f"{s.get('with_test', 0)} tests, {s.get('with_deployed', 0)} a deployment and {s.get('with_production', 0)} reached production. "
                f"{s['with_gaps']} have something missing" + (f"; the first {len(out)} are listed" if out else "")
                + (f". {len(s['requirements_without_story'])} approved requirement(s) have no story yet" if s["requirements_without_story"] else "") + ".")
    return Result(text, rows=out, columns=["item", "title", "status", "reached", "missing"], as_of=_now(),
                  definition="Each item is followed from its requirement through design, code, build, test and deployment to production; "
                             "'missing' names the steps with nothing recorded.",
                  sources=[{"title": "Traceability hub", "link": _link(a, "requirements"), "kind": "page"}])


cap("delivery.traceability", "Traceability from requirement to production", _trace,
    (r"\btrac(e|eability|ed)\b", r"\b(requirement|story) to (production|release|deployment)\b", r"\bwhere is (the )?requirement\b",
     r"\bwhat is missing\b.*\b(requirement|story|item)\b", r"\bend to end\b.*\b(trace|requirement)\b"))
