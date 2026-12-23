"""Settings that are inherited down the levels, with where each value comes from.

Levels, from the top: platform, tenant (organisation), business_unit (and the units it sits in), project, period, repository,
environment, workflow. A value set at a level holds for everything below it, until a lower level sets its own. A value can be
locked where it is set: lower levels then cannot change it. Each key says at which levels it may be set at all.

Who may set a value at which level is decided by the API (platform administrator, organisation administrator, or the permission
delivery_configure in the project), not here.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery.models import DiBusinessUnit, DiConfig, DiProjectProfile, utcnow

LEVELS = ["platform", "tenant", "business_unit", "project", "period", "repository", "environment", "workflow"]
ABOVE_PROJECT = ("platform", "tenant", "business_unit", "project")
PLATFORM_ID = "platform"


@dataclass(frozen=True)
class Key:
    key: str
    title: str
    kind: str                       # bool | int | float | str | enum | list | map (name -> number) | tables (name -> map)
    default: Any
    levels: tuple[str, ...] = ABOVE_PROJECT
    group: str = "General"
    choices: tuple[str, ...] = ()
    minimum: float | None = None
    maximum: float | None = None
    help: str = ""
    allow_empty: bool = False       # for a list: may it be empty


KEYS: dict[str, Key] = {}


def register(k: Key) -> Key:
    KEYS[k.key] = k
    return k


def _registered() -> None:
    from app.delivery.modules import MODULES
    for m in MODULES:
        register(Key(f"module.{m.key}.enabled", m.title, "bool", False, group="Modules", help=m.description))
    for k in (
        Key("governance.self_approval", "The person who proposes may also approve", "bool", False, group="Governance",
            help="Off: a second person must approve. Applies to every decision that needs approval."),
        Key("governance.default_mode", "Default way of handling recommendations", "enum", "approval", ("tenant", "business_unit", "project", "workflow"),
            "Governance", ("manual", "approval", "auto"),
            help="manual: people act themselves; approval: a person approves before the app acts; auto: only actions that allow it run by themselves."),
        Key("data_quality.min_completeness", "Lowest data completeness for a confident result", "float", 0.7, group="Data quality", minimum=0, maximum=1,
            help="Below this share of complete records, analyses say the data is insufficient instead of recommending."),
        Key("data_quality.min_sample", "Smallest number of records for a recommendation", "int", 8, group="Data quality", minimum=1, maximum=100000),
        Key("data_quality.stale_days", "Days after which data counts as stale", "int", 14, group="Data quality", minimum=1, maximum=3650),
        Key("work.statuses", "Statuses of work items", "list", ["todo", "in_progress", "in_review", "qa", "uat", "done", "blocked", "cancelled"],
            group="Work", help="The normalised statuses. Sources map their own statuses to these."),
        Key("work.kinds", "Kinds of work items", "list", ["epic", "story", "task", "subtask", "bug", "requirement", "spike", "support"], group="Work"),
        Key("work.tshirt_sizes", "T-shirt sizes", "list", ["XS", "S", "M", "L", "XL", "XXL"], ("platform", "tenant", "business_unit", "project", "period"),
            group="Estimation", help="Only the names. What a size means is a sizing model (phase 3), never a fixed conversion."),
        Key("estimation.effort_categories", "Effort categories", "list",
            ["development", "code_review", "technical_design", "rework", "manual_qa", "automation_development", "automation_execution",
             "regression_testing", "defect_fixing", "retesting", "uat_support", "deployment", "production_support", "other"], group="Estimation"),
        Key("estimation.qa_categories", "Categories that count as QA effort", "list",
            ["manual_qa", "automation_development", "automation_execution", "regression_testing", "retesting"], group="Estimation"),
        Key("people.insights_min_group", "Smallest group shown in figures per person or role", "int", 3, ("platform", "tenant"), "Privacy", minimum=1, maximum=100),
    ):
        register(k)


@dataclass
class Resolved:
    key: str
    value: Any
    origin: str                      # the level the value comes from; "default" when nobody set it
    origin_id: str | None
    locked_at: str | None            # a level above that locked it
    chain: list[dict] = field(default_factory=list)


def bu_chain(db: Session, tenant_id: str, bu_id: str | None) -> list[str]:
    """The business unit and the ones it sits in, from the top."""
    out: list[str] = []
    while bu_id and bu_id not in out and len(out) < 20:
        bu = db.get(DiBusinessUnit, bu_id)
        if bu is None or bu.tenant_id != tenant_id:
            break
        out.append(bu.id)
        bu_id = bu.parent_id
    return out[::-1]


def chain(db: Session, tenant_id: str, project_id: str | None = None, extra: list[tuple[str, str]] | tuple = (), bu_id: str | None = None) -> list[tuple[str, str]]:
    """[(level, id)] from the platform down to the most specific scope."""
    out = [("platform", PLATFORM_ID), ("tenant", tenant_id)]
    if project_id:
        p = db.get(DiProjectProfile, project_id)
        bu_id = p.business_unit_id if p else None
    out += [("business_unit", b) for b in bu_chain(db, tenant_id, bu_id)]
    if project_id:
        out.append(("project", project_id))
    return out + list(extra)


def _rows(db: Session, links: list[tuple[str, str]], keys: list[str] | None = None) -> dict[tuple[str, str, str], DiConfig]:
    q = select(DiConfig).where(DiConfig.scope_id.in_([i for _, i in links]))
    if keys is not None:
        q = q.where(DiConfig.key.in_(keys))
    wanted = set(links)
    return {(r.scope_type, r.scope_id, r.key): r for r in db.scalars(q) if (r.scope_type, r.scope_id) in wanted}


def _resolve(k: Key, links: list[tuple[str, str]], rows) -> Resolved:
    out = Resolved(k.key, k.default, "default", None, None)
    for level, sid in links:
        r = rows.get((level, sid, k.key))
        if r is None:
            continue
        out.chain.append({"level": level, "id": sid, "value": r.value, "locked": r.locked, "by": r.set_by, "at": r.set_at.isoformat()})
        if out.locked_at:
            continue
        out.value, out.origin, out.origin_id = r.value, level, sid
        if r.locked:
            out.locked_at = level
    return out


def resolve(db: Session, tenant_id: str, project_id: str | None, key: str, extra=()) -> Resolved:
    k = KEYS.get(key)
    if k is None:
        raise KeyError(key)
    links = chain(db, tenant_id, project_id, extra)
    return _resolve(k, links, _rows(db, links, [key]))


def value(db: Session, tenant_id: str, project_id: str | None, key: str, extra=()) -> Any:
    return resolve(db, tenant_id, project_id, key, extra).value


def links_for(db: Session, tenant_id: str, level: str, scope_id: str, project_id: str | None = None) -> list[tuple[str, str]]:
    """The chain that ends at a scope."""
    if level == "platform":
        return [("platform", PLATFORM_ID)]
    if level == "tenant":
        return chain(db, tenant_id)
    if level == "business_unit":
        return chain(db, tenant_id, bu_id=scope_id)
    if level == "project":
        return chain(db, tenant_id, scope_id)
    return chain(db, tenant_id, project_id, [(level, scope_id)])


def describe(db: Session, tenant_id: str, level: str, scope_id: str, project_id: str | None = None) -> list[dict]:
    """Every key that can be set at this level, with its value here and where that comes from."""
    links = links_for(db, tenant_id, level, scope_id, project_id)
    rows = _rows(db, links)
    out = []
    for k in KEYS.values():
        if level not in k.levels:
            continue
        r = _resolve(k, links, rows)
        here = rows.get((level, scope_id, k.key))
        out.append({"key": k.key, "title": k.title, "kind": k.kind, "group": k.group, "choices": list(k.choices), "help": k.help,
                    "minimum": k.minimum, "maximum": k.maximum, "default": k.default, "value": r.value, "origin": r.origin,
                    "set_here": here is not None and r.origin == level, "locked_here": bool(here and here.locked),
                    "locked_above": r.locked_at if r.locked_at and r.locked_at != level else None, "chain": r.chain})
    return out


def check(k: Key, v: Any) -> Any:
    def bad(msg: str):
        raise HTTPException(422, f"{k.title}: {msg}")
    if k.kind == "bool":
        if not isinstance(v, bool):
            bad("give true or false.")
    elif k.kind in ("int", "float"):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or (k.kind == "int" and int(v) != v):
            bad("give a whole number." if k.kind == "int" else "give a number.")
        v = int(v) if k.kind == "int" else float(v)
        if (k.minimum is not None and v < k.minimum) or (k.maximum is not None and v > k.maximum):
            bad(f"give a value from {k.minimum:g} to {k.maximum:g}.")
    elif k.kind == "enum":
        if v not in k.choices:
            bad(f"choose one of {', '.join(k.choices)}.")
    elif k.kind == "str":
        if not isinstance(v, str) or len(v) > 2000:
            bad("give a text of up to 2000 characters.")
    elif k.kind == "list":
        if not isinstance(v, list) or (not v and not k.allow_empty) or not all(isinstance(x, str) and 0 < len(x.strip()) <= 60 for x in v) or len(v) > 100:
            bad(f"give a list of {0 if k.allow_empty else 1} to 100 names of up to 60 characters.")
        v = list(dict.fromkeys(x.strip() for x in v))
    elif k.kind == "map":
        if not isinstance(v, dict) or not 0 < len(v) <= 50:
            bad("give 1 to 50 names, each with a number.")
        out = {}
        for name, n in v.items():
            if not isinstance(name, str) or not 0 < len(name.strip()) <= 30 or isinstance(n, bool) or not isinstance(n, (int, float)) or n < 0 or n > 100000:
                bad("each name has up to 30 characters and a number from 0 to 100000.")
            out[name.strip()] = n
        v = out
    elif k.kind == "tables":
        if not isinstance(v, dict) or len(v) > 30:
            bad("give up to 30 names, each with sizes and hours, e.g. bug: S=4, M=8.")
        out = {}
        for name, t in v.items():
            if not isinstance(name, str) or not 0 < len(name.strip()) <= 60 or not isinstance(t, dict) or not 0 < len(t) <= 50:
                bad("each name has up to 60 characters and 1 to 50 sizes with hours.")
            row = {}
            for size, n in t.items():
                if not isinstance(size, str) or not 0 < len(size.strip()) <= 30 or isinstance(n, bool) or not isinstance(n, (int, float)) or n < 0 or n > 100000:
                    bad("each size has up to 30 characters and hours from 0 to 100000.")
                row[size.strip()] = n
            out[name.strip()] = row
        v = out
    return v


def set_value(db: Session, actor: str, tenant_id: str | None, level: str, scope_id: str, key: str, v: Any, locked: bool = False,
              project_id: str | None = None) -> tuple[Any, Any]:
    """Set (or with v None and not locked: remove) a value at one level. Returns (before, after) as seen at that level."""
    k = KEYS.get(key)
    if k is None:
        raise HTTPException(404, f"There is no setting called {key}.")
    if level not in k.levels:
        raise HTTPException(422, f"{k.title} cannot be set for a {level.replace('_', ' ')}.")
    links = links_for(db, tenant_id or "", level, scope_id, project_id)
    before = _resolve(k, links, _rows(db, links, [key]))
    if before.locked_at and before.locked_at != level:
        raise HTTPException(409, f"{k.title} is locked at the level {before.locked_at.replace('_', ' ')}. Ask there to change it.")
    if key.startswith("assistant."):      # the assistant's settings can only be narrowed below (app/assistant/policy.py)
        from app.assistant.policy import refuse_widening
        if why := refuse_widening(db, tenant_id, level, scope_id, project_id, key, v):
            raise HTTPException(409, f"{k.title}: {why}")
        if k.choices and k.kind == "list" and v is not None and (bad := [x for x in v if x not in k.choices]):
            raise HTTPException(422, f"{k.title}: unknown {', '.join(bad)}; choose from {', '.join(k.choices)}.")
    if key.startswith("module.") and v:
        from app.delivery.modules import BY_KEY
        m = BY_KEY[key.split(".")[1]]
        if m.status != "available":
            raise HTTPException(409, f"{m.title} is not built yet (phase {m.phase}), so it cannot be switched on.")
    row = db.scalar(select(DiConfig).where(DiConfig.scope_type == level, DiConfig.scope_id == scope_id, DiConfig.key == key))
    if v is None and not locked:
        if row is not None:
            db.delete(row)
    else:
        v = check(k, v if v is not None else before.value)
        if row is None:
            row = DiConfig(tenant_id=tenant_id if level != "platform" else None, scope_type=level, scope_id=scope_id, key=key)
            db.add(row)
        row.value, row.locked, row.set_by, row.set_at = v, locked, actor, utcnow()
    db.flush()
    after = _resolve(k, links, _rows(db, links, [key]))
    return before.value, after.value


_registered()
