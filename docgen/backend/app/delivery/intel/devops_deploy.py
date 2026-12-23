"""Deployment intelligence (DevOps and release → deploy): deployments per environment and service, approvals, failures and rollbacks.

What it does, and what it never does
* The platform never deploys, never rolls back and never calls a CD system to do either. It records deployments (from the CI/CD
  connectors, from people, from a pipeline that reports back, or from a JSON upload), asks people to approve a deployment, and lets a
  pipeline ASK whether it may deploy.
* Recording (POST …/deployments/record) takes the fields of a plain deployment (environment, version, status, build, release) and the
  richer ones: service, commit, artifact, duration, failure reason, link, the deployment it rolled back and the approval it used.
* A rollback is recorded (POST …/deployments/{id}/rollback): a new successful deployment of the version rolled back to, with rollback_of
  pointing at the bad deployment, which is marked rolled_back. Nothing is rolled back by the platform.
* An approval (POST …/deployments/approvals) works out readiness checks, keeps them as evidence, and files the action deployment.approve
  in the Decision register. It always needs a person with "Approve releases to production"; the person who asked may not approve their
  own request (the register's rule, setting governance.self_approval). Approving re-runs the checks and is refused as stale when they
  changed since the request. An approval is valid for deployments.approval_hours and is used by the first deployment recorded with it.
* A pipeline asks GET …/deployments/approval?environment=&service=&version= with the same credentials it uses to report test results
  (an API token of a user with "Plan and update work items", the permission to record deployments) and gets {allowed, approval_id, reason}.

Formulas (the insight deployment_intelligence)
* success rate = succeeded ÷ (succeeded + failed + rolled back), per environment and service, in the window.
* rollback rate = deployments marked rolled back ÷ deployments recorded, per environment, in the window.
* time to roll back = rollback recorded at − bad deployment at, in hours.
* time to decide = approval decided at − requested at, in hours (median).
* deployment without approval = a deployment (not a rollback) to an environment of deployments.approval_required with no approval used
  by it.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.delivery import config, governance, qa
from app.delivery import insights as I
from app.delivery.agents.base import Evidence, Proposal
from app.delivery.api import project
from app.delivery.api_more import _gate, _see
from app.delivery.intel import operations_common as oc
from app.delivery.models import (DiCodeChange, DiDecision, DiDeployment, DiDeploymentApproval, DiIncident, DiPeriod, DiTestJob, DiTestSuite,
                                 utcnow)
from app.pipeline.engine import audit

MODULE = "deployments"
C = I.Col
_L = ("platform", "tenant", "business_unit", "project")
GROUP = "Deployments"

config.register(config.Key("deployments.approval_required", "Environments where a deployment needs an approval", "list", ["production"], _L, GROUP,
                           allow_empty=True,
                           help="A pipeline asking GET …/deployments/approval for one of these environments is allowed only with an approved, "
                                "unexpired and unused deployment approval. Deployments recorded there without one are reported as a problem."))
config.register(config.Key("deployments.approval_hours", "Hours a deployment approval stays valid", "int", 24, _L, GROUP, minimum=1, maximum=720,
                           help="Counted from the moment a person approves it. After that it expires and a new approval is needed."))
config.register(config.Key("deployments.require_previous", "A version must have succeeded in the previous environment first", "bool", True, _L, GROUP,
                           help="A readiness check of a deployment approval: the same version of the service succeeded in the environment before it "
                                "in promotion order. Shown as evidence to the approver; it does not stop the request."))

STATUSES = ("succeeded", "failed", "rolled_back")
APPROVAL_STATES = ("requested", "approved", "rejected", "used", "expired")
INCIDENT_BLOCKERS = ("sev1", "sev2")


# ============================================================================ small helpers

def _service(s: str | None) -> str:
    return (s or "").strip()


def _allowed_environments(db: Session, tenant_id: str, project_id: str) -> list[str]:
    """The names a deployment may use: the setting qa.environments (as the plain deployment route checks) and the added environments."""
    names = list(oc.names(db, tenant_id, project_id))
    for e in oc.environments(db, tenant_id, project_id):
        if e.name not in names:
            names.append(e.name)
    return names


def _check_environment(db: Session, tenant_id: str, project_id: str, env: str) -> None:
    names = _allowed_environments(db, tenant_id, project_id)
    if env not in names:
        raise HTTPException(422, f"Environment is one of {', '.join(names)}.")


def _needs_approval(db: Session, tenant_id: str, project_id: str, env: str) -> bool:
    req = config.value(db, tenant_id, project_id, "deployments.approval_required") or []
    return env.lower() in {x.lower() for x in req}


def _hours(a: datetime | None, b: datetime | None) -> float | None:
    return I.hours_between(oc.aware(a), oc.aware(b)) if a and b else None


def deployment_view(d: DiDeployment) -> dict:
    """The plain view of qa.deployment_view and the richer fields."""
    return {**qa.deployment_view(d), "service": d.service or "", "commit_sha": d.commit_sha or "", "artifact": d.artifact or "",
            "approval_id": d.approval_id, "failure_reason": d.failure_reason or "", "rollback_of": d.rollback_of, "duration_s": d.duration_s,
            "url": d.url or ""}


# ============================================================================ recording deployments

class RecordIn(BaseModel):
    environment: str = Field(min_length=1, max_length=40)
    version: str = Field(default="", max_length=80)
    status: str = Field(default="succeeded", pattern="^(succeeded|failed|rolled_back)$")
    build_ref: str = Field(default="", max_length=300)
    release_id: str | None = None
    service: str = Field(default="", max_length=120)
    commit_sha: str = Field(default="", max_length=64, pattern="^[0-9a-fA-F]*$")
    artifact: str = Field(default="", max_length=300)
    duration_s: float | None = Field(default=None, ge=0, le=7 * 86400)
    failure_reason: str = Field(default="", max_length=4000)
    url: str = Field(default="", max_length=500)
    rollback_of: str | None = Field(default=None, max_length=36)
    approval_id: str | None = Field(default=None, max_length=36)
    deployed_at: datetime | None = None

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        v = v.strip()
        if v and not re.match(r"^https?://", v):
            raise ValueError("a link starts with http:// or https://")
        return v


def _approval(db: Session, project_id: str, aid: str) -> DiDeploymentApproval:
    a = db.get(DiDeploymentApproval, aid)
    if a is None or a.project_id != project_id:
        raise HTTPException(404, "Deployment approval not found.")
    return a


def effective_status(db: Session, a: DiDeploymentApproval, now: datetime | None = None) -> tuple[str, str]:
    """The status of an approval as it stands now, with a reason, without writing anything.
    requested → rejected when its decision was rejected, withdrawn or failed (stale); approved → expired after valid_until."""
    now = now or I.now()
    if a.status in ("requested", "rejected") and a.decision_id:
        dec = db.get(DiDecision, a.decision_id)
        if dec is None:
            return "rejected", "its decision is gone"
        if dec.status in ("rejected", "withdrawn"):
            return "rejected", f"decision {dec.number} was {dec.status}" + (f": {dec.reason}" if dec.reason else "")
        if dec.status == "failed":
            return "rejected", f"decision {dec.number} could not be carried out: {(dec.result or {}).get('error', 'stale')}"
    if a.status == "approved" and a.valid_until and oc.aware(a.valid_until) <= now:
        return "expired", f"approved until {oc.iso(a.valid_until)}"
    return a.status, ""


def sync(db: Session, a: DiDeploymentApproval) -> DiDeploymentApproval:
    """Writes the effective status (the register has no hook for a rejection, so it is brought up to date when approvals are read)."""
    st, why = effective_status(db, a)
    if st != a.status:
        if st == "rejected":
            dec = db.get(DiDecision, a.decision_id) if a.decision_id else None
            a.decided_by = (dec.decided_by or dec.proposed_by) if dec else "system"
            a.decided_at = (dec.decided_at if dec and dec.decided_at else utcnow())
            a.note = ((a.note + "\n") if a.note else "") + f"Rejected: {why}."
        a.status = st
    return a


def record(db: Session, tenant_id: str, project_id: str, actor: str, body: RecordIn, source: str = "manual") -> tuple[DiDeployment, dict]:
    """Records one deployment with its richer fields, as the plain route does (same environment and release checks, same audit, same
    AFTER_DEPLOY hooks). With approval_id: the approval must be of this project and of the same environment, service and version (else 422);
    when it is approved and still valid it is marked used by this deployment, otherwise the deployment is recorded all the same (it
    happened) and the answer says why the approval did not count. Returns (deployment, {approval_used, approval_note})."""
    _check_environment(db, tenant_id, project_id, body.environment)
    rel = qa._release(db, project_id, body.release_id)
    service = _service(body.service)
    at = oc.aware(body.deployed_at) if body.deployed_at else None
    if at and at > I.now() + timedelta(minutes=5):
        raise HTTPException(422, "A deployment cannot be in the future.")
    if body.rollback_of:
        bad = db.get(DiDeployment, body.rollback_of)
        if bad is None or bad.project_id != project_id:
            raise HTTPException(422, "rollback_of: no such deployment in this project.")
    appr = None
    if body.approval_id:
        appr = db.get(DiDeploymentApproval, body.approval_id)
        if appr is None or appr.project_id != project_id:
            raise HTTPException(422, "approval_id: no such deployment approval in this project.")
        if (appr.environment, _service(appr.service), appr.version) != (body.environment, service, body.version):
            raise HTTPException(422, f"approval_id: that approval is for {appr.version} of {appr.service or 'the application'} to {appr.environment}.")
    d = DiDeployment(tenant_id=tenant_id, project_id=project_id, release_id=rel.id if rel else None, environment=body.environment,
                     version=body.version, status=body.status, build_ref=body.build_ref, source=source, created_by=actor,
                     service=service or None, commit_sha=body.commit_sha.lower() or None, artifact=body.artifact or None,
                     failure_reason=body.failure_reason or None, rollback_of=body.rollback_of, duration_s=body.duration_s, url=body.url or None,
                     approval_id=appr.id if appr else None)
    if at:
        d.deployed_at = at
    db.add(d)
    db.flush()
    used, note = False, ""
    if appr is not None:
        sync(db, appr)
        if appr.status == "approved":
            appr.status, appr.deployment_id, used = "used", d.id, True
        else:
            note = f"The approval is {appr.status}, so it does not count for this deployment."
    audit(db, "di.deployment", tenant_id=tenant_id, workspace_id=project_id, actor=actor, environment=d.environment, version=d.version, status=d.status,
          service=service, commit=d.commit_sha, approval=d.approval_id, approval_used=used, rollback_of=d.rollback_of)
    for hook in qa.AFTER_DEPLOY:            # test suites after a deployment, environment versions…
        hook(db, d, actor)
    return d, {"approval_used": used, "approval_note": note}


@project.post("/deployments/record", status_code=201)
def record_deployment(ws_id: str, body: RecordIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Records a deployment that happened (the platform does not deploy). Body: environment, version, status (succeeded, failed or
    rolled_back), build_ref, release_id, and optionally service, commit_sha, artifact, duration_s, failure_reason, url, rollback_of,
    approval_id and deployed_at. Needs "Plan and update work items" (as POST …/deployments). Returns the deployment with approval_used."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "record deployments", MODULE)
    d, extra = record(db, ws.tenant_id, ws.id, actor, body)
    db.commit()
    return {**deployment_view(d), **extra}


class RollbackIn(BaseModel):
    to_version: str = Field(default="", max_length=80, description="The version rolled back to; empty: the last good one before it")
    reason: str = Field(min_length=3, max_length=4000)
    build_ref: str = Field(default="", max_length=300)
    deployed_at: datetime | None = None


def last_good(db: Session, bad: DiDeployment) -> DiDeployment | None:
    """The latest successful deployment of the same environment and service before the bad one."""
    q = select(DiDeployment).where(DiDeployment.project_id == bad.project_id, DiDeployment.environment == bad.environment,
                                   DiDeployment.status == "succeeded", DiDeployment.deployed_at < bad.deployed_at, DiDeployment.id != bad.id)
    q = q.where(DiDeployment.service == bad.service) if bad.service else q.where((DiDeployment.service.is_(None)) | (DiDeployment.service == ""))
    return db.scalars(q.order_by(DiDeployment.deployed_at.desc()).limit(1)).first()


def record_rollback(db: Session, tenant_id: str, project_id: str, actor: str, bad: DiDeployment, body: RollbackIn) -> DiDeployment:
    """Records that a rollback happened: a successful deployment of to_version (default: the last good version before the bad one) with
    rollback_of = the bad deployment, which is marked rolled_back. The bad deployment keeps its failure reason, or gets the reason given."""
    if bad.status == "rolled_back" or db.scalar(select(DiDeployment.id).where(DiDeployment.rollback_of == bad.id).limit(1)):
        raise HTTPException(409, "A rollback of this deployment is recorded already.")
    to = body.to_version.strip()
    if not to:
        good = last_good(db, bad)
        if good is None or not good.version:
            raise HTTPException(422, "There is no earlier good version of this service in this environment: give to_version.")
        to = good.version
    if to == bad.version:
        raise HTTPException(422, "Rolling back goes to another version than the bad one.")
    at = oc.aware(body.deployed_at) if body.deployed_at else I.now()
    if at < oc.aware(bad.deployed_at):
        raise HTTPException(422, "The rollback comes after the deployment it rolls back.")
    d, _ = record(db, tenant_id, project_id, actor, RecordIn(environment=bad.environment, version=to, status="succeeded", build_ref=body.build_ref,
                                                             release_id=bad.release_id, service=bad.service or "", rollback_of=bad.id, deployed_at=at,
                                                             failure_reason=""), source="rollback")
    bad.status = "rolled_back"
    bad.failure_reason = bad.failure_reason or body.reason
    audit(db, "di.deployment.rollback", tenant_id=tenant_id, workspace_id=project_id, actor=actor, environment=bad.environment,
          service=bad.service or "", from_version=bad.version, to_version=to, reason=body.reason, bad=bad.id, rollback=d.id)
    return d


@project.post("/deployments/{deployment_id}/rollback", status_code=201)
def rollback(ws_id: str, deployment_id: str, body: RollbackIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
             actor: str = Depends(get_actor)):
    """Records that a deployment was rolled back (it was done in the CD system; the platform does not roll back). Body: to_version
    (empty: the last good version of the service in that environment), reason, build_ref, deployed_at. The bad deployment is marked
    rolled_back. Needs "Plan and update work items". Returns {rollback, rolled_back}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "record rollbacks", MODULE)
    bad = db.get(DiDeployment, deployment_id)
    if bad is None or bad.project_id != ws.id:
        raise HTTPException(404, "Deployment not found.")
    d = record_rollback(db, ws.tenant_id, ws.id, actor, bad, body)
    db.commit()
    return {"rollback": deployment_view(d), "rolled_back": deployment_view(bad)}


