"""CI/CD intelligence: builds, failures, pipeline durations and the four DORA figures.

Where builds come from (di_builds):
* the CI/CD connectors (Import → Connectors: GitHub Actions, Jenkins, GitLab): every run they pull is recorded as a build by the
  AFTER_PULL hook below, whatever its environment (the connector itself still records the runs that deploy as deployments);
* POST …/builds (one build, for any other CI system) and POST …/builds/upload (a JSON array, previewed first).

How it is worked out (compute):
* Success rate = succeeded ÷ (succeeded + failed) builds started in the window; cancelled and running builds are left out.
* Duration = duration_s, or finished − started. Median and 90th percentile (nearest rank); the trend compares the median of the first
  half of the window with that of the second half.
* Flaky: a failed build followed by a successful one of the same pipeline on the same commit (on the same branch when there is no
  commit) within 24 hours: nothing changed, yet it passed.
* Broken spells per pipeline and branch: from the first failure to the next success. A spell still open is a pipeline failing now.
* DORA, from deployments (di_deployments) to the production environments (setting cicd.production_environments, and environments of
  kind production): deployment frequency (successful deployments a week), lead time for changes (pull request merged → first successful
  production deployment after it; needs pull requests from Code intelligence), change failure rate (deployments failed, rolled back or
  followed within 24 hours by a production incident) and time to restore (incidents opened → resolved; without incidents, a failed
  deployment → the next successful one). Each is classed elite, high, medium or low with the bands of the DORA reports.
"""
from __future__ import annotations

import bisect
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.delivery import config, connectors, insights
from app.delivery.api import project
from app.delivery.api_more import _gate, _see
from app.delivery.insights import Col, Ctx, Note, Report, Section, Tile
from app.delivery.intel.pipeline_base import aware, parse_time, percentile, production, read_json
from app.delivery.models import DiBuild, DiCodeChange, DiDeployment, DiIncident
from app.pipeline.engine import audit

MODULE = "cicd_insights"
STATUS = {"success": "succeeded", "succeeded": "succeeded", "passed": "succeeded", "ok": "succeeded", "successful": "succeeded",
          "failure": "failed", "failed": "failed", "error": "failed", "errored": "failed", "timed_out": "failed", "unstable": "failed",
          "cancelled": "cancelled", "canceled": "cancelled", "aborted": "cancelled", "skipped": "cancelled",
          "running": "running", "in_progress": "running", "pending": "running", "queued": "running"}
SOURCES = {"cicd": "github_actions", "jenkins": "jenkins", "gitlab": "gitlab"}
DAY = timedelta(hours=24)


# ------------------------------------------------------------------ recording builds

class BuildIn(BaseModel):
    pipeline: str = Field(min_length=1, max_length=200)
    repo: str = Field(default="", max_length=200)
    branch: str = Field(default="", max_length=200)
    commit_sha: str = Field(default="", max_length=64)
    status: str = Field(pattern="^(succeeded|failed|cancelled|running)$")
    failed_stage: str = Field(default="", max_length=200)
    trigger: str = Field(default="", max_length=40)
    started_at: datetime
    finished_at: datetime | None = None
    duration_s: float | None = Field(default=None, ge=0, le=7 * 86400)
    url: str = Field(default="", max_length=500)
    source: str = Field(default="api", pattern="^[a-z0-9_\\-]{1,60}$")
    source_id: str = Field(default="", max_length=300)


def _key(b: BuildIn) -> str:
    return b.source_id or b.url or f"{b.pipeline}#{aware(b.started_at).isoformat()}"


def _fill(b: BuildIn) -> BuildIn:
    started, finished = aware(b.started_at), aware(b.finished_at)
    dur = b.duration_s
    if dur is None and finished is not None and finished >= started:
        dur = (finished - started).total_seconds()
    if finished is None and dur is not None and b.status != "running":
        finished = started + timedelta(seconds=dur)
    return b.model_copy(update={"started_at": started, "finished_at": finished, "duration_s": dur, "source_id": _key(b)})


FIELDS = ("pipeline", "repo", "branch", "commit_sha", "status", "failed_stage", "trigger", "started_at", "finished_at", "duration_s", "url")


def upsert(db: Session, tenant_id: str, project_id: str, body: BuildIn, existing: DiBuild | None = None, write: bool = True) -> tuple[DiBuild | None, str]:
    """Adds a build or updates the one with the same source and source id. Returns it and new | updated | unchanged."""
    b = _fill(body)
    x = existing or db.scalar(select(DiBuild).where(DiBuild.project_id == project_id, DiBuild.source == b.source, DiBuild.source_id == b.source_id[:300]))
    if x is None:
        if not write:
            return None, "new"
        x = DiBuild(tenant_id=tenant_id, project_id=project_id, source=b.source, source_id=b.source_id[:300],
                    **{f: getattr(b, f) for f in FIELDS})
        db.add(x)
        return x, "new"
    changed = [f for f in FIELDS if (aware(getattr(x, f)) if f.endswith("_at") else getattr(x, f)) != getattr(b, f)]
    if changed and write:
        for f in changed:
            setattr(x, f, getattr(b, f))
    return x, "updated" if changed else "unchanged"


