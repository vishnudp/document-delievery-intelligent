"""The background job of the GAP analysis (app/domain/gap.py): one feature, only when a person starts it.

Results are saved after every request to the model, so a stopped or interrupted check continues where it was.
"""
from __future__ import annotations

import asyncio
import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain import code as cd
from app.domain import evidence, gap, master, project, tickets
from app.domain.baselines import approved
from app.domain.issues import jira_keys
from app.models import Baseline, Feature, GapCheck, GapCode, PipelineRun, Workspace, utcnow
from app.pipeline import engine
from app.pipeline.context import StageContext, StageFailed, about
from app.pipeline.handlers.stage11_analysis import read_repo
from app.pipeline.turns import Turns, runs_locally, together, turns_for
from app.prompts.runner import GuardFailure

log = logging.getLogger("docgen.gap")
CALLS_AS = 0      # these model calls belong to no step


def job_key(run_id: str, fid: str) -> str:
    return f"{run_id}:gap:{fid}"


class Quiet:
    """Progress is kept on the GapCheck row; no step is running."""

    def emit(self, *a, **k) -> None: ...

    def tick(self, *a, **k) -> None: ...


def row_of(db: Session, run_id: str, fid: str) -> GapCheck | None:
    return db.scalar(select(GapCheck).where(GapCheck.run_id == run_id, GapCheck.feature_id == fid))


def started(row: GapCheck | None) -> bool:
    """Somebody has compared this feature, or changed a result."""
    return bool(row and (row.items or row.code or (row.progress or {}).get("compared")))


def baselines(db: Session, run_id: str) -> tuple[Baseline | None, Baseline | None]:
    return approved(db, run_id, "source"), approved(db, run_id, "requirement")


class State:
    """One feature: its requirements, its code and every current result."""

    def __init__(self, db: Session, run_id: str, fs: dict, src: Baseline, req: Baseline):
        f = db.get(Feature, fs["feature_id"])
        self.run_id = run_id
        self.feature = {**fs, "name": f.name if f else fs["name"]}
        self.row = row_of(db, run_id, fs["feature_id"])
        self.ev = evidence.build(db, run_id, self.feature, req.snapshot, src.snapshot)
        self.chosen = ((self.row.code if self.row else None) or {}).get("repositories") or []
        if self.chosen:      # code read for this check replaces the code of step 11
            self.ev.items = {k: i for k, i in self.ev.items.items() if i.pool not in gap.CODE_POOLS}
            for g in db.scalars(select(GapCode).where(GapCode.run_id == run_id, GapCode.feature_id == fs["feature_id"]).order_by(GapCode.number)):
                for s in g.sections:
                    self.ev.items[s["id"]] = evidence.Item(s["id"], "CODE", s["heading"], s["text"], f"{s['id']}: {s['heading']} @ {g.sha[:10]}",
                                                           meta={"doc": g.title, "kind": "code"})
        self.reqs = {r["req_id"]: r for r in self.ev.requirements}
        self.code = gap.Code(self.ev)
        self.matches = {k: self.code.match(r) for k, r in self.reqs.items()}
        self.items = gap.merged(list(self.reqs.values()), self.code, self.matches, self.row.items if self.row else {}) if self.code.items else []
        self.ws_id, self.feature_key = db.get(PipelineRun, run_id).workspace_id, tickets.feature_key(f) if f else fs["feature_id"]
        tickets.attach(db, self.ws_id, self.feature_key, run_id, self.items)

    @property
    def code_from(self) -> list[dict]:
        """Repository, branch and commit of the code that is compared."""
        keys = ("id", "repo", "branch", "sha", "date", "mock", "files")
        rows = self.chosen or [{**r, "files": r.get("files_used")} for r in (self.ev.analysis.repos if self.ev.analysis else []) if not r.get("error")]
        return [{k: r.get(k) for k in keys} for r in rows]

    def code_from_text(self) -> str:
        return ", ".join(f"{r['repo']} ({'branch ' + r['branch'] + ', ' if r['branch'] else ''}commit {r['sha'][:10]})" for r in self.code_from) or "the sources of step 8"

    def batches(self, ids: list[str]) -> list[gap.Batch]:
        return gap.batches([self.reqs[i] for i in ids], self.code, self.matches)


def seconds_per_call(db: Session, ws_id: str) -> dict[str, float]:
    """Measured in earlier checks of this project, by model."""
    out: dict[str, float] = {}
    for r in db.scalars(select(GapCheck).join(PipelineRun, PipelineRun.id == GapCheck.run_id).where(PipelineRun.workspace_id == ws_id)
                        .order_by(GapCheck.updated_at)):
        p = r.progress or {}
        if p.get("timed") and p.get("model"):
            out.pop(p["model"], None)      # the newest one last
            out[p["model"]] = round(p["seconds"] / p["timed"], 1)
    return out


