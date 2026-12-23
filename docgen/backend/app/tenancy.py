"""Organisations: what makes one installation a platform for several.

An organisation owns its projects, people, connections (Jira, Confluence, GitHub, Postman, another ticketing tool), cache, choice of
models and limits. Nothing of it can be reached from another one:
* app/auth.py finds the organisation of every request, and answers "not found" for a project of another one;
* `container_of` gives the shared services with the connections, cache and models of ONE organisation. Endpoints get it from
  app/api/deps.py, and everything that runs for a project from app/domain/project.py. Nothing else hands out services.

The organisation "default" was here before there were several. It runs the server: what it has not connected itself comes from backend/.env.
Every other one starts with no connection at all, and can never use those of the server.
"""
from __future__ import annotations

import dataclasses
import logging
import threading
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, object_session

from app.agent.runner import AgentRunner
from app.cache import ScopedCache
from app.config import Settings
from app.llm import added
from app.llm.config import ModelConfig
from app.llm.router import RoutingError
from app.models import DEFAULT_TENANT, Account, LLMCall, Tenant, TenantMember, Workspace
from app.secret_box import CannotRead, lock, unlock
from app.tools.factory import build_tool_registry

log = logging.getLogger("docgen.tenancy")

# What each connection consists of: {field: name in Settings}. The secret ones are only kept encrypted.
CONNECTIONS: dict[str, dict[str, str]] = {
    "jira": {"address": "jira_base_url", "email": "jira_email", "token": "jira_api_token"},
    "confluence": {"address": "confluence_base_url", "email": "confluence_email", "token": "confluence_api_token"},
    "github": {"token": "github_token"},
    "postman": {"token": "postman_api_key"},
    "tickets": {"name": "ticket_tool_name", "address": "ticket_tool_url", "header": "ticket_tool_header", "token": "ticket_tool_token",
                "body": "ticket_tool_body", "key": "ticket_tool_key", "link": "ticket_tool_link"},
}
SECRET = "token"
# Of the server, and nothing another organisation may use: what it is connected to, its repository, and hosts inside its network
_SERVER_ONLY = ("docs_repo", "docs_base_branch", "analysis_branch_policy")
_NO_HOSTS = ("swagger_private_hosts", "playwright_private_hosts")


class Limits(BaseModel):
    """None: no limit."""

    model_config = ConfigDict(extra="forbid")
    projects: int | None = Field(default=None, ge=0, le=100_000)
    people: int | None = Field(default=None, ge=1, le=100_000)
    tokens_month: int | None = Field(default=None, ge=0, le=10 ** 12)
    steps_at_once: int | None = Field(default=None, ge=1, le=1000)


class LimitReached(RoutingError):
    """Every step knows what to do when no model may be asked, so this is one of those."""


# ------------------------------------------------------------------ the services of one organisation

def settings_of(base: Settings, t: Tenant) -> Settings:
    new: dict = {}
    if not t.uses_server:
        for fields in CONNECTIONS.values():
            new |= {name: Settings.model_fields[name].default for name in fields.values()}
        new |= dict.fromkeys(_SERVER_ONLY) | dict.fromkeys(_NO_HOSTS, "") | {"public_hosts_only": True}
    if t.connections:
        try:
            tokens = unlock(base, t.id, t.secrets)
        except CannotRead as e:
            log.error("the tokens of the organisation %s cannot be read: %s", t.id, e)
            tokens = {}
        for kind, own in t.connections.items():
            if kind in CONNECTIONS:      # also when its token cannot be read: never half of one account and half of another
                new |= {name: tokens.get(kind) if field == SECRET else own.get(field) or Settings.model_fields[name].default for field, name in CONNECTIONS[kind].items()}
    return base.model_copy(update=new)


_lock = threading.Lock()


def container_of(c, t: Tenant):
    """The services with everything that is this organisation's own. They are kept until it changes."""
    root = c.root or c
    have = root.tenants.get(t.id)
    if have is not None and have.tenant_revision == t.revision:
        return have
    more = _added(root, t.id)
    if t.uses_server and not t.connections and t.models is None and not t.limits and not more:
        return root
    with _lock:
        have = root.tenants.get(t.id)
        if have is None or have.tenant_revision != t.revision:
            s = settings_of(root.settings, t)
            cache = root.cache if t.id == DEFAULT_TENANT else ScopedCache(root.cache, scope(t.id))
            tools = root.tools if t.uses_server and not t.connections else build_tool_registry(s, cache)
            limits = Limits(**(t.limits or {}))
            router = root.router
            if more:
                router = router.with_models(*added.merged(root.settings, router.config, router.providers, more))
            own = [m.alias for m in more if m.tenant_id]       # added for this organisation, so it needs no release
            router = router.limited(None if t.models is None else [*t.models, *own], lambda: _tokens_left(root, t.id, limits))
            runner = root.runner.with_services(router, cache)
            have = root.tenants[t.id] = dataclasses.replace(
                root, settings=s, cache=cache, tools=tools, router=router, runner=runner, agent=AgentRunner(runner, tools),
                jobs=root.jobs.of(t.id, limits.steps_at_once), root=root, tenant_id=t.id, tenant_revision=t.revision)
        return have


