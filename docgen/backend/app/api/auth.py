"""Signing in, accounts, and what every role may do."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import auth
from app.api.deps import get_actor, get_container, get_db, organisation_admin
from app.api.members import in_order, keep_admin
from app.container import Container
from app.models import DEFAULT_TENANT, Account, Tenant, TenantMember, Workspace, WorkspaceMember
from app.pipeline import engine
from app.roles import can, roles_for, roles_of, titles
from app.tenancy import membership, room_for

router = APIRouter(prefix="/api", tags=["people and sign-in"])
NAME = r"^[A-Za-z0-9._@-]+$"


def _org(t: Tenant) -> dict:
    return {"id": t.id, "name": t.name, "active": t.status == "active", "logo": logo_url(t)}


def logo_url(t: Tenant) -> str | None:
    return f"/api/organisations/{t.id}/logo?v={t.logo_mark}" if t.logo_mark else None


@router.get("/organisations/{tenant_id}/logo")
def logo(tenant_id: str, request: Request, db: Session = Depends(get_db)):
    """For the people of the organisation, and the administrators of the platform."""
    local = request.app.state.container.settings.auth_mode == "local"
    t = db.get(Tenant, tenant_id) if local or request.state.platform_admin or membership(db, tenant_id, request.state.user) else None
    if t is None or not t.logo:
        raise HTTPException(404, "There is no logo.")
    return Response(t.logo, media_type="image/png", headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})


@router.get("/auth/me")
def me(request: Request, db: Session = Depends(get_db)):
    """Who is signed in, their organisations, and their roles in every project of the one they look at. `user` null: nobody yet."""
    c = request.app.state.container
    mode, user = c.settings.auth_mode, request.state.user
    a = db.get(Account, user) if user and mode == "password" else None
    if mode == "password" and a is None:
        return {"mode": mode, "user": None, "display_name": None, "is_admin": False, "is_platform_admin": False, "organisation": None, "organisations": [], "roles": {}, "can": {},
                "no_accounts": not db.scalar(select(func.count()).select_from(Account))}
    now = auth.standing(db, request, mode == "local", a)
    projects = db.scalars(select(Workspace.id).where(Workspace.tenant_id == now.tenant.id)).all() if now.tenant and now.tenant.status == "active" else []
    roles = {w: roles_of(db, w, user) for w in projects}
    may = {w: sorted(can(db, w, user)) for w, r in roles.items() if r}
    names = {w: titles(db, w, r) for w, r in roles.items() if r}
    db.commit()
    return {"mode": mode, "user": user, "display_name": a.display_name if a else user, "is_admin": now.admin, "is_platform_admin": now.platform,
            "organisation": _org(now.tenant) if now.tenant else None, "organisations": [_org(t) for t in now.mine],
            "roles": roles if mode == "local" else {w: r for w, r in roles.items() if r}, "titles": names, "can": may}


class OrganisationIn(BaseModel):
    id: str = Field(max_length=36)


@router.post("/auth/organisation")
def look_at(body: OrganisationIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """Look at another organisation from now on. It is remembered for this sign-in."""
    local = request.app.state.container.settings.auth_mode == "local"
    if local:
        if db.get(Tenant, body.id) is None:
            raise HTTPException(404, "Organisation not found.")
        response.set_cookie(auth.LOCAL_COOKIE, body.id, httponly=True, samesite="lax", path="/")
    else:
        if membership(db, body.id, request.state.user) is None:
            raise HTTPException(404, "Organisation not found.")
        auth.choose(db, request.cookies.get(auth.COOKIE), body.id)
        db.commit()
    return {"ok": True}


class SignInIn(BaseModel):
    user: str = Field(max_length=120)
    password: str = Field(max_length=200)


@router.post("/auth/login")
def login(body: SignInIn, response: Response, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Signs in with a user name and password when the installation uses password sign-in. Body: `user`, `password`. Sets the session cookie and
    returns `ok: true`; returns 409 if the installation has no sign-in.
    """
    s = c.settings
    if s.auth_mode != "password":
        raise HTTPException(409, "This installation has no sign-in.")
    token = auth.sign_in(db, body.user.strip().lower(), body.password, s.session_hours)
    db.commit()
    response.set_cookie(auth.COOKIE, token, max_age=s.session_hours * 3600, httponly=True, samesite="lax", secure=s.cookie_secure, path="/")
    return {"ok": True}


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    """Signs out the current session and clears the session cookie. Returns `ok: true`."""
    auth.sign_out(db, token=request.cookies.get(auth.COOKIE))
    db.commit()
    response.delete_cookie(auth.COOKIE, path="/")
    return {"ok": True}


class PasswordIn(BaseModel):
    old: str = Field(max_length=200)
    new: str = Field(min_length=auth.MIN_PASSWORD, max_length=200)


