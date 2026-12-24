"""An organisation as its administrators see it (/api/organisation), and all of them as the administrators of the platform do (/api/platform).

An administrator of the platform creates, limits and pauses organisations. That gives no access to their projects: for that somebody
has to belong to the organisation, and every change of who does is recorded there."""
from __future__ import annotations

import json
import logging
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import auth
from app.api.auth import NAME, create, keep_platform_admin, leave, logo_url
from app.api.deps import get_container, get_db, get_tenant_id, organisation_admin, platform_admin
from app.container import Container
from app.domain import logo, project_menu, public_site
from app.domain.swagger import check_address
from app.models import DEFAULT_TENANT, Account, AddedModel, AuditEvent, PipelineRun, SignIn, StageRun, Tenant, TenantMember, Workspace
from app.pipeline import engine
from app.secret_box import CannotRead, unlock
from app.tenancy import CONNECTIONS, SECRET, Limits, container_of, drop_connection, membership, offered, room_for, scope, set_connection, settings_of, tokens_this_month
from app.tools.ticket_tool import NAME as TICKET_TOOL
from app.tools.ticket_tool import TicketToolIntegration

router = APIRouter(prefix="/api/organisation", tags=["organisation"], dependencies=[Depends(organisation_admin)])
platform = APIRouter(prefix="/api/platform", tags=["platform"], dependencies=[Depends(platform_admin)])
Kind = Literal["jira", "confluence", "github", "postman", "tickets"]


def _used(db: Session, tenant_id: str) -> dict:
    n = lambda model: db.scalar(select(func.count()).select_from(model).where(model.tenant_id == tenant_id))  # noqa: E731
    return {"projects": n(Workspace), "people": n(TenantMember), "tokens_month": tokens_this_month(db, tenant_id)}


def _connections(c: Container, t: Tenant) -> list[dict]:
    """What is connected and where it comes from. Never a token."""
    s, live = settings_of((c.root or c).settings, t), c.tools.integrations()
    try:
        tokens, problem = unlock((c.root or c).settings, t.id, t.secrets), None
    except CannotRead as e:
        tokens, problem = {}, str(e)
    out = []
    for kind, fields in CONNECTIONS.items():
        own, i = (t.connections or {}).get(kind), live.get(TICKET_TOOL if kind == "tickets" else kind)
        on = i is not None and not i.mock
        out.append({"kind": kind, "connected": on, "from": "own" if own else "server" if on and t.uses_server else None,
                    "values": {f: getattr(s, name) for f, name in fields.items() if f != SECRET} if own or on or kind == "tickets" else {f: "" for f in fields if f != SECRET},
                    "token": bool(tokens.get(kind)) if own else on and bool(getattr(s, fields[SECRET])),
                    "problem": f"The saved token cannot be read: {problem}. Enter it again." if own and own.get("token_set") and problem else None,
                    "by": (own or {}).get("by"), "at": (own or {}).get("at")})
    return out


@router.get("")
def organisation(db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), c: Container = Depends(get_container)):
    """Returns the current organisation (organisation administrators only): id, name, logo, public address, whether it uses the server's own
    connections, its `limits` and what it has `used` (projects, people, tokens this month), the `models` it may use and its `connections` (Jira,
    Confluence, GitHub, Postman, tickets; tokens are never returned).
    """
    t = db.get(Tenant, tid)
    models = [{"alias": a, "locality": m.locality} for a, m in c.router.config.models.items() if m.configured and (c.router.only is None or a in c.router.only)]
    return {"id": t.id, "name": t.name, **_face(c, db, t), "uses_server": t.uses_server, "mock": c.settings.use_mock_integrations, "limits": Limits(**(t.limits or {})).model_dump(),
            "used": _used(db, tid), "models": models, "connections": _connections(c, t)}


def _face(c: Container, db: Session, t: Tenant) -> dict:
    """What others see of it: its logo, and its part of public addresses."""
    return {"logo": logo_url(t), "address": t.address, "public_base": (c.settings.public_site_url or "/public").rstrip("/") + "/", "several": public_site.several(db)}


class NameIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    address: str | None = Field(default=None, max_length=60)


