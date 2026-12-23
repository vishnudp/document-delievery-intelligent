"""Each project's feature master and every document version of every feature. Independent of the steps of any run."""
from __future__ import annotations

import hashlib
import io
import posixpath
import re
import zipfile
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.sources import ManualSourceIn, _head, read_link
from app.api.site import on_site
from app.api.deps import get_actor, get_container, get_db
from app.auth import workable
from app.container import Container
from app.domain import catalog, master, menu
from app.domain.docsite import slug
from app.domain.features import issue_fields
from app.domain.project import container_for, for_run
from app.domain.runs import new_run, quick_run
from app.domain.storage import run_dir
from app.imports.parser import clean_name, parse_and_merge
from app.models import (DocumentVersion, Feature, MasterFeature, PipelineRun, Repository, RequirementSet, Source, StageRun,
                        Workspace)
from app.pipeline import engine, rewrite
from app.pipeline.autopilot import REVIEW, job_key, run_quick
from app.pipeline.executor import execute_stage
from app.pipeline.handlers.stage02_import import jira_hosts
from app.pipeline.handlers.stage13_generate import refresh_overview
from app.roles import require

router = APIRouter(prefix="/api/library", tags=["feature master and documents"])


def _can_edit(db: Session, ws_id: str, actor: str) -> None:
    if db.get(Workspace, ws_id) is None:
        raise HTTPException(404, "Project not found.")
    require(db, ws_id, actor, "work", "change the feature list")


def _get(db: Session, mid: str) -> MasterFeature:
    m = db.get(MasterFeature, mid)
    if m is None:
        raise HTTPException(404, "Feature not found.")
    return m


# ------------------------------------------------------------------ feature master

@router.get("/features")
def list_features(request: Request, workspace_id: str | None = None, db: Session = Depends(get_db)):
    """Lists the features in the feature master: of one project when `workspace_id` is given, otherwise of every project the caller can work in.
    Each has id, name, category, Jira key and issues, releases, parent, plus counts of `documents`, `versions` and `runs`, and `latest_at`.
    """
    mine = workable(request)
    docs = {r[0]: r[1:] for r in db.execute(
        select(DocumentVersion.master_id, func.count(DocumentVersion.doc_key.distinct()), func.count(),
               func.max(DocumentVersion.created_at)).group_by(DocumentVersion.master_id))}
    runs = dict(db.execute(select(Feature.master_id, func.count(Feature.run_id.distinct())).group_by(Feature.master_id)).all())
    out = []
    q = select(MasterFeature).order_by(MasterFeature.name)
    for m in db.scalars(q.where(MasterFeature.workspace_id == workspace_id) if workspace_id else q.where(MasterFeature.workspace_id.in_(mine))):
        n_docs, n_versions, at = docs.get(m.id, (0, 0, None))
        out.append({**{k: getattr(m, k) for k in ("id", "workspace_id", "name", "category", "jira_key", "jira_issues", "releases", "parent_id", "position", "created_by", "created_at")},
                    "documents": n_docs, "versions": n_versions, "latest_at": at, "runs": runs.get(m.id, 0)})
    return {"features": out}


class MasterIn(BaseModel):
    workspace_id: str
    category: Literal["product", "other"]
    lines: list[str] = Field(min_length=1, max_length=200)


