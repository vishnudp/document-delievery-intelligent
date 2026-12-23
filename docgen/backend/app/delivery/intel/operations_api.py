"""Records of the operations insights and the routes that write them: environments (with reservations and a health check), incidents
(with their confirmed root cause), service measures pushed by a monitoring tool, and the connectors Sentry and ServiceNow incidents.

Every write checks the permission and that the module is on, and is audited. Nothing here writes to another system: the health check
only reads the environment's address, and the connectors only read.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta

import httpx
from fastapi import Body, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.delivery import connectors, work
from app.delivery.api import project
from app.delivery.api_more import _gate, _see
from app.delivery.intel import operations_common as oc
from app.delivery.models import DiCodeChange, DiDeployment, DiEnvironment, DiIncident, DiServiceMeasure, DiWorkItem, utcnow
from app.pipeline.engine import audit
from app.roles import can

# ============================================================================ environments

class EnvIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    kind: str = Field(default="", pattern="^(|dev|qa|uat|staging|production|other)$")      # empty: guessed from the name
    position: int | None = Field(default=None, ge=0, le=1000)                             # None: guessed from the name
    url: str = Field(default="", max_length=500)
    owner: str = Field(default="", max_length=120)
    status: str = Field(default="available", pattern="^(available|degraded|down|maintenance)$")
    note: str = Field(default="", max_length=4000)


class ReserveIn(BaseModel):
    until: datetime | None = None                       # default: hours from now
    hours: float = Field(default=8, gt=0, le=24 * 30)
    reserved_for: str = Field(default="", max_length=300)


def env_view(e: DiEnvironment) -> dict:
    until = oc.aware(e.reserved_until)
    held = bool(e.reserved_by) and (until is None or until > utcnow())
    return {"id": e.id, "name": e.name, "kind": e.kind, "position": e.position, "url": e.url, "owner": e.owner, "status": e.status,
            "reserved_by": e.reserved_by, "reserved_until": oc.iso(until), "reserved_for": e.reserved_for, "reserved": held,
            "reservation_expired": bool(e.reserved_by) and not held, "note": e.note, "checked_at": oc.iso(e.checked_at), "updated_at": oc.iso(e.updated_at)}


def _env(db: Session, project_id: str, env_id: str) -> DiEnvironment:
    e = db.get(DiEnvironment, env_id)
    if e is None or e.project_id != project_id:
        raise HTTPException(404, "Environment not found.")
    return e


def _env_name(db: Session, tenant_id: str, project_id: str, name: str) -> str:
    allowed = oc.names(db, tenant_id, project_id)
    if name not in allowed:
        raise HTTPException(422, f"Environment is one of {', '.join(allowed)} (setting qa.environments). Add the name there first.")
    return name


def _url(url: str) -> str:
    url = url.strip()
    if url and not url.startswith(("https://", "http://")):
        raise HTTPException(422, "The address starts with https:// (or http://).")
    return url


def save_env(db: Session, tenant_id: str, project_id: str, actor: str, body: EnvIn, e: DiEnvironment | None = None) -> DiEnvironment:
    name = _env_name(db, tenant_id, project_id, body.name.strip())
    clash = db.scalar(select(DiEnvironment.id).where(DiEnvironment.project_id == project_id, DiEnvironment.name == name))
    if clash and (e is None or clash != e.id):
        raise HTTPException(409, f"There is an environment {name} already.")
    if e is None:
        e = DiEnvironment(tenant_id=tenant_id, project_id=project_id, name=name, created_by=actor)
        db.add(e)
    idx = oc.names(db, tenant_id, project_id).index(name)
    e.name, e.kind = name, body.kind or oc.guess_kind(name)
    e.position = body.position if body.position is not None else oc.guess_position(name, idx)
    e.url, e.owner, e.status, e.note = _url(body.url), body.owner.strip(), body.status, body.note
    db.flush()
    return e


@project.get("/environments")
def list_environments(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists the project's environments in order of promotion (development, QA, UAT, staging, production), with their address, owner,
    status, last health check and who holds them. Returns {environments, names (the setting qa.environments), missing (names not added yet)}."""
    ws = _see(db, c, ws_id, "environments")
    rows = sorted(db.scalars(select(DiEnvironment).where(DiEnvironment.project_id == ws.id)), key=lambda e: (e.position, e.name))
    allowed = oc.names(db, ws.tenant_id, ws.id)
    have = {e.name for e in rows}
    return {"environments": [env_view(e) for e in rows], "names": allowed, "missing": [n for n in allowed if n not in have]}


