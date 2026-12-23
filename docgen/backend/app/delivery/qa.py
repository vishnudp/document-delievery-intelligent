"""QA, UAT, code quality and releases (phase 4).

* Test cases are linked to the work item they cover (traceability). Results come from people or from automation reports
  (JUnit XML, which Playwright, Selenium, Cypress, pytest and Newman can all write).
* A failed result can raise a defect: a work item of kind bug, linked to the result.
* UAT: stakeholders of a release sign it off or reject it, each for themselves.
* Code quality: figures entered by hand or read from a SonarQube measures export (JSON). No call to SonarQube is made.
* Release readiness checks the quality gates (settings qa.gate_*) and, when every gate passes, proposes release.approve,
  which always needs a person with *Approve releases to production*. It is refused as stale when a gate changed since.
"""
from __future__ import annotations

import base64
import json
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.delivery import config, governance
from app.delivery import work as w
from app.delivery.agents.base import Agent, AgentContext, AgentResult, DataQuality, Evidence, Finding, Metric, Proposal, register
from app.delivery.models import DiDeployment, DiPeriod, DiQualityMeasure, DiTestCase, DiTestRun, DiUatSignoff, DiWorkItem, utcnow
from app.models import Workspace
from app.pipeline.engine import audit

RESULTS = ("passed", "failed", "blocked", "skipped")
_L = ("platform", "tenant", "business_unit", "project")
config.register(config.Key("qa.environments", "Environments", "list", ["dev", "qa", "staging", "uat", "production"], _L, "QA and release"))
config.register(config.Key("qa.gate_min_pass_rate", "Gate: least share of tests passed in the release", "float", 0.95, _L, "QA and release", minimum=0, maximum=1))
config.register(config.Key("qa.gate_max_open_critical", "Gate: most open critical or high defects", "int", 0, _L, "QA and release", minimum=0, maximum=1000))
config.register(config.Key("qa.gate_min_scope_done", "Gate: least share of the release's items done", "float", 1.0, _L, "QA and release", minimum=0, maximum=1))
config.register(config.Key("qa.gate_min_coverage", "Gate: least code coverage in percent (0: not checked)", "float", 0, _L, "QA and release", minimum=0, maximum=100))
config.register(config.Key("qa.gate_require_uat", "Gate: every UAT stakeholder approved", "bool", True, _L, "QA and release"))
config.register(config.Key("qa.gate_require_staging", "Gate: a successful deployment to staging", "bool", False, _L, "QA and release"))


# ------------------------------------------------------------------ test cases

class CaseIn(BaseModel):
    title: str = Field(min_length=3, max_length=500)
    key: str = Field(default="", max_length=60)
    item_id: str | None = None
    kind: str = Field(default="manual", pattern="^(manual|automated)$")
    priority: str = Field(default="medium", pattern="^(low|medium|high|critical)$")
    steps: str = Field(default="", max_length=20_000)
    expected: str = Field(default="", max_length=10_000)
    automation_ref: str = Field(default="", max_length=300)
    archived: bool = False


def case(db: Session, project_id: str, cid: str) -> DiTestCase:
    c = db.get(DiTestCase, cid)
    if c is None or c.project_id != project_id:
        raise HTTPException(404, "Test case not found.")
    return c


def _next_case_key(db: Session, project_id: str) -> str:
    n = db.scalar(select(func.count()).select_from(DiTestCase).where(DiTestCase.project_id == project_id)) or 0
    while db.scalar(select(DiTestCase.id).where(DiTestCase.project_id == project_id, DiTestCase.key == f"TC-{n + 1}")):
        n += 1
    return f"TC-{n + 1}"


def save_case(db: Session, tenant_id: str, project_id: str, actor: str, body: CaseIn, c: DiTestCase | None = None) -> DiTestCase:
    if body.item_id:
        w.item(db, project_id, body.item_id)
    key = body.key.strip() or (c.key if c else _next_case_key(db, project_id))
    clash = db.scalar(select(DiTestCase.id).where(DiTestCase.project_id == project_id, DiTestCase.key == key))
    if clash and (c is None or clash != c.id):
        raise HTTPException(409, f"There is a test case {key} already.")
    if c is None:
        c = DiTestCase(tenant_id=tenant_id, project_id=project_id, created_by=actor)
        db.add(c)
    for k, v in body.model_dump().items():
        setattr(c, k, v)
    c.key = key
    db.flush()
    audit(db, "di.test_case.saved", tenant_id=tenant_id, workspace_id=project_id, actor=actor, case=c.key)
    return c


