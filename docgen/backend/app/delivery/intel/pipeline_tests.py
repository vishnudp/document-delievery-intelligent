"""Automated test orchestration: start automated test suites in CI and track what came of them.

* A test suite (di_test_suites) is a GitHub Actions workflow, a Jenkins job or a GitLab pipeline that runs tests against an environment.
* Starting one is the one write to another system that pipeline insights do, and only when a person with the permission qa_work
  presses Start (POST …/test-suites/{id}/run, audited as di.test.started). The CI tool is called through the tool registry with
  allow_write; without credentials it is a labelled mock that starts nothing.
* A suite marked after_deploy gets a run *requested* when a deployment to its environment succeeds (qa.AFTER_DEPLOY). Nothing is started
  then: hooks run inside the recording of the deployment and must not call other systems. The requested runs wait until a person presses
  "Start requested runs" (POST …/test-jobs/start-requested); the insight lists them as waiting.
* When CI is done it reports back (POST …/test-jobs/{id}/result) with passed or failed and the totals, or with its JUnit XML report, which
  is recorded as test results like any uploaded report (qa.import_report) and gives the totals.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import timedelta

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.delivery import config, insights, qa
from app.delivery.api import project
from app.delivery.api_more import _gate, _see
from app.delivery.insights import Col, Ctx, Note, Report, Section, Tile
from app.delivery.intel.pipeline_base import aware, module_on
from app.delivery.models import DiDeployment, DiPeriod, DiTestCase, DiTestJob, DiTestRun, DiTestSuite, utcnow
from app.pipeline.engine import audit

MODULE = "test_orchestration"
TOOLS = {"github_actions": "cicd.dispatch", "jenkins": "jenkins.trigger", "gitlab": "gitlab.trigger"}
TARGETS = {
    "github_actions": (re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+:[A-Za-z0-9_.\-]{1,200}$"), "owner/repository:workflow-file.yml"),
    "jenkins": (re.compile(r"^[A-Za-z0-9_.\- ]+(/[A-Za-z0-9_.\- ]+)*$"), "the job, with folders as folder/job"),
    "gitlab": (re.compile(r"^([A-Za-z0-9_.\-]+(/[A-Za-z0-9_.\-]+)+|\d+)$"), "group/project or the project number"),
}
FINISHED = ("passed", "failed")


# ------------------------------------------------------------------ suites

class SuiteIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    tool: str = Field(pattern="^(github_actions|jenkins|gitlab)$")
    target: str = Field(min_length=1, max_length=300)
    ref: str = Field(default="main", min_length=1, max_length=200, pattern="^[A-Za-z0-9_.\\-/]+$")
    environment: str = Field(default="qa", max_length=40)
    kind: str = Field(default="regression", pattern="^(smoke|regression|api|ui|performance|security)$")
    after_deploy: bool = False
    active: bool = True


def suite(db: Session, project_id: str, sid: str) -> DiTestSuite:
    s = db.get(DiTestSuite, sid)
    if s is None or s.project_id != project_id:
        raise HTTPException(404, "Test suite not found.")
    return s


def save_suite(db: Session, tenant_id: str, project_id: str, actor: str, body: SuiteIn, s: DiTestSuite | None = None) -> DiTestSuite:
    rx, shape = TARGETS[body.tool]
    target = body.target.strip()
    if not rx.match(target):
        raise HTTPException(422, f"For {body.tool.replace('_', ' ')} the target is {shape}.")
    envs = config.value(db, tenant_id, project_id, "qa.environments")
    if body.environment not in envs:
        raise HTTPException(422, f"Environment is one of {', '.join(envs)}.")
    clash = db.scalar(select(DiTestSuite.id).where(DiTestSuite.project_id == project_id, DiTestSuite.name == body.name.strip()))
    if clash and (s is None or clash != s.id):
        raise HTTPException(409, f"There is a test suite called {body.name.strip()} already.")
    if s is None:
        s = DiTestSuite(tenant_id=tenant_id, project_id=project_id, created_by=actor, name=body.name.strip(), tool=body.tool, target=target)
        db.add(s)
    s.name, s.tool, s.target, s.ref, s.environment, s.kind = body.name.strip(), body.tool, target, body.ref, body.environment, body.kind
    s.after_deploy, s.active = body.after_deploy, body.active
    db.flush()
    audit(db, "di.test.suite_saved", tenant_id=tenant_id, workspace_id=project_id, actor=actor, suite=s.id, name=s.name, tool=s.tool)
    return s


def job_view(j: DiTestJob, s: DiTestSuite | None = None) -> dict:
    took = (aware(j.finished_at) - aware(j.requested_at)).total_seconds() / 60 if j.finished_at else None
    return {"id": j.id, "suite_id": j.suite_id, "suite": s.name if s else None, "trigger": j.trigger, "status": j.status, "environment": j.environment,
            "version": j.version, "release_id": j.release_id, "totals": j.totals or {}, "url": j.url, "external_id": j.external_id, "mock": j.mock,
            "note": j.note, "requested_by": j.requested_by, "requested_at": j.requested_at.isoformat(),
            "finished_at": j.finished_at.isoformat() if j.finished_at else None, "minutes": round(took, 1) if took is not None else None}


def suite_view(s: DiTestSuite, last: DiTestJob | None = None, waiting: int = 0) -> dict:
    return {"id": s.id, "name": s.name, "tool": s.tool, "target": s.target, "ref": s.ref, "environment": s.environment, "kind": s.kind,
            "after_deploy": s.after_deploy, "active": s.active, "created_by": s.created_by, "waiting": waiting,
            "last": job_view(last, s) if last else None}


def _call(s: DiTestSuite, j: DiTestJob) -> tuple[str, dict]:
    name = TOOLS[s.tool]
    values = {"environment": j.environment, "version": j.version or ""}
    if s.tool == "github_actions":
        repo, workflow = s.target.split(":", 1)
        return name, {"repo": repo, "workflow": workflow, "ref": s.ref, "inputs": values}
    if s.tool == "jenkins":
        return name, {"job": s.target, "parameters": {"ENVIRONMENT": j.environment, "VERSION": j.version or "", "REF": s.ref}}
    return name, {"project": s.target, "ref": s.ref, "variables": {"ENVIRONMENT": j.environment, "VERSION": j.version or ""}}


async def start(db: Session, c, tenant_id: str, project_id: str, actor: str, s: DiTestSuite, j: DiTestJob) -> DiTestJob:
    """Starts a requested run in CI. The only place the pipeline insights write to another system; the caller checked the permission."""
    from app.tools.base import ToolPermissionError
    name, args = _call(s, j)
    try:
        r = await c.tools.call(name, args, allowed={name}, allow_write=True)
    except ToolPermissionError as e:       # not expected: the call is allowed above
        j.status, j.note = "error", str(e)[:1000]
    else:
        data = r.data if isinstance(r.data, dict) else {}
        if r.ok and data.get("started", True):
            j.status, j.url, j.external_id, j.mock = "running", str(data.get("url") or "")[:500], str(data.get("external_id") or "")[:200], bool(r.mock)
            j.note = (j.note + " " if j.note else "") + ("Demonstration mode: nothing was started in CI." if r.mock else "")
        else:
            j.status, j.mock = "error", bool(r.mock)
            j.note = f"{s.tool.replace('_', ' ').title()} did not start it: {r.error or 'no answer'}"[:1000]
    j.requested_by = j.requested_by if j.trigger == "after_deploy" else actor
    db.flush()
    audit(db, "di.test.started", tenant_id=tenant_id, workspace_id=project_id, actor=actor, suite=s.id, job=j.id, tool=s.tool, status=j.status,
          mock=j.mock, environment=j.environment, version=j.version)
    return j


def after_deploy(db: Session, d: DiDeployment, actor: str) -> None:
    """qa.AFTER_DEPLOY: a successful deployment requests a run of every active suite marked after_deploy for that environment.
    Nothing is started here; the runs wait for "Start requested runs"."""
    if d.status != "succeeded":
        return
    try:
        if not module_on(db, d.tenant_id, d.project_id, MODULE):
            return
        suites = list(db.scalars(select(DiTestSuite).where(DiTestSuite.project_id == d.project_id, DiTestSuite.active.is_(True),
                                                           DiTestSuite.after_deploy.is_(True), DiTestSuite.environment == d.environment)))
        for s in suites:
            dup = db.scalar(select(DiTestJob.id).where(DiTestJob.suite_id == s.id, DiTestJob.status == "requested", DiTestJob.version == (d.version or "")))
            if dup:
                continue
            db.add(DiTestJob(tenant_id=d.tenant_id, project_id=d.project_id, suite_id=s.id, trigger="after_deploy", status="requested",
                             environment=d.environment, version=d.version or "", release_id=d.release_id, requested_by=actor,
                             note=f"Requested by the deployment of {d.version or 'a version'} to {d.environment}."))
        if suites:
            db.flush()
    except Exception:   # noqa: BLE001  a hook must not stop the recording of the deployment
        import logging
        logging.getLogger("docgen.delivery.intel").exception("after-deploy test suites could not be requested")


if after_deploy not in qa.AFTER_DEPLOY:
    qa.AFTER_DEPLOY.append(after_deploy)


# ------------------------------------------------------------------ routes

def _last_jobs(db: Session, project_id: str) -> tuple[dict[str, DiTestJob], dict[str, int]]:
    last: dict[str, DiTestJob] = {}
    waiting: dict[str, int] = defaultdict(int)
    for j in db.scalars(select(DiTestJob).where(DiTestJob.project_id == project_id).order_by(DiTestJob.requested_at)):
        last[j.suite_id] = j
        if j.status == "requested":
            waiting[j.suite_id] += 1
    return last, waiting


@project.get("/test-suites")
def list_suites(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists the automated test suites that can be started from here, with their latest run and how many runs wait to be started.
    Returns {suites, tools}."""
    ws = _see(db, c, ws_id, MODULE)
    last, waiting = _last_jobs(db, ws.id)
    suites = db.scalars(select(DiTestSuite).where(DiTestSuite.project_id == ws.id).order_by(DiTestSuite.name))
    return {"suites": [suite_view(s, last.get(s.id), waiting.get(s.id, 0)) for s in suites],
            "tools": [{"tool": t, "target": shape} for t, (_, shape) in TARGETS.items()]}


