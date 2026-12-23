"""Who is asking, and what they may reach.

AUTH_MODE=local (default): for one person on their own computer. The name comes from the X-User header ("Acting as"), which
anybody can set. It is not a protection.
AUTH_MODE=password: for a server that others can reach. Everybody signs in with an account. An account belongs to one or more
organisations (app/tenancy.py); a project can only be opened by its people, and what they may do there follows from their roles
(app/roles.py). A project of another organisation is "not found", also for an administrator of the platform.

`guard` runs before every request of the API, so a new endpoint is protected without doing anything.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import DEFAULT_TENANT, Account, Feature, ImportBatch, MasterFeature, PipelineRun, SignIn, Tenant, TenantMember, Workspace, utcnow
from app.roles import SEE, can, roles_of

COOKIE = "docgen_session"
LOCAL_COOKIE = "docgen_organisation"      # without sign-in: which organisation is looked at
# Called by another system, not a person: the route checks the signature of the shared secret itself (app/docops/api.py).
SIGNED = ("/api/hooks/github/{ws_id}", "/api/hooks/alerts/{ws_id}/{source}")    # no sign-in: each checks its own shared secret
OPEN = ("/api/health", "/api/health/ready", "/metrics", "/api/auth/me", "/api/auth/login", "/api/auth/logout", "/api/assistant/public/messages", "/api/assistant/public/state")
# What a reader needs: the documentation site of the project, with approved documents only (checked where they are read)
READER = {"/api/workspaces/{workspace_id}", "/api/projects/{ws_id}/site", "/api/projects/{ws_id}/site/search", "/api/runs/{run_id}/documents/{vid}",
          "/api/runs/{run_id}/documents/{vid}/download", "/api/runs/{run_id}/diagrams/{name}"}
ANYONE = {("GET", "/api/workspaces"), ("GET", "/api/projects/overview"), ("GET", "/api/stages"),
          # the assistant: each of these shows only the person's own conversations and checks every project itself
          ("GET", "/api/assistant/state"), ("GET", "/api/assistant/conversations"), ("POST", "/api/assistant/conversations"),
          ("PATCH", "/api/assistant/conversations/{cid}"), ("DELETE", "/api/assistant/conversations/{cid}"), ("GET", "/api/assistant/conversations/{cid}/messages"),
          ("POST", "/api/assistant/conversations/{cid}/messages"), ("POST", "/api/assistant/messages/{message_id}/confirm"), ("POST", "/api/assistant/messages/{message_id}/feedback")}
PLATFORM = "/api/platform"
PERSONAL = ("/api/auth/password", "/api/auth/organisation", "/api/organisations/{tenant_id}/logo")
MIN_PASSWORD = 10
TRIES, TRIES_S = 5, 600
_failed: dict[str, list[float]] = {}


# ------------------------------------------------------------------ passwords and sessions

def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1)
    return f"scrypt${salt.hex()}${key.hex()}"


def password_ok(password: str, stored: str) -> bool:
    if not stored.startswith("scrypt$"):      # an account without a password (app/sso.py)
        stored = _NOBODY
    salt = bytes.fromhex(stored.split("$")[1])
    return hmac.compare_digest(hash_password(password, salt), stored)


_NOBODY = hash_password(secrets.token_hex(16))     # an unknown name takes as long as a wrong password


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def sign_in(db: Session, user: str, password: str, hours: int) -> str:
    """A new session, or 401. After several wrong passwords for a name it has to wait."""
    now = time.monotonic()
    recent = _failed[user] = [t for t in _failed.get(user, []) if now - t < TRIES_S]
    if len(recent) >= TRIES:
        raise HTTPException(429, "Too many wrong passwords. Try again in 10 minutes.")
    a = db.get(Account, user)
    if not password_ok(password, a.password_hash if a else _NOBODY) or a is None or not a.active:
        recent.append(now)
        raise HTTPException(401, "The user name or the password is not right.")
    _failed.pop(user, None)
    return open_session(db, user, hours)


def open_session(db: Session, user: str, hours: int) -> str:
    """For somebody whose identity is settled, however that was done. Returns what the browser keeps."""
    db.execute(delete(SignIn).where(SignIn.expires_at < utcnow()))
    token = secrets.token_urlsafe(32)
    db.add(SignIn(token_hash=_digest(token), user=user, expires_at=utcnow() + timedelta(hours=hours)))
    return token


def sign_out(db: Session, token: str | None = None, user: str | None = None, keep: str | None = None) -> None:
    q = delete(SignIn)
    if user:
        q = q.where(SignIn.user == user)
        if keep:
            q = q.where(SignIn.token_hash != _digest(keep))
    else:
        q = q.where(SignIn.token_hash == _digest(token or ""))
    db.execute(q)


def choose(db: Session, token: str | None, tenant_id: str) -> None:
    if s := db.get(SignIn, _digest(token or "")):
        s.tenant_id = tenant_id


def account_of(db: Session, token: str | None) -> Account | None:
    s = db.get(SignIn, _digest(token)) if token else None
    a = db.get(Account, s.user) if s and s.expires_at > utcnow() else None
    return a if a and a.active else None


# ------------------------------------------------------------------ the check before every request

def project_of(db: Session, request: Request) -> str | None:
    """The project a request is about, from its address. An address that names things of two projects is about neither: checking one of
    them would open the other."""
    given = [(k, v) for where in (request.path_params, request.query_params) for k, v in where.items() if v]
    found: list[str | None] = []
    for key, value in given:
        if key in ("ws_id", "workspace_id", "project_id"):
            found.append(value)
        elif model := {"run_id": PipelineRun, "mid": MasterFeature, "feature_id": MasterFeature, "batch_id": ImportBatch}.get(key):
            row = db.get(model, value)
            if row is None and key == "feature_id" and (f := db.get(Feature, value)):
                row = db.get(PipelineRun, f.run_id)
            found.append(row.workspace_id if row else None)
    known = {x for x in found if x}
    if len(known) > 1:
        raise HTTPException(404, "Project not found.")
    return next(iter(known), None)


def _same_site(request: Request, allowed: list[str]) -> bool:
    origin = request.headers.get("origin")
    return not origin or origin in allowed or urlsplit(origin).netloc == request.headers.get("host")


@dataclass(frozen=True)
class Standing:
    """What somebody is in the organisation they are looking at."""
    tenant: Tenant | None
    admin: bool                        # of the organisation
    platform: bool                     # of the platform
    mine: list[Tenant]                 # every organisation they belong to


def standing(db: Session, request: Request, local: bool, a: Account | None, tenant_id: str | None = None) -> Standing:
    """`tenant_id`: the one a project belongs to. Else the one that was chosen last, else the first."""
    if local:      # one person on their own computer: there is nothing to keep apart from them
        mine = list(db.scalars(select(Tenant).order_by(Tenant.name)))
        want = tenant_id or request.cookies.get(LOCAL_COOKIE) or DEFAULT_TENANT
        return Standing(next((t for t in mine if t.id == want), None) or db.get(Tenant, DEFAULT_TENANT), True, True, mine)
    if a is None:
        return Standing(None, False, False, [])
    rows = db.execute(select(Tenant, TenantMember.is_admin).join(TenantMember, TenantMember.tenant_id == Tenant.id)
                      .where(TenantMember.user == a.user).order_by(Tenant.name)).all()
    s = db.get(SignIn, _digest(request.cookies.get(COOKIE) or ""))
    at = {t.id: (t, admin) for t, admin in rows}
    t, admin = at.get(tenant_id, (None, False)) if tenant_id else at.get(s.tenant_id if s else None) or next(((t, x) for t, x in rows if t.status == "active"), None) or next(iter(at.values()), (None, False))
    return Standing(t, bool(admin), a.is_platform_admin, [t for t, _ in rows])


def guard(request: Request) -> None:
    c = request.app.state.container
    path = getattr(request.scope.get("route"), "path", request.url.path)
    local = c.settings.auth_mode == "local"
    request.state.user, request.state.reader = None, False
    request.state.tenant_id, request.state.tenant_admin, request.state.platform_admin = None, False, False
    request.state.projects = (set(), set())      # the projects this person may open, and work in. Never one of another organisation
    if path in SIGNED:
        return
    with c.session_factory() as db:
        a = None
        if local:
            user = (request.headers.get("x-user") or "local-user").strip()[:120] or "local-user"
        else:
            if request.method not in ("GET", "HEAD") and not _same_site(request, c.settings.cors_origins):
                raise HTTPException(403, "This request comes from another site.")
            a = account_of(db, request.cookies.get(COOKIE))
            if a is None:
                if path in OPEN:
                    return
                raise HTTPException(401, "Sign in first.")
            user = a.user
        request.state.user = user
        if path in OPEN:
            return
        ws_id = project_of(db, request)
        ws = db.get(Workspace, ws_id) if ws_id else None
        me = standing(db, request, local, a, ws.tenant_id if ws else None)
        request.state.platform_admin = me.platform
        if path.startswith(PLATFORM) or path in PERSONAL:      # about no organisation; each of them checks who may use it
            return
        if me.tenant is None:
            if ws is not None:
                raise HTTPException(404, "Project not found.")
            if (request.method, path) in ANYONE:
                return
            raise HTTPException(403, "You are not in an organisation yet. Ask an administrator to add you to one.")
        if me.tenant.status != "active":
            raise HTTPException(403, f"{me.tenant.name} is paused. Nothing is lost. Ask the administrator of the platform.")
        request.state.tenant_id, request.state.tenant_admin = me.tenant.id, me.admin
        there = set(db.scalars(select(Workspace.id).where(Workspace.tenant_id == me.tenant.id)))
        if me.admin:
            request.state.projects = (there, there)
        else:
            request.state.projects = ({w for w in there if roles_of(db, w, user)}, {w for w in there if SEE in can(db, w, user)})
        if ws is not None:
            roles = roles_of(db, ws.id, user)
            db.commit()      # projects from before roles existed get their first member on the way
            if not roles and not local:
                raise HTTPException(404, "Project not found.")
            may = can(db, ws.id, user)
            if roles and SEE not in may:
                request.state.reader = True
                if not local and (request.method != "GET" or path not in READER):
                    raise HTTPException(403, "With your role in this project you can read its approved documents in the docs site.")
            elif not local and request.method not in ("GET", "HEAD") and may == {SEE}:      # whatever an endpoint checks itself
                raise HTTPException(403, "With your role in this project you can look at everything and change nothing.")
        elif not me.admin and not request.state.projects[1] and (request.method, path) not in ANYONE:
            raise HTTPException(403, "You can read approved documents in the docs site. For anything else, ask an administrator for a role in the project.")


def visible(request: Request) -> set[str]:
    """The projects this person may open, in the organisation they are looking at."""
    return request.state.projects[0]


def workable(request: Request) -> set[str]:
    """The projects whose drafts and steps this person may see."""
    return request.state.projects[1]


def is_reader(request: Request) -> bool:
    return request.state.reader
