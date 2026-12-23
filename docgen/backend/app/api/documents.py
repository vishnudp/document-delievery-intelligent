"""Steps 11-15: analysis results, documents, reviews, edits, GAP overrides, targeted regeneration, diagrams."""
from __future__ import annotations

import base64
import io
import posixpath
import re
import zipfile
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.api.site import readable
from app.auth import is_reader
from app.container import Container
from app.domain import catalog, docbuild
from app.domain.baselines import approved
from app.domain.code import normalize_path
from app.domain.features import in_scope, label
from app.domain.storage import run_dir, safe_child
from app.domain.validate_docs import UNSTATED, drop_unused_sources, markdown_issues
from app.llm.router import WRITING, RoutingError, WorkspaceLLMPolicy
from app.models import Analysis, DocumentVersion, Feature, MasterFeature, PipelineRun, Workspace
from app.pipeline import engine, rewrite
from app.pipeline.handlers.stage13_generate import save_version
from app.pipeline.stages import STAGE_BY_NO
from app.roles import GATE, can, require

router = APIRouter(prefix="/api/runs/{run_id}", tags=["steps 11-15"])


def _run(db: Session, run_id: str) -> PipelineRun:
    r = db.get(PipelineRun, run_id)
    if r is None:
        raise HTTPException(404, "Run not found.")
    return r


@router.get("/analysis")
def analysis(run_id: str, db: Session = Depends(get_db)):
    """Returns the results of Code and API analysis (step 11) for every feature of the run. Each entry has the feature, the repositories and files
    read, `endpoints`, `data_models`, `client_calls`, the generated `openapi` with its validation errors, `reconciliation`, `diagrams`,
    `change_impact`, `warnings` and `stats`.
    """
    _run(db, run_id)
    out = []
    for a in db.scalars(select(Analysis).where(Analysis.run_id == run_id)):
        f = db.get(Feature, a.feature_id)
        out.append({"feature": {"id": f.id, "label": label(f), "action": f.action},
                    **{k: getattr(a, k) for k in ("status", "repos", "files", "endpoints", "data_models", "client_calls",
                                                  "openapi", "openapi_valid", "openapi_errors", "reconciliation",
                                                  "diagrams", "change_impact", "warnings", "stats")}})
    return {"features": out}


def _doc_meta(v: DocumentVersion, f: Feature | None = None, cat: catalog.Catalog = catalog.BUILTIN) -> dict:
    return {"id": v.id, "feature_id": v.feature_id, "feature": label(f) if f else None, "code": v.code, "doc_key": v.doc_key or v.code,
            "doc_title": cat.by_code.get(v.code, {}).get("title", v.title), "title": v.title,
            "version": v.version, "status": v.status,
            "origin": v.origin, "citations": len(v.citations), "unknowns": v.unknowns,
            "open_questions": len(v.open_questions), "issues": v.issues or [], "reviewed_by": v.reviewed_by,
            "review_comment": v.review_comment, "stale": v.stale, "stale_reasons": v.stale_reasons,
            "diagrams": [{k: d.get(k) for k in ("key", "title", "status", "svg", "error", "mermaid")} for d in v.diagrams],
            "path": v.content.get("path"), "models": v.models, "created_by": v.created_by, "created_at": v.created_at}


@router.get("/documents")
def documents(run_id: str, db: Session = Depends(get_db)):
    """Lists the latest version of every document generated in the run (Generation engine, step 13). Each item has id, feature, `code` and
    `doc_title` (document type), version, status (draft, approved, changes_requested), origin, issue list, diagrams, path, models and created_at.
    """
    _run(db, run_id)
    rows = db.scalars(select(DocumentVersion).where(DocumentVersion.run_id == run_id, DocumentVersion.is_latest.is_(True))
                      .order_by(DocumentVersion.feature_id, DocumentVersion.code)).all()
    feats = {fid: db.get(Feature, fid) for fid in {v.feature_id for v in rows}}
    cat = catalog.for_run(db, run_id)
    return {"documents": [_doc_meta(v, feats[v.feature_id], cat) for v in rows]}


def _attachment(body: bytes | str, media: str, name: str) -> Response:
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _file_name(v: DocumentVersion, f: Feature | None) -> str:
    return f"{docbuild.slug((f and (f.name or f.jira_key)) or 'feature')}-{posixpath.basename(v.content.get('path') or v.code + '.md')}"


