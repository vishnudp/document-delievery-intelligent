"""Platform-native project management: periods, work items, dependencies and effort, kept in the Project Data Hub.

People edit their own work directly. What changes a plan that people committed to goes through governance:
* moving items into or out of an active sprint or phase (action work.scope_change), when work.scope_changes_need_decision is on;
* closing a period (action period.close).
"""
from __future__ import annotations

import re
from datetime import date

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.delivery import config, estimates, governance, hierarchy
from app.delivery.models import DiDecision, DiDependency, DiPeriod, DiSourceLink, DiWorkItem, DiWorklog, utcnow
from app.pipeline.engine import audit

PERIOD_KINDS = ("quarter", "sprint", "release", "milestone", "phase")
FIELD_OF_KIND = {"quarter": "quarter_id", "release": "release_id", "sprint": "period_id", "phase": "period_id", "milestone": "period_id"}
PERIOD_STATUSES = ("planned", "active", "closed")
DEPENDENCY_KINDS = ("blocks", "depends_on", "relates")

config.register(config.Key("work.scope_changes_need_decision", "Changes to an active sprint or phase go through the register", "bool", True,
                           group="Work", help="On: moving work into or out of an active period is proposed and decided, not edited directly."))
config.register(config.Key("work.key_prefix", "Prefix of the keys of new work items", "str", "", ("tenant", "business_unit", "project"), "Work",
                           help="Empty: made from the name of the project."))


# ------------------------------------------------------------------ periods

class PeriodIn(BaseModel):
    kind: str
    name: str = Field(min_length=1, max_length=120)
    parent_id: str | None = None
    starts_on: date | None = None
    ends_on: date | None = None
    goal: str = Field(default="", max_length=4000)
    capacity_hours: float | None = Field(default=None, ge=0, le=10_000_000)

    @field_validator("kind")
    @classmethod
    def _kind(cls, v: str) -> str:
        if v not in PERIOD_KINDS:
            raise ValueError(f"choose one of {', '.join(PERIOD_KINDS)}")
        return v


class PeriodPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    parent_id: str | None = None
    starts_on: date | None = None
    ends_on: date | None = None
    goal: str | None = Field(default=None, max_length=4000)
    capacity_hours: float | None = Field(default=None, ge=0, le=10_000_000)
    status: str | None = None


def period(db: Session, project_id: str, period_id: str | None) -> DiPeriod | None:
    if not period_id:
        return None
    p = db.get(DiPeriod, period_id)
    if p is None or p.project_id != project_id:
        raise HTTPException(404, "Period not found.")
    return p


def _dates(starts: date | None, ends: date | None) -> None:
    if starts and ends and ends < starts:
        raise HTTPException(422, "The end date is before the start date.")


def create_period(db: Session, tenant_id: str, project_id: str, actor: str, body: PeriodIn) -> DiPeriod:
    _dates(body.starts_on, body.ends_on)
    parent = period(db, project_id, body.parent_id)
    if parent and parent.kind == "sprint":
        raise HTTPException(422, "A sprint cannot contain another period.")
    hierarchy.check_period_parent(body.kind, parent, body.starts_on, body.ends_on)
    if db.scalar(select(DiPeriod.id).where(DiPeriod.project_id == project_id, DiPeriod.kind == body.kind, DiPeriod.name == body.name.strip())):
        raise HTTPException(409, f"There is a {body.kind} called {body.name} already.")
    p = DiPeriod(tenant_id=tenant_id, project_id=project_id, created_by=actor, **{**body.model_dump(), "name": body.name.strip()})
    db.add(p)
    db.flush()
    audit(db, "di.period.created", tenant_id=tenant_id, workspace_id=project_id, actor=actor, period=p.id, kind=p.kind, name=p.name)
    return p


