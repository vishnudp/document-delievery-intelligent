"""Delivery maturity assessment (phase 5).

A questionnaire in six dimensions, each question answered on a level from 1 (initial) to 5 (optimising). Where the hub can
measure the practice, the measurement is shown next to the question as evidence and a suggested level, but the person's answer
is what counts. Scores: average per dimension, overall the average of the dimensions. Assessments are kept, so progress shows.
The dimensions used are a setting (maturity.dimensions).

Advanced level (model version 2): every question but one has measured evidence now (capacity, calibration, gates, data, baselines,
automation, deployments), and an organisation can compare its projects (compare()): the last assessment of each project, the level
its records suggest, the organisation's average per dimension and how far each project is from it. Projects without an assessment
are compared by their measured level only, said as such.
"""
from __future__ import annotations

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from fastapi import HTTPException

from app.delivery import config
from app.delivery.models import (DiBaseline, DiDecision, DiDeployment, DiMaturityAssessment, DiMeeting, DiPeriod, DiPerson, DiSizingVersion, DiTestCase,
                                 DiTestRun, DiWorkItem, DiWorklog)
from app.models import Workspace
from app.pipeline.engine import audit

MODEL_VERSION = 2
LEVELS = {1: "Initial: done differently each time", 2: "Repeatable: done, not written down", 3: "Defined: written down and followed",
          4: "Measured: followed and measured", 5: "Optimising: measured and improved"}
QUESTIONS: list[tuple[str, str, str, str | None]] = [
    # (id, dimension, question, measured evidence)
    ("plan.backlog", "planning", "Work is broken down epic → story → task before it is committed", "hierarchy"),
    ("plan.capacity", "planning", "Sprints are planned against the capacity of the team", "capacity"),
    ("plan.baseline", "planning", "Commitments are frozen as baselines and compared afterwards", "baselines"),
    ("est.method", "estimation", "Estimates use an agreed method (T-shirt sizes, points, hours)", "estimated"),
    ("est.actuals", "estimation", "Effort is recorded and compared with the estimate", "actuals"),
    ("est.calibration", "estimation", "Estimates are calibrated from finished work", "calibration"),
    ("gov.decisions", "governance", "Scope changes and releases are decided by named people, with a record", "decisions"),
    ("gov.outcomes", "governance", "Outcomes of decisions are reviewed later", "outcomes"),
    ("qa.trace", "quality", "Tests are linked to the requirement or story they check", "traceability"),
    ("qa.gates", "quality", "Releases pass agreed quality gates", "gates"),
    ("qa.automation", "quality", "Tests are automated and their results recorded", "automation"),
    ("qa.deploy", "quality", "Deployments succeed the first time", "deployments"),
    ("team.retro", "improvement", "Retrospectives are held and their actions followed up", "retrospectives"),
    ("data.quality", "data", "Delivery data is complete and current", "data"),
    ("data.sources", "data", "Delivery data comes from the tools themselves, not typed twice", None),
]
DIMENSIONS = ("planning", "estimation", "governance", "quality", "improvement", "data")
config.register(config.Key("maturity.dimensions", "Dimensions of the maturity assessment", "list", list(DIMENSIONS),
                           ("platform", "tenant", "business_unit", "project"), "Maturity"))


def _level(share: float | None) -> int | None:
    return None if share is None else 1 if share < 0.2 else 2 if share < 0.5 else 3 if share < 0.75 else 4 if share < 0.9 else 5


