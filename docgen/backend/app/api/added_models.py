"""Adding models in the app: by the platform, for all organisations or one, and by an organisation with a key of its own (app/llm/added.py)."""
from __future__ import annotations

import asyncio
import re
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_tenant_id, organisation_admin, platform_admin
from app.domain.swagger import check_address
from app.llm import added
from app.llm.providers import PROVIDER_TYPES
from app.models import AddedModel, Tenant
from app.pipeline import engine
from app.secret_box import lock
from app.tenancy import offered

platform = APIRouter(prefix="/api/platform/models", tags=["models"], dependencies=[Depends(platform_admin)])
organisation = APIRouter(prefix="/api/organisation/models", tags=["models"], dependencies=[Depends(organisation_admin)])


class ModelIn(BaseModel):
    kind: Literal["ollama", "own", "openai", "anthropic"]
    model: str = Field(min_length=1, max_length=200)
    alias: str = Field(default="", max_length=80)          # the name people see. Empty: made from the model
    address: str = Field(default="", max_length=500)
    token: str = Field(default="", max_length=2000)
    context_window: int | None = Field(default=None, ge=2048, le=2_000_000)


class PlatformModelIn(ModelIn):
    tenant_id: str | None = None         # only for this organisation


def _root(request: Request):
    return request.app.state.container


def _out(r: AddedModel) -> dict:
    return {"id": r.id, "tenant_id": r.tenant_id, "alias": r.alias, "kind": r.kind, "model": r.model, "address": r.address, "locality": "local" if r.kind in ("ollama", "own") else "online",
            "has_key": bool(r.secret), "by_platform": r.by_platform, "created_by": r.created_by, "created_at": r.created_at}


def _ollama(request: Request) -> added.Ollama:
    c = _root(request)
    name = added.ollama_name(c.router.config)
    if name is None:
        raise HTTPException(409, "Ollama is not set up on this server.")
    return added.Ollama(c.router.config.providers[name].base_url, getattr(request.app.state, "ollama_transport", None))


def _alias(db: Session, root, body: ModelIn, tenant_id: str | None) -> str:
    alias = " ".join((body.alias or body.model.split("/")[-1]).split())
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._:()-]{1,79}", alias):
        raise HTTPException(422, "Use 2 to 80 letters, digits, spaces or . _ : ( ) - for the name.")
    if alias.lower() in {a.lower() for a in offered(root, db, tenant_id)}:
        raise HTTPException(409, f"There is a model called {alias} already. Choose another name.")
    if tenant_id is None and db.scalar(select(AddedModel.id).where(func.lower(AddedModel.alias) == alias.lower())):
        raise HTTPException(409, f"An organisation has a model of its own called {alias}. Choose another name.")
    return alias


async def _add(db: Session, request: Request, body: ModelIn, tenant_id: str | None, by_platform: bool, actor: str) -> AddedModel:
    root = _root(request)
    r = AddedModel(tenant_id=tenant_id, alias=_alias(db, root, body, tenant_id), kind=body.kind, model=body.model.strip(), address=body.address.strip().rstrip("/"), by_platform=by_platform, created_by=actor)
    token = body.token.strip()
    if not token.isprintable() or " " in token:
        raise HTTPException(422, "The key must be one line without spaces.")
    r.context_window = body.context_window or (32768 if body.kind == "own" else 128_000)
    try:
        if body.kind == "ollama":
            if not added.NAME.fullmatch(r.model):
                raise ValueError("This is not a name of a model in Ollama, for example qwen3:8b.")
            r.address, token = "", ""
            about = await _ollama(request).about(r.model)
            r.context_window, r.thinks = body.context_window or about["context_window"], about["thinks"]
        elif body.kind == "own":
            await added.check_own_server(r.address)
        else:
            if not token:
                raise ValueError("Enter the key of the service.")
            if body.kind == "anthropic":
                r.address = added.ANTHROPIC
            if not r.address.startswith("https://"):
                raise ValueError("The address must start with https://, for example https://api.openai.com/v1.")
            if not by_platform:
                await check_address(r.address, setting=None, instead=" Use an address that is reachable from the internet.")
        db.add(r)
        db.flush()
        r.secret = lock(root.settings, added.owner(r.id), {"token": token} if token else {})
        if body.kind != "ollama":        # a local model would have to be loaded first, which takes the memory from a step that runs
            m, p = added.describe(root.settings, root.router.config, r)
            await added.try_out(PROVIDER_TYPES[p.type](p), m)
    except ValueError as e:
        db.rollback()
        raise HTTPException(422, str(e)) from e
    except httpx.HTTPError as e:
        db.rollback()
        raise HTTPException(502, "Ollama on this server does not answer. Check that it runs.") from e
    _changed(db, tenant_id)
    engine.audit(db, "model.added", tenant_id=tenant_id, actor=actor, name=r.alias, model=r.model, address=r.address)
    db.commit()
    return r


def _changed(db: Session, tenant_id: str | None) -> None:
    """The services of these organisations are made again at their next request."""
    q = update(Tenant).values(revision=Tenant.revision + 1)
    db.execute(q.where(Tenant.id == tenant_id) if tenant_id else q)


def _remove(db: Session, r: AddedModel, actor: str) -> dict:
    """Projects that chose it go back to the automatic choice. A step that runs now finishes with it."""
    if r.tenant_id is None:
        for t in db.scalars(select(Tenant)):
            if r.alias in (t.models or []):
                t.models = [a for a in t.models if a != r.alias]
    db.flush()
    _changed(db, r.tenant_id)
    engine.audit(db, "model.removed", tenant_id=r.tenant_id, actor=actor, name=r.alias, model=r.model)
    db.delete(r)
    db.commit()
    return {"removed": r.alias}


