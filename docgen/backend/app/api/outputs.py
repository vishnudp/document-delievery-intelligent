"""Steps 8-10: extracted sources, requirements, and the reviewer's edits and conflict decisions."""
from __future__ import annotations

import base64
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.domain import ocr
from app.domain.features import in_scope, label
from app.models import GapCode, PipelineRun, Requirement, RequirementSet, Source, SourceDocument
from app.pipeline import engine, scans
from app.pipeline.handlers.stage08_extract import file_of
from app.requirements import clarify
from app.roles import require

router = APIRouter(prefix="/api/runs/{run_id}", tags=["steps 8-10"])


def _run(db: Session, run_id: str):
    if db.get(PipelineRun, run_id) is None:
        raise HTTPException(404, "Run not found.")


@router.get("/extracted")
def extracted(run_id: str, with_text: bool = False, db: Session = Depends(get_db)):
    """Returns the source documents read for each feature in Extract and normalize (step 8): code, title, kind, doc_type, status, extractor, text
    length, warnings and their sections. Query: `with_text` (true includes the full text of each section; otherwise only headings, pages and
    lengths).
    """
    _run(db, run_id)
    out = []
    for f in in_scope(db, run_id):
        docs = db.scalars(select(SourceDocument).where(SourceDocument.feature_id == f.id).order_by(SourceDocument.code))
        out.append({"feature": {"id": f.id, "label": label(f)}, "documents": [{
            "id": d.id, "code": d.code, "title": d.title, "kind": d.kind, "doc_type": d.doc_type, "status": d.status,
            "extractor": d.extractor, "text_chars": d.text_chars, "warnings": d.warnings, "mock": d.mock,
            "sections": d.sections if with_text else [{"id": s["id"], "heading": s["heading"], "page": s.get("page"),
                                                        "chars": len(s["text"])} for s in d.sections]}
            for d in docs]})
    return {"features": out}


@router.get("/snippets/{snippet_id}")
def snippet(run_id: str, snippet_id: str, db: Session = Depends(get_db)):
    """Returns one cited passage (snippet) of a source document, so a citation in a requirement or document can be checked. `snippet_id` is the
    citation id, for example D3#s2. Returns the document title, heading, page, text, extractor and OCR details if any.
    """
    code = snippet_id.split("#")[0]
    if re.fullmatch(r"G\d+", code):      # read for the GAP analysis
        g = db.scalar(select(GapCode).where(GapCode.run_id == run_id, GapCode.number == int(code[1:])))
        sec = next((s for s in (g.sections if g else []) if s["id"] == snippet_id), None)
        if sec is None:
            raise HTTPException(404, "Snippet not found.")
        return {"id": snippet_id, "document": g.title, "heading": sec["heading"], "page": None, "text": sec["text"], "extractor": "code-reader", "mock": g.mock}
    d = db.scalar(select(SourceDocument).where(SourceDocument.run_id == run_id, SourceDocument.code == code))
    sec = next((s for s in (d.sections if d else []) if s["id"] == snippet_id), None)
    if sec is None:
        raise HTTPException(404, "Snippet not found.")
    return {"id": snippet_id, "document": d.title, "heading": sec["heading"], "page": sec.get("page"),
            "text": sec["text"], "extractor": d.extractor, "mock": d.mock, "ocr": sec.get("ocr")}


