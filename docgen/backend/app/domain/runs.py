"""Putting features of the master into a run: into the current one (step 5), into a new run that starts at step 5, or
into a run that creates a topic's documents in one go, without Jira."""
from __future__ import annotations

import hashlib
from dataclasses import asdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain import catalog, files_only
from app.domain.features import issue_fields
from app.domain.issues import jira_keys, jira_url, read_issues
from app.domain.project import container_for
from app.imports.parser import Entry, stats_for
from app.models import (Feature, FeatureRepo, ImportBatch, ImportEntry, MasterFeature, MissingSourceAck, PipelineRun, Repository,
                        Source, StageRun, Workspace)
from app.pipeline import engine
from app.pipeline.handlers.stage05_documents import prepare


def _entry(m: MasterFeature, position: int) -> Entry:
    return Entry(position=position, kind="name_and_key" if m.jira_key else "name", status="ready", name=m.name, aliases=[],
                 jira_key=m.jira_key, url=None, raw_values=[m.name], lines=[], sources=["master"], merged_count=0)


async def _fields(c, m: MasterFeature) -> dict:
    if m.files_only:
        return {**files_only.NO_JIRA, "resolution": "manual", "name": m.name, "files_only": True, "notes": ["Added from the feature list.", files_only.NOTE]}
    if m.jira_issues:
        fields, problems = await read_issues(c, jira_keys(m), m.name)
        return {"resolution": "resolved", "name": m.name, "jira_issues": m.jira_issues,   # kept when Jira cannot be read
                **(fields if not problems else {}), "notes": ["Added from the feature list.", *problems]}
    if not m.jira_key:
        return {"resolution": "manual", "name": m.name, "notes": ["Added from the feature list."]}
    r = await c.tools.call("jira.get_issue", {"key": m.jira_key}, allowed={"jira.get_issue"})
    if not r.ok:
        return {"resolution": "resolved", "name": m.name, "jira_key": m.jira_key,
                "notes": [f"Added from the feature list. {m.jira_key} could not be read from Jira: {r.error}"]}
    return {"resolution": "resolved", **issue_fields(r.data), "jira_key": m.jira_key, "mock": r.mock,
            "url": None if r.mock else jira_url(c.settings, m.jira_key), "notes": ["Added from the feature list."]}


async def add_feature(c, db: Session, run_id: str, m: MasterFeature, batch: ImportBatch | None = None) -> Feature:
    """The run's feature for this master feature, set to Create. Also added to the run's import, so that running
    step 3 again keeps it."""
    f = db.scalar(select(Feature).where(Feature.run_id == run_id, Feature.master_id == m.id))
    if f is not None and f.resolution in ("resolved", "manual"):
        if f.action not in ("create", "update"):
            f.action, f.documents, f.doc_mode = "create", [], None
        return f
    fields = await _fields(c, m)
    batch = batch or db.get(ImportBatch, (engine.get_stage(db, run_id, 2).output or {}).get("batch_id") or "")
    entry_ids = []
    if batch:
        pos = (db.scalar(select(func.max(ImportEntry.position)).where(ImportEntry.batch_id == batch.id)) or 0) + 1
        e = ImportEntry(batch_id=batch.id, files_only=m.files_only, **asdict(_entry(m, pos)))
        db.add(e)
        db.flush()
        entry_ids = [e.id]
    if f is None:
        n = (db.scalar(select(func.max(Feature.position)).where(Feature.run_id == run_id)) or 0) + 1
        f = Feature(run_id=run_id, master_id=m.id, position=n, entry_ids=entry_ids, input_label=m.name[:300])
        db.add(f)
    for k, v in fields.items():
        setattr(f, k, v)
    f.action, f.documents, f.doc_mode = "create", [], None
    f.existing_docs = {"status": "not_checked", "detail": "Added from the feature list, so the docs site was not checked."}
    db.flush()
    files_only.bring_uploads(db, f)
    return f


def last_start(db: Session, ws_id: str) -> StageRun | None:
    """Step 1 (Start) as it was last finished in the project, by a run of any kind."""
    return db.scalar(select(StageRun).join(PipelineRun, PipelineRun.id == StageRun.run_id).where(
        PipelineRun.workspace_id == ws_id, StageRun.stage_no == 1, StageRun.status == "completed").order_by(
        StageRun.completed_at.desc()).limit(1))


def empty_run(db: Session, ws_id: str, kind: str, actor: str) -> PipelineRun:
    """A new run of this kind at step 2 (Bulk import), with step 1 carried over when the project finished it before; else at step 1.
    A run of the same kind into which nothing was imported yet is used instead of leaving an empty run behind."""
    last = db.scalar(select(PipelineRun).where(PipelineRun.workspace_id == ws_id, PipelineRun.quick.is_(None), PipelineRun.kind == kind)
                     .order_by(PipelineRun.created_at.desc()).limit(1))
    if last is not None and engine.get_stage(db, last.id, 2).attempt == 0 and engine.get_stage(db, last.id, 2).status in ("locked", "ready"):
        return last
    run = engine.create_run(db, ws_id, kind)
    if (s1 := last_start(db, ws_id)) is not None:
        _carry_start(db, run, s1)
    engine.audit(db, "run.started", workspace_id=ws_id, run_id=run.id, actor=actor, kind=kind)
    return run


