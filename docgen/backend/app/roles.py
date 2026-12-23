"""Roles, and what each may do.

A role is a name with permissions. The five standard roles are below. An organisation can change what they may do and add roles of its own
(Tenant.roles); a project can do both again, for itself only (Workspace.roles). What nobody changed follows the level above.

A person has roles in a project (WorkspaceMember), or in every project of the organisation (TenantMember.roles). Who a person is comes from
app/auth.py. An administrator of an organisation has every right in every project of that organisation, and nothing in others.

Endpoints ask `require` for a PERMISSION, never for a role, so a change made in the app is what the server checks.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Account, PipelineRun, Tenant, TenantMember, Workspace, WorkspaceMember
from app.pipeline.stages import ROLES

ADMIN = "admin"          # has every permission, also ones that come later; nobody can change that, so nobody can be locked out
SEE = "see"              # every other permission needs this one
ROLE_TITLES = {"admin": "Administrator", "documentation_lead": "Documentation lead", "technical_reviewer": "Technical reviewer",
               "product_reviewer": "Product reviewer", "read_only": "Reader",
               "delivery_manager": "Delivery manager", "project_manager": "Project manager", "team_member": "Team member",
               "qa_lead": "QA lead", "release_manager": "Release manager"}
_LEAD, _TECH, _PRODUCT = "documentation_lead", "technical_reviewer", "product_reviewer"
_ALL = (_LEAD, _TECH, _PRODUCT)
# Delivery Intelligence (app/delivery). The roles of the documentation pipeline get none of its rights by themselves.
_DM, _PM, _TM, _QA, _RM = DELIVERY_ROLES = ("delivery_manager", "project_manager", "team_member", "qa_lead", "release_manager")
STANDARD_ROLES = [*ROLES[:-1], *DELIVERY_ROLES, ROLES[-1]]      # the reader stays last
# (key, what it allows, group, standard roles that have it besides the administrator)
PERMISSIONS: list[tuple[str, str, str, tuple[str, ...]]] = [
    (SEE, "See drafts, steps, sources and settings", "Work", (*_ALL, *DELIVERY_ROLES)),
    ("work", "Choose sources and documents, run steps, write and edit documents", "Work", _ALL),
    ("repositories", "Add repositories", "Work", (_LEAD, _TECH)),
    ("tickets", "Create and link tickets for GAP results", "Work", _ALL),
    ("gap_results", "Change and dismiss GAP results", "Work", _ALL),
    ("approve_sources", "Approve the sources (step 7)", "Approve", (_LEAD,)),
    ("approve_requirements", "Approve the requirements (step 10)", "Approve", (_LEAD, _PRODUCT)),
    ("approve_architecture", "Approve the architecture and APIs (step 12)", "Approve", (_LEAD, _TECH)),
    ("approve_documents", "Approve documents (step 15)", "Approve", _ALL),
    ("publish", "Publish to GitHub (step 17), handle later changes of sources (step 19)", "Publish", (_LEAD,)),
    ("site", "Choose the versions of the docs site, update the public site", "Publish", (_LEAD,)),
    ("confluence", "Allow Confluence and write documents to it", "Publish", (_LEAD,)),
    ("settings", "Change settings, models, the master prompt and tickets, archive the project", "Manage", (_LEAD,)),
    ("delete_documents", "Delete documents", "Manage", (_LEAD,)),
    ("people", "Add people to the project and give them roles", "Manage", ()),
    ("delete_project", "Delete the project", "Manage", ()),
    ("delivery_work", "Plan and update work items, periods and effort; propose changes", "Delivery", DELIVERY_ROLES),
    ("delivery_import", "Import spreadsheets and synchronise sources", "Delivery", (_DM, _PM)),
    ("delivery_approve", "Approve delivery decisions: scope changes, closing periods, imports, conflicts", "Delivery", (_DM, _PM)),
    ("estimation_approve", "Approve sizing models and calibration", "Delivery", (_DM,)),
    ("release_approve", "Approve releases to production", "Delivery", (_RM, _DM)),
    ("delivery_configure", "Switch delivery modules on and off, change delivery settings and approval policies", "Delivery", (_DM,)),
    ("people_insights", "See effort and estimation figures per person", "Delivery", (_DM,)),
    ("qa_work", "Write test cases, record test results and quality figures", "Delivery", (_QA, _TM, _DM)),
    ("finance_view", "See rates, cost, budget and margin", "Delivery", (_DM,)),
    ("finance_manage", "Set rates and budgets", "Delivery", (_DM,)),
    ("assistant_configure", "Change the assistant's settings for the project", "Assistant", (_DM,)),
]
KEYS = [p[0] for p in PERMISSIONS]
TEXT = {p[0]: p[1] for p in PERMISSIONS}
GATE = {7: "approve_sources", 10: "approve_requirements", 12: "approve_architecture", 15: "approve_documents", 17: "publish"}
STANDARD = {ADMIN: frozenset(KEYS), "read_only": frozenset(), **{r: frozenset(p[0] for p in PERMISSIONS if r in p[3]) for r in (*_ALL, *DELIVERY_ROLES)}}


@dataclass(frozen=True)
class Role:
    key: str
    title: str
    can: frozenset[str]
    since: str               # standard | organisation | project: where the role comes from
    changed: bool = False    # what it may do was changed at the level that is asked for


def whole(can) -> list[str]:
    """In order, and with what they need."""
    can = set(can) & set(KEYS)
    return [k for k in KEYS if k in can or (can and k == SEE)]


def _apply(roles: dict[str, Role], own: dict | None, level: str) -> dict[str, Role]:
    out = {k: Role(r.key, r.title, r.can, r.since) for k, r in roles.items()}
    for key, x in (own or {}).items():
        can = frozenset(whole(x.get("can") or ()))
        if key in out:
            if key != ADMIN:
                out[key] = Role(key, out[key].title, can, out[key].since, True)
        elif x.get("title"):
            out[key] = Role(key, x["title"], can, level)
    return out


def roles_for(t: Tenant | None, ws: Workspace | None = None) -> dict[str, Role]:
    """The roles of an organisation, or of one of its projects."""
    roles = _apply({k: Role(k, ROLE_TITLES[k], STANDARD[k], "standard") for k in STANDARD_ROLES}, t.roles if t else None, "organisation")
    return _apply(roles, ws.roles, "project") if ws is not None else roles


def roles_in(db: Session, ws: Workspace) -> dict[str, Role]:
    return roles_for(db.get(Tenant, ws.tenant_id), ws)


def ensure_members(db: Session, ws: Workspace) -> None:
    """Workspaces created before roles existed get their creator as admin."""
    if db.scalar(select(WorkspaceMember.id).where(WorkspaceMember.workspace_id == ws.id).limit(1)) is None:
        db.add(WorkspaceMember(workspace_id=ws.id, user=ws.created_by, display_name=ws.created_by,
                               roles=[r for r in ROLES if r != "read_only"]))
        db.flush()


def roles_of(db: Session, workspace_id: str, user: str) -> list[str]:
    """The roles somebody has in a project, with those they have in every project."""
    ws = db.get(Workspace, workspace_id)
    if ws is None:
        return []
    ensure_members(db, ws)
    everywhere: list[str] = []
    if a := db.get(Account, user):       # without sign-in nobody has an account
        belongs = db.get(TenantMember, (ws.tenant_id, user))
        if belongs is None or not a.active:
            return []
        if belongs.is_admin:
            return [r for r in ROLES if r != "read_only"]
        everywhere = belongs.roles or []
    m = db.scalar(select(WorkspaceMember).where(WorkspaceMember.workspace_id == workspace_id,
                                                WorkspaceMember.user == user))
    have = {*everywhere, *(m.roles if m else [])}
    return [k for k in roles_in(db, ws) if k in have]


def can(db: Session, workspace_id: str, user: str) -> frozenset[str]:
    """What somebody may do in a project."""
    mine = roles_of(db, workspace_id, user)
    if not mine:
        return frozenset()
    roles = roles_in(db, db.get(Workspace, workspace_id))
    return frozenset().union(*(roles[r].can for r in mine))


def project_id(db: Session, run_or_ws_id: str) -> str:
    run = db.get(PipelineRun, run_or_ws_id)
    return run.workspace_id if run else run_or_ws_id


def titles(db: Session, workspace_id: str, keys) -> list[str]:
    ws = db.get(Workspace, workspace_id)
    roles = roles_in(db, ws) if ws else {}
    return [roles[k].title if k in roles else k for k in keys]


def require(db: Session, run_or_ws_id: str, user: str, permission: str, action: str) -> list[str]:
    """403 unless one of their roles in the project has the permission. Returns their roles."""
    assert permission in TEXT, permission
    ws_id = project_id(db, run_or_ws_id)
    mine = roles_of(db, ws_id, user)
    if permission not in can(db, ws_id, user):
        ws = db.get(Workspace, ws_id)
        have = ", ".join(titles(db, ws_id, mine)) or "no role in this project"
        need = " or ".join(r.title for r in roles_in(db, ws).values() if permission in r.can) if ws else "a role in the project"
        raise HTTPException(403, f"{user} ({have}) cannot {action}. This needs the role {need}.")
    return mine


# ------------------------------------------------------------------ changing them

def describe(roles: dict[str, Role], used: dict[str, int], level: str) -> dict:
    return {"permissions": [{"key": k, "title": t, "group": g} for k, t, g, _ in PERMISSIONS], "level": level,
            "roles": [{"key": r.key, "title": r.title, "can": whole(r.can), "since": r.since, "changed": r.changed, "locked": r.key == ADMIN, "used": used.get(r.key, 0)} for r in roles.values()]}


def set_role(own: dict | None, roles: dict[str, Role], level: str, key: str | None, title: str | None, can: list[str]) -> tuple[dict, str]:
    """`own` with one role added (key None) or changed. Roles of a level above keep their name: only what they may do changes here."""
    own = dict(own or {})
    if unknown := set(can) - set(KEYS):
        raise HTTPException(422, f"There is no permission called {sorted(unknown)[0]}.")
    if key == ADMIN:
        raise HTTPException(409, "The administrator always has every right, so that nobody can be locked out.")
    if key is not None and key not in roles:
        raise HTTPException(404, "Role not found.")
    mine = key is None or roles[key].since == level
    if mine:
        title = " ".join((title if title is not None else roles[key].title if key else "").split())
        if not 2 <= len(title) <= 60:
            raise HTTPException(422, "Give the role a name of 2 to 60 characters.")
        if any(r.title.lower() == title.lower() for r in roles.values() if r.key != key):
            raise HTTPException(409, f"There is a role called {title} already.")
        if key is None:
            if len(roles) >= 30:
                raise HTTPException(409, "There can be 30 roles at most.")
            key = f"r-{uuid.uuid4().hex[:12]}"
        own[key] = {"title": title, "can": whole(can)}
    else:
        own[key] = {"can": whole(can)}
    return own, key


def people_with(db: Session, tenant_id: str, key: str, ws_id: str | None = None) -> list[str]:
    """Who has a role, in one project or in the whole organisation."""
    q = select(WorkspaceMember).join(Workspace, Workspace.id == WorkspaceMember.workspace_id).where(Workspace.tenant_id == tenant_id)
    found = {m.display_name for m in db.scalars(q.where(Workspace.id == ws_id) if ws_id else q) if key in (m.roles or [])}
    if ws_id is None:
        found |= {a.display_name for a, m in db.execute(select(Account, TenantMember).join(TenantMember, TenantMember.user == Account.user).where(TenantMember.tenant_id == tenant_id)) if key in (m.roles or [])}
    return sorted(found)


def drop_role(db: Session, own: dict | None, roles: dict[str, Role], level: str, key: str, tenant_id: str, ws_id: str | None = None) -> dict:
    """Delete a role of this level, or set one of a level above back to what it was."""
    own = dict(own or {})
    if key not in roles:
        raise HTTPException(404, "Role not found.")
    if roles[key].since == level and (who := people_with(db, tenant_id, key, ws_id)):
        raise HTTPException(409, f"{roles[key].title} is still the role of {', '.join(who[:5])}{' and others' if len(who) > 5 else ''}. Give them another one first.")
    own.pop(key, None)
    return own
