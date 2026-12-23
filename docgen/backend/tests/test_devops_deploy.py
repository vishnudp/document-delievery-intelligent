"""Deployment intelligence (app/delivery/intel/devops_deploy.py): richer deployments, recorded rollbacks, deployment approvals decided in the
Decision register and asked for by a pipeline, the insight with its findings, permissions, the module switch, the demo and the assistant.
Nothing here is deployed or rolled back: the platform only records."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from app.delivery.models import DiCodeChange, DiDecision, DiDeployment, DiDeploymentApproval, DiIncident, DiTestJob, DiTestSuite
from app.models import AuditEvent, Workspace
from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_phases import DM, ph  # noqa: F401  (ph is a fixture)
from tests.test_intel_operations import add, ins, routes_to, section, tiles

NOW = datetime.now(timezone.utc).replace(microsecond=0)
REVIEWER = "client.owner"           # product_reviewer: may see, may not record


@pytest.fixture
def dp(ph, monkeypatch):  # noqa: F811
    d = ph
    for m in ("deployments", "environments"):
        r = d.client.put(f"{d.base}/config/module.{m}.enabled", json={"value": True})
        assert r.status_code == 200, (m, r.text)
    with d.c.session_factory() as db:
        d.tenant = db.get(Workspace, d.ws).tenant_id

    def no_network(*a, **k):        # the platform calls no CD system: any real HTTP call fails the test
        raise AssertionError("an outside system was called")
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", no_network)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", no_network)
    return d


def get(d, path, user="local-user", code=200, **params):
    r = d.client.get(f"{d.base}{path}", params=params, headers={"X-User": user})
    assert r.status_code == code, (path, r.status_code, r.text)
    return r.json()


def rec(d, user=DEV, status=201, **body):
    return post(d, "/deployments/record", body, user=user, status=status).json()


def decide(d, dec_id, verdict, user, status=200, reason=""):
    r = d.client.post(f"{d.base}/decisions/{dec_id}/decide", json={"verdict": verdict, "reason": reason}, headers={"X-User": user})
    assert r.status_code == status, r.text
    return r.json()


def ask(d, user=PM, status=201, **body):
    return post(d, "/deployments/approvals", {"environment": "production", "service": "pay", "version": "1.2.0", **body}, user=user, status=status).json()


# ------------------------------------------------------------------ recording

def test_record_with_new_fields_upload_and_validation(dp):
    d = dp
    at = (NOW - timedelta(hours=3)).isoformat()
    x = rec(d, environment="qa", version="1.2.0", service="pay", commit_sha="ABCDEF1234", artifact="reg/pay:1.2.0", duration_s=310,
            url="https://ci.example.invalid/7", build_ref="deploy #7", release_id=d.rel, deployed_at=at)
    assert (x["service"], x["commit_sha"], x["artifact"], x["duration_s"], x["url"], x["release_id"]) == ("pay", "abcdef1234", "reg/pay:1.2.0", 310, "https://ci.example.invalid/7", d.rel)
    assert x["at"].startswith(at[:16]) and x["approval_used"] is False
    rec(d, environment="moon", status=422)
    rec(d, environment="qa", url="ftp://x", status=422)
    rec(d, environment="qa", commit_sha="not-hex", status=422)
    rec(d, environment="qa", rollback_of="nope", status=422)
    rec(d, environment="qa", deployed_at=(NOW + timedelta(days=1)).isoformat(), status=422)
    with d.c.session_factory() as db:
        assert db.scalar(select(AuditEvent.id).where(AuditEvent.action == "di.deployment", AuditEvent.workspace_id == d.ws))
    rows = [{"env": "dev", "app": "pay", "tag": "1.3.0", "state": "success", "at": (NOW - timedelta(hours=2)).isoformat(), "sha": "beef1234"},
            {"env": "dev", "app": "pay", "tag": "1.3.0", "state": "success", "at": (NOW - timedelta(hours=2)).isoformat()},     # same again
            {"env": "mars", "version": "1"}, {"environment": "dev", "version": "1.3.1"}]
    prev = post(d, "/deployments/upload", {"deployments": rows}, user=DEV, status=200).json()
    assert prev["counts"] == {"new": 1, "unchanged": 1, "error": 2} and not prev["applied"]
    assert "deployed_at" in prev["rows"][3]["problem"]
    with d.c.session_factory() as db:
        assert db.scalar(select(DiDeployment.id).where(DiDeployment.environment == "dev")) is None      # a preview records nothing
    done = post(d, "/deployments/upload", {"deployments": rows, "apply": True}, user=DEV, status=200).json()
    assert done["counts"]["new"] == 1
    again = post(d, "/deployments/upload", {"deployments": rows[:1], "apply": True}, user=DEV, status=200).json()
    assert again["counts"] == {"new": 0, "unchanged": 1, "error": 0}
    with d.c.session_factory() as db:
        up = db.scalars(select(DiDeployment).where(DiDeployment.environment == "dev")).all()
        assert [(u.service, u.version, u.status, u.source, u.commit_sha) for u in up] == [("pay", "1.3.0", "succeeded", "upload", "beef1234")]


def test_rollback_is_recorded_not_performed(dp):
    d = dp
    good, bad = add(d, DiDeployment(environment="production", service="pay", version="1.1.0", deployed_at=NOW - timedelta(days=2), created_by="ci"),
                    DiDeployment(environment="production", service="pay", version="1.2.0", status="failed", deployed_at=NOW - timedelta(hours=2),
                                 created_by="ci", failure_reason="Readiness probe failed after 300 s"))
    post(d, f"/deployments/{bad}/rollback", {"reason": "abc"}, user=REVIEWER, status=403)
    out = post(d, f"/deployments/{bad}/rollback", {"reason": "Payments failing"}, user=DEV, status=201).json()
    assert (out["rollback"]["version"], out["rollback"]["status"], out["rollback"]["rollback_of"], out["rollback"]["source"]) == ("1.1.0", "succeeded", bad, "rollback")
    assert out["rolled_back"]["status"] == "rolled_back" and out["rolled_back"]["failure_reason"] == "Readiness probe failed after 300 s"
    post(d, f"/deployments/{bad}/rollback", {"reason": "again"}, user=DEV, status=409)
    recent = get(d, "/deployments/recent", environment="production")["deployments"]
    assert [x["version"] for x in recent] == ["1.1.0", "1.2.0", "1.1.0"] and recent[0]["rollback_of"] == bad
    post(d, f"/deployments/{good}/rollback", {"reason": "nothing before it"}, user=DEV, status=422)
    post(d, f"/deployments/{good}/rollback", {"reason": "same", "to_version": "1.1.0"}, user=DEV, status=422)
    with d.c.session_factory() as db:
        ev = db.scalars(select(AuditEvent).where(AuditEvent.action == "di.deployment.rollback")).one()
        assert (ev.detail["from_version"], ev.detail["to_version"]) == ("1.2.0", "1.1.0")
    rep = ins(d, "deployment_intelligence")
    rb = section(rep, "rollbacks")
    assert [(r["from_version"], r["to_version"]) for r in rb] == [("1.2.0", "1.1.0")] and 1.9 <= rb[0]["hours"] <= 2.1
    assert {r["environment"]: r["rate"] for r in section(rep, "rollback_rate")}["production"] == round(1 / 3, 3)


# ------------------------------------------------------------------ approvals

def test_approval_checks_decision_pipeline_and_use(dp):
    d = dp
    add(d, DiDeployment(environment="staging", service="pay", version="1.2.0", deployed_at=NOW - timedelta(hours=5), created_by="ci"),
        DiIncident(key="INC-9", title="Checkout down", severity="sev1", status="open", environment="production", service="pay"),
        DiIncident(key="INC-8", title="Slow page", severity="sev3", status="open", environment="production"))
    sid = add(d, DiTestSuite(name="Payments e2e", tool="github_actions", target="o/r:e2e.yml", environment="staging"))[0]
    add(d, DiTestJob(suite_id=sid, status="failed", environment="staging", version="1.2.0", requested_at=NOW - timedelta(hours=4)))

    # a pipeline asks first: production needs an approval and there is none; QA needs none
    assert get(d, "/deployments/approval", user=DEV, environment="production", service="pay", version="1.2.0")["allowed"] is False
    qa = get(d, "/deployments/approval", user=DEV, environment="qa", service="pay", version="1.2.0")
    assert qa["allowed"] is True and qa["needs_approval"] is False
    get(d, "/deployments/approval", user=REVIEWER, code=403, environment="production", version="1.2.0")

    a = ask(d, note="Hotfix for checkout", release_id=d.rel)
    checks = {c["key"]: c for c in a["checks"]}
    assert checks["approval"]["value"] is True and checks["previous"]["state"] == "passed"
    assert checks["incidents"]["state"] == "failed" and checks["incidents"]["value"] == 1 and "INC-9" in checks["incidents"]["how"]
    assert checks["tests"]["state"] == "failed" and "Payments e2e" in checks["tests"]["how"]
    assert checks["release_gates"]["state"] in ("passed", "failed") and a["status"] == "requested" and a["decision_number"]
    ask(d, status=409)                                                         # one open request per version
    dec = get(d, f"/decisions/{a['decision_id']}")
    assert (dec["action"], dec["status"], dec["mode"], dec["risk"]) == ("deployment.approve", "proposed", "approval", "critical")
    assert "fail" in dec["summary"] and len(dec["evidence"]) == len(a["checks"])

    decide(d, a["decision_id"], "approve", DEV, status=403)                    # needs Approve releases to production
    assert get(d, "/deployments/approval", user=DEV, environment="production", service="pay", version="1.2.0")["allowed"] is False
    out = decide(d, a["decision_id"], "approve", DM)
    assert out["status"] == "executed" and out["result"]["version"] == "1.2.0"
    ok = get(d, "/deployments/approval", user=DEV, environment="production", service="pay", version="1.2.0")
    assert ok["allowed"] is True and ok["approval_id"] == a["id"]

    rec(d, environment="production", service="pay", version="1.3.0", approval_id=a["id"], status=422)     # another version
    x = rec(d, environment="production", service="pay", version="1.2.0", approval_id=a["id"])
    assert x["approval_used"] is True and x["approval_id"] == a["id"]
    lst = get(d, "/deployments/approvals")["approvals"]
    assert lst[0]["status"] == "used" and lst[0]["deployment_id"] == x["id"] and lst[0]["decided_by"] == DM
    assert get(d, "/deployments/approval", user=DEV, environment="production", service="pay", version="1.2.0")["allowed"] is False   # used once

    rep = ins(d, "deployment_intelligence")
    assert tiles(rep)["unapproved"] == 0
    ap = section(rep, "approvals")[0]
    assert ap["status"] == "used" and ap["decided_by"] == DM and len(ap["failing"]) >= 2
    with d.c.session_factory() as db:
        assert db.scalar(select(AuditEvent.id).where(AuditEvent.action == "di.deployment.approved"))


def test_own_request_rejected_stale_and_expired_approvals(dp):
    d = dp
    a = ask(d, user=DM)
    lst = get(d, "/deployments/approvals")
    assert lst["approval_required"] == ["production"] and "production" in lst["environments"] and lst["approval_hours"] == 24
    decide(d, a["decision_id"], "approve", DM, status=403)                     # not one's own request
    decide(d, a["decision_id"], "reject", "local-user", reason="Not this week")
    lst = {x["id"]: x for x in get(d, "/deployments/approvals")["approvals"]}
    assert lst[a["id"]]["status"] == "rejected" and "Not this week" in lst[a["id"]]["status_reason"]
    assert get(d, "/deployments/approval", user=DEV, environment="production", service="pay", version="1.2.0")["allowed"] is False

    # stale: an incident opens after the request, so the checks changed → the decision fails and the approval is rejected
    b = ask(d, version="1.2.1")
    add(d, DiIncident(key="INC-1", title="Down", severity="sev2", status="open", environment="production"))
    out = decide(d, b["decision_id"], "approve", DM)
    assert out["status"] == "failed" and out["result"]["stale"] is True
    lst = {x["id"]: x for x in get(d, "/deployments/approvals", status="rejected")["approvals"]}
    assert b["id"] in lst and "could not be carried out" in lst[b["id"]]["status_reason"]

    # expired: approved, then past valid_until
    c = ask(d, version="1.2.2")
    decide(d, c["decision_id"], "approve", DM)
    with d.c.session_factory() as db:
        row = db.get(DiDeploymentApproval, c["id"])
        assert row.status == "approved" and abs((row.valid_until - row.decided_at).total_seconds() - 24 * 3600) < 5
        row.valid_until = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    got = get(d, "/deployments/approval", user=DEV, environment="production", service="pay", version="1.2.2")
    assert got["allowed"] is False and "expired" in got["reason"]
    x = rec(d, environment="production", service="pay", version="1.2.2", approval_id=c["id"])
    assert x["approval_used"] is False and "expired" in x["approval_note"]
    assert get(d, "/deployments/approvals", status="expired")["approvals"][0]["id"] == c["id"]
    rep = ins(d, "deployment_intelligence")
    assert tiles(rep)["unapproved"] == 1                                       # an expired approval does not count


def test_approval_settings_and_previous_environment(dp):
    d = dp
    r = d.client.put(f"{d.base}/config/deployments.approval_required", json={"value": ["production", "uat"]})
    assert r.status_code == 200, r.text
    assert get(d, "/deployments/approval", user=DEV, environment="uat", version="3.0")["allowed"] is False
    chk = get(d, "/deployments/approvals/checks", environment="uat", version="3.0")
    prev = next(c for c in chk["checks"] if c["key"] == "previous")
    assert prev["state"] == "failed" and "qa" in prev["title"] and chk["all_passed"] is False
    d.client.put(f"{d.base}/config/deployments.require_previous", json={"value": False})
    prev = next(c for c in get(d, "/deployments/approvals/checks", environment="uat", version="3.0")["checks"] if c["key"] == "previous")
    assert prev["state"] == "info"
    first = next(c for c in get(d, "/deployments/approvals/checks", environment="dev", version="3.0")["checks"] if c["key"] == "previous")
    assert "first environment" in first["how"]
    d.client.put(f"{d.base}/config/deployments.approval_hours", json={"value": 2})
    a = ask(d, environment="uat", service="", version="3.0")
    decide(d, a["decision_id"], "approve", DM)
    with d.c.session_factory() as db:
        row = db.get(DiDeploymentApproval, a["id"])
        assert abs((row.valid_until - row.decided_at).total_seconds() - 7200) < 5


# ------------------------------------------------------------------ the insight

def test_insight_figures_failures_and_unapproved_production(dp):
    d = dp
    good = NOW - timedelta(days=3)
    add(d, DiDeployment(environment="staging", service="pay", version="1.0", deployed_at=good - timedelta(days=1), created_by="ci", duration_s=120),
        DiDeployment(environment="production", service="pay", version="1.0", deployed_at=good, created_by="ci", duration_s=300, rollback_of=None),
        DiDeployment(environment="production", service="pay", version="1.1", status="failed", deployed_at=NOW - timedelta(days=1), created_by="ci",
                     duration_s=600, commit_sha="cafe123456", failure_reason="Timed out waiting for rollout"),
        DiDeployment(environment="qa", service="auth", version="2.0", status="failed", deployed_at=NOW - timedelta(hours=30), created_by="ci",
                     failure_reason="deadline exceeded: timeout"),
        DiCodeChange(kind="pull_request", ref="41", title="DDMD-7 card retry", status="merged", merged_at=NOW - timedelta(days=2), item_keys=["DDMD-7"],
                     services=["pay"]),
        DiCodeChange(kind="pull_request", ref="40", title="DDMD-6 other", status="merged", merged_at=NOW - timedelta(days=2), services=["auth"]),
        DiCodeChange(kind="commit", ref="cafe123456ffff", title="Merge 41"),
        DiIncident(key="INC-4", title="Card errors", severity="sev2", status="resolved", environment="production", service="pay",
                   started_at=NOW - timedelta(hours=20)))
    rep = ins(d, "deployment_intelligence")
    t = tiles(rep)
    assert t["deployments"] == 4 and t["success_rate"] == 0.5 and t["failed"] == 2 and t["median_minutes"] == 5.0
    assert t["unapproved"] == 2                                                # both production deployments had no approval
    assert any(f["severity"] == "problem" and "without an approval" in f["statement"] for f in rep["findings"])
    assert any("timeout" in f["statement"] for f in rep["findings"])           # recurring kind of failure
    by = {(r["environment"], r["service"]): r for r in section(rep, "by_environment")}
    assert by[("production", "pay")]["rate"] == 0.5 and by[("production", "pay")]["last_version"] == "1.0"
    fail = next(r for r in section(rep, "failures") if r["environment"] == "production")
    assert fail["cluster"] == "timeout" and fail["prs"] == ["PR 41"] and fail["stories"] == ["DDMD-7"] and fail["commit"] == "cafe123456"
    assert fail["before"].startswith("1.0") and fail["after"] == "nothing yet" and fail["incidents"] == ["INC-4 (sev2)"]
    assert section(rep, "clusters")[0] == {"cluster": "timeout", "count": 2, "environments": ["qa", "production"],
                                           "examples": ["deadline exceeded: timeout", "Timed out waiting for rollout"]}
    hist = section(rep, "history")
    assert hist[0]["version"] == "2.0" or hist[0]["version"] == "1.1"
    assert {h["approval"] for h in hist if h["environment"] == "production"} == {"none"}
    only = ins(d, "deployment_intelligence", environment="qa")
    assert tiles(only)["deployments"] == 1
    md = d.client.get(f"{d.base}/insights/deployment_intelligence/report")
    assert md.status_code == 200 and "Failed deployment analysis" in md.text
    out = post(d, "/agents/deployment_intelligence/runs", {"params": {"propose": True}}, user=DEV, status=201).json()["output"]
    assert {p["title"] for p in out["proposals"]} == {"Gate deployments to production on an approval", "Fix the recurring cause of failed deployments: timeout"}
    with d.c.session_factory() as db:
        assert db.scalar(select(DiDecision.id).where(DiDecision.project_id == d.ws, DiDecision.action == "advice"))


def test_permissions_and_module_off(ph):  # noqa: F811
    d = ph
    assert d.client.get(f"{d.base}/insights/deployment_intelligence").status_code == 409
    assert post(d, "/deployments/record", {"environment": "qa"}, user=DEV).status_code == 409
    assert post(d, "/deployments/approvals", {"environment": "production", "version": "1"}, user=PM).status_code == 409
    assert d.client.get(f"{d.base}/deployments/approval", params={"environment": "production", "version": "1"}, headers={"X-User": DEV}).status_code == 409
    d.client.put(f"{d.base}/config/module.deployments.enabled", json={"value": True})
    assert post(d, "/deployments/record", {"environment": "qa"}, user=REVIEWER).status_code == 403
    assert post(d, "/deployments/approvals", {"environment": "production", "version": "1"}, user=REVIEWER).status_code == 403
    assert post(d, "/deployments/upload", {"deployments": [{"environment": "qa"}]}, user=REVIEWER).status_code == 403
    assert d.client.get(f"{d.base}/deployments/approvals", headers={"X-User": REVIEWER}).status_code == 200


def test_demo_adds_records_once(dp):
    d = dp
    from app.delivery.intel import devops_deploy
    with d.c.session_factory() as db:
        got = devops_deploy.demo(db, d.tenant, d.ws)
        db.commit()
        assert got["added"] and got["approvals"] == 5 and got["deployments"] > 20
        assert devops_deploy.demo(db, d.tenant, d.ws)["added"] is False
    rep = ins(d, "deployment_intelligence")
    st = {a["status"] for a in section(rep, "approvals")}
    assert {"used", "requested"} <= st and tiles(rep)["pending_approvals"] == 1 and tiles(rep)["unapproved"] == 0
    assert section(rep, "rollbacks")[0]["from_version"] == "2.4.1" and section(rep, "failures")


@pytest.mark.parametrize("q,key", [
    ("What is the deployment success rate by environment?", "deployment_intelligence"),
    ("Which failed deployments did we have this month?", "deployment_intelligence"),
    ("Why did the deployment fail?", "deployment_intelligence"),
    ("How many rollbacks this month?", "deployment_intelligence"),
    ("Show the deployment approvals", "deployment_intelligence"),
    ("Who approved the last deployment?", "deployment_intelligence"),
    ("Were there deployments without approval?", "deployment_intelligence"),
    # existing questions keep their place
    ("What is our deployment frequency?", "cicd_intelligence"),
    ("What is our change failure rate?", "cicd_intelligence"),
    ("Show the DORA metrics", "cicd_intelligence"),
    ("What would we roll back to if the release fails?", "release_intelligence"),
    ("Show the deployment history of the release", "release_intelligence"),
    ("Is there version drift between environments?", "environment_management"),
    ("Which version is running in staging?", "environment_management"),
    ("Which deployment caused the outage?", "root_cause"),
])
def test_questions_reach_deployment_intelligence(q, key):
    assert routes_to(q) == f"insight.{key}"


@pytest.mark.parametrize("q,key", [
    ("Which decisions wait for approval?", "delivery.decisions"),
    ("How many deployments failed by environment?", "analytics.query"),
])
def test_other_capabilities_keep_their_questions(q, key):
    assert routes_to(q) == key
