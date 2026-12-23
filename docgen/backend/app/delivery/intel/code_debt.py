"""Technical debt intelligence: the debt items of the backlog, SonarQube's figures, old vulnerable libraries and the hot spots of the code
(modules with many bugs, incidents and changes), each put in order by a score that is shown with its formula."""
from __future__ import annotations

import re
from datetime import date, timedelta

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.delivery import capacity, insights
from app.delivery.agents.base import Evidence
from app.delivery.insights import Col, Ctx, Note, Proposal, Report, Section, Tile
from app.delivery.intel import code_common as cc
from app.delivery.models import DiIncident, DiPeriod, DiQualityMeasure, DiSecurityFinding, DiWorkItem, DiWorklog

DEBT_KINDS = ("tech_debt", "debt", "refactor", "technical_debt", "techdebt")
DEBT_LABELS = ("tech-debt", "techdebt", "tech_debt", "technical-debt", "debt", "refactor", "refactoring")
DEBT_WORDS = re.compile(r"\b(refactor\w*|clean ?up|upgrade|deprecat\w*|tech(nical)? debt)\b", re.I)
SEVERITY = {"critical": 4, "blocker": 4, "highest": 4, "high": 3, "medium": 2, "low": 1, "lowest": 1}
SIZE_H = {"xs": 4, "s": 8, "m": 16, "l": 32, "xl": 64}
WINDOW = 90
ITEM_FORMULA = ("(3 × (bugs + incidents of its module in 90 days) + lines changed in its module in 90 days ÷ 100 + age in days ÷ 30 + severity 1–4) "
                "÷ (effort hours ÷ 8)")
SPOT_FORMULA = "3 × (bugs + incidents in 90 days) + lines changed in 90 days ÷ 100 + 2 × open debt items"


class Params(BaseModel):
    module: str = Field(default="", max_length=120)     # optional: one module or service


def is_debt(i: DiWorkItem) -> bool:
    labels = (i.custom or {}).get("labels") or []
    labels = [labels] if isinstance(labels, str) else labels
    return ((i.kind or "").lower() in DEBT_KINDS or any(str(x).strip().lower() in DEBT_LABELS for x in labels)
            or bool(DEBT_WORDS.search(i.title or "")))


def effort(i: DiWorkItem) -> tuple[float, str]:
    if i.estimate_hours:
        return float(i.estimate_hours), "estimate"
    if i.remaining_hours:
        return float(i.remaining_hours), "remaining"
    if (i.tshirt_size or "").lower() in SIZE_H:
        return float(SIZE_H[i.tshirt_size.lower()]), f"size {i.tshirt_size}"
    return 8.0, "default 8 h"


def _k(x: str) -> str:
    return (x or "").strip().lower()