def view(b: DiBuild) -> dict:
    return {"id": b.id, "pipeline": b.pipeline, "repo": b.repo, "branch": b.branch, "commit_sha": b.commit_sha, "status": b.status,
            "failed_stage": b.failed_stage, "trigger": b.trigger, "started_at": b.started_at.isoformat(),
            "finished_at": b.finished_at.isoformat() if b.finished_at else None, "duration_s": b.duration_s, "url": b.url, "source": b.source}


def record_runs(db: Session, tenant_id: str, project_id: str, actor: str, s, data: dict, mock: bool) -> None:
    """connectors.AFTER_PULL: every run a CI/CD connector pulled becomes a build, once (source + run address or id)."""
    if s.kind not in SOURCES:
        return
    src = SOURCES[s.kind]
    cfg = (s.defaults or {}).get("connector") or {}
    repo = cfg.get("repo") or cfg.get("project") or cfg.get("job") or ""
    known = set(db.scalars(select(DiBuild.source_id).where(DiBuild.project_id == project_id, DiBuild.source == src)))
    n = 0
    for run in data.get("runs") or []:
        status = STATUS.get(str(run.get("conclusion") or "").lower())
        sid = str(run.get("url") or run.get("id") or "")[:300]
        if not status or not sid or sid in known:
            continue
        at, started = parse_time(run.get("at")), parse_time(run.get("started"))
        try:
            dur = float(run["duration"]) if run.get("duration") is not None else None
        except (TypeError, ValueError):
            dur = None
        if started is None and at is not None and dur is not None:
            started = at - timedelta(seconds=dur)
        if dur is None and started is not None and at is not None and at >= started:
            dur = (at - started).total_seconds()
        started = started or at or insights.now()
        db.add(DiBuild(tenant_id=tenant_id, project_id=project_id, pipeline=str(run.get("name") or s.name)[:200], repo=str(repo)[:200],
                       branch=str(run.get("branch") or "")[:200], commit_sha=str(run.get("sha") or "")[:64], status=status,
                       failed_stage=str(run.get("failed_stage") or "")[:200], trigger=str(run.get("event") or "")[:40], started_at=started,
                       finished_at=at if status != "running" else None, duration_s=dur, url=str(run.get("url") or "")[:500], source=src, source_id=sid))
        known.add(sid)
        n += 1
    if n:
        db.flush()
        audit(db, "di.build.pulled", tenant_id=tenant_id, workspace_id=project_id, actor=actor, source=s.id, builds=n, mock=mock)


if record_runs not in connectors.AFTER_PULL:
    connectors.AFTER_PULL.append(record_runs)


class UploadIn(BaseModel):
    file_name: str = Field(default="builds.json", max_length=300)
    content_base64: str | None = Field(default=None, max_length=14_000_000)
    builds: list[dict] | None = Field(default=None, max_length=5000)
    apply: bool = False


def _row(raw: dict) -> dict:
    """A build as other CI systems write it: the names of this API, with a few common other names."""
    r = dict(raw)
    for a, b in (("name", "pipeline"), ("job", "pipeline"), ("result", "status"), ("conclusion", "status"), ("sha", "commit_sha"), ("commit", "commit_sha"),
                 ("started", "started_at"), ("finished", "finished_at"), ("duration", "duration_s"), ("stage", "failed_stage"), ("id", "source_id"),
                 ("ref", "branch"), ("event", "trigger")):
        if a in r and b not in r:
            r[b] = r.pop(a)
    if isinstance(r.get("status"), str):
        r["status"] = STATUS.get(r["status"].strip().lower(), r["status"].strip().lower())
    for k in ("source_id", "commit_sha", "branch"):
        if r.get(k) is not None and not isinstance(r[k], str):
            r[k] = str(r[k])
    return r


