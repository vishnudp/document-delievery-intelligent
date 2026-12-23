"""Step 6: sources, repositories and branches, Postman collections and Swagger files, missing-source acknowledgements."""
from __future__ import annotations

import asyncio
import hashlib
import re
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.domain import files_only, swagger
from app.domain.branches import branch_dates, choose, feature_terms, list_branches, rank
from app.domain.features import in_scope, label
from app.domain.issues import jira_keys
from app.domain.postman import redact_collection, summarize, uid_from_url, unwrap
from app.domain.project import for_run
from app.domain.storage import run_dir
from app.models import (Feature, FeatureRepo, MissingSourceAck, PipelineRun, PostmanCollection, Repository, Source, StageRun,
                        Workspace)
from app.pipeline import engine
from app.pipeline.handlers.stage06_sources import confluence_page_id, doc_type_of, link_repositories
from app.pipeline.validators import feature_expectations
from app.roles import require

router = APIRouter(prefix="/api", tags=["step 6: sources"])
KEY_RE = re.compile(r"^[A-Z][A-Z0-9]{1,9}-\d{1,7}$")


def _run(db: Session, run_id: str) -> PipelineRun:
    run = db.get(PipelineRun, run_id)
    if run is None:
        raise HTTPException(404, "Run not found.")
    return run


def _editable(db: Session, run_id: str, actor: str) -> PipelineRun:
    run = _run(db, run_id)
    require(db, run_id, actor, "work", "change sources")
    try:
        engine.require_status(db, run_id, 6, "awaiting_review")
    except engine.EngineError as e:
        raise HTTPException(409, str(e)) from e
    return run


def _src(s: Source) -> dict:
    return {k: getattr(s, k) for k in ("id", "category", "doc_type", "title", "ref", "external_id", "version", "mime",
                                       "size", "verification", "relation", "status", "included", "origin", "mock")}


# ------------------------------------------------------------------ repositories (workspace level)

RepoKind = Literal["frontend", "backend", "mobile", "data", "gateway", "shared", "infra", "other"]
_REPO = re.compile(r"(?:(?:https?://)?(?:www\.)?github\.com/|git@github\.com:|ssh://git@github\.com/)?"
                   r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:/(?:tree|blob|commits?|pulls?|issues)(?:/.*)?)?/?"
                   r"(?:[?#].*)?", re.I)


def parse_repo(text: str) -> str | None:
    """owner/name from owner/name, a GitHub link (also to a branch or file) or a clone URL."""
    m = _REPO.fullmatch(text.strip())
    return f"{m.group(1)}/{m.group(2)}" if m else None


async def _link(c: Container, db: Session, ws_id: str, added: list[Repository]) -> None:
    """Runs that are choosing their sources get the new repositories at once."""
    if "github" not in (db.get(Workspace, ws_id).enabled_integrations or []):
        return
    ids = [r.id for r in added if r.status == "ok"]
    runs = db.scalars(select(PipelineRun.id).join(StageRun, StageRun.run_id == PipelineRun.id).where(
        PipelineRun.workspace_id == ws_id, PipelineRun.kind != "requirements", StageRun.stage_no == 6,
        StageRun.status == "awaiting_review")).all() if ids else []
    for run_id in runs:
        await link_repositories(for_run(c, db, run_id), run_id, ids)
    db.expire_all()


class RepoIn(BaseModel):
    full_name: str = Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
    kind: RepoKind


class RepoBulkIn(BaseModel):
    kind: RepoKind
    links: list[str] = Field(min_length=1, max_length=50)


def _repo(r: Repository) -> dict:
    return {k: getattr(r, k) for k in ("id", "full_name", "kind", "default_branch", "branch", "status", "detail", "mock")}