def delete_case(db: Session, c: DiTestCase, actor: str) -> None:
    if db.scalar(select(DiTestRun.id).where(DiTestRun.case_id == c.id).limit(1)):
        raise HTTPException(409, f"{c.key} has results. Archive it instead.")
    audit(db, "di.test_case.deleted", tenant_id=c.tenant_id, workspace_id=c.project_id, actor=actor, case=c.key)
    db.delete(c)


def case_view(c: DiTestCase, last: DiTestRun | None = None, item_key: str | None = None) -> dict:
    return {"id": c.id, "key": c.key, "title": c.title, "item_id": c.item_id, "item_key": item_key, "kind": c.kind, "priority": c.priority,
            "steps": c.steps, "expected": c.expected, "automation_ref": c.automation_ref, "archived": c.archived,
            "last": run_view(last) if last else None}


# ------------------------------------------------------------------ results and defects

class RunIn(BaseModel):
    result: str = Field(pattern="^(passed|failed|blocked|skipped)$")
    release_id: str | None = None
    environment: str = Field(default="qa", max_length=40)
    executed_on: date | None = None
    note: str = Field(default="", max_length=4000)
    raise_defect: bool = False
    defect_priority: str = Field(default="high", pattern="^(low|medium|high|critical)$")


def _release(db: Session, project_id: str, rid: str | None) -> DiPeriod | None:
    if not rid:
        return None
    p = db.get(DiPeriod, rid)
    if p is None or p.project_id != project_id or p.kind != "release":
        raise HTTPException(422, "Choose a release of this project.")
    return p


def record(db: Session, c: DiTestCase, actor: str, body: RunIn, source: str = "manual") -> DiTestRun:
    tid, pid = c.tenant_id, c.project_id
    envs = config.value(db, tid, pid, "qa.environments")
    if body.environment not in envs:
        raise HTTPException(422, f"Environment is one of {', '.join(envs)} (setting qa.environments).")
    rel = _release(db, pid, body.release_id)
    if body.executed_on and body.executed_on > date.today():
        raise HTTPException(422, "A test cannot be run in the future.")
    r = DiTestRun(tenant_id=tid, project_id=pid, case_id=c.id, release_id=rel.id if rel else None, environment=body.environment, result=body.result,
                  executed_by=actor, executed_on=body.executed_on or date.today(), source=source, note=body.note)
    db.add(r)
    db.flush()
    if body.result == "failed" and body.raise_defect:
        ws = db.get(Workspace, pid)
        bug = DiWorkItem(tenant_id=tid, project_id=pid, key=w._next_key(db, tid, pid, ws.name), kind="bug", title=f"{c.key} fails: {c.title}"[:500],
                         description=f"Found by test {c.key} in {body.environment} on {r.executed_on}.\n\n{body.note}".strip(), status="todo",
                         priority=body.defect_priority, release_id=rel.id if rel else None, created_by=actor, source_system="native",
                         custom={"found_by_test": c.key, "environment": body.environment})
        if c.item_id and (parent := db.get(DiWorkItem, c.item_id)) and parent.kind in ("epic", "story", "requirement"):
            bug.parent_id = parent.id
            bug.quarter_id = parent.quarter_id
        db.add(bug)
        db.flush()
        r.defect_id = bug.id
    audit(db, "di.test.recorded", tenant_id=tid, workspace_id=pid, actor=actor, case=c.key, result=body.result, source=source, defect=r.defect_id)
    return r


def run_view(r: DiTestRun) -> dict:
    return {"id": r.id, "case_id": r.case_id, "release_id": r.release_id, "environment": r.environment, "result": r.result, "defect_id": r.defect_id,
            "by": r.executed_by, "on": r.executed_on.isoformat(), "source": r.source, "note": r.note}


class ReportIn(BaseModel):
    file_name: str = Field(min_length=1, max_length=300)
    content_base64: str = Field(min_length=1, max_length=14_000_000)
    tool: str = Field(default="junit", pattern="^(junit|playwright|selenium|cypress|newman|pytest)$")
    release_id: str | None = None
    environment: str = Field(default="qa", max_length=40)


