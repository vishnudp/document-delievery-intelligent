"""HTTP API of Delivery Intelligence.

Every address about a project starts with /api/projects/{ws_id}/delivery, so app/auth.py finds the project, keeps other organisations
out ("not found") and keeps readers out. Reading needs a role with "see"; every change asks app/roles.py for a permission. Records named
in an address (a period, an item, a decision) are looked up inside that project only.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db, get_tenant_id, organisation_admin, platform_admin
from app.container import Container
from app.delivery import config, entitlements, estimates, governance, hierarchy, imports, modules, orchestrator, sizing, work, workflows
from app.delivery.agents.base import AGENTS
from app.delivery.models import (DiAgentRun, DiBusinessUnit, DiConfig, DiDecision, DiDecisionEvent, DiDependency, DiPeriod, DiProjectProfile, DiSource,
                                 DiSourceLink, DiStagedRecord, DiSyncRun, DiVarianceReason, DiWorkflowRun, DiWorkflowTemplate, DiWorkItem, DiWorklog)
from app.models import Tenant, Workspace
from app.pipeline.engine import audit
from app.roles import can, require

project = APIRouter(prefix="/api/projects/{ws_id}/delivery", tags=["delivery"])
organisation = APIRouter(prefix="/api/organisation/delivery", tags=["delivery"])
platform = APIRouter(prefix="/api/platform/delivery", tags=["delivery"])


def _ws(db: Session, ws_id: str) -> Workspace:
    ws = db.get(Workspace, ws_id)
    if ws is None:
        raise HTTPException(404, "Project not found.")
    return ws


def _on(db: Session, c: Container, ws: Workspace, module: str = "delivery") -> None:
    s = modules.state(db, c.settings, ws.tenant_id, ws.id, module)
    if not s.on:
        raise HTTPException(409, s.reason)


def _profile(db: Session, ws: Workspace) -> DiProjectProfile:
    p = db.get(DiProjectProfile, ws.id)
    if p is None:
        p = DiProjectProfile(project_id=ws.id, tenant_id=ws.tenant_id)
        db.add(p)
        db.flush()
    return p


def _profile_view(p: DiProjectProfile) -> dict:
    return {"business_unit_id": p.business_unit_id, "operating_model": p.operating_model, "methodology": p.methodology, "client": p.client,
            "vendor": p.vendor, "starts_on": p.starts_on.isoformat() if p.starts_on else None, "ends_on": p.ends_on.isoformat() if p.ends_on else None,
            "people": p.people, "updated_by": p.updated_by, "updated_at": p.updated_at.isoformat() if p.updated_at else None}


# ============================================================================ the project

@project.get("")
def overview(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Overview of one project in Delivery Intelligence: its name, profile, which modules are on, work items counted by status, the number
    of periods, the Decisions summary, what the caller may do (can) and the last Data health result. Read only."""
    ws = _ws(db, ws_id)
    p = db.get(DiProjectProfile, ws.id)
    mods = modules.all_states(db, c.settings, ws.tenant_id, ws.id)
    counts = dict(db.execute(select(DiWorkItem.status, func.count()).where(DiWorkItem.project_id == ws.id, DiWorkItem.archived.is_(False))
                             .group_by(DiWorkItem.status)).all())
    last = db.scalar(select(DiAgentRun).where(DiAgentRun.project_id == ws.id, DiAgentRun.agent == "data_health", DiAgentRun.status == "succeeded")
                     .order_by(DiAgentRun.finished_at.desc()).limit(1))
    return {"project": {"id": ws.id, "name": ws.name}, "profile": _profile_view(p) if p else None, "modules": mods,
            "on": next(m["on"] for m in mods if m["key"] == "delivery"), "items": counts,
            "periods": db.scalar(select(func.count()).select_from(DiPeriod).where(DiPeriod.project_id == ws.id)),
            "decisions": governance.summary(db, ws.id), "can": sorted(can(db, ws.id, actor)),
            "data_health": orchestrator.view(last) if last else None}


class ProfileIn(BaseModel):
    business_unit_id: str | None = None
    operating_model: Literal["external", "spreadsheet", "native", "hybrid"] = "native"
    methodology: Literal["scrum", "kanban", "waterfall", "hybrid", "custom"] = "scrum"
    client: str = Field(default="", max_length=120)
    vendor: str = Field(default="", max_length=120)
    starts_on: date | None = None
    ends_on: date | None = None
    people: dict[str, str] = Field(default_factory=dict)


PROFILE_PEOPLE = ("delivery_manager", "project_owner", "technical_lead", "qa_lead", "release_manager", "resource_manager")


