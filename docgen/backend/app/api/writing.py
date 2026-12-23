"""One feature's documents, one by one: write a single document (again), bring one from Rovo Chat, and change the prompts."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.api.documents import check_model
from app.api.library import _get
from app.container import Container
from app.domain import catalog, docbuild, master, project, rovo_chat
from app.domain.baselines import approved
from app.domain.docspecs import for_topic
from app.domain.issues import jira_keys
from app.llm.router import DOCUMENT, RoutingError, WorkspaceLLMPolicy
from app.models import DocumentVersion, Feature, FeatureRepo, MasterFeature, PipelineRun, Repository, Workspace
from app.pipeline import engine, rewrite
from app.pipeline.autopilot import job_key, run_quick
from app.pipeline.handlers.stage13_generate import PASTED, ROUTE, latest, refresh_overview, save_version
from app.roles import require

router = APIRouter(prefix="/api/library/features/{mid}", tags=["single documents and prompts"])
V = DocumentVersion


@dataclass
class Base:
    """The run whose approved requirements and code analysis a single document is written from."""

    run: PipelineRun
    feature: Feature


def base_of(db: Session, mid: str) -> Base | None:
    """The newest run of this feature that has been approved up to step 12."""
    for f in db.scalars(select(Feature).join(PipelineRun, PipelineRun.id == Feature.run_id).where(
            Feature.master_id == mid, Feature.action.in_(("create", "update")), PipelineRun.kind == "documentation")   # a requirements run has no code
            .order_by(PipelineRun.created_at.desc())):
        src = approved(db, f.run_id, "source")
        if engine.get_stage(db, f.run_id, 12).status == "completed" and src and approved(db, f.run_id, "requirement") and approved(db, f.run_id, "architecture") \
                and any(x["feature_id"] == f.id for x in src.snapshot["features"]):
            return Base(db.get(PipelineRun, f.run_id), f)
    return None


def _model_note(c: Container, ws: Workspace, alias: str) -> str | None:
    return c.router.blocked(c.router.config.models[alias], WorkspaceLLMPolicy(**(ws.llm_policy or {})))


@router.get("/write")
def plan(mid: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Every document type with the newest version of this feature, and whether it can be written now."""
    m = _get(db, mid)
    ws = db.get(Workspace, m.workspace_id)
    cat, b = catalog.for_workspace(db, m.workspace_id), base_of(db, mid)
    newest: dict[str, V] = {}
    for v in db.scalars(select(V).where(V.master_id == mid).order_by(V.version.desc(), V.created_at.desc())):
        newest.setdefault(v.doc_key or v.code, v)
    policy = WorkspaceLLMPolicy(**(ws.llm_policy or {}))

    def writer(route: str) -> str | None:
        try:
            return c.router.resolve(route, policy).candidates[0].alias
        except RoutingError:
            return None
    docs = []
    for code in cat.codes:
        v = newest.get(cat.doc_key(code))
        t = cat.by_code[code]
        docs.append({"code": code, "doc_key": cat.doc_key(code), "title": t["title"], "custom": t["custom"], "changed_prompt": bool((m.prompts or {}).get(cat.doc_key(code))),
                     "by_model": any(s["llm"] for s in cat.specs[code]), "default_model": writer(DOCUMENT + cat.doc_key(code)),
                     "latest": {"id": v.id, "run_id": v.run_id, "version": v.version, "status": v.status, "created_at": v.created_at, "models": v.models, "origin": v.origin} if v else None})
    why = None if b else ("Documents are written from approved requirements and the analysed code. Press \"Create documents\" once for this feature and finish "
                          "steps 5 to 12. After that, single documents can be written here at any time.")
    models = [{"alias": a, "locality": mc.locality, "whole": mc.whole_document, "blocked": _model_note(c, ws, a)}
              for a, mc in c.router.config.models.items() if mc.configured]
    return {"documents": docs, "why_not": why, "run_id": b.run.id if b else None, "feature_id": b.feature.id if b else None, "busy_step": rewrite.busy_step(db, c, b.run.id) if b else None,
            "jira_keys": jira_keys(b.feature if b else m), "models": models, "default_model": writer(ROUTE)}


def _ready(db: Session, c: Container, m: MasterFeature, codes: list[str]) -> Base:
    known = catalog.for_workspace(db, m.workspace_id).codes
    if bad := [x for x in codes if x not in known]:
        raise HTTPException(422, f"This document type no longer exists: {', '.join(bad)}. Reload the page.")
    b = base_of(db, m.id)
    if b is None:
        raise HTTPException(409, "This feature has no approved requirements and analysis yet. Press \"Create documents\" and finish steps 5 to 12 first.")
    if busy := rewrite.busy_step(db, c, b.run.id):
        raise HTTPException(409, f"Step {busy} of this run is working. Try again when it has finished.")
    return b