def import_report(db: Session, tenant_id: str, project_id: str, actor: str, body: ReportIn) -> dict:
    """Read a JUnit XML report. A test is matched to a case by its automation reference (suite > name); unknown tests become
    automated cases. Nothing in the file is run."""
    try:
        raw = base64.b64decode(body.content_base64, validate=True)
    except ValueError as e:
        raise HTTPException(422, "The file could not be read.") from e
    if b"<!DOCTYPE" in raw[:4000] or b"<!ENTITY" in raw[:4000]:
        raise HTTPException(422, "The report contains declarations that are not allowed.")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        raise HTTPException(422, f"This is not a JUnit XML report: {e}") from e
    cases = list(root.iter("testcase"))
    if not cases:
        raise HTTPException(422, "The report has no test cases.")
    if len(cases) > 5000:
        raise HTTPException(413, "The report has more than 5000 tests. Split it.")
    known = {c.automation_ref: c for c in db.scalars(select(DiTestCase).where(DiTestCase.project_id == project_id, DiTestCase.automation_ref != ""))}
    counts = {k: 0 for k in RESULTS}
    created = 0
    day = date.today()
    for t in cases:
        ref = f"{t.get('classname') or t.get('file') or ''} > {t.get('name') or ''}".strip(" >")[:300]
        res = "failed" if t.find("failure") is not None or t.find("error") is not None else "skipped" if t.find("skipped") is not None else "passed"
        c = known.get(ref)
        if c is None:
            c = save_case(db, tenant_id, project_id, actor, CaseIn(title=(t.get("name") or ref)[:500].ljust(3, "."), kind="automated", automation_ref=ref))
            known[ref] = c
            created += 1
        msg = (t.find("failure") if t.find("failure") is not None else t.find("error"))
        record(db, c, actor, RunIn(result=res, release_id=body.release_id, environment=body.environment, executed_on=day,
                                   note=((msg.get("message") or msg.text or "")[:1000] if msg is not None else "")), source=body.tool)
        counts[res] += 1
    audit(db, "di.test.report", tenant_id=tenant_id, workspace_id=project_id, actor=actor, file=body.file_name, tool=body.tool, **counts)
    return {"tests": len(cases), "new_cases": created, **counts}


# ------------------------------------------------------------------ UAT

class SignoffIn(BaseModel):
    stakeholder: str = Field(min_length=1, max_length=120)


class VerdictIn(BaseModel):
    status: str = Field(pattern="^(approved|rejected|pending)$")
    note: str = Field(default="", max_length=4000)


def add_stakeholder(db: Session, rel: DiPeriod, actor: str, body: SignoffIn) -> DiUatSignoff:
    if db.scalar(select(DiUatSignoff.id).where(DiUatSignoff.release_id == rel.id, DiUatSignoff.stakeholder == body.stakeholder.strip())):
        raise HTTPException(409, f"{body.stakeholder} signs off {rel.name} already.")
    s = DiUatSignoff(tenant_id=rel.tenant_id, project_id=rel.project_id, release_id=rel.id, stakeholder=body.stakeholder.strip())
    db.add(s)
    db.flush()
    audit(db, "di.uat.stakeholder", tenant_id=rel.tenant_id, workspace_id=rel.project_id, actor=actor, release=rel.name, stakeholder=s.stakeholder)
    return s


def sign(db: Session, s: DiUatSignoff, actor: str, body: VerdictIn, may_for_others: bool) -> DiUatSignoff:
    if actor != s.stakeholder and not may_for_others:
        raise HTTPException(403, f"Only {s.stakeholder} signs this off (or a person who approves releases, recording it for them).")
    if body.status == "rejected" and not body.note.strip():
        raise HTTPException(422, "Say why UAT is rejected.")
    s.status, s.note, s.decided_by, s.decided_at = body.status, body.note, actor, utcnow() if body.status != "pending" else None
    audit(db, "di.uat.signed", tenant_id=s.tenant_id, workspace_id=s.project_id, actor=actor, stakeholder=s.stakeholder, status=s.status)
    return s


