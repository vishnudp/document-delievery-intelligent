"""Runs agents: one at a time, after each other in a workflow, or several at once. Every run is stored with its input and output.

Before an agent runs, its module must be on for the project (app/delivery/modules.py). If it is not, the run is recorded as skipped
with the reason, and nothing else happens: a switched-off module runs no job, whoever or whatever asked.
Proposals in a result go to the register (app/delivery/governance.py) under the agent's name; the agent itself changes nothing.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

import app.delivery.agents  # noqa: F401  (registers the agents)
import app.delivery.test_progress  # noqa: F401  (registers daily test progress, which lives with its module)
import app.delivery.work  # noqa: F401  (registers the actions of native work)
from app.delivery import governance, modules
from app.delivery.agents.base import AGENTS, AgentContext
from app.delivery.models import DiAgentRun, DiDecision, utcnow
from app.pipeline.engine import audit

log = logging.getLogger("docgen.delivery")


def _hash(x) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, default=str).encode()).hexdigest()


def prepare(db: Session, settings, tenant_id: str, project_id: str, key: str, params: dict | None, actor: str, trigger: str = "user",
            workflow_run_id: str | None = None) -> DiAgentRun:
    """Check and record a run. Raises 404/422 for an unknown agent or wrong input; a module that is off gives a skipped run."""
    agent = AGENTS.get(key)
    if agent is None:
        raise HTTPException(404, f"There is no agent called {key}.")
    try:
        p = agent.Params.model_validate(params or {})
    except ValidationError as e:
        raise HTTPException(422, "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())) from e
    clean = p.model_dump(mode="json")
    run = DiAgentRun(tenant_id=tenant_id, project_id=project_id, agent=key, trigger=trigger, requested_by=actor, input=clean,
                     input_hash=_hash(clean), workflow_run_id=workflow_run_id)
    s = modules.state(db, settings, tenant_id, project_id, agent.module)
    if not s.on:
        run.status, run.error, run.finished_at = "skipped", s.reason, utcnow()
    db.add(run)
    db.flush()
    audit(db, "di.agent.skipped" if run.status == "skipped" else "di.agent.queued", tenant_id=tenant_id, workspace_id=project_id, actor=actor,
          agent=key, run=run.id, **({"reason": s.reason} if not s.on else {}))
    return run


async def execute(db: Session, settings, run: DiAgentRun) -> DiAgentRun:
    """Carry out a prepared run, with its timeout and retries. Commits each change of state."""
    if run.status != "queued":
        return run
    agent = AGENTS[run.agent]
    params = agent.Params.model_validate(run.input)
    run.status, run.started_at = "running", utcnow()
    db.commit()
    ctx = AgentContext(db, settings, run.tenant_id, run.project_id, run.requested_by, run.trigger)
    result, error = None, None
    while run.attempts < agent.max_attempts:
        run.attempts += 1
        try:
            result = await asyncio.wait_for(agent.run(ctx, params), timeout=agent.timeout_s)
            break
        except asyncio.TimeoutError:
            error = f"It took longer than {agent.timeout_s:g} seconds."
            run.status = "timed_out"
        except Exception as e:     # an agent's fault must not stop the server or the workflow
            db.rollback()
            log.exception("agent %s failed (attempt %d)", run.agent, run.attempts)
            error = f"{type(e).__name__}: {e}"
            run.status = "failed"
    if result is None:
        run.error, run.finished_at = error, utcnow()
        if run.status == "running":
            run.status = "failed"
        audit(db, "di.agent.failed", tenant_id=run.tenant_id, workspace_id=run.project_id, actor=run.requested_by, agent=run.agent, run=run.id, error=error)
        db.commit()
        return run
    out = result.model_dump(mode="json")
    out["decisions"] = _propose(db, run, result.proposals)
    run.output, run.status, run.finished_at, run.error = out, "succeeded", utcnow(), None
    audit(db, "di.agent.succeeded", tenant_id=run.tenant_id, workspace_id=run.project_id, actor=run.requested_by, agent=run.agent, run=run.id,
          proposals=len(out["decisions"]))
    db.commit()
    return run


def _propose(db: Session, run: DiAgentRun, proposals) -> list[str]:
    """Each proposal once: an open decision of the same agent with the same content is not proposed again."""
    ids = []
    origin = f"agent:{run.agent}"
    for p in proposals:
        fp = governance.fingerprint(governance._clean(governance.ACTIONS[p.action], p.payload)) if p.action in governance.ACTIONS else None
        if fp is None:
            log.warning("agent %s proposed the unknown action %s", run.agent, p.action)
            continue
        same = db.scalar(select(DiDecision.id).where(DiDecision.project_id == run.project_id, DiDecision.origin == origin,
                                                     DiDecision.fingerprint == fp, DiDecision.status.in_(governance.OPEN)))
        if same:
            ids.append(same)
            continue
        d = governance.propose(db, run.tenant_id, run.project_id, p.action, p.payload, actor=origin, title=p.title, summary=p.summary,
                               origin=origin, options=p.options, evidence=[e.model_dump() for e in p.evidence], risk=p.risk,
                               recommendation={"text": p.summary, "by": origin, "ai_generated": False, "run": run.id})
        ids.append(d.id)
    return ids


async def run_now(db: Session, settings, tenant_id: str, project_id: str, key: str, params: dict | None, actor: str, trigger: str = "user",
                  workflow_run_id: str | None = None) -> DiAgentRun:
    run = prepare(db, settings, tenant_id, project_id, key, params, actor, trigger, workflow_run_id)
    db.commit()
    return await execute(db, settings, run)


async def run_many(session_factory, settings, tenant_id: str, project_id: str, keys: list[str], actor: str, trigger: str = "user") -> list[str]:
    """Several agents at the same time, each with its own session, so one failure does not touch the others."""
    async def one(k: str) -> str:
        with session_factory() as db:
            return (await run_now(db, settings, tenant_id, project_id, k, {}, actor, trigger)).id
    return list(await asyncio.gather(*(one(k) for k in keys)))


def recover_interrupted(db: Session) -> int:
    """At start: runs that were going on when the server stopped are failed, and can be started again."""
    res = db.execute(update(DiAgentRun).where(DiAgentRun.status.in_(("queued", "running"))).values(status="failed", error="The server stopped during the run.",
                                                                                                    finished_at=utcnow()))
    return res.rowcount or 0


def view(r: DiAgentRun, full: bool = True) -> dict:
    agent = AGENTS.get(r.agent)
    out = {"id": r.id, "agent": r.agent, "title": agent.title if agent else r.agent, "status": r.status, "trigger": r.trigger, "requested_by": r.requested_by,
           "input": r.input, "error": r.error, "attempts": r.attempts, "workflow_run_id": r.workflow_run_id, "created_at": r.created_at.isoformat(),
           "started_at": r.started_at.isoformat() if r.started_at else None, "finished_at": r.finished_at.isoformat() if r.finished_at else None}
    if full:
        out["output"] = r.output
    elif r.output:
        out["summary"] = r.output.get("summary")
    return out