async def new_run(c, db: Session, ws_id: str, masters: list[MasterFeature], actor: str, kind: str = engine.DOCUMENTATION) -> PipelineRun:
    """A run whose steps 1 to 4 are already done: step 1 is carried over, the features come from the master."""
    last = db.scalar(select(PipelineRun).where(PipelineRun.workspace_id == ws_id, PipelineRun.quick.is_(None), PipelineRun.kind == kind)
                     .order_by(PipelineRun.created_at.desc()))
    own = engine.get_stage(db, last.id, 1) if last is not None else None
    s1 = own if own is not None and own.status == "completed" else last_start(db, ws_id) if kind != engine.DOCUMENTATION else own
    if s1 is None or s1.status != "completed":
        raise engine.EngineError("Finish step 1 (Start) of this project first.")
    if last is not None and engine.get_stage(db, last.id, 2).attempt == 0:
        run = last   # nothing was imported yet: use it instead of leaving an empty run behind
        if own.status != "completed":
            _carry_start(db, run, s1)
    else:
        run = engine.create_run(db, ws_id, kind)
        _carry_start(db, run, s1)
    await _fill(c, db, run, masters, actor)
    engine.audit(db, "run.from_feature_list", workspace_id=ws_id, run_id=run.id, actor=actor, features=[m.name for m in masters], kind=kind)
    return run


def _carry_start(db: Session, run: PipelineRun, s1: StageRun) -> None:
    n1 = engine.get_stage(db, run.id, 1)
    n1.attempt, n1.started_at = 1, s1.started_at
    engine.complete(db, run.id, 1, s1.output, s1.warnings)


async def _fill(c, db: Session, run: PipelineRun, masters: list[MasterFeature], actor: str) -> None:
    """Steps 2 to 4 of a run whose features come from the master."""
    ws_id = run.workspace_id
    settings = container_for(c, db.get(Workspace, ws_id)).settings
    stats = {**stats_for([_entry(m, i) for i, m in enumerate(masters, 1)], len(masters), 0, "list", 0), "similarity_checked": True}
    text = "\n".join(f"{m.name} ({m.jira_key})" if m.jira_key else m.name for m in masters)
    name = f"From the feature list: {masters[0].name}"[:100] + (f" and {len(masters) - 1} more" if len(masters) > 1 else "")
    batch = ImportBatch(workspace_id=ws_id, run_id=run.id, name=name, raw_text=text, browse_items=[],
                        options={"split_commas": False}, text_sha256=hashlib.sha256(text.encode()).hexdigest(),
                        status="saved", stats=stats, created_by=actor)
    db.add(batch)
    db.flush()
    for m in masters:
        await add_feature(c, db, run.id, m, batch)
    n_key = sum(1 for m in masters if jira_keys(m))
    for no, out in ((2, {"batch_id": batch.id, "batch_name": name, "stats": stats}),
                    (3, {"features": len(masters), "merged": 0, "counts": {"resolved": n_key, "manual": len(masters) - n_key,
                                                                           "ambiguous": 0, "unmatched": 0}}),
                    (4, {"counts": {"create": len(masters), "update": 0, "skip": 0}, "docs_repo": settings.docs_repo,
                         "docs_path": settings.docs_features_path})):
        st = engine.get_stage(db, run.id, no)
        st.attempt = 1
        engine.complete(db, run.id, no, out, [])


async def quick_run(c, db: Session, ws_id: str, m: MasterFeature, request: dict, repos: list[tuple[Repository, str, dict]],
                    sources: list[Source], actor: str) -> PipelineRun:
    """A run for one topic without Jira, ready for step 7. The form already holds everything steps 1 to 6 ask for.
    repos: (repository, branch, its latest commit)."""
    run = engine.create_run(db, ws_id)
    run.quick = {**request, "started_by": actor}
    s1 = db.scalar(select(StageRun).join(PipelineRun, PipelineRun.id == StageRun.run_id).where(
        PipelineRun.workspace_id == ws_id, StageRun.stage_no == 1, StageRun.status == "completed").order_by(
        StageRun.completed_at.desc()).limit(1))
    if s1:
        _carry_start(db, run, s1)
    await _fill(c, db, run, [m], actor)
    f = db.scalar(select(Feature).where(Feature.run_id == run.id))
    prepare(f, catalog.for_run(db, run.id), True)
    f.documents, f.doc_mode = request["documents"], "custom"
    for r, branch, head in repos:
        db.add(FeatureRepo(feature_id=f.id, repo_id=r.id, included=True, mapping="confirmed", mapping_reason=f"Chosen by {actor}.",
                           candidates=[], selected_branch=branch, selected_sha=head["sha"], commit_date=head.get("date"),
                           selection_method="manual", needs_choice=False,
                           rationale=f"Chosen by {actor}, at its most recent commit ({head.get('date')})."))
    for s in sources:
        s.run_id, s.feature_id, s.origin, s.verification, s.included, s.status = run.id, f.id, "manual", "verified", True, "available"
        db.add(s)
    if not any(s.category != "jira_issue" for s in sources):
        db.add(MissingSourceAck(feature_id=f.id, expectation="requirements_doc", actor=actor,
                                reason="Created without Jira: no notes or documents were given, only code."))
    if not repos:
        db.add(MissingSourceAck(feature_id=f.id, expectation="repositories", actor=actor,
                                reason="Created without Jira: no repository was chosen, only notes or documents."))
    for no, out in ((5, {"features": 1, "documents": len(f.documents)}), (6, {"features": 1, "failed": 0, "sources": len(sources)})):
        engine.get_stage(db, run.id, no).attempt = 1
        engine.complete(db, run.id, no, out, [])
    engine.audit(db, "run.without_jira", workspace_id=ws_id, run_id=run.id, actor=actor, topic=m.name, documents=f.documents,
                 repositories=[f"{r.full_name}@{b}" for r, b, _ in repos])
    return run