def signoff_view(s: DiUatSignoff) -> dict:
    return {"id": s.id, "release_id": s.release_id, "stakeholder": s.stakeholder, "status": s.status, "note": s.note, "decided_by": s.decided_by,
            "decided_at": s.decided_at.isoformat() if s.decided_at else None}


# ------------------------------------------------------------------ code quality and deployments

METRICS = ("coverage", "bugs", "vulnerabilities", "code_smells", "duplicated_lines_density", "security_hotspots", "quality_gate")


class MeasureIn(BaseModel):
    metric: str
    value: float
    release_id: str | None = None


def add_measure(db: Session, tenant_id: str, project_id: str, actor: str, body: MeasureIn, source: str = "manual") -> DiQualityMeasure:
    if body.metric not in METRICS:
        raise HTTPException(422, f"Metric is one of {', '.join(METRICS)}.")
    rel = _release(db, project_id, body.release_id)
    m = DiQualityMeasure(tenant_id=tenant_id, project_id=project_id, release_id=rel.id if rel else None, metric=body.metric, value=body.value,
                         source=source, created_by=actor)
    db.add(m)
    db.flush()
    return m


class SonarIn(BaseModel):
    content_base64: str = Field(min_length=1, max_length=5_000_000)
    release_id: str | None = None


def sonar_values(data: dict) -> dict[str, float]:
    """Known measures in an answer of api/measures/component, with the quality gate of api/qualitygates/project_status if it is in it."""
    measures = (data.get("component") or {}).get("measures") or data.get("measures") or []
    got = {}
    for m in measures:
        k = m.get("metric")
        if k in METRICS and m.get("value") not in (None, ""):
            try:
                got[k] = float(m["value"])
            except (TypeError, ValueError):
                continue
    gate = (data.get("projectStatus") or {}).get("status")
    if gate:
        got["quality_gate"] = 1.0 if gate == "OK" else 0.0
    return got


def import_sonar(db: Session, tenant_id: str, project_id: str, actor: str, body: SonarIn) -> dict:
    """Read the answer of SonarQube's api/measures/component (saved as JSON), and api/qualitygates/project_status if it is in it."""
    try:
        data = json.loads(base64.b64decode(body.content_base64, validate=True))
    except (ValueError, json.JSONDecodeError) as e:
        raise HTTPException(422, "This is not a SonarQube JSON export.") from e
    got = sonar_values(data)
    if not got:
        raise HTTPException(422, f"No known measures in the file ({', '.join(METRICS)}).")
    for k, v in got.items():
        add_measure(db, tenant_id, project_id, actor, MeasureIn(metric=k, value=v, release_id=body.release_id), source="sonarqube")
    audit(db, "di.quality.imported", tenant_id=tenant_id, workspace_id=project_id, actor=actor, measures=got)
    return {"measures": got}


def measure_view(m: DiQualityMeasure) -> dict:
    return {"id": m.id, "metric": m.metric, "value": m.value, "release_id": m.release_id, "source": m.source, "at": m.measured_at.isoformat(), "by": m.created_by}


class DeploymentIn(BaseModel):
    environment: str = Field(max_length=40)
    version: str = Field(default="", max_length=80)
    status: str = Field(default="succeeded", pattern="^(succeeded|failed|rolled_back)$")
    build_ref: str = Field(default="", max_length=300)
    release_id: str | None = None


def add_deployment(db: Session, tenant_id: str, project_id: str, actor: str, body: DeploymentIn, source: str = "manual") -> DiDeployment:
    envs = config.value(db, tenant_id, project_id, "qa.environments")
    if body.environment not in envs:
        raise HTTPException(422, f"Environment is one of {', '.join(envs)}.")
    rel = _release(db, project_id, body.release_id)
    d = DiDeployment(tenant_id=tenant_id, project_id=project_id, release_id=rel.id if rel else None, environment=body.environment, version=body.version,
                     status=body.status, build_ref=body.build_ref, source=source, created_by=actor)
    db.add(d)
    db.flush()
    audit(db, "di.deployment", tenant_id=tenant_id, workspace_id=project_id, actor=actor, environment=d.environment, version=d.version, status=d.status)
    for hook in AFTER_DEPLOY:          # phase 7: test suites that start after a deployment, environment versions
        hook(db, d, actor)
    return d