def upload(db: Session, tenant_id: str, project_id: str, actor: str, body: UploadIn) -> dict:
    rows = body.builds if body.builds is not None else read_json(body.content_base64) if body.content_base64 else None
    if isinstance(rows, dict):
        rows = rows.get("builds") or rows.get("runs")
    if not isinstance(rows, list) or not rows:
        raise HTTPException(422, "Give a JSON array of builds: pipeline, status, started_at and, if known, branch, commit_sha, finished_at or duration_s.")
    if len(rows) > 5000:
        raise HTTPException(413, "At most 5000 builds at once.")
    out, counts = [], Counter()
    for n, raw in enumerate(rows, 1):
        if not isinstance(raw, dict):
            out.append({"row": n, "status": "error", "problem": "not an object"})
            counts["error"] += 1
            continue
        try:
            b = BuildIn.model_validate({"source": "upload", **_row(raw)})
        except ValidationError as e:
            err = e.errors()[0]
            out.append({"row": n, "status": "error", "problem": f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}"})
            counts["error"] += 1
            continue
        _, state = upsert(db, tenant_id, project_id, b, write=body.apply)
        if body.apply:
            db.flush()
        out.append({"row": n, "status": state, "pipeline": b.pipeline, "branch": b.branch, "result": b.status, "started_at": aware(b.started_at).isoformat()})
        counts[state] += 1
    if body.apply:
        audit(db, "di.build.upload", tenant_id=tenant_id, workspace_id=project_id, actor=actor, file=body.file_name, **counts)
    return {"applied": body.apply, "counts": dict(counts), "rows": out[:500]}


@project.post("/builds", status_code=201)
def add_build(ws_id: str, body: BuildIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Records one build (a run of a CI pipeline) from any CI system. Body: pipeline, status (succeeded, failed, cancelled or running),
    started_at and, if known, repo, branch, commit_sha, failed_stage, trigger, finished_at or duration_s, url, source and source_id.
    A build with the same source and source_id is updated instead. Returns the build and whether it was new."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "record builds", MODULE)
    b, state = upsert(db, ws.tenant_id, ws.id, body)
    db.flush()
    audit(db, "di.build.recorded", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, build=b.id, status=b.status, state=state)
    db.commit()
    return {**view(b), "state": state}


@project.post("/builds/upload", status_code=201)
def upload_builds(ws_id: str, body: UploadIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Reads builds from a JSON array (in `builds`, or a JSON file in content_base64) with the fields of POST …/builds; name, result,
    sha, started and duration are understood too. With apply=false it only shows what would happen (new, updated, unchanged, error per
    row); with apply=true it records them. Returns {applied, counts, rows}."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "upload builds", MODULE)
    out = upload(db, ws.tenant_id, ws.id, actor, body)
    if body.apply:
        db.commit()
    else:
        db.rollback()
    return out


@project.get("/builds")
def list_builds(ws_id: str, days: int = 30, pipeline: str = "", branch: str = "", status: str = "", limit: int = 200,
                db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists the builds started in the last `days` days, newest first, optionally of one pipeline, branch or status. Returns {builds}."""
    ws = _see(db, c, ws_id, MODULE)
    q = select(DiBuild).where(DiBuild.project_id == ws.id, DiBuild.started_at >= insights.now() - timedelta(days=max(1, min(days, 3650))))
    for col, v in ((DiBuild.pipeline, pipeline), (DiBuild.branch, branch), (DiBuild.status, status)):
        if v:
            q = q.where(col == v)
    return {"builds": [view(b) for b in db.scalars(q.order_by(DiBuild.started_at.desc()).limit(max(1, min(limit, 2000))))]}


# ------------------------------------------------------------------ the insight

class Params(BaseModel):
    days: int = Field(default=30, ge=1, le=365, description="How many days back")
    pipeline: str = Field(default="", max_length=200, description="Only this pipeline")
    branch: str = Field(default="", max_length=200, description="Only this branch")


def duration(b: DiBuild) -> float | None:
    if b.duration_s is not None:
        return b.duration_s
    if b.finished_at is not None:
        return max(0.0, (aware(b.finished_at) - aware(b.started_at)).total_seconds())
    return None


def when(b: DiBuild) -> datetime:
    return aware(b.finished_at or b.started_at)


def _minutes(xs: list[float | None]) -> list[float]:
    return [x / 60 for x in xs if x is not None]


def _round(x: float | None, n: int = 1) -> float | None:
    return None if x is None else round(x, n)


# DORA bands (State of DevOps reports, 2019 bands; where a report leaves a gap the bands are made contiguous)
def _class_df(per_week: float | None) -> str | None:
    if per_week is None:
        return None
    return "elite" if per_week >= 7 else "high" if per_week >= 1 else "medium" if per_week >= 12 / 52 else "low"


def _class_lead(h: float | None) -> str | None:
    if h is None:
        return None
    return "elite" if h < 24 else "high" if h < 168 else "medium" if h < 720 else "low"


def _class_cfr(r: float | None) -> str | None:
    if r is None:
        return None
    return "elite" if r <= 0.15 else "high" if r <= 0.30 else "medium" if r <= 0.45 else "low"


def _class_restore(h: float | None) -> str | None:
    if h is None:
        return None
    return "elite" if h < 1 else "high" if h < 24 else "medium" if h < 168 else "low"


TONE = {"elite": "good", "high": "good", "medium": "warn", "low": "bad", None: ""}


def compute(ctx: Ctx, p: Params) -> Report:
    db, pid = ctx.db, ctx.project_id
    end = insights.now()
    since = end - timedelta(days=p.days)
    q = select(DiBuild).where(DiBuild.project_id == pid, DiBuild.started_at >= since)
    if p.pipeline:
        q = q.where(DiBuild.pipeline == p.pipeline)
    if p.branch:
        q = q.where(DiBuild.branch == p.branch)
    builds = list(db.scalars(q.order_by(DiBuild.started_at, DiBuild.created_at)))
    prod = production(db, ctx.tenant_id, pid)
    deps = [d for d in db.scalars(select(DiDeployment).where(DiDeployment.project_id == pid, DiDeployment.deployed_at >= since).order_by(DiDeployment.deployed_at))
            if d.environment.lower() in prod]
    incidents = [i for i in db.scalars(select(DiIncident).where(DiIncident.project_id == pid, DiIncident.started_at >= since))
                 if (i.environment or "").lower() in prod]
    merged = list(db.scalars(select(DiCodeChange).where(DiCodeChange.project_id == pid, DiCodeChange.kind == "pull_request",
                                                        DiCodeChange.merged_at.is_not(None), DiCodeChange.merged_at >= since)))
    defaults = {b.lower() for b in config.value(db, ctx.tenant_id, pid, "cicd.default_branches") or []}

    options = {"days": [{"value": d, "label": f"Last {d} days"} for d in (7, 14, 30, 90, 180)],
               "pipeline": [{"value": "", "label": "All pipelines"}] + [{"value": x, "label": x} for x in sorted(set(db.scalars(
                   select(DiBuild.pipeline).where(DiBuild.project_id == pid).distinct())))[:200]],
               "branch": [{"value": "", "label": "All branches"}] + [{"value": x, "label": x} for x in sorted(set(db.scalars(
                   select(DiBuild.branch).where(DiBuild.project_id == pid, DiBuild.branch != "").distinct())))[:200]]}
    scope = {"days": p.days, "pipeline": p.pipeline or "all", "branch": p.branch or "all"}
    notes: list[str] = []
    if not builds and not deps:
        return Report(summary=f"There are no builds and no production deployments in the last {p.days} days. Bring builds in with a CI/CD connector "
                              "(Import → Connectors: GitHub Actions, Jenkins or GitLab) or upload them as JSON; deployments come from the same "
                              "connectors or are recorded on DevOps and release.", scope=scope, options=options, records=0,
                      notes=["Nothing to go on: no builds (di_builds) and no deployments to production in the window."])

    # ---- builds
    done = [b for b in builds if b.status in ("succeeded", "failed")]
    ok = sum(1 for b in done if b.status == "succeeded")
    failed = [b for b in done if b.status == "failed"]
    rate = insights.ratio(ok, len(done))
    mins = _minutes([duration(b) for b in done])
    med, p90 = insights.median(mins), percentile(mins, 0.9)
    mid = since + (end - since) / 2
    first = insights.median(_minutes([duration(b) for b in done if aware(b.started_at) < mid]))
    second = insights.median(_minutes([duration(b) for b in done if aware(b.started_at) >= mid]))
    trend = round((second - first) / first, 3) if first and second is not None else None
    if not mins and done:
        notes.append("The builds carry no duration (no finish time or duration): the duration figures are left empty.")

    by_pipe: dict[str, list[DiBuild]] = defaultdict(list)
    for b in done:
        by_pipe[b.pipeline].append(b)

    # flaky: failed, then passed on the same commit (or branch) within a day
    flaky_rows, flaky_by = [], Counter()
    groups: dict[tuple, list[DiBuild]] = defaultdict(list)
    for b in done:
        groups[(b.pipeline, b.commit_sha or f"branch:{b.branch}")].append(b)
    for (pipe, ref), xs in groups.items():
        xs.sort(key=when)
        for a, nxt in zip(xs, xs[1:]):
            if a.status == "failed" and nxt.status == "succeeded" and when(nxt) - when(a) <= DAY:
                flaky_by[pipe] += 1
                flaky_rows.append({"pipeline": pipe, "ref": ref.replace("branch:", "branch ") if ref.startswith("branch:") else ref[:12],
                                   "failed_at": when(a).isoformat(), "passed_at": when(nxt).isoformat(),
                                   "minutes": round((when(nxt) - when(a)).total_seconds() / 60), "url": nxt.url or a.url})

    # broken spells per pipeline and branch
    spells, failing = [], []
    lanes: dict[tuple, list[DiBuild]] = defaultdict(list)
    for b in done:
        lanes[(b.pipeline, b.branch)].append(b)
    for (pipe, br), xs in lanes.items():
        xs.sort(key=when)
        start, fails = None, []
        for b in xs:
            if b.status == "failed":
                start = start or when(b)
                fails.append(b)
            elif start is not None:
                spells.append({"pipeline": pipe, "branch": br, "from": start.isoformat(), "to": when(b).isoformat(),
                               "hours": insights.hours_between(start, when(b)), "runs": len(fails), "state": "fixed", "main": br.lower() in defaults})
                start, fails = None, []
        if start is not None:
            h = insights.hours_between(start, end)
            row = {"pipeline": pipe, "branch": br, "from": start.isoformat(), "to": None, "hours": h, "runs": len(fails), "state": "failing",
                   "main": br.lower() in defaults}
            spells.append(row)
            last = fails[-1]
            failing.append({**row, "stage": last.failed_stage, "url": last.url, "build_id": last.id})
    fixed_spells = [s["hours"] for s in spells if s["state"] == "fixed"]
    mttr_build = insights.median(fixed_spells)
    main_broken = round(sum(s["hours"] or 0 for s in spells if s["main"]), 1)
    failing.sort(key=lambda r: -(r["hours"] or 0))

    pipe_rows = []
    failing_pipes = {f["pipeline"] for f in failing}
    for pipe, xs in sorted(by_pipe.items()):
        s_ok = sum(1 for b in xs if b.status == "succeeded")
        d = _minutes([duration(b) for b in xs])
        last = max(xs, key=when)
        pipe_rows.append({"pipeline": pipe, "runs": len(xs), "succeeded": s_ok, "failed": len(xs) - s_ok, "rate": insights.ratio(s_ok, len(xs)),
                          "median": _round(insights.median(d)), "p90": _round(percentile(d, 0.9)), "flaky": flaky_by.get(pipe, 0),
                          "last": last.status, "last_at": when(last).isoformat(),
                          "state": "failing" if pipe in failing_pipes else "flaky" if flaky_by.get(pipe) else "ok"})
    stages = Counter(b.failed_stage or "(not said)" for b in failed)
    stage_pipes: dict[str, set] = defaultdict(set)
    for b in failed:
        stage_pipes[b.failed_stage or "(not said)"].add(b.pipeline)

    # ---- DORA
    weeks = p.days / 7
    prod_ok = [d for d in deps if d.status == "succeeded"]
    df = round(len(prod_ok) / weeks, 2) if deps or builds else None
    ok_times = [aware(d.deployed_at) for d in prod_ok]
    leads, waiting = [], 0
    for pr in merged:
        i = bisect.bisect_left(ok_times, aware(pr.merged_at))
        if i < len(ok_times):
            leads.append(insights.hours_between(pr.merged_at, ok_times[i]))
        else:
            waiting += 1
    lead = insights.median(leads)
    inc_times = sorted(aware(i.started_at) for i in incidents)
    bad_deps = []
    for d in deps:
        t = aware(d.deployed_at)
        j = bisect.bisect_left(inc_times, t)
        followed = d.status == "succeeded" and j < len(inc_times) and inc_times[j] - t <= DAY
        if d.status in ("failed", "rolled_back") or followed:
            bad_deps.append((d, "incident within 24 h" if followed else d.status.replace("_", " ")))
    cfr = insights.ratio(len(bad_deps), len(deps))
    restored = [insights.hours_between(i.started_at, i.resolved_at) for i in incidents if i.resolved_at]
    restore_how = "median of production incidents opened → resolved"
    if not restored:
        restore_how = "median of a failed production deployment → the next successful one (no resolved incidents)"
        for d in deps:
            if d.status in ("failed", "rolled_back"):
                k = bisect.bisect_right(ok_times, aware(d.deployed_at))
                if k < len(ok_times):
                    restored.append(insights.hours_between(d.deployed_at, ok_times[k]))
    restore = insights.median(restored)
    c_df, c_lead, c_cfr, c_res = _class_df(df if deps else None), _class_lead(lead), _class_cfr(cfr), _class_restore(restore)
    if not deps:
        notes.append("There are no deployments to production in the window, so the DORA figures cannot be worked out. Production is "
                     f"{', '.join(sorted(prod))} (setting cicd.production_environments).")
    if not merged:
        notes.append("Lead time for changes is not available: there are no merged pull requests in the window (Code intelligence brings them).")
    elif waiting:
        notes.append(f"{waiting} merged pull request(s) are not in a production deployment yet; they are left out of the lead time.")
    if p.pipeline or p.branch:
        notes.append("The pipeline and branch filters apply to the builds only; the DORA figures are for the whole project.")
    notes.append("Builds that started before the window are not read, so a spell that began earlier starts at its first failure in the window.")

    band = "DORA bands (State of DevOps 2019, made contiguous)"
    dora_rows = [
        {"figure": "Deployment frequency", "value": f"{df:g} a week" if deps and df is not None else "not available", "class": c_df or "–",
         "how": "successful production deployments ÷ weeks in the window; elite ≥ 7 a week (daily or more), high ≥ 1, medium ≥ 1 a month, low less"},
        {"figure": "Lead time for changes", "value": f"{lead:g} h" if lead is not None else "not available", "class": c_lead or "–",
         "how": "median of pull request merged → first successful production deployment after it; elite < 1 day, high < 1 week, medium < 1 month, low longer"},
        {"figure": "Change failure rate", "value": insights.pct(cfr) if cfr is not None else "not available", "class": c_cfr or "–",
         "how": "production deployments failed, rolled back or followed by a production incident within 24 h ÷ all; elite ≤ 15%, high ≤ 30%, medium ≤ 45%, low above"},
        {"figure": "Time to restore", "value": f"{restore:g} h" if restore is not None else "not available", "class": c_res or "–",
         "how": f"{restore_how}; elite < 1 h, high < 1 day, medium < 1 week, low longer"},
    ]

    tiles = [
        Tile(key="success_rate", label="Build success rate", value=rate, format="pct", tone="" if rate is None else "good" if rate >= 0.9 else "warn" if rate >= 0.75 else "bad",
             hint=f"{ok} of {len(done)} finished builds", formula="succeeded ÷ (succeeded + failed) builds started in the window; cancelled and running left out",
             inputs={"succeeded": ok, "finished": len(done)}),
        Tile(key="builds", label="Builds", value=len(builds), hint=f"{len(failed)} failed", formula="builds started in the window"),
        Tile(key="median_minutes", label="Median build time", value=_round(med), format="minutes", hint=f"90th percentile {_round(p90) if p90 is not None else '–'} min",
             formula="median of duration (or finished − started) of finished builds; 90th percentile by nearest rank", inputs={"p90": _round(p90)}),
        Tile(key="duration_trend", label="Build time trend", value=trend, format="pct", tone="" if trend is None else "bad" if trend > 0.2 else "good" if trend < -0.05 else "",
             hint="slower" if trend and trend > 0 else "faster" if trend and trend < 0 else "",
             formula="(median of the second half of the window − median of the first half) ÷ median of the first half", inputs={"first": first, "second": second}),
        Tile(key="failing_now", label="Pipelines failing now", value=len(failing), tone="bad" if failing else "good",
             hint=", ".join(sorted({f["pipeline"] for f in failing}))[:80], formula="pipeline and branch whose latest finished build failed"),
        Tile(key="flaky_pipelines", label="Flaky pipelines", value=len(flaky_by), tone="warn" if flaky_by else "good",
             hint=f"{sum(flaky_by.values())} rerun(s) passed", formula="pipelines with a failure followed by a success on the same commit (or branch) within 24 h"),
        Tile(key="time_to_fix_build", label="Time to fix a broken build", value=mttr_build, format="hours",
             hint=f"main branches broken {main_broken:g} h in all", formula="median of first failure → next success, per pipeline and branch",
             inputs={"spells": len(fixed_spells), "main_branch_hours": main_broken}),
        Tile(key="deployment_frequency", label="Deployment frequency", value=df if deps else None, format="num", tone=TONE[c_df],
             hint=f"{c_df} (DORA) · a week" if c_df else "a week", formula=f"successful production deployments ÷ {weeks:g} weeks; {band}",
             inputs={"deployments": len(prod_ok), "weeks": round(weeks, 2), "class": c_df}),
        Tile(key="lead_time", label="Lead time for changes", value=lead, format="hours", tone=TONE[c_lead], hint=f"{c_lead} (DORA)" if c_lead else "not available",
             formula=f"median of pull request merged → first successful production deployment after it; {band}", inputs={"changes": len(leads), "class": c_lead}),
        Tile(key="change_failure_rate", label="Change failure rate", value=cfr, format="pct", tone=TONE[c_cfr], hint=f"{c_cfr} (DORA)" if c_cfr else "",
             formula=f"production deployments failed, rolled back or followed by an incident within 24 h ÷ all production deployments; {band}",
             inputs={"failed": len(bad_deps), "deployments": len(deps), "class": c_cfr}),
        Tile(key="time_to_restore", label="Time to restore", value=restore, format="hours", tone=TONE[c_res], hint=f"{c_res} (DORA)" if c_res else "",
             formula=f"{restore_how}; {band}", inputs={"cases": len(restored), "class": c_res}),
    ]

    findings: list[Note] = []
    for f in failing:
        long = (f["hours"] or 0) >= 24
        findings.append(Note(statement=f"{f['pipeline']} on {f['branch'] or 'its branch'} has been failing for {f['hours']:g} h "
                                       f"({f['runs']} failed run(s){', stage ' + f['stage'] if f['stage'] else ''}).",
                             severity="problem" if long or f["main"] else "warning", ref=f"build:{f['build_id']}", ref_text=f["url"] or f["pipeline"]))
    for pipe, n in flaky_by.most_common():
        findings.append(Note(statement=f"{pipe} is flaky: {n} failure(s) passed on a rerun of the same commit within a day.", severity="warning",
                             ref=f"pipeline:{pipe}", ref_text=pipe))
    if trend is not None and trend > 0.2:
        findings.append(Note(statement=f"Builds got slower: the median went from {first:g} to {second:g} minutes.", severity="warning"))
    for d, why in bad_deps[:5]:
        findings.append(Note(statement=f"The production deployment of {d.version or 'a version'} on {aware(d.deployed_at):%Y-%m-%d} counts as a failed change: {why}.",
                             severity="info", ref=f"deployment:{d.id}", ref_text=d.build_ref or d.environment))

    proposals = []
    for f in [f for f in failing if (f["hours"] or 0) >= 24][:5]:
        proposals.append(insights.Proposal(action="advice", title=f"Fix the broken pipeline {f['pipeline']} on {f['branch'] or 'its branch'}",
                                           summary=f"It has been failing for {f['hours']:g} h over {f['runs']} run(s)"
                                                   f"{' in stage ' + f['stage'] if f['stage'] else ''}. Until it passes, changes there are not checked.",
                                           payload={"pipeline": f["pipeline"], "branch": f["branch"], "hours": f["hours"]},
                                           evidence=[insights.Evidence(ref=f"build:{f['build_id']}", text=f["url"] or f["pipeline"])], risk="low"))
    for pipe, n in flaky_by.most_common(5):
        proposals.append(insights.Proposal(action="advice", title=f"Make the pipeline {pipe} reliable",
                                           summary=f"{n} failure(s) passed on a rerun of the same commit within a day: the failures are not caused by the code. "
                                                   "Find the unstable step or test and fix or quarantine it.",
                                           payload={"pipeline": pipe, "reruns": n},
                                           evidence=[insights.Evidence(ref=f"pipeline:{pipe}", text=r["url"] or r["failed_at"]) for r in flaky_rows if r["pipeline"] == pipe][:5],
                                           risk="low"))

    summary = (f"{len(builds)} build(s) in the last {p.days} days" + (f", {insights.pct(rate)} succeeded" if rate is not None else "") +
               f"; {len(failing)} pipeline(s) failing now" + (f", {len(flaky_by)} flaky" if flaky_by else "") + ".")
    if deps:
        summary += (f" Production: {df:g} deployment(s) a week" + (f", change failure rate {insights.pct(cfr)}" if cfr is not None else "") +
                    (f", lead time {lead:g} h" if lead is not None else "") + ".")
    else:
        summary += " No production deployments in the window, so no DORA figures."

    sections = [
        Section(key="pipelines", title="Pipelines", description="Finished builds of each pipeline in the window.", ask=r"pipeline|success rate|duration|slow",
                columns=[Col(key="pipeline", label="Pipeline"), Col(key="runs", label="Runs", format="num"), Col(key="failed", label="Failed", format="num"),
                         Col(key="rate", label="Success rate", format="pct"), Col(key="median", label="Median", format="minutes"),
                         Col(key="p90", label="90th percentile", format="minutes"), Col(key="flaky", label="Flaky reruns", format="num"),
                         Col(key="last", label="Last result", format="status"), Col(key="last_at", label="Last run", format="datetime"),
                         Col(key="state", label="State", format="status")], rows=pipe_rows, empty="No finished builds in the window."),
        Section(key="failing", title="Failing now", description="Pipelines whose latest build on a branch failed, longest broken first.",
                ask=r"fail|broken|red|currently", columns=[Col(key="pipeline", label="Pipeline"), Col(key="branch", label="Branch"),
                                                           Col(key="from", label="Broken since", format="datetime"), Col(key="hours", label="Broken for", format="hours"),
                                                           Col(key="runs", label="Failed runs", format="num"), Col(key="stage", label="Stage"),
                                                           Col(key="url", label="Last build", format="link")], rows=failing, empty="Nothing is failing."),
        Section(key="dora", title="DORA figures", description="The four key figures of software delivery, from production deployments.",
                ask=r"dora|deploy\w* frequen|lead time|change failure|restore|mttr", rows=dora_rows,
                columns=[Col(key="figure", label="Figure"), Col(key="value", label="Value"), Col(key="class", label="Class"), Col(key="how", label="How it is worked out")]),
        Section(key="flaky", title="Flaky builds", description="A failure followed within a day by a success of the same pipeline on the same commit.",
                ask=r"flak", columns=[Col(key="pipeline", label="Pipeline"), Col(key="ref", label="Commit or branch"), Col(key="failed_at", label="Failed", format="datetime"),
                                      Col(key="passed_at", label="Passed", format="datetime"), Col(key="minutes", label="Minutes between", format="num"),
                                      Col(key="url", label="Build", format="link")], rows=flaky_rows, empty="No flaky builds."),
        Section(key="stages", title="Failures by stage", ask=r"stage|step", columns=[Col(key="stage", label="Stage"), Col(key="failures", label="Failures", format="num"),
                                                                                    Col(key="pipelines", label="Pipelines", format="list")],
                rows=[{"stage": s, "failures": n, "pipelines": sorted(stage_pipes[s])} for s, n in stages.most_common()], empty="No failures."),
        Section(key="spells", title="Broken spells", description="From the first failure to the next success, per pipeline and branch.", ask=r"how long.*broken|mttr|time to fix",
                columns=[Col(key="pipeline", label="Pipeline"), Col(key="branch", label="Branch"), Col(key="from", label="From", format="datetime"),
                         Col(key="to", label="To", format="datetime"), Col(key="hours", label="Hours", format="hours"), Col(key="state", label="State", format="status")],
                rows=sorted(spells, key=lambda s: s["from"], reverse=True), empty="No pipeline was broken in the window."),
        Section(key="recent_failures", title="Recent failed builds", ask=r"recent|last fail|which build",
                columns=[Col(key="at", label="When", format="datetime"), Col(key="pipeline", label="Pipeline"), Col(key="branch", label="Branch"),
                         Col(key="commit", label="Commit"), Col(key="stage", label="Stage"), Col(key="url", label="Build", format="link")],
                rows=[{"at": when(b).isoformat(), "pipeline": b.pipeline, "branch": b.branch, "commit": b.commit_sha[:12], "stage": b.failed_stage, "url": b.url}
                      for b in sorted(failed, key=when, reverse=True)[:20]], empty="No failed builds."),
    ]
    return Report(summary=summary, scope=scope, tiles=tiles, sections=sections, findings=findings, notes=notes, records=len(builds) + len(deps),
                  options=options, proposals=proposals)


INSIGHT = insights.register(insights.Insight(
    key="cicd_intelligence", title="CI/CD intelligence", module=MODULE, tab="devops", order=10, Params=Params, compute=compute,
    description="CI/CD Intelligence: track builds, failures, pipeline execution and deployment.",
    how=["Reads the builds of the window (from the CI/CD connectors, the builds API or a JSON upload) and the production deployments, "
         "incidents and merged pull requests.",
         "Works out the success rate, the build times (median, 90th percentile and their trend) and the failures by pipeline and stage.",
         "Finds flaky builds (a failure that passed on a rerun of the same commit within a day) and broken spells (first failure → next "
         "success), and the pipelines failing now.",
         "Works out the four DORA figures from production deployments and classes each elite, high, medium or low.",
         "Proposes advice to fix pipelines broken for more than a day and to make flaky pipelines reliable."],
    runs=["By hand on DevOps and release → CI/CD intelligence", "From the assistant (“which pipelines are failing?”)", "As an agent in workflows or on a schedule",
          "Through MCP as delivery_cicd_intelligence"],
    proposes="Advice (into Decisions, with propose=true): fix a pipeline broken for more than a day; make a flaky pipeline reliable.",
    phrases=(r"\b(build|pipeline)s?\b.*\b(fail\w*|broken|red|flak\w*|success rate|slow\w*|duration|time)\b",
             r"\b(fail\w*|broken|flak\w*)\b.*\b(build|pipeline)s?\b", r"\bdora\b", r"\bdeploy\w* frequency\b", r"\bchange failure rate\b",
             r"\blead time for changes\b", r"\b(mean )?time to (restore|recover)\b", r"\bmttr\b", r"\bci ?/ ?cd\b", r"\bci (health|intelligence)\b",
             r"\bhow (often|frequently|many times) do (we|you|they) (deploy|release|ship)\b"),
    examples=("Which pipelines are failing right now?", "What is our build success rate this month?", "Show the DORA metrics",
              "Which builds are flaky?", "How often do we deploy to production?", "What is our change failure rate?"),
    suggestions=("Which pipelines are failing right now?", "Show the DORA metrics"),
    weight=1.3))