class WriteIn(BaseModel):
    codes: list[str] = Field(min_length=1, max_length=40)
    model: str | None = None
    feedback: str = Field(default="", max_length=4000)
    repositories: list[str] | None = Field(default=None, max_length=100)     # use only their code. None: as last time, at first all


@router.post("/write", status_code=202)
async def write(mid: str, body: WriteIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Write only these documents, as new versions. All other documents of the feature stay as they are."""
    m = _get(db, mid)
    require(db, m.workspace_id, actor, "work", "write documents")
    b = _ready(db, c, m, body.codes)
    check_model(db, c, m.workspace_id, body.model)
    try:
        rewrite.start(db, c, b.run.id, [{"feature_id": b.feature.id, "code": x} for x in body.codes], actor, body.model, body.feedback, body.repositories)
    except (engine.EngineError, rewrite.CannotWrite) as e:
        raise HTTPException(409, str(e)) from e
    return {"run_id": b.run.id}


# ------------------------------------------------------------------ Rovo Chat

def _spec(db: Session, m: MasterFeature, b: Base | None, code: str, with_feature: bool = True) -> list[dict]:
    cat = catalog.for_workspace(db, m.workspace_id)
    topic = master.is_topic(db, b.feature) if b else m.category == "other"
    spec = for_topic(code, cat.specs[code]) if topic else cat.specs[code]
    key = cat.doc_key(code)
    return project.named(project.guided(spec, project.current_prompt(db, m.workspace_id), key, (m.prompts or {}).get(key) if with_feature else None), m.name)


@router.get("/documents/{code}/rovo-request")
def rovo_request(mid: str, code: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """The text to paste into Rovo Chat for one document."""
    m = _get(db, mid)
    cat, b = catalog.for_workspace(db, m.workspace_id), base_of(db, mid)
    if code not in cat.by_code:
        raise HTTPException(404, "Document type not found.")
    key = cat.doc_key(code)
    audience = next((s["audience"] for s in cat.specs[code] if s["llm"]), "product and engineering teams")
    keys = jira_keys(b.feature if b else m)
    text = project.instructions(project.current_prompt(db, m.workspace_id), key, c.prompts.get(project.PROMPT_ID).master, m.prompts)
    text = project.fill(text, m.name, cat.heading(code), keys, audience, _platform(db, m), _issues(m, b)).replace("INPUTS.audience", audience)
    repos, reqs = [], []
    if b:
        repos = [f"{r.full_name} (branch {fr.selected_branch})" for fr, r in db.execute(select(FeatureRepo, Repository).join(
            Repository, Repository.id == FeatureRepo.repo_id).where(FeatureRepo.feature_id == b.feature.id, FeatureRepo.included.is_(True))).all()]
        reqs = next((f["requirements"] for f in approved(db, b.run.id, "requirement").snapshot["features"] if f["feature_id"] == b.feature.id), [])
    live = not any(i.mock for n, i in c.tools.integrations().items() if n == "jira")
    return {"text": rovo_chat.request(m.name, cat.heading(code), keys, _spec(db, m, b, code), text, repos, reqs, c.settings.jira_base_url if live else None),
            "jira_keys": keys, "can_save": b is not None, "jira_url": c.settings.jira_base_url if live else None}


class PasteIn(BaseModel):
    markdown: str = Field(min_length=40, max_length=500_000)


@router.post("/documents/{code}/paste", status_code=201)
async def paste(mid: str, code: str, body: PasteIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Save the answer of Rovo Chat as the next version of a document. It is checked and reviewed like every other one."""
    m = _get(db, mid)
    require(db, m.workspace_id, actor, "work", "add documents")
    b = _ready(db, c, m, [code])
    cat, f, run_id = catalog.for_run(db, b.run.id), b.feature, b.run.id
    md = rovo_chat.parse(body.markdown)
    title = cat.document_title(f.name or m.name, code)
    settings = project.container_for(c, db.get(Workspace, m.workspace_id)).settings
    note = f"Written with Rovo Chat and added by {actor}. Its statements were not checked against the approved sources by this app."
    feature = {"name": f.name, "jira_key": f.jira_key, "existing_docs": f.existing_docs, "action": f.action}
    content = {"sections": rovo_chat.sections(md), "open_questions": [], "provenance": note, "citation_labels": {},
               "path": docbuild.site_path(feature, code, settings.docs_features_path, cat)}
    rewrite.select_documents(db, b.feature, [code])
    v = save_version(db, run_id, f.id, code, title, content, ["rovo-chat"], PASTED, origin="human", actor=actor)
    v.markdown = rovo_chat.with_title(md, title, note)
    refresh_overview(db, run_id, f.id, settings.docs_features_path)
    try:
        if engine.get_stage(db, run_id, 13).status != "completed":
            engine.pass_over(db, run_id, 13, f"{actor} added a document written with Rovo Chat.")
        if engine.get_stage(db, run_id, 14).status not in ("ready", "locked"):
            engine.reopen(db, run_id, 14, actor)
    except engine.EngineError as e:
        raise HTTPException(e.status_code, str(e)) from e
    engine.audit(db, "document.pasted", run_id=run_id, actor=actor, version_id=v.id, code=code, version=v.version)
    db.commit()
    ws_id, out = b.run.workspace_id, {"id": v.id, "version": v.version, "run_id": run_id}
    c.jobs.submit(job_key(run_id), lambda: run_quick(c, run_id, ws_id, actor))
    return out


# ------------------------------------------------------------------ prompts of one feature

class FeaturePromptIn(BaseModel):
    extra: str = Field(default="", max_length=10_000)
    sections: dict[str, Annotated[str, Field(max_length=4000)]] = Field(default={}, max_length=40)


@router.get("/prompts")
def get_prompts(mid: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """What every section of every document of this feature is asked to say. `default`: what applies without a change here."""
    m = _get(db, mid)
    cat, b, p = catalog.for_workspace(db, m.workspace_id), base_of(db, mid), project.current_prompt(db, m.workspace_id)
    out = []
    for code in cat.codes:
        key = cat.doc_key(code)
        own = (m.prompts or {}).get(key) or {}
        secs = [s for s in _spec(db, m, b, code, with_feature=False) if s["llm"]]
        if secs:
            out.append({"code": code, "doc_key": key, "title": cat.title(code), "extra": own.get("extra", ""), "project_extra": ((p.documents if p else None) or {}).get(key, ""),
                        "sections": [{"key": s["key"], "title": s["title"], "diagram": s.get("diagram"), "table": s.get("table"), "default": s["guidance"], "own": (own.get("sections") or {}).get(s["key"])} for s in secs]})
    shared = project.instructions(p, "", c.prompts.get(project.PROMPT_ID).master)
    return {"feature": m.name, "documents": out, "master": {"default": _filled(db, m, b, shared), "own": ((m.prompts or {}).get(project.MASTER) or {}).get("text"), "limit": project.MASTER_CHARS}}


def _platform(db: Session, m: MasterFeature) -> str:
    return db.get(Workspace, m.workspace_id).platform


def _issues(m: MasterFeature, b: Base | None) -> list[dict]:
    return (b.feature.jira_issues if b else None) or m.jira_issues or []


def _filled(db: Session, m: MasterFeature, b: Base | None, text: str) -> str:
    """The master prompt as it is for this feature. Document and reader differ from document to document and stay open."""
    return project.fill(text, m.name, project.DOCUMENT, jira_keys(b.feature if b else m), project.AUDIENCE, _platform(db, m), _issues(m, b))


class FeatureMasterIn(BaseModel):
    text: str = Field(default="", max_length=project.MASTER_CHARS)      # empty: the one of the project again


@router.put("/prompts")
def put_master(mid: str, body: FeatureMasterIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """The master prompt of one feature. Used when a document is written next."""
    m = _get(db, mid)
    require(db, m.workspace_id, actor, "work", "change the prompts of a feature")
    text = body.text.strip()
    if text and len(text) < 10:
        raise HTTPException(422, "The master prompt is too short.")
    same = text == get_prompts(mid, db, c)["master"]["default"].strip()
    m.prompts = {**{k: v for k, v in (m.prompts or {}).items() if k != project.MASTER}, **({project.MASTER: {"text": text}} if text and not same else {})}
    engine.audit(db, "feature.prompt", workspace_id=m.workspace_id, actor=actor, feature=m.name, document="master", changed=["text"] if text and not same else [])
    db.commit()
    return get_prompts(mid, db, c)


@router.put("/prompts/{doc_key}")
def put_prompt(mid: str, doc_key: str, body: FeaturePromptIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Used when a document is written next. Documents that exist are not touched."""
    m = _get(db, mid)
    require(db, m.workspace_id, actor, "work", "change the prompts of a feature")
    cat = catalog.for_workspace(db, m.workspace_id)
    code = next((x for x in cat.codes if cat.doc_key(x) == doc_key), None)
    if code is None:
        raise HTTPException(404, "Document type not found.")
    secs = project.changed_sections({doc_key: body.sections}, {doc_key: _spec(db, m, base_of(db, mid), code, with_feature=False)}).get(doc_key, {})
    own = {**({"extra": body.extra.strip()} if body.extra.strip() else {}), **({"sections": secs} if secs else {})}
    m.prompts = {**{k: v for k, v in (m.prompts or {}).items() if k != doc_key}, **({doc_key: own} if own else {})}
    engine.audit(db, "feature.prompt", workspace_id=m.workspace_id, actor=actor, feature=m.name, document=doc_key, changed=[*(["extra"] if "extra" in own else []), *secs])
    db.commit()
    return get_prompts(mid, db, c)
