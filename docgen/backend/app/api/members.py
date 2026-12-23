from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.models import Account, TenantMember, Workspace, WorkspaceMember
from app.pipeline import engine
from app.roles import ADMIN, ensure_members, require, roles_in, roles_of
from app.roles import can as may
from app.tenancy import membership

router = APIRouter(prefix="/api/workspaces/{workspace_id}/members", tags=["members"])


class MemberIn(BaseModel):
    user: str = Field(min_length=2, max_length=120, pattern=r"^[A-Za-z0-9._@-]+$")
    display_name: str = Field(min_length=1, max_length=120)
    roles: list[str] = Field(min_length=1, max_length=50)


def in_order(db: Session, ws: Workspace, roles: list[str]) -> list[str]:
    have = roles_in(db, ws)
    if bad := set(roles) - set(have):
        raise HTTPException(422, f"There is no role '{sorted(bad)[0]}' in {ws.name}.")
    return [r for r in have if r in roles]


def may_give(db: Session, ws: Workspace, actor: str, roles: list[str]) -> None:
    """Somebody who adds people gives and takes only what they may do themselves. Else they could make themselves administrator."""
    if ADMIN in roles_of(db, ws.id, actor):
        return
    have, mine = roles_in(db, ws), may(db, ws.id, actor)
    if over := [have[r].title for r in roles if r in have and (r == ADMIN or not have[r].can <= mine)]:
        raise HTTPException(403, f"The role {over[0]} may do more than you. Only an administrator of the project gives or takes it.")


def _out(m: WorkspaceMember) -> dict:
    return {"user": m.user, "display_name": m.display_name, "roles": m.roles}


@router.get("")
def list_members(workspace_id: str, db: Session = Depends(get_db)):
    """Lists the members of a project with their roles. Also returns the `roles` the project has and `everywhere`: people of the organisation who
    have roles in every project, or are its administrators.
    """
    ws = db.get(Workspace, workspace_id)
    if ws is None:
        raise HTTPException(404, "Project not found.")
    ensure_members(db, ws)
    db.commit()
    rows = db.scalars(select(WorkspaceMember).where(WorkspaceMember.workspace_id == workspace_id)
                      .order_by(WorkspaceMember.created_at)).all()
    above = db.execute(select(Account, TenantMember).join(TenantMember, TenantMember.user == Account.user)
                       .where(TenantMember.tenant_id == ws.tenant_id, Account.active.is_(True)).order_by(Account.user)).all()
    have = roles_in(db, ws)
    return {"roles": [{"key": r.key, "title": r.title} for r in have.values()], "members": [{**_out(m), "roles": [r for r in have if r in m.roles]} for m in rows],
            "everywhere": [{"user": a.user, "display_name": a.display_name, "is_admin": m.is_admin, "roles": [r for r in have if r in (m.roles or [])]} for a, m in above if m.is_admin or m.roles]}


@router.put("")
def upsert_member(workspace_id: str, body: MemberIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Adds a person to the project or changes their roles (needs the people permission). Body: `user`, `display_name` and `roles` (role keys). With
    password sign-in the account must already exist in the organisation. You can only give roles you have yourself; the project always keeps an
    administrator. Returns the member.
    """
    ws = db.get(Workspace, workspace_id)
    if ws is None:
        raise HTTPException(404, "Project not found.")
    require(db, workspace_id, actor, "people", "manage members")
    body.roles = in_order(db, ws, body.roles)
    if c.settings.auth_mode == "password":
        body.user = body.user.lower()
        a = db.get(Account, body.user)
        if a is None or membership(db, db.get(Workspace, workspace_id).tenant_id, body.user) is None:      # the same words, whether or not they exist elsewhere
            raise HTTPException(422, f"There is no account '{body.user}' in your organisation. An administrator of the organisation creates it first.")
        body.display_name = a.display_name
    m = db.scalar(select(WorkspaceMember).where(WorkspaceMember.workspace_id == workspace_id,
                                                WorkspaceMember.user == body.user))
    may_give(db, ws, actor, [*body.roles, *(m.roles if m else [])])
    if m is None:
        m = WorkspaceMember(workspace_id=workspace_id, user=body.user)
        db.add(m)
    m.display_name, m.roles = body.display_name, body.roles
    keep_admin(db, workspace_id)
    engine.audit(db, "member.saved", workspace_id=workspace_id, actor=actor, user=body.user, roles=body.roles)
    db.commit()
    return _out(m)


def keep_admin(db: Session, ws_id: str) -> None:
    db.flush()
    if not any("admin" in r for r in db.scalars(select(WorkspaceMember.roles).where(WorkspaceMember.workspace_id == ws_id))):
        raise HTTPException(409, "Keep at least one administrator in the project.")


@router.delete("/{user}")
def remove_member(workspace_id: str, user: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Take somebody out of the project. What they approved stays recorded under their name."""
    ws = db.get(Workspace, workspace_id)
    if ws is None:
        raise HTTPException(404, "Project not found.")
    require(db, workspace_id, actor, "people", "manage members")
    m = db.scalar(select(WorkspaceMember).where(WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user == user))
    if m is None:
        raise HTTPException(404, "This person is not in the project.")
    may_give(db, ws, actor, m.roles)
    db.delete(m)
    keep_admin(db, workspace_id)
    engine.audit(db, "member.removed", workspace_id=workspace_id, actor=actor, user=user)
    db.commit()
    return {"removed": user}