def update_period(db: Session, project_id: str, actor: str, p: DiPeriod, body: PeriodPatch) -> DiPeriod:
    data = body.model_dump(exclude_unset=True)
    if "status" in data:
        if data["status"] not in PERIOD_STATUSES:
            raise HTTPException(422, f"choose one of {', '.join(PERIOD_STATUSES)}")
        if data["status"] == "closed" and p.status != "closed":
            raise HTTPException(409, "Closing a period is a decision: propose it in the register (action period.close).")
        if p.status == "closed" and data["status"] != "closed":
            raise HTTPException(409, "A closed period stays closed, so that what was measured in it does not change.")
    if "parent_id" in data:
        parent = period(db, project_id, data["parent_id"])
        if parent and (parent.id == p.id or parent.kind == "sprint"):
            raise HTTPException(422, "This period cannot sit there.")
    if {"parent_id", "starts_on", "ends_on"} & data.keys():
        hierarchy.check_period_parent(p.kind, period(db, project_id, data.get("parent_id", p.parent_id)),
                                      data.get("starts_on", p.starts_on), data.get("ends_on", p.ends_on))
    _dates(data.get("starts_on", p.starts_on), data.get("ends_on", p.ends_on))
    before = {k: str(getattr(p, k)) for k in data}
    for k, v in data.items():
        setattr(p, k, v.strip() if isinstance(v, str) and k == "name" else v)
    audit(db, "di.period.changed", tenant_id=p.tenant_id, workspace_id=project_id, actor=actor, period=p.id, before=before, after={k: str(v) for k, v in data.items()})
    return p


def delete_period(db: Session, project_id: str, actor: str, p: DiPeriod) -> None:
    """Only a period that holds nothing can be deleted; otherwise it is closed through the register."""
    if p.status == "closed":
        raise HTTPException(409, f"{p.name} is closed: its figures are kept.")
    if p.status == "active":
        raise HTTPException(409, f"{p.name} is running. Propose closing it instead.")
    n = db.scalar(select(func.count()).select_from(DiWorkItem).where(DiWorkItem.project_id == project_id,
                  (DiWorkItem.period_id == p.id) | (DiWorkItem.quarter_id == p.id) | (DiWorkItem.release_id == p.id)))
    if n:
        raise HTTPException(409, f"{p.name} holds {n} work item(s). Move them out first.")
    if db.scalar(select(DiPeriod.id).where(DiPeriod.parent_id == p.id)):
        raise HTTPException(409, f"{p.name} contains other periods. Delete or move them first.")
    audit(db, "di.period.deleted", tenant_id=p.tenant_id, workspace_id=project_id, actor=actor, period=p.id, kind=p.kind, name=p.name)
    db.delete(p)


def period_view(p: DiPeriod, counts: dict | None = None) -> dict:
    return {"id": p.id, "kind": p.kind, "name": p.name, "parent_id": p.parent_id, "starts_on": p.starts_on.isoformat() if p.starts_on else None,
            "ends_on": p.ends_on.isoformat() if p.ends_on else None, "status": p.status, "goal": p.goal, "capacity_hours": p.capacity_hours,
            "source_system": p.source_system, **({"items": counts} if counts is not None else {})}


# ------------------------------------------------------------------ work items