def compute(ctx: Ctx, p: Params) -> Report:
    db = ctx.db
    today = ctx.today
    since = today - timedelta(days=WINDOW)
    want = _k(p.module)
    items = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == ctx.project_id, DiWorkItem.archived.is_(False))))
    debt = [i for i in items if is_debt(i) and i.status not in cc.CLOSED_ITEM and i.kind != "epic"]
    bugs = [i for i in items if i.kind == "bug" and i.created_at and cc.on(i.created_at) >= since]
    incidents = list(db.scalars(select(DiIncident).where(DiIncident.project_id == ctx.project_id, DiIncident.started_at >= cc.day_start(since))))
    changes = [x for x in cc.changes(ctx.db, ctx.project_id) if cc.on(x.opened_at) >= since]
    by_key = {i.key.upper(): i for i in items}
    spots: dict[str, dict] = {}

    def spot(name: str) -> dict:
        return spots.setdefault(_k(name), {"module": name.strip(), "bugs": 0, "incidents": 0, "lines": 0, "debt": 0})
    for b in bugs:
        if b.module:
            spot(b.module)["bugs"] += 1
    for x in incidents:
        if x.service:
            spot(x.service)["incidents"] += 1
    for x in changes:
        names = {_k(s): s for s in x.services or []}
        names |= {_k(by_key[k].module): by_key[k].module for k in x.item_keys or [] if k in by_key and by_key[k].module}
        for n in names.values():
            spot(n)["lines"] += cc.lines(x)
    for i in debt:
        if i.module:
            spot(i.module)["debt"] += 1
    for s in spots.values():
        s["score"] = round(3 * (s["bugs"] + s["incidents"]) + s["lines"] / 100 + 2 * s["debt"], 1)
    hot = sorted((s for s in spots.values() if s["score"] > 0 and (not want or _k(s["module"]) == want)), key=lambda s: -s["score"])

    rows = []
    for i in debt:
        if want and _k(i.module) != want:
            continue
        s = spots.get(_k(i.module), {"bugs": 0, "incidents": 0, "lines": 0})
        h, basis = effort(i)
        age = (today - cc.on(i.created_at)).days if i.created_at else 0
        sev = SEVERITY.get(_k(i.priority), 2)
        impact = 3 * (s["bugs"] + s["incidents"]) + s["lines"] / 100 + age / 30 + sev
        rows.append({"key": i.key, "title": i.title, "module": i.module or "–", "status": i.status, "priority": i.priority or "–", "age_days": age,
                     "bugs": s["bugs"], "incidents": s["incidents"], "lines": s["lines"], "effort_h": h, "effort_basis": basis,
                     "score": round(impact / (h / 8), 2), "id": i.id, "period_id": i.period_id})
    rows.sort(key=lambda r: -r["score"])

    measures: dict[str, float] = {}
    for m in db.scalars(select(DiQualityMeasure).where(DiQualityMeasure.project_id == ctx.project_id).order_by(DiQualityMeasure.measured_at.desc())):
        measures.setdefault(m.metric, m.value)
    old_libs = list(db.scalars(select(DiSecurityFinding).where(DiSecurityFinding.project_id == ctx.project_id, DiSecurityFinding.category == "dependency",
                                                              DiSecurityFinding.status == "open", DiSecurityFinding.found_on < today - timedelta(days=30))
                               .order_by(DiSecurityFinding.found_on)))
    if want:
        old_libs = [f for f in old_libs if _k(f.component) == want]

    # share of effort spent on debt in the last closed sprints
    past = list(db.scalars(select(DiPeriod).where(DiPeriod.project_id == ctx.project_id, DiPeriod.kind == "sprint", DiPeriod.ends_on < today)
                           .order_by(DiPeriod.ends_on.desc()).limit(3)))
    share, logged, on_debt = None, 0.0, 0.0
    if past:
        lo, hi = min(x.starts_on or x.ends_on for x in past), max(x.ends_on for x in past)
        debt_ids = {i.id for i in items if is_debt(i)}
        for w in db.scalars(select(DiWorklog).where(DiWorklog.project_id == ctx.project_id, DiWorklog.on_date >= lo, DiWorklog.on_date <= hi)):
            logged += w.hours
            on_debt += w.hours if w.item_id in debt_ids else 0
        share = insights.ratio(on_debt, logged)

    # what to plan into the next sprint
    nxt = db.scalar(select(DiPeriod).where(DiPeriod.project_id == ctx.project_id, DiPeriod.kind == "sprint", DiPeriod.starts_on > today)
                    .order_by(DiPeriod.starts_on).limit(1))
    share_cfg = float(cc.setting(ctx, "tech_debt.capacity_share"))
    cap = None
    if nxt is not None:
        cap = nxt.capacity_hours or (capacity.period_capacity(db, ctx.tenant_id, ctx.project_id, nxt)["computed_h"] if nxt.starts_on and nxt.ends_on else None)
    budget = round(cap * share_cfg, 1) if cap else None
    picked, used = [], 0.0
    for r in rows:
        if nxt is not None and r["period_id"] == nxt.id:
            continue
        if budget is not None and picked and used + r["effort_h"] > budget:
            continue
        picked.append(r)
        used += r["effort_h"]
        if budget is None and len(picked) >= 3:
            break

    total_h = round(sum(r["effort_h"] for r in rows), 1)
    sqale = measures.get("sqale_index", measures.get("technical_debt"))
    top = hot[0] if hot else None
    tiles = [
        Tile(key="debt_items", label="Debt items", value=len(rows), tone="warn" if len(rows) > 10 else "",
             formula="open items of kind tech debt or refactor, labelled tech-debt, debt or refactor, or titled refactor, clean-up, upgrade, deprecated"),
        Tile(key="debt_hours", label="Estimated debt", value=total_h, format="hours", formula="sum of the estimates of the debt items (8 h when not estimated)",
             inputs={"sonar_debt_minutes": sqale}),
        Tile(key="code_smells", label="Code smells", value=measures.get("code_smells"), formula="latest SonarQube code_smells",
             hint=f"duplicated lines {measures['duplicated_lines_density']:g}%" if "duplicated_lines_density" in measures else ""),
        Tile(key="coverage", label="Coverage", value=round(measures["coverage"] / 100, 3) if "coverage" in measures else None, format="pct",
             tone="bad" if measures.get("coverage", 100) < 60 else "good" if "coverage" in measures else "", formula="latest SonarQube coverage"),
        Tile(key="top_hot_spot", label="Top hot spot", value=top["module"] if top else None, format="text",
             hint=f"score {top['score']:g}" if top else "", formula=SPOT_FORMULA),
        Tile(key="debt_share", label="Effort on debt", value=share, format="pct", hint=f"last {len(past)} sprint(s)" if past else "no past sprint",
             tone="warn" if share is not None and share < share_cfg / 2 else "", formula="hours logged on debt items ÷ all hours logged in the last 3 sprints",
             inputs={"debt_h": round(on_debt, 1), "logged_h": round(logged, 1), "target_share": share_cfg}),
    ]
    findings = [Note(statement=f"{s['module']} is a hot spot: {s['bugs']} bug(s), {s['incidents']} incident(s) and {s['lines']} lines changed in 90 days"
                               + (f", {s['debt']} debt item(s) open." if s["debt"] else ", and no debt item covers it."),
                     severity="warning" if s["bugs"] + s["incidents"] >= 3 else "info") for s in hot[:3]]
    findings += [Note(statement=f"{f.package or f.identifier} {f.version} has been vulnerable since {f.found_on.isoformat()}" + (f"; fixed in {f.fixed_in}." if f.fixed_in else "."),
                      severity="problem" if f.severity in ("critical", "high") else "warning", ref=f"security_finding:{f.id}", ref_text=f.title)
                 for f in old_libs[:10]]
    if measures.get("coverage") is not None and measures["coverage"] < 60:
        findings.append(Note(statement=f"Coverage is {measures['coverage']:g}%, below 60%.", severity="warning"))
    sections = [
        Section(key="items", title="Debt items in order", description=f"Priority score = {ITEM_FORMULA}. Highest first.",
                columns=[Col(key="key", label="Item"), Col(key="title", label="Title"), Col(key="module", label="Module"), Col(key="priority", label="Priority", format="status"),
                         Col(key="age_days", label="Age", format="days"), Col(key="bugs", label="Bugs 90d", format="num"), Col(key="incidents", label="Incidents 90d", format="num"),
                         Col(key="lines", label="Lines 90d", format="num"), Col(key="effort_h", label="Effort", format="hours"), Col(key="effort_basis", label="Effort from"),
                         Col(key="score", label="Score", format="num")],
                rows=[{k: v for k, v in r.items() if k not in ("id", "period_id")} for r in rows], empty="No debt items are open.",
                ask=r"\b(debt items?|backlog|first|priorit\w*|order)\b"),
        Section(key="hot_spots", title="Hot spots", description=f"Modules and services by score = {SPOT_FORMULA}.",
                columns=[Col(key="module", label="Module or service"), Col(key="bugs", label="Bugs", format="num"), Col(key="incidents", label="Incidents", format="num"),
                         Col(key="lines", label="Lines changed", format="num"), Col(key="debt", label="Debt items", format="num"), Col(key="score", label="Score", format="num")],
                rows=hot, empty="No bugs, incidents or changes in the last 90 days.", ask=r"\b(hot ?spots?|modules?|services?|where)\b"),
        Section(key="libraries", title="Vulnerable libraries open for more than 30 days",
                columns=[Col(key="package", label="Package"), Col(key="version", label="Version"), Col(key="fixed_in", label="Fixed in"),
                         Col(key="severity", label="Severity", format="status"), Col(key="component", label="Where"), Col(key="since", label="Since", format="date")],
                rows=[{"package": f.package or f.identifier, "version": f.version, "fixed_in": f.fixed_in, "severity": f.severity, "component": f.component,
                       "since": f.found_on.isoformat()} for f in old_libs],
                empty="No old vulnerable library.", ask=r"\b(librar\w*|dependenc\w*|outdated|upgrade)\b"),
        Section(key="quality", title="Code quality figures (latest)",
                columns=[Col(key="metric", label="Measure"), Col(key="value", label="Value", format="num")],
                rows=[{"metric": k, "value": v} for k, v in sorted(measures.items())], empty="No SonarQube figures are recorded.",
                ask=r"\b(sonar\w*|smells?|coverage|duplicat\w*)\b"),
    ]
    notes = []
    if not measures:
        notes.append("No SonarQube figures: add the SonarQube connector (Import → Connectors) or record them under Quality and testing.")
    if not changes:
        notes.append("No code changes in the last 90 days, so churn is 0. Add the connector GitHub code.")
    if nxt is None:
        notes.append("There is no planned sprint after today, so the advice names the top 3 items.")
    proposals = []
    if picked:
        where = f"{nxt.name}" if nxt else "the next sprint"
        proposals.append(Proposal(action="advice", title=f"Plan the top {len(picked)} debt item(s) into {where}",
                                  summary=(f"{', '.join(r['key'] for r in picked)}: {used:g} h" + (f" of the {budget:g} h ({round(share_cfg * 100)}% of capacity) set aside for debt."
                                                                                                  if budget else ".")),
                                  payload={"items": [r["key"] for r in picked], "period_id": nxt.id if nxt else None, "hours": used, "budget_hours": budget},
                                  evidence=[Evidence(ref=f"work_item:{r['id']}", text=f"{r['key']} score {r['score']:g}") for r in picked], risk="low"))
    records = len(rows) + len(bugs) + len(incidents) + len(changes) + len(measures) + len(old_libs)
    summary = (f"{len(rows)} debt item(s) open, about {total_h:g} h" + (f"; top hot spot {top['module']} (score {top['score']:g})" if top else "")
               + (f"; {round(share * 100)}% of the effort of the last sprints went to debt" if share is not None else "") + ".")
    modules = sorted({i.module for i in items if i.module} | {s["module"] for s in spots.values()}, key=str.casefold)
    return Report(summary=summary, scope={"module": p.module or "all", "as_of": date.isoformat(today)}, tiles=tiles, sections=sections, findings=findings,
                  notes=notes, records=records, options={"module": [{"value": "", "label": "All modules"}] + [{"value": m, "label": m} for m in modules]},
                  proposals=proposals)