def measure(db: Session, project_id: str) -> dict:
    items = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.archived.is_(False))))
    stories = [i for i in items if i.kind in ("story", "requirement")]
    done = [i for i in items if i.status == "done"]
    logged = set(db.scalars(select(DiWorklog.item_id).where(DiWorklog.project_id == project_id).distinct()))
    est = [i for i in items if i.tshirt_size or i.story_points is not None or i.estimate_hours is not None]
    decs = db.scalar(select(func.count()).select_from(DiDecision).where(DiDecision.project_id == project_id, DiDecision.decided_by.is_not(None))) or 0
    executed = db.scalar(select(func.count()).select_from(DiDecision).where(DiDecision.project_id == project_id, DiDecision.status.in_(("executed", "auto_executed")))) or 0
    rated = db.scalar(select(func.count()).select_from(DiDecision).where(DiDecision.project_id == project_id, DiDecision.outcome_rating.is_not(None))) or 0
    traced = set(db.scalars(select(DiTestCase.item_id).where(DiTestCase.project_id == project_id, DiTestCase.item_id.is_not(None)).distinct()))
    retros = db.scalar(select(func.count()).select_from(DiMeeting).where(DiMeeting.project_id == project_id, DiMeeting.kind == "retrospective")) or 0
    parented = [i for i in stories if i.parent_id]
    share = lambda a, b: round(a / b, 2) if b else None  # noqa: E731
    periods = list(db.scalars(select(DiPeriod).where(DiPeriod.project_id == project_id)))
    started = [p for p in periods if p.kind == "sprint" and p.status in ("active", "closed")]
    team = db.scalar(select(func.count()).select_from(DiPerson).where(DiPerson.project_id == project_id, DiPerson.active.is_(True))) or 0
    planned = [p for p in started if p.capacity_hours or team]
    based = set(db.scalars(select(DiBaseline.period_id).where(DiBaseline.project_id == project_id)))
    calibrations = db.scalar(select(func.count()).select_from(DiSizingVersion).where(DiSizingVersion.project_id == project_id,
                                                                                      DiSizingVersion.origin == "calibration")) or 0
    releases = [p for p in periods if p.kind == "release" and p.status == "closed"]
    approved = {(p or {}).get("release_id") for p in db.scalars(select(DiDecision.payload).where(DiDecision.project_id == project_id,
                DiDecision.action == "release.approve", DiDecision.status.in_(("executed", "auto_executed"))))}
    runs = list(db.scalars(select(DiTestRun.source).where(DiTestRun.project_id == project_id).limit(5000)))
    deploys = list(db.scalars(select(DiDeployment.status).where(DiDeployment.project_id == project_id).order_by(DiDeployment.deployed_at.desc()).limit(50)))
    finished = [d for d in deploys if d in ("succeeded", "failed")]
    open_items = [i for i in items if i.status not in ("done", "cancelled") and i.kind != "epic"]
    complete = [i for i in open_items if (i.tshirt_size or i.story_points is not None or i.estimate_hours is not None) and i.assignee and i.period_id]
    ev = {
        "hierarchy": (share(len(parented), len(stories)), f"{len(parented)} of {len(stories)} stories belong to an epic"),
        "estimated": (share(len(est), len(items)), f"{len(est)} of {len(items)} items have an estimate"),
        "actuals": (share(sum(1 for i in done if i.id in logged), len(done)), f"{sum(1 for i in done if i.id in logged)} of {len(done)} finished items have effort"),
        "decisions": (None if not decs else min(1.0, decs / 10), f"{decs} decision(s) taken by a named person"),
        "outcomes": (share(rated, executed), f"{rated} of {executed} carried-out decisions have their outcome rated"),
        "traceability": (share(sum(1 for s in stories if s.id in traced), len(stories)), f"{sum(1 for s in stories if s.id in traced)} of {len(stories)} stories have a test case"),
        "retrospectives": (None if not retros else min(1.0, retros / 4), f"{retros} retrospective(s) recorded"),
        "capacity": (share(len(planned), len(started)), f"{len(planned)} of {len(started)} started sprints have a capacity (set, or from {team} people)"),
        "baselines": (share(sum(1 for p in started if p.id in based), len(started)), f"{sum(1 for p in started if p.id in based)} of {len(started)} started sprints have a baseline"),
        "calibration": (None if not calibrations else min(1.0, calibrations / 2), f"{calibrations} calibration(s) of the sizing table approved"),
        "gates": (share(sum(1 for r in releases if r.id in approved), len(releases)), f"{sum(1 for r in releases if r.id in approved)} of {len(releases)} closed releases approved through the gates"),
        "automation": (share(sum(1 for r in runs if r != "manual"), len(runs)), f"{sum(1 for r in runs if r != 'manual')} of {len(runs)} test results come from automated runs"),
        "deployments": (share(sum(1 for d in finished if d == "succeeded"), len(finished)), f"{sum(1 for d in finished if d == 'succeeded')} of the last {len(finished)} deployments succeeded"),
        "data": (share(len(complete), len(open_items)), f"{len(complete)} of {len(open_items)} open items have an estimate, an owner and a sprint"),
    }
    return {k: {"share": v[0], "suggested": _level(v[0]), "text": v[1]} for k, v in ev.items()}


def model(db: Session, tenant_id: str, project_id: str) -> dict:
    dims = config.value(db, tenant_id, project_id, "maturity.dimensions")
    ev = measure(db, project_id)
    return {"version": MODEL_VERSION, "levels": LEVELS, "dimensions": dims,
            "questions": [{"id": q, "dimension": d, "text": t, "evidence": ev.get(e) if e else None} for q, d, t, e in QUESTIONS if d in dims]}


class AssessmentIn(BaseModel):
    answers: dict[str, int]
    note: str = Field(default="", max_length=4000)