class ItemIn(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    kind: str = "story"
    key: str | None = Field(default=None, max_length=60)
    description: str = Field(default="", max_length=50_000)
    status: str = "todo"
    parent_id: str | None = None
    period_id: str | None = None
    quarter_id: str | None = None
    release_id: str | None = None
    assignee: str = Field(default="", max_length=120)
    priority: str = Field(default="", max_length=20)
    module: str = Field(default="", max_length=120)
    requirement_type: str = Field(default="", max_length=60)
    complexity: str = Field(default="", max_length=20)
    story_points: float | None = Field(default=None, ge=0, le=10_000)
    tshirt_size: str = Field(default="", max_length=10)
    estimate_hours: float | None = Field(default=None, ge=0, le=1_000_000)
    remaining_hours: float | None = Field(default=None, ge=0, le=1_000_000)
    starts_on: date | None = None
    due_on: date | None = None
    custom: dict = Field(default_factory=dict)


class ItemPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    kind: str | None = None
    description: str | None = Field(default=None, max_length=50_000)
    status: str | None = None
    parent_id: str | None = None
    period_id: str | None = None
    quarter_id: str | None = None
    release_id: str | None = None
    assignee: str | None = Field(default=None, max_length=120)
    priority: str | None = Field(default=None, max_length=20)
    module: str | None = Field(default=None, max_length=120)
    requirement_type: str | None = Field(default=None, max_length=60)
    complexity: str | None = Field(default=None, max_length=20)
    story_points: float | None = Field(default=None, ge=0, le=10_000)
    tshirt_size: str | None = Field(default=None, max_length=10)
    estimate_hours: float | None = Field(default=None, ge=0, le=1_000_000)
    remaining_hours: float | None = Field(default=None, ge=0, le=1_000_000)
    starts_on: date | None = None
    due_on: date | None = None
    custom: dict | None = None
    archived: bool | None = None
    revision: int | None = None          # the revision the person saw; a different one means somebody else changed it
    estimate_reason: str | None = Field(default=None, max_length=40)     # needed when a committed estimate changes
    estimate_note: str = Field(default="", max_length=2000)


def item(db: Session, project_id: str, item_id: str | None) -> DiWorkItem | None:
    if not item_id:
        return None
    i = db.get(DiWorkItem, item_id)
    if i is None or i.project_id != project_id:
        raise HTTPException(404, "Work item not found.")
    return i


def _prefix(db: Session, tenant_id: str, project_id: str, name: str) -> str:
    own = (config.value(db, tenant_id, project_id, "work.key_prefix") or "").strip().upper()
    if own:
        return re.sub(r"[^A-Z0-9]", "", own)[:10] or "DI"
    words = re.findall(r"[A-Za-z0-9]+", name)
    return ("".join(w[0] for w in words[:4]).upper() if len(words) > 1 else (words[0][:4].upper() if words else "DI")) or "DI"


def _next_key(db: Session, tenant_id: str, project_id: str, project_name: str) -> str:
    prefix = _prefix(db, tenant_id, project_id, project_name)
    n = db.scalar(select(func.count()).select_from(DiWorkItem).where(DiWorkItem.project_id == project_id)) or 0
    while True:
        n += 1
        key = f"{prefix}-{n}"
        if not db.scalar(select(DiWorkItem.id).where(DiWorkItem.project_id == project_id, DiWorkItem.key == key)):
            return key


def _check_values(db: Session, tenant_id: str, project_id: str, data: dict) -> None:
    for field, setting in (("status", "work.statuses"), ("kind", "work.kinds"), ("tshirt_size", "work.tshirt_sizes")):
        if data.get(field) and data[field] not in (allowed := config.value(db, tenant_id, project_id, setting)):
            raise HTTPException(422, f"{field.replace('_', ' ').capitalize()} {data[field]!r} is not one of {', '.join(allowed)} (setting {setting}).")
    for field, kinds in (("period_id", ("sprint", "phase", "milestone")), ("quarter_id", ("quarter",)), ("release_id", ("release",))):
        if p := period(db, project_id, data.get(field)):
            if p.kind not in kinds:
                raise HTTPException(422, f"{field.removesuffix('_id').capitalize()} must be a {' or '.join(kinds)}.")
            if p.status == "closed":
                raise HTTPException(409, f"{p.name} is closed.")
    if (s := data.get("starts_on")) and (e := data.get("due_on")) and e < s:
        raise HTTPException(422, "The due date is before the start date.")


def _scope_guard(db: Session, tenant_id: str, project_id: str, before: str | None, after: str | None) -> None:
    if before == after or not config.value(db, tenant_id, project_id, "work.scope_changes_need_decision"):
        return
    for pid in (before, after):
        if (p := period(db, project_id, pid)) and p.status == "active":
            raise HTTPException(409, f"{p.name} is active. Propose the change in the register (action work.scope_change), so that it is decided and recorded.")


def create_item(db: Session, tenant_id: str, project_id: str, project_name: str, actor: str, body: ItemIn) -> DiWorkItem:
    data = body.model_dump()
    _check_values(db, tenant_id, project_id, data)
    hierarchy.place_item(db, project_id, data)
    for f in ("period_id", "quarter_id", "release_id"):
        _scope_guard(db, tenant_id, project_id, None, data[f])
    key = (data.pop("key") or "").strip() or _next_key(db, tenant_id, project_id, project_name)
    if db.scalar(select(DiWorkItem.id).where(DiWorkItem.project_id == project_id, DiWorkItem.key == key)):
        raise HTTPException(409, f"There is a work item {key} already.")
    i = DiWorkItem(tenant_id=tenant_id, project_id=project_id, key=key, created_by=actor, source_system="native", **{**data, "title": data["title"].strip()})
    if i.status == "done":
        i.done_on = date.today()
    db.add(i)
    db.flush()
    estimates.record(db, i, actor, note="when the item was added")
    audit(db, "di.item.created", tenant_id=tenant_id, workspace_id=project_id, actor=actor, item=i.id, key=i.key)
    return i


PLACING = {"kind", "parent_id", "period_id", "quarter_id", "release_id"}


def update_item(db: Session, tenant_id: str, project_id: str, actor: str, i: DiWorkItem, body: ItemPatch) -> DiWorkItem:
    data = body.model_dump(exclude_unset=True)
    seen = data.pop("revision", None)
    reason, why = data.pop("estimate_reason", None), data.pop("estimate_note", "")
    for k in ("title", "kind", "status", "archived"):
        if k in data and data[k] is None:
            raise HTTPException(422, f"{k.capitalize()} cannot be empty.")
    for k in ("description", "assignee", "priority", "module", "requirement_type", "complexity", "tshirt_size"):
        if k in data and data[k] is None:
            data[k] = ""
    if "custom" in data and data["custom"] is None:
        data["custom"] = {}
    if seen is not None and seen != i.revision:
        raise HTTPException(409, f"{i.key} was changed by somebody else since you opened it. Reload it first.")
    _check_values(db, tenant_id, project_id, data)
    if "parent_id" in data and (pa := item(db, project_id, data["parent_id"])) and pa.id == i.id:
        raise HTTPException(422, "An item cannot be its own parent.")
    estimates.check_reason(db, i, data, reason)
    if PLACING & data.keys():
        hierarchy.place_item(db, project_id, data, i)
    for f in ("period_id", "quarter_id", "release_id"):
        if f in data:
            _scope_guard(db, tenant_id, project_id, getattr(i, f), data[f])
    before = {k: _plain(getattr(i, k)) for k in data}
    for k, v in data.items():
        setattr(i, k, v)
    if data.get("status") == "done" and before.get("status") != "done":
        i.done_on = date.today()
    elif "status" in data and data["status"] != "done":
        i.done_on = None
    i.revision += 1
    if PLACING & data.keys():
        hierarchy.follow(db, i)
    if any(f in data for f in estimates.FIELDS):
        estimates.record(db, i, actor, reason=reason or "", note=why)
    audit(db, "di.item.changed", tenant_id=tenant_id, workspace_id=project_id, actor=actor, item=i.id, key=i.key, before=before,
          after={k: _plain(v) for k, v in data.items()})
    return i


def delete_item(db: Session, project_id: str, actor: str, i: DiWorkItem) -> None:
    """Delete only what has no history: no effort, no parts, not imported, never in a decision. Anything else is archived,
    so that figures and the register keep their meaning."""
    why = []
    if db.scalar(select(DiWorklog.id).where(DiWorklog.item_id == i.id)):
        why.append("effort is recorded on it")
    if db.scalar(select(DiWorkItem.id).where(DiWorkItem.parent_id == i.id)):
        why.append("it has parts")
    if i.source_system != "native" or db.scalar(select(DiSourceLink.id).where(DiSourceLink.entity == "work_item", DiSourceLink.entity_id == i.id)):
        why.append("it came from a source")
    if any(i.id in str(p) for p in db.scalars(select(DiDecision.payload).where(DiDecision.project_id == project_id))):
        why.append("a decision refers to it")
    if why:
        raise HTTPException(409, f"{i.key} cannot be deleted because {' and '.join(why)}. Archive it instead.")
    audit(db, "di.item.deleted", tenant_id=i.tenant_id, workspace_id=project_id, actor=actor, item=i.id, key=i.key, title=i.title)
    db.delete(i)


def _plain(v):
    return v.isoformat() if isinstance(v, date) else v


def item_view(i: DiWorkItem, spent: float | None = None) -> dict:
    return {"id": i.id, "key": i.key, "kind": i.kind, "title": i.title, "description": i.description, "status": i.status, "status_raw": i.status_raw,
            "parent_id": i.parent_id, "period_id": i.period_id, "quarter_id": i.quarter_id, "release_id": i.release_id, "assignee": i.assignee,
            "priority": i.priority, "module": i.module, "requirement_type": i.requirement_type, "complexity": i.complexity,
            "story_points": i.story_points, "tshirt_size": i.tshirt_size, "estimate_hours": i.estimate_hours, "remaining_hours": i.remaining_hours,
            "starts_on": _plain(i.starts_on), "due_on": _plain(i.due_on), "done_on": _plain(i.done_on), "unplanned": i.unplanned,
            "custom": i.custom, "source_system": i.source_system, "source_id": i.source_id, "archived": i.archived, "revision": i.revision,
            "updated_at": i.updated_at.isoformat(), **({"spent_hours": round(spent, 2)} if spent is not None else {})}


def spent_by_item(db: Session, project_id: str) -> dict[str, float]:
    return dict(db.execute(select(DiWorklog.item_id, func.sum(DiWorklog.hours)).where(DiWorklog.project_id == project_id).group_by(DiWorklog.item_id)).all())


# ------------------------------------------------------------------ dependencies and effort

class DependencyIn(BaseModel):
    to_item_id: str
    kind: str = "blocks"
    note: str = Field(default="", max_length=2000)


def add_dependency(db: Session, tenant_id: str, project_id: str, actor: str, frm: DiWorkItem, body: DependencyIn) -> DiDependency:
    if body.kind not in DEPENDENCY_KINDS:
        raise HTTPException(422, f"choose one of {', '.join(DEPENDENCY_KINDS)}")
    to = item(db, project_id, body.to_item_id)
    if to.id == frm.id:
        raise HTTPException(422, "An item cannot depend on itself.")
    if body.kind in ("blocks", "depends_on") and _reaches(db, project_id, to.id, frm.id):
        raise HTTPException(422, f"That would make a circle: {to.key} already leads to {frm.key}.")
    if db.scalar(select(DiDependency.id).where(DiDependency.from_item_id == frm.id, DiDependency.to_item_id == to.id, DiDependency.kind == body.kind)):
        raise HTTPException(409, "This dependency exists already.")
    d = DiDependency(tenant_id=tenant_id, project_id=project_id, from_item_id=frm.id, to_item_id=to.id, kind=body.kind, note=body.note, created_by=actor)
    db.add(d)
    db.flush()
    audit(db, "di.dependency.added", tenant_id=tenant_id, workspace_id=project_id, actor=actor, frm=frm.key, to=to.key, kind=body.kind)
    return d


def _reaches(db: Session, project_id: str, start: str, goal: str) -> bool:
    edges: dict[str, list[str]] = {}
    for a, b in db.execute(select(DiDependency.from_item_id, DiDependency.to_item_id).where(DiDependency.project_id == project_id,
                                                                                            DiDependency.kind.in_(("blocks", "depends_on")))):
        edges.setdefault(a, []).append(b)
    seen, todo = set(), [start]
    while todo:
        x = todo.pop()
        if x == goal:
            return True
        if x not in seen:
            seen.add(x)
            todo += edges.get(x, [])
    return False


class WorklogIn(BaseModel):
    hours: float = Field(gt=0, le=24)
    on_date: date
    category: str = "development"
    person: str = Field(default="", max_length=120)
    note: str = Field(default="", max_length=2000)


def add_worklog(db: Session, tenant_id: str, project_id: str, actor: str, i: DiWorkItem, body: WorklogIn) -> DiWorklog:
    cats = config.value(db, tenant_id, project_id, "estimation.effort_categories")
    if body.category not in cats:
        raise HTTPException(422, f"Category {body.category!r} is not one of {', '.join(cats)} (setting estimation.effort_categories).")
    if body.on_date > date.today():
        raise HTTPException(422, "Effort cannot be recorded for a day in the future.")
    w = DiWorklog(tenant_id=tenant_id, project_id=project_id, item_id=i.id, created_by=actor, source_system="native",
                  **{**body.model_dump(), "person": body.person.strip() or actor})
    db.add(w)
    db.flush()
    audit(db, "di.worklog.added", tenant_id=tenant_id, workspace_id=project_id, actor=actor, item=i.key, hours=w.hours, category=w.category)
    return w


class WorklogPatch(BaseModel):
    hours: float | None = Field(default=None, gt=0, le=24)
    on_date: date | None = None
    category: str | None = None
    note: str | None = Field(default=None, max_length=2000)


def _worklog_guard(db: Session, w: DiWorklog, actor: str, may_manage: bool) -> None:
    if w.created_by != actor and not may_manage:
        raise HTTPException(403, "Only the person who recorded this effort, or someone who may configure delivery, can change it.")
    if w.source_system != "native":
        raise HTTPException(409, f"This effort came from {w.source_system}; change it there.")
    i = db.get(DiWorkItem, w.item_id)
    if i and i.period_id and (p := db.get(DiPeriod, i.period_id)) and p.status == "closed":
        raise HTTPException(409, f"{p.name} is closed: its effort is kept as it was measured.")


def change_worklog(db: Session, project_id: str, actor: str, w: DiWorklog, body: WorklogPatch, may_manage: bool) -> DiWorklog:
    _worklog_guard(db, w, actor, may_manage)
    data = body.model_dump(exclude_unset=True, exclude_none=True)
    if "category" in data and data["category"] not in (cats := config.value(db, w.tenant_id, project_id, "estimation.effort_categories")):
        raise HTTPException(422, f"Category {data['category']!r} is not one of {', '.join(cats)}.")
    if "on_date" in data and data["on_date"] > date.today():
        raise HTTPException(422, "Effort cannot be recorded for a day in the future.")
    before = {k: _plain(getattr(w, k)) for k in data}
    for k, v in data.items():
        setattr(w, k, v)
    audit(db, "di.worklog.changed", tenant_id=w.tenant_id, workspace_id=project_id, actor=actor, worklog=w.id, before=before,
          after={k: _plain(v) for k, v in data.items()})
    return w


def delete_worklog(db: Session, project_id: str, actor: str, w: DiWorklog, may_manage: bool) -> None:
    _worklog_guard(db, w, actor, may_manage)
    audit(db, "di.worklog.deleted", tenant_id=w.tenant_id, workspace_id=project_id, actor=actor, worklog=w.id, hours=w.hours, category=w.category,
          on_date=w.on_date.isoformat())
    db.delete(w)


def worklog_view(w: DiWorklog, key: str | None = None) -> dict:
    return {"id": w.id, "item_id": w.item_id, "item_key": key, "person": w.person, "category": w.category, "hours": w.hours,
            "on_date": w.on_date.isoformat(), "note": w.note, "source_system": w.source_system, "created_by": w.created_by}


# ------------------------------------------------------------------ governed actions

class ScopeChange(BaseModel):
    period_id: str
    add: list[str] = Field(default_factory=list, max_length=500)
    remove: list[str] = Field(default_factory=list, max_length=500)
    move_removed_to: str | None = None
    revisions: dict[str, int] = Field(default_factory=dict)       # the revision of each item when it was proposed


def scope_change_payload(db: Session, project_id: str, body: ScopeChange) -> dict:
    """Fill in the revisions, so the executor can see whether an item changed after the proposal."""
    target = period(db, project_id, body.period_id)
    if target.status == "closed":
        raise HTTPException(409, f"{target.name} is closed.")
    if (to := period(db, project_id, body.move_removed_to)) and (to.kind != target.kind or to.status == "closed"):
        raise HTTPException(422, "Removed items can only move to another open period of the same kind.")
    if set(body.add) & set(body.remove):
        raise HTTPException(422, "An item cannot be added and removed at once.")
    if not body.add and not body.remove:
        raise HTTPException(422, "Add or remove at least one item.")
    revs = {}
    for iid in [*body.add, *body.remove]:
        i = item(db, project_id, iid)
        if FIELD_OF_KIND[target.kind] == "period_id":
            if i.kind in hierarchy.SPANS_SPRINTS:
                raise HTTPException(422, f"{i.key} is an epic: it spans sprints. Take its stories into {target.name} instead.")
            if i.kind in hierarchy.FOLLOWS_PARENT and i.parent_id:
                raise HTTPException(422, f"{i.key} is a {i.kind}: it goes where its parent goes. Change the scope of the parent instead.")
        revs[iid] = i.revision
    return {**body.model_dump(), "revisions": revs}


def _execute_scope_change(ctx: governance.Context, payload: dict) -> dict:
    db = ctx.db
    target = period(db, ctx.project_id, payload["period_id"])
    if target.status == "closed":
        raise governance.Stale(f"{target.name} was closed after the proposal.")
    elsewhere = period(db, ctx.project_id, payload.get("move_removed_to"))
    changed = []
    for iid in [*payload["add"], *payload["remove"]]:
        i = item(db, ctx.project_id, iid)
        if (seen := payload["revisions"].get(iid)) is not None and seen != i.revision:
            raise governance.Stale(f"{i.key} was changed after the proposal. Propose again with the current state.")
        changed.append(i)
    field = FIELD_OF_KIND[target.kind]
    added = removed = 0

    def quarter_of(p: DiPeriod | None, i: DiWorkItem) -> None:      # a sprint lies in a quarter; the item goes with it
        if field == "period_id" and p is not None and (q := hierarchy._up(db, p, "quarter")) is not None:
            i.quarter_id = q.id
    for i in changed:
        if i.id in payload["add"]:
            if getattr(i, field) != target.id:
                setattr(i, field, target.id)
                quarter_of(target, i)
                i.unplanned = i.unplanned or target.status == "active"
                added += 1
        elif getattr(i, field) == target.id:
            setattr(i, field, elsewhere.id if elsewhere else None)
            quarter_of(elsewhere, i)
            removed += 1
        i.revision += 1
        hierarchy.follow(db, i)
    audit(db, "di.scope.changed", tenant_id=ctx.tenant_id, workspace_id=ctx.project_id, actor=ctx.actor, period=target.id, added=added, removed=removed,
          decision=ctx.decision_id)
    return {"added": added, "removed": removed, "period": target.name}


class PeriodClose(BaseModel):
    period_id: str
    open_items_to: str | None = None        # a later period for what is not done; None leaves them without a period


def _execute_close(ctx: governance.Context, payload: dict) -> dict:
    db = ctx.db
    p = period(db, ctx.project_id, payload["period_id"])
    if p.status == "closed":
        raise governance.Stale(f"{p.name} is closed already.")
    to = period(db, ctx.project_id, payload.get("open_items_to"))
    if to and (to.status == "closed" or to.kind != p.kind):
        raise HTTPException(409, "Open items can only move to a period of the same kind that is not closed.")
    field = {"quarter": DiWorkItem.quarter_id, "release": DiWorkItem.release_id}.get(p.kind, DiWorkItem.period_id)
    items = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == ctx.project_id, field == p.id, DiWorkItem.archived.is_(False))))
    done = [i for i in items if i.status in ("done", "cancelled")]
    moved = 0
    for i in items:
        if i.status not in ("done", "cancelled"):
            setattr(i, field.key, to.id if to else None)
            i.revision += 1
            moved += 1
            hierarchy.follow(db, i)
    p.status = "closed"
    snapshot = {"items": len(items), "done": len(done), "moved": moved, "moved_to": to.name if to else None, "closed_at": utcnow().isoformat()}
    audit(db, "di.period.closed", tenant_id=ctx.tenant_id, workspace_id=ctx.project_id, actor=ctx.actor, period=p.id, decision=ctx.decision_id, **snapshot)
    return snapshot