@router.post("/features", status_code=201)
async def add_features(body: MasterIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                       actor: str = Depends(get_actor)):
    """Add features, one per line. Product features can be a name, a Jira key or a Jira link."""
    _can_edit(db, body.workspace_id, actor)
    c = container_for(c, db.get(Workspace, body.workspace_id))       # the project is named in the body, so it can be one of another organisation of this person
    added, skipped = [], []
    if body.category == "other":
        items = [(line, clean_name(line), None, None) for line in body.lines if line.strip()]
    else:
        parsed = parse_and_merge("\n".join(body.lines), False, [], jira_hosts(c.settings))
        items = [((e["raw_values"] or [e["name"] or e["jira_key"] or ""])[0], e["name"], e["jira_key"],
                  "Not a feature name, Jira key or Jira link." if e["status"] == "not_a_feature" else None)
                 for e in parsed["entries"]]
    for raw, name, key, problem in items:
        if key and not problem:
            r = await c.tools.call("jira.get_issue", {"key": key}, allowed={"jira.get_issue"})
            name = issue_fields(r.data)["name"] if r.ok else None
            problem = None if name else f"{key} could not be read from Jira: {r.error}"
        if not problem and (len(name or "") < 2 or len(name) > 200):
            problem = "Use 2 to 200 characters."
        if not problem and (have := master.find(db, body.workspace_id, key, name)):
            problem = f"'{have.name}' is already in the list."
        if problem:
            skipped.append({"input": raw[:200], "reason": problem})
        else:
            added.append(master.ensure(db, body.workspace_id, key, name, body.category, actor))
    engine.audit(db, "master.added", workspace_id=body.workspace_id, actor=actor, names=[m.name for m in added], category=body.category)
    db.commit()
    return {"added": [{"id": m.id, "name": m.name} for m in added], "skipped": skipped}


class RenameIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)