@router.get("/ocr")
def ocr_state(run_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Whether scanned pages can be read here, and in which languages."""
    _run(db, run_id)
    return scans.ocr_state(c.settings)


@router.get("/extracted/{doc_id}/page")
async def page_picture(run_id: str, doc_id: str, page: int = Query(default=1, ge=1, le=5000), db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """The page that a text was read from by OCR, as a picture, to compare both."""
    d = db.get(SourceDocument, doc_id)
    sec = next((s for s in (d.sections if d and d.run_id == run_id else []) if s.get("ocr") is not None and (s.get("page") or 1) == page), None)
    src = db.get(Source, d.source_id) if sec and d.source_id else None
    if src is None:
        raise HTTPException(404, "This page was not read by OCR.")
    if not ocr.installed():
        raise HTTPException(409, "The page cannot be drawn, because OCR is no longer installed.")
    r = await file_of(c, run_id, {"external_id": src.external_id, "title": src.title, "mime": src.mime, "ref": (src.meta or {}).get("download_path") or src.ref})
    if not r.ok:
        raise HTTPException(502, r.error)
    try:
        img = await c.workers.run_cpu(ocr.jpeg, base64.b64decode(r.data["base64"]), page, sec.get("page") is not None, sec.get("turned") or 0)
    except Exception:
        raise HTTPException(422, "This page cannot be drawn. The file may have changed since it was read.")
    return Response(img, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=600"})


@router.get("/requirements")
def requirements(run_id: str, db: Session = Depends(get_db)):
    """Returns the consolidated requirements of every feature from Requirement consolidation (step 9). Per feature: the requirement set (status,
    conflicts, open questions, stats, models, error) and each requirement with req_id, type, statement, acceptance criteria, citations, evidence,
    confidence, status, origin and review note.
    """
    _run(db, run_id)
    out = []
    for f in in_scope(db, run_id):
        rs = db.scalar(select(RequirementSet).where(RequirementSet.feature_id == f.id))
        reqs = db.scalars(select(Requirement).where(Requirement.feature_id == f.id).order_by(Requirement.req_id))
        out.append({"feature": {"id": f.id, "label": label(f)},
                    "set": None if rs is None else {"status": rs.status, "conflicts": rs.conflicts,
                                                    "open_questions": rs.open_questions, "stats": rs.stats,
                                                    "models": rs.models, "error": rs.error},
                    "requirements": [{k: getattr(r, k) for k in (
                        "id", "req_id", "type", "statement", "acceptance_criteria", "citations", "evidence",
                        "confidence", "status", "origin", "original", "edited_by", "review_note")} for r in reqs]})
    return {"features": out}


def _reviewable(db: Session, run_id: str, actor: str) -> None:
    _run(db, run_id)
    require(db, run_id, actor, "approve_requirements", "review requirements")
    try:
        engine.require_status(db, run_id, 10, "awaiting_review")
    except engine.EngineError as e:
        raise HTTPException(409, str(e)) from e


class ReqEditIn(BaseModel):
    ids: list[str] = Field(min_length=1)
    status: Literal["proposed", "accepted", "rejected"] | None = None
    statement: str | None = Field(default=None, min_length=5, max_length=2000)
    note: str | None = Field(default=None, max_length=2000)


@router.patch("/requirements")
def edit_requirements(run_id: str, body: ReqEditIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Reviews requirements during Gate B: requirement baseline (step 10); needs the approve_requirements permission. Body: `ids` (requirement row
    ids), `status` (proposed, accepted or rejected), `statement` (new wording, one requirement at a time; it is then accepted and marked as
    edited by a person) and `note`. Returns `updated`, the count changed.
    """
    _reviewable(db, run_id, actor)
    if body.statement is not None and len(body.ids) != 1:
        raise HTTPException(422, "Edit the wording of one requirement at a time.")
    rows = db.scalars(select(Requirement).where(Requirement.run_id == run_id, Requirement.id.in_(body.ids))).all()
    for r in rows:
        if body.status:
            r.status = body.status
        if body.statement is not None and body.statement.strip() != r.statement:
            if r.original is None:
                r.original = {"statement": r.statement, "origin": r.origin}
            r.statement, r.origin, r.edited_by = body.statement.strip(), "human", actor
            r.status = "accepted"
        if body.note is not None:
            r.review_note = body.note
    engine.audit(db, "requirements.edited", run_id=run_id, actor=actor, ids=[r.req_id for r in rows],
                 status=body.status, reworded=body.statement is not None)
    db.commit()
    return {"updated": len(rows)}


class ConflictIn(BaseModel):
    resolution: Literal["keep_all", "prefer", "open_question"]
    prefer: str | None = None
    note: str = Field(default="", max_length=2000)


@router.post("/features/{fid}/conflicts/{index}")
def resolve_conflict(run_id: str, fid: str, index: int, body: ConflictIn, db: Session = Depends(get_db),
                     actor: str = Depends(get_actor)):
    """Decides a conflict between requirements of one feature during Gate B: requirement baseline (step 10). `index` is the conflict's position in
    the feature's conflict list. Body: `resolution` (keep_all, prefer one requirement, or open_question), `prefer` (the req_id that is right) and
    `note` (required unless preferring). Returns the decided conflict.
    """
    _reviewable(db, run_id, actor)
    rs = db.scalar(select(RequirementSet).where(RequirementSet.feature_id == fid, RequirementSet.run_id == run_id))
    if rs is None or not (0 <= index < len(rs.conflicts)):
        raise HTTPException(404, "Conflict not found.")
    conflicts = [dict(c) for c in rs.conflicts]
    cf = conflicts[index]
    if body.resolution == "prefer":
        if body.prefer not in cf["requirements"]:
            raise HTTPException(422, f"Choose one of {', '.join(cf['requirements'])}.")
        for r in db.scalars(select(Requirement).where(Requirement.feature_id == fid,
                                                      Requirement.req_id.in_(cf["requirements"]))):
            r.status = "accepted" if r.req_id == body.prefer else "rejected"
            r.review_note = f"Conflict decided by {actor}: {body.prefer} is correct. {body.note}".strip()
    elif body.resolution == "open_question":
        q = f"Unresolved conflict: {cf['statement']} ({', '.join(cf['requirements'])}). {body.note}".strip()
        rs.open_questions = [*rs.open_questions, q]
    if body.resolution != "prefer" and not body.note.strip():
        raise HTTPException(422, "Add a note explaining the decision.")
    cf.update(resolution=body.resolution, prefer=body.prefer, note=body.note, decided_by=actor)
    rs.conflicts = conflicts
    engine.audit(db, "conflict.decided", run_id=run_id, actor=actor, feature_id=fid, index=index,
                 resolution=body.resolution, prefer=body.prefer)
    db.commit()
    return cf


# ------------------------------------------------------------------ Clarify open questions (between steps 9 and 10)

class ClarifyIn(BaseModel):
    question: str = Field(min_length=3, max_length=4000)
    outcome: Literal["answered", "not_needed"] = "answered"
    answer: str = Field(default="", max_length=4000)
    answered_by: str = Field(default="", max_length=200)
    channel: Literal["", "meeting", "email", "call", "chat", "document", "other"] = ""
    answered_on: str = Field(default="", pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    statement: str | None = Field(default=None, min_length=5, max_length=2000)
    req_type: Literal["business", "functional", "non_functional", "constraint"] = "functional"


@router.get("/clarifications")
def clarifications(run_id: str, db: Session = Depends(get_db)):
    """Clarify open questions, between Consolidate the requirements (step 9) and Approve the requirements (step 10): each feature's open
    questions with their answers. Returns `features` (feature, questions: question, asked, answer), `open`, `answered`, `why_locked` (why
    answers cannot be changed now, or null) and `channels`.
    """
    _run(db, run_id)
    return clarify.view(db, run_id)


@router.post("/features/{fid}/clarifications")
def clarify_question(run_id: str, fid: str, body: ClarifyIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Records the answer to one open question of a feature; needs the work permission. Body: `question` (as listed), `outcome` (answered or
    not_needed), `answer` (or why it is not needed), `answered_by` (the stakeholder), `channel` (meeting, email, call, chat, document or
    other), `answered_on` (YYYY-MM-DD) and, to add a requirement, `statement` and `req_type`. The requirement is proposed: the product
    owner accepts or rejects it in step 10. Recording the same question again replaces the answer. No model is asked.
    """
    _run(db, run_id)
    require(db, run_id, actor, "work", "record answers to open questions")
    try:
        c = clarify.record(db, run_id, fid, actor, question=body.question, outcome=body.outcome, answer=body.answer,
                           answered_by=body.answered_by, channel=body.channel, answered_on=body.answered_on,
                           statement=body.statement, req_type=body.req_type if body.statement else None)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except clarify.CannotClarify as e:
        raise HTTPException(409 if e.locked else 422, str(e)) from e
    db.commit()
    return {"id": c.id, "req_id": c.req_id, "source": clarify.source_text(c)}


@router.delete("/clarifications/{cid}")
def reopen_question(run_id: str, cid: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Takes an answer back: the question is open again, and the requirement the answer added is removed."""
    _run(db, run_id)
    require(db, run_id, actor, "work", "reopen a question")
    try:
        clarify.remove(db, run_id, cid, actor)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except clarify.CannotClarify as e:
        raise HTTPException(409, str(e)) from e
    db.commit()
    return {"ok": True}