governance.register(governance.Action("work.scope_change", "Change the scope of a sprint or phase", "delivery", "delivery_approve", ScopeChange,
                                      _execute_scope_change, risk="medium"))
governance.register(governance.Action("period.close", "Close a quarter, sprint, release or phase", "delivery", "delivery_approve", PeriodClose,
                                      _execute_close, risk="medium"))
governance.register(governance.Action("advice", "Advice without a change by the app", "delivery", "delivery_work", None, None, risk="low", allow_auto=False))


class NewItem(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    kind: str = "task"
    parent_id: str | None = None
    assignee: str = Field(default="", max_length=120)
    estimate_hours: float | None = Field(default=None, ge=0, le=10_000)


class AddItems(BaseModel):
    """New items, and the sprint or phase they go into (taking them into an active one changes its commitment)."""
    items: list[NewItem] = Field(min_length=1, max_length=50)
    period_id: str | None = None


def _execute_add_items(ctx: governance.Context, payload: dict) -> dict:
    db = ctx.db
    from app.models import Workspace
    ws = db.get(Workspace, ctx.project_id)
    target = period(db, ctx.project_id, payload.get("period_id"))
    if target is not None and target.status == "closed":
        raise governance.Stale(f"{target.name} was closed after the proposal.")
    made = []
    for n in payload["items"]:
        i = create_item(db, ctx.tenant_id, ctx.project_id, ws.name, ctx.actor, ItemIn(title=n["title"], kind=n["kind"], parent_id=n.get("parent_id"),
                                                                                       assignee=n.get("assignee") or "", estimate_hours=n.get("estimate_hours")))
        made.append(i)
    placed = [i.id for i in made if target is not None and not i.parent_id]
    if placed:
        _execute_scope_change(ctx, {"period_id": target.id, "add": placed, "remove": [], "move_removed_to": None, "revisions": {}})
    return {"created": [i.key for i in made], "period": target.name if target else None}


governance.register(governance.Action("work.add_items", "Add new work items (into a sprint or phase)", "delivery", "delivery_approve", AddItems,
                                      _execute_add_items, risk="medium"))
