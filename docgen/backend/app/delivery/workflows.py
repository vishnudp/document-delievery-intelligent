"""Workflows as data: steps that run agents, check a result, or wait for a person.

A template is a list of steps. A run copies the steps, so a later change of the template does not change it.
* agent     : run an agent; its metrics go into the run's context.
* condition : compare a metric of the context; when it does not hold, stop, or ask a person whether to go on.
* approval  : a decision in the register (action workflow.continue). The run waits; approve goes on, reject stops it.
* action    : propose a governed action (for example period.close) in the register. The run waits for the decision; when it is
              approved the action is carried out and the run goes on, rejected stops it.

A step's params or payload may say "$sprint", "$quarter", "$release" or "$period": the workflow then asks for that period when it
is started, and every placeholder is replaced by it in the run's own copy of the steps.

The built-in templates follow the usual cadence of Scrum and SAFe-like delivery:
  quarter planning  -> sprint planning -> (the sprint) -> sprint review -> ... -> quarter closure (with estimation review)

A workflow runs only when its module is on and it is not switched off (setting workflows.disabled). Scheduled and event triggers
use the same `start`, so they are refused in the same way.
"""
from __future__ import annotations

import logging
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import config, governance, modules, orchestrator
from app.delivery.agents.base import AGENTS
from app.delivery.models import DiDecision, DiWorkflowRun, DiWorkflowTemplate, utcnow
from app.pipeline.engine import audit

log = logging.getLogger("docgen.delivery")


class AgentStep(BaseModel):
    type: Literal["agent"]
    agent: str
    title: str = ""
    params: dict = Field(default_factory=dict)


class ConditionStep(BaseModel):
    type: Literal["condition"]
    metric: str
    op: Literal[">=", ">", "<=", "<", "==", "exists"]
    value: float | None = None
    otherwise: Literal["stop", "ask"] = "ask"
    title: str = ""


class ApprovalStep(BaseModel):
    type: Literal["approval"]
    title: str = Field(min_length=1, max_length=300)
    summary: str = ""
    risk: str = "medium"


class ActionStep(BaseModel):
    type: Literal["action"]
    action: str
    title: str = Field(min_length=1, max_length=300)
    summary: str = ""
    payload: dict = Field(default_factory=dict)


Step = AgentStep | ConditionStep | ApprovalStep | ActionStep
PLACEHOLDERS = {"$sprint": ("sprint", "phase"), "$quarter": ("quarter",), "$release": ("release",), "$period": ("sprint", "phase", "quarter", "release", "milestone")}
STEPS = TypeAdapter(list[Step])