@router.get("/documents.zip")
def documents_zip(run_id: str, db: Session = Depends(get_db)):
    """Every latest document with its rendered diagrams, at any step: no preview or approval is needed."""
    _run(db, run_id)
    rows = db.scalars(select(DocumentVersion).where(DocumentVersion.run_id == run_id, DocumentVersion.is_latest.is_(True))).all()
    if not rows:
        raise HTTPException(404, "No documents have been generated yet.")
    buf = io.BytesIO()
    written = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for v in rows:
            path = v.content.get("path") or f"{v.feature_id}/{v.code}.md"
            z.writestr(path, v.markdown)
            for d in v.diagrams:
                src = run_dir(run_id, "diagrams") / d["svg"] if d.get("svg") else None
                target = posixpath.join(posixpath.dirname(path), "diagrams", d["svg"]) if src else None
                if src and src.exists() and target not in written:
                    written.add(target)
                    z.write(src, target)
    return _attachment(buf.getvalue(), "application/zip", f"documents-{run_id[:8]}.zip")


@router.get("/documents/{vid}/download")
def download(run_id: str, vid: str, request: Request, db: Session = Depends(get_db)):
    """One document as a Markdown file that works alone: diagram images become Mermaid code again."""
    v = _readable(db, run_id, vid, request)
    source = {d["svg"]: d["mermaid"] for d in v.diagrams if d.get("svg") and d.get("mermaid")}
    md = re.sub(r"!\[[^\]]*\]\(diagrams/([^)\s]+)\)",
                lambda m: f"```mermaid\n{source[m.group(1)]}\n```" if m.group(1) in source else m.group(0), v.markdown)
    screens = {d["svg"]: run_dir(run_id, "diagrams") / d["svg"] for d in v.diagrams if d.get("svg") and not d.get("mermaid")}
    md = re.sub(r"\]\(diagrams/([^)\s]+)\)", lambda m: f"](data:image/svg+xml;base64,{base64.b64encode(screens[m.group(1)].read_bytes()).decode()})"
                if m.group(1) in screens and screens[m.group(1)].exists() else m.group(0), md)
    return _attachment(md, "text/markdown; charset=utf-8", _file_name(v, db.get(Feature, v.feature_id)))


def _readable(db: Session, run_id: str, vid: str, request: Request) -> DocumentVersion:
    """A reader only gets approved versions that the docs site shows."""
    v = db.get(DocumentVersion, vid)
    if v is None or v.run_id != run_id or (is_reader(request) and v.id not in readable(db, db.get(PipelineRun, run_id).workspace_id)):
        raise HTTPException(404, "Document not found.")
    return v


