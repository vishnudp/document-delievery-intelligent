"""Clarify open questions: between Consolidate the requirements (step 9) and Approve the requirements (step 10).

Step 9 lists the open questions of each feature (missing decisions, meeting questions, conflicts left open). Here the
analyst records the answer to each: what was said, by whom, on which day and how (meeting, email, call ...). An answer can
add a requirement, which the product owner then reviews in step 10 like any other; a question can also be marked as not
needed. No model is asked.

Answers are kept by question text, so they survive step 9 running again: `reapply` adds the requirements they added again.
The requirement snapshot of step 10 lists the answers and leaves the answered questions out of the open questions, so the
documents show them as decisions with their source.
"""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.features import in_scope, label
from app.models import Clarification, Feature, Requirement, RequirementSet
from app.pipeline import engine

CHANNELS = ("meeting", "email", "call", "chat", "document", "other")
TYPE_CODE = {"business": "BR", "functional": "FR", "non_functional": "NFR", "constraint": "CON"}
CHANNEL_TEXT = {"meeting": "in a meeting", "email": "by email", "call": "on a call", "chat": "in chat", "document": "in a document",
                "other": ""}


class CannotClarify(Exception):
    def __init__(self, message: str, locked: bool = False):
        super().__init__(message)
        self.locked = locked


def editable(db: Session, run_id: str) -> str | None:
    """Why answers cannot be changed now, or None. After step 9, until the requirements are approved (step 10)."""
    if engine.get_stage(db, run_id, 9).status != "completed":
        return "The requirements are not consolidated yet. Answers can be recorded once Consolidate the requirements is done."
    if engine.get_stage(db, run_id, 10).status == "completed":
        return "The requirements are approved, so the answers are fixed. Reopen Approve the requirements to change them."
    return None


def _of(db: Session, run_id: str, fid: str | None = None) -> list[Clarification]:
    q = select(Clarification).where(Clarification.run_id == run_id)
    if fid:
        q = q.where(Clarification.feature_id == fid)
    return list(db.scalars(q.order_by(Clarification.created_at)))


def source_text(c: Clarification) -> str:
    """'answered by Asha Rao on 2026-12-20 by email'"""
    parts = [f"answered by {c.answered_by}" if c.answered_by else "answered"]
    if c.answered_on:
        parts.append(f"on {c.answered_on}")
    if CHANNEL_TEXT.get(c.channel):
        parts.append(CHANNEL_TEXT[c.channel])
    return " ".join(parts)


def view(db: Session, run_id: str) -> dict:
    """Each feature with its open questions, answered or not."""
    out, n_open, n_done = [], 0, 0
    for f in in_scope(db, run_id):
        rs = db.scalar(select(RequirementSet).where(RequirementSet.run_id == run_id, RequirementSet.feature_id == f.id))
        got = {c.question: c for c in _of(db, run_id, f.id)}
        qs = list(dict.fromkeys(rs.open_questions if rs else []))
        rows = []
        for q in qs + [q for q in got if q not in qs]:      # an answer whose question step 9 no longer asks is still shown
            c = got.get(q)
            rows.append({"question": q, "asked": q in qs, "answer": None if c is None else {
                "id": c.id, "outcome": c.outcome, "answer": c.answer, "answered_by": c.answered_by, "channel": c.channel,
                "answered_on": c.answered_on, "statement": c.statement, "req_type": c.req_type, "req_id": c.req_id,
                "recorded_by": c.recorded_by, "source": source_text(c)}})
            if q in qs:
                n_done, n_open = n_done + (c is not None), n_open + (c is None)
        out.append({"feature": {"id": f.id, "label": label(f)}, "questions": rows})
    return {"features": out, "open": n_open, "answered": n_done, "why_locked": editable(db, run_id), "channels": list(CHANNELS)}


def _next_req_id(db: Session, run_id: str, fid: str, typ: str) -> str:
    code = TYPE_CODE[typ]
    ids = list(db.scalars(select(Requirement.req_id).where(Requirement.run_id == run_id, Requirement.feature_id == fid)))
    pre = next((m.group(1) for r in ids if (m := re.match(r"^(.*)-[A-Z]+-\d+$", r))), None)
    if pre is None:
        f = db.get(Feature, fid)
        pre = f.jira_key or re.sub(r"[^A-Z0-9]+", "-", (f.name or "FEATURE").upper()).strip("-")[:20]
    n = max([int(m.group(1)) for r in ids if (m := re.search(rf"-{code}-(\d+)$", r))] or [0])
    return f"{pre}-{code}-{n + 1:03d}"