@router.post("/auth/password")
def change_password(body: PasswordIn, request: Request, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Changes the signed-in person's password. Body: `old` (the present password) and `new`. All their other sessions are signed out and the change
    is written to the audit log. Returns `ok: true`.
    """
    a = db.get(Account, actor)
    if a is None or not auth.password_ok(body.old, a.password_hash):
        raise HTTPException(422, "The present password is not right.")
    a.password_hash = auth.hash_password(body.new)
    auth.sign_out(db, user=actor, keep=request.cookies.get(auth.COOKIE))      # everywhere else
    engine.audit(db, "account.password", actor=actor, user=actor)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ the people of an organisation

def _people(request: Request, c: Container) -> str:
    if c.settings.auth_mode != "password":
        raise HTTPException(409, "Accounts are used when AUTH_MODE=password is set in backend/.env.")
    return organisation_admin(request)


def may_manage(db: Session, a: Account, tenant_id: str, platform: bool) -> bool:
    """Password and sign-in of an account. Whoever sets a password can sign in as that person, so an administrator of an organisation may
    only do it for people who are nowhere else and who do not run the platform."""
    return platform or (not a.is_platform_admin and db.scalar(select(func.count()).select_from(TenantMember).where(TenantMember.user == a.user, TenantMember.tenant_id != tenant_id)) == 0)


def _in_projects(db: Session, user: str, tenant_id: str) -> dict[str, list[str]]:
    rows = db.execute(select(WorkspaceMember.workspace_id, WorkspaceMember.roles).join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
                      .where(WorkspaceMember.user == user, Workspace.tenant_id == tenant_id)).all()
    return {w: r for w, r in rows}


def _out(db: Session, a: Account, m: TenantMember, platform: bool) -> dict:
    return {**{k: getattr(a, k) for k in ("user", "display_name", "active", "created_at")}, "is_admin": m.is_admin, "roles": m.roles or [], "projects": _in_projects(db, a.user, m.tenant_id), "manage": may_manage(db, a, m.tenant_id, platform)}


@router.get("/accounts")
def accounts(request: Request, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """The people of the organisation."""
    _people(request, c)
    rows = db.execute(select(Account, TenantMember).join(TenantMember, TenantMember.user == Account.user).where(TenantMember.tenant_id == request.state.tenant_id).order_by(Account.user)).all()
    t = db.get(Tenant, request.state.tenant_id)
    named = lambda roles: [{"key": r.key, "title": r.title} for r in roles.values()]  # noqa: E731
    return {"accounts": [_out(db, a, m, request.state.platform_admin) for a, m in rows], "roles": named(roles_for(t)),
            "projects": [{"id": w.id, "name": w.name, "archived": w.archived, "roles": named(roles_for(t, w))} for w in db.scalars(select(Workspace).where(Workspace.tenant_id == t.id).order_by(Workspace.name))]}


class AccountIn(BaseModel):
    user: str = Field(min_length=2, max_length=120, pattern=NAME)
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=auth.MIN_PASSWORD, max_length=200)
    is_admin: bool = False


def create(db: Session, user: str, display_name: str, password: str, is_admin: bool, actor: str, tenant_id: str = DEFAULT_TENANT, platform: bool = False) -> Account:
    """`is_admin`: of the organisation. `platform`: of the platform."""
    user = user.lower()
    if db.get(Account, user):
        raise HTTPException(409, f"The user name '{user}' is taken. Choose another one.")
    if why := room_for(db, tenant_id, "people"):
        raise HTTPException(409, why)
    a = Account(user=user, display_name=display_name, password_hash=auth.hash_password(password), is_platform_admin=platform, active=True)
    db.add(a)
    db.flush()
    db.add(TenantMember(tenant_id=tenant_id, user=user, is_admin=is_admin))
    engine.audit(db, "account.created", tenant_id=tenant_id, actor=actor, user=user, is_admin=is_admin)
    db.commit()
    return a


@router.post("/accounts", status_code=201)
def add_account(body: AccountIn, request: Request, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Creates an account in the current organisation (organisation administrators only). Body: `user` (sign-in name), `display_name`, `password`
    and `is_admin` (administrator of the organisation). Returns the account with its roles, projects and whether you may manage it.
    """
    actor, tid = _people(request, c), request.state.tenant_id
    a = create(db, body.user, body.display_name, body.password, body.is_admin, actor, tid)
    return _out(db, a, membership(db, tid, a.user), request.state.platform_admin)


class AccountPatch(BaseModel):
    password: str | None = Field(default=None, min_length=auth.MIN_PASSWORD, max_length=200)
    active: bool | None = None
    is_admin: bool | None = None


def _one(db: Session, tenant_id: str, user: str) -> tuple[Account, TenantMember]:
    a, m = db.get(Account, user), membership(db, tenant_id, user)
    if a is None or m is None:
        raise HTTPException(404, "Account not found.")
    return a, m


def keep_admins(db: Session, user: str, also: str | None = None) -> None:
    """Every organisation of this person (and `also`) still has an active administrator, and the platform has one."""
    db.flush()
    for tid in {*db.scalars(select(TenantMember.tenant_id).where(TenantMember.user == user)), *([also] if also else [])}:
        if not db.scalar(select(func.count()).select_from(TenantMember).join(Account, Account.user == TenantMember.user)
                         .where(TenantMember.tenant_id == tid, TenantMember.is_admin.is_(True), Account.active.is_(True))):
            raise HTTPException(409, f"Keep at least one active administrator in {db.get(Tenant, tid).name}.")


def keep_platform_admin(db: Session) -> None:
    db.flush()
    if not db.scalar(select(func.count()).select_from(Account).where(Account.is_platform_admin.is_(True), Account.active.is_(True))):
        raise HTTPException(409, "Keep at least one active administrator of the platform.")


@router.patch("/accounts/{user}")
def change_account(user: str, body: AccountPatch, request: Request, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Changes an account of the organisation. Body (all optional): `password`, `active` (false stops them from signing in) and `is_admin`. A new
    password or deactivation signs the person out everywhere; the last administrator cannot be removed. Returns the updated account.
    """
    actor, tid = _people(request, c), request.state.tenant_id
    a, m = _one(db, tid, user)
    if (body.password or body.active is not None) and not may_manage(db, a, tid, request.state.platform_admin):
        raise HTTPException(403, "This person also belongs elsewhere, so only an administrator of the platform can change their password or stop them from signing in. You can take them out of your organisation.")
    was_platform = a.is_platform_admin and a.active
    if body.active is not None:
        a.active = body.active
    if body.is_admin is not None:
        m.is_admin = body.is_admin
    if body.active is False or body.is_admin is False:
        keep_admins(db, user)
    if was_platform and not a.active:
        keep_platform_admin(db)
    if body.password:
        a.password_hash = auth.hash_password(body.password)
    if body.password or not a.active:
        auth.sign_out(db, user=user)
    engine.audit(db, "account.changed", tenant_id=tid, actor=actor, user=user, changed=[k for k, v in body.model_dump().items() if v is not None])
    db.commit()
    return _out(db, a, m, request.state.platform_admin)


class RolesIn(BaseModel):
    """`everywhere`: in every project of the organisation. `projects`: by project; an empty list takes the person out. Projects not named stay as they are."""
    everywhere: list[str] = Field(max_length=50)
    projects: dict[str, list[str]] = Field(default_factory=dict)


@router.put("/accounts/{user}/roles")
def set_roles(user: str, body: RolesIn, request: Request, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Everything at once, or nothing."""
    actor, tid = _people(request, c), request.state.tenant_id
    a, m = _one(db, tid, user)
    have = roles_for(db.get(Tenant, tid))
    if bad := set(body.everywhere) - set(have):
        raise HTTPException(422, f"There is no role '{sorted(bad)[0]}' in the organisation.")
    if (new := [r for r in have if r in body.everywhere]) != (m.roles or []):
        m.roles = new
        engine.audit(db, "account.roles", tenant_id=tid, actor=actor, user=user, roles=new)
    for ws_id, roles in body.projects.items():
        ws = db.get(Workspace, ws_id)
        if ws is None or ws.tenant_id != tid:
            raise HTTPException(404, "Project not found.")
        roles = in_order(db, ws, roles)
        x = db.scalar(select(WorkspaceMember).where(WorkspaceMember.workspace_id == ws_id, WorkspaceMember.user == user))
        if roles == (x.roles if x else []):
            continue
        if not roles:
            db.delete(x)
        elif x:
            x.roles = roles
        else:
            db.add(WorkspaceMember(workspace_id=ws_id, user=user, display_name=a.display_name, roles=roles))
        keep_admin(db, ws_id)
        engine.audit(db, "member.saved" if roles else "member.removed", workspace_id=ws_id, actor=actor, user=user, **({"roles": roles} if roles else {}))
    db.commit()
    return _out(db, a, m, request.state.platform_admin)


@router.delete("/accounts/{user}")
def remove_account(user: str, request: Request, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Take somebody out of the organisation and its projects. The account stays, so what they approved keeps a name."""
    actor, tid = _people(request, c), request.state.tenant_id
    _, m = _one(db, tid, user)
    leave(db, m)
    keep_admins(db, user, tid)
    engine.audit(db, "account.removed", tenant_id=tid, actor=actor, user=user)
    db.commit()
    return {"removed": user}


def leave(db: Session, m: TenantMember) -> None:
    ours = select(Workspace.id).where(Workspace.tenant_id == m.tenant_id)
    for x in db.scalars(select(WorkspaceMember).where(WorkspaceMember.user == m.user, WorkspaceMember.workspace_id.in_(ours))):
        db.delete(x)
    db.delete(m)