@router.get("/documents/{vid}")
def document(run_id: str, vid: str, request: Request, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Returns one document version with its Markdown, its metadata, open questions, issues and the history of earlier versions. `can_edit` and
    `can_approve` tell whether the caller may edit or approve it now. Readers only get approved versions shown on the docs site.
    """
    v = _readable(db, run_id, vid, request)
    if is_reader(request):
        return {**_doc_meta(v, db.get(Feature, v.feature_id), catalog.for_run(db, run_id)), "issues": [], "review_comment": "", "markdown": v.markdown,
                "open_question_list": [], "gap": None, "history": [], "can_edit": False, "can_approve": False}
    same = (DocumentVersion.master_id == v.master_id, DocumentVersion.doc_key == v.doc_key) if v.master_id else (
        DocumentVersion.run_id == run_id, DocumentVersion.feature_id == v.feature_id, DocumentVersion.code == v.code)
    history = db.scalars(select(DocumentVersion).where(*same).order_by(DocumentVersion.version.desc()))
    meta = _doc_meta(v, db.get(Feature, v.feature_id), catalog.for_run(db, run_id))
    if not meta["feature"] and v.master_id and (m := db.get(MasterFeature, v.master_id)):
        meta["feature"] = m.name   # step 3 ran again since, which replaced the run's features
    mine = can(db, db.get(PipelineRun, run_id).workspace_id, actor)
    newest = v.is_latest and not _newer(db, v)
    return {**meta, "markdown": v.markdown, "can_edit": newest and v.code != catalog.GAP and "work" in mine,
            "can_approve": newest and "approve_documents" in mine,
            "open_question_list": v.open_questions, "gap": v.content.get("gap") if v.code == "J" else None,
            "history": [{"id": h.id, "version": h.version, "status": h.status, "origin": h.origin,
                         "created_by": h.created_by, "created_at": h.created_at, "review_comment": h.review_comment}
                        for h in history]}


@router.get("/diagrams/{name}")
def diagram(run_id: str, name: str):
    """Returns one rendered diagram of the run as an SVG image. `name` is the SVG file name taken from a document's `diagrams` list."""
    try:
        p = safe_child(run_dir(run_id, "diagrams"), name)
    except ValueError:
        raise HTTPException(400, "Invalid file name.")
    if not p.exists() or p.suffix != ".svg":
        raise HTTPException(404, "Diagram not found.")
    return FileResponse(p, media_type="image/svg+xml")


def _gate_open(db, run_id, stage_no, actor, action):
    require(db, run_id, actor, GATE[stage_no], action)
    try:
        engine.require_status(db, run_id, stage_no, "awaiting_review")
    except engine.EngineError as e:
        raise HTTPException(409, str(e)) from e


def _newer(db: Session, v: DocumentVersion) -> bool:
    """Another run has written a later version of the same document."""
    return bool(v.master_id and db.scalar(select(DocumentVersion.id).where(
        DocumentVersion.master_id == v.master_id, DocumentVersion.doc_key == v.doc_key, DocumentVersion.version > v.version).limit(1)))


def _not_working(db: Session, c: Container, run_id: str) -> None:
    """A document is not changed under a step that reads or writes it."""
    if n := rewrite.busy_step(db, c, run_id):
        raise HTTPException(409, f"Step {n} ({STAGE_BY_NO[n].title}) is working. Try again when it has finished; nothing you wrote is lost while this page is open.")


class ReviewIn(BaseModel):
    decision: Literal["approve", "request_changes", "reset"]
    comment: str = Field(default="", max_length=4000)
    accept_problems: bool = False   # approve although the checks found errors


@router.post("/documents/{vid}/review")
def review(run_id: str, vid: str, body: ReviewIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Records a review decision on the latest version of a document during Gate D: document approval (step 15). Body: `decision` (approve,
    request_changes or reset), `comment` (required for request_changes; it is passed to the generator) and `accept_problems` (approve although
    the checks found errors). Needs the approve_documents permission. Returns the document's metadata with its new status.
    """
    v = db.get(DocumentVersion, vid)
    if v and v.run_id == run_id and (v.origin == "human" or v.code == catalog.MANUAL_UI) and body.decision == "approve" and engine.get_stage(db, run_id, 15).status != "awaiting_review":
        # a text that a person edited, or a manual that a person added, can be approved at any time, also when the steps are finished
        require(db, run_id, actor, "approve_documents", "approve documents")
        _not_working(db, c, run_id)
    else:
        _gate_open(db, run_id, 15, actor, "review documents")
    if v is None or v.run_id != run_id or not v.is_latest:
        raise HTTPException(404, "Only the latest version of a document can be reviewed.")
    if body.decision == "request_changes" and not body.comment.strip():
        raise HTTPException(422, "Say what should change; the comment is given to the generator.")
    bad = any(i["severity"] == "error" for i in v.issues or [])
    if body.decision == "approve" and bad and not body.accept_problems:
        raise HTTPException(422, "This document has errors. Edit it, write it again, or approve it with the known errors.")
    v.status = {"approve": "approved", "request_changes": "changes_requested", "reset": "draft"}[body.decision]
    v.review_comment, v.reviewed_by = body.comment.strip(), actor
    engine.audit(db, f"document.{body.decision}", run_id=run_id, actor=actor, version_id=vid, code=v.code,
                 comment=body.comment.strip(), **({"known_errors": True} if bad and body.decision == "approve" else {}))
    db.commit()
    return _doc_meta(v)


class EditIn(BaseModel):
    markdown: str = Field(min_length=10, max_length=500_000)
    comment: str = Field(default="", max_length=2000)
    approve: bool = False       # approve the new version as well, unless the edit brought in an error


def _known(db, run_id, fid):
    req = approved(db, run_id, "requirement")
    rf = next((f for f in (req.snapshot["features"] if req else []) if f["feature_id"] == fid), {})
    a = db.scalar(select(Analysis).where(Analysis.run_id == run_id, Analysis.feature_id == fid))
    return ({r["req_id"] for r in rf.get("requirements", [])}, set(rf.get("rejected", [])),
            {(e["method"], normalize_path(e["path"])) for e in (a.endpoints if a else [])}, bool(a and a.endpoints))


@router.put("/documents/{vid}/markdown")
def edit(run_id: str, vid: str, body: EditIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """A person's edit becomes a new version (origin human), checked with the step 14 rules. No model is asked. Before, during and after
    the review in step 15: a version that was approved stays what readers see until the new one is approved and chosen."""
    require(db, run_id, actor, "work", "edit documents")
    if body.approve:
        require(db, run_id, actor, "approve_documents", "approve documents")
    _not_working(db, c, run_id)
    v = db.get(DocumentVersion, vid)
    if v is None or v.run_id != run_id:
        raise HTTPException(404, "Document not found.")
    if v.code == catalog.GAP:
        raise HTTPException(422, "The GAP analysis is changed on its own page.")
    if not v.is_latest or _newer(db, v):
        raise HTTPException(409, "There is a newer version of this document now. Copy your changes, open the newest version and make them there.")
    reqs, rejected, eps, has_code = _known(db, run_id, v.feature_id)
    markdown = drop_unused_sources(body.markdown, v.markdown)
    # What was wrong before and not reported comes from requirements or code that changed after the document was written, not from this edit
    reported = {i["message"] for i in v.issues or []}
    older = {i["message"] for i in markdown_issues(v.markdown, reqs, rejected, eps, has_code)} - reported
    issues = [i for i in markdown_issues(markdown, reqs, rejected, eps, has_code) if i["message"] not in older]
    new = save_version(db, run_id, v.feature_id, v.code, v.title, v.content, v.models, v.inputs_fingerprint,
                       origin="human", actor=actor)
    new.markdown, new.issues, new.diagrams, new.unknowns = markdown, issues, v.diagrams, markdown.count(UNSTATED)
    new.review_comment = body.comment
    labels = v.content.get("citation_labels", {})
    # keep each original citation whose footnote text is still in the edited document
    new.citations = [cid for cid in v.citations if docbuild.esc(labels.get(cid, cid)) in markdown]
    errors = sum(1 for i in issues if i["severity"] == "error")
    if body.approve and not errors:
        new.status, new.reviewed_by = "approved", actor
        engine.audit(db, "document.approve", run_id=run_id, actor=actor, version_id=new.id, code=v.code, comment=body.comment)
    if engine.get_stage(db, run_id, 15).status == "completed":      # what was approved together has a new member
        try:
            engine.reopen(db, run_id, 15, actor)
        except engine.EngineError as e:
            raise HTTPException(e.status_code, str(e)) from e
    engine.audit(db, "document.edited", run_id=run_id, actor=actor, version_id=new.id, code=v.code,
                 previous=vid, errors=errors)
    db.commit()
    return {**_doc_meta(new), "markdown": new.markdown}


class RegenerateIn(BaseModel):
    items: list[dict] = Field(max_length=2000)   # [{feature_id, code}]. Empty: keep every document and only bring the later steps up to date
    feedback: str = Field(default="", max_length=4000)
    model: str | None = None
    repositories: list[str] | None = Field(default=None, max_length=100)     # use only their code. None: as last time, at first all


class PreviewIn(RegenerateIn):
    whole: bool = False      # what running step 13 would do with every document of the run


def _items(db: Session, run_id: str, body: RegenerateIn) -> list[dict]:
    known = catalog.for_run(db, run_id).by_code
    feats = {f.id for f in in_scope(db, run_id)}
    items = [{"feature_id": x["feature_id"], "code": x["code"]} for x in body.items
             if x.get("code") in known and x["code"] not in (catalog.GAP, catalog.MANUAL_UI) and x.get("feature_id") in feats]
    if body.items and not items:
        raise HTTPException(422, "Name at least one document of this run.")
    return items


@router.post("/regenerate/preview")
def preview(run_id: str, body: PreviewIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """What would happen, for the question before it: which documents a model would write, and what changed. Nothing is written."""
    run = _run(db, run_id)
    require(db, run_id, actor, "work", "regenerate documents")
    check_model(db, c, run.workspace_id, body.model)
    try:
        return {"documents": rewrite.preview(db, c, run_id, _items(db, run_id, body), body.model, body.whole, body.repositories), "skipped": []}
    except rewrite.CannotWrite as e:
        raise HTTPException(409, str(e)) from e


@router.post("/regenerate", status_code=202)
async def regenerate(run_id: str, body: RegenerateIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
               actor: str = Depends(get_actor)):
    """Write only the named documents (again), as new versions, and go on to the review in step 15."""
    run = _run(db, run_id)
    require(db, run_id, actor, "work", "regenerate documents")
    items = _items(db, run_id, body)
    check_model(db, c, run.workspace_id, body.model)
    try:
        rewrite.start(db, c, run_id, items, actor, body.model, body.feedback, body.repositories)
    except (engine.EngineError, rewrite.CannotWrite) as e:
        raise HTTPException(409, str(e)) from e
    return {"regenerating": items}


def check_model(db: Session, c: Container, ws_id: str, model: str | None) -> None:
    """422 when the project may not use the model somebody chose for writing."""
    if model:
        try:
            c.router.resolve(WRITING, WorkspaceLLMPolicy(**(db.get(Workspace, ws_id).llm_policy or {})), model)
        except RoutingError as e:
            raise HTTPException(422, f"{str(e)[0].upper()}{str(e)[1:]}.") from e
