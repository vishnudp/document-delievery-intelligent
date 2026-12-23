"""Requirement readiness: is each story complete enough to be planned? A definition of ready, checked item by item, before sprint planning.

The checks (requirements.definition_of_ready switches each on or off):
  description          the description has at least requirements.min_description_words words
  acceptance_criteria  custom["acceptance_criteria"], or the description has "Acceptance criteria", Given … When … Then, or a checklist
  estimate             estimate hours, story points or a T-shirt size
  priority, assignee, module (or a component in custom)
  epic                 the item sits under an epic (or feature)
  dependencies         nothing it waits on is open and planned later (or not planned, or blocked)
  test_cases           at least one test case is linked to it (only when the QA module is on)
  size                 its estimate is at most requirements.max_item_hours (else it should be split)
  traced               custom["req_id"] names a requirement (Requirement Intelligence, app/requirements); off by default
Score of an item = checks passed ÷ checks that apply. Ready: score ≥ min_score (default 1, every check); not ready: below half.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.delivery import config, insights, modules
from app.delivery.agents.base import Evidence
from app.delivery.insights import Col, Ctx, Insight, Note, Report, Section, Tile
from app.delivery.intel.planning_common import DONE, L, all_items, epic_of, pick
from app.delivery.models import DiDependency, DiPeriod, DiTestCase

CHECKS = {
    "description": "Description",
    "acceptance_criteria": "Acceptance criteria",
    "estimate": "Estimate",
    "priority": "Priority",
    "assignee": "Assignee",
    "epic": "Parent epic",
    "dependencies": "Open dependencies",
    "module": "Module or component",
    "test_cases": "Linked test cases",
    "size": "Small enough",
    "traced": "Traced to a requirement",
}
OFF_BY_DEFAULT = ("traced",)       # switched on in requirements.definition_of_ready by a project that plans from Requirement Intelligence
DEFAULT_ON = [k for k in CHECKS if k not in OFF_BY_DEFAULT]
KINDS = ("story", "requirement", "bug")

config.register(config.Key("requirements.definition_of_ready", "Checks of the definition of ready", "list", DEFAULT_ON, L, "Requirements",
                           choices=tuple(CHECKS), help="Which checks requirement readiness makes: " + ", ".join(CHECKS) + "."))
config.register(config.Key("requirements.min_description_words", "Fewest words in a ready description", "int", 15, L, "Requirements",
                           minimum=0, maximum=1000, help="A description shorter than this does not count as written."))
config.register(config.Key("requirements.max_item_hours", "Largest estimate of a ready item (hours)", "float", 40.0, L, "Requirements",
                           minimum=1, maximum=10000, help="An item estimated above this should be split before it is planned."))

AC = re.compile(r"acceptance criteria|\bgiven\b.{0,400}?\bwhen\b.{0,400}?\bthen\b|^\s*(?:[-*]\s*)?\[[ xX]\]", re.I | re.S | re.M)
BLOCKING = ("blocks", "depends_on")


class Params(BaseModel):
    period_id: str | None = None
    min_score: float | None = Field(default=None, ge=0, le=1)


def has_criteria(i) -> bool:
    ac = (i.custom or {}).get("acceptance_criteria")
    if isinstance(ac, list):
        ac = " ".join(str(x) for x in ac)
    return bool(str(ac or "").strip()) or bool(AC.search(i.description or ""))


def compute(ctx: Ctx, p: Params) -> Report:
    db, pid = ctx.db, ctx.project_id
    sprint = pick(db, pid, p.period_id, ctx.today, ("next", "running"))
    chosen = list(config.value(db, ctx.tenant_id, pid, "requirements.definition_of_ready") or [])
    unknown = [x for x in chosen if x not in CHECKS]
    on = {x for x in chosen if x in CHECKS} or set(DEFAULT_ON)
    words = int(config.value(db, ctx.tenant_id, pid, "requirements.min_description_words"))
    max_h = float(config.value(db, ctx.tenant_id, pid, "requirements.max_item_hours"))
    sizes = config.value(db, ctx.tenant_id, pid, "estimation.tshirt_hours") or {}
    qa_on = modules.state(db, ctx.settings, ctx.tenant_id, pid, "qa").on
    if not qa_on:
        on.discard("test_cases")
    need = min(p.min_score, 1.0) if p.min_score is not None else 1.0
    items = all_items(db, pid)
    periods = {x.id: x for x in db.scalars(select(DiPeriod).where(DiPeriod.project_id == pid))}
    if sprint is not None:
        scope = [i for i in items.values() if i.period_id == sprint.id and i.kind in KINDS and i.status not in DONE]
    else:
        scope = [i for i in items.values() if i.kind in KINDS and i.status not in DONE
                 and not (i.period_id in periods and periods[i.period_id].status == "closed")]
    scope.sort(key=lambda i: i.key)
    ids = {i.id for i in scope}
    blockers: dict[str, list[str]] = defaultdict(list)
    for d in db.scalars(select(DiDependency).where(DiDependency.project_id == pid, DiDependency.kind.in_(BLOCKING))):
        waiting, blocker = (d.to_item_id, d.from_item_id) if d.kind == "blocks" else (d.from_item_id, d.to_item_id)
        if waiting in ids:
            blockers[waiting].append(blocker)
    cases = dict(db.execute(select(DiTestCase.item_id, func.count()).where(DiTestCase.project_id == pid, DiTestCase.archived.is_(False),
                                                                           DiTestCase.item_id.is_not(None)).group_by(DiTestCase.item_id)).all()) if "test_cases" in on else {}

    def start_of(i) -> object:
        per = periods.get(i.period_id or "")
        return per.starts_on if per is not None else None

    rows, gaps, gap_items = [], Counter(), defaultdict(list)
    for i in scope:
        failed: list[str] = []
        detail: list[str] = []
        hours = i.estimate_hours if i.estimate_hours is not None else (sizes.get(i.tshirt_size) if i.tshirt_size else None)
        checks = {
            "description": len((i.description or "").split()) >= words,
            "acceptance_criteria": has_criteria(i),
            "estimate": i.estimate_hours is not None or i.story_points is not None or bool(i.tshirt_size),
            "priority": bool(i.priority),
            "assignee": bool(i.assignee),
            "epic": epic_of(items, i) is not None,
            "module": bool(i.module or (i.custom or {}).get("component") or (i.custom or {}).get("components")),
            "test_cases": cases.get(i.id, 0) > 0,
            "size": hours is None or hours <= max_h,
            "traced": bool(str((i.custom or {}).get("req_id") or "").strip()),
        }
        late = []
        for b in blockers.get(i.id, []):
            x = items.get(b)
            if x is None or x.status in DONE:
                continue
            mine, theirs = start_of(i), start_of(x)
            if x.status == "blocked":
                late.append(f"{x.key} (blocked)")
            elif sprint is None:
                late.append(f"{x.key} ({x.status.replace('_', ' ')})")
            elif theirs is None:
                late.append(f"{x.key} (not planned)")
            elif mine is not None and theirs > mine:
                late.append(f"{x.key} (planned later)")
        checks["dependencies"] = not late
        for k in CHECKS:
            if k in on and not checks[k]:
                failed.append(CHECKS[k])
                gaps[k] += 1
                gap_items[k].append(i.key)
        if late:
            detail.append("waits on " + ", ".join(late))
        if hours is not None and hours > max_h and "size" in on:
            detail.append(f"{hours:g} h: split it")
        score = round((len(on) - len(failed)) / len(on), 2) if on else 1.0
        status = "ready" if score >= need else "not ready" if score < min(0.5, need) else "partly ready"
        epic = epic_of(items, i)
        rows.append({"id": i.id, "key": i.key, "title": i.title, "kind": i.kind, "assignee": i.assignee or "–", "epic": epic.key if epic else "–",
                     "score": score, "status": status, "missing": failed, "detail": "; ".join(detail)})
    n = len(rows)
    ready = [r for r in rows if r["status"] == "ready"]
    not_ready = [r for r in rows if r["status"] == "not ready"]
    to_refine = [r for r in rows if r["status"] != "ready"]
    top = gaps.most_common(1)[0] if gaps else None
    where = sprint.name if sprint is not None else "the backlog"
    rep = Report(scope={"sprint": where, "checks": ", ".join(CHECKS[k] for k in CHECKS if k in on), "ready from": insights.pct(need)}, records=n,
                 options={"period_id": insights.period_options(db, pid)})
    if not n:
        rep.summary = f"There are no open stories, requirements or bugs in {where} to check."
        rep.notes.append("Plan stories into the sprint (Plan), or bring them in from Jira or a spreadsheet (Import), then check them here.")
        return rep
    rep.summary = (f"{len(ready)} of {n} items in {where} are ready ({insights.pct(len(ready) / n)}); {len(not_ready)} are not ready"
                   + (f". The most common gap: {CHECKS[top[0]].lower()} ({top[1]} items)." if top else "."))
    rep.tiles = [
        Tile(key="items", label="Items checked", value=n, hint=where, formula="open stories, requirements and bugs of the sprint"),
        Tile(key="ready_share", label="Ready", value=insights.ratio(len(ready), n), format="pct",
             tone="good" if len(ready) == n else "warn" if len(ready) >= n / 2 else "bad",
             formula=f"items whose score is at least {insights.pct(need)} ÷ items checked", inputs={"ready": len(ready), "items": n}),
        Tile(key="not_ready", label="Not ready", value=len(not_ready), tone="bad" if not_ready else "good",
             formula="items that pass fewer than half of the checks"),
        Tile(key="top_gap", label="Most common gap", value=CHECKS[top[0]] if top else "none", format="text",
             hint=f"{top[1]} items" if top else "", formula="the check failed by the most items"),
    ]
    rep.sections = [
        Section(key="items", title="Items and what they miss", description="Score: share of the checks passed.",
                columns=[Col(key="key", label="Item"), Col(key="title", label="Title"), Col(key="assignee", label="Assignee"),
                         Col(key="score", label="Score", format="pct"), Col(key="status", label="Status", format="status"),
                         Col(key="missing", label="Missing", format="list"), Col(key="detail", label="Detail")],
                rows=sorted(rows, key=lambda r: (r["score"], r["key"])), ask=r"not ready|missing|incomplete|gaps?|which (items|stories)"),
        Section(key="gaps", title="Gaps by check", columns=[Col(key="check", label="Check"), Col(key="failed", label="Items failing", format="num"),
                                                           Col(key="share", label="Share", format="pct"), Col(key="items", label="Items", format="list")],
                rows=[{"check": CHECKS[k], "failed": c, "share": insights.ratio(c, n), "items": gap_items[k][:20]} for k, c in gaps.most_common()],
                empty="Every item passes every check.", ask=r"\bby check\b|common gaps?|acceptance criteria|estimates?"),
        Section(key="by_assignee", title="By assignee", columns=_group_cols("Assignee"), rows=_group(rows, "assignee"), ask=r"\b(assignee|who|person|people)\b"),
        Section(key="by_epic", title="By epic", columns=_group_cols("Epic"), rows=_group(rows, "epic"), ask=r"\b(epic|feature)s?\b"),
    ]
    for r in sorted(not_ready, key=lambda r: r["score"])[:20]:
        rep.findings.append(Note(statement=f"{r['key']} is not ready: missing {', '.join(r['missing']).lower()}.", severity="warning",
                                 ref=f"work_item:{r['id']}", ref_text=r["key"]))
    if unknown:
        rep.notes.append(f"The definition of ready names checks that do not exist ({', '.join(unknown)}); known: {', '.join(CHECKS)}.")
    if not qa_on:
        rep.notes.append("The QA module is off, so linked test cases are not checked.")
    if not sizes and any(i.tshirt_size and i.estimate_hours is None for i in scope):
        rep.notes.append("No hours are set for T-shirt sizes, so only estimate hours count for the size check.")
    if to_refine:
        rep.proposals.append(insights.Proposal(
            action="advice", title=f"Refine {len(to_refine)} items before planning {where}", risk="low",
            summary="Complete these items before they are planned: " + "; ".join(f"{r['key']}: {', '.join(r['missing']).lower()}" for r in to_refine[:15]),
            payload={"period_id": sprint.id if sprint else None, "items": [{"key": r["key"], "missing": r["missing"]} for r in to_refine]},
            evidence=[Evidence(ref=f"work_item:{r['id']}", text=f"{r['key']}: score {insights.pct(r['score'])}") for r in to_refine[:20]]))
    return rep


def _group_cols(label: str) -> list[Col]:
    return [Col(key="name", label=label), Col(key="items", label="Items", format="num"), Col(key="ready", label="Ready", format="num"),
            Col(key="not_ready", label="Not ready", format="num"), Col(key="score", label="Average score", format="pct")]


def _group(rows: list[dict], key: str) -> list[dict]:
    g: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        g[r[key]].append(r)
    return sorted(({"name": k, "items": len(v), "ready": sum(r["status"] == "ready" for r in v), "not_ready": sum(r["status"] == "not ready" for r in v),
                    "score": round(sum(r["score"] for r in v) / len(v), 2)} for k, v in g.items()), key=lambda x: (x["score"], x["name"]))


INSIGHT = insights.register(Insight(
    key="requirement_readiness", title="Requirement readiness", module="requirements", tab="requirements", order=10,
    description="Checks that stories and requirements are complete enough before sprint planning (definition of ready)",
    Params=Params, compute=compute,
    how=["Takes the open stories, requirements and bugs of the sprint asked for (by default the next planned one, else the running one); "
         "without sprints, the open items of the backlog.",
         "Checks each against the definition of ready: description, acceptance criteria, estimate, priority, assignee, parent epic, open "
         "dependencies, module, linked test cases and size (the checks are chosen in the setting requirements.definition_of_ready).",
         "Scores each item as the share of checks passed: ready, partly ready (half or more) or not ready.",
         "Counts the gaps by check, by assignee and by epic.",
         "Advises which items to refine before planning, with what each one misses."],
    runs=["By hand on Requirements → Requirement readiness", "From the assistant (\"which stories are not ready?\")", "As an agent in workflows, "
          "for example before sprint planning", "Through MCP as delivery_requirement_readiness"],
    proposes="Advice: refine the items that are not ready before the sprint is planned (a person decides; nothing is changed).",
    phrases=(r"\b(requirements?|stories|story|items?|backlog)\b.{0,30}\bready\b(?!.{0,20}\brelease\b)", r"\bdefinition of ready\b",
             r"\brequirements? readiness\b", r"\bready for (sprint )?planning\b", r"\bacceptance criteria\b", r"\bnot ready\b(?!.*\brelease\b)",
             r"\b(refine|refinement|groom\w*)\b", r"\bincomplete (stories|requirements|items)\b"),
    examples=("Which stories are not ready for sprint planning?", "Are the requirements of the next sprint complete?",
              "Which stories have no acceptance criteria?", "Check the definition of ready for the next sprint.",
              "What do we need to refine before planning?"),
    suggestions=("Which stories are not ready for sprint planning?",), weight=1.5))