@project.post("/environments", status_code=201)
def add_environment(ws_id: str, body: EnvIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Adds an environment. Body: name (one of the setting qa.environments), kind (dev, qa, uat, staging, production or other; guessed from
    the name when empty), position (order of promotion; guessed when empty), url, owner, status and note. Returns the environment."""
    ws = _gate(db, c, ws_id, actor, "release_approve", "add environments", "environments")
    e = save_env(db, ws.tenant_id, ws.id, actor, body)
    audit(db, "di.environment.added", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, environment=e.name)
    db.commit()
    return env_view(e)


@project.post("/environments/sync", status_code=201)
def sync_environments(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Adds an environment for each name of the setting qa.environments that has none yet, with its kind and order of promotion guessed
    from the name (they can be changed afterwards). Returns {added: [names], environments: [...]}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "add the environments from the settings", "environments")
    have = set(db.scalars(select(DiEnvironment.name).where(DiEnvironment.project_id == ws.id)))
    added = []
    for i, n in enumerate(oc.names(db, ws.tenant_id, ws.id)):
        if n not in have:
            db.add(DiEnvironment(tenant_id=ws.tenant_id, project_id=ws.id, name=n, kind=oc.guess_kind(n), position=oc.guess_position(n, i), created_by=actor))
            added.append(n)
    db.flush()
    if added:
        audit(db, "di.environment.synced", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, added=added)
    db.commit()
    rows = sorted(db.scalars(select(DiEnvironment).where(DiEnvironment.project_id == ws.id)), key=lambda e: (e.position, e.name))
    return {"added": added, "environments": [env_view(e) for e in rows]}


@project.put("/environments/{env_id}")
def change_environment(ws_id: str, env_id: str, body: EnvIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                       actor: str = Depends(get_actor)):
    """Changes an environment. Body as for adding one. Returns the environment."""
    ws = _gate(db, c, ws_id, actor, "release_approve", "change environments", "environments")
    e = save_env(db, ws.tenant_id, ws.id, actor, body, _env(db, ws.id, env_id))
    audit(db, "di.environment.changed", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, environment=e.name, status=e.status)
    db.commit()
    return env_view(e)


@project.delete("/environments/{env_id}", status_code=204)
def delete_environment(ws_id: str, env_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Removes an environment from the list. Its deployments stay recorded. Returns 204 with no body."""
    ws = _gate(db, c, ws_id, actor, "release_approve", "remove environments", "environments")
    e = _env(db, ws.id, env_id)
    audit(db, "di.environment.removed", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, environment=e.name)
    db.delete(e)
    db.commit()
    return Response(status_code=204)


def _held_by_other(db: Session, ws_id: str, e: DiEnvironment, actor: str) -> None:
    until = oc.aware(e.reserved_until)
    if e.reserved_by and e.reserved_by != actor and (until is None or until > utcnow()) and "release_approve" not in can(db, ws_id, actor):
        raise HTTPException(409, f"{e.name} is held by {e.reserved_by}" + (f" until {until:%Y-%m-%d %H:%M} UTC" if until else "")
                                 + ". Ask them, or a release manager, to release it.")


@project.post("/environments/{env_id}/reserve")
def reserve_environment(ws_id: str, env_id: str, body: ReserveIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                        actor: str = Depends(get_actor)):
    """Reserves an environment for the person asking. Body: until (a time) or hours (from now, default 8), and reserved_for (what for).
    Refused (409) while someone else holds it and it has not expired, unless the person may approve releases. Returns the environment."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "reserve environments", "environments")
    e = _env(db, ws.id, env_id)
    _held_by_other(db, ws.id, e, actor)
    until = oc.aware(body.until) if body.until else utcnow() + timedelta(hours=body.hours)
    if until <= utcnow():
        raise HTTPException(422, "The reservation must end in the future.")
    before = e.reserved_by
    e.reserved_by, e.reserved_until, e.reserved_for = actor, until, body.reserved_for.strip()
    audit(db, "di.environment.reserved", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, environment=e.name, until=until.isoformat(),
          reserved_for=e.reserved_for, taken_from=before if before and before != actor else None)
    db.commit()
    return env_view(e)


@project.post("/environments/{env_id}/release")
def release_environment(ws_id: str, env_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Ends the reservation of an environment. Refused (409) when someone else holds it and it has not expired, unless the person
    may approve releases. Returns the environment."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "release environments", "environments")
    e = _env(db, ws.id, env_id)
    _held_by_other(db, ws.id, e, actor)
    before = e.reserved_by
    e.reserved_by, e.reserved_until, e.reserved_for = "", None, ""
    audit(db, "di.environment.released", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, environment=e.name, held_by=before)
    db.commit()
    return env_view(e)


SLOW_MS = 2000


async def probe(url: str) -> tuple[int | None, float, str]:
    """One GET of the address: (HTTP status or None, milliseconds, error). Separate so tests can put a made-up answer in."""
    t = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=5, follow_redirects=False) as client:
            r = await client.get(url)
        return r.status_code, round((time.monotonic() - t) * 1000), ""
    except httpx.HTTPError as e:
        return None, round((time.monotonic() - t) * 1000), type(e).__name__


@project.post("/environments/{env_id}/check")
async def check_environment(ws_id: str, env_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Checks the health of an environment now: one HTTP GET of its address (5 seconds at most). An answer below 500 in under 2 seconds
    is available, a slower one degraded, a 5xx answer or none down. Organisations that enter addresses themselves may only check public
    https:// addresses. Records the status and the time. Returns the environment and {check: {http_status, ms, error}}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "check environments", "environments")
    e = _env(db, ws.id, env_id)
    if not e.url:
        raise HTTPException(422, f"{e.name} has no address to check. Add it first.")
    from app import tenancy
    s = tenancy.container_of_project(c, ws).settings
    if s.public_hosts_only:
        from app.tools.factory import _public
        try:
            await _public(e.url)
        except ValueError as err:
            raise HTTPException(422, str(err)) from None
    status, ms, error = await probe(e.url)
    e.status = "down" if status is None or status >= 500 else "degraded" if ms >= SLOW_MS else "available"
    e.checked_at = utcnow()
    audit(db, "di.environment.checked", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, environment=e.name, status=e.status, http_status=status, ms=ms)
    db.commit()
    return {**env_view(e), "check": {"http_status": status, "ms": ms, "error": error}}


# ============================================================================ incidents

class IncidentIn(BaseModel):
    title: str = Field(min_length=3, max_length=500)
    key: str = Field(default="", max_length=60)                  # empty: INC-<n>
    kind: str = Field(default="incident", pattern="^(incident|error|performance)$")
    severity: str = Field(default="sev3", pattern="^sev[1-4]$")
    status: str = Field(default="open", pattern="^(open|investigating|resolved|closed)$")
    environment: str = Field(default="production", max_length=40)
    service: str = Field(default="", max_length=200)
    version: str = Field(default="", max_length=80)
    release_id: str | None = None
    started_at: datetime | None = None                           # default: now
    resolved_at: datetime | None = None
    occurrences: int = Field(default=1, ge=0, le=1_000_000_000)
    users_affected: int | None = Field(default=None, ge=0, le=1_000_000_000)
    item_keys: list[str] = Field(default_factory=list, max_length=50)
    description: str = Field(default="", max_length=20_000)
    url: str = Field(default="", max_length=500)


class CauseIn(BaseModel):
    kind: str = Field(pattern="^(deployment|code_change|work_item|other)$")
    ref: str = Field(default="", max_length=60)                  # the id of the deployment, code change or work item (or a work item key)
    note: str = Field(default="", max_length=4000)
    raise_bug: bool = False


def incident_view(i: DiIncident, bug_key: str | None = None) -> dict:
    return {"id": i.id, "key": i.key, "title": i.title, "kind": i.kind, "severity": i.severity, "status": i.status, "environment": i.environment,
            "service": i.service, "version": i.version, "release_id": i.release_id, "started_at": oc.iso(i.started_at), "resolved_at": oc.iso(i.resolved_at),
            "occurrences": i.occurrences, "users_affected": i.users_affected, "item_keys": i.item_keys or [], "cause": i.cause or {}, "bug_id": i.bug_id,
            "bug_key": bug_key, "description": i.description, "url": i.url, "source": i.source}


def _incident(db: Session, project_id: str, inc_id: str) -> DiIncident:
    i = db.get(DiIncident, inc_id)
    if i is None or i.project_id != project_id:
        raise HTTPException(404, "Incident not found.")
    return i


def next_incident_key(db: Session, project_id: str) -> str:
    keys = db.scalars(select(DiIncident.key).where(DiIncident.project_id == project_id, DiIncident.key.like("INC-%")))
    n = max((int(k[4:]) for k in keys if k[4:].isdigit()), default=0)
    return f"INC-{n + 1}"


def save_incident(db: Session, tenant_id: str, project_id: str, actor: str, body: IncidentIn, i: DiIncident | None = None) -> DiIncident:
    env = _env_name(db, tenant_id, project_id, body.environment.strip())
    if body.release_id:
        rel = work.period(db, project_id, body.release_id)
        if rel.kind != "release":
            raise HTTPException(422, "release_id must be a release.")
    key = body.key.strip() or (i.key if i else next_incident_key(db, project_id))
    clash = db.scalar(select(DiIncident.id).where(DiIncident.project_id == project_id, DiIncident.key == key))
    if clash and (i is None or clash != i.id):
        raise HTTPException(409, f"There is an incident {key} already.")
    started = oc.aware(body.started_at) or (oc.aware(i.started_at) if i else utcnow())
    resolved = oc.aware(body.resolved_at)
    if resolved and resolved < started:
        raise HTTPException(422, "The incident is resolved before it started.")
    if body.status in ("resolved", "closed") and not resolved:
        resolved = utcnow()
    if i is None:
        i = DiIncident(tenant_id=tenant_id, project_id=project_id, key=key, title=body.title, created_by=actor, source="manual")
        db.add(i)
    i.key, i.title, i.kind, i.severity, i.status, i.environment = key, body.title.strip(), body.kind, body.severity, body.status, env
    i.service, i.version, i.release_id, i.started_at, i.resolved_at = body.service.strip(), body.version.strip(), body.release_id or None, started, resolved
    i.occurrences, i.users_affected, i.description, i.url = body.occurrences, body.users_affected, body.description, body.url.strip()
    i.item_keys = [k.strip().upper() for k in body.item_keys if k.strip()]
    db.flush()
    return i


@project.get("/incidents")
def list_incidents(ws_id: str, status: str = "", severity: str = "", service: str = "", environment: str = "", kind: str = "", q: str = "",
                   limit: int = 200, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists incidents and error groups, newest first. Filters: status (open, investigating, resolved, closed; 'active' for open or
    investigating), severity (sev1…sev4), service, environment, kind (incident, error, performance), q (words in the key or title), limit
    (at most 1000). Returns {incidents: [...]}."""
    ws = _see(db, c, ws_id, "monitoring")
    s = select(DiIncident).where(DiIncident.project_id == ws.id)
    if status:
        s = s.where(DiIncident.status.in_(oc.OPEN_INCIDENT) if status == "active" else DiIncident.status == status)
    for col, v in ((DiIncident.severity, severity), (DiIncident.service, service), (DiIncident.environment, environment), (DiIncident.kind, kind)):
        if v:
            s = s.where(col == v)
    if q:
        s = s.where(DiIncident.title.ilike(f"%{q}%") | DiIncident.key.ilike(f"%{q}%"))
    rows = list(db.scalars(s.order_by(DiIncident.started_at.desc()).limit(max(1, min(limit, 1000)))))
    bugs = dict(db.execute(select(DiWorkItem.id, DiWorkItem.key).where(DiWorkItem.id.in_([r.bug_id for r in rows if r.bug_id]))).all()) if any(r.bug_id for r in rows) else {}
    return {"incidents": [incident_view(r, bugs.get(r.bug_id)) for r in rows]}


@project.post("/incidents", status_code=201)
def add_incident(ws_id: str, body: IncidentIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Records an incident or an error group. Body: title, key (unique in the project; INC-<n> when empty), kind (incident, error or
    performance), severity (sev1…sev4), status, environment (one of qa.environments), service, version, release_id, started_at,
    resolved_at, occurrences, users_affected, item_keys, description and url. Returns the incident."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "record incidents", "monitoring")
    i = save_incident(db, ws.tenant_id, ws.id, actor, body)
    audit(db, "di.incident.added", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, incident=i.key, severity=i.severity)
    db.commit()
    return incident_view(i)


@project.put("/incidents/{inc_id}")
def change_incident(ws_id: str, inc_id: str, body: IncidentIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                    actor: str = Depends(get_actor)):
    """Changes an incident. Body as for recording one (an empty key keeps the key). Resolving it without a time records now.
    Returns the incident."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "change incidents", "monitoring")
    i = save_incident(db, ws.tenant_id, ws.id, actor, body, _incident(db, ws.id, inc_id))
    audit(db, "di.incident.changed", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, incident=i.key, status=i.status, severity=i.severity)
    db.commit()
    return incident_view(i)


BUG_PRIORITY = {"sev1": "critical", "sev2": "high", "sev3": "medium", "sev4": "low"}


def _cause_title(db: Session, project_id: str, body: CauseIn) -> tuple[str, str]:
    """(id, a title) of what the cause points to; 404 when it is not in the project."""
    if body.kind == "other":
        return "", body.note.strip()[:200] or "Another cause"
    if not body.ref.strip():
        raise HTTPException(422, f"Name the {body.kind.replace('_', ' ')} (ref).")
    if body.kind == "deployment":
        d = db.get(DiDeployment, body.ref)
        if d is None or d.project_id != project_id:
            raise HTTPException(404, "Deployment not found.")
        return d.id, f"Deployment of {d.version or 'a version'} to {d.environment} on {d.deployed_at:%Y-%m-%d %H:%M}"
    if body.kind == "code_change":
        x = db.get(DiCodeChange, body.ref)
        if x is None or x.project_id != project_id:
            raise HTTPException(404, "Code change not found.")
        return x.id, f"{'PR' if x.kind == 'pull_request' else x.kind.replace('_', ' ')} {x.ref}: {x.title}".strip(" :")
    w = db.get(DiWorkItem, body.ref)
    if w is None:
        w = db.scalar(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.key == body.ref.strip().upper()))
    if w is None or w.project_id != project_id:
        raise HTTPException(404, "Work item not found.")
    return w.id, f"{w.key} {w.title}"


@project.post("/incidents/{inc_id}/cause")
def confirm_cause(ws_id: str, inc_id: str, body: CauseIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                  actor: str = Depends(get_actor)):
    """Confirms the root cause of an incident. Body: kind (deployment, code_change, work_item or other), ref (the id of that record; a work
    item may also be named by its key), note, and raise_bug (true: also add a bug work item for the fix, linked to the incident, unless it has
    one). Root cause intelligence then shows it as confirmed and uses it for similar incidents. Audited. Returns the incident."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "confirm root causes", "root_cause")
    i = _incident(db, ws.id, inc_id)
    ref, title = _cause_title(db, ws.id, body)
    i.cause = {"kind": body.kind, "ref": ref, "title": title, "by": actor, "at": utcnow().isoformat(timespec="seconds"), "note": body.note.strip()}
    bug_key = None
    if body.raise_bug and not i.bug_id:
        bug = work.create_item(db, ws.tenant_id, ws.id, ws.name, actor, work.ItemIn(
            title=f"Fix {i.key}: {i.title}"[:500], kind="bug", priority=BUG_PRIORITY.get(i.severity, "medium"), module=i.service[:120],
            description=f"Raised from incident {i.key} ({i.severity}, {i.environment}). Root cause: {title}." + (f"\n\n{body.note.strip()}" if body.note.strip() else "")))
        i.bug_id, bug_key = bug.id, bug.key
    elif i.bug_id:
        bug_key = db.scalar(select(DiWorkItem.key).where(DiWorkItem.id == i.bug_id))
    db.flush()
    audit(db, "di.incident.cause", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, incident=i.key, kind=body.kind, ref=ref, bug=bug_key)
    db.commit()
    return incident_view(i, bug_key)


# ============================================================================ service measures

METRICS = ("error_rate", "p95_ms", "availability", "throughput")


class MeasureIn(BaseModel):
    service: str = Field(min_length=1, max_length=200)
    metric: str = Field(pattern="^(error_rate|p95_ms|availability|throughput)$")
    value: float = Field(ge=0, le=1e12)
    environment: str = Field(default="production", max_length=40)
    measured_at: datetime | None = None                          # default: now
    source: str = Field(default="api", max_length=60)


def measure_view(m: DiServiceMeasure) -> dict:
    return {"id": m.id, "service": m.service, "environment": m.environment, "metric": m.metric, "value": m.value, "measured_at": oc.iso(m.measured_at),
            "source": m.source}


@project.post("/service-measures", status_code=201)
def add_service_measures(ws_id: str, body: MeasureIn | list[MeasureIn] = Body(...), db: Session = Depends(get_db), c: Container = Depends(get_container),
                         actor: str = Depends(get_actor)):
    """Records production figures of services, one or a list (up to 1000), so that any monitoring tool can push them.
    Each: service, metric (error_rate as a share 0–1, p95_ms in milliseconds, availability as a share 0–1, throughput per minute), value,
    environment (default production), measured_at (default now) and source. Example, from a scheduled job of the monitoring tool:

        curl -X POST https://<server>/api/projects/<project id>/delivery/service-measures \\
             -H 'Content-Type: application/json' -H 'Authorization: Bearer <token>' \\
             -d '[{"service": "auth-service", "metric": "p95_ms", "value": 640},
                  {"service": "auth-service", "metric": "availability", "value": 0.9991}]'

    Returns {added: n, measures: [...]}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "record service figures", "monitoring")
    rows = body if isinstance(body, list) else [body]
    if not rows or len(rows) > 1000:
        raise HTTPException(422, "Send 1 to 1000 figures.")
    allowed = oc.names(db, ws.tenant_id, ws.id)
    bad = sorted({r.environment for r in rows if r.environment not in allowed})
    if bad:
        raise HTTPException(422, f"Environment is one of {', '.join(allowed)} (setting qa.environments), not {', '.join(bad)}.")
    if any(r.metric in ("availability", "error_rate") and r.value > 1 for r in rows):
        raise HTTPException(422, "availability and error_rate are shares from 0 to 1 (0.995 for 99.5%).")
    out = []
    for r in rows:
        m = DiServiceMeasure(tenant_id=ws.tenant_id, project_id=ws.id, service=r.service.strip(), environment=r.environment, metric=r.metric,
                             value=r.value, measured_at=oc.aware(r.measured_at) or utcnow(), source=r.source)
        db.add(m)
        out.append(m)
    db.flush()
    audit(db, "di.service_measures.added", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, count=len(out),
          services=sorted({m.service for m in out})[:20])
    db.commit()
    return {"added": len(out), "measures": [measure_view(m) for m in out[:100]]}


@project.get("/service-measures")
def list_service_measures(ws_id: str, service: str = "", metric: str = "", environment: str = "", days: int = 14, limit: int = 500,
                          db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists production figures of services, newest first. Filters: service, metric, environment, days back (default 14), limit
    (at most 5000). Returns {measures: [...]}."""
    ws = _see(db, c, ws_id, "monitoring")
    s = select(DiServiceMeasure).where(DiServiceMeasure.project_id == ws.id,
                                       DiServiceMeasure.measured_at >= utcnow() - timedelta(days=max(1, min(days, 3650))))
    for col, v in ((DiServiceMeasure.service, service), (DiServiceMeasure.metric, metric), (DiServiceMeasure.environment, environment)):
        if v:
            s = s.where(col == v)
    rows = db.scalars(s.order_by(DiServiceMeasure.measured_at.desc()).limit(max(1, min(limit, 5000))))
    return {"measures": [measure_view(m) for m in rows]}


# ============================================================================ connectors: Sentry and ServiceNow incidents

def _production(db: Session, tenant_id: str, project_id: str) -> str:
    envs = oc.environments(db, tenant_id, project_id)
    return next((e.name for e in envs if e.kind == "production"), envs[-1].name if envs else "production")


def _upsert(db: Session, tenant_id: str, project_id: str, actor: str, source: str, rows: list[dict]) -> dict:
    keys = [r["key"] for r in rows]
    have = {i.key: i for i in db.scalars(select(DiIncident).where(DiIncident.project_id == project_id, DiIncident.key.in_(keys)))} if keys else {}
    added = updated = 0
    for r in rows:
        i = have.get(r["key"])
        if i is None:
            i = DiIncident(tenant_id=tenant_id, project_id=project_id, created_by=actor, source=source, **r)
            db.add(i)
            have[r["key"]] = i
            added += 1
        else:
            changed = False
            for k, v in r.items():
                if getattr(i, k) != v and not (k == "started_at" and oc.aware(i.started_at) == v) and not (k == "resolved_at" and oc.aware(i.resolved_at) == v):
                    setattr(i, k, v)
                    changed = True
            updated += changed
    db.flush()
    return {"added": added, "updated": updated, "unchanged": len(rows) - added - updated}


SENTRY_SEVERITY = {"fatal": "sev2", "error": "sev2", "warning": "sev3"}
SENTRY_STATUS = {"unresolved": "open", "resolved": "resolved", "ignored": "closed", "muted": "closed"}


def sentry_rows(data: dict, project_slug: str, env: str) -> list[dict]:
    out = []
    for x in data.get("issues") or []:
        tags = {t.get("key"): t.get("value") for t in x.get("tags") or [] if isinstance(t, dict)}
        proj = x.get("project") if isinstance(x.get("project"), dict) else {}
        status = SENTRY_STATUS.get(str(x.get("status") or "unresolved"), "open")
        rel = x.get("firstRelease") if isinstance(x.get("firstRelease"), dict) else {}
        out.append({"key": f"SENTRY-{x.get('id')}", "title": (x.get("title") or "Error")[:500], "kind": "error",
                    "severity": SENTRY_SEVERITY.get(str(x.get("level") or "error"), "sev4"), "status": status, "environment": env,
                    "service": str(x.get("service") or tags.get("service") or proj.get("slug") or project_slug)[:200],
                    "version": str(rel.get("version") or x.get("release") or "")[:80], "started_at": oc.parse_time(x.get("firstSeen")) or utcnow(),
                    "resolved_at": oc.parse_time(x.get("lastSeen")) if status in ("resolved", "closed") else None,
                    "occurrences": int(x.get("count") or 0), "users_affected": int(x.get("userCount") or 0),
                    "description": str(x.get("culprit") or "")[:20_000], "url": str(x.get("permalink") or "")[:500]})
    return out


def _apply_sentry(db: Session, tenant_id: str, project_id: str, actor: str, source, data: dict, mock: bool) -> dict:
    cfg = (source.defaults or {}).get("connector") or {}
    rows = sentry_rows(data, cfg.get("project", ""), _production(db, tenant_id, project_id))
    got = _upsert(db, tenant_id, project_id, actor, "sentry", rows)
    return {"incidents": got, "summary": f"Sentry: {len(rows)} error group(s); {got['added']} new, {got['updated']} updated."}


SNOW_STATUS = {"new": "open", "in progress": "investigating", "on hold": "investigating", "resolved": "resolved", "closed": "closed",
               "canceled": "closed", "cancelled": "closed"}


def _display(v) -> str:
    return str(v.get("display_value") or v.get("value") or "") if isinstance(v, dict) else str(v or "")


def snow_incident_rows(data: dict, env: str) -> list[dict]:
    out = []
    for x in data.get("records") or []:
        number = _display(x.get("number")).strip()
        if not number:
            continue
        pr = _display(x.get("priority")).strip()
        level = int(pr[0]) if pr[:1].isdigit() else 3
        status = SNOW_STATUS.get(_display(x.get("state")).strip().lower(), "open")
        started = oc.parse_time(_display(x.get("opened_at"))) or utcnow()
        resolved = oc.parse_time(_display(x.get("resolved_at")) or _display(x.get("closed_at")))
        out.append({"key": number[:60], "title": (_display(x.get("short_description")) or number)[:500], "kind": "incident",
                    "severity": f"sev{min(max(level, 1), 4)}", "status": status, "environment": env,
                    "service": (_display(x.get("cmdb_ci")) or _display(x.get("business_service")))[:200], "started_at": started,
                    "resolved_at": resolved if status in ("resolved", "closed") else None, "description": _display(x.get("description"))[:20_000]})
    return out


def _apply_snow(db: Session, tenant_id: str, project_id: str, actor: str, source, data: dict, mock: bool) -> dict:
    rows = snow_incident_rows(data, _production(db, tenant_id, project_id))
    got = _upsert(db, tenant_id, project_id, actor, "servicenow", rows)
    return {"incidents": got, "summary": f"ServiceNow: {len(rows)} incident(s); {got['added']} new, {got['updated']} updated."}


connectors.register_kind(connectors.Kind(
    kind="sentry", title="Sentry (production errors)", tool="sentry.issues", needs=("project",), brings="incidents",
    args=lambda cfg: {"project": cfg["project"], "limit": 100}, count=lambda d: len(d.get("issues") or []), apply=_apply_sentry,
    hint="Error groups of the last 14 days become incidents of kind error (SENTRY-<id>), updated on every pull.",
    fields={"project": "Sentry project slug, for example learner-portal"}, integration="incidents"))
connectors.register_kind(connectors.Kind(
    kind="servicenow_incidents", title="ServiceNow incidents", tool="servicenow.records", needs=(), brings="incidents",
    args=lambda cfg: {"table": "incident", "query": cfg.get("query") or "", "limit": 200},
    count=lambda d: len(d.get("records") or []), apply=_apply_snow,
    hint="Incidents become incident records (key = the ServiceNow number), with severity from the priority; updated on every pull.",
    fields={"query": "Optional encoded query, for example assignment_group=Learning Platform^active=true"}, integration="servicenow"))