# Called with (db, deployment, actor) after each deployment is recorded, by hand, by upload or by a connector. A hook must not raise for
# a reason of its own: it records what it could not do instead.
AFTER_DEPLOY: list = []


def deployment_view(d: DiDeployment) -> dict:
    return {"id": d.id, "release_id": d.release_id, "environment": d.environment, "version": d.version, "status": d.status, "build_ref": d.build_ref,
            "source": d.source, "at": d.deployed_at.isoformat(), "by": d.created_by}


# ------------------------------------------------------------------ quality gates and release readiness

def gates(db: Session, tenant_id: str, project_id: str, rel: DiPeriod) -> dict:
    v = lambda k: config.value(db, tenant_id, project_id, k)  # noqa: E731
    items = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.release_id == rel.id, DiWorkItem.archived.is_(False))))
    scope = [i for i in items if i.kind != "bug" and i.status != "cancelled"]
    done = sum(1 for i in scope if i.status == "done")
    open_bad = [i for i in items if i.kind == "bug" and i.status not in ("done", "cancelled") and i.priority in ("critical", "high")]
    runs = list(db.scalars(select(DiTestRun).where(DiTestRun.release_id == rel.id).order_by(DiTestRun.executed_on, DiTestRun.created_at)))
    last: dict[str, DiTestRun] = {}
    for r in runs:
        last[r.case_id] = r                                  # the latest result of each case counts
    counted = [r for r in last.values() if r.result != "skipped"]
    passed = sum(1 for r in counted if r.result == "passed")
    cov = db.scalar(select(DiQualityMeasure.value).where(DiQualityMeasure.release_id == rel.id, DiQualityMeasure.metric == "coverage")
                    .order_by(DiQualityMeasure.measured_at.desc()).limit(1))
    signs = list(db.scalars(select(DiUatSignoff).where(DiUatSignoff.release_id == rel.id)))
    staging = db.scalar(select(DiDeployment.id).where(DiDeployment.release_id == rel.id, DiDeployment.environment == "staging", DiDeployment.status == "succeeded").limit(1))
    out = []

    def gate(key, title, value, need, ok, how):
        out.append({"key": key, "title": title, "value": value, "need": need, "passed": ok, "how": how})
    share = done / len(scope) if scope else None
    gate("scope", "Release items done", share, v("qa.gate_min_scope_done"), share is not None and share >= v("qa.gate_min_scope_done"),
         f"{done} of {len(scope)} items (not bugs) done")
    rate = passed / len(counted) if counted else None
    gate("tests", "Tests passed", rate, v("qa.gate_min_pass_rate"), rate is not None and rate >= v("qa.gate_min_pass_rate"),
         f"latest result of each case: {passed} of {len(counted)} passed" if counted else "no test results for this release")
    gate("defects", "Open critical or high defects", len(open_bad), v("qa.gate_max_open_critical"), len(open_bad) <= v("qa.gate_max_open_critical"),
         ", ".join(i.key for i in open_bad[:10]) or "none")
    if v("qa.gate_min_coverage"):
        gate("coverage", "Code coverage", cov, v("qa.gate_min_coverage"), cov is not None and cov >= v("qa.gate_min_coverage"),
             "latest coverage figure of the release" if cov is not None else "no coverage figure")
    if v("qa.gate_require_uat"):
        ok = bool(signs) and all(s.status == "approved" for s in signs)
        gate("uat", "UAT signed off", sum(1 for s in signs if s.status == "approved"), len(signs), ok,
             ", ".join(f"{s.stakeholder}: {s.status}" for s in signs) or "no stakeholders named")
    if v("qa.gate_require_staging"):
        gate("staging", "Deployed to staging", bool(staging), True, bool(staging), "a successful deployment to staging" if staging else "none")
    from app.delivery import modules
    if modules.state(db, None, tenant_id, project_id, "security").on:      # phase 7: the security gate (app/delivery/intel/pipeline_security.py)
        from app.delivery.intel.pipeline_security import release_gate
        sg = release_gate(db, tenant_id, project_id, rel)
        gate("security", "Security gate", sg["value"], sg["need"], sg["passed"], sg["how"])
    return {"release_id": rel.id, "release": rel.name, "status": rel.status, "gates": out, "all_passed": all(g["passed"] for g in out),
            "counts": {"items": len(scope), "done": done, "tests": len(counted), "passed": passed, "open_critical": len(open_bad)}}


