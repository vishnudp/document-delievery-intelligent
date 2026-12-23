"""Free-form analytics for the assistant, as a checked query (advanced level, S3).

A question such as "how many open bugs per priority in Sprint 3?" becomes a small query: an entity, a measure, at most two
dimensions to group by and a few filters. The query is read from the question by rules first, and by the assistant's local model
only when the rules cannot read it. Either way it is only a description: it is checked against the list below (entities,
dimensions, numeric fields, operators; nothing else exists), and this module builds the database query itself, always inside the
asked project and organisation. No text of the question or of the model ever becomes SQL. The answer says the query in words, so
the person can see what was counted.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import String, and_, cast, func, or_, select
from sqlalchemy.orm import aliased

from app.delivery.models import DiDecision, DiDeployment, DiPeriod, DiTestCase, DiTestRun, DiWorkItem, DiWorklog


# ------------------------------------------------------------------ what may be asked

def _month(col):
    return func.substr(cast(col, String), 1, 7)          # "2026-12": the same in SQLite and PostgreSQL


@dataclass(frozen=True)
class Entity:
    key: str
    noun: str                                   # "work items"
    model: Any
    dims: dict[str, Callable]                   # name -> column (given the joined periods)
    numbers: dict[str, Any]                     # name -> numeric column
    module: str | None = None
    words: tuple[str, ...] = ()
    restricted_dims: frozenset[str] = frozenset()      # need people_insights
    unit: dict[str, str] = field(default_factory=dict)


SP, QP, RP = aliased(DiPeriod), aliased(DiPeriod), aliased(DiPeriod)

ENTITIES: dict[str, Entity] = {e.key: e for e in (
    Entity("items", "work items", DiWorkItem,
           {"status": lambda: DiWorkItem.status, "kind": lambda: DiWorkItem.kind, "assignee": lambda: DiWorkItem.assignee,
            "priority": lambda: DiWorkItem.priority, "size": lambda: DiWorkItem.tshirt_size, "module": lambda: DiWorkItem.module,
            "sprint": lambda: SP.name, "quarter": lambda: QP.name, "release": lambda: RP.name, "month done": lambda: _month(DiWorkItem.done_on)},
           {"estimate": DiWorkItem.estimate_hours, "story points": DiWorkItem.story_points, "remaining": DiWorkItem.remaining_hours},
           "delivery", ("items", "work", "stories", "story", "bugs", "bug", "tasks", "task", "epics", "epic", "defects", "defect", "requirements"),
           unit={"estimate": "h", "remaining": "h", "story points": "points"}),
    Entity("effort", "recorded effort", DiWorklog,
           {"person": lambda: DiWorklog.person, "category": lambda: DiWorklog.category, "month": lambda: _month(DiWorklog.on_date),
            "kind": lambda: DiWorkItem.kind, "sprint": lambda: SP.name, "status": lambda: DiWorkItem.status},
           {"hours": DiWorklog.hours}, "delivery", ("effort", "hours logged", "hours spent", "time spent", "worklogs?", "logged"),
           restricted_dims=frozenset({"person"}), unit={"hours": "h"}),
    Entity("deployments", "deployments", DiDeployment,
           {"environment": lambda: DiDeployment.environment, "status": lambda: DiDeployment.status, "month": lambda: _month(DiDeployment.deployed_at),
            "release": lambda: RP.name, "source": lambda: DiDeployment.source},
           {}, None, ("deployments?", "deploys?", "releases to")),
    Entity("tests", "test results", DiTestRun,
           {"result": lambda: DiTestRun.result, "environment": lambda: DiTestRun.environment, "month": lambda: _month(DiTestRun.executed_on),
            "priority": lambda: DiTestCase.priority, "kind": lambda: DiTestCase.kind, "release": lambda: RP.name, "source": lambda: DiTestRun.source},
           {}, "qa", ("tests?", "test runs?", "test results?", "test cases?")),
    Entity("decisions", "decisions", DiDecision,
           {"status": lambda: DiDecision.status, "action": lambda: DiDecision.action, "risk": lambda: DiDecision.risk, "mode": lambda: DiDecision.mode,
            "month": lambda: _month(DiDecision.proposed_at), "proposed by": lambda: DiDecision.proposed_by, "decided by": lambda: DiDecision.decided_by},
           {}, None, ("decisions?", "approvals?")),
)}


class Filter(BaseModel):
    field: str = Field(max_length=40)
    op: Literal["is", "is_not", "in", "not_in", "at_least", "at_most"] = "is"
    value: str | float | list[str] = ""


class Query(BaseModel):
    entity: Literal["items", "effort", "deployments", "tests", "decisions"]
    measure: Literal["count", "sum", "average", "min", "max"] = "count"
    field: str | None = Field(default=None, max_length=40)
    group_by: list[str] = Field(default_factory=list, max_length=2)
    filters: list[Filter] = Field(default_factory=list, max_length=6)
    order: Literal["desc", "asc"] = "desc"
    limit: int = Field(default=20, ge=1, le=50)


class Invalid(ValueError):
    """The query asks for something that is not on the list. The message says what, in words for people."""


def check(q: Query) -> Query:
    """Everything named must be on the list of the entity. Raises Invalid otherwise."""
    e = ENTITIES[q.entity]
    if q.measure == "count":
        q.field = None
    elif q.field not in e.numbers:
        if len(e.numbers) == 1 and q.field in (None, ""):
            q.field = next(iter(e.numbers))
        else:
            raise Invalid(f"{e.noun.capitalize()} can be added up only by {', '.join(e.numbers) or 'counting them'}.")
    for g in q.group_by:
        if g not in e.dims:
            raise Invalid(f"{e.noun.capitalize()} can be grouped by {', '.join(e.dims)}; not by {g}.")
    for f in q.filters:
        if f.field not in e.dims and f.field not in e.numbers:
            raise Invalid(f"{e.noun.capitalize()} can be filtered by {', '.join([*e.dims, *e.numbers])}; not by {f.field}.")
        if f.op in ("at_least", "at_most") and f.field not in e.numbers:
            raise Invalid(f"\u201cat least\u201d and \u201cat most\u201d work only for numbers ({', '.join(e.numbers) or 'none here'}).")
        if q.entity == "items" and f.field == "status" and f.op in ("is", "is_not") and str(f.value).lower() == "open":
            f.op, f.value = ("not_in" if f.op == "is" else "in"), list(OPEN)          # "open" is every status but done and cancelled
        if f.op in ("at_least", "at_most"):
            try:
                float(f.value[0] if isinstance(f.value, list) else f.value)
            except (TypeError, ValueError, IndexError):
                raise Invalid(f"{f.field} needs a number.") from None
    return q


# ------------------------------------------------------------------ reading a question by rules

DIM_WORDS = {"status": "status", "state": "status", "kind": "kind", "type": "kind", "assignee": "assignee", "owner": "assignee", "developer": "assignee",
             "priority": "priority", "severity": "priority", "size": "size", "t-shirt size": "size", "sprint": "sprint", "quarter": "quarter",
             "release": "release", "environment": "environment", "env": "environment", "result": "result", "month": "month", "category": "category",
             "action": "action", "risk": "risk", "person": "person", "module": "module", "source": "source"}
KIND_OF = {"bug": "bug", "bugs": "bug", "defect": "bug", "defects": "bug", "story": "story", "stories": "story", "task": "task", "tasks": "task",
           "epic": "epic", "epics": "epic", "requirement": "requirement", "requirements": "requirement"}
OPEN = ["done", "cancelled"]


def by_rules(words: str) -> Query | None:
    """The common forms: how many / total / average of something, by something, with a few plain filters. None: not read."""
    w = f" {words} "
    measure = ("count" if re.search(r"\b(how many|number of|count)\b", w) else "average" if re.search(r"\b(average|mean|avg)\b", w)
               else "sum" if re.search(r"\b(total|sum|how much)\b", w) else "max" if re.search(r"\b(largest|biggest|most|maximum|max)\b", w) else None)
    if measure is None:
        return None
    entity = next((k for k in ("effort", "deployments", "tests", "decisions", "items") if any(re.search(rf"\b{x}\b", w) for x in ENTITIES[k].words)), None)
    if entity is None:
        return None
    e = ENTITIES[entity]
    filters: list[Filter] = []
    field_ = None
    if entity == "effort":
        field_ = "hours"
        measure = "sum" if measure == "count" and re.search(r"\b(hours|effort)\b", w) else measure
    elif entity == "items" and measure != "count":
        field_ = ("story points" if re.search(r"\b(story )?points\b", w) else "remaining" if re.search(r"\bremaining\b", w)
                  else "estimate" if re.search(r"\b(estimate[sd]?|hours)\b", w) else None)
        if field_ is None:
            if measure == "max":
                return None
            measure = "count"
    group = []
    for m in re.finditer(r"\b(?:by|per|each|every|grouped by|broken down by|split by|across)\s+(t-shirt size|[a-z]+)", w):
        d = DIM_WORDS.get(m.group(1).rstrip("s")) or DIM_WORDS.get(m.group(1))
        if d == "month" and "month" not in e.dims and "month done" in e.dims:
            d = "month done"
        if d and d in e.dims and d not in group:
            group.append(d)
    if entity == "items":
        kinds = sorted({KIND_OF[x] for x in re.findall(r"\b(bugs?|defects?|stor(?:y|ies)|tasks?|epics?|requirements?)\b", w)})
        if len(kinds) == 1:
            filters.append(Filter(field="kind", op="is", value=kinds[0]))
        elif len(kinds) > 1:
            filters.append(Filter(field="kind", op="in", value=kinds))
        if re.search(r"\b(open|not done|unfinished|not finished|remaining)\b", w) and field_ != "remaining":
            filters.append(Filter(field="status", op="not_in", value=OPEN))
        elif re.search(r"\b(done|finished|completed|closed)\b", w):
            filters.append(Filter(field="status", op="is", value="done"))
        elif re.search(r"\bin progress\b", w):
            filters.append(Filter(field="status", op="is", value="in_progress"))
        if p := re.search(r"\b(critical|high|medium|low)\b(?! risk)", w):
            filters.append(Filter(field="priority", op="is", value=p.group(1)))
        if re.search(r"\b(unassigned|without (an )?(owner|assignee))\b", w):
            filters.append(Filter(field="assignee", op="is", value=""))
    elif entity == "deployments":
        if p := re.search(r"\b(production|prod|staging|uat|qa|dev)\b", w):
            filters.append(Filter(field="environment", op="is", value={"prod": "production"}.get(p.group(1), p.group(1))))
        if p := re.search(r"\b(failed|succeeded|successful)\b", w):
            filters.append(Filter(field="status", op="is", value="failed" if p.group(1) == "failed" else "succeeded"))
    elif entity == "tests":
        if p := re.search(r"\b(failed|failing|passed|passing|blocked)\b", w):
            filters.append(Filter(field="result", op="is", value={"failing": "failed", "passing": "passed"}.get(p.group(1), p.group(1))))
    elif entity == "decisions":
        if re.search(r"\b(waiting|pending|open)\b", w):
            filters.append(Filter(field="status", op="in", value=["proposed", "recommended", "deferred"]))
        elif p := re.search(r"\b(approved|rejected|executed|withdrawn)\b", w):
            filters.append(Filter(field="status", op="is", value=p.group(1)))
    try:
        return check(Query(entity=entity, measure=measure, field=field_, group_by=group[:2], filters=filters))
    except (Invalid, ValidationError):
        return None


# ------------------------------------------------------------------ the local model, when the rules cannot read it

def model_prompt() -> str:
    lines = []
    for e in ENTITIES.values():
        lines.append(f"- {e.key} ({e.noun}): group_by / filter fields {', '.join(e.dims)}; numeric fields {', '.join(e.numbers) or 'none (count only)'}")
    return ("You turn a question about project delivery data into a query description. Entities:\n" + "\n".join(lines) +
            "\nmeasure is count, sum, average, min or max (sum/average/min/max need a numeric field). group_by: at most two fields. "
            "filters: {field, op (is, is_not, in, not_in, at_least, at_most), value}. Status values of items: open (not done), todo, in_progress, "
            "in_review, qa, uat, done, blocked, cancelled. Kinds of items: epic, story, task, subtask, bug, requirement, spike, support. "
            "Use only the entities and fields listed. When the question is not about these, use entity items with measure count and no filters.")


SCHEMA = Query.model_json_schema()


# ------------------------------------------------------------------ running it

def describe(q: Query, period: str | None) -> str:
    e = ENTITIES[q.entity]
    what = f"number of {e.noun}" if q.measure == "count" else f"{q.measure} of {q.field}{(' (' + e.unit[q.field] + ')') if q.field in e.unit else ''} of {e.noun}"
    parts = [what]
    if q.filters:
        ops = {"is": "is", "is_not": "is not", "in": "is one of", "not_in": "is not", "at_least": "at least", "at_most": "at most"}
        parts.append("where " + " and ".join(f"{f.field} {ops[f.op]} {', '.join(f.value) if isinstance(f.value, list) else (f.value or 'empty')}" for f in q.filters))
    if period:
        parts.append(f"in {period}")
    if q.group_by:
        parts.append("grouped by " + " and ".join(q.group_by))
    return " ".join(parts)


def _value_filter(col, f: Filter):
    v = f.value
    if f.op in ("at_least", "at_most"):
        num = float(v if not isinstance(v, list) else v[0])
        return col >= num if f.op == "at_least" else col <= num
    values = [str(x).lower() for x in (v if isinstance(v, list) else [v])]
    low = func.lower(func.coalesce(col, ""))
    if f.op in ("is", "in"):
        return low.in_(values)
    return ~low.in_(values)


def run(db, tenant_id: str, project_id: str, q: Query, period: DiPeriod | None = None) -> tuple[list[dict], list[str], str]:
    """Rows, columns and the label of the measure. Always inside one project of one organisation."""
    e = ENTITIES[q.entity]
    m = e.model
    agg_col = e.numbers.get(q.field) if q.field else None
    label = e.noun.split()[-1] if q.measure == "count" else f"{q.measure} {q.field}{(' ' + e.unit[q.field]) if q.field in e.unit else ''}"
    agg = {"count": func.count(m.id), "sum": func.sum(agg_col), "average": func.avg(agg_col), "min": func.min(agg_col), "max": func.max(agg_col)}[q.measure]
    dims = [e.dims[g]().label(g) for g in q.group_by]
    stmt = select(*dims, agg.label("value")).select_from(m).where(m.tenant_id == tenant_id, m.project_id == project_id)
    # the joins the dimensions and filters may need
    named = set(q.group_by) | {f.field for f in q.filters}
    if q.entity == "items":
        stmt = stmt.where(DiWorkItem.archived.is_(False))
        if "sprint" in named:
            stmt = stmt.outerjoin(SP, SP.id == DiWorkItem.period_id)
        if "quarter" in named:
            stmt = stmt.outerjoin(QP, QP.id == DiWorkItem.quarter_id)
        if "release" in named:
            stmt = stmt.outerjoin(RP, RP.id == DiWorkItem.release_id)
        if period is not None:
            stmt = stmt.where(or_(DiWorkItem.period_id == period.id, DiWorkItem.quarter_id == period.id, DiWorkItem.release_id == period.id))
    elif q.entity == "effort":
        stmt = stmt.join(DiWorkItem, DiWorkItem.id == DiWorklog.item_id)
        if "sprint" in named:
            stmt = stmt.outerjoin(SP, SP.id == DiWorkItem.period_id)
        if period is not None and period.starts_on and period.ends_on:
            stmt = stmt.where(DiWorklog.on_date >= period.starts_on, DiWorklog.on_date <= period.ends_on)
    elif q.entity == "deployments":
        if "release" in named:
            stmt = stmt.outerjoin(RP, RP.id == DiDeployment.release_id)
        if period is not None:
            stmt = stmt.where(DiDeployment.release_id == period.id) if period.kind == "release" else stmt.where(
                and_(func.date(DiDeployment.deployed_at) >= period.starts_on, func.date(DiDeployment.deployed_at) <= period.ends_on))
    elif q.entity == "tests":
        stmt = stmt.outerjoin(DiTestCase, DiTestCase.id == DiTestRun.case_id)
        if "release" in named:
            stmt = stmt.outerjoin(RP, RP.id == DiTestRun.release_id)
        if period is not None:
            stmt = stmt.where(DiTestRun.release_id == period.id) if period.kind == "release" else stmt.where(
                and_(DiTestRun.executed_on >= period.starts_on, DiTestRun.executed_on <= period.ends_on))
    elif q.entity == "decisions" and period is not None:
        stmt = stmt.where(DiDecision.period_id == period.id)
    for f in q.filters:
        col = e.numbers[f.field] if f.field in e.numbers else e.dims[f.field]()
        stmt = stmt.where(_value_filter(col, f))
    if dims:
        stmt = stmt.group_by(*dims).order_by(agg.desc() if q.order == "desc" else agg.asc(), *dims).limit(q.limit)
    rows = []
    for r in db.execute(stmt):
        d = r._mapping
        v = d["value"]
        row = {g: (d[g] if d[g] not in (None, "") else "(none)") for g in q.group_by}
        row[label] = round(float(v), 1) if isinstance(v, float) else (v if v is not None else 0)
        rows.append(row)
    return rows, [*q.group_by, label], label