def _rename(db: Session, t: Tenant, name: str) -> None:
    name = " ".join(name.split())
    if len(name) < 2:
        raise HTTPException(422, "Use at least 2 characters.")
    if db.scalar(select(Tenant.id).where(func.lower(Tenant.name) == name.lower(), Tenant.id != t.id)):
        raise HTTPException(409, "This name is taken. Choose another one.")
    t.name = name


def _readdress(db: Session, t: Tenant, address: str) -> None:
    address = address.strip().lower()
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", address):
        raise HTTPException(422, "Use small letters, digits and single hyphens for the address, for example my-organisation.")
    if db.scalar(select(Tenant.id).where(Tenant.address == address, Tenant.id != t.id)):
        raise HTTPException(409, f"The address '{address}' is taken. Choose another one.")
    t.address = address


def _arrange(c: Container, db: Session) -> None:
    """The public site follows a change of addresses. It is not worth failing for: the next update of any project does it again."""
    try:
        public_site.arrange(c.settings, public_site.paths(db))
    except OSError:
        logging.getLogger("docgen").exception("the public site could not be arranged")


@router.patch("")
def rename(body: NameIn, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), c: Container = Depends(get_container), actor: str = Depends(organisation_admin)):
    """Changes the organisation's name and/or its part of the public docs site address. Body: `name`, `address` (both optional). A new address moves
    the public site pages. Returns the name, logo and address.
    """
    t = db.get(Tenant, tid)
    if body.name is not None and body.name != t.name:
        before = t.name
        _rename(db, t, body.name)
        engine.audit(db, "organisation.renamed", tenant_id=tid, actor=actor, before=before, after=t.name)
    if moved := body.address is not None and body.address != t.address:
        before = t.address
        _readdress(db, t, body.address)
        engine.audit(db, "organisation.address", tenant_id=tid, actor=actor, before=before, after=t.address)
    db.commit()
    if moved:
        _arrange(c, db)
    return {"name": t.name, **_face(c, db, t)}


# ------------------------------------------------------------------ logo

async def _set_logo(request: Request, db: Session, t: Tenant, actor: str) -> dict:
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > logo.MOST_BYTES:
            raise HTTPException(413, "The file is larger than 3 MB. Use a smaller picture.")
    try:
        t.logo, t.logo_mark = await run_in_threadpool(logo.read, bytes(data))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    engine.audit(db, "organisation.logo", tenant_id=t.id, actor=actor)
    db.commit()
    return {"logo": logo_url(t)}


def _drop_logo(db: Session, t: Tenant, actor: str) -> dict:
    t.logo = t.logo_mark = None
    engine.audit(db, "organisation.logo_removed", tenant_id=t.id, actor=actor)
    db.commit()
    return {"logo": None}