def _add_requirement(db: Session, c: Clarification) -> None:
    c.req_id = _next_req_id(db, c.run_id, c.feature_id, c.req_type)
    db.add(Requirement(run_id=c.run_id, feature_id=c.feature_id, req_id=c.req_id, type=c.req_type, statement=c.statement,
                       acceptance_criteria=[], citations=[], confidence="high", status="proposed", origin="human", edited_by=c.recorded_by,
                       evidence=[{"snippet": "clarification", "quote": f"{c.question} {c.answer}".strip()}],
                       review_note=f"From a clarified question, {source_text(c)}."))


def _drop_requirement(db: Session, c: Clarification) -> None:
    if c.req_id:
        r = db.scalar(select(Requirement).where(Requirement.run_id == c.run_id, Requirement.feature_id == c.feature_id,
                                                Requirement.req_id == c.req_id, Requirement.origin == "human"))
        if r is not None:
            db.delete(r)
    c.req_id = None


def record(db: Session, run_id: str, fid: str, actor: str, *, question: str, outcome: str, answer: str = "", answered_by: str = "",
           channel: str = "", answered_on: str = "", statement: str | None = None, req_type: str | None = None) -> Clarification:
    """Records or changes the answer to one question. The caller commits."""
    if why := editable(db, run_id):
        raise CannotClarify(why, locked=True)
    rs = db.scalar(select(RequirementSet).where(RequirementSet.run_id == run_id, RequirementSet.feature_id == fid))
    c = next((x for x in _of(db, run_id, fid) if x.question == question), None)
    if c is None and (rs is None or question not in rs.open_questions):
        raise LookupError("This feature has no such open question.")
    if outcome == "answered" and not (answer.strip() and answered_by.strip()):
        raise CannotClarify("Write the answer and who gave it.")
    if outcome == "not_needed" and not answer.strip():
        raise CannotClarify("Say why the question is not needed.")
    if statement and outcome != "answered":
        raise CannotClarify("Only an answer can add a requirement.")
    if c is None:
        c = Clarification(run_id=run_id, feature_id=fid, question=question, recorded_by=actor)
        db.add(c)
    else:
        _drop_requirement(db, c)
    c.outcome, c.answer, c.answered_by, c.channel, c.answered_on = outcome, answer.strip(), answered_by.strip(), channel, answered_on
    c.statement, c.req_type, c.recorded_by = (statement.strip() if statement else None), (req_type if statement else None), actor
    db.flush()
    if c.statement:
        _add_requirement(db, c)
    engine.audit(db, "question.clarified", run_id=run_id, actor=actor, feature_id=fid, outcome=outcome, req_id=c.req_id,
                 channel=channel)
    db.flush()
    return c


def remove(db: Session, run_id: str, cid: str, actor: str) -> None:
    """Takes an answer back: the question is open again and the requirement it added goes."""
    if why := editable(db, run_id):
        raise CannotClarify(why, locked=True)
    c = db.get(Clarification, cid)
    if c is None or c.run_id != run_id:
        raise LookupError("Answer not found.")
    _drop_requirement(db, c)
    engine.audit(db, "question.reopened", run_id=run_id, actor=actor, feature_id=c.feature_id)
    db.delete(c)
    db.flush()


def reapply(db: Session, run_id: str, fid: str) -> int:
    """After step 9 wrote the requirements of a feature again: add the requirements that answers added once more."""
    n = 0
    for c in _of(db, run_id, fid):
        if c.statement and c.req_type:
            _add_requirement(db, c)
            n += 1
    return n


def for_snapshot(db: Session, run_id: str, fid: str) -> list[dict]:
    """The answers of a feature, as the requirement baseline keeps them."""
    return [{"question": c.question, "outcome": c.outcome, "answer": c.answer, "answered_by": c.answered_by, "channel": c.channel,
             "answered_on": c.answered_on, "req_id": c.req_id, "source": source_text(c)} for c in _of(db, run_id, fid)]