@project.put("/profile")
def save_profile(ws_id: str, body: ProfileIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Saves how the project is run (Project profile): business unit, operating model, methodology, client, vendor, start and end dates, and
    people, a map of responsibilities (delivery_manager, project_owner, technical_lead, qa_lead, release_manager, resource_manager) to
    names. Changes it at once and audits it; needs delivery_configure. Returns the saved profile."""
    require(db, ws_id, actor, "delivery_configure", "change how the project is run")
    ws = _ws(db, ws_id)
    if body.business_unit_id and ((bu := db.get(DiBusinessUnit, body.business_unit_id)) is None or bu.tenant_id != ws.tenant_id):
        raise HTTPException(404, "Business unit not found.")
    if body.starts_on and body.ends_on and body.ends_on < body.starts_on:
        raise HTTPException(422, "The end date is before the start date.")
    if unknown := set(body.people) - set(PROFILE_PEOPLE):
        raise HTTPException(422, f"Unknown responsibility {sorted(unknown)[0]}; use {', '.join(PROFILE_PEOPLE)}.")
    p = _profile(db, ws)
    before = _profile_view(p)
    for k, v in body.model_dump().items():
        setattr(p, k, {a: b.strip()[:120] for a, b in v.items() if b.strip()} if k == "people" else v)
    p.updated_by = actor
    db.flush()
    audit(db, "di.profile.saved", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, before=before, after=_profile_view(p))
    db.commit()
    return _profile_view(p)


# ------------------------------------------------------------------ configuration of the project and below

LOWER = ("project", "period", "repository", "environment", "workflow")


def _scope(db: Session, ws: Workspace, level: str, scope_id: str | None) -> str:
    if level not in LOWER:
        raise HTTPException(422, f"In a project, settings are made for: {', '.join(LOWER)}.")
    if level == "project":
        return ws.id
    if not scope_id:
        raise HTTPException(422, f"Name the {level}.")
    if level == "period":
        work.period(db, ws.id, scope_id)
    elif level == "workflow":
        workflows.template(db, ws.tenant_id, scope_id)
    return f"{ws.id}:{scope_id}" if level in ("repository", "environment", "workflow") else scope_id


@project.get("/config")
def project_config(ws_id: str, level: str = "project", scope_id: str | None = None, db: Session = Depends(get_db)):
    """Settings of Delivery Intelligence for this project or a level below it (Settings screen). Query level is project, period, repository,
    environment or workflow; scope_id names the period, repository, environment or workflow. Returns every key that can be set there with
    its value and the level it comes from. Read only."""
    ws = _ws(db, ws_id)
    sid = _scope(db, ws, level, scope_id)
    return {"level": level, "scope_id": sid, "settings": config.describe(db, ws.tenant_id, level, sid, ws.id)}


class ConfigIn(BaseModel):
    value: Any = None
    locked: bool = False
    level: str = "project"
    scope_id: str | None = None


@project.put("/config/{key}")
def set_project_config(ws_id: str, key: str, body: ConfigIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Sets one delivery setting (key in the path) for the project or a level below it. Body: value (null removes it), locked (lower levels
    may not override it), level and scope_id. Changes it at once and audits it; needs delivery_configure. Returns the settings at that
    level."""
    require(db, ws_id, actor, "delivery_configure", "change delivery settings")
    ws = _ws(db, ws_id)
    sid = _scope(db, ws, body.level, body.scope_id)
    sized = key == "estimation.tshirt_hours" and body.level == "project"
    if sized:
        sizing.ensure(db, ws.tenant_id, ws.id, actor)
    before, after = config.set_value(db, actor, ws.tenant_id, body.level, sid, key, body.value, body.locked, ws.id)
    if sized:
        sizing.ensure(db, ws.tenant_id, ws.id, actor, "setting", "changed in Settings")
    audit(db, "di.config.changed", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, key=key, level=body.level, scope=sid,
          before=before, after=after, locked=body.locked)
    db.commit()
    return {"settings": config.describe(db, ws.tenant_id, body.level, sid, ws.id)}


# ------------------------------------------------------------------ periods

@project.get("/periods")
def periods(ws_id: str, db: Session = Depends(get_db)):
    """Lists the project's periods (quarters, sprints, releases, milestones, phases) in date order, each with the number of its work items
    by status. Read only."""
    ws = _ws(db, ws_id)
    counts: dict[str, dict] = {}
    for col in (DiWorkItem.period_id, DiWorkItem.quarter_id, DiWorkItem.release_id):
        for pid, status, n in db.execute(select(col, DiWorkItem.status, func.count()).where(DiWorkItem.project_id == ws.id, col.is_not(None),
                                                                                             DiWorkItem.archived.is_(False)).group_by(col, DiWorkItem.status)):
            counts.setdefault(pid, {})[status] = counts.get(pid, {}).get(status, 0) + n
    rows = db.scalars(select(DiPeriod).where(DiPeriod.project_id == ws.id).order_by(DiPeriod.starts_on.is_(None), DiPeriod.starts_on, DiPeriod.name))
    return {"periods": [work.period_view(p, counts.get(p.id, {})) for p in rows]}


@project.post("/periods", status_code=201)
def add_period(ws_id: str, body: work.PeriodIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Creates a period. Body: kind (quarter, sprint, release, milestone or phase), name, parent_id, starts_on, ends_on, goal and
    capacity_hours. Changes it at once; needs delivery_work and the delivery module on. Returns the new period."""
    require(db, ws_id, actor, "delivery_work", "plan periods")
    ws = _ws(db, ws_id)
    _on(db, c, ws)
    p = work.create_period(db, ws.tenant_id, ws.id, actor, body)
    db.commit()
    return work.period_view(p)


@project.patch("/periods/{period_id}")
def change_period(ws_id: str, period_id: str, body: work.PeriodPatch, db: Session = Depends(get_db), c: Container = Depends(get_container),
                  actor: str = Depends(get_actor)):
    """Changes a period: name, parent_id, dates, goal, capacity_hours or status (planned or active). Closing a period is not done here:
    propose the action period.close in Decisions; a closed period cannot be reopened. Changes it at once and audits it. Returns the
    period."""
    require(db, ws_id, actor, "delivery_work", "change periods")
    ws = _ws(db, ws_id)
    _on(db, c, ws)
    p = work.update_period(db, ws.id, actor, work.period(db, ws.id, period_id), body)
    db.commit()
    return work.period_view(p)


@project.delete("/periods/{period_id}")
def delete_period(ws_id: str, period_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Deletes a period that holds nothing: not active, not closed, no work items and no periods inside it; otherwise it answers 409.
    Changes it at once and audits it. Returns ok."""
    require(db, ws_id, actor, "delivery_work", "delete periods")
    ws = _ws(db, ws_id)
    _on(db, c, ws)
    work.delete_period(db, ws.id, actor, work.period(db, ws.id, period_id))
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ the plan: quarters, sprints, epics, stories, tasks, with their figures

@project.get("/plan")
def the_plan(ws_id: str, db: Session = Depends(get_db)):
    """The whole plan of the project as a tree (Plan screen): quarters, sprints, epics, stories and tasks, each with estimate, remaining and
    spent hours, sizes and the roll-up figures. Read only."""
    ws = _ws(db, ws_id)
    return hierarchy.plan(db, ws.tenant_id, ws.id)


# ------------------------------------------------------------------ work items

@project.get("/items")
def items(ws_id: str, period_id: str | None = None, free_of: str | None = None, status: str | None = None, kind: str | None = None, assignee: str | None = None,
          q: str | None = Query(default=None, max_length=200), archived: bool = False, limit: int = Query(default=500, ge=1, le=5000),
          db: Session = Depends(get_db)):
    """Lists work items. Query: period_id (a period, or none for items without a sprint), free_of (quarter, release, sprint, phase or
    milestone: open items not yet in a period of that kind), status, kind, assignee, q (text in title or key), archived and limit (1 to
    5000). Returns items with spent hours, and more when the limit cut the list. Read only."""
    ws = _ws(db, ws_id)
    sel = select(DiWorkItem).where(DiWorkItem.project_id == ws.id, DiWorkItem.archived.is_(archived))
    if free_of:          # items that belong to no period of this kind: candidates to take in
        if free_of not in work.FIELD_OF_KIND:
            raise HTTPException(422, f"free_of is one of {', '.join(work.FIELD_OF_KIND)}.")
        sel = sel.where(getattr(DiWorkItem, work.FIELD_OF_KIND[free_of]).is_(None), DiWorkItem.status.not_in(("done", "cancelled")))
        if work.FIELD_OF_KIND[free_of] == "period_id":       # epics span sprints; tasks go with their parent
            sel = sel.where(DiWorkItem.kind.not_in(hierarchy.SPANS_SPRINTS),
                            ~(DiWorkItem.kind.in_(hierarchy.FOLLOWS_PARENT) & DiWorkItem.parent_id.is_not(None)))
    if period_id == "none":
        sel = sel.where(DiWorkItem.period_id.is_(None))
    elif period_id:
        sel = sel.where((DiWorkItem.period_id == period_id) | (DiWorkItem.quarter_id == period_id) | (DiWorkItem.release_id == period_id))
    for col, v in ((DiWorkItem.status, status), (DiWorkItem.kind, kind), (DiWorkItem.assignee, assignee)):
        if v:
            sel = sel.where(col == v)
    if q:
        like = f"%{q.lower()}%"
        sel = sel.where(func.lower(DiWorkItem.title).like(like) | func.lower(DiWorkItem.key).like(like))
    spent = work.spent_by_item(db, ws.id)
    rows = list(db.scalars(sel.order_by(DiWorkItem.created_at).limit(limit + 1)))
    return {"items": [work.item_view(i, spent.get(i.id, 0.0)) for i in rows[:limit]], "more": len(rows) > limit}


@project.post("/items", status_code=201)
def add_item(ws_id: str, body: work.ItemIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Creates a work item (Work items screen). Body: title, kind and status (from the settings work.kinds and work.statuses), key,
    description, parent_id, period_id, quarter_id, release_id, assignee, priority, estimates (story_points, tshirt_size, estimate_hours,
    remaining_hours), dates and custom fields. Changes it at once; needs delivery_work. Returns the new item."""
    require(db, ws_id, actor, "delivery_work", "add work items")
    ws = _ws(db, ws_id)
    _on(db, c, ws)
    i = work.create_item(db, ws.tenant_id, ws.id, ws.name, actor, body)
    db.commit()
    return work.item_view(i, 0.0)


@project.get("/items/{item_id}")
def one_item(ws_id: str, item_id: str, db: Session = Depends(get_db)):
    """One work item with everything about it: its fields and spent hours, effort records (worklogs), estimate history, variance reasons,
    where it was imported from (sources) and its dependencies. Read only."""
    ws = _ws(db, ws_id)
    i = work.item(db, ws.id, item_id)
    keys = dict(db.execute(select(DiWorkItem.id, DiWorkItem.key).where(DiWorkItem.project_id == ws.id)).all())
    logs = db.scalars(select(DiWorklog).where(DiWorklog.item_id == i.id).order_by(DiWorklog.on_date.desc()))
    deps = db.scalars(select(DiDependency).where((DiDependency.from_item_id == i.id) | (DiDependency.to_item_id == i.id)))
    return {**work.item_view(i, work.spent_by_item(db, ws.id).get(i.id, 0.0)),
            "worklogs": [work.worklog_view(w, i.key) for w in logs],
            "estimates": estimates.history(db, i.id),
            "variance_reasons": [estimates.variance_view(v) for v in db.scalars(select(DiVarianceReason).where(DiVarianceReason.item_id == i.id).order_by(DiVarianceReason.created_at))],
            "sources": [{"system": s.source_system, "record": s.source_record_id, "file": s.source_file, "sheet": s.sheet, "row": s.row,
                         "at": s.imported_at.isoformat()} for s in db.scalars(select(DiSourceLink).where(DiSourceLink.entity == "work_item", DiSourceLink.entity_id == i.id).order_by(DiSourceLink.imported_at.desc()).limit(10))],
            "dependencies": [{"id": d.id, "kind": d.kind, "from": d.from_item_id, "from_key": keys.get(d.from_item_id), "to": d.to_item_id,
                              "to_key": keys.get(d.to_item_id), "note": d.note} for d in deps]}


@project.patch("/items/{item_id}")
def change_item(ws_id: str, item_id: str, body: work.ItemPatch, db: Session = Depends(get_db), c: Container = Depends(get_container),
                actor: str = Depends(get_actor)):
    """Changes fields of a work item; only the fields sent are changed. Send revision (the one you read) so a change made by somebody else
    in between is refused; a change to a committed estimate needs estimate_reason. Set archived to archive it. Changes it at once and
    audits it. Returns the item."""
    require(db, ws_id, actor, "delivery_work", "change work items")
    ws = _ws(db, ws_id)
    _on(db, c, ws)
    i = work.update_item(db, ws.tenant_id, ws.id, actor, work.item(db, ws.id, item_id), body)
    db.commit()
    return work.item_view(i, work.spent_by_item(db, ws.id).get(i.id, 0.0))


@project.delete("/items/{item_id}")
def delete_item(ws_id: str, item_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Deletes a work item that has no history: no effort, no child items, not imported and not named in any decision; otherwise it answers
    409 and asks you to archive it instead. Changes it at once and audits it. Returns ok."""
    require(db, ws_id, actor, "delivery_work", "delete work items")
    ws = _ws(db, ws_id)
    _on(db, c, ws)
    work.delete_item(db, ws.id, actor, work.item(db, ws.id, item_id))
    db.commit()
    return {"ok": True}


def _worklog(db: Session, ws: Workspace, worklog_id: str) -> DiWorklog:
    w = db.get(DiWorklog, worklog_id)
    if w is None or w.project_id != ws.id:
        raise HTTPException(404, "Effort not found.")
    return w


@project.patch("/worklogs/{worklog_id}")
def change_worklog(ws_id: str, worklog_id: str, body: work.WorklogPatch, db: Session = Depends(get_db), c: Container = Depends(get_container),
                   actor: str = Depends(get_actor)):
    """Changes an effort record (hours, on_date, category, note). Only the person who recorded it, or someone with delivery_configure, may
    do it; effort from an outside system or in a closed sprint cannot be changed. Changes it at once. Returns the record."""
    require(db, ws_id, actor, "delivery_work", "change effort")
    ws = _ws(db, ws_id)
    _on(db, c, ws)
    w = work.change_worklog(db, ws.id, actor, _worklog(db, ws, worklog_id), body, "delivery_configure" in can(db, ws_id, actor))
    db.commit()
    return work.worklog_view(w)


@project.delete("/worklogs/{worklog_id}")
def delete_worklog(ws_id: str, worklog_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Deletes an effort record, with the same rules as changing it (own record or delivery_configure; not imported, not in a closed
    sprint). Changes it at once and audits it. Returns ok."""
    require(db, ws_id, actor, "delivery_work", "delete effort")
    ws = _ws(db, ws_id)
    _on(db, c, ws)
    work.delete_worklog(db, ws.id, actor, _worklog(db, ws, worklog_id), "delivery_configure" in can(db, ws_id, actor))
    db.commit()
    return {"ok": True}


@project.post("/items/{item_id}/variance", status_code=201)
def add_variance(ws_id: str, item_id: str, body: estimates.VarianceIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                 actor: str = Depends(get_actor)):
    """Records why a work item took more or less effort than estimated. Body: category (one of the setting estimation.variance_reasons),
    hours and note. Changes it at once. Returns the variance reason."""
    require(db, ws_id, actor, "delivery_work", "explain a variance")
    ws = _ws(db, ws_id)
    _on(db, c, ws)
    v = estimates.add_variance(db, work.item(db, ws.id, item_id), actor, body)
    db.commit()
    return estimates.variance_view(v)


@project.delete("/variance/{variance_id}")
def delete_variance(ws_id: str, variance_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Removes a variance reason. Only the person who gave it, or someone with delivery_configure, may remove it. Changes it at once and
    audits it. Returns ok."""
    require(db, ws_id, actor, "delivery_work", "remove a variance reason")
    ws = _ws(db, ws_id)
    _on(db, c, ws)
    v = db.get(DiVarianceReason, variance_id)
    if v is None or v.project_id != ws.id:
        raise HTTPException(404, "Variance reason not found.")
    if v.created_by != actor and not "delivery_configure" in can(db, ws_id, actor):
        raise HTTPException(403, "Only the person who gave the reason can remove it.")
    audit(db, "di.variance.removed", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, variance=v.id, category=v.category)
    db.delete(v)
    db.commit()
    return {"ok": True}


@project.post("/items/{item_id}/worklogs", status_code=201)
def add_worklog(ws_id: str, item_id: str, body: work.WorklogIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                actor: str = Depends(get_actor)):
    """Records effort on a work item. Body: hours (more than 0, at most 24), on_date (not in the future), category (one of the setting
    estimation.effort_categories), person and note. Changes it at once. Returns the effort record with the item key."""
    require(db, ws_id, actor, "delivery_work", "record effort")
    ws = _ws(db, ws_id)
    _on(db, c, ws)
    i = work.item(db, ws.id, item_id)
    w = work.add_worklog(db, ws.tenant_id, ws.id, actor, i, body)
    db.commit()
    return work.worklog_view(w, i.key)


@project.post("/items/{item_id}/dependencies", status_code=201)
def add_dependency(ws_id: str, item_id: str, body: work.DependencyIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                   actor: str = Depends(get_actor)):
    """Links this work item to another. Body: to_item_id, kind (blocks, depends_on or relates) and note. Changes it at once. Returns the id
    of the dependency."""
    require(db, ws_id, actor, "delivery_work", "record dependencies")
    ws = _ws(db, ws_id)
    _on(db, c, ws)
    d = work.add_dependency(db, ws.tenant_id, ws.id, actor, work.item(db, ws.id, item_id), body)
    db.commit()
    return {"id": d.id}


@project.delete("/dependencies/{dependency_id}")
def drop_dependency(ws_id: str, dependency_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Removes a dependency between two work items. Changes it at once and audits it. Returns ok."""
    require(db, ws_id, actor, "delivery_work", "remove dependencies")
    ws = _ws(db, ws_id)
    _on(db, c, ws)
    d = db.get(DiDependency, dependency_id)
    if d is None or d.project_id != ws.id:
        raise HTTPException(404, "Dependency not found.")
    db.delete(d)
    audit(db, "di.dependency.removed", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, dependency=dependency_id)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ spreadsheets: sources, uploads, preview, apply through the register

@project.get("/imports")
def import_overview(ws_id: str, db: Session = Depends(get_db)):
    """Import screen data: the project's spreadsheet sources with their column mappings, the last 50 uploads (runs), the fields a column can
    be mapped to, and the policies for rows missing from a new file (keep, mark_missing, archive). Read only."""
    ws = _ws(db, ws_id)
    srcs = list(db.scalars(select(DiSource).where(DiSource.project_id == ws.id).order_by(DiSource.name)))
    names = {s.id: s for s in srcs}
    runs = db.scalars(select(DiSyncRun).where(DiSyncRun.project_id == ws.id).order_by(DiSyncRun.created_at.desc()).limit(50))
    return {"sources": [imports.source_view(s) for s in srcs], "runs": [imports.run_view(r, names.get(r.source_id)) for r in runs],
            "fields": [{"key": f, "title": t, "type": k} for f, t, k, _ in imports.FIELDS], "missing_policies": list(imports.MISSING)}


@project.post("/imports/uploads", status_code=201)
def import_upload(ws_id: str, body: imports.UploadIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Uploads a spreadsheet (xlsx, xlsm, csv). Body: file_name, content_base64, sheet, and source_id or source_name (a new source gets a
    suggested mapping). Rows are only staged; nothing in the plan changes. When Title is mapped it is previewed at once. Returns the run
    with its staged rows, and the source."""
    require(db, ws_id, actor, "delivery_import", "upload spreadsheets")
    ws = _ws(db, ws_id)
    _on(db, c, ws, "spreadsheets")
    run = imports.upload(db, ws.tenant_id, ws.id, actor, body)
    s = db.get(DiSource, run.source_id)
    if s.mapping.get("title"):
        imports.preview(db, run, s)
    db.commit()
    return {"run": imports.run_view(run, s, _rows(db, run)), "source": imports.source_view(s)}


def _rows(db: Session, run: DiSyncRun) -> list[DiStagedRecord]:
    return list(db.scalars(select(DiStagedRecord).where(DiStagedRecord.run_id == run.id).order_by(DiStagedRecord.row == 0, DiStagedRecord.row)))


def _run(db: Session, ws: Workspace, run_id: str) -> DiSyncRun:
    r = db.get(DiSyncRun, run_id)
    if r is None or r.project_id != ws.id:
        raise HTTPException(404, "Upload not found.")
    return r


@project.get("/imports/runs/{run_id}")
def import_run(ws_id: str, run_id: str, db: Session = Depends(get_db)):
    """One upload (run) with its staged rows, each with its outcome (new, changed, unchanged, missing, error, duplicate) and differences.
    Read only."""
    ws = _ws(db, ws_id)
    r = _run(db, ws, run_id)
    return {"run": imports.run_view(r, db.get(DiSource, r.source_id), _rows(db, r))}


@project.post("/imports/runs/{run_id}/preview")
def import_preview(ws_id: str, run_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Compares the staged rows of an upload with the work items using the source's current mapping, and marks each row new, changed,
    unchanged, missing, error or duplicate. Changes no work item. Returns the run with its rows and counts."""
    require(db, ws_id, actor, "delivery_import", "preview uploads")
    ws = _ws(db, ws_id)
    _on(db, c, ws, "spreadsheets")
    r = _run(db, ws, run_id)
    s = db.get(DiSource, r.source_id)
    imports.preview(db, r, s)
    db.commit()
    return {"run": imports.run_view(r, s, _rows(db, r))}


@project.post("/imports/runs/{run_id}/propose", status_code=201)
def import_propose(ws_id: str, run_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Proposes applying a previewed upload as the action import.apply in the Decisions register; nothing in the plan changes until a person
    approves it (unless the project's policy for imports is auto). Returns the decision."""
    require(db, ws_id, actor, "delivery_import", "propose applying an upload")
    ws = _ws(db, ws_id)
    _on(db, c, ws, "spreadsheets")
    d = imports.propose(db, _run(db, ws, run_id), actor)
    db.commit()
    return governance.view(d)


@project.get("/imports/runs/{run_id}/errors.csv")
def import_errors(ws_id: str, run_id: str, db: Session = Depends(get_db)):
    """Downloads the rows of an upload that have errors as a CSV file, with the reason for each, so they can be fixed in the spreadsheet.
    Read only."""
    ws = _ws(db, ws_id)
    r = _run(db, ws, run_id)
    name = r.file_name.rsplit(".", 1)[0][:80] or "upload"
    return Response(imports.error_report(db, r), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name} - errors.csv"'})


@project.put("/imports/sources/{source_id}")
def import_save_source(ws_id: str, source_id: str, body: imports.SourceIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                       actor: str = Depends(get_actor)):
    """Saves a spreadsheet source: name, mapping (field to column), key_column (the column that identifies a row), defaults, missing_policy
    (keep, mark_missing or archive) and active. Changes it at once; preview the upload again to use it. Returns the source."""
    require(db, ws_id, actor, "delivery_import", "change a source's mapping")
    ws = _ws(db, ws_id)
    _on(db, c, ws, "spreadsheets")
    s = imports.save_source(db, ws.tenant_id, ws.id, actor, body, imports.source(db, ws.id, source_id))
    db.commit()
    return imports.source_view(s)


@project.delete("/imports/sources/{source_id}")
def import_delete_source(ws_id: str, source_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Deletes a spreadsheet source and its uploads. Work items it brought stay, with their provenance. Refused while an upload of it waits
    for a decision. Returns ok."""
    require(db, ws_id, actor, "delivery_import", "delete a source")
    ws = _ws(db, ws_id)
    _on(db, c, ws, "spreadsheets")
    imports.delete_source(db, imports.source(db, ws.id, source_id), actor)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ decisions

class ProposalIn(BaseModel):
    action: str
    title: str = Field(min_length=3, max_length=300)
    summary: str = Field(default="", max_length=10_000)
    payload: dict = Field(default_factory=dict)
    options: list = Field(default_factory=list, max_length=20)
    evidence: list[dict] = Field(default_factory=list, max_length=200)
    impact: dict = Field(default_factory=dict)


@project.get("/actions")
def actions(ws_id: str, db: Session = Depends(get_db)):
    """Lists every action that can be proposed in the Decisions register: key, title, module, permission needed to decide it, risk, whether
    it always needs approval or may run automatically, whether it is advice only, and its mode here (manual, approval or auto). Read
    only."""
    ws = _ws(db, ws_id)
    return {"actions": [{"key": a.key, "title": a.title, "module": a.module, "permission": a.permission, "risk": a.risk, "always_approval": a.always_approval,
                         "allow_auto": a.allow_auto, "advice_only": a.execute is None, "mode": governance.mode_of(db, ws.tenant_id, ws.id, a)}
                        for a in governance.ACTIONS.values()]}


@project.get("/decisions")
def decisions(ws_id: str, status: str | None = None, action: str | None = None, limit: int = Query(default=200, ge=1, le=2000), db: Session = Depends(get_db)):
    """Lists the Decisions register of the project, newest first. Query: status (open, all, or one status such as proposed, approved,
    rejected, executed), action (an action key) and limit. Returns the decisions and a summary of counts. Read only."""
    ws = _ws(db, ws_id)
    sel = select(DiDecision).where(DiDecision.project_id == ws.id)
    if status == "open":
        sel = sel.where(DiDecision.status.in_(governance.OPEN))
    elif status and status != "all":
        sel = sel.where(DiDecision.status == status)
    if action:
        sel = sel.where(DiDecision.action == action)
    return {"decisions": [governance.view(d) for d in db.scalars(sel.order_by(DiDecision.number.desc()).limit(limit))],
            "summary": governance.summary(db, ws.id)}


def _scope_impact(db: Session, ws: Workspace, payload: dict) -> dict:
    """Hours a scope change adds to and takes from the period, and its load after the change."""
    plan = hierarchy.plan(db, ws.tenant_id, ws.id)
    nodes = {n["id"]: n for n in hierarchy.walk(plan)}
    h = lambda ids: round(sum((nodes[i]["remaining_h"] if nodes[i]["remaining_h"] is not None else nodes[i]["estimate_h"]) or 0 for i in ids if i in nodes), 1)  # noqa: E731
    p = db.get(DiPeriod, payload["period_id"])
    field = {"quarter": "quarter_id", "release": "release_id"}.get(p.kind, "period_id")
    now = sum(r["estimate_h"] or 0 for r in hierarchy.rows_of(plan, field, p.id))
    added, removed = h(payload.get("add", [])), h(payload.get("remove", []))
    after = round(now + added - removed, 1)
    unest = [nodes[i]["key"] for i in payload.get("add", []) if i in nodes and nodes[i]["estimate_h"] is None]
    return {"period": p.name, "added_h": added, "removed_h": removed, "committed_before_h": round(now, 1), "committed_after_h": after,
            "capacity_h": p.capacity_hours, "load_after": round(after / p.capacity_hours, 2) if p.capacity_hours else None,
            "unestimated_added": unest, "formula": "committed after = committed now + remaining of added − remaining of removed"}


@project.post("/decisions", status_code=201)
def propose(ws_id: str, body: ProposalIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Proposes a change in the Decisions register. Body: action (a key from GET actions), title, summary, payload (what the action needs;
    for work.scope_change: period_id, add, remove, move_removed_to), options, evidence and impact. By the project's policy it becomes a
    recommendation, waits for approval, or (only for actions that allow it) is carried out at once. Returns the decision."""
    require(db, ws_id, actor, "delivery_work", "propose a change")
    ws = _ws(db, ws_id)
    a = governance.ACTIONS.get(body.action)
    if a is None or body.action == "workflow.continue":
        raise HTTPException(404, f"There is no action called {body.action} that a person can propose.")
    _on(db, c, ws, a.module)
    payload = body.payload
    if a.key == "work.scope_change":
        payload = work.scope_change_payload(db, ws.id, work.ScopeChange.model_validate(payload))
    elif a.key == "period.close":
        pc = work.PeriodClose.model_validate(payload)
        if work.period(db, ws.id, pc.period_id).status == "closed":
            raise HTTPException(409, "That period is closed already.")
        work.period(db, ws.id, pc.open_items_to)
    impact = body.impact
    if a.key == "work.scope_change":
        impact = {**(impact or {}), **_scope_impact(db, ws, payload)}
    d = governance.propose(db, ws.tenant_id, ws.id, a.key, payload, actor=actor, title=body.title, summary=body.summary, options=body.options,
                           evidence=body.evidence, impact=impact, period_id=payload.get("period_id") if isinstance(payload, dict) else None)
    db.commit()
    return governance.view(d)


@project.get("/decisions/{decision_id}")
def decision(ws_id: str, decision_id: str, db: Session = Depends(get_db)):
    """One decision from the register with its full history of events (proposed, approved, modified, rejected, executed, outcome). Read
    only."""
    ws = _ws(db, ws_id)
    d = governance.get(db, ws.id, decision_id)
    events = list(db.scalars(select(DiDecisionEvent).where(DiDecisionEvent.decision_id == d.id).order_by(DiDecisionEvent.at)))
    return governance.view(d, events)


class DecideIn(BaseModel):
    verdict: Literal["approve", "modify", "reject", "defer", "apply", "dismiss"]
    reason: str = Field(default="", max_length=4000)
    payload: dict | None = None


@project.post("/decisions/{decision_id}/decide")
async def decide(ws_id: str, decision_id: str, body: DecideIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                 actor: str = Depends(get_actor)):
    """Decides an open decision. Body: verdict (approve, modify, reject or defer for a proposal; apply or dismiss for a recommendation),
    reason (needed to reject or dismiss) and, for modify, the changed payload. Approving carries the change out at once and may continue
    a waiting workflow; the proposer may not approve their own unless a setting allows it. Returns the decision."""
    ws = _ws(db, ws_id)
    d = governance.get(db, ws.id, decision_id)
    a = governance.ACTIONS.get(d.action)
    if a is None:
        raise HTTPException(409, "This kind of action is no longer known, so it cannot be decided.")
    require(db, ws_id, actor, a.permission, f"decide about {a.title.lower()}")
    if body.verdict in ("approve", "modify", "apply"):
        _on(db, c, ws, a.module)
    if body.verdict == "modify" and d.action == "work.scope_change" and body.payload is not None:
        body.payload = work.scope_change_payload(db, ws.id, work.ScopeChange.model_validate(body.payload))
    governance.decide(db, d, actor, body.verdict, reason=body.reason, payload=body.payload)
    imports.after_decision(db, d)
    run = workflows.after_decision(db, d)
    db.commit()
    if run is not None:
        await workflows.advance(db, c.settings, run)
    if d.action == "report.publish" and d.status in ("executed", "auto_executed"):
        from app import tenancy
        from app.delivery import reports
        from app.delivery.models import DiReport
        r = db.get(DiReport, (d.approved_payload or d.payload).get("report_id"))
        if r is not None:
            await reports.publish_queued(db, tenancy.container_of_project(c, ws), r)
            db.commit()
    if d.action == "sync.write_back" and d.status in ("executed", "auto_executed"):
        from app import tenancy
        from app.delivery import writeback
        await writeback.send_queued(db, tenancy.container_of_project(c, ws), ws.tenant_id, ws.id, d.id)
        db.commit()
    if d.action == "incident.defect" and d.status in ("executed", "auto_executed"):
        from app import tenancy
        from app.delivery.intel import prod_defects
        await prod_defects.send_after_decision(db, tenancy.container_of_project(c, ws), ws.tenant_id, ws.id, d.id)
        db.commit()
    return governance.view(d)


class WithdrawIn(BaseModel):
    reason: str = Field(default="", max_length=4000)


@project.post("/decisions/{decision_id}/withdraw")
def withdraw(ws_id: str, decision_id: str, body: WithdrawIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Withdraws an open proposal. Only the person who proposed it may withdraw it. Body: reason. Nothing is changed in the plan; a waiting
    import or workflow is released. Returns the decision."""
    require(db, ws_id, actor, "delivery_work", "withdraw a proposal")
    ws = _ws(db, ws_id)
    d = governance.get(db, ws.id, decision_id)
    governance.withdraw(db, d, actor, body.reason)
    imports.after_decision(db, d)
    workflows.after_decision(db, d)
    db.commit()
    return governance.view(d)


class OutcomeIn(BaseModel):
    rating: Literal["better", "as_expected", "worse", "unknown"]
    note: str = Field(default="", max_length=4000)


@project.post("/decisions/{decision_id}/outcome")
def outcome(ws_id: str, decision_id: str, body: OutcomeIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Records how a decision turned out, later. Body: rating (better, as_expected, worse or unknown) and note. Used to compare
    recommendations with what happened; nothing is trained on it. Returns the decision."""
    require(db, ws_id, actor, "delivery_work", "record how a decision turned out")
    ws = _ws(db, ws_id)
    d = governance.get(db, ws.id, decision_id)
    governance.record_outcome(db, d, actor, body.rating, body.note)
    db.commit()
    return governance.view(d)


# ------------------------------------------------------------------ agents and workflows

@project.get("/agents")
def agents(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists the agents of Delivery Intelligence (Agents screen): key, title, what it does, its module, whether it can run in this project
    and why not, and the JSON schema of its parameters. Read only."""
    ws = _ws(db, ws_id)
    out = []
    for a in AGENTS.values():
        s = modules.state(db, c.settings, ws.tenant_id, ws.id, a.module)
        out.append({"key": a.key, "title": a.title, "description": a.description, "module": a.module, "on": s.on, "reason": s.reason,
                    "params": a.Params.model_json_schema()})
    return {"agents": out}


class AgentRunIn(BaseModel):
    params: dict = Field(default_factory=dict)


@project.post("/agents/{agent_key}/runs", status_code=201)
async def run_agent(ws_id: str, agent_key: str, body: AgentRunIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                    actor: str = Depends(get_actor)):
    """Runs one agent now (agent_key in the path). Body: params, as described by the agent's schema (for example period_id). The run and its
    output are stored; any change the agent suggests is only proposed in Decisions under the agent's name. Answers 409 when its module is
    off. Returns the run with its output."""
    require(db, ws_id, actor, "delivery_work", "run an analysis")
    ws = _ws(db, ws_id)
    if (pid := body.params.get("period_id")) is not None:
        work.period(db, ws.id, pid)
    run = await orchestrator.run_now(db, c.settings, ws.tenant_id, ws.id, agent_key, body.params, actor)
    if run.status == "skipped":
        raise HTTPException(409, run.error)
    return orchestrator.view(run)


@project.get("/agent-runs")
def agent_runs(ws_id: str, agent: str | None = None, limit: int = Query(default=50, ge=1, le=500), db: Session = Depends(get_db)):
    """Lists recent agent runs of the project, newest first. Query: agent (a key) and limit. Each run has status, trigger, who asked, times
    and a short summary of the output. Read only."""
    ws = _ws(db, ws_id)
    sel = select(DiAgentRun).where(DiAgentRun.project_id == ws.id)
    if agent:
        sel = sel.where(DiAgentRun.agent == agent)
    return {"runs": [orchestrator.view(r, full=False) for r in db.scalars(sel.order_by(DiAgentRun.created_at.desc()).limit(limit))]}


@project.get("/agent-runs/{run_id_}")
def agent_run(ws_id: str, run_id_: str, db: Session = Depends(get_db)):
    """One agent run with its input, full output, error and times. Read only."""
    r = db.get(DiAgentRun, run_id_)
    if r is None or r.project_id != _ws(db, ws_id).id:
        raise HTTPException(404, "Run not found.")
    return orchestrator.view(r)


@project.get("/workflows")
def project_workflows(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Workflows screen data: the workflow templates available to the project (with the reason one is blocked, if it is) and the last 50
    workflow runs. Read only."""
    ws = _ws(db, ws_id)
    ts = workflows.templates(db, ws.tenant_id)
    db.commit()
    runs = db.scalars(select(DiWorkflowRun).where(DiWorkflowRun.project_id == ws.id).order_by(DiWorkflowRun.started_at.desc()).limit(50))
    return {"templates": [{**workflows.template_view(t), "blocked": workflows.why_not(db, c.settings, ws.tenant_id, ws.id, t)} for t in ts],
            "runs": [workflows.view(r) for r in runs]}


class StartIn(BaseModel):
    workflow: str
    period_id: str | None = None          # for a workflow that is run for a sprint, quarter or release


@project.post("/workflows/runs", status_code=201)
async def start_workflow(ws_id: str, body: StartIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Starts a workflow. Body: workflow (template key) and period_id for a workflow run for a sprint, quarter or release. The run goes
    through its steps until it waits for a decision in the register or ends; a refusal is recorded. Returns the run."""
    require(db, ws_id, actor, "delivery_work", "start a workflow")
    ws = _ws(db, ws_id)
    try:
        run = workflows.start(db, c.settings, ws.tenant_id, ws.id, body.workflow, actor, period_id=body.period_id)
    except HTTPException:
        db.commit()        # keep the record of the refusal
        raise
    db.commit()
    run = await workflows.advance(db, c.settings, run)
    return workflows.view(run)


@project.post("/workflows/runs/{wf_run_id}/cancel")
def cancel_workflow(ws_id: str, wf_run_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Cancels a running or waiting workflow run; a decision it waits for is withdrawn. Changes it at once and audits it. Returns the run."""
    require(db, ws_id, actor, "delivery_work", "cancel a workflow")
    r = db.get(DiWorkflowRun, wf_run_id)
    if r is None or r.project_id != _ws(db, ws_id).id:
        raise HTTPException(404, "Workflow run not found.")
    workflows.cancel(db, r, actor)
    db.commit()
    return workflows.view(r)


# ============================================================================ the organisation

@organisation.get("")
def org_overview(db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), c: Container = Depends(get_container)):
    """Overview for the organisation: its business units, its entitlement (plan and modules) and the state of every module. Read only."""
    units = db.scalars(select(DiBusinessUnit).where(DiBusinessUnit.tenant_id == tid).order_by(DiBusinessUnit.name))
    return {"business_units": [{"id": b.id, "name": b.name, "parent_id": b.parent_id, "description": b.description} for b in units],
            "entitlement": entitlements.describe(db, tid), "modules": modules.all_states(db, c.settings, tid, None)}


class UnitIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    parent_id: str | None = None
    description: str = Field(default="", max_length=2000)


def _unit(db: Session, tid: str, bu_id: str | None) -> DiBusinessUnit | None:
    if bu_id is None:
        return None
    b = db.get(DiBusinessUnit, bu_id)
    if b is None or b.tenant_id != tid:
        raise HTTPException(404, "Business unit not found.")
    return b


@organisation.post("/units", status_code=201)
def add_unit(body: UnitIn, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Creates a business unit of the organisation. Body: name (unique), parent_id and description. Organisation administrators only;
    changes it at once and audits it. Returns the unit."""
    _unit(db, tid, body.parent_id)
    if db.scalar(select(DiBusinessUnit.id).where(DiBusinessUnit.tenant_id == tid, DiBusinessUnit.name == body.name.strip())):
        raise HTTPException(409, f"There is a business unit called {body.name} already.")
    b = DiBusinessUnit(tenant_id=tid, name=body.name.strip(), parent_id=body.parent_id, description=body.description, created_by=actor)
    db.add(b)
    db.flush()
    audit(db, "di.unit.added", tenant_id=tid, actor=actor, unit=b.id, name=b.name)
    db.commit()
    return {"id": b.id, "name": b.name, "parent_id": b.parent_id, "description": b.description}


@organisation.put("/units/{bu_id}")
def change_unit(bu_id: str, body: UnitIn, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Renames or moves a business unit. Body: name, parent_id (not itself or a unit inside it) and description. Organisation administrators
    only; changes it at once. Returns the unit."""
    b = _unit(db, tid, bu_id)
    _unit(db, tid, body.parent_id)
    if body.parent_id and b.id in config.bu_chain(db, tid, body.parent_id):
        raise HTTPException(422, "A business unit cannot sit inside itself.")
    b.name, b.parent_id, b.description = body.name.strip(), body.parent_id, body.description
    audit(db, "di.unit.changed", tenant_id=tid, actor=actor, unit=b.id, name=b.name)
    db.commit()
    return {"id": b.id, "name": b.name, "parent_id": b.parent_id, "description": b.description}


@organisation.delete("/units/{bu_id}")
def delete_unit(bu_id: str, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Deletes a business unit that holds no other units and no projects, with its own settings. Organisation administrators only; changes
    it at once and audits it. Returns ok."""
    b = _unit(db, tid, bu_id)
    if db.scalar(select(DiBusinessUnit.id).where(DiBusinessUnit.parent_id == b.id)):
        raise HTTPException(409, f"{b.name} contains other units. Move or delete them first.")
    if n := db.scalar(select(func.count()).select_from(DiProjectProfile).where(DiProjectProfile.business_unit_id == b.id)):
        raise HTTPException(409, f"{n} project(s) belong to {b.name}. Move them to another unit first.")
    db.execute(DiConfig.__table__.delete().where(DiConfig.scope_type == "business_unit", DiConfig.scope_id == b.id))
    audit(db, "di.unit.deleted", tenant_id=tid, actor=actor, unit=b.id, name=b.name)
    db.delete(b)
    db.commit()
    return {"ok": True}


@organisation.get("/config")
def org_config(level: str = "tenant", scope_id: str | None = None, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id)):
    """Delivery settings of the organisation (level tenant) or of one business unit (level business_unit with scope_id). Returns every key
    that can be set there with its value and where it comes from. Read only."""
    if level not in ("tenant", "business_unit"):
        raise HTTPException(422, "Choose tenant or business_unit.")
    sid = tid if level == "tenant" else _unit(db, tid, scope_id).id
    return {"level": level, "scope_id": sid, "settings": config.describe(db, tid, level, sid)}


@organisation.put("/config/{key}")
def set_org_config(key: str, body: ConfigIn, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Sets one delivery setting for the organisation or a business unit. Body: value (null removes it), locked, level (tenant or
    business_unit) and scope_id. Organisation administrators only; changes it at once and audits it. Returns the settings."""
    level = body.level if body.level in ("tenant", "business_unit") else None
    if level is None:
        raise HTTPException(422, "Choose tenant or business_unit.")
    sid = tid if level == "tenant" else _unit(db, tid, body.scope_id).id
    before, after = config.set_value(db, actor, tid, level, sid, key, body.value, body.locked)
    audit(db, "di.config.changed", tenant_id=tid, actor=actor, key=key, level=level, scope=sid, before=before, after=after, locked=body.locked)
    db.commit()
    return {"settings": config.describe(db, tid, level, sid)}


class TemplateIn(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=4000)
    module: str = "delivery"
    steps: list
    active: bool = True


@organisation.put("/workflows/{key}")
def save_workflow(key: str, body: TemplateIn, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Creates or replaces one of the organisation's own workflow templates (key in the path: letters, digits and _). Body: title,
    description, module, steps and active. Each save is a new version. Organisation administrators only. Returns the template."""
    if not key.replace("_", "").isalnum() or len(key) > 60:
        raise HTTPException(422, "A key has letters, digits and _ only.")
    t = workflows.save_template(db, tid, actor, key, body.title, body.description, body.module, body.steps, body.active)
    db.commit()
    return workflows.template_view(t)


@organisation.delete("/workflows/{key}")
def delete_workflow(key: str, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Deletes one of the organisation's own workflow templates; a standard one is switched off with the setting workflows.disabled instead.
    Refused while a run of it is going. Organisation administrators only. Returns ok."""
    t = db.scalar(select(DiWorkflowTemplate).where(DiWorkflowTemplate.tenant_id == tid, DiWorkflowTemplate.key == key))
    if t is None:
        raise HTTPException(404, "Only the organisation's own workflows can be deleted; switch a standard one off instead (setting workflows.disabled).")
    if db.scalar(select(DiWorkflowRun.id).where(DiWorkflowRun.tenant_id == tid, DiWorkflowRun.template_key == key, DiWorkflowRun.status.in_(("running", "waiting")))):
        raise HTTPException(409, "A run of this workflow is still going. Cancel it first.")
    audit(db, "di.workflow.deleted", tenant_id=tid, actor=actor, workflow=key, version=t.version)
    db.delete(t)
    db.commit()
    return {"ok": True}


@organisation.get("/workflows")
def org_workflows(db: Session = Depends(get_db), tid: str = Depends(get_tenant_id)):
    """Lists the workflow templates of the organisation, standard and its own, with their steps and versions. Read only."""
    ts = workflows.templates(db, tid)
    db.commit()
    return {"templates": [workflows.template_view(t) for t in ts]}


# ============================================================================ the platform

@platform.get("")
def platform_overview(request: Request, db: Session = Depends(get_db), actor: str = Depends(platform_admin)):
    """Platform administration: the plans, every organisation with its entitlement, the modules with their status, and the platform-level
    delivery settings. Platform administrators only."""
    entitlements.ensure_starter_plans(db)
    db.commit()
    tenants = db.scalars(select(Tenant).order_by(Tenant.name))
    return {"plans": entitlements.plans(db), "organisations": [{"id": t.id, "name": t.name, **entitlements.describe(db, t.id)} for t in tenants],
            "modules": [{"key": m.key, "title": m.title, "status": m.status, "phase": m.phase} for m in modules.MODULES],
            "settings": config.describe(db, "", "platform", config.PLATFORM_ID)}


class PlanIn(BaseModel):
    title: str = Field(min_length=2, max_length=80)
    modules: list[str]
    limits: dict = Field(default_factory=dict)


@platform.put("/plans/{plan_key}")
def save_plan(plan_key: str, body: PlanIn, db: Session = Depends(get_db), actor: str = Depends(platform_admin)):
    """Creates or changes a plan (plan_key in the path). Body: title, modules (keys of modules it includes) and limits. Platform
    administrators only; changes it at once and audits it. Returns all plans."""
    if not plan_key.replace("_", "").replace("-", "").isalnum() or len(plan_key) > 40:
        raise HTTPException(422, "A plan key has letters, digits, - and _ only.")
    p = entitlements.save_plan(db, plan_key, body.title, body.modules, body.limits)
    audit(db, "di.plan.saved", actor=actor, plan=plan_key, modules=p.modules)
    db.commit()
    return {"plans": entitlements.plans(db)}


class EntitlementIn(BaseModel):
    plan: str | None = None
    extra_modules: list[str] = Field(default_factory=list)
    removed_modules: list[str] = Field(default_factory=list)
    valid_until: date | None = None
    unrestricted: bool = False


@platform.put("/entitlements/{tenant_id}")
def set_entitlement(tenant_id: str, body: EntitlementIn, db: Session = Depends(get_db), actor: str = Depends(platform_admin)):
    """Sets what an organisation may use. Body: plan, extra_modules, removed_modules, valid_until and unrestricted. Platform administrators
    only; changes it at once and audits it. Returns the organisation's entitlement."""
    if db.get(Tenant, tenant_id) is None:
        raise HTTPException(404, "Organisation not found.")
    entitlements.set_entitlement(db, actor, tenant_id, body.plan, body.extra_modules, body.removed_modules, body.valid_until, body.unrestricted)
    audit(db, "di.entitlement.set", tenant_id=tenant_id, actor=actor, **body.model_dump(mode="json"))
    db.commit()
    return entitlements.describe(db, tenant_id)


@platform.put("/config/{key}")
def set_platform_config(key: str, body: ConfigIn, db: Session = Depends(get_db), actor: str = Depends(platform_admin)):
    """Sets one delivery setting at platform level, the default for every organisation. Body: value (null removes it) and locked
    (organisations may not override it). Platform administrators only; audited. Returns the platform settings."""
    before, after = config.set_value(db, actor, None, "platform", config.PLATFORM_ID, key, body.value, body.locked)
    audit(db, "di.config.changed", actor=actor, key=key, level="platform", before=before, after=after, locked=body.locked)
    db.commit()
    return {"settings": config.describe(db, "", "platform", config.PLATFORM_ID)}


from app.delivery import api_more  # noqa: E402,F401  (routes of phases 3 to 6 on the same routers)
from app.delivery import api_insights  # noqa: E402,F401  (phase 7: the reusable insights)
from app.delivery import insights as _insights  # noqa: E402
_insights.load()   # the insights of phase 7 register their agents, capabilities and routes
