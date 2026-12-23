"""What each role may do: for the organisation, and for one project where that differs (app/roles.py)."""
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_db, get_tenant_id, organisation_admin
from app.api.projects import get_project
from app.models import Tenant, TenantMember, Workspace, WorkspaceMember
from app.pipeline import engine
from app.roles import ADMIN, describe, drop_role, require, roles_for, roles_in, roles_of, set_role, whole

organisation = APIRouter(prefix="/api/organisation/roles", tags=["roles"], dependencies=[Depends(organisation_admin)])
project = APIRouter(prefix="/api/projects/{ws_id}/roles", tags=["roles"])


class RoleIn(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    can: list[str] = Field(max_length=100)


def _people(rows) -> Counter:
    """How many people have each role. Somebody with it in two projects counts once."""
    return Counter(r for _, r in {(m.user, r) for m in rows for r in m.roles or []})


def _of_organisation(db: Session, t: Tenant) -> dict:
    rows = [*db.scalars(select(WorkspaceMember).join(Workspace, Workspace.id == WorkspaceMember.workspace_id).where(Workspace.tenant_id == t.id)),
            *db.scalars(select(TenantMember).where(TenantMember.tenant_id == t.id))]
    differ = [w.name for w in db.scalars(select(Workspace).where(Workspace.tenant_id == t.id).order_by(Workspace.name)) if w.roles]
    return {**describe(roles_for(t), _people(rows), "organisation"), "may_change": True, "projects_that_differ": differ}


def _of_project(db: Session, ws: Workspace, actor: str) -> dict:
    rows = db.scalars(select(WorkspaceMember).where(WorkspaceMember.workspace_id == ws.id))
    return {**describe(roles_in(db, ws), _people(rows), "project"), "may_change": ADMIN in roles_of(db, ws.id, actor), "projects_that_differ": []}


def _changed(own: dict, above: dict) -> dict:
    """A role that may do the same again as on the level above is no difference any more."""
    return {k: x for k, x in own.items() if k not in above or set(x["can"]) != set(whole(above[k].can))}


@organisation.get("")
def organisation_roles(db: Session = Depends(get_db), tid: str = Depends(get_tenant_id)):
    """Lists the roles of the organisation (organisation administrators only): every permission there is, and each role with its key, title,
    permissions (`can`), whether it was changed and how many people have it. Also returns the projects whose roles differ.
    """
    return _of_organisation(db, db.get(Tenant, tid))


def _save_organisation(db: Session, tid: str, actor: str, key: str | None, body: RoleIn) -> dict:
    t = db.get(Tenant, tid)
    own, key = set_role(t.roles, roles_for(t), "organisation", key, body.title, body.can)
    t.roles = _changed(own, roles_for(None))
    r = roles_for(t)[key]
    engine.audit(db, "role.saved", tenant_id=tid, actor=actor, name=r.title, can=whole(r.can))
    db.commit()
    return _of_organisation(db, t)


@organisation.post("", status_code=201)
def add_organisation_role(body: RoleIn, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Adds a role to the organisation (organisation administrators only). Body: `title` and `can` (permission keys). Returns the organisation's
    roles as the list endpoint does.
    """
    return _save_organisation(db, tid, actor, None, body)


@organisation.put("/{role}")
def change_organisation_role(role: str, body: RoleIn, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Changes a role of the organisation (organisation administrators only). `role` is the role key. Body: `title` (only for added roles) and `can`
    (permission keys). The administrator role cannot be changed. Returns the organisation's roles.
    """
    return _save_organisation(db, tid, actor, role, body)


@organisation.delete("/{role}")
def drop_organisation_role(role: str, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Delete a role of the organisation, or set a standard one back."""
    t = db.get(Tenant, tid)
    before = roles_for(t)
    t.roles = drop_role(db, t.roles, before, "organisation", role, tid)
    if before[role].since == "organisation":       # what a project changed about it has no meaning any more
        for w in db.scalars(select(Workspace).where(Workspace.tenant_id == tid)):
            if role in (w.roles or {}):
                w.roles = {k: x for k, x in w.roles.items() if k != role}
    engine.audit(db, "role.removed" if before[role].since == "organisation" else "role.reset", tenant_id=tid, actor=actor, name=before[role].title)
    db.commit()
    return _of_organisation(db, t)


@project.get("")
def project_roles(ws_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Lists the roles of a project (needs the see permission): every permission there is, and each role with its key, title, permissions, whether
    the project changed it and how many people have it.
    """
    ws = get_project(db, ws_id)
    require(db, ws_id, actor, "see", "see the roles of this project")
    return _of_project(db, ws, actor)


def _administrator(db: Session, ws_id: str, actor: str) -> Workspace:
    """Not the permission to add people: whoever changes a role could give themselves every right."""
    ws = get_project(db, ws_id)
    if ADMIN not in roles_of(db, ws_id, actor):
        raise HTTPException(403, "Only an administrator of the project or of the organisation can change what roles may do.")
    return ws


def _save_project(db: Session, ws_id: str, actor: str, key: str | None, body: RoleIn) -> dict:
    ws = _administrator(db, ws_id, actor)
    own, key = set_role(ws.roles, roles_in(db, ws), "project", key, body.title, body.can)
    ws.roles = _changed(own, roles_for(db.get(Tenant, ws.tenant_id)))
    r = roles_in(db, ws)[key]
    engine.audit(db, "role.saved", tenant_id=ws.tenant_id, workspace_id=ws_id, actor=actor, name=r.title, can=whole(r.can))
    db.commit()
    return _of_project(db, ws, actor)


@project.post("", status_code=201)
def add_project_role(ws_id: str, body: RoleIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Adds a role to one project (project administrators only). Body: `title` and `can` (permission keys). Returns the project's roles as the list
    endpoint does.
    """
    return _save_project(db, ws_id, actor, None, body)


@project.put("/{role}")
def change_project_role(ws_id: str, role: str, body: RoleIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Changes what a role may do in one project (project administrators only). `role` is the role key. Body: `title` and `can` (permission keys).
    Returns the project's roles.
    """
    return _save_project(db, ws_id, actor, role, body)


@project.delete("/{role}")
def drop_project_role(ws_id: str, role: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Delete a role of this project, or let one follow the organisation again."""
    ws = _administrator(db, ws_id, actor)
    before = roles_in(db, ws)
    ws.roles = drop_role(db, ws.roles, before, "project", role, ws.tenant_id, ws_id)
    engine.audit(db, "role.removed" if before[role].since == "project" else "role.reset", tenant_id=ws.tenant_id, workspace_id=ws_id, actor=actor, name=before[role].title)
    db.commit()
    return _of_project(db, ws, actor)