class UploadIn(BaseModel):
    deployments: list[dict] = Field(min_length=1, max_length=2000)
    apply: bool = False


_ALIASES = {"env": "environment", "environment_name": "environment", "sha": "commit_sha", "commit": "commit_sha", "image": "artifact",
            "duration": "duration_s", "reason": "failure_reason", "error": "failure_reason", "at": "deployed_at", "finished_at": "deployed_at",
            "created_at": "deployed_at", "state": "status", "build": "build_ref", "app": "service", "application": "service", "tag": "version"}
_STATUS = {"success": "succeeded", "successful": "succeeded", "ok": "succeeded", "deployed": "succeeded", "failure": "failed", "error": "failed",
           "rollback": "rolled_back", "rolled back": "rolled_back", "reverted": "rolled_back"}


def _row(raw: dict) -> dict:
    out: dict[str, Any] = {}
    for k, v in raw.items():
        k = _ALIASES.get(str(k).strip().lower(), str(k).strip().lower())
        if k in RecordIn.model_fields and k not in out and v not in (None, ""):
            out[k] = v
    if isinstance(out.get("status"), str):
        s = out["status"].strip().lower()
        out["status"] = _STATUS.get(s, s)
    for k in ("version", "build_ref", "service", "artifact", "failure_reason", "environment"):
        if k in out and not isinstance(out[k], str):
            out[k] = str(out[k])
    out.pop("approval_id", None)            # an upload does not use approvals
    out.pop("rollback_of", None)
    return out