@router.get("/workspaces/{ws_id}/repositories")
def list_repos(ws_id: str, db: Session = Depends(get_db)):
    """Lists the code repositories of a project. Each has id, `full_name` (owner/name), `kind` (frontend, backend, mobile and so on), default
    branch, chosen branch, status, detail and mock.
    """
    return [_repo(r) for r in db.scalars(select(Repository).where(Repository.workspace_id == ws_id)
                                         .order_by(Repository.created_at))]


@router.post("/workspaces/{ws_id}/repositories", status_code=201)
async def add_repo(ws_id: str, body: RepoIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                   actor: str = Depends(get_actor)):
    """Adds a GitHub repository to a project (needs the repositories permission). Body: `full_name` (owner/name) and `kind` (frontend, backend,
    mobile, data, gateway, shared, infra or other). The repository is looked up on GitHub; runs in Source discovery (step 6) get it at once.
    Returns the repository with its status (ok or not_found).
    """
    if db.get(Workspace, ws_id) is None:
        raise HTTPException(404, "Project not found.")
    require(db, ws_id, actor, "repositories", "add repositories")
    if db.scalar(select(Repository).where(Repository.workspace_id == ws_id, Repository.full_name == body.full_name)):
        raise HTTPException(409, f"{body.full_name} is already in the list.")
    info = await c.tools.call("git.get_repo", {"repo": body.full_name})
    r = Repository(workspace_id=ws_id, full_name=body.full_name, kind=body.kind, mock=info.mock,
                   status="ok" if info.ok else "not_found",
                   default_branch=(info.data or {}).get("default_branch") if info.ok else None,
                   detail="" if info.ok else f"Could not read the repository: {info.error}")
    db.add(r)
    engine.audit(db, "repository.added", workspace_id=ws_id, actor=actor, repo=body.full_name, status=r.status)
    db.commit()
    await _link(c, db, ws_id, [r])
    return _repo(r)


@router.post("/workspaces/{ws_id}/repositories/bulk", status_code=201)
async def add_repos(ws_id: str, body: RepoBulkIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                    actor: str = Depends(get_actor)):
    """Add several repositories of one kind. Lines that cannot be added are returned with the reason."""
    if db.get(Workspace, ws_id) is None:
        raise HTTPException(404, "Project not found.")
    require(db, ws_id, actor, "repositories", "add repositories")
    have = {r.full_name.casefold(): r.kind for r in db.scalars(select(Repository).where(Repository.workspace_id == ws_id))}
    names, skipped = [], []
    for link in dict.fromkeys(x.strip() for x in body.links if x.strip()):
        name = parse_repo(link)
        if not name:
            skipped.append({"input": link, "reason": "Not a GitHub repository link or owner/repository."})
        elif name.casefold() in have:
            skipped.append({"input": link, "reason": f"{name} is already listed under {have[name.casefold()]}."})
        else:
            have[name.casefold()] = body.kind
            names.append(name)
    infos = await c.workers.gather_io(c.tools.call("git.get_repo", {"repo": n}) for n in names)
    added = []
    for name, info in zip(names, infos):
        ok = not isinstance(info, BaseException) and info.ok
        r = Repository(workspace_id=ws_id, full_name=name, kind=body.kind, status="ok" if ok else "not_found",
                       mock=not isinstance(info, BaseException) and info.mock,
                       default_branch=(info.data or {}).get("default_branch") if ok else None,
                       detail="" if ok else f"Could not read the repository: {getattr(info, 'error', info)}")
        db.add(r)
        added.append(r)
        engine.audit(db, "repository.added", workspace_id=ws_id, actor=actor, repo=name, status=r.status)
    db.commit()
    await _link(c, db, ws_id, added)
    return {"added": [_repo(r) for r in added], "skipped": skipped}