BUILTIN = [
    ("data_health_review", "Data health review", "delivery",
     "Check the project's data, ask a person to go on when it is poor, and record the decision.",
     [{"type": "agent", "agent": "data_health", "title": "Check the data", "params": {"propose": True}},
      {"type": "condition", "metric": "data_health.score", "op": ">=", "value": 0.7, "otherwise": "ask", "title": "Is the data good enough?"},
      {"type": "approval", "title": "Accept the data as the basis for this period's analyses",
       "summary": "Approving records that the data was reviewed. Rejecting stops the workflow."}]),
    ("quarter_planning", "Quarter planning (PI planning)", "delivery",
     "Before a quarter: check the data, check that every epic has a T-shirt size and that the sized work fits the capacity of the "
     "quarter's sprints, then commit the quarter plan.",
     [{"type": "agent", "agent": "data_health", "title": "Check the project's data", "params": {"propose": False}},
      {"type": "condition", "metric": "data_health.score", "op": ">=", "value": 0.6, "otherwise": "ask", "title": "Is the data good enough to plan on?"},
      {"type": "agent", "agent": "plan_check", "title": "Size against capacity", "params": {"period_id": "$quarter"}},
      {"type": "condition", "metric": "plan.estimated_share", "op": ">=", "value": 0.8, "otherwise": "ask", "title": "Are the epics sized?"},
      {"type": "condition", "metric": "plan.load", "op": "<=", "value": 1.0, "otherwise": "ask", "title": "Does the sized work fit the capacity?"},
      {"type": "approval", "title": "Commit the quarter plan: its epics, their sizes and the sprints",
       "summary": "Approving records the plan the quarter is measured against. Rejecting stops the workflow; change the plan and start it again.",
       "risk": "high"}]),
    ("sprint_planning", "Sprint planning", "delivery",
     "Before a sprint: check that the stories are estimated and that the committed hours fit the sprint's capacity, then commit the sprint backlog.",
     [{"type": "agent", "agent": "plan_check", "title": "Estimates against capacity", "params": {"period_id": "$sprint"}},
      {"type": "condition", "metric": "plan.estimated_share", "op": ">=", "value": 0.9, "otherwise": "ask", "title": "Is the sprint backlog estimated?"},
      {"type": "condition", "metric": "plan.load", "op": "<=", "value": 1.0, "otherwise": "ask", "title": "Does it fit the capacity?"},
      {"type": "approval", "title": "Commit the sprint backlog and its goal",
       "summary": "Approving records what the team committed to. From now on, changes to the sprint go through Change scope."}]),
    ("sprint_review", "Sprint review and closing", "delivery",
     "After a sprint: what was done of what was committed, what spilled over and what came in unplanned, effort against estimate; "
     "then close the sprint, with its open items going back to the backlog.",
     [{"type": "agent", "agent": "delivery_review", "title": "Done, spill-over and effort", "params": {"period_id": "$sprint"}},
      {"type": "condition", "metric": "review.done_without_effort", "op": "<=", "value": 0, "otherwise": "ask", "title": "Is the effort of done work recorded?"},
      {"type": "condition", "metric": "review.completion", "op": ">=", "value": 0.8, "otherwise": "ask", "title": "Was most of the commitment done?"},
      {"type": "action", "action": "period.close", "title": "Close the sprint", "payload": {"period_id": "$sprint"},
       "summary": "Closing keeps the sprint's figures as they are. Items that are not done go back to the backlog (no sprint)."}]),
    ("quarter_closure", "Quarter closure with estimation review", "estimation",
     "After a quarter: review delivery and estimation, propose calibrating the T-shirt sizes when finished work says they are off, "
     "accept the figures and close the quarter.",
     [{"type": "agent", "agent": "delivery_review", "title": "Done, spill-over and effort of the quarter", "params": {"period_id": "$quarter"}},
      {"type": "agent", "agent": "estimation_review", "title": "Estimate against actual by size", "params": {"period_id": "$quarter"}},
      {"type": "condition", "metric": "estimation.sample", "op": ">=", "value": 8, "otherwise": "ask", "title": "Enough finished work to learn from?"},
      {"type": "approval", "title": "Accept the quarter's delivery and estimation figures",
       "summary": "Approving records the figures as reviewed. A calibration of the sizes, if proposed, is a separate decision in the register.",
       "risk": "high"},
      {"type": "action", "action": "period.close", "title": "Close the quarter", "payload": {"period_id": "$quarter"},
       "summary": "Closing keeps the quarter's figures. Open items lose their quarter and are planned again."}]),
    ("estimation_review", "Estimation review", "estimation",
     "Any time: compare finished work by T-shirt size with the sizing table, see development against QA effort, and propose a calibration.",
     [{"type": "agent", "agent": "estimation_review", "title": "Estimate against actual by size", "params": {}},
      {"type": "condition", "metric": "estimation.accuracy", "op": "exists", "otherwise": "stop", "title": "Is there finished, estimated work with effort?"},
      {"type": "approval", "title": "Accept the estimation review",
       "summary": "Approving records that the figures were looked at. A proposed calibration is decided separately by someone who may approve estimation."}]),
]

config.register(config.Key("workflows.disabled", "Workflows that are switched off", "list", [], ("platform", "tenant", "business_unit", "project"),
                           "Workflows", help="Keys of workflows that may not run here.", allow_empty=True))
governance.register(governance.Action("workflow.continue", "Let a workflow go on", "delivery", "delivery_approve", None, None, risk="medium", always_approval=True))