def _added(root, tenant_id: str) -> list:
    with root.session_factory() as db:
        return added.rows(db, tenant_id)


def offered(root, db: Session, tenant_id: str | None = None) -> dict[str, ModelConfig]:
    """Every model the platform can release: those of the file and those added in the app. With `tenant_id` also that organisation's own."""
    return added.merged(root.settings, root.router.config, root.router.providers, added.rows(db, tenant_id))[0].models


def container_for_id(c, db: Session, tenant_id: str):
    return container_of(c, db.get(Tenant, tenant_id))


def container_of_project(c, ws: Workspace):
    if db := object_session(ws):
        return container_for_id(c, db, ws.tenant_id)
    with c.session_factory() as db:
        return container_for_id(c, db, ws.tenant_id)


def scope(tenant_id: str) -> str:
    return f"org:{tenant_id}:"


# ------------------------------------------------------------------ connections

def set_connection(s: Settings, t: Tenant, kind: str, values: dict[str, str], token: str | None, actor: str) -> None:
    """`token` None: the one that is saved stays."""
    try:
        tokens = unlock(s, t.id, t.secrets)
    except CannotRead:
        if token is None:
            raise
        tokens = {}
    if token is not None:
        tokens = {**tokens, kind: token} if token else {k: v for k, v in tokens.items() if k != kind}
    t.secrets = lock(s, t.id, tokens)
    t.connections = {**(t.connections or {}), kind: {**values, "by": actor, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}}
    t.revision += 1


def drop_connection(s: Settings, t: Tenant, kind: str) -> None:
    try:
        t.secrets = lock(s, t.id, {k: v for k, v in unlock(s, t.id, t.secrets).items() if k != kind})
    except CannotRead:
        pass         # they stay unreadable; the connection is gone either way
    t.connections = {k: v for k, v in (t.connections or {}).items() if k != kind}
    t.revision += 1


# ------------------------------------------------------------------ people

def membership(db: Session, tenant_id: str, user: str) -> TenantMember | None:
    return db.get(TenantMember, (tenant_id, user))


def is_admin(db: Session, tenant_id: str, user: str) -> bool:
    m, a = membership(db, tenant_id, user), db.get(Account, user)
    return bool(m and m.is_admin and a and a.active)


# ------------------------------------------------------------------ limits

def month() -> datetime:
    return datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def tokens_this_month(db: Session, tenant_id: str) -> int:
    """Sent and written since the first of the month. Answers from the cache cost nothing and do not count."""
    start = month()
    t = db.get(Tenant, tenant_id)
    n = db.scalar(select(func.sum(func.coalesce(LLMCall.input_tokens, 0) + func.coalesce(LLMCall.output_tokens, 0)))
                  .where(LLMCall.tenant_id == tenant_id, LLMCall.at >= start, LLMCall.cache_hit.is_(False)))
    return int(n or 0) + int(((t.deleted_usage if t else None) or {}).get(f"{start:%Y-%m}", 0))


def _tokens_left(root, tenant_id: str, limits: Limits) -> None:
    """Asked before every request to a model."""
    if limits.tokens_month is None:
        return
    with root.session_factory() as db:
        if tokens_this_month(db, tenant_id) >= limits.tokens_month:
            raise LimitReached(f"Your organisation has used its {limits.tokens_month:,} tokens of this month. What is finished stays. Go on next month, "
                               "or ask the administrator of the platform for more.")


def room_for(db: Session, tenant_id: str, what: str) -> str | None:
    """Why one more project or person is not possible."""
    most = getattr(Limits(**(db.get(Tenant, tenant_id).limits or {})), what)
    model = {"projects": Workspace, "people": TenantMember}[what]
    if most is not None and db.scalar(select(func.count()).select_from(model).where(model.tenant_id == tenant_id)) >= most:
        return f"Your organisation may have {most} {what}, and has reached that. Ask the administrator of the platform for more."
    return None