@router.delete("/workspaces/{ws_id}/repositories/{repo_id}")
def delete_repo(ws_id: str, repo_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Removes a repository from a project (needs the settings permission), together with its links to the features of runs. Nothing is changed on
    GitHub. Returns `deleted` with the repository id.
    """
    require(db, ws_id, actor, "settings", "remove repositories")
    r = db.get(Repository, repo_id)
    if r is None or r.workspace_id != ws_id:
        raise HTTPException(404, "Repository not found.")
    # SQLite does not enforce the cascade; a mapping without its repository breaks the step 6 view
    db.execute(delete(FeatureRepo).where(FeatureRepo.repo_id == repo_id))
    db.delete(r)
    engine.audit(db, "repository.removed", workspace_id=ws_id, actor=actor, repo=r.full_name)
    db.commit()
    return {"deleted": repo_id}


@router.get("/workspaces/{ws_id}/repositories/{repo_id}/branches")
async def repo_branches(ws_id: str, repo_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists the branches of a repository, read from GitHub, with the date of each branch's latest commit when available. Returns `branches`,
    `dates`, `mock` and `error`.
    """
    r = db.get(Repository, repo_id)
    if r is None or r.workspace_id != ws_id:
        raise HTTPException(404, "Repository not found.")
    rows, mock, error = await branch_dates(c.tools, r.full_name)
    if rows is not None:
        return {"branches": [b["name"] for b in rows], "dates": {b["name"]: b["date"] for b in rows}, "mock": mock, "error": None}
    rows, mock, error = await list_branches(c.tools, r.full_name)
    return {"branches": rank([b["name"] for b in rows], []), "dates": {}, "mock": mock, "error": error}


async def _head(c: Container, repo: str, branch: str) -> dict:
    """The branch's latest commit, or a 422 that says why the branch cannot be used."""
    cm = await c.tools.call("git.get_commit", {"repo": repo, "ref": branch})
    if not cm.ok:
        raise HTTPException(422, f"{repo}: GitHub is not connected, so only example branches exist. Connect it "
                                 "under Organisation to use your own." if cm.mock else
                            f"Branch {branch} could not be read in {repo}: {cm.error}")
    return cm.data


class RepoBranchIn(BaseModel):
    branch: str | None = Field(default=None, max_length=200)   # None: latest relevant branch per feature


@router.put("/runs/{run_id}/repositories/{repo_id}/branch")
async def set_repo_branch(run_id: str, repo_id: str, body: RepoBranchIn, db: Session = Depends(get_db),
                          c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Set the branch of a repository for every feature. It is kept for later discoveries. Features whose branch
    was chosen individually keep it."""
    run = _run(db, run_id)
    require(db, run_id, actor, "work", "change sources")
    try:
        engine.require_status(db, run_id, 6, "awaiting_review", "ready", "failed", "stale", "locked")
    except engine.EngineError as e:
        raise HTTPException(409, str(e)) from e
    r = db.get(Repository, repo_id)
    if r is None or r.workspace_id != run.workspace_id:
        raise HTTPException(404, "Repository not found.")
    branch = (body.branch or "").strip() or None
    head = await _head(c, r.full_name, branch) if branch else None
    r.branch, applied, kept = branch, 0, 0
    feats = {f.id: f for f in in_scope(db, run_id)}
    for fr in db.scalars(select(FeatureRepo).where(FeatureRepo.repo_id == repo_id, FeatureRepo.feature_id.in_(list(feats)))):
        if fr.selection_method == "manual":
            kept += 1
            continue
        applied += 1
        if head:
            fr.selected_branch, fr.selected_sha, fr.commit_date = branch, head["sha"], head.get("date")
            fr.selection_method, fr.needs_choice = "repository", False
            fr.rationale = f"Set for this repository by {actor}, at its most recent commit ({head.get('date')})."
        else:
            f = feats[fr.feature_id]
            sel = choose(fr.candidates or [], r.default_branch, feature_terms(f.name, *jira_keys(f)),
                         for_run(c, db, run_id).settings.analysis_branch_policy)
            pick = sel["selected"] or {}
            fr.selected_branch, fr.selected_sha, fr.commit_date = pick.get("name"), pick.get("sha"), pick.get("date")
            fr.selection_method = "automatic" if pick else None
            fr.needs_choice, fr.rationale = sel["needs_choice"], sel["rationale"]
    engine.audit(db, "repository.branch_set", workspace_id=run.workspace_id, run_id=run_id, actor=actor,
                 repo=r.full_name, branch=branch, features=applied, kept=kept)
    db.commit()
    return {**_repo(r), "applied": applied, "kept": kept}


# ------------------------------------------------------------------ per-run view

@router.get("/runs/{run_id}/sources")
def sources(run_id: str, db: Session = Depends(get_db)):
    """Returns what Source discovery (step 6) found for every feature of the run: the `sources` (Jira issues, Confluence pages, files; with type,
    status and whether included), the mapped `repositories` with chosen branch and commit, Postman or Swagger collections and `expectations`
    (sources that seem to be missing). Also returns `shared_postman`, collections shared by all features.
    """
    _run(db, run_id)
    out = []
    shared = [p for p in db.scalars(select(PostmanCollection).where(PostmanCollection.run_id == run_id,
                                                                    PostmanCollection.feature_id.is_(None)))]
    for f in in_scope(db, run_id):
        srcs = db.scalars(select(Source).where(Source.feature_id == f.id).order_by(Source.category, Source.title)).all()
        repos = []
        for fr in db.scalars(select(FeatureRepo).where(FeatureRepo.feature_id == f.id)):
            r = db.get(Repository, fr.repo_id)
            repos.append({"repo": _repo(r), **{k: getattr(fr, k) for k in (
                "id", "included", "mapping", "mapping_reason", "candidates", "selected_branch", "selected_sha",
                "commit_date", "selection_method", "rationale", "needs_choice")}})
        pms = db.scalars(select(PostmanCollection).where(PostmanCollection.feature_id == f.id)).all()
        out.append({"feature": {"id": f.id, "label": label(f), "documents": f.documents, "jira_key": f.jira_key, "files_only": f.files_only},
                    "sources": [_src(s) for s in srcs], "repositories": repos,
                    "postman": [_pm(p) for p in pms], "expectations": feature_expectations(db, run_id, f)})
    return {"features": out, "shared_postman": [_pm(p) for p in shared]}


class ToggleIn(BaseModel):
    ids: list[str] = Field(min_length=1)
    included: bool


@router.patch("/runs/{run_id}/sources")
def toggle_sources(run_id: str, body: ToggleIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Includes or excludes sources while Source discovery (step 6) waits for review; needs the work permission. Body: `ids` (source ids) and
    `included`. Sources that could not be read cannot be included. Returns `updated`, the count changed.
    """
    _editable(db, run_id, actor)
    rows = db.scalars(select(Source).where(Source.run_id == run_id, Source.id.in_(body.ids))).all()
    if body.included and any(r.status != "available" for r in rows):
        raise HTTPException(422, "Sources that could not be read cannot be included.")
    for r in rows:
        r.included = body.included
    engine.audit(db, "sources.toggled", run_id=run_id, actor=actor, count=len(rows), included=body.included)
    db.commit()
    return {"updated": len(rows)}


DocType = Literal["prd", "brd", "frs", "srs", "hld", "lld", "sdd", "api_spec", "design", "test", "other"]


class SourceTypeIn(BaseModel):
    doc_type: DocType


@router.put("/runs/{run_id}/sources/{sid}/type")
def set_source_type(run_id: str, sid: str, body: SourceTypeIn, db: Session = Depends(get_db),
                    actor: str = Depends(get_actor)):
    """Correct what kind of document a source is. Running discovery again keeps the choice."""
    _editable(db, run_id, actor)
    s = db.get(Source, sid)
    if s is None or s.run_id != run_id:
        raise HTTPException(404, "Source not found.")
    if s.category == "jira_issue":
        raise HTTPException(422, "The type of a Jira issue cannot be changed.")
    engine.audit(db, "source.type", run_id=run_id, actor=actor, feature_id=s.feature_id, ref=s.ref,
                 before=s.doc_type, after=body.doc_type)
    s.doc_type, s.meta = body.doc_type, {**(s.meta or {}), "typed_by": actor}
    db.commit()
    return _src(s)


class ManualSourceIn(BaseModel):
    url: str = Field(min_length=3, max_length=1000)
    title: str | None = Field(default=None, max_length=300)
    doc_type: DocType | None = None


class ManualSourcesIn(BaseModel):
    links: list[str] = Field(min_length=1, max_length=50)
    doc_type: DocType | None = None


def _feature(db: Session, run_id: str, fid: str) -> None:
    if fid not in {f.id for f in in_scope(db, run_id)}:
        raise HTTPException(404, "Feature not found in this run.")


async def read_link(c: Container, body: ManualSourceIn) -> Source:
    """The Jira issue or Confluence page behind a link, not saved yet; a 422 that says why if it cannot be read."""
    text = body.url.strip()
    key_m = re.search(r"/browse/([A-Za-z][A-Za-z0-9]+-\d+)", text)
    key = (key_m.group(1) if key_m else text).upper()
    if KEY_RE.match(key):
        r = await c.tools.call("jira.get_issue", {"key": key})
        if not r.ok:
            raise HTTPException(422, f"{key} could not be read: {r.error}")
        s = Source(category="jira_issue", doc_type="linked", external_id=key, ref=text,
                   title=f"{key} {r.data.get('fields', {}).get('summary', '')}",
                   version=r.data.get("fields", {}).get("updated"), mock=r.mock)
    elif pid := await confluence_page_id(c.tools, text, None if c.settings.use_mock_integrations
                                         else c.settings.confluence_base_url):
        r = await c.tools.call("confluence.get_page", {"page_id": pid})
        if not r.ok:
            raise HTTPException(422, f"Confluence page {pid} could not be read: {r.error}")
        title = body.title or r.data.get("title") or text
        s = Source(category="confluence_page", doc_type=body.doc_type or doc_type_of(title), external_id=pid, ref=text,
                   title=title, version=str((r.data.get("version") or {}).get("number")), mock=r.mock)
    else:
        raise HTTPException(422, "Not a Jira issue or a page of your Confluence site. Other sites cannot be read by "
                                 "this app; download the document and upload the file instead.")
    return s


async def _add_link(db: Session, c: Container, run_id: str, fid: str, body: ManualSourceIn, actor: str) -> Source:
    s, text = await read_link(c, body), body.url.strip()
    meta = {"typed_by": actor} if body.doc_type and s.category != "jira_issue" else {}
    existing = db.scalar(select(Source).where(Source.feature_id == fid, Source.category == s.category,
                                              Source.external_id == s.external_id))
    if existing is not None:
        retyped = bool(meta) and existing.doc_type != body.doc_type
        if existing.verification == "verified" and existing.included and not retyped:
            raise HTTPException(409, "This source is already listed and included for the feature.")
        # adding a suggested or excluded source confirms it
        existing.verification, existing.origin, existing.included = "verified", "manual", True
        existing.status, existing.title, existing.version = "available", s.title, s.version
        existing.relation = f"Confirmed by {actor}"
        if meta:
            existing.doc_type, existing.meta = body.doc_type, {**(existing.meta or {}), **meta}
        engine.audit(db, "source.confirmed", run_id=run_id, actor=actor, feature_id=fid, ref=text)
        db.commit()
        return existing
    s.run_id, s.feature_id, s.origin, s.verification, s.meta = run_id, fid, "manual", "verified", meta
    s.relation, s.included, s.status = f"Added by {actor}", True, "available"
    db.add(s)
    engine.audit(db, "source.added", run_id=run_id, actor=actor, feature_id=fid, ref=text)
    db.commit()
    return s


@router.post("/runs/{run_id}/features/{fid}/sources", status_code=201)
async def add_source(run_id: str, fid: str, body: ManualSourceIn, db: Session = Depends(get_db),
                     c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Add a missing source by URL or Jira key. It is fetched to check it exists and you can read it."""
    _editable(db, run_id, actor)
    _feature(db, run_id, fid)
    return _src(await _add_link(db, c, run_id, fid, body, actor))


@router.post("/runs/{run_id}/features/{fid}/sources/bulk", status_code=201)
async def add_sources(run_id: str, fid: str, body: ManualSourcesIn, db: Session = Depends(get_db),
                      c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Add several links at once. Those that cannot be added come back with the reason."""
    _editable(db, run_id, actor)
    _feature(db, run_id, fid)
    added, skipped = [], []
    for link in dict.fromkeys(x.strip() for x in body.links if x.strip()):
        if not 3 <= len(link) <= 1000:
            skipped.append({"input": link[:80], "reason": "Not a link or Jira key."})
            continue
        try:
            added.append(_src(await _add_link(db, c, run_id, fid, ManualSourceIn(url=link, doc_type=body.doc_type), actor)))
        except HTTPException as e:
            skipped.append({"input": link, "reason": str(e.detail)})
    return {"added": added, "skipped": skipped}


def _files_editable(db: Session, run_id: str, fid: str, actor: str) -> None:
    """Files can be added as soon as the features are known: in step 3, or in step 6."""
    _run(db, run_id)
    if engine.get_stage(db, run_id, 3).status != "awaiting_review":
        _editable(db, run_id, actor)
        return _feature(db, run_id, fid)
    require(db, run_id, actor, "work", "add files")
    f = db.get(Feature, fid)
    if f is None or f.run_id != run_id or f.resolution == "excluded":
        raise HTTPException(404, "Feature not found in this run.")


MAX_UPLOAD = 20 * 1024 * 1024
UPLOAD_TYPES = {"pdf": "application/pdf", "txt": "text/plain", "md": "text/markdown", "html": "text/html",
                "htm": "text/html", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
                "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


@router.post("/runs/{run_id}/features/{fid}/source-files", status_code=201)
async def upload_source(run_id: str, fid: str, request: Request, name: str = Query(min_length=3, max_length=300),
                        doc_type: DocType | None = None, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Add a document file, in step 3 or in step 6. The request body is the file itself."""
    _files_editable(db, run_id, fid, actor)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in UPLOAD_TYPES:
        raise HTTPException(422, f"{name}: this format cannot be read. Use PDF, Word (.docx), text, Markdown, HTML or an image.")
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, f"{name} is larger than 20 MB.")
    if not data:
        raise HTTPException(422, f"{name} is empty.")
    digest = hashlib.sha256(data).hexdigest()
    stored = f"{digest[:40]}.{ext}"   # the same file for several features is stored once
    if db.scalar(select(Source).where(Source.feature_id == fid, Source.external_id == f"upload:{stored}")):
        raise HTTPException(409, f"{name} is already listed for this feature.")
    (run_dir(run_id, "uploads") / stored).write_bytes(data)
    s = Source(run_id=run_id, feature_id=fid, category="attachment", doc_type=doc_type or doc_type_of(name), title=name,
               ref=name, external_id=f"upload:{stored}", version=digest[:12], mime=UPLOAD_TYPES[ext], size=len(data),
               origin="manual", verification="verified", relation=f"Uploaded by {actor}", included=True,
               status="available", meta={"typed_by": actor} if doc_type else {})
    db.add(s)
    engine.audit(db, "source.uploaded", run_id=run_id, actor=actor, feature_id=fid, ref=name, sha256=digest)
    db.commit()
    return _src(s)


@router.delete("/runs/{run_id}/features/{fid}/source-files/{sid}")
def remove_file(run_id: str, fid: str, sid: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Take an uploaded file out of the feature. An approved baseline may still need it, so it stays in the storage of the run."""
    _files_editable(db, run_id, fid, actor)
    s = db.get(Source, sid)
    if s is None or s.feature_id != fid or not files_only.is_upload(s):
        raise HTTPException(404, "File not found.")
    engine.audit(db, "source.removed", run_id=run_id, actor=actor, feature_id=fid, ref=s.title)
    db.delete(s)
    db.commit()
    return {"removed": sid}


class RepoChoiceIn(BaseModel):
    included: bool | None = None
    branch: str | None = Field(default=None, max_length=200)


@router.put("/runs/{run_id}/feature-repos/{fr_id}")
async def choose_branch(run_id: str, fr_id: str, body: RepoChoiceIn, db: Session = Depends(get_db),
                        c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Changes one feature's repository mapping during Source discovery (step 6). `fr_id` is the feature-repository mapping id. Body: `included`
    and/or `branch` (pinned to its latest commit). Returns the mapping: id, included, selected_branch, selected_sha, needs_choice and rationale.
    """
    _editable(db, run_id, actor)
    fr = db.get(FeatureRepo, fr_id)
    if fr is None:
        raise HTTPException(404, "Mapping not found.")
    r = db.get(Repository, fr.repo_id)
    if body.included is not None:
        fr.included, fr.mapping = body.included, "confirmed"
    if body.branch:
        branch = body.branch.strip()
        head = await _head(c, r.full_name, branch)
        fr.selected_branch, fr.selected_sha, fr.commit_date = branch, head["sha"], head.get("date")
        # choosing the repository's own branch makes the feature follow the repository again
        fr.selection_method = "repository" if branch == r.branch else "manual"
        fr.needs_choice, fr.mapping = False, "confirmed"
        fr.rationale = f"Chosen by {actor}. Pinned to commit {head['sha'][:10]} ({head.get('date')})."
    engine.audit(db, "repository.branch", run_id=run_id, actor=actor, repo=r.full_name, branch=fr.selected_branch,
                 sha=fr.selected_sha, included=fr.included)
    db.commit()
    return {"id": fr.id, "included": fr.included, "selected_branch": fr.selected_branch, "selected_sha": fr.selected_sha,
            "needs_choice": fr.needs_choice, "rationale": fr.rationale}


# ------------------------------------------------------------------ Postman collections and Swagger files

def _pm(p: PostmanCollection) -> dict:
    return {"format": p.format, **{k: getattr(p, k) for k in ("id", "feature_id", "name", "origin", "source_url", "uid", "sha256",
                                                              "request_count", "folders", "included", "redactions", "mock")}}


class PostmanIn(BaseModel):
    feature_id: str | None = None   # None: shared by every feature in the run
    url: str | None = Field(default=None, max_length=1000)
    content: dict[str, Any] | None = None  # an uploaded collection (v2.x JSON) or Swagger file
    text: str | None = Field(default=None, max_length=swagger.MAX_BYTES)   # an uploaded file as it is: JSON or YAML


@router.post("/runs/{run_id}/postman", status_code=201)
async def add_postman(run_id: str, body: PostmanIn, db: Session = Depends(get_db),
                      c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Adds a Postman collection or Swagger (OpenAPI) file to the run during Source discovery (step 6). Body: `feature_id` (omit to share it with
    every feature), and one of `url` (a Swagger link or a Postman collection link), `content` (the JSON) or `text` (the file as JSON or YAML).
    Secrets in it are redacted before it is saved. Returns the collection: id, format, name, origin, request_count, folders, redactions and
    included.
    """
    _editable(db, run_id, actor)
    mock = False
    uid = None
    if body.text is not None:
        try:
            raw = await asyncio.to_thread(swagger.parse, body.text)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        if not isinstance(raw, dict):
            raise HTTPException(422, "This is neither a Postman collection nor a Swagger file.")
        raw, origin = unwrap(raw), "upload"
    elif body.content is not None:
        raw, origin = unwrap(body.content), "upload"
    elif body.url and not uid_from_url(body.url) and "postman.co" not in body.url:
        try:
            raw, origin = await swagger.read(body.url, c.settings.swagger_private_hosts), "url"
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
    elif body.url:
        uid = uid_from_url(body.url)
        if not uid:
            raise HTTPException(422, "No collection id was found in this link. Copy the collection link from Postman "
                                     "(it contains the collection id), or upload the exported collection file.")
        r = await c.tools.call("postman.get_collection", {"collection_uid": uid})
        if not r.ok:
            raise HTTPException(422, f"The collection could not be read: {r.error}. Upload the exported file instead.")
        raw, origin, mock = unwrap(r.data), "url", r.mock
    else:
        raise HTTPException(422, "Give a Swagger or Postman link, or upload the file.")
    try:
        if swagger.is_spec(raw):
            clean, n = swagger.redact(raw)
            meta = swagger.summarize(clean)
        elif "info" in raw and "item" in raw:
            meta = summarize(raw)
            clean, n = redact_collection(raw)
        else:
            raise ValueError("This is neither a Swagger (OpenAPI) file nor a Postman collection v2.1.")
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    p = PostmanCollection(run_id=run_id, feature_id=body.feature_id, name=meta["name"], origin=origin,
                          source_url=body.url, uid=uid, content=clean, sha256=meta["sha256"],
                          request_count=meta["request_count"], folders=meta["folders"], redactions=n, mock=mock)
    db.add(p)
    engine.audit(db, "swagger.added" if p.format == "swagger" else "postman.added", run_id=run_id, actor=actor, name=p.name, requests=p.request_count,
                 redactions=n)
    db.commit()
    return _pm(p)


@router.patch("/runs/{run_id}/postman/{pid}")
def toggle_postman(run_id: str, pid: str, body: dict[str, bool], db: Session = Depends(get_db),
                   actor: str = Depends(get_actor)):
    """Includes or excludes a Postman or Swagger collection of the run during Source discovery (step 6). `pid` is the collection id. Body:
    {"included": true or false}. Returns the collection.
    """
    _editable(db, run_id, actor)
    p = db.get(PostmanCollection, pid)
    if p is None or p.run_id != run_id:
        raise HTTPException(404, "Collection not found.")
    p.included = bool(body.get("included", p.included))
    db.commit()
    return _pm(p)


# ------------------------------------------------------------------ acknowledgements

class AckIn(BaseModel):
    expectation: str = Field(max_length=40)
    reason: str = Field(min_length=5, max_length=2000)


@router.post("/runs/{run_id}/features/{fid}/missing-acks")
def acknowledge(run_id: str, fid: str, body: AckIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Records why a source that a feature is expected to have is missing, so Source discovery (step 6) can be confirmed without it. Body:
    `expectation` (which kind of source, for example repositories; branch choices cannot be skipped) and `reason`. Returns {expectation, reason,
    actor}.
    """
    _editable(db, run_id, actor)
    if body.expectation == "branches":
        raise HTTPException(422, "Branch choices cannot be skipped. Choose a branch, or exclude the repository.")
    if body.expectation == "repositories" and re.search(r"github\.com[/:]\w", body.reason, re.I):
        raise HTTPException(422, "This is a repository link, not a reason why there is no code. Add it under Source repositories, so its code is read.")
    a = db.scalar(select(MissingSourceAck).where(MissingSourceAck.feature_id == fid,
                                                 MissingSourceAck.expectation == body.expectation))
    if a is None:
        a = MissingSourceAck(feature_id=fid, expectation=body.expectation, reason="", actor=actor)
        db.add(a)
    a.reason, a.actor = body.reason.strip(), actor
    engine.audit(db, "source.gap_acknowledged", run_id=run_id, actor=actor, feature_id=fid,
                 expectation=body.expectation, reason=a.reason)
    db.commit()
    return {"expectation": a.expectation, "reason": a.reason, "actor": actor}