def upload(db: Session, tenant_id: str, project_id: str, actor: str, body: UploadIn) -> dict:
    """A JSON list of deployments (as a CD tool exports them). Each row is checked like POST …/deployments/record; a row with the same
    environment, service, version, status and time as a recorded deployment is unchanged. Preview first (apply false), then apply."""
    rows, counts = [], Counter()
    seen: set[tuple] = set()
    for i, raw in enumerate(body.deployments, start=1):
        row = {"row": i, "status": "new", "problem": "", "environment": "", "service": "", "version": "", "outcome": "", "at": None}
        try:
            data = RecordIn.model_validate(_row(raw if isinstance(raw, dict) else {}))
            _check_environment(db, tenant_id, project_id, data.environment)
            qa._release(db, project_id, data.release_id)
            at = oc.aware(data.deployed_at) if data.deployed_at else None
            if at is None:
                raise HTTPException(422, "deployed_at (or at, finished_at) is needed in an upload.")
            row.update(environment=data.environment, service=_service(data.service), version=data.version, outcome=data.status, at=oc.iso(at))
            key = (data.environment, _service(data.service), data.version, data.status, at.replace(microsecond=0))
            q = select(DiDeployment.id).where(DiDeployment.project_id == project_id, DiDeployment.environment == data.environment,
                                              DiDeployment.version == data.version, DiDeployment.status == data.status, DiDeployment.deployed_at == at)
            if key in seen or db.scalar(q.limit(1)):
                row["status"] = "unchanged"
            elif body.apply:
                record(db, tenant_id, project_id, actor, data, source="upload")
            seen.add(key)
        except HTTPException as e:
            row.update(status="error", problem=str(e.detail))
        except ValueError as e:              # pydantic
            msg = getattr(e, "errors", None)
            row.update(status="error", problem="; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in msg()) if msg else str(e))
        counts[row["status"]] += 1
        rows.append(row)
    if body.apply:
        audit(db, "di.deployment.upload", tenant_id=tenant_id, workspace_id=project_id, actor=actor, **{k: counts.get(k, 0) for k in ("new", "unchanged", "error")})
    return {"rows": rows, "counts": {k: counts.get(k, 0) for k in ("new", "unchanged", "error")}, "applied": body.apply}


@project.post("/deployments/upload")
def upload_deployments(ws_id: str, body: UploadIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Previews (apply false) or records (apply true) a JSON list of deployments: environment, service, version, status, deployed_at and
    the other fields of POST …/deployments/record (common names such as env, sha, image, at are understood). Needs "Plan and update work
    items". Returns {rows, counts, applied}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "upload deployments", MODULE)
    out = upload(db, ws.tenant_id, ws.id, actor, body)
    if body.apply:
        db.commit()
    else:
        db.rollback()
    return out


# ============================================================================ readiness checks and approvals

def readiness(db: Session, tenant_id: str, project_id: str, environment: str, service: str, version: str, release_id: str | None) -> dict:
    """The readiness checks of a deployment, as evidence for the person who approves it. Each check: key, title, state (passed, failed or
    info: not counted), value and how it was worked out.

    * approval       whether the environment is in deployments.approval_required (info);
    * previous       the same version of the service succeeded in the environment before it in promotion order
                     (counted when deployments.require_previous is on, else info);
    * release_gates  the quality gates of the release (qa.gates, without the security gate), when a release is given;
    * security       the security gate of the release (app/delivery/intel/pipeline_security.py), when a release is given and Security is on;
    * incidents      open sev1 or sev2 incidents in the target environment;
    * tests          automated test suites whose latest finished run of this version failed.
    """
    service = _service(service)
    checks: list[dict] = []

    def check(key: str, title: str, state: str, value: Any, how: str) -> None:
        checks.append({"key": key, "title": title, "state": state, "passed": state != "failed", "value": value, "how": how})

    needs = _needs_approval(db, tenant_id, project_id, environment)
    check("approval", "Approval needed", "info", needs, f"{environment} is {'in' if needs else 'not in'} the setting deployments.approval_required")

    envs = [e.name for e in oc.environments(db, tenant_id, project_id)]
    idx = envs.index(environment) if environment in envs else None
    required = bool(config.value(db, tenant_id, project_id, "deployments.require_previous"))
    if idx is None:
        check("previous", "Succeeded in the previous environment", "info", None, f"{environment} is not in the promotion order")
    elif idx == 0:
        check("previous", "Succeeded in the previous environment", "info", None, f"{environment} is the first environment of the promotion order")
    else:
        prev = envs[idx - 1]
        q = select(DiDeployment).where(DiDeployment.project_id == project_id, DiDeployment.environment == prev, DiDeployment.version == version,
                                       DiDeployment.status == "succeeded")
        q = q.where(DiDeployment.service == service) if service else q.where((DiDeployment.service.is_(None)) | (DiDeployment.service == ""))
        got = db.scalars(q.order_by(DiDeployment.deployed_at.desc()).limit(1)).first()
        how = (f"{version} succeeded in {prev} on {oc.aware(got.deployed_at):%Y-%m-%d %H:%M}" if got else f"no successful deployment of {version} to {prev}")
        check("previous", f"Succeeded in {prev} first", ("passed" if got else "failed") if required else "info", bool(got),
              how + ("" if required else " (not required: deployments.require_previous is off)"))

    if release_id:
        rel = qa._release(db, project_id, release_id)
        g = qa.gates(db, tenant_id, project_id, rel)
        plain = [x for x in g["gates"] if x["key"] != "security"]
        bad = [x["title"] for x in plain if not x["passed"]]
        check("release_gates", f"Quality gates of {rel.name}", "failed" if bad else "passed", len(bad),
              ("failing: " + ", ".join(bad)) if bad else f"all {len(plain)} gate(s) pass")
        sec = next((x for x in g["gates"] if x["key"] == "security"), None)
        if sec is None:
            check("security", "Security gate", "info", None, "not checked: Security intelligence is off for this project")
        else:
            check("security", "Security gate", "passed" if sec["passed"] else "failed", sec["value"], sec["how"])
    else:
        check("release_gates", "Quality gates of the release", "info", None, "no release given")

    inc = list(db.execute(select(DiIncident.key, DiIncident.severity, DiIncident.service).where(
        DiIncident.project_id == project_id, DiIncident.environment == environment, DiIncident.status.in_(oc.OPEN_INCIDENT),
        DiIncident.severity.in_(INCIDENT_BLOCKERS)).order_by(DiIncident.key)))
    check("incidents", f"Open sev1/sev2 incidents in {environment}", "failed" if inc else "passed", len(inc),
          ", ".join(f"{k} ({s}{', ' + sv if sv else ''})" for k, s, sv in inc) or "none")

    jobs = db.execute(select(DiTestJob, DiTestSuite.name).join(DiTestSuite, DiTestSuite.id == DiTestJob.suite_id).where(
        DiTestJob.project_id == project_id, DiTestJob.version == version, DiTestJob.status.in_(("passed", "failed")))
        .order_by(DiTestJob.requested_at)).all()
    last: dict[str, tuple[str, str]] = {}
    for j, name in jobs:
        last[j.suite_id] = (name, j.status)
    failing = sorted(n for n, s in last.values() if s == "failed")
    if not last:
        check("tests", f"Automated tests of {version}", "info", 0, "no automated test run of this version is recorded")
    else:
        check("tests", f"Automated tests of {version}", "failed" if failing else "passed", len(failing),
              ("failing: " + ", ".join(failing)) if failing else f"latest run of {len(last)} suite(s) passed")

    counted = [x for x in checks if x["state"] != "info"]
    return {"environment": environment, "service": service, "version": version, "release_id": release_id, "needs_approval": needs,
            "checks": checks, "all_passed": all(x["passed"] for x in counted), "failing": [x["title"] for x in counted if not x["passed"]],
            "fingerprint": checks_fingerprint(checks), "checked_at": I.now().isoformat(timespec="seconds")}


def checks_fingerprint(checks: list[dict]) -> str:
    return governance.fingerprint([(x["key"], x["state"], x["value"]) for x in checks])


class ApprovePayload(BaseModel):
    approval_id: str
    environment: str
    service: str = ""
    version: str
    checks_fingerprint: str


def _approve(ctx: governance.Context, payload: dict) -> dict:
    """deployment.approve, run by the register when a person approves: the checks must be as they were when it was asked (else stale);
    the approval becomes approved, valid for deployments.approval_hours. The platform deploys nothing."""
    a = ctx.db.get(DiDeploymentApproval, payload["approval_id"])
    if a is None or a.project_id != ctx.project_id:
        raise governance.Stale("The deployment approval is gone.")
    if a.status != "requested":
        raise governance.Stale(f"The deployment approval is {a.status} already.")
    r = readiness(ctx.db, ctx.tenant_id, ctx.project_id, a.environment, a.service, a.version, a.release_id)
    if r["fingerprint"] != payload["checks_fingerprint"]:
        raise governance.Stale("The readiness checks changed after the request. Ask for the approval again to see them as they are now.")
    hours = int(config.value(ctx.db, ctx.tenant_id, ctx.project_id, "deployments.approval_hours") or 24)
    now = utcnow()
    a.status, a.decided_by, a.decided_at, a.valid_until = "approved", ctx.actor, now, now + timedelta(hours=hours)
    audit(ctx.db, "di.deployment.approved", tenant_id=ctx.tenant_id, workspace_id=ctx.project_id, actor=ctx.actor, approval=a.id,
          environment=a.environment, service=a.service, version=a.version, decision=ctx.decision_id, valid_hours=hours)
    return {"approval_id": a.id, "environment": a.environment, "service": a.service, "version": a.version,
            "valid_until": oc.iso(a.valid_until), "note": "The pipeline may now deploy; the platform deploys nothing."}


governance.register(governance.Action("deployment.approve", "Approve a deployment to an environment", MODULE, "release_approve", ApprovePayload,
                                      _approve, risk="high", always_approval=True))


class ApprovalIn(BaseModel):
    environment: str = Field(min_length=1, max_length=40)
    service: str = Field(default="", max_length=120)
    version: str = Field(min_length=1, max_length=80)
    release_id: str | None = None
    note: str = Field(default="", max_length=4000)


def approval_view(db: Session, a: DiDeploymentApproval, decisions: dict[str, DiDecision] | None = None) -> dict:
    st, why = effective_status(db, a)
    dec = (decisions or {}).get(a.decision_id or "") or (db.get(DiDecision, a.decision_id) if a.decision_id else None)
    checks = (a.checks or {}).get("checks", [])
    return {"id": a.id, "environment": a.environment, "service": a.service, "version": a.version, "release_id": a.release_id, "status": st,
            "status_reason": why, "decision_id": a.decision_id, "decision_number": dec.number if dec else None, "decision_status": dec.status if dec else None,
            "checks": checks, "failing": [x["title"] for x in checks if x.get("state") == "failed"], "note": a.note, "requested_by": a.requested_by,
            "requested_at": oc.iso(a.requested_at), "decided_by": a.decided_by, "decided_at": oc.iso(a.decided_at), "valid_until": oc.iso(a.valid_until),
            "deployment_id": a.deployment_id}


def request_approval(db: Session, tenant_id: str, project_id: str, actor: str, body: ApprovalIn) -> DiDeploymentApproval:
    """Works out the readiness checks, keeps them, and files deployment.approve in the Decision register (always a person decides)."""
    _check_environment(db, tenant_id, project_id, body.environment)
    rel = qa._release(db, project_id, body.release_id)
    service = _service(body.service)
    for a in db.scalars(select(DiDeploymentApproval).where(DiDeploymentApproval.project_id == project_id, DiDeploymentApproval.environment == body.environment,
                                                           DiDeploymentApproval.service == service, DiDeploymentApproval.version == body.version,
                                                           DiDeploymentApproval.status.in_(("requested", "approved")))):
        if sync(db, a).status in ("requested", "approved"):
            raise HTTPException(409, f"There is a deployment approval of {body.version} to {body.environment} that is {a.status} already.")
    r = readiness(db, tenant_id, project_id, body.environment, service, body.version, rel.id if rel else None)
    a = DiDeploymentApproval(tenant_id=tenant_id, project_id=project_id, release_id=rel.id if rel else None, environment=body.environment,
                             service=service, version=body.version, status="requested", checks=r, note=body.note, requested_by=actor)
    db.add(a)
    db.flush()
    what = f"{body.version} of {service}" if service else body.version
    fail = r["failing"]
    summary = ((f"{len(fail)} readiness check(s) fail: {', '.join(fail)}. " if fail else "Every readiness check passes. ") +
               "Approving lets the pipeline deploy (it asks GET …/deployments/approval); the platform deploys nothing." + (f"\n\n{body.note}" if body.note else ""))
    prod = body.environment.lower() in {x.lower() for x in (config.value(db, tenant_id, project_id, "cicd.production_environments") or [])} \
        or oc.guess_kind(body.environment) == "production"
    d = governance.propose(db, tenant_id, project_id, "deployment.approve",
                           {"approval_id": a.id, "environment": body.environment, "service": service, "version": body.version,
                            "checks_fingerprint": r["fingerprint"]},
                           actor=actor, title=f"Deploy {what} to {body.environment}", summary=summary,
                           evidence=[{"ref": f"deployment_approval:{a.id}", "text": f"{x['title']}: {x['state']} ({x['how']})"} for x in r["checks"]],
                           impact={"environment": body.environment, "service": service, "version": body.version, "failing_checks": fail},
                           risk="critical" if prod else "high" if fail else "medium", period_id=rel.id if rel else None)
    a.decision_id = d.id
    audit(db, "di.deployment.approval_requested", tenant_id=tenant_id, workspace_id=project_id, actor=actor, approval=a.id, decision=d.id,
          environment=a.environment, service=service, version=a.version, failing=fail)
    db.flush()
    return a


@project.post("/deployments/approvals", status_code=201)
def create_approval(ws_id: str, body: ApprovalIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Asks for a person's approval to deploy a version of a service to an environment. Body: environment, service, version, release_id
    (optional), note. The readiness checks are worked out and kept; the request goes into Decisions as deployment.approve, which needs
    "Approve releases to production" and somebody other than the requester. Needs "Plan and update work items". Returns the approval."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "ask for deployment approvals", MODULE)
    a = request_approval(db, ws.tenant_id, ws.id, actor, body)
    db.commit()
    return approval_view(db, a)


@project.get("/deployments/approvals/checks")
def approval_checks(ws_id: str, environment: str, version: str, service: str = "", release_id: str | None = None, db: Session = Depends(get_db),
                    c: Container = Depends(get_container)):
    """The readiness checks a deployment approval would carry, without asking for it. Read only."""
    ws = _see(db, c, ws_id, MODULE)
    _check_environment(db, ws.tenant_id, ws.id, environment)
    return readiness(db, ws.tenant_id, ws.id, environment, service, version, release_id or None)


@project.get("/deployments/approvals")
def list_approvals(ws_id: str, status: str = "", environment: str = "", limit: int = 100, db: Session = Depends(get_db),
                   c: Container = Depends(get_container)):
    """Lists deployment approvals, newest first, with their checks and decision; optionally of one status or environment.
    Brings the status up to date (rejected in Decisions, expired). Returns {approvals}."""
    ws = _see(db, c, ws_id, MODULE)
    q = select(DiDeploymentApproval).where(DiDeploymentApproval.project_id == ws.id)
    if environment:
        q = q.where(DiDeploymentApproval.environment == environment)
    rows = [sync(db, a) for a in db.scalars(q.order_by(DiDeploymentApproval.requested_at.desc()).limit(max(1, min(limit, 500))))]
    db.commit()
    out = [approval_view(db, a) for a in rows]
    return {"approvals": [x for x in out if not status or x["status"] == status],
            "environments": _allowed_environments(db, ws.tenant_id, ws.id),
            "approval_required": list(config.value(db, ws.tenant_id, ws.id, "deployments.approval_required") or []),
            "approval_hours": config.value(db, ws.tenant_id, ws.id, "deployments.approval_hours")}


@project.get("/deployments/recent")
def recent_deployments(ws_id: str, environment: str = "", limit: int = 50, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """The latest deployments with their richer fields, newest first (for the rollback form). Read only. Returns {deployments}."""
    ws = _see(db, c, ws_id, MODULE)
    q = select(DiDeployment).where(DiDeployment.project_id == ws.id)
    if environment:
        q = q.where(DiDeployment.environment == environment)
    rows = db.scalars(q.order_by(DiDeployment.deployed_at.desc()).limit(max(1, min(limit, 500))))
    return {"deployments": [deployment_view(d) for d in rows]}


def may_deploy(db: Session, tenant_id: str, project_id: str, environment: str, service: str, version: str) -> dict:
    """{allowed, approval_id, reason, needs_approval, valid_until}: allowed when the environment needs no approval, or an approved,
    unexpired, unused approval of this environment, service and version exists."""
    service = _service(service)
    if not _needs_approval(db, tenant_id, project_id, environment):
        return {"allowed": True, "approval_id": None, "needs_approval": False, "valid_until": None,
                "reason": f"{environment} needs no approval (setting deployments.approval_required)."}
    rows = [sync(db, a) for a in db.scalars(select(DiDeploymentApproval).where(
        DiDeploymentApproval.project_id == project_id, DiDeploymentApproval.environment == environment, DiDeploymentApproval.service == service,
        DiDeploymentApproval.version == version).order_by(DiDeploymentApproval.requested_at.desc()))]
    ok = next((a for a in rows if a.status == "approved"), None)
    if ok:
        return {"allowed": True, "approval_id": ok.id, "needs_approval": True, "valid_until": oc.iso(ok.valid_until),
                "reason": f"Approved by {ok.decided_by} until {oc.iso(ok.valid_until)}. Record the deployment with this approval_id."}
    latest = rows[0] if rows else None
    why = (f"The latest approval is {latest.status}." if latest else "No deployment approval was asked for.")
    return {"allowed": False, "approval_id": latest.id if latest else None, "needs_approval": True, "valid_until": None,
            "reason": f"{environment} needs an approved deployment approval of {version}. {why}"}


@project.get("/deployments/approval")
def pipeline_may_deploy(ws_id: str, environment: str, version: str, service: str = "", db: Session = Depends(get_db),
                        c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """For a pipeline, before it deploys: may it deploy this version of this service to this environment? Authenticates like the
    other CI callbacks (POST …/test-jobs/{id}/result): an API token of a user with "Plan and update work items", the permission that
    records deployments. Returns {allowed, approval_id, reason, needs_approval, valid_until}. Nothing is deployed by the platform."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "ask whether a deployment is approved", MODULE)
    out = may_deploy(db, ws.tenant_id, ws.id, environment, service, version)
    db.commit()
    return out


# ============================================================================ the insight

class Params(BaseModel):
    days: int = Field(default=30, ge=1, le=365, description="How many days back")
    environment: str = Field(default="", max_length=40, description="Only this environment")
    service: str = Field(default="", max_length=120, description="Only this service")


CLUSTERS = (
    ("timeout", r"time ?out|timed out|deadline"),
    ("health check", r"health ?check|readiness|liveness|probe|crash ?loop|unhealthy"),
    ("image or artifact", r"image ?pull|errimagepull|manifest|artifact|not found in registry|no such image|pull access"),
    ("database migration", r"migration|schema|flyway|liquibase|alembic|database|\bdb\b"),
    ("configuration or secret", r"config|secret|env(ironment)? var|missing (key|variable)|certificate|\btls\b"),
    ("permission", r"permission|forbidden|unauthori[sz]ed|access denied|\brbac\b|\b403\b|\b401\b"),
    ("resources", r"quota|out of memory|\boom\b|insufficient|resources?|capacity|disk"),
    ("tests after deployment", r"smoke|test(s)? failed|verification|canary"),
)


def cluster(reason: str | None) -> str:
    """A failure reason → a named cluster by the first rule that matches its words; "no reason recorded" or "other"."""
    t = (reason or "").lower()
    if not t.strip():
        return "no reason recorded"
    return next((name for name, rx in CLUSTERS if re.search(rx, t)), "other")


def _same(a: DiDeployment, b: DiDeployment) -> bool:
    return a.environment == b.environment and _service(a.service) == _service(b.service)


def _carried(changes: list[DiCodeChange], d: DiDeployment, before: DiDeployment | None) -> list[DiCodeChange]:
    """The code changes a deployment carried: its commit, and pull requests merged after the previous successful deployment of the same
    environment and service and before it, touching its service (or naming no service)."""
    out = []
    t1, t0 = oc.aware(d.deployed_at), oc.aware(before.deployed_at) if before else None
    sha = (d.commit_sha or "").lower()
    svc = _service(d.service).lower()
    for ch in changes:
        if ch.kind == "commit" and sha and len(sha) >= 7 and (ch.ref.lower().startswith(sha) or sha.startswith(ch.ref.lower())):
            out.append(ch)
        elif ch.kind == "pull_request" and ch.merged_at and t0 is not None and t0 < oc.aware(ch.merged_at) <= t1:
            if not svc or not ch.services or svc in {s.lower() for s in ch.services}:
                out.append(ch)
    return out[:20]


def compute(ctx: I.Ctx, p: Params) -> I.Report:
    db, pid, tid = ctx.db, ctx.project_id, ctx.tenant_id
    now = I.now()
    since = now - timedelta(days=p.days)
    envs = oc.environments(db, tid, pid)
    pos = {e.name: i for i, e in enumerate(envs)}
    all_deps = list(db.scalars(select(DiDeployment).where(DiDeployment.project_id == pid).order_by(DiDeployment.deployed_at, DiDeployment.id)))
    by_id = {d.id: d for d in all_deps}
    services = sorted({_service(d.service) for d in all_deps if _service(d.service)})
    options = {"days": [{"value": d, "label": f"Last {d} days"} for d in (7, 14, 30, 90, 180)],
               "environment": [{"value": "", "label": "All environments"}] + [{"value": e.name, "label": e.name} for e in envs],
               "service": [{"value": "", "label": "All services"}] + [{"value": s, "label": s} for s in services]}
    scope = {"days": p.days, "environment": p.environment or "all", "service": p.service or "all"}

    def keep(d: DiDeployment) -> bool:
        return (not p.environment or d.environment == p.environment) and (not p.service or _service(d.service) == p.service)

    deps = [d for d in all_deps if keep(d) and oc.aware(d.deployed_at) >= since]
    aq = select(DiDeploymentApproval).where(DiDeploymentApproval.project_id == pid)
    approvals = [a for a in db.scalars(aq.order_by(DiDeploymentApproval.requested_at))
                 if oc.aware(a.requested_at) >= since and (not p.environment or a.environment == p.environment) and (not p.service or a.service == p.service)]
    all_approvals = list(db.scalars(aq))
    decisions = {x.id: x for x in db.scalars(select(DiDecision).where(DiDecision.id.in_([a.decision_id for a in approvals if a.decision_id])))} if approvals else {}
    if not deps and not approvals:
        return I.Report(summary=f"No deployments or deployment approvals in the last {p.days} days. Deployments come from the CI/CD connectors "
                                "(Import → Connectors), from a pipeline that reports back (POST …/deployments/record), or from an upload.",
                        scope=scope, options=options, records=0, notes=["Nothing to go on: no deployments recorded in the window."])

    # -------- by environment and service
    groups: dict[tuple[str, str], list[DiDeployment]] = defaultdict(list)
    for d in deps:
        groups[(d.environment, _service(d.service))].append(d)
    by_rows = []
    for (env, svc), xs in sorted(groups.items(), key=lambda kv: (pos.get(kv[0][0], 99), kv[0][0], kv[0][1])):
        n = Counter(d.status for d in xs)
        good = [d for d in xs if d.status == "succeeded"]
        dur = [d.duration_s / 60 for d in xs if d.duration_s is not None]
        by_rows.append({"environment": env, "service": svc or "–", "count": len(xs), "succeeded": n["succeeded"], "failed": n["failed"],
                        "rolled_back": n["rolled_back"], "rate": I.ratio(n["succeeded"], n["succeeded"] + n["failed"] + n["rolled_back"]),
                        "median_minutes": I.median(dur), "last_version": good[-1].version if good else "–",
                        "last_at": oc.iso(xs[-1].deployed_at)})
    counts = Counter(d.status for d in deps)
    rate = I.ratio(counts["succeeded"], counts["succeeded"] + counts["failed"] + counts["rolled_back"])
    med = I.median([d.duration_s / 60 for d in deps if d.duration_s is not None])

    # -------- approvals and deployments without one
    a_by_dep = {a.deployment_id: a for a in all_approvals if a.deployment_id}
    a_by_id = {a.id: a for a in all_approvals}

    def approval_word(d: DiDeployment) -> str:
        a = a_by_dep.get(d.id)
        if a is not None:
            return f"used ({a.decided_by})"
        if d.approval_id and d.approval_id in a_by_id:
            return f"{effective_status(db, a_by_id[d.approval_id], now)[0]}, not counted"
        if d.rollback_of:
            return "rollback"
        return "none" if _needs_approval(db, tid, pid, d.environment) else "not needed"

    unapproved = [d for d in deps if _needs_approval(db, tid, pid, d.environment) and not d.rollback_of and d.id not in a_by_dep]

    # -------- history
    history = [{"id": d.id, "at": oc.iso(d.deployed_at), "environment": d.environment, "service": _service(d.service) or "–", "version": d.version,
                "status": d.status.replace("_", " "), "approval": approval_word(d), "build": d.build_ref, "commit": (d.commit_sha or "")[:10],
                "artifact": d.artifact or "", "duration": round(d.duration_s / 60, 1) if d.duration_s is not None else None, "by": d.created_by,
                "source": d.source, "rollback_of": by_id[d.rollback_of].version if d.rollback_of in by_id else "", "url": d.url or ""}
               for d in reversed(deps)][:300]

    # -------- failed deployment analysis
    changes = list(db.scalars(select(DiCodeChange).where(DiCodeChange.project_id == pid, DiCodeChange.kind.in_(("pull_request", "commit")))))
    incidents = list(db.scalars(select(DiIncident).where(DiIncident.project_id == pid, DiIncident.started_at >= since - timedelta(days=1))))
    failures, clusters_n, cluster_rows = [], Counter(), defaultdict(lambda: {"count": 0, "environments": set(), "examples": []})
    with_incident = []
    for d in deps:
        if d.status not in ("failed", "rolled_back"):
            continue
        earlier = [x for x in all_deps if _same(x, d) and x.status == "succeeded" and oc.aware(x.deployed_at) < oc.aware(d.deployed_at) and x.id != d.id]
        later = [x for x in all_deps if _same(x, d) and x.status == "succeeded" and oc.aware(x.deployed_at) > oc.aware(d.deployed_at)]
        before, after = (earlier[-1] if earlier else None), (later[0] if later else None)
        carried = _carried(changes, d, before)
        prs = [f"PR {c.ref}" for c in carried if c.kind == "pull_request"]
        commits = [c.ref[:10] for c in carried if c.kind == "commit"]
        stories = sorted({k for c in carried for k in (c.item_keys or [])})
        t = oc.aware(d.deployed_at)
        inc = [i for i in incidents if i.environment == d.environment and t <= oc.aware(i.started_at) <= t + timedelta(hours=24)
               and (not d.service or not i.service or i.service.lower() == d.service.lower())]
        cl = cluster(d.failure_reason)
        clusters_n[cl] += 1
        cr = cluster_rows[cl]
        cr["count"] += 1
        cr["environments"].add(d.environment)
        if d.failure_reason and len(cr["examples"]) < 3:
            cr["examples"].append(d.failure_reason[:120])
        if inc:
            with_incident.append((d, inc))
        failures.append({"id": d.id, "at": oc.iso(d.deployed_at), "environment": d.environment, "service": _service(d.service) or "–", "version": d.version,
                         "status": d.status.replace("_", " "), "reason": d.failure_reason or "", "cluster": cl, "build": d.build_ref,
                         "commit": (d.commit_sha or "")[:10] or ", ".join(commits), "prs": prs, "stories": stories,
                         "before": f"{before.version} ({oc.iso(before.deployed_at)})" if before else "–",
                         "after": f"{after.version} after {_hours(d.deployed_at, after.deployed_at)} h" if after else "nothing yet",
                         "incidents": [f"{i.key} ({i.severity})" for i in inc]})
    failures.reverse()
    clusters = [{"cluster": k, "count": v["count"], "environments": sorted(v["environments"], key=lambda e: pos.get(e, 99)), "examples": v["examples"]}
                for k, v in sorted(cluster_rows.items(), key=lambda kv: -kv[1]["count"])]

    # -------- rollbacks
    rollbacks, rb_hours = [], []
    for d in deps:
        if d.rollback_of:
            bad = by_id.get(d.rollback_of)
            h = _hours(bad.deployed_at, d.deployed_at) if bad else None
            if h is not None:
                rb_hours.append(h)
            rollbacks.append({"at": oc.iso(d.deployed_at), "environment": d.environment, "service": _service(d.service) or "–",
                              "from_version": bad.version if bad else "–", "to_version": d.version, "bad_at": oc.iso(bad.deployed_at) if bad else None,
                              "hours": h, "reason": (bad.failure_reason or "") if bad else "", "by": d.created_by})
    recorded_bad = {d.rollback_of for d in all_deps if d.rollback_of}
    for d in deps:
        if d.status == "rolled_back" and d.id not in recorded_bad:
            rollbacks.append({"at": None, "environment": d.environment, "service": _service(d.service) or "–", "from_version": d.version,
                              "to_version": "not recorded", "bad_at": oc.iso(d.deployed_at), "hours": None, "reason": d.failure_reason or "",
                              "by": d.created_by})
    rollbacks.sort(key=lambda r: r["at"] or r["bad_at"] or "", reverse=True)
    env_counts: dict[str, Counter] = defaultdict(Counter)
    for d in deps:
        env_counts[d.environment]["all"] += 1
        env_counts[d.environment]["rolled_back"] += d.status == "rolled_back"
    rb_rate = [{"environment": e, "deployments": c["all"], "rolled_back": c["rolled_back"], "rate": I.ratio(c["rolled_back"], c["all"])}
               for e, c in sorted(env_counts.items(), key=lambda kv: pos.get(kv[0], 99))]
    rb_total = sum(c["rolled_back"] for c in env_counts.values())

    # -------- approvals
    a_rows, decide_h = [], []
    a_counts: Counter = Counter()
    for a in reversed(approvals):
        st, why = effective_status(db, a, now)
        a_counts[st] += 1
        h = _hours(a.requested_at, a.decided_at) if a.decided_at else None
        if h is not None:
            decide_h.append(h)
        dec = decisions.get(a.decision_id or "")
        fails = [x["title"] for x in (a.checks or {}).get("checks", []) if x.get("state") == "failed"]
        a_rows.append({"id": a.id, "requested_at": oc.iso(a.requested_at), "environment": a.environment, "service": a.service or "–", "version": a.version,
                       "status": st, "requested_by": a.requested_by, "decided_by": a.decided_by or "", "hours": h, "valid_until": oc.iso(a.valid_until),
                       "decision": f"#{dec.number}" if dec else "", "failing": fails, "why": why})
    med_decide = I.median(decide_h)
    pending = a_counts["requested"]

    # -------- when
    wd = Counter((oc.aware(d.deployed_at).strftime("%A"), d.status) for d in deps)
    days_order = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
    when_rows = []
    for day in days_order:
        n = sum(v for (dd, _), v in wd.items() if dd == day)
        if n:
            bad = wd[(day, "failed")] + wd[(day, "rolled_back")]
            when_rows.append({"day": day, "count": n, "failed": bad, "rate": I.ratio(n - bad, n)})

    # -------- tiles, findings, proposals
    tiles = [
        I.Tile(key="deployments", label="Deployments", value=len(deps), hint=f"last {p.days} days", formula="deployments recorded in the window"),
        I.Tile(key="success_rate", label="Success rate", value=rate, format="pct",
               tone="" if rate is None else "good" if rate >= 0.95 else "warn" if rate >= 0.8 else "bad",
               formula="succeeded ÷ (succeeded + failed + rolled back)", inputs=dict(counts)),
        I.Tile(key="failed", label="Failed", value=counts["failed"], tone="bad" if counts["failed"] else "good", formula="deployments with status failed"),
        I.Tile(key="rollbacks", label="Rolled back", value=rb_total, tone="warn" if rb_total else "good",
               hint=f"rate {I.pct(I.ratio(rb_total, len(deps)))}", formula="deployments marked rolled back; rate = rolled back ÷ deployments"),
        I.Tile(key="median_minutes", label="Median duration", value=med, format="minutes", formula="median of duration_s ÷ 60 of deployments that have one"),
        I.Tile(key="unapproved", label="Without approval", value=len(unapproved), tone="bad" if unapproved else "good",
               formula="deployments (not rollbacks) to an environment of deployments.approval_required with no approval used by them"),
        I.Tile(key="pending_approvals", label="Approvals waiting", value=pending, tone="warn" if pending else "", formula="approvals requested and not decided"),
        I.Tile(key="median_decide_hours", label="Time to decide", value=med_decide, format="hours", formula="median of decided at − requested at of approvals"),
    ]
    findings: list[I.Note] = []
    for d in unapproved[:10]:
        findings.append(I.Note(statement=f"{d.version or 'A version'}{' of ' + d.service if d.service else ''} was deployed to {d.environment} on "
                                         f"{oc.aware(d.deployed_at):%Y-%m-%d %H:%M} without an approval ({d.environment} needs one).",
                               severity="problem", ref=f"deployment:{d.id}", ref_text=d.build_ref or d.version))
    if len(unapproved) > 10:
        findings.append(I.Note(statement=f"… and {len(unapproved) - 10} more deployment(s) without approval.", severity="problem"))
    for r in by_rows:
        if r["count"] >= 3 and r["rate"] is not None and r["rate"] < 0.8:
            findings.append(I.Note(statement=f"{r['service'] if r['service'] != '–' else 'The application'} in {r['environment']}: only "
                                             f"{I.pct(r['rate'])} of {r['count']} deployments succeeded.", severity="warning"))
    for c in clusters:
        if c["count"] >= 2 and c["cluster"] not in ("other", "no reason recorded"):
            findings.append(I.Note(statement=f"{c['count']} deployments failed for the same kind of reason: {c['cluster']} "
                                             f"({', '.join(c['environments'])}).", severity="warning"))
    for d, inc in with_incident[:5]:
        findings.append(I.Note(statement=f"{', '.join(i.key for i in inc)} started within 24 h of the {d.status.replace('_', ' ')} deployment of "
                                         f"{d.version} to {d.environment}.", severity="warning", ref=f"incident:{inc[0].id}", ref_text=inc[0].title))
    if pending:
        findings.append(I.Note(statement=f"{pending} deployment approval(s) wait for a decision in Decisions.", severity="info"))
    if a_counts["expired"]:
        findings.append(I.Note(statement=f"{a_counts['expired']} approval(s) expired unused.", severity="info"))

    proposals: list[Proposal] = []
    if unapproved:
        proposals.append(Proposal(action="advice", title=f"Gate deployments to {', '.join(sorted({d.environment for d in unapproved}))} on an approval",
                                  summary=f"{len(unapproved)} deployment(s) went to an environment that needs an approval without one. Make the pipeline "
                                          "ask GET …/deployments/approval before it deploys and record the deployment with the approval_id it gets.",
                                  payload={"deployments": [d.id for d in unapproved[:50]]},
                                  evidence=[Evidence(ref=f"deployment:{d.id}", text=f"{d.version} → {d.environment}") for d in unapproved[:10]], risk="high"))
    top = next((c for c in clusters if c["count"] >= 2 and c["cluster"] not in ("other", "no reason recorded")), None)
    if top:
        proposals.append(Proposal(action="advice", title=f"Fix the recurring cause of failed deployments: {top['cluster']}",
                                  summary=f"{top['count']} failed deployments share it. Examples: " + "; ".join(top["examples"]), payload={"cluster": top["cluster"]},
                                  evidence=[Evidence(ref=f"deployment:{f['id']}", text=f["reason"][:120]) for f in failures if f["cluster"] == top["cluster"]][:10],
                                  risk="medium"))
    notes = ["The platform records deployments and approvals; it never deploys or rolls back. A pipeline asks GET …/deployments/approval "
             "whether it may deploy."]
    if deps and not any(d.duration_s is not None for d in deps):
        notes.append("No deployment has a duration, so the median duration is not known.")
    if deps and not any(d.service for d in deps):
        notes.append("No deployment names a service, so figures are per environment for the whole application.")
    if any(d.status in ("failed", "rolled_back") and not d.failure_reason for d in deps):
        notes.append("Some failed deployments have no failure reason; they are in the cluster \"no reason recorded\".")

    summary = (f"{len(deps)} deployment(s) in the last {p.days} days" + (f", {I.pct(rate)} succeeded" if rate is not None else "") +
               f"; {counts['failed']} failed, {rb_total} rolled back. {len(unapproved)} without a required approval; {pending} approval(s) waiting.")
    sections = [
        I.Section(key="by_environment", title="By environment and service",
                  description="Success rate = succeeded ÷ (succeeded + failed + rolled back); the last version is that of the latest successful deployment.",
                  ask=r"success|failure rate|by (environment|service)|per (environment|service)|median|duration",
                  columns=[C(key="environment", label="Environment"), C(key="service", label="Service"), C(key="count", label="Deployments", format="num"),
                           C(key="succeeded", label="Succeeded", format="num"), C(key="failed", label="Failed", format="num"),
                           C(key="rolled_back", label="Rolled back", format="num"), C(key="rate", label="Success rate", format="pct"),
                           C(key="median_minutes", label="Median duration", format="minutes"), C(key="last_version", label="Last version"),
                           C(key="last_at", label="Last deployment", format="datetime")], rows=by_rows),
        I.Section(key="failures", title="Failed deployment analysis",
                  description="Each failed or rolled-back deployment: its reason, the build, commit, pull requests and stories it carried, what "
                              "succeeded before and after it, and incidents in the 24 hours after it.",
                  ask=r"fail|why|reason|broke", rows=failures, empty="No failed deployment in the window.",
                  columns=[C(key="at", label="When", format="datetime"), C(key="environment", label="Environment"), C(key="service", label="Service"),
                           C(key="version", label="Version"), C(key="status", label="Status", format="status"), C(key="reason", label="Reason"),
                           C(key="cluster", label="Kind"), C(key="build", label="Build"), C(key="commit", label="Commit"), C(key="prs", label="Pull requests", format="list"),
                           C(key="stories", label="Stories", format="list"), C(key="before", label="Good before"), C(key="after", label="Next success"),
                           C(key="incidents", label="Incidents within 24 h", format="list")]),
        I.Section(key="clusters", title="Failure reasons", description="Failure reasons grouped by the words in them.", ask=r"reasons?|cluster|kinds? of fail",
                  rows=clusters, empty="No failed deployment in the window.",
                  columns=[C(key="cluster", label="Kind"), C(key="count", label="Failures", format="num"), C(key="environments", label="Environments", format="list"),
                           C(key="examples", label="Examples", format="list")]),
        I.Section(key="rollbacks", title="Rollbacks", description="From the bad version to the version rolled back to, and the hours between them.",
                  ask=r"roll ?backs?|revert", rows=rollbacks, empty="No rollback in the window.",
                  columns=[C(key="at", label="Rolled back", format="datetime"), C(key="environment", label="Environment"), C(key="service", label="Service"),
                           C(key="from_version", label="From"), C(key="to_version", label="To"), C(key="hours", label="Time to roll back", format="hours"),
                           C(key="reason", label="Reason"), C(key="by", label="Recorded by")]),
        I.Section(key="rollback_rate", title="Rollback rate per environment", description="Deployments marked rolled back ÷ deployments recorded.",
                  ask=r"roll ?back rate", rows=rb_rate,
                  columns=[C(key="environment", label="Environment"), C(key="deployments", label="Deployments", format="num"),
                           C(key="rolled_back", label="Rolled back", format="num"), C(key="rate", label="Rollback rate", format="pct")]),
        I.Section(key="approvals", title="Deployment approvals", description="Requested, approved, rejected, used or expired; each decided in Decisions.",
                  ask=r"approv", rows=a_rows, empty="No deployment approval was asked for in the window.",
                  columns=[C(key="requested_at", label="Requested", format="datetime"), C(key="environment", label="Environment"), C(key="service", label="Service"),
                           C(key="version", label="Version"), C(key="status", label="Status", format="status"), C(key="requested_by", label="Asked by"),
                           C(key="decided_by", label="Decided by"), C(key="hours", label="Time to decide", format="hours"),
                           C(key="valid_until", label="Valid until", format="datetime"), C(key="failing", label="Failing checks", format="list"),
                           C(key="decision", label="Decision")]),
        I.Section(key="unapproved", title="Deployments without approval",
                  description="Deployments (not rollbacks) to an environment of deployments.approval_required that no approval was used for.",
                  ask=r"without (an )?approv|unapproved", empty="Every deployment that needed an approval had one.",
                  rows=[h for h in history if h["id"] in {d.id for d in unapproved}],
                  columns=[C(key="at", label="When", format="datetime"), C(key="environment", label="Environment"), C(key="service", label="Service"),
                           C(key="version", label="Version"), C(key="status", label="Status", format="status"), C(key="by", label="Recorded by"),
                           C(key="source", label="Source")]),
        I.Section(key="history", title="Deployment history", description="Newest first, with the approval, build, commit and artifact.",
                  ask=r"history|recent|last deploy|who deployed|artifact|commit", rows=history,
                  columns=[C(key="at", label="When", format="datetime"), C(key="environment", label="Environment"), C(key="service", label="Service"),
                           C(key="version", label="Version"), C(key="status", label="Status", format="status"), C(key="approval", label="Approval"),
                           C(key="build", label="Build"), C(key="commit", label="Commit"), C(key="artifact", label="Artifact"),
                           C(key="duration", label="Duration", format="minutes"), C(key="rollback_of", label="Rolled back"), C(key="by", label="By")]),
        I.Section(key="when", title="By weekday", description="Deployments and their outcome by the weekday they happened on (UTC).",
                  ask=r"weekday|friday|monday|which day", rows=when_rows,
                  columns=[C(key="day", label="Day"), C(key="count", label="Deployments", format="num"), C(key="failed", label="Failed or rolled back", format="num"),
                           C(key="rate", label="Success rate", format="pct")]),
    ]
    return I.Report(summary=summary, scope=scope, tiles=tiles, sections=sections, findings=findings, notes=notes, records=len(deps) + len(approvals),
                    options=options, proposals=proposals)


INSIGHT = I.register(I.Insight(
    key="deployment_intelligence", title="Deployment intelligence", module=MODULE, tab="devops", group="deploy", order=30, Params=Params, compute=compute,
    description="Deployments per environment and service: success rate, failed deployment analysis, rollbacks and deployment approvals",
    how=["Reads the deployments of the window (from the CI/CD connectors, pipelines that report back, people and uploads), by environment and service.",
         "Success rate = succeeded ÷ (succeeded + failed + rolled back); median duration; the last version that succeeded.",
         "For each failed or rolled-back deployment: the reason and its kind (timeout, health check, image, migration, configuration, permission, "
         "resources, tests), the commit and the pull requests merged since the previous success (with their stories), what succeeded before and "
         "after it, and incidents in the 24 hours after it.",
         "Rollbacks: from which version to which, the hours from the bad deployment to the rollback, and the rollback rate per environment.",
         "Approvals: requested, approved, rejected, used, expired, the median time to decide; deployments to an environment of "
         "deployments.approval_required without an approval are a problem.",
         "The platform never deploys or rolls back: approvals are decided by people in Decisions, and a pipeline asks whether it may deploy."],
    runs=["By hand on DevOps and release → Deployment intelligence", "From the assistant (“which deployments failed?”)",
          "As an agent in workflows or on a schedule", "Through MCP as delivery_deployment_intelligence"],
    proposes="Advice: gate deployments on an approval where one is required; fix the recurring cause of failed deployments. "
             "Approvals themselves are asked for by people (deployment.approve).",
    phrases=(r"\bdeploy\w* (success|failure) rates?\b", r"\b(success|failure) rates? of (the |our )?deploy\w*\b",
             r"\bfailed deploy\w*\b", r"\bwhy did (the |our |a |this |that |last )*deploy\w* fail\b",
             r"\bdeploy\w* (failure|failures) (reasons?|analysis)\b", r"\broll ?backs?( this| last| in the last| per| by)? ?(\d+ )?(days?|weeks?|months?|environment)\b",
             r"\bhow many roll ?backs?\b", r"\broll ?back (rate|tracking|history)\b", r"\bdeploy\w* approvals?\b",
             r"\b(who|which \w+) approved (the |this |that |our )?(last |latest )?deploy\w*\b", r"\bdeploy\w* without (an |any )?approvals?\b",
             r"\bunapproved deploy\w*\b", r"\bdeployment intelligence\b", r"\bdeploy\w* (durations?|time taken)\b"),
    examples=("What is the deployment success rate by environment?", "Which deployments failed this month and why?", "How many rollbacks this month?",
              "Which deployment approvals are waiting?", "Were there deployments without approval?", "Who approved the last production deployment?"),
    suggestions=("What is the deployment success rate by environment?", "Were there deployments without approval?"),
    weight=1.35))


# ============================================================================ demonstration data

DEMO_SERVICES = ("auth-service", "payment-service", "catalogue-service")


def demo(db: Session, tenant_id: str, project_id: str, actor: str = "demo") -> dict:
    """Deployments of three services across the environments over three weeks, with durations, commits and artifacts; one failed
    deployment with its reason, one rollback, an approval approved and used, and one waiting. Does nothing when the project has deployment
    approvals already (they are only made here and by people). Flushes; the caller commits."""
    if db.scalar(select(DiDeploymentApproval.id).where(DiDeploymentApproval.project_id == project_id).limit(1)):
        return {"added": False, "deployments": 0, "approvals": 0}
    names = [e.name for e in oc.environments(db, tenant_id, project_id)] or ["dev", "qa", "uat", "staging", "production"]
    prod = next((e.name for e in oc.environments(db, tenant_id, project_id) if e.kind == "production"), names[-1])
    now = I.now().replace(minute=0, second=0, microsecond=0)
    n = 0

    def dep(env: str, svc: str, version: str, at: datetime, status: str = "succeeded", reason: str = "", **more) -> DiDeployment:
        nonlocal n
        n += 1
        d = DiDeployment(tenant_id=tenant_id, project_id=project_id, environment=env, service=svc, version=version, status=status, deployed_at=at,
                         build_ref=f"deploy #{700 + n}", source="demo", created_by="ci-bot", commit_sha=hashlib.sha1(f"{svc}:{version}".encode()).hexdigest()[:12],
                         artifact=f"registry.example.invalid/{svc}:{version}", duration_s=240 + 37 * (n % 7), failure_reason=reason or None,
                         url=f"https://ci.example.invalid/deploy/{700 + n}", **more)
        db.add(d)
        return d

    for si, svc in enumerate(DEMO_SERVICES):
        for vi, minor in enumerate((3, 4)):
            version = f"2.{minor}.{si}"
            start = now - timedelta(days=20 - 9 * vi - si)
            for ei, env in enumerate(names):
                if env == prod:
                    continue
                dep(env, svc, version, start + timedelta(hours=6 * ei))
    db.flush()
    # production: 2.3.x of each service, approved and used; payment 2.4.1 failed and was rolled back
    for si, svc in enumerate(DEMO_SERVICES):
        at = now - timedelta(days=12 - si)
        d = dep(prod, svc, f"2.3.{si}", at)
        db.flush()
        a = DiDeploymentApproval(tenant_id=tenant_id, project_id=project_id, environment=prod, service=svc, version=f"2.3.{si}", status="used",
                                 checks={"checks": []}, requested_by=actor, requested_at=at - timedelta(hours=5), decided_by="release.manager",
                                 decided_at=at - timedelta(hours=2), valid_until=at + timedelta(hours=22), deployment_id=d.id, note="Demonstration approval.")
        db.add(a)
        db.flush()
        d.approval_id = a.id
    bad = dep(prod, "payment-service", "2.4.1", now - timedelta(days=2), status="failed",
              reason="Readiness probe failed: payment-service did not become healthy within 300 s (database migration still running)")
    db.flush()
    used = DiDeploymentApproval(tenant_id=tenant_id, project_id=project_id, environment=prod, service="payment-service", version="2.4.1", status="used",
                                checks={"checks": []}, requested_by=actor, requested_at=bad.deployed_at - timedelta(hours=6),
                                decided_by="release.manager", decided_at=bad.deployed_at - timedelta(hours=1),
                                valid_until=bad.deployed_at + timedelta(hours=23), deployment_id=bad.id, note="Demonstration approval.")
    db.add(used)
    db.flush()
    bad.approval_id = used.id
    dep(prod, "payment-service", "2.3.1", now - timedelta(days=2) + timedelta(minutes=50), rollback_of=bad.id)
    bad.status = "rolled_back"
    dep(names[0], "auth-service", "2.5.0", now - timedelta(days=1), status="failed", reason="Image pull failed: manifest unknown for auth-service:2.5.0")
    db.flush()
    # one approval waiting: catalogue-service 2.4.2 to production, filed in Decisions like a person would
    out = {"added": True, "deployments": n, "approvals": len(DEMO_SERVICES) + 1}
    try:
        request_approval(db, tenant_id, project_id, actor, ApprovalIn(environment=prod, service="catalogue-service", version="2.4.2",
                                                                      note="Demonstration: catalogue search improvements."))
        out["approvals"] += 1
    except HTTPException:
        pass
    db.flush()
    return out