@router.put("/logo")
async def set_logo(request: Request, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Uploads the organisation's logo. The request body is the raw image file (at most 3 MB). Returns `logo`, the address of the stored logo."""
    return await _set_logo(request, db, db.get(Tenant, tid), actor)


@router.delete("/logo")
def drop_logo(db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Removes the organisation's logo. Returns `logo: null`."""
    return _drop_logo(db, db.get(Tenant, tid), actor)


# ------------------------------------------------------------------ the menu of each project

@router.get("/menu")
def project_menus(db: Session = Depends(get_db), tid: str = Depends(get_tenant_id)):
    """Lists the menu items a project can show (key, title, about), the Delivery tabs that can be hidden one by one (`tabs`: key "delivery.<tab>",
    title) and, for every project of the organisation, which items and tabs are switched off."""
    return {"items": [{"key": k, "title": t, "about": a, "inside": project_menu.INSIDE.get(k)} for k, t, a in project_menu.ITEMS],
            "tabs": [{"key": f"delivery.{k}", "title": t} for k, t in project_menu.TABS],
            "projects": [{"id": w.id, "name": w.name, "archived": w.archived, "off": project_menu.whole(w.menu_off)}
                         for w in db.scalars(select(Workspace).where(Workspace.tenant_id == tid).order_by(Workspace.archived, func.lower(Workspace.name)))]}


class MenuIn(BaseModel):
    project_ids: list[str] | None = Field(default=None, max_length=5000)      # None: every project
    item: str = Field(max_length=40)          # a menu key, or a Delivery tab: "delivery.<tab>"
    on: bool


@router.put("/menu")
def switch_menu(body: MenuIn, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Switches one menu item on or off in some or all projects of the organisation. Body: `item` (menu key), `on`, and `project_ids` (omit for
    every project). Returns the menu overview as the menu endpoint does.
    """
    if body.item not in project_menu.ALL_KEYS:
        raise HTTPException(422, "There is no such menu item.")
    q = select(Workspace).where(Workspace.tenant_id == tid)
    found = list(db.scalars(q if body.project_ids is None else q.where(Workspace.id.in_(body.project_ids))))
    if body.project_ids is not None and len(found) != len(set(body.project_ids)):
        raise HTTPException(404, "Project not found.")
    for w in found:
        off = project_menu.whole({*(w.menu_off or []), body.item} if not body.on else set(w.menu_off or []) - {body.item})
        if off != (w.menu_off or []):
            w.menu_off = off
            engine.audit(db, "workspace.menu", workspace_id=w.id, actor=actor, item=body.item, on=body.on)
    db.commit()
    return project_menus(db, tid)


# ------------------------------------------------------------------ connections

class ConnectionIn(BaseModel):
    address: str = Field(default="", max_length=500)
    email: str = Field(default="", max_length=320)
    token: str | None = Field(default=None, max_length=4000)      # None: the saved one stays. It is never sent back
    name: str = Field(default="", max_length=60)
    header: str = Field(default="", max_length=100)
    body: str = Field(default="", max_length=20_000)
    key: str = Field(default="", max_length=200)
    link: str = Field(default="", max_length=500)


def _tell(t: Tenant, values: dict[str, str]) -> str:
    """A saved token only ever goes to the address it was entered for."""
    return (values.get("address") or "").rstrip("/").lower()


@router.put("/connections/{kind}")
async def connect(kind: Kind, body: ConnectionIn, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), c: Container = Depends(get_container),
                  actor: str = Depends(organisation_admin)):
    """Saves the organisation's own connection to an outside tool. `kind`: jira, confluence, github, postman or tickets. Body: `address` (https,
    reachable from the internet), `email` (the Atlassian account, for Jira and Confluence), `token` (omit to keep the saved one; stored
    encrypted, never returned), and for a ticketing tool `name`, `header`, `body` (JSON template with "{title}"), `key` and `link`. Returns the
    updated `connections` list.
    """
    t, fields = db.get(Tenant, tid), CONNECTIONS[kind]
    own = (t.connections or {}).get(kind)
    values = {f: getattr(body, f).strip() for f in fields if f != SECRET}
    token = body.token.strip() if body.token is not None else None
    if "address" in fields:
        values["address"] = values["address"].rstrip("/") if kind != "tickets" else values["address"]
        if not values["address"].startswith("https://") and not (t.uses_server and values["address"].startswith("http://")):
            raise HTTPException(422, "The address must start with https://, for example https://your-site.atlassian.net.")
        if not t.uses_server:
            try:
                await check_address(values["address"], setting=None, instead=" Use an address that is reachable from the internet.")
            except ValueError as e:
                raise HTTPException(422, str(e)) from e
    if kind in ("jira", "confluence"):
        values["address"] = re.sub(r"/(wiki|jira)(/.*)?$", "", values["address"])
        if not re.fullmatch(r"[^\s@]+@[^\s@]+", values["email"]):
            raise HTTPException(422, "Enter the email address of the Atlassian account that the token belongs to.")
    if kind == "tickets":
        if values["header"] and not re.fullmatch(r"[A-Za-z0-9-]+", values["header"]):
            raise HTTPException(422, "The name of the header has letters, digits and hyphens only.")
        try:
            TicketToolIntegration(values["name"] or "x", values["address"], body=values["body"])
        except ValueError as e:
            raise HTTPException(422, 'The text that is sent must be JSON with "{title}" in it. ' + (str(e) if isinstance(e, json.JSONDecodeError) else "")) from e
    moved = own is not None and _tell(t, own) != _tell(t, values)
    if token is None and (moved or own is None or not own.get("token_set")) and kind != "tickets" or token == "" and kind != "tickets":
        raise HTTPException(422, "The address was changed. Enter the token again." if moved else "Enter the token.")
    if token is None and moved:
        token = ""          # the key of another ticketing tool does not go to a new address
    if token and any(x in token for x in "\r\n"):
        raise HTTPException(422, "The token must be one line.")
    values["token_set"] = bool(token) if token is not None else bool((own or {}).get("token_set"))
    try:
        set_connection((c.root or c).settings, t, kind, values, token, actor)
    except CannotRead as e:
        raise HTTPException(409, f"The saved tokens cannot be read: {e}. Enter this token again.") from e
    engine.audit(db, "connection.saved", tenant_id=tid, actor=actor, connection=kind, address=values.get("address"), new_token=bool(token))
    db.commit()
    return {"connections": _connections(container_of(c, t), t)}


@router.delete("/connections/{kind}")
def disconnect(kind: Kind, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), c: Container = Depends(get_container), actor: str = Depends(organisation_admin)):
    """Removes the organisation's own connection of one `kind` (jira, confluence, github, postman or tickets) and its saved token. Returns the
    updated `connections` list.
    """
    t = db.get(Tenant, tid)
    if kind not in (t.connections or {}):
        raise HTTPException(404, "This is not connected by your organisation.")
    drop_connection((c.root or c).settings, t, kind)
    engine.audit(db, "connection.removed", tenant_id=tid, actor=actor, connection=kind)
    db.commit()
    return {"connections": _connections(container_of(c, t), t)}


@router.post("/connections/{kind}/check")
async def check(kind: Kind, c: Container = Depends(get_container)):
    """Ask the system who we are to it. Nothing is changed there."""
    return (await c.tools.health(TICKET_TOOL if kind == "tickets" else kind)).model_dump()


@router.get("/activity")
def activity(db: Session = Depends(get_db), tid: str = Depends(get_tenant_id)):
    """The last changes to the organisation, its people and its projects. Not what happens inside the steps."""
    rows = db.execute(select(AuditEvent, Workspace.name).outerjoin(Workspace, Workspace.id == AuditEvent.workspace_id)
                      .where(or_(AuditEvent.tenant_id == tid, Workspace.tenant_id == tid), or_(AuditEvent.tenant_id.is_not(None), AuditEvent.action.like("workspace.%"), AuditEvent.action.like("member.%"),
                                                                                              AuditEvent.action.like("public_site.%")))
                      .order_by(AuditEvent.at.desc()).limit(100)).all()
    return {"events": [{"at": e.at, "actor": e.actor, "action": e.action, "project": name, "detail": e.detail} for e, name in rows]}


# ------------------------------------------------------------------ the platform

def _row(c: Container, db: Session, t: Tenant) -> dict:
    last = db.scalar(select(func.max(StageRun.started_at)).join(PipelineRun, PipelineRun.id == StageRun.run_id).join(Workspace, Workspace.id == PipelineRun.workspace_id)
                     .where(Workspace.tenant_id == t.id))
    admins = db.execute(select(Account.user, Account.display_name).join(TenantMember, TenantMember.user == Account.user)
                        .where(TenantMember.tenant_id == t.id, TenantMember.is_admin.is_(True)).order_by(Account.user)).all()
    return {"id": t.id, "name": t.name, **_face(c, db, t), "status": t.status, "uses_server": t.uses_server, "created_at": t.created_at, "models": t.models, "limits": Limits(**(t.limits or {})).model_dump(),
            "used": _used(db, t.id), "connected": sorted(t.connections or {}), "last_step_at": last, "admins": [{"user": u, "display_name": n} for u, n in admins]}


@platform.get("")
def everything(request: Request, db: Session = Depends(get_db)):
    """Returns the overview of the platform (platform administrators only): every organisation with status, limits, usage, connections, models and
    administrators, plus the models offered, the platform administrators, `jobs_at_once`, the database type and whether sign-in is on.
    """
    c = request.app.state.container
    admins = db.scalars(select(Account).where(Account.is_platform_admin.is_(True)).order_by(Account.user))
    return {"organisations": [_row(c, db, t) for t in db.scalars(select(Tenant).order_by(Tenant.created_at))],
            "models": [{"alias": a, "locality": m.locality} for a, m in offered(c, db).items() if m.configured],
            "admins": [{"user": a.user, "display_name": a.display_name, "active": a.active} for a in admins], "jobs_at_once": c.settings.jobs_at_once,
            "database": c.settings.database_url.split(":")[0].split("+")[0], "sign_in": c.settings.auth_mode == "password"}


class FirstAdmin(BaseModel):
    user: str = Field(min_length=2, max_length=120, pattern=NAME)
    display_name: str = Field(default="", max_length=120)
    password: str | None = Field(default=None, min_length=auth.MIN_PASSWORD, max_length=200)      # None: the account exists already


class TenantIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    address: str | None = Field(default=None, max_length=60)      # None: made from the name
    admin: FirstAdmin | None = None            # needed with sign-in
    limits: Limits = Limits()
    models: list[str] | None = Field(default=None, max_length=200)      # None: the models on this server only


def _models(c: Container, db: Session, models: list[str]) -> list[str]:
    every = offered(c, db)
    if bad := set(models) - set(every):
        raise HTTPException(422, f"Unknown model {', '.join(sorted(bad))}.")
    return [a for a in every if a in models]


def _add(db: Session, t: Tenant, who: FirstAdmin, is_admin: bool, actor: str) -> None:
    user = who.user.lower()
    if who.password:
        create(db, user, who.display_name.strip() or user, who.password, is_admin, actor, t.id)
        return
    if db.get(Account, user) is None:
        raise HTTPException(422, f"There is no account '{user}'. Give it a first password to create it.")
    if membership(db, t.id, user):
        raise HTTPException(409, f"'{user}' is in {t.name} already.")
    if why := room_for(db, t.id, "people"):
        raise HTTPException(409, why)
    db.add(TenantMember(tenant_id=t.id, user=user, is_admin=is_admin))
    engine.audit(db, "account.added", tenant_id=t.id, actor=actor, user=user, is_admin=is_admin, by_platform=True)


@platform.post("/organisations", status_code=201)
def add_organisation(body: TenantIn, request: Request, db: Session = Depends(get_db), actor: str = Depends(platform_admin)):
    """Creates an organisation (platform administrators only). Body: `name`, optional `address` (public site part), `admin` (first administrator:
    user, display_name, password; required with password sign-in), `limits`, and `models` (aliases; omit for the local models only). Returns the
    new organisation's overview row.
    """
    c = request.app.state.container
    if c.settings.auth_mode == "password" and body.admin is None:
        raise HTTPException(422, "Name the first administrator of the organisation.")
    models = [a for a, m in offered(c, db).items() if m.locality == "local"] if body.models is None else _models(c, db, body.models)
    t = Tenant(name="", status="active", uses_server=False, connections={}, models=models, limits=body.limits.model_dump(exclude_none=True), deleted_usage={}, revision=1, created_by=actor)
    _rename(db, t, body.name)
    if body.address:
        _readdress(db, t, body.address)
    else:
        t.address = public_site.free(public_site.slug(t.name)[:50].strip("-"), set(db.scalars(select(Tenant.address))))
    db.add(t)
    db.flush()
    engine.audit(db, "organisation.created", tenant_id=t.id, actor=actor, name=t.name)
    if c.settings.auth_mode == "password":
        _add(db, t, body.admin, True, actor)      # when this is refused, nothing was saved
    db.commit()
    _arrange(c, db)
    return _row(c, db, t)


class TenantPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    address: str | None = Field(default=None, max_length=60)
    status: Literal["active", "paused"] | None = None
    limits: Limits | None = None
    models: list[str] | None = Field(default=None, max_length=200)


def _tenant(db: Session, tenant_id: str) -> Tenant:
    t = db.get(Tenant, tenant_id)
    if t is None:
        raise HTTPException(404, "Organisation not found.")
    return t


@platform.patch("/organisations/{tenant_id}")
def change_organisation(tenant_id: str, body: TenantPatch, request: Request, db: Session = Depends(get_db), actor: str = Depends(platform_admin)):
    """Changes an organisation (platform administrators only). Body (all optional): `name`, `address`, `status` (active or paused), `limits` and
    `models`. The organisation that runs the server cannot be paused. Returns the updated overview row.
    """
    t = _tenant(db, tenant_id)
    if body.status == "paused" and tenant_id == DEFAULT_TENANT:
        raise HTTPException(409, "This organisation runs the server and cannot be paused.")
    if body.name is not None:
        _rename(db, t, body.name)
    if body.address is not None:
        _readdress(db, t, body.address)
    if body.status is not None:
        t.status = body.status
    if body.limits is not None:
        t.limits = body.limits.model_dump(exclude_none=True)
    if body.models is not None:
        chosen, every = _models(request.app.state.container, db, body.models), [a for a, m in offered(request.app.state.container, db).items() if m.configured]
        t.models = None if t.uses_server and set(every) <= set(chosen) else chosen
    t.revision += 1
    engine.audit(db, "organisation.changed", tenant_id=t.id, actor=actor, **{k: v for k, v in body.model_dump(exclude_none=True).items()})
    db.commit()
    if body.address is not None:
        _arrange(request.app.state.container, db)
    return _row(request.app.state.container, db, t)


@platform.put("/organisations/{tenant_id}/logo")
async def set_logo_of(tenant_id: str, request: Request, db: Session = Depends(get_db), actor: str = Depends(platform_admin)):
    """Uploads the logo of any organisation (platform administrators only). The request body is the raw image file (at most 3 MB). Returns `logo`,
    the address of the stored logo.
    """
    return await _set_logo(request, db, _tenant(db, tenant_id), actor)


@platform.delete("/organisations/{tenant_id}/logo")
def drop_logo_of(tenant_id: str, db: Session = Depends(get_db), actor: str = Depends(platform_admin)):
    """Removes the logo of any organisation (platform administrators only). Returns `logo: null`."""
    return _drop_logo(db, _tenant(db, tenant_id), actor)


@platform.delete("/organisations/{tenant_id}")
def delete_organisation(tenant_id: str, request: Request, db: Session = Depends(get_db), actor: str = Depends(platform_admin)):
    """Only an empty one. Its projects are deleted one by one, each with its own question, by its own administrators."""
    c, t = request.app.state.container, _tenant(db, tenant_id)
    if tenant_id == DEFAULT_TENANT:
        raise HTTPException(409, "This organisation runs the server and cannot be deleted.")
    if n := db.scalar(select(func.count()).select_from(Workspace).where(Workspace.tenant_id == tenant_id)):
        raise HTTPException(409, f"{t.name} still has {n} project{'s' if n != 1 else ''}. Its administrators delete them first. To stop its use now, pause it.")
    for m in db.scalars(select(TenantMember).where(TenantMember.tenant_id == tenant_id)):
        leave(db, m)
    for s in db.scalars(select(SignIn).where(SignIn.tenant_id == tenant_id)):
        s.tenant_id = None
    for m in db.scalars(select(AddedModel).where(AddedModel.tenant_id == tenant_id)):
        db.delete(m)
    db.flush()
    engine.audit(db, "organisation.deleted", tenant_id=tenant_id, actor=actor, name=t.name)
    db.delete(t)
    db.commit()
    c.tenants.pop(tenant_id, None)
    c.cache.delete_prefix(scope(tenant_id))
    _arrange(c, db)
    return {"deleted": tenant_id}


class PersonIn(FirstAdmin):
    is_admin: bool = False


@platform.post("/organisations/{tenant_id}/people", status_code=201)
def add_person(tenant_id: str, body: PersonIn, request: Request, db: Session = Depends(get_db), actor: str = Depends(platform_admin)):
    """Somebody who has an account already, or a new one. This is also how an administrator of the platform gets into an organisation: openly."""
    t = _tenant(db, tenant_id)
    _add(db, t, body, body.is_admin, actor)
    db.commit()
    return _row(request.app.state.container, db, t)


class PlatformAdminIn(BaseModel):
    user: str = Field(min_length=2, max_length=120)
    on: bool


@platform.put("/admins")
def set_platform_admin(body: PlatformAdminIn, db: Session = Depends(get_db), actor: str = Depends(platform_admin)):
    """Makes an account a platform administrator, or takes that right away. Body: `user` and `on`. The last platform administrator cannot be
    removed. Returns {user, on}.
    """
    a = db.get(Account, body.user.strip().lower())
    if a is None:
        raise HTTPException(404, "Account not found.")
    a.is_platform_admin = body.on
    if not body.on:
        keep_platform_admin(db)
    engine.audit(db, "platform.admin", actor=actor, user=a.user, on=body.on)
    db.commit()
    return {"user": a.user, "on": a.is_platform_admin}