async def shared_turns(base, ctx: StageContext) -> Turns:
    """Shared by every feature being checked, so together they do not ask a local model more than it can take."""
    route = ctx.container.prompts.get(gap.PROMPT).route
    local = runs_locally(ctx, route)
    async with base.jobs.turns_lock:
        now = base.jobs.turns.get(local)
        if now is None or (now.idle and now.users == 0):       # nobody waits: the model server may have been set up differently meanwhile
            now = base.jobs.turns[local] = await turns_for(ctx, route)
        now.users += 1
        return now


def context(base, db: Session, run_id: str, model: str | None) -> StageContext:
    ws = db.get(Workspace, db.get(PipelineRun, run_id).workspace_id)
    return StageContext(run_id=run_id, stage_no=CALLS_AS, workspace={"id": ws.id, "llm_policy": ws.llm_policy}, container=project.container_for(base, ws),
                        model_override=model, reporter=Quiet())


def state_of(db: Session, run_id: str, fid: str) -> State:
    src, req = baselines(db, run_id)
    return State(db, run_id, next(f for f in src.snapshot["features"] if f["feature_id"] == fid), src, req)


async def check(base, run_id: str, fid: str, *, ids: list[str] | None = None, limit: int | None = None, repositories: list[dict] | None = None,
                words: list[str] | None = None, model: str | None = None, playwright: bool | None = None, actor: str = "system") -> None:
    """`playwright`: True opens the running portal first, False is an analysis without it, None keeps what the last one found.
    Then read the chosen code, compare the requirements with it, and write the results into the SDD. `base`: the shared services.
    `ids`: exactly these requirements, asked again. Else the first `limit` that wait for the model (None: all, 0: none)."""
    key = {"run_id": run_id, "fid": fid}
    try:
        if playwright is not None:
            await _portal(base, **key, playwright=playwright, actor=actor)
        if repositories is not None:
            await _read(base, **key, repositories=repositories, words=words or [])
        await _check(base, **key, ids=ids, limit=limit, model=model)
    except asyncio.CancelledError:
        _finish(base, **key, status="stopped")
        raise
    except StageFailed as e:
        _finish(base, **key, status="failed", error=str(e))
    except Exception as e:
        log.exception("GAP analysis failed")
        _finish(base, **key, status="failed", error=f"{type(e).__name__}: {e}"[:500])
    else:
        _finish(base, **key, status="done")


def _finish(c, run_id: str, fid: str, status: str, error: str | None = None) -> None:
    from app.pipeline.gap_sdd import update_sdd      # it needs State
    with c.session_factory() as db:
        if not (row := row_of(db, run_id, fid)):      # gone when step 3 replaced the features meanwhile
            return
        row.status, row.error, row.progress = status, error, {**row.progress, "working": 0, "phase": None}
        compared = bool(row.progress.get("compared"))
        db.commit()
        if compared and engine.get_stage(db, run_id, 13).status != "running":      # step 13 puts the results in when it is done writing
            try:
                update_sdd(db, run_id, fid)
                db.commit()
            except Exception:
                log.exception("The SDD could not be updated")
                db.rollback()
                row_of(db, run_id, fid).error = "The results are saved, but the SDD could not be updated. See the backend log."
                db.commit()


async def _portal(base, run_id: str, fid: str, playwright: bool, actor: str) -> None:
    """What the screens show is kept beside the results from the code. It never changes them, and a failure does not stop the analysis."""
    from app.pipeline import ui_run
    ui = {"used": False}
    if playwright:
        with base.session_factory() as db:
            row = row_of(db, run_id, fid)
            row.progress = {**row.progress, "phase": "portal"}
            _, req = baselines(db, run_id)
            reqs = next((f.get("requirements", []) for f in req.snapshot["features"] if f["feature_id"] == fid), [])
            f = db.get(Feature, fid)
            feature = {"name": f.name, "label": f.jira_key}
            db.commit()
        ui = await ui_run.for_gap(base, run_id, fid, reqs, feature, actor)
    with base.session_factory() as db:
        if row := row_of(db, run_id, fid):
            row.ui, row.progress = ui, {**row.progress, "phase": None}
            db.commit()