@project.post("/test-suites", status_code=201)
def add_suite(ws_id: str, body: SuiteIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Adds an automated test suite. Body: name, tool (github_actions, jenkins or gitlab), target (owner/repo:workflow.yml, the Jenkins job,
    or the GitLab group/project), ref (branch), environment, kind (smoke, regression, api, ui, performance or security), after_deploy
    (request a run when a deployment to the environment succeeds) and active. Returns the suite."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "add test suites", MODULE)
    s = save_suite(db, ws.tenant_id, ws.id, actor, body)
    db.commit()
    return suite_view(s)


@project.put("/test-suites/{suite_id}")
def change_suite(ws_id: str, suite_id: str, body: SuiteIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Changes an automated test suite. Body as for adding one. Returns the suite."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "change test suites", MODULE)
    s = save_suite(db, ws.tenant_id, ws.id, actor, body, suite(db, ws.id, suite_id))
    db.commit()
    return suite_view(s)


@project.delete("/test-suites/{suite_id}")
def delete_suite(ws_id: str, suite_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Deletes a test suite. A suite that has runs is switched off instead, so its history stays. Returns {ok, switched_off}."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "delete test suites", MODULE)
    s = suite(db, ws.id, suite_id)
    has_runs = db.scalar(select(DiTestJob.id).where(DiTestJob.suite_id == s.id).limit(1)) is not None
    if has_runs:
        s.active = False
    else:
        db.delete(s)
    audit(db, "di.test.suite_removed", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, suite=suite_id, switched_off=has_runs)
    db.commit()
    return {"ok": True, "switched_off": has_runs}


class RunIn(BaseModel):
    version: str = Field(default="", max_length=80)
    release_id: str | None = None
    environment: str | None = Field(default=None, max_length=40)


@project.post("/test-suites/{suite_id}/run", status_code=201)
async def run_suite(ws_id: str, suite_id: str, body: RunIn | None = None, db: Session = Depends(get_db), c: Container = Depends(get_container),
                    actor: str = Depends(get_actor)):
    """Starts a test suite in CI now (GitHub Actions workflow_dispatch, Jenkins buildWithParameters or a GitLab pipeline) with the
    environment and version as inputs. This writes to the CI system and is audited. Without CI credentials on the server it runs in
    demonstration mode and starts nothing (mock=true). Body (optional): version, release_id, environment. Returns the run: status running,
    or error with the reason."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "start test suites", MODULE)
    body = body or RunIn()
    s = suite(db, ws.id, suite_id)
    if not s.active:
        raise HTTPException(409, "This test suite is switched off.")
    env = body.environment or s.environment
    if env not in config.value(db, ws.tenant_id, ws.id, "qa.environments"):
        raise HTTPException(422, "Unknown environment.")
    if body.release_id:
        rel = db.get(DiPeriod, body.release_id)
        if rel is None or rel.project_id != ws.id or rel.kind != "release":
            raise HTTPException(404, "Release not found.")
    j = DiTestJob(tenant_id=ws.tenant_id, project_id=ws.id, suite_id=s.id, trigger="manual", status="requested", environment=env,
                  version=body.version, release_id=body.release_id, requested_by=actor)
    db.add(j)
    db.flush()
    from app import tenancy
    await start(db, tenancy.container_of_project(c, ws), ws.tenant_id, ws.id, actor, s, j)
    db.commit()
    return job_view(j, s)


@project.post("/test-jobs/start-requested", status_code=201)
async def start_requested(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Starts in CI every run that waits (requested after a deployment), oldest first, at most 20 at a time. Audited like a start by hand.
    Returns {started, errors, jobs}."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "start test suites", MODULE)
    from app import tenancy
    cc = tenancy.container_of_project(c, ws)
    out = []
    rows = db.execute(select(DiTestJob, DiTestSuite).join(DiTestSuite, DiTestSuite.id == DiTestJob.suite_id)
                      .where(DiTestJob.project_id == ws.id, DiTestJob.status == "requested").order_by(DiTestJob.requested_at).limit(20)).all()
    for j, s in rows:
        if not s.active:
            j.status, j.note = "error", "The suite is switched off."
        else:
            await start(db, cc, ws.tenant_id, ws.id, actor, s, j)
        out.append(job_view(j, s))
    db.commit()
    return {"started": sum(1 for x in out if x["status"] == "running"), "errors": sum(1 for x in out if x["status"] == "error"), "jobs": out}


@project.get("/test-jobs")
def list_jobs(ws_id: str, suite_id: str = "", limit: int = 50, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists the runs of the test suites, latest first, optionally of one suite. Returns {jobs}."""
    ws = _see(db, c, ws_id, MODULE)
    q = select(DiTestJob, DiTestSuite).join(DiTestSuite, DiTestSuite.id == DiTestJob.suite_id).where(DiTestJob.project_id == ws.id)
    if suite_id:
        q = q.where(DiTestJob.suite_id == suite_id)
    rows = db.execute(q.order_by(DiTestJob.requested_at.desc()).limit(max(1, min(limit, 500)))).all()
    return {"jobs": [job_view(j, s) for j, s in rows]}


class Totals(BaseModel):
    passed: int = Field(default=0, ge=0, le=1_000_000)
    failed: int = Field(default=0, ge=0, le=1_000_000)
    skipped: int = Field(default=0, ge=0, le=1_000_000)
    total: int | None = Field(default=None, ge=0, le=3_000_000)


class ResultIn(BaseModel):
    status: str | None = Field(default=None, pattern="^(passed|failed)$")
    totals: Totals | None = None
    junit_base64: str | None = Field(default=None, max_length=14_000_000)
    file_name: str = Field(default="results.xml", min_length=1, max_length=300)
    url: str = Field(default="", max_length=500)
    note: str = Field(default="", max_length=2000)


@project.post("/test-jobs/{job_id}/result", status_code=201)
def job_result(ws_id: str, job_id: str, body: ResultIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """For CI to report a finished run. Body: status (passed or failed) with totals {passed, failed, skipped, total}; or junit_base64,
    a JUnit XML report, which is recorded as test results like an uploaded report and gives the status and totals. Returns the run."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "record test suite results", MODULE)
    j = db.get(DiTestJob, job_id)
    if j is None or j.project_id != ws.id:
        raise HTTPException(404, "Run not found.")
    if j.status in FINISHED:
        raise HTTPException(409, "This run has a result already.")
    if body.junit_base64:
        out = qa.import_report(db, ws.tenant_id, ws.id, actor, qa.ReportIn(file_name=body.file_name, content_base64=body.junit_base64, tool="junit",
                                                                            release_id=j.release_id, environment=j.environment))
        totals = {"passed": out["passed"], "failed": out["failed"] + out.get("blocked", 0), "skipped": out["skipped"], "total": out["tests"]}
        status = "failed" if totals["failed"] else "passed"
    elif body.status:
        t = body.totals or Totals()
        totals = {"passed": t.passed, "failed": t.failed, "skipped": t.skipped, "total": t.total if t.total is not None else t.passed + t.failed + t.skipped}
        status = body.status
    else:
        raise HTTPException(422, "Give status (passed or failed) with totals, or junit_base64.")
    j.status, j.totals, j.finished_at = status, totals, utcnow()
    if body.url:
        j.url = body.url
    if body.note:
        j.note = ((j.note + " ") if j.note else "") + body.note
    audit(db, "di.test.finished", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, job=j.id, status=status, **totals)
    db.commit()
    return job_view(j, db.get(DiTestSuite, j.suite_id))


# ------------------------------------------------------------------ the insight

class Params(BaseModel):
    days: int = Field(default=14, ge=1, le=365, description="How many days back")
    environment: str = Field(default="", max_length=40, description="Only suites of this environment")


def compute(ctx: Ctx, p: Params) -> Report:
    db, pid = ctx.db, ctx.project_id
    end = insights.now()
    since = end - timedelta(days=p.days)
    q = select(DiTestSuite).where(DiTestSuite.project_id == pid, DiTestSuite.active.is_(True))
    if p.environment:
        q = q.where(DiTestSuite.environment == p.environment)
    suites = list(db.scalars(q.order_by(DiTestSuite.name)))
    ids = [s.id for s in suites]
    jobs = list(db.scalars(select(DiTestJob).where(DiTestJob.suite_id.in_(ids)).order_by(DiTestJob.requested_at))) if ids else []
    envs = config.value(db, ctx.tenant_id, pid, "qa.environments")
    options = {"days": [{"value": d, "label": f"Last {d} days"} for d in (7, 14, 30, 90)],
               "environment": [{"value": "", "label": "All environments"}] + [{"value": e, "label": e} for e in envs]}
    scope = {"days": p.days, "environment": p.environment or "all"}
    if not suites:
        return Report(summary="There are no automated test suites yet. Add one below (a GitHub Actions workflow, a Jenkins job or a GitLab "
                              "pipeline that runs your tests) to start it from here and follow its results.", scope=scope, options=options, records=0,
                      notes=["Nothing to go on: no active test suites."])
    last_dep = {}
    for d in db.scalars(select(DiDeployment).where(DiDeployment.project_id == pid, DiDeployment.status == "succeeded").order_by(DiDeployment.deployed_at)):
        last_dep[d.environment] = d
    by_suite: dict[str, list[DiTestJob]] = defaultdict(list)
    for j in jobs:
        by_suite[j.suite_id].append(j)

    rows, in_window = [], [j for j in jobs if aware(j.requested_at) >= since]
    stale, failing, waiting_rows = [], [], []
    for s in suites:
        xs = by_suite.get(s.id, [])
        win = [j for j in xs if aware(j.requested_at) >= since]
        fin = [j for j in win if j.status in FINISHED]
        passed = sum(1 for j in fin if j.status == "passed")
        mins = [(aware(j.finished_at) - aware(j.requested_at)).total_seconds() / 60 for j in fin if j.finished_at]
        last = xs[-1] if xs else None
        finished_all = [j for j in xs if j.status in FINISHED]
        two_failed = len(finished_all) >= 2 and all(j.status == "failed" for j in finished_all[-2:])
        waiting = [j for j in xs if j.status == "requested"]
        dep = last_dep.get(s.environment)
        is_stale = dep is not None and not any(aware(j.requested_at) >= aware(dep.deployed_at) and j.status != "error" for j in xs)
        state = ("failing" if two_failed else "waiting" if waiting else "stale" if is_stale else "never run" if not xs else
                 "failed" if last and last.status == "failed" else "ok")
        lf = next((j for j in reversed(xs) if j.status in FINISHED), None)
        t = (lf.totals or {}) if lf else {}
        row = {"id": s.id, "suite": s.name, "tool": s.tool.replace("_", " "), "environment": s.environment, "kind": s.kind,
               "last": last.status if last else "never run", "last_at": last.requested_at.isoformat() if last else None, "runs": len(win),
               "rate": insights.ratio(passed, len(fin)), "minutes": round(sum(mins) / len(mins), 1) if mins else None,
               "totals": f"{t.get('passed', 0)} passed, {t.get('failed', 0)} failed, {t.get('skipped', 0)} skipped" if t else "",
               "waiting": len(waiting), "state": state, "after_deploy": "yes" if s.after_deploy else "",
               "deployed": f"{dep.version or 'a version'} on {aware(dep.deployed_at):%Y-%m-%d}" if dep else ""}
        rows.append(row)
        if is_stale:
            stale.append((s, dep))
        if two_failed:
            failing.append((s, finished_all[-1]))
        for j in waiting:
            waiting_rows.append({"suite": s.name, "environment": j.environment, "version": j.version, "trigger": j.trigger.replace("_", " "),
                                 "requested_at": j.requested_at.isoformat(), "status": "waiting"})

    fin_all = [j for j in in_window if j.status in FINISHED]
    rate = insights.ratio(sum(1 for j in fin_all if j.status == "passed"), len(fin_all))

    # flaky automated cases: results that change between passed and failed at least twice in the window
    runs = db.execute(select(DiTestRun.case_id, DiTestRun.result, DiTestCase.key, DiTestCase.title, DiTestCase.automation_ref)
                      .join(DiTestCase, DiTestCase.id == DiTestRun.case_id)
                      .where(DiTestRun.project_id == pid, DiTestCase.kind == "automated", DiTestRun.executed_on >= since.date(),
                             DiTestRun.result.in_(("passed", "failed")), *( [DiTestRun.environment == p.environment] if p.environment else []))
                      .order_by(DiTestRun.executed_on, DiTestRun.created_at)).all()
    seq: dict[str, list] = defaultdict(list)
    meta = {}
    for cid, res, key, title, ref in runs:
        seq[cid].append(res)
        meta[cid] = (key, title, ref)
    flaky = []
    for cid, rs in seq.items():
        flips = sum(1 for a, b in zip(rs, rs[1:]) if a != b)
        if flips >= 2:
            key, title, ref = meta[cid]
            flaky.append({"case": key, "title": title, "ref": ref, "runs": len(rs), "flips": flips, "failed": rs.count("failed"), "last": rs[-1]})
    flaky.sort(key=lambda r: -r["flips"])

    tiles = [
        Tile(key="suites", label="Suites", value=len(suites), hint=f"{sum(1 for s in suites if s.after_deploy)} start after a deployment",
             formula="active automated test suites"),
        Tile(key="runs", label="Runs", value=len(in_window), hint=f"last {p.days} days", formula="runs requested in the window"),
        Tile(key="pass_rate", label="Pass rate", value=rate, format="pct", tone="" if rate is None else "good" if rate >= 0.9 else "warn" if rate >= 0.7 else "bad",
             hint=f"of {len(fin_all)} finished run(s)", formula="runs passed ÷ runs finished (passed or failed) in the window"),
        Tile(key="waiting", label="Waiting", value=len(waiting_rows), tone="warn" if waiting_rows else "good",
             hint="press Start requested runs" if waiting_rows else "", formula="runs requested (after a deployment) and not started yet"),
        Tile(key="stale", label="Stale", value=len(stale), tone="warn" if stale else "good",
             formula="suites not run since the latest successful deployment to their environment"),
        Tile(key="failing", label="Failing", value=len(failing), tone="bad" if failing else "good", formula="suites whose last two finished runs failed"),
    ]
    findings = [Note(statement=f"{s.name} failed twice in a row (last on {aware(j.requested_at):%Y-%m-%d}).", severity="problem", ref=f"test_job:{j.id}",
                     ref_text=j.url or s.name) for s, j in failing]
    findings += [Note(statement=f"{s.name} has not run since {d.version or 'a version'} was deployed to {s.environment} on {aware(d.deployed_at):%Y-%m-%d}.",
                      severity="warning", ref=f"deployment:{d.id}", ref_text=s.name) for s, d in stale]
    if waiting_rows:
        findings.append(Note(statement=f"{len(waiting_rows)} run(s) are waiting to be started: deployments requested them, and they start when someone "
                                       "presses Start requested runs.", severity="info"))
    findings += [Note(statement=f"Test {f['case']} ({f['title']}) is flaky: {f['flips']} changes between passed and failed in {f['runs']} runs.",
                      severity="warning", ref=f"test_case:{f['case']}", ref_text=f["ref"] or f["title"]) for f in flaky[:5]]
    proposals = []
    if stale:
        proposals.append(insights.Proposal(action="advice", title=f"Run the {len(stale)} stale test suite(s)",
                                           summary="These suites have not run since the latest deployment to their environment: "
                                                   + "; ".join(f"{s.name} ({s.environment})" for s, _ in stale[:10]) + ". Start them under Automated test orchestration.",
                                           payload={"suites": [s.id for s, _ in stale]},
                                           evidence=[insights.Evidence(ref=f"deployment:{d.id}", text=f"{s.name}: {d.version or d.environment}") for s, d in stale[:10]],
                                           risk="low"))
    if failing:
        proposals.append(insights.Proposal(action="advice", title=f"Look at the {len(failing)} failing test suite(s)",
                                           summary="Their last two runs failed: " + "; ".join(s.name for s, _ in failing[:10]) +
                                                   ". Find out whether the product or the tests are broken before the next release.",
                                           payload={"suites": [s.id for s, _ in failing]},
                                           evidence=[insights.Evidence(ref=f"test_job:{j.id}", text=j.url or s.name) for s, j in failing[:10]], risk="low"))
    notes = []
    if any(j.mock for j in jobs):
        notes.append("Some runs were started in demonstration mode (no CI credentials on the server): nothing ran in CI for them.")
    if any(j.status == "running" for j in jobs):
        notes.append("Runs stay running until CI reports back (POST …/test-jobs/{id}/result) with the result or its JUnit report.")
    summary = (f"{len(suites)} suite(s), {len(in_window)} run(s) in the last {p.days} days" + (f", {insights.pct(rate)} passed" if rate is not None else "") +
               f". {len(failing)} failing, {len(stale)} stale, {len(waiting_rows)} waiting to be started.")
    sections = [
        Section(key="suites", title="Suites", description="Each suite with its latest run and what came of its runs in the window.", ask=r"suite|last run|pass rate",
                columns=[Col(key="suite", label="Suite"), Col(key="tool", label="Tool"), Col(key="environment", label="Environment"), Col(key="kind", label="Kind"),
                         Col(key="last", label="Last run", format="status"), Col(key="last_at", label="When", format="datetime"), Col(key="runs", label="Runs", format="num"),
                         Col(key="rate", label="Pass rate", format="pct"), Col(key="minutes", label="Average", format="minutes"), Col(key="totals", label="Last totals"),
                         Col(key="state", label="State", format="status")], rows=rows),
        Section(key="waiting", title="Waiting to be started", description="Runs requested after a deployment; they start when someone presses Start requested runs.",
                ask=r"wait|requested|queue", columns=[Col(key="suite", label="Suite"), Col(key="environment", label="Environment"), Col(key="version", label="Version"),
                                                      Col(key="trigger", label="Requested by"), Col(key="requested_at", label="Since", format="datetime"),
                                                      Col(key="status", label="State", format="status")], rows=waiting_rows, empty="Nothing waits."),
        Section(key="stale", title="Stale suites", description="Not run since the latest successful deployment to their environment.", ask=r"stale|not run|since.*deploy",
                columns=[Col(key="suite", label="Suite"), Col(key="environment", label="Environment"), Col(key="deployed", label="Latest deployment")],
                rows=[r for r in rows if r["id"] in {s.id for s, _ in stale}], empty="Every suite ran after the latest deployment."),
        Section(key="flaky", title="Flaky tests", description="Automated tests whose result changed between passed and failed at least twice in the window.",
                ask=r"flak", columns=[Col(key="case", label="Case"), Col(key="title", label="Title"), Col(key="runs", label="Runs", format="num"),
                                      Col(key="flips", label="Changes", format="num"), Col(key="failed", label="Failed", format="num"),
                                      Col(key="last", label="Last", format="status")], rows=flaky, empty="No flaky tests."),
    ]
    return Report(summary=summary, scope=scope, tiles=tiles, sections=sections, findings=findings, notes=notes, records=len(suites) + len(jobs),
                  options=options, proposals=proposals)


INSIGHT = insights.register(insights.Insight(
    key="test_orchestration", title="Automated test orchestration", module=MODULE, tab="engineering", order=50, Params=Params, compute=compute,
    description="Automated Test Orchestration: trigger and track automated testing.",
    how=["Reads the active test suites (GitHub Actions workflows, Jenkins jobs, GitLab pipelines) and their runs.",
         "For each suite: the latest run, the pass rate and average time of its runs in the window, and the totals of its last finished run.",
         "Finds suites that failed twice in a row, suites not run since the latest successful deployment to their environment (stale), and "
         "runs that wait to be started.",
         "Finds flaky automated tests: results that change between passed and failed at least twice in the window.",
         "Proposes advice to run the stale suites and to look at the failing ones. Starting a suite is always done by a person."],
    runs=["By hand on the Engineering tab", "From the assistant (“which test suites are failing?”)", "As an agent in workflows or on a schedule",
          "Through MCP as delivery_test_orchestration"],
    proposes="Advice (into Decisions, with propose=true): run the stale suites; look at the failing ones.",
    phrases=(r"\btest suites?\b", r"\b(automated|automation) (test )?(runs?|suites?|pipelines?)\b", r"\b(start|trigger|kick off|run)\b.*\b(regression|smoke|e2e|automated tests?)\b",
             r"\b(regression|smoke) (suite|run|tests?)\b.*\b(fail\w*|pass\w*|stale|status|last)\b", r"\bstale (test )?suites?\b", r"\btest orchestration\b",
             r"\bflaky (automated )?tests?\b"),
    examples=("Which test suites are failing?", "Did the regression suite run after the last deployment?", "Which automated test runs are waiting?",
              "Show the flaky automated tests", "What is the pass rate of our automated test suites?"),
    suggestions=("Which test suites are failing?", "Show the flaky automated tests"),
    weight=1.3))