def save(db: Session, tenant_id: str, project_id: str, actor: str, body: AssessmentIn) -> DiMaturityAssessment:
    m = model(db, tenant_id, project_id)
    ids = {q["id"]: q for q in m["questions"]}
    unknown = set(body.answers) - set(ids)
    if unknown:
        raise HTTPException(422, f"Unknown question(s): {', '.join(sorted(unknown))}.")
    if any(v not in LEVELS for v in body.answers.values()):
        raise HTTPException(422, "Every answer is a level from 1 to 5.")
    missing = set(ids) - set(body.answers)
    if missing:
        raise HTTPException(422, f"Answer every question ({len(missing)} left).")
    scores = {}
    for d in m["dimensions"]:
        vals = [body.answers[q] for q in ids if ids[q]["dimension"] == d]
        if vals:
            scores[d] = round(sum(vals) / len(vals), 2)
    a = DiMaturityAssessment(tenant_id=tenant_id, project_id=project_id, model_version=MODEL_VERSION, answers=body.answers,
                             evidence={q["id"]: q["evidence"] for q in m["questions"] if q["evidence"]}, scores=scores,
                             overall=round(sum(scores.values()) / len(scores), 2) if scores else None, note=body.note, created_by=actor)
    db.add(a)
    db.flush()
    audit(db, "di.maturity.assessed", tenant_id=tenant_id, workspace_id=project_id, actor=actor, overall=a.overall, scores=scores)
    return a


def view(a: DiMaturityAssessment) -> dict:
    return {"id": a.id, "version": a.model_version, "answers": a.answers, "evidence": a.evidence, "scores": a.scores, "overall": a.overall,
            "note": a.note, "by": a.created_by, "at": a.created_at.isoformat()}


def _measured(ev: dict, dims: list[str]) -> tuple[dict, float | None]:
    """Levels the records suggest, per dimension (average of the questions with a measurement)."""
    by: dict[str, list[int]] = {}
    for q, d, _, e in QUESTIONS:
        if d in dims and e and ev.get(e, {}).get("suggested"):
            by.setdefault(d, []).append(ev[e]["suggested"])
    scores = {d: round(sum(v) / len(v), 2) for d, v in by.items()}
    return scores, round(sum(scores.values()) / len(scores), 2) if scores else None


def compare(db: Session, settings, tenant_id: str, user: str, admin: bool) -> dict:
    """The projects of an organisation side by side: assessed and measured levels, and the gap to the organisation's average."""
    from app.delivery import modules
    from app.roles import can
    dims = config.value(db, tenant_id, None, "maturity.dimensions")
    rows = []
    for ws in db.scalars(select(Workspace).where(Workspace.tenant_id == tenant_id).order_by(Workspace.name)):
        if not modules.state(db, settings, tenant_id, ws.id, "delivery").on:
            continue
        if not admin and "delivery_work" not in can(db, ws.id, user):
            continue
        last = db.scalar(select(DiMaturityAssessment).where(DiMaturityAssessment.project_id == ws.id).order_by(DiMaturityAssessment.created_at.desc()).limit(1))
        m_scores, m_overall = _measured(measure(db, ws.id), dims)
        rows.append({"id": ws.id, "name": ws.name, "assessed": {"overall": last.overall, "scores": last.scores, "at": last.created_at.isoformat(),
                                                                 "version": last.model_version} if last else None,
                     "measured": {"overall": m_overall, "scores": m_scores}})
    avg = {}
    for d in dims:
        vals = [(r["assessed"] or {}).get("scores", {}).get(d) or r["measured"]["scores"].get(d) for r in rows]
        vals = [v for v in vals if v is not None]
        avg[d] = round(sum(vals) / len(vals), 2) if vals else None
    for r in rows:
        own = (r["assessed"] or {}).get("scores") or r["measured"]["scores"]
        r["basis"] = "assessment" if r["assessed"] else "measured only"
        r["gap"] = {d: round(own[d] - avg[d], 2) if own.get(d) is not None and avg[d] is not None else None for d in dims}
        r["overall"] = (r["assessed"] or {}).get("overall") or r["measured"]["overall"]
    ranked = sorted([r for r in rows if r["overall"] is not None], key=lambda r: -r["overall"])
    for n, r in enumerate(ranked, start=1):
        r["rank"] = n
    vals = [r["overall"] for r in rows if r["overall"] is not None]
    return {"dimensions": dims, "projects": rows, "average": avg, "average_overall": round(sum(vals) / len(vals), 2) if vals else None,
            "formula": "level per dimension: the last assessment, else the level the records suggest; gap = the project's level − the organisation's average",
            "levels": LEVELS}
