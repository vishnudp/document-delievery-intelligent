"""Waiting for me: everything across the three parts that waits for a decision this person may take. Read only, no model.

* Requirement and documentation runs: a step waiting for review (an approval gate) that the person's roles may approve.
* Delivery decisions: open proposals and recommendations whose action the person may approve, except their own proposals.
* Continuous documentation: update proposals not yet decided, for people who may publish.

Each item says what waits, where, since when, and the page that decides it. The oldest come first.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import register as governance
from app.delivery import modules
from app.delivery.models import DiDecision
from app.docops.models import DocProposal
from app.models import PipelineRun, StageRun, Workspace
from app.pipeline.stages import step_label
from app.roles import GATE, can, roles_of

LIMIT = 100


def _at(dt) -> str | None:
    return dt.isoformat() if dt else None


def waiting(db: Session, settings, tenant_id: str, user: str, admin: bool) -> dict:
    items: list[dict] = []
    for ws in db.scalars(select(Workspace).where(Workspace.tenant_id == tenant_id).order_by(Workspace.name)):
        if not admin and not roles_of(db, ws.id, user):
            continue
        mine = can(db, ws.id, user)
        base = {"project_id": ws.id, "project": ws.name}

        # approval gates of requirement and documentation runs
        for run in db.scalars(select(PipelineRun).where(PipelineRun.workspace_id == ws.id, PipelineRun.status == "active")):
            kind = run.kind if run.kind == "requirements" else "documentation"
            for st in db.scalars(select(StageRun).where(StageRun.run_id == run.id, StageRun.status == "awaiting_review")):
                need = GATE.get(st.stage_no, "work")
                if need not in mine:
                    continue
                shown, title = step_label(run.kind or "documentation", st.stage_no)
                items.append({**base, "kind": kind, "part": "Requirement Intelligence" if kind == "requirements" else "Documentation Pipeline",
                              "title": f"Step {shown}: {title}", "detail": "Waiting for your review and approval",
                              "since": _at(st.completed_at or st.started_at), "risk": None,
                              "href": f"#ws-{ws.id}/requirements/{run.id}" if kind == "requirements" else f"#ws-{ws.id}"})

        # Delivery decisions
        if modules.state(db, settings, tenant_id, ws.id, "delivery").on:
            for d in db.scalars(select(DiDecision).where(DiDecision.project_id == ws.id, DiDecision.status.in_(governance.OPEN))):
                a = governance.ACTIONS.get(d.action)
                if a is None or a.permission not in mine or d.proposed_by == user:
                    continue
                items.append({**base, "kind": "decision", "part": "Delivery Intelligence", "title": f"Decision {d.number}: {d.title}",
                              "detail": f"{a.title} · {'recommendation' if d.status == 'recommended' else 'deferred' if d.status == 'deferred' else 'proposal'}"
                                        f" by {d.proposed_by}", "since": _at(d.proposed_at), "risk": d.risk,
                              "href": f"#ws-{ws.id}/delivery/decisions"})

        # documentation update proposals (Continuous documentation)
        if "publish" in mine:
            for p in db.scalars(select(DocProposal).where(DocProposal.workspace_id == ws.id, DocProposal.status == "proposed")):
                items.append({**base, "kind": "doc_update", "part": "Documentation Pipeline", "title": f"Documentation update: {p.title}",
                              "detail": f"From {p.source_ref or p.trigger.replace('_', ' ')}", "since": _at(getattr(p, "created_at", None)),
                              "risk": p.severity, "href": f"#ws-{ws.id}"})

    items.sort(key=lambda x: x["since"] or "")
    by_part: dict[str, int] = {}
    for i in items:
        by_part[i["part"]] = by_part.get(i["part"], 0) + 1
    return {"count": len(items), "by_part": by_part, "items": items[:LIMIT]}


# ------------------------------------------------------------------ My work: the start of a person who does the work

APPROVES = {"approve_sources", "approve_requirements", "approve_architecture", "publish", "delivery_approve",      # not approve_documents: every author has it
            "estimation_approve", "release_approve"}
OPEN_WORK = ("todo", "in_progress", "in_review", "qa", "uat", "blocked")
ORDER = {"blocked": 0, "in_progress": 1, "in_review": 2, "qa": 3, "uat": 4, "todo": 5}


def my_work(db: Session, settings, tenant_id: str, user: str, admin: bool) -> dict:
    """The open work items assigned to this person, across the projects they may see: blocked first, then those in a running sprint, then
    by due date. `lead` says what Home shows first: "approvals" for people who approve (and administrators), "work" for the others."""
    from datetime import date

    from app.delivery.models import DiPeriod, DiWorkItem

    today, items, approver = date.today(), [], False        # from the permissions: an administrator has them all
    for ws in db.scalars(select(Workspace).where(Workspace.tenant_id == tenant_id, Workspace.archived.is_(False)).order_by(Workspace.name)):
        if not admin and not roles_of(db, ws.id, user):
            continue
        approver = approver or bool(APPROVES & set(can(db, ws.id, user)))
        if not modules.state(db, settings, tenant_id, ws.id, "delivery").on:
            continue
        periods = {p.id: p for p in db.scalars(select(DiPeriod).where(DiPeriod.project_id == ws.id))}
        for it in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == ws.id, DiWorkItem.assignee == user, DiWorkItem.archived.is_(False),
                                                     DiWorkItem.status.in_(OPEN_WORK))):
            sprint = periods.get(it.period_id)
            running = bool(sprint and (sprint.status == "active" or (sprint.starts_on and sprint.ends_on and sprint.starts_on <= today <= sprint.ends_on)))
            items.append({"project_id": ws.id, "project": ws.name, "key": it.key, "title": it.title, "kind": it.kind, "status": it.status,
                          "sprint": sprint.name if sprint else None, "running": running, "due_on": it.due_on.isoformat() if it.due_on else None,
                          "overdue": bool(it.due_on and it.due_on < today), "remaining_hours": it.remaining_hours if it.remaining_hours is not None else it.estimate_hours,
                          "href": f"#ws-{ws.id}/delivery/work"})
    items.sort(key=lambda i: (i["status"] != "blocked", not i["running"], not i["overdue"], i["due_on"] or "9999", ORDER.get(i["status"], 9), i["key"]))
    return {"count": len(items), "items": items[:LIMIT], "lead": "approvals" if approver else "work"}