def check_steps(steps: list) -> list[dict]:
    try:
        parsed = STEPS.validate_python(steps)
    except ValidationError as e:
        raise HTTPException(422, "; ".join(f"step {'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:5])) from e
    if not parsed or len(parsed) > 50:
        raise HTTPException(422, "A workflow has 1 to 50 steps.")
    for s in parsed:
        if isinstance(s, AgentStep) and s.agent not in AGENTS:
            raise HTTPException(422, f"There is no agent called {s.agent}.")
        if isinstance(s, ConditionStep) and s.op != "exists" and s.value is None:
            raise HTTPException(422, f"The condition on {s.metric} needs a value.")
        if isinstance(s, ActionStep) and (s.action not in governance.ACTIONS or s.action == "workflow.continue"):
            raise HTTPException(422, f"There is no action called {s.action} that a workflow can propose.")
    parsed_dump = [s.model_dump() for s in parsed]
    if len(set(_placeholders(parsed_dump))) > 1:
        raise HTTPException(422, "A workflow can ask for one period only.")
    return parsed_dump


def _placeholders(x) -> list[str]:
    if isinstance(x, str):
        return [x] if x in PLACEHOLDERS else []
    if isinstance(x, dict):
        return [p for v in x.values() for p in _placeholders(v)]
    if isinstance(x, list):
        return [p for v in x for p in _placeholders(v)]
    return []


def asks(steps: list) -> str | None:
    """The period a workflow asks for when it is started: "$sprint", "$quarter", ... or None."""
    found = _placeholders(steps)
    return found[0] if found else None


def _fill(x, pid: str):
    if isinstance(x, str):
        return pid if x in PLACEHOLDERS else x
    if isinstance(x, dict):
        return {k: _fill(v, pid) for k, v in x.items()}
    if isinstance(x, list):
        return [_fill(v, pid) for v in x]
    return x


def ensure_builtin(db: Session) -> None:
    have = {t.key: t for t in db.scalars(select(DiWorkflowTemplate).where(DiWorkflowTemplate.tenant_id.is_(None)))}
    for key, title, module, desc, steps in BUILTIN:
        clean = check_steps(steps)
        if key not in have:
            db.add(DiWorkflowTemplate(tenant_id=None, key=key, title=title, module=module, description=desc, steps=clean))
        elif (have[key].steps, have[key].title, have[key].description, have[key].module) != (clean, title, desc, module):
            t = have[key]          # a newer version of the app ships a newer template; runs keep their own copy
            t.steps, t.title, t.description, t.module, t.version = clean, title, desc, module, t.version + 1
    db.flush()


def templates(db: Session, tenant_id: str) -> list[DiWorkflowTemplate]:
    ensure_builtin(db)
    rows = list(db.scalars(select(DiWorkflowTemplate).where((DiWorkflowTemplate.tenant_id == tenant_id) | DiWorkflowTemplate.tenant_id.is_(None))))
    own = {r.key for r in rows if r.tenant_id}
    return [r for r in rows if r.tenant_id or r.key not in own]        # an organisation's own template replaces the platform's of the same key


def template(db: Session, tenant_id: str, key: str) -> DiWorkflowTemplate:
    t = next((t for t in templates(db, tenant_id) if t.key == key), None)
    if t is None:
        raise HTTPException(404, "Workflow not found.")
    return t


def save_template(db: Session, tenant_id: str, actor: str, key: str, title: str, description: str, module: str, steps: list, active: bool) -> DiWorkflowTemplate:
    if module not in modules.BY_KEY:
        raise HTTPException(422, f"There is no module called {module}.")
    clean = check_steps(steps)
    t = db.scalar(select(DiWorkflowTemplate).where(DiWorkflowTemplate.tenant_id == tenant_id, DiWorkflowTemplate.key == key))
    if t is None:
        t = DiWorkflowTemplate(tenant_id=tenant_id, key=key, created_by=actor, version=0)
        db.add(t)
    t.title, t.description, t.module, t.steps, t.active, t.version = title, description, module, clean, active, t.version + 1
    db.flush()
    audit(db, "di.workflow.saved", tenant_id=tenant_id, actor=actor, workflow=key, version=t.version)
    return t


def why_not(db: Session, settings, tenant_id: str, project_id: str, t: DiWorkflowTemplate) -> str | None:
    if not t.active:
        return f"The workflow {t.title} is switched off."
    if t.key in (config.value(db, tenant_id, project_id, "workflows.disabled") or []):
        return f"The workflow {t.title} is switched off here (setting workflows.disabled)."
    s = modules.state(db, settings, tenant_id, project_id, t.module)
    return None if s.on else s.reason


def start(db: Session, settings, tenant_id: str, project_id: str, key: str, actor: str, trigger: str = "user",
          period_id: str | None = None) -> DiWorkflowRun:
    from app.delivery.models import DiPeriod
    t = template(db, tenant_id, key)
    if reason := why_not(db, settings, tenant_id, project_id, t):
        audit(db, "di.workflow.refused", tenant_id=tenant_id, workspace_id=project_id, actor=actor, workflow=key, reason=reason, trigger=trigger)
        raise HTTPException(409, reason)
    steps, context = t.steps, {"metrics": {}}
    if need := asks(t.steps):
        kinds = PLACEHOLDERS[need]
        p = db.get(DiPeriod, period_id) if period_id else None
        if p is None or p.project_id != project_id:
            raise HTTPException(422, f"{t.title} is run for a {' or '.join(kinds)}: choose one.")
        if p.kind not in kinds:
            raise HTTPException(422, f"{t.title} is run for a {' or '.join(kinds)}; {p.name} is a {p.kind}.")
        if p.status == "closed":
            raise HTTPException(409, f"{p.name} is closed.")
        steps, context = _fill(t.steps, p.id), {"metrics": {}, "period_id": p.id, "period": p.name}
    run = DiWorkflowRun(tenant_id=tenant_id, project_id=project_id, template_key=t.key, template_version=t.version, steps=steps,
                        started_by=actor, trigger=trigger, context=context)
    db.add(run)
    db.flush()
    audit(db, "di.workflow.started", tenant_id=tenant_id, workspace_id=project_id, actor=actor, workflow=key, run=run.id)
    return run


def _note(run: DiWorkflowRun, step: int, text: str, **more) -> None:
    run.history = [*run.history, {"step": step, "at": utcnow().isoformat(), "text": text, **more}]


def _holds(step: dict, metrics: dict) -> bool:
    v = metrics.get(step["metric"])
    if step["op"] == "exists":
        return v is not None
    if v is None:
        return False      # missing data never passes a check
    return {">=": v >= step["value"], ">": v > step["value"], "<=": v <= step["value"], "<": v < step["value"], "==": v == step["value"]}[step["op"]]


def _wait(db: Session, run: DiWorkflowRun, i: int, title: str, summary: str, risk: str, evidence: list | None = None) -> None:
    d = governance.propose(db, run.tenant_id, run.project_id, "workflow.continue", {"workflow_run": run.id, "step": i},
                           actor=f"workflow:{run.id}", title=title, summary=summary, origin=f"workflow:{run.id}", risk=risk,
                           evidence=evidence or [], workflow=run.template_key)
    run.status, run.waiting_for = "waiting", d.id
    _note(run, i, f"Waiting for decision {d.number}", decision=d.id)


async def advance(db: Session, settings, run: DiWorkflowRun) -> DiWorkflowRun:
    """Go through the steps until the run waits for a person or ends. Commits after every step."""
    while run.status == "running" and run.step_index < len(run.steps):
        i, step = run.step_index, run.steps[run.step_index]
        t = template(db, run.tenant_id, run.template_key)
        if reason := why_not(db, settings, run.tenant_id, run.project_id, t):
            run.status, run.error, run.finished_at = "cancelled", reason, utcnow()
            _note(run, i, f"Stopped: {reason}")
            break
        if step["type"] == "agent":
            ar = await orchestrator.run_now(db, settings, run.tenant_id, run.project_id, step["agent"], step.get("params"), run.started_by, "workflow", run.id)
            if ar.status != "succeeded":
                run.status, run.error, run.finished_at = "failed", f"{step['agent']}: {ar.error or ar.status}", utcnow()
                _note(run, i, f"Agent {step['agent']} {ar.status}", agent_run=ar.id)
                break
            metrics = dict(run.context.get("metrics") or {})
            metrics |= {m["key"]: m["value"] for m in ar.output.get("metrics", [])}
            run.context = {**run.context, "metrics": metrics, f"confidence.{step['agent']}": ar.output.get("confidence")}
            _note(run, i, ar.output.get("summary") or f"Agent {step['agent']} done", agent_run=ar.id)
            run.step_index += 1
        elif step["type"] == "condition":
            value = (run.context.get("metrics") or {}).get(step["metric"])
            if _holds(step, run.context.get("metrics") or {}):
                _note(run, i, f"{step['metric']} = {value}: the condition holds")
                run.step_index += 1
            elif step["otherwise"] == "stop":
                run.status, run.finished_at = "stopped", utcnow()
                _note(run, i, f"{step['metric']} = {value}: the condition does not hold, so the workflow stops")
            else:
                shown = "missing" if value is None else f"{value:g}"
                _wait(db, run, i, f"Go on although {step['metric']} is {shown}?",
                      f"The workflow expects {step['metric']} {step['op']} {step['value']}. Approve to go on anyway, reject to stop.", "high")
        elif step["type"] == "action":
            try:
                d = governance.propose(db, run.tenant_id, run.project_id, step["action"], step.get("payload") or {}, actor=f"workflow:{run.id}",
                                       title=step["title"] + (f": {run.context['period']}" if run.context.get("period") else ""),
                                       summary=step.get("summary", ""), origin=f"workflow:{run.id}", workflow=run.template_key)
            except HTTPException as e:
                run.status, run.error, run.finished_at = "failed", f"{step['action']}: {e.detail}", utcnow()
                _note(run, i, f"Could not propose {step['action']}: {e.detail}")
                break
            if d.status in ("auto_executed", "executed", "done"):
                _note(run, i, f"Decision {d.number} carried out by itself (policy auto)", decision=d.id)
                run.step_index += 1
            elif d.status == "failed":
                run.status, run.error, run.finished_at = "failed", str((d.result or {}).get("error")), utcnow()
                _note(run, i, f"Decision {d.number} failed", decision=d.id)
            else:
                run.status, run.waiting_for = "waiting", d.id
                _note(run, i, f"Waiting for decision {d.number}", decision=d.id)
        else:
            _wait(db, run, i, step["title"], step.get("summary", ""), step.get("risk", "medium"))
        db.commit()
    if run.status == "running":
        run.status, run.finished_at = "succeeded", utcnow()
        audit(db, "di.workflow.finished", tenant_id=run.tenant_id, workspace_id=run.project_id, actor=run.started_by, run=run.id)
    db.commit()
    return run


def after_decision(db: Session, d: DiDecision) -> DiWorkflowRun | None:
    """A decision that a run waits for was taken. Returns the run when it can go on, after setting it running."""
    run = db.scalar(select(DiWorkflowRun).where(DiWorkflowRun.waiting_for == d.id, DiWorkflowRun.status == "waiting"))
    if run is None or d.status in governance.OPEN and d.status != "deferred":
        return None
    i = run.step_index
    if d.status in ("done", "executed", "auto_executed", "approved"):
        _note(run, i, f"Decision {d.number} approved by {d.decided_by}", decision=d.id)
        run.status, run.waiting_for, run.step_index = "running", None, i + 1
        return run
    if d.status == "deferred":
        _note(run, i, f"Decision {d.number} deferred by {d.decided_by}; still waiting", decision=d.id)
        return None
    run.status, run.waiting_for, run.finished_at = "stopped", None, utcnow()
    _note(run, i, f"Decision {d.number} {d.status} by {d.decided_by or d.proposed_by}: the workflow stops", decision=d.id)
    return None


def cancel(db: Session, run: DiWorkflowRun, actor: str) -> None:
    if run.status not in ("running", "waiting"):
        raise HTTPException(409, f"The run is {run.status} already.")
    if run.waiting_for and (d := db.get(DiDecision, run.waiting_for)) and d.status in governance.OPEN:
        d.status, d.reason = "withdrawn", f"The workflow was cancelled by {actor}."
    run.status, run.finished_at, run.waiting_for = "cancelled", utcnow(), None
    _note(run, run.step_index, f"Cancelled by {actor}")
    audit(db, "di.workflow.cancelled", tenant_id=run.tenant_id, workspace_id=run.project_id, actor=actor, run=run.id)


def view(run: DiWorkflowRun) -> dict:
    return {"id": run.id, "workflow": run.template_key, "version": run.template_version, "status": run.status, "step_index": run.step_index,
            "steps": run.steps, "context": run.context, "history": run.history, "waiting_for": run.waiting_for, "trigger": run.trigger,
            "started_by": run.started_by, "started_at": run.started_at.isoformat(), "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            "error": run.error}


def template_view(t: DiWorkflowTemplate) -> dict:
    need = asks(t.steps)
    return {"key": t.key, "title": t.title, "description": t.description, "module": t.module, "steps": t.steps, "version": t.version,
            "active": t.active, "own": t.tenant_id is not None, "asks": need and need[1:], "asks_kinds": list(PLACEHOLDERS[need]) if need else []}