@router.patch("/features/{mid}")
def rename_feature(mid: str, body: RenameIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Renames a feature in the feature master. Body: `name`. Features whose name comes from Jira cannot be renamed here (422), and the name must be
    unique in the project. Returns {id, name}.
    """
    m, name = _get(db, mid), clean_name(body.name)
    _can_edit(db, m.workspace_id, actor)
    if m.jira_key:
        raise HTTPException(422, "This name comes from Jira. Change the title of the issue there.")
    other = master.find(db, m.workspace_id, None, name)
    if len(name) < 2 or (other and other.id != mid):
        raise HTTPException(409, f"'{name}' is already in the list." if other else "Use at least 2 characters.")
    engine.audit(db, "master.renamed", actor=actor, before=m.name, after=name)
    m.name, m.canon = name, master.canon_name(name)
    db.commit()
    return {"id": m.id, "name": m.name}


class ParentIn(BaseModel):
    parent_id: str | None


@router.put("/features/{mid}/parent")
def set_parent(mid: str, body: ParentIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """The feature this one is shown under in the docs site; null: at the top level."""
    m = _get(db, mid)
    _can_edit(db, m.workspace_id, actor)
    try:
        menu.set_parent(db, m, body.parent_id)
    except menu.MenuError as e:
        raise HTTPException(422, str(e)) from e
    engine.audit(db, "master.parent", workspace_id=m.workspace_id, actor=actor, name=m.name, parent_id=body.parent_id)
    db.commit()
    return {"id": m.id, "parent_id": m.parent_id}


@router.delete("/features/{mid}")
def delete_feature(mid: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Deletes a feature from the feature master. Refused (409) while it has document versions or is used in a run. Returns `deleted` with the
    feature id.
    """
    m = _get(db, mid)
    _can_edit(db, m.workspace_id, actor)
    n = db.scalar(select(func.count()).select_from(DocumentVersion).where(DocumentVersion.master_id == mid))
    if n:
        raise HTTPException(409, f"{m.name} has {n} document version(s). Delete them first.")
    if db.scalar(select(func.count()).select_from(Feature).where(Feature.master_id == mid)):
        raise HTTPException(409, f"{m.name} is used in a run, so it stays in the list.")
    engine.audit(db, "master.removed", actor=actor, name=m.name)
    menu.lift(db, m)
    db.delete(m)
    db.commit()
    return {"deleted": mid}


# ------------------------------------------------------------------ documents

D = DocumentVersion


@router.get("/documents")
def list_documents(request: Request, feature_id: str | None = None, workspace_id: str | None = None, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists every version of every document, newest first, optionally filtered by `feature_id` (feature master id) and `workspace_id`. Each item
    has id, run_id, feature, code, doc_title, version, status, origin, `latest` (newest version of that document), `writing`, `stale`, `on_site`
    (shown on the docs site) and the project.
    """
    return documents_of(db, c, feature_id, workspace_id, workable(request))


def documents_of(db: Session, c: Container, feature_id: str | None = None, workspace_id: str | None = None, mine: set[str] | None = None) -> dict:
    """Every version of every document, newest first. `latest` marks the newest version of each document."""
    q = select(D.id, D.run_id, D.master_id, D.feature_id, D.code, D.doc_key, D.version, D.status, D.origin, D.title, D.stale,
               D.created_by, D.created_at, MasterFeature.name, Workspace.id, Workspace.name).join(
        PipelineRun, PipelineRun.id == D.run_id).join(Workspace, Workspace.id == PipelineRun.workspace_id).join(
        MasterFeature, MasterFeature.id == D.master_id, isouter=True)
    if feature_id:
        q = q.where(D.master_id == feature_id)
    if workspace_id:
        q = q.where(Workspace.id == workspace_id)
    if mine is not None:
        q = q.where(Workspace.id.in_(mine))
    cats: dict[str, catalog.Catalog] = {}
    seen, out = set(), []
    rows = db.execute(q.order_by(MasterFeature.name, D.code, D.version.desc(), D.created_at.desc())).all()
    now = rewrite.being_written(db, c, {r[1] for r in rows})
    working = {(db.get(Feature, fid).master_id, code) for fid, code in now}
    shown = {ws: on_site(db, ws) for ws in {r[14] for r in rows}}
    for r in rows:
        (vid, run_id, mid, fid, code, key, version, status, origin, title, stale, by, at, name, ws_id, ws_name) = r
        cat = cats.setdefault(ws_id, catalog.for_workspace(db, ws_id)) if ws_id not in cats else cats[ws_id]
        ident = (mid or fid, key or code)
        out.append({"id": vid, "run_id": run_id, "master_id": mid, "feature": name or title.split(":")[0], "code": code,
                    "doc_key": key or code, "doc_title": cat.by_code.get(code, {}).get("title", title), "title": title,
                    "version": version, "latest": ident not in seen, "writing": bool(mid) and ident not in seen and (mid, code) in working, "status": status, "origin": origin, "stale": stale,
                    "on_site": vid in shown[ws_id], "created_by": by, "created_at": at, "workspace_id": ws_id, "workspace": ws_name})
        seen.add(ident)
    return {"documents": out}


class IdsIn(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=5000)


def _versions(db: Session, ids: list[str]) -> list[DocumentVersion]:
    return [v for i in dict.fromkeys(ids) if (v := db.get(DocumentVersion, i))]


def _drop_files(db: Session, gone: list[DocumentVersion]) -> None:
    """Remove diagram images that no remaining version of the run uses."""
    for run_id in {v.run_id for v in gone}:
        used = {d.get("svg") for ds in db.scalars(select(D.diagrams).where(D.run_id == run_id)) for d in ds or []}
        for svg in {d.get("svg") for v in gone if v.run_id == run_id for d in v.diagrams or []} - used - {None}:
            (run_dir(run_id, "diagrams") / svg).unlink(missing_ok=True)


@router.post("/documents/delete")
def delete_documents(body: IdsIn, db: Session = Depends(get_db), actor: str = Depends(get_actor), c: Container = Depends(get_container)):
    """Delete document versions for good. Pages already published to the docs site are not touched."""
    rows = _versions(db, body.ids)
    for run_id in {v.run_id for v in rows}:
        require(db, run_id, actor, "delete_documents", "delete documents")
        busy = db.scalar(select(StageRun.stage_no).where(StageRun.run_id == run_id, StageRun.stage_no >= 13,
                                                         StageRun.status == "running"))
        if busy:
            raise HTTPException(409, f"Step {busy} is working on these documents. Try again when it has finished.")
    for v in rows:
        engine.audit(db, "document.deleted", run_id=v.run_id, actor=actor, version_id=v.id, title=v.title, code=v.code,
                     version=v.version, status=v.status)
        db.delete(v)
    db.flush()
    for v in rows:
        if not v.is_latest:
            continue
        st = {n: engine.get_stage(db, v.run_id, n).status for n in (15, 16, 17)}
        prev = db.scalar(select(D).where(D.run_id == v.run_id, D.feature_id == v.feature_id, D.code == v.code)
                         .order_by(D.version.desc()))
        # the run goes back to its previous version, unless its documents were already approved as a set
        if prev and not prev.is_latest and st[15] != "completed" and db.get(Feature, v.feature_id):
            prev.is_latest = True
            prev.status = "draft" if prev.status == "superseded" else prev.status
        f = db.get(Feature, v.feature_id)
        if f and prev is None and v.code in (f.documents or []):      # gone for good: no later step asks for it
            f.documents = [x for x in f.documents if x != v.code]
        if st[16] == "completed" and st[17] != "completed":
            engine.reopen(db, v.run_id, 16, actor)   # the prepared site change still contains the document
    for run_id, fid in {(v.run_id, v.feature_id) for v in rows}:
        if db.get(Feature, fid):
            refresh_overview(db, run_id, fid, for_run(c, db, run_id).settings.docs_features_path)
    _drop_files(db, rows)
    db.commit()
    return {"deleted": len(rows)}


class AgainIn(IdsIn):
    model: str | None = None
    feedback: str = Field(default="", max_length=4000)
    repositories: list[str] | None = Field(default=None, max_length=100)     # use only their code. None: as last time, at first all


def _again(db: Session, c: Container, body: AgainIn, actor: str) -> tuple[dict[str, dict[tuple[str, str], str]], list[dict]]:
    """The documents by the run they are written in, and those that cannot be written with the reason."""
    from app.api.documents import check_model
    from app.api.writing import base_of
    rows = _versions(db, body.ids)
    if not rows:
        raise HTTPException(404, "These documents no longer exist.")
    runs: dict[str, dict[tuple[str, str], str]] = {}
    skipped = []
    for v in rows:
        ws_id = db.get(PipelineRun, v.run_id).workspace_id
        require(db, ws_id, actor, "work", "write documents")
        check_model(db, container_for(c, db.get(Workspace, ws_id)), ws_id, body.model)
        b = base_of(db, v.master_id) if v.master_id else None
        if v.code == catalog.MANUAL_UI:
            skipped.append({"title": v.title, "why": "It is made from the screens of the portal. Create it again on its own page, beside the steps."})
        elif v.code not in catalog.for_run(db, v.run_id).codes:
            skipped.append({"title": v.title, "why": "This document type no longer exists."})
        elif b is None:
            skipped.append({"title": v.title, "why": "Its feature has no approved requirements and analysis now. Finish steps 5 to 12 of its run first."})
        else:
            runs.setdefault(b.run.id, {})[(b.feature.id, v.code)] = v.title
    return runs, skipped


@router.post("/documents/regenerate/preview")
def preview_documents(body: AgainIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """What would happen, for the question before it. Nothing is written."""
    runs, skipped = _again(db, c, body, actor)
    out = []
    for run_id, docs in runs.items():
        try:
            out += rewrite.preview(db, c, run_id, [{"feature_id": f, "code": code} for f, code in docs], body.model, repositories=body.repositories)
        except rewrite.CannotWrite as e:
            skipped += [{"title": t, "why": str(e)} for t in docs.values()]
    return {"documents": out, "skipped": skipped}


@router.post("/documents/regenerate", status_code=202)
async def regenerate_documents(body: AgainIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Write these documents again, each as a new version, whatever feature and run they belong to. One that cannot be written now is
    named with the reason and does not stop the others."""
    runs, skipped = _again(db, c, body, actor)
    started = []
    for run_id, docs in runs.items():
        try:
            rewrite.start(db, c, run_id, [{"feature_id": f, "code": code} for f, code in docs], actor, body.model, body.feedback, body.repositories)
            started.append({"run_id": run_id, "documents": len(docs)})
        except (engine.EngineError, rewrite.CannotWrite) as e:
            db.rollback()
            skipped += [{"title": t, "why": str(e)} for t in docs.values()]
    if not started:
        raise HTTPException(409, f"{skipped[0]['title']}: {skipped[0]['why']}")
    return {"started": started, "skipped": skipped}


@router.post("/documents/zip")
def zip_documents(body: IdsIn, request: Request, db: Session = Depends(get_db)):
    """Downloads the chosen document versions as one ZIP file: one Markdown file per version, in a folder per feature, with their diagram images.
    Body: `ids`, the document version ids. Only versions in projects the caller can work in are included.
    """
    mine = workable(request)
    rows = [v for v in _versions(db, body.ids) if db.get(PipelineRun, v.run_id).workspace_id in mine]
    if not rows:
        raise HTTPException(404, "These documents no longer exist.")
    buf, written = io.BytesIO(), set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for v in rows:
            m = db.get(MasterFeature, v.master_id) if v.master_id else None
            folder = slug(m.name if m else "") or v.feature_id
            stem = posixpath.splitext(posixpath.basename(v.content.get("path") or v.code))[0]
            path = f"{folder}/{stem}-v{v.version}.md"
            z.writestr(path if path not in written else f"{folder}/{stem}-v{v.version}-{v.id[:8]}.md", v.markdown)
            written.add(path)
            for d in v.diagrams:
                target = f"{folder}/diagrams/{d.get('svg')}"
                if d.get("svg") and target not in written and (src := run_dir(v.run_id, "diagrams") / d["svg"]).exists():
                    written.add(target)
                    z.write(src, target)
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="documents.zip"'})


# ------------------------------------------------------------------ new documents

RunKind = Literal["documentation", "requirements"]


class NewRunIn(BaseModel):
    workspace_id: str
    feature_ids: list[str] = Field(min_length=1, max_length=200)
    kind: RunKind = "documentation"      # requirements: Requirement Intelligence (BRD, PRD, FRS; no code, steps 11 and 12 passed over)


@router.post("/runs", status_code=201)
async def create_documents(body: NewRunIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                           actor: str = Depends(get_actor)):
    """Start a run for these features at step 5, where their documents are chosen. Body: workspace_id, feature_ids and `kind`
    (documentation, the default, or requirements). Returns {run_id, workspace_id, kind}."""
    if db.get(Workspace, body.workspace_id) is None:
        raise HTTPException(404, "Project not found.")
    require(db, body.workspace_id, actor, "work", "create documents")
    c = container_for(c, db.get(Workspace, body.workspace_id))
    masters = [_get(db, i) for i in dict.fromkeys(body.feature_ids)]
    if any(m.workspace_id != body.workspace_id for m in masters):
        raise HTTPException(422, "A chosen feature belongs to another project.")
    try:
        run = await new_run(c, db, body.workspace_id, masters, actor, body.kind)
        engine.mark_running(db, run.id, 5, None)
    except engine.EngineError as e:
        db.rollback()
        raise HTTPException(e.status_code, str(e)) from e
    db.commit()
    run_id, ws_id = run.id, body.workspace_id
    c.jobs.submit(f"{run_id}:5", lambda: execute_stage(c, run_id, 5, ws_id, None))
    return {"run_id": run_id, "workspace_id": ws_id, "kind": body.kind}


@router.get("/workspaces/{ws_id}/runs")
def list_runs(ws_id: str, kind: RunKind | None = None, db: Session = Depends(get_db)):
    """Every run of a workspace, newest first, each with its `kind` (documentation or requirements). `kind`: only runs of that kind;
    `number` counts the runs of the project in order, of every kind."""
    runs = list(db.scalars(select(PipelineRun).where(PipelineRun.workspace_id == ws_id).order_by(PipelineRun.created_at)))
    out = []
    for i, r in enumerate(runs, 1):
        if kind and (r.kind or "documentation") != kind:
            continue
        names = [n for n in db.scalars(select(Feature.name).where(Feature.run_id == r.id).order_by(Feature.position))]
        out.append({"id": r.id, "number": i, "kind": r.kind or "documentation", "created_at": r.created_at, "features": len(names),
                    "first_feature": names[0] if names else None, "quick": r.quick is not None})
    return {"runs": out[::-1]}



# ------------------------------------------------------------------ documents without Jira

NEEDS_TEXT = {"C", "I"}        # built from requirements, so from notes or documents
NEEDS_REPOS = {"D", "G", "H"}  # built from code; diagrams and the HLD can also come from notes


class QuickRepo(BaseModel):
    id: str
    branch: str = Field(min_length=1, max_length=200)


class QuickIn(BaseModel):
    workspace_id: str
    name: str = Field(min_length=2, max_length=200)
    documents: list[str] = Field(min_length=1, max_length=40)
    repositories: list[QuickRepo] = Field(default=[], max_length=30)
    notes: str = Field(default="", max_length=60_000)
    links: list[str] = Field(default=[], max_length=30)
    allow_example: bool = False   # GitHub is not connected: use made-up code, to try it out


@router.post("/quick", status_code=201)
async def create_without_jira(body: QuickIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                              actor: str = Depends(get_actor)):
    """Create documents for a topic that has no Jira issue, from chosen repositories and branches, notes and links.
    Everything is checked first; then the run goes through to finished drafts without further questions."""
    if db.get(Workspace, body.workspace_id) is None:
        raise HTTPException(404, "Project not found.")
    require(db, body.workspace_id, actor, "work", "create documents")
    c = container_for(c, db.get(Workspace, body.workspace_id))
    name, notes = clean_name(body.name), body.notes.strip()
    links = list(dict.fromkeys(x.strip() for x in body.links if x.strip()))
    cat = catalog.for_workspace(db, body.workspace_id)
    problems: list[str] = []
    if len(name) < 2:
        problems.append("Give the topic a name of at least 2 characters.")
    codes = [x for x in cat.codes if x in body.documents]
    if set(body.documents) - set(codes):
        problems.append("A chosen document type no longer exists. Reload the page.")
    if not (body.repositories or notes or links):
        problems.append("Choose at least one repository, or describe the topic in the notes.")
    else:
        if not (notes or links) and (x := [d for d in codes if d in NEEDS_TEXT]):
            problems.append(f"{', '.join(cat.title(d) for d in x)} cannot be written from code alone. Add notes or a link, or leave it out.")
        if not body.repositories and (x := [d for d in codes if d in NEEDS_REPOS]):
            problems.append(f"{', '.join(cat.title(d) for d in x)} describes code. Choose a repository, or leave it out.")
    repos, example = [], []
    for want in {r.id: r for r in body.repositories}.values():
        r = db.get(Repository, want.id)
        if r is None or r.workspace_id != body.workspace_id:
            problems.append("A chosen repository is no longer in the list. Reload the page.")
            continue
        try:
            repos.append((r, want.branch.strip(), await _head(c, r.full_name, want.branch.strip())))
        except HTTPException as e:
            problems.append(str(e.detail))
        if r.mock:
            example.append(r.full_name)
    if example and not c.settings.use_mock_integrations and not body.allow_example:
        problems.append(f"GitHub is not connected, so the code of {', '.join(example)} cannot be read. Connect GitHub under Organisation, "
                        "or tick the box to try it with made-up example code.")
    sources: dict[tuple, Source] = {}
    for link in links:
        try:
            if not 3 <= len(link) <= 1000:
                raise HTTPException(422, "Not a link.")
            s = await read_link(c, ManualSourceIn(url=link))
            s.relation, s.meta = f"Added by {actor}", {}
            sources[(s.category, s.external_id)] = s
        except HTTPException as e:
            problems.append(f"{link[:100]}: {e.detail}")
    if problems:
        raise HTTPException(422, {"message": "Some things need a change first.", "problems": problems})
    if notes:
        data = notes.encode()
        digest = hashlib.sha256(data).hexdigest()
        sources["notes"] = Source(category="attachment", doc_type="design", title="Notes", ref="Notes", mime="text/markdown",
                                  external_id=f"upload:{digest[:40]}.md", version=digest[:12], size=len(data), meta={},
                                  relation=f"Written by {actor}")
    m = master.ensure(db, body.workspace_id, None, name, "other", actor)
    request = {"name": m.name, "documents": codes, "notes": notes, "links": links,
               "repositories": [{"id": r.id, "full_name": r.full_name, "branch": b} for r, b, _ in repos]}
    run = await quick_run(c, db, body.workspace_id, m, request, repos, list(sources.values()), actor)
    if notes:
        (run_dir(run.id, "uploads") / sources["notes"].external_id[7:]).write_bytes(data)
    db.commit()
    run_id, ws_id = run.id, body.workspace_id
    c.jobs.submit(job_key(run_id), lambda: run_quick(c, run_id, ws_id, actor))
    return {"run_id": run_id}


def _quick(db: Session, run_id: str) -> PipelineRun:
    run = db.get(PipelineRun, run_id)
    if run is None or not run.quick:
        raise HTTPException(404, "These documents were not found.")
    return run


def _quick_out(c: Container, run: PipelineRun) -> dict:
    st = {s.stage_no: s for s in run.stages}
    waiting = st[REVIEW].status in ("awaiting_review", "completed")
    working = c.jobs.is_running(job_key(run.id)) or any(s.status == "running" for s in run.stages)
    current = next((s for s in run.stages if s.status != "completed"), run.stages[-1])
    status = "working" if working else "ready" if waiting else "stopped"
    return {"run_id": run.id, "workspace_id": run.workspace_id, "created_at": run.created_at, "request": run.quick, "status": status,
            "stage_no": current.stage_no, "progress": current.progress if status == "working" else None,
            "error": None if status != "stopped" else current.error or "The work stopped before it was finished."}


@router.get("/quick")
def list_quick(workspace_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Documents created without Jira in a workspace, newest first. The form starts from the last one of the same topic."""
    rows = db.scalars(select(PipelineRun).where(PipelineRun.workspace_id == workspace_id, PipelineRun.quick.is_not(None))
                      .order_by(PipelineRun.created_at.desc()).limit(100))
    return {"items": [_quick_out(c, r) for r in rows], "document_types": catalog.for_workspace(db, workspace_id).types,
            "example_needs_consent": not c.settings.use_mock_integrations}


@router.get("/quick/{run_id}")
def get_quick(run_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Returns one request to create documents without Jira: its status (working, ready or stopped), the current step, progress, any error, the
    original request, the documents written by it and `warnings` from the steps.
    """
    run = _quick(db, run_id)
    out = _quick_out(c, run)
    f = db.scalar(select(Feature).where(Feature.run_id == run_id))
    docs = []
    for d in documents_of(db, c, f.master_id)["documents"]:
        if d["run_id"] == run_id and d["doc_key"] not in {x["doc_key"] for x in docs}:
            docs.append(d)
    given = bool(run.quick.get("notes") or run.quick.get("links"))
    notes = [w for s in run.stages if s.stage_no in (11, 13, 14) or (s.stage_no == 8 and given) for w in s.warnings or []]
    n = sum(len(r.conflicts) for r in db.scalars(select(RequirementSet).where(RequirementSet.run_id == run_id)))
    if n:
        notes.append(f"Your notes and documents disagree with each other in {n} place(s). Both versions are kept; the SRS lists them.")
    return {**out, "master_id": f.master_id, "documents": docs, "warnings": notes}


@router.post("/quick/{run_id}/resume", status_code=202)
async def resume_quick(run_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Try again from the step that stopped. Documents that failed the checks are written again, the others are kept."""
    run = _quick(db, run_id)
    require(db, run_id, actor, "work", "create documents")
    if _quick_out(c, run)["status"] != "stopped":
        raise HTTPException(409, "These documents are already finished or being worked on.")
    only, check = None, engine.get_stage(db, run_id, 14)
    if check.status == "failed" and (check.output or {}).get("errors"):
        only = [{"feature_id": e["feature_id"], "code": e["code"]} for e in check.output["errors"]]
        engine.reopen(db, run_id, 13, actor)
        db.commit()
    ws_id = run.workspace_id
    c.jobs.submit(job_key(run_id), lambda: run_quick(c, run_id, ws_id, actor, only))
    return {"run_id": run_id}