async def _read(base, run_id: str, fid: str, repositories: list[dict], words: list[str]) -> None:
    """Read the files of the chosen commits that belong to the feature. The earlier code stays when this fails."""
    with base.session_factory() as db:
        ctx = context(base, db, run_id, None)
        f, row = db.get(Feature, fid), row_of(db, run_id, fid)
        key = lambda rs: sorted((r["repo"], r["branch"], r["sha"]) for r in rs)  # noqa: E731
        if row.code and key(row.code["repositories"]) == key(repositories) and row.code["words"] == words:
            return
        row.progress = {**row.progress, "phase": "reading", "reading": [f"{r['repo']} ({r['branch']})" for r in repositories]}
        terms = [w.lower() for w in words] or cd.terms_for(f.name, *jira_keys(f))
        topic, name = master.is_topic(db, f), f.name or "feature"
        db.commit()
    found = await asyncio.gather(*(read_repo(ctx, r, terms, name, topic) for r in repositories))
    if bad := [r for r in found if r.get("error")]:
        raise StageFailed(" ".join(f"{r['repo']}: {r['error']}" for r in bad))
    if not any(r["files"] for r in found):
        where = ", ".join(f"{r['repo']} ({r['branch']})" for r in repositories)
        raise StageFailed(f"No code about this feature was found in {where}. The app looked for "
                          f"{' or '.join(terms)}. Choose another branch or repository, or enter other words to look for.")
    with base.session_factory() as db:
        old = {(g.repo, g.path): g for g in db.scalars(select(GapCode).where(GapCode.run_id == run_id, GapCode.feature_id == fid))}
        n = db.scalar(select(func.max(GapCode.number)).where(GapCode.run_id == run_id)) or 0
        for r, res in zip(repositories, found):
            for kf in res["files"]:
                g = old.pop((r["repo"], kf["path"]), None)      # the same file keeps its number, so its results stay valid while its code is the same
                if g is None:
                    n += 1
                    g = GapCode(run_id=run_id, feature_id=fid, number=n, repo=r["repo"], path=kf["path"])
                    db.add(g)
                g.sha, g.mock = r["sha"], bool(r.get("mock"))
                g.sections = [{"id": f"G{g.number}#{i}", **s} for i, s in enumerate(kf["sections"], 1)]
        for g in old.values():
            db.delete(g)
        row = row_of(db, run_id, fid)
        if row is None:
            raise StageFailed("The feature was replaced by a new run of step 3.")
        row.code = {"repositories": [{**r, "files": len(res["files"])} for r, res in zip(repositories, found)], "words": words}
        db.commit()


async def _check(base, run_id: str, fid: str, ids: list[str] | None, limit: int | None, model: str | None) -> None:
    with base.session_factory() as db:
        ctx = context(base, db, run_id, model)
        st = state_of(db, run_id, fid)
    c, refresh = ctx.container, ids is not None
    if ids is None:
        ids = gap.waiting(st.items)[:limit]
    todo = st.batches([i for i in ids if i in st.reqs])
    p = {"total": sum(len(b.reqs) for b in todo), "done": 0, "calls": len(todo), "calls_done": 0, "working": 0, "seconds": 0.0, "timed": 0,
         "model": None, "asked_at": None, "phase": "asking" if todo else None, "compared": True}

    def save(results: dict[str, dict] | None = None) -> None:
        with c.session_factory() as db:
            row = row_of(db, run_id, fid)
            if row is None:
                raise RuntimeError("The feature was replaced by a new run of step 3.")
            row.progress = dict(p)
            if results:
                row.items = {**row.items, **{k: {**(row.items.get(k) or {}), **v} for k, v in results.items()}}
            db.commit()

    async def one(b: gap.Batch) -> None:
        async with turns.take(fid):
            p["working"] += 1
            p["asked_at"] = utcnow().isoformat()
            save()
            srcs = gap.sources(b, st.code)
            inputs = {"feature": st.feature["name"], "requirements": [f"REQ:{r['req_id']}" for r in b.reqs]}
            answers, alias = {}, None
            try:
                with about(fid, "J", "gap", "Is it in the code?"):
                    res = await c.runner.run(gap.PROMPT, inputs, srcs, ctx.policy, model_override=model, on_call=ctx.log_call, refresh=refresh)
                alias = p["model"] = res.model_alias
                for it in res.data["items"]:
                    answers.setdefault(it["id"], it)
                if not res.cache_hit:
                    p["seconds"] = round(p["seconds"] + res.latency_ms / 1000, 1)
                    p["timed"] += 1
            except GuardFailure as e:
                log.warning("GAP analysis: no usable answer (%s)", e.report.errors[:2])
            p["working"] -= 1
            p["calls_done"] += 1
            p["done"] += len(b.reqs)
            save({r["req_id"]: {"result": gap.accept(answers.get(f"REQ:{r['req_id']}"), f"REQ:{r['req_id']}", srcs),
                                "basis": st.matches[r["req_id"]].basis, "model": alias, "at": utcnow().isoformat()} for r in b.reqs})

    save()
    if not todo:
        return
    turns = await shared_turns(base, ctx)
    if turns.one_by_one:
        p["one_by_one"] = True
        save()
    try:
        await together(one(b) for b in todo)
    finally:
        turns.users -= 1