class ReleaseApprove(BaseModel):
    release_id: str
    gates_fingerprint: str
    note: str = Field(default="", max_length=4000)


def _gates_fp(g: dict) -> str:
    return governance.fingerprint([(x["key"], x["value"], x["passed"]) for x in g["gates"]])


def _approve_release(ctx: governance.Context, payload: dict) -> dict:
    rel = ctx.db.get(DiPeriod, payload["release_id"])
    if rel is None or rel.project_id != ctx.project_id:
        raise governance.Stale("The release is gone.")
    if rel.status == "closed":
        raise governance.Stale(f"{rel.name} is released already.")
    g = gates(ctx.db, ctx.tenant_id, ctx.project_id, rel)
    if _gates_fp(g) != payload["gates_fingerprint"]:
        raise governance.Stale("The quality gates changed after the proposal. Check the release again.")
    if not g["all_passed"]:
        raise governance.Stale("Not every quality gate passes.")
    rel.status = "closed"
    audit(ctx.db, "di.release.approved", tenant_id=ctx.tenant_id, workspace_id=ctx.project_id, actor=ctx.actor, release=rel.name, decision=ctx.decision_id,
          gates=g["gates"])
    return {"release": rel.name, "released": datetime.now(timezone.utc).date().isoformat(), "gates": len(g["gates"])}


governance.register(governance.Action("release.approve", "Approve a release to production", "release", "release_approve", ReleaseApprove,
                                      _approve_release, risk="critical", always_approval=True))


class ReadinessParams(BaseModel):
    period_id: str
    propose: bool = True


class ReleaseReadiness(Agent):
    key = "release_readiness"
    title = "Release readiness"
    module = "release"
    description = "Checks the quality gates of a release; proposes approving it when all pass"
    Params = ReadinessParams

    async def run(self, ctx: AgentContext, params: ReadinessParams) -> AgentResult:
        rel = ctx.db.get(DiPeriod, params.period_id)
        if rel is None or rel.kind != "release":
            raise ValueError("Choose a release.")
        g = gates(ctx.db, ctx.tenant_id, ctx.project_id, rel)
        res = AgentResult(data_as_of=datetime.now(timezone.utc).isoformat(), assumptions=["The latest result of each test case counts.",
                          "Defects are work items of kind bug in the release; critical and high count against the gate."],
                          limitations=["Only what is recorded in the hub is checked; results not uploaded are not seen."])
        for x in g["gates"]:
            res.metrics.append(Metric(key=f"gate.{x['key']}", title=x["title"], value=float(x["value"]) if isinstance(x["value"], (int, float, bool)) else None,
                                      unit="", formula=x["how"], inputs={"need": x["need"], "passed": x["passed"]}))
            res.findings.append(Finding(statement=f"{'Passes' if x['passed'] else 'Fails'}: {x['title']} ({x['how']}).",
                                        severity="info" if x["passed"] else "problem", evidence=[Evidence(ref=f"period:{rel.id}", text=rel.name)]))
        c = g["counts"]
        res.data_quality = DataQuality(records=c["items"] + c["tests"], completeness=1.0 if c["tests"] else 0.0, sample_size=c["tests"],
                                       grade="good" if c["tests"] >= 5 else "unknown" if not c["tests"] else "fair")
        res.confidence = "high" if c["tests"] >= 5 else "low" if c["tests"] else "insufficient"
        res.confidence_reason = f"{c['tests']} test case(s) with results; {c['items']} release item(s)."
        failing = [x["title"] for x in g["gates"] if not x["passed"]]
        res.summary = f"{rel.name}: " + ("every quality gate passes." if not failing else f"{len(failing)} gate(s) fail: {', '.join(failing)}.")
        if params.propose and g["all_passed"] and rel.status != "closed":
            res.proposals.append(Proposal(action="release.approve", title=f"Release {rel.name} to production",
                                          summary="Every quality gate passes. A person with the right to approve releases decides.",
                                          payload={"release_id": rel.id, "gates_fingerprint": _gates_fp(g)}, risk="critical"))
        return res


register(ReleaseReadiness())