# ------------------------------------------------------------------ the platform

def _downloads(request: Request) -> dict[str, dict]:
    if not hasattr(request.app.state, "downloads"):
        request.app.state.downloads = {}
    return request.app.state.downloads


def _state(name: str, d: dict) -> dict:
    done, total = (sum(p[i] for p in d["parts"].values()) for i in (0, 1))
    return {"name": name, "status": d["status"], "running": d["running"], "finished": d["finished"], "error": d["error"], "done": done, "total": total}


@platform.get("")
async def models(request: Request, db: Session = Depends(get_db)):
    """What can be released, what was added, and what Ollama has on this server."""
    root = _root(request)
    problem, here = None, []
    try:
        here = await _ollama(request).installed()
    except HTTPException as e:
        problem = e.detail
    except httpx.HTTPError:
        problem = "Ollama on this server does not answer."
    names = {m["name"] for m in here} | {m["name"].removesuffix(":latest") for m in here}
    local = added.ollama_name(root.router.config)
    return {"models": [{"alias": a, "model": m.model, "locality": m.locality, "installed": (m.model in names) if m.provider == local and problem is None else None}
                       for a, m in offered(root, db).items() if m.configured],
            "added": [_out(r) for r in db.scalars(select(AddedModel).where(AddedModel.by_platform.is_(True)).order_by(AddedModel.created_at))],
            "installed": here, "problem": problem, "downloads": [_state(n, d) for n, d in _downloads(request).items()]}


@platform.post("", status_code=201)
async def add(body: PlatformModelIn, request: Request, db: Session = Depends(get_db), actor: str = Depends(platform_admin)):
    """Adds a model for the whole platform, or for one organisation when `tenant_id` is set (platform administrators only). Body: `kind` (ollama,
    own, openai or anthropic), `model`, optional `alias` (the name people see), `address`, `token` (API key, stored encrypted) and
    `context_window`. Online and own-server models are tried out once before they are saved. Returns the added model (id, alias, kind, model,
    address, locality, has_key, by_platform, created_by, created_at).
    """
    if body.tenant_id is not None and db.get(Tenant, body.tenant_id) is None:
        raise HTTPException(404, "Organisation not found.")
    return _out(await _add(db, request, body, body.tenant_id, True, actor))


@platform.delete("/{model_id}")
def remove(model_id: str, db: Session = Depends(get_db), actor: str = Depends(platform_admin)):
    """Removes a model that the platform added. Organisations that offered it fall back to the automatic choice; a step that is running finishes
    with it. Returns `removed` with the model's alias.
    """
    r = db.get(AddedModel, model_id)
    if r is None or not r.by_platform:
        raise HTTPException(404, "Model not found.")
    return _remove(db, r, actor)


class DownloadIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)


@platform.post("/downloads", status_code=202)
async def download(body: DownloadIn, request: Request, db: Session = Depends(get_db), actor: str = Depends(platform_admin)):
    """Ollama fetches it from its library. Steps go on meanwhile."""
    name, all_ = body.name.strip(), _downloads(request)
    if not added.NAME.fullmatch(name):
        raise HTTPException(422, "This is not a name of a model in Ollama, for example qwen3:8b.")
    if any(d["running"] for d in all_.values()):
        raise HTTPException(409, "Another model is being downloaded. Wait until it has finished, or stop it.")
    ollama = _ollama(request)
    d = all_[name] = {"status": "starting", "running": True, "finished": False, "error": None, "parts": {}}
    d["task"] = asyncio.create_task(ollama.download(name, d))
    engine.audit(db, "model.downloaded", actor=actor, name=name)
    db.commit()
    return _state(name, d)


@platform.post("/downloads/stop")
async def stop(body: DownloadIn, request: Request):
    """Ollama keeps what it has, so a later start goes on there."""
    if d := _downloads(request).pop(body.name.strip(), None):
        d["task"].cancel()
    return {"stopped": True}


# ------------------------------------------------------------------ an organisation

@organisation.get("")
def own(db: Session = Depends(get_db), tid: str = Depends(get_tenant_id)):
    """Lists the models that the current organisation can use from its own additions, including those the platform added only for it. Returns
    `added`, a list of models (id, alias, kind, model, locality, has_key, by_platform, created_at).
    """
    return {"added": [_out(r) for r in db.scalars(select(AddedModel).where(AddedModel.tenant_id == tid).order_by(AddedModel.created_at))]}


@organisation.post("", status_code=201)
async def add_own(body: ModelIn, request: Request, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Adds an online model (kind openai or anthropic) with the organisation's own API key (organisation administrators only). Body: `kind`,
    `model`, optional `alias`, `address` (must be https and reachable from the internet), `token` and `context_window`. The model is tried out
    once before it is saved; the key is stored encrypted. Returns the added model.
    """
    if body.kind in ("ollama", "own"):       # it would use the server, or open addresses in its network
        raise HTTPException(403, "Only an administrator of the platform adds models on the server. You can add an online service with a key of your own.")
    return _out(await _add(db, request, body, tid, False, actor))


@organisation.delete("/{model_id}")
def remove_own(model_id: str, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Removes a model that the organisation added itself. Models given by the platform cannot be removed here (403). Returns `removed` with the
    model's alias.
    """
    r = db.get(AddedModel, model_id)
    if r is None or r.tenant_id != tid:
        raise HTTPException(404, "Model not found.")
    if r.by_platform:
        raise HTTPException(403, "The platform gave you this model. Its administrator can take it away.")
    return _remove(db, r, actor)
