"""Writing single documents again, or for the first time, in a run whose requirements and analysis are approved.

Used by the feature page, the list of all documents and the steps of the pipeline, so all three behave the same: the named
documents get a new version, the others stay as they are, and the run goes on to the review in step 15.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import catalog, code_choice
from app.domain.baselines import approved
from app.domain.project import container_for
from app.llm.router import RoutingError
from app.models import Analysis, DocumentVersion, Feature, PipelineRun, Repository, StageRun, Workspace
from app.pipeline import engine
from app.pipeline.autopilot import job_key, run_quick
from app.pipeline.context import StageContext
from app.pipeline.handlers.stage13_generate import PASTED, latest, prepare, written_last

V = DocumentVersion


class CannotWrite(ValueError):
    pass


def busy_step(db: Session, c, run_id: str) -> int | None:
    if c.jobs.is_running(job_key(run_id)):
        return 13
    return db.scalar(select(StageRun.stage_no).where(StageRun.run_id == run_id, StageRun.status == "running"))


def check_ready(db: Session, c, run_id: str) -> None:
    if busy := busy_step(db, c, run_id):
        raise CannotWrite(f"Step {busy} of this run is working. Try again when it has finished.")
    if engine.get_stage(db, run_id, 12).status != "completed" or not all(approved(db, run_id, k) for k in ("source", "requirement", "architecture")):
        first = next((s.stage_no for s in sorted(db.get(PipelineRun, run_id).stages, key=lambda s: s.stage_no) if s.status != "completed"), 12)
        raise CannotWrite(f"Documents are written from approved requirements and analysed code. Finish steps {first} to 12 of this run first."
                          if first < 12 else "Documents are written from approved requirements and analysed code. Finish step 12 of this run first.")


def analysis_of(db: Session, run_id: str, fid: str) -> Analysis | None:
    return db.scalar(select(Analysis).where(Analysis.run_id == run_id, Analysis.feature_id == fid))


def check_repositories(db: Session, run_id: str, items: list[dict], names: list[str] | None) -> None:
    if names is None:
        return
    for fid in {x["feature_id"] for x in items}:
        have = {r["repo"] for r in code_choice.readable(analysis_of(db, run_id, fid))}
        if have and not have & set(names):
            raise CannotWrite("Choose at least one repository that was read in step 11: " + ", ".join(sorted(have)) + ".")


def select_documents(db: Session, f: Feature, codes: list[str]) -> None:
    """Add the documents to the feature. Ones that were chosen earlier but do not exist (deleted, or never written) are left
    out, so nobody is asked about them."""
    have = set(db.scalars(select(V.code).where(V.run_id == f.run_id, V.feature_id == f.id, V.is_latest.is_(True), V.code != catalog.MANUAL_UI)))
    f.documents = catalog.for_run(db, f.run_id).ordered(list(have | set(codes)))
    f.doc_mode = "custom"


def start(db: Session, c, run_id: str, items: list[dict], actor: str, model: str | None = None, feedback: str = "",
          repositories: list[str] | None = None) -> None:
    """Write `items` ([{feature_id, code}]) as new versions. Without items only what is missing in the steps after 12 is done.
    `repositories`: of the analysed ones, those whose code is used. None: as last time. Commits, and works in the background."""
    check_ready(db, c, run_id)
    check_repositories(db, run_id, items, repositories)
    only = [{"feature_id": x["feature_id"], "code": x["code"], **({"feedback": feedback.strip()} if feedback.strip() else {}),
             **({"repositories": repositories} if repositories is not None else {})} for x in items]
    for fid in dict.fromkeys(x["feature_id"] for x in only):
        select_documents(db, db.get(Feature, fid), [x["code"] for x in only if x["feature_id"] == fid])
    if engine.get_stage(db, run_id, 13).status != "ready":
        engine.reopen(db, run_id, 13, actor)
    engine.audit(db, "documents.write", run_id=run_id, actor=actor, documents=only, model=model)
    db.commit()
    ws_id = db.get(PipelineRun, run_id).workspace_id
    c.jobs.submit(job_key(run_id), lambda: run_quick(c, run_id, ws_id, actor, only, model))


class _Quiet:
    def emit(self, *a, **k) -> None: ...

    def tick(self, *a, **k) -> None: ...


def preview(db: Session, c, run_id: str, items: list[dict], model: str | None = None, whole: bool = False,
            repositories: list[str] | None = None) -> list[dict]:
    """For each of `items`: would a model write it, and what changed since it was written last. Changes nothing.
    `whole`: for every document of the run, as step 13 does it, which keeps those whose inputs are the same and those a person edited.
    `repositories`: as for `start`. CannotWrite when the run is not ready for it."""
    check_ready(db, c, run_id)
    check_repositories(db, run_id, items, repositories)
    ws = db.get(Workspace, db.get(PipelineRun, run_id).workspace_id)
    ctx = StageContext(run_id=run_id, stage_no=13, workspace={"id": ws.id, "platform": ws.platform, "llm_policy": ws.llm_policy}, container=container_for(c, ws),
                       model_override=model, reporter=_Quiet())
    try:
        gen, feats = prepare(db, ctx)
    except RoutingError as e:
        raise CannotWrite(f"No model can write documents now: {e}") from e
    out, new = [], set()
    project_repos = list(db.scalars(select(Repository).where(Repository.workspace_id == ws.id).order_by(Repository.full_name)))
    for f in feats:
        a = analysis_of(db, run_id, f["feature_id"])
        fid, asked = f["feature_id"], {x["code"] for x in items if x["feature_id"] == f["feature_id"]}
        if whole:
            asked = {code for code in f["documents"] if code in gen.cat.by_code and code != catalog.GAP}
        for code in gen.cat.ordered(list(asked)):
            now, old = latest(db, run_id, fid, code), written_last(db, run_id, fid, code)
            by_model = any(s["llm"] for s in gen.spec(f, code))
            needs = gen.cat.by_code[code]["requires"]
            deps = [latest(db, run_id, fid, d) for d in needs]
            kept = whole and bool(now) and now.status != "changes_requested" and not any((fid, d) in new for d in needs) and (
                now.origin == "human" or now.inputs_fingerprint in (gen.fingerprint(f, code, deps, ""), PASTED))
            choice = not f["topic"] and code_choice.uses_code(code, gen.spec(f, code))
            repos = gen.repos_for(f, code, a, old, repositories)
            why = gen.changes(f, code, deps, old, repos) if by_model and not kept else []
            if by_model and now and now.status == "changes_requested" and now.review_comment:
                why.append(f"A reviewer asked for changes: {now.review_comment[:300]}")
            if by_model and old:
                why += [f"{gen.cat.title(d)} is written again too." for d in needs if (fid, d) in new and f"{gen.cat.title(d)} has changed." not in why]
            if why:
                new.add((fid, code))
            m = gen.model_of(code) if by_model else None
            out.append({"feature_id": fid, "code": code, "feature": f["name"] or f["label"], "title": gen.cat.title(code), "by_model": by_model, "changes": why, "kept": kept,
                        "model": m.split(":", 1)[0] if m else None, "version": now.version if now else None, "written": old.version if old else None,
                        "edited": bool(now and old and now.origin == "human"), "topic": f["topic"],
                        # the analysed repositories to choose from, and those of the project that step 11 did not read for this feature
                        "repositories": [{"repo": r["repo"], "kind": r["kind"], "branch": r.get("branch"), "used": not repos or r["repo"] in repos}
                                         for r in code_choice.readable(a)] if choice else [],
                        "unread": [{"repo": r.full_name, "kind": r.kind} for r in project_repos
                                   if r.full_name not in {x["repo"] for x in code_choice.readable(a)}] if choice else []})
    return out


def being_written(db: Session, c, run_ids: set[str]) -> set[tuple[str, str]]:
    """(feature id, code) of the documents that step 13 is writing now."""
    out: set[tuple[str, str]] = set()
    for run_id in run_ids:
        if busy_step(db, c, run_id) != 13:
            continue
        only = (engine.get_stage(db, run_id, 13).inputs or {}).get("only")
        for f in db.scalars(select(Feature).where(Feature.run_id == run_id)):
            out |= {(f.id, code) for code in f.documents or [] if not only or any(x["feature_id"] == f.id and x["code"] == code for x in only)}
    return out


# ------------------------------------------------------------------ changing the choice of documents later

def change_selection(db: Session, f: Feature, before: list[str]) -> None:
    """After `f.documents` was changed in a run that has documents: a document taken out leaves the run, with all its versions
    kept in the library, and comes back when it is chosen again."""
    now = set(f.documents or [])
    newest: dict[str, V] = {}
    for v in db.scalars(select(V).where(V.run_id == f.run_id, V.feature_id == f.id).order_by(V.version)):
        newest[v.code] = v
    for code, v in newest.items():
        if code in now and code not in before and not v.is_latest:
            v.is_latest = True
        elif code in before and code not in now:
            v.is_latest = False
    db.flush()


def outdate_documents(db: Session, run_id: str, actor: str) -> None:
    """The steps that use the documents have to run again. What was approved before step 13 stays approved."""
    if engine.get_stage(db, run_id, 13).status in ("completed", "failed", "awaiting_review"):
        engine.reopen(db, run_id, 13, actor)
