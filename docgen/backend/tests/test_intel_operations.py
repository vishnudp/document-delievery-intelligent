"""The operations insights (app/delivery/intel/operations*.py): environment management, release intelligence, production monitoring and
root cause intelligence, each on a small data set with known figures, through the endpoint, the Markdown report, the agent and the
assistant; and the records they read: environments, incidents, service measures and the Sentry and ServiceNow connectors."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.delivery.models import DiCodeChange, DiDependency, DiDeployment, DiSecurityFinding, DiTestCase, DiTestRun, DiWorkItem
from app.models import AuditEvent, Workspace
from tests.test_delivery_foundation import DEV, LEAD, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_phases import DM, ph  # noqa: F401  (ph is a fixture)

NOW = datetime.now(timezone.utc).replace(microsecond=0)


@pytest.fixture
def op(ph):  # noqa: F811
    d = ph
    for m in ("environments", "release_insights", "monitoring", "root_cause"):
        r = d.client.put(f"{d.base}/config/module.{m}.enabled", json={"value": True})
        assert r.status_code == 200, (m, r.text)
    with d.c.session_factory() as db:
        d.tenant = db.get(Workspace, d.ws).tenant_id
    return d


def item(d, title, kind, **more):
    """A work item with any field, status included."""
    return post(d, "/items", {"title": title, "kind": kind, **more}, user=DEV, status=201).json()


def ins(d, key, status=200, **params):
    r = d.client.get(f"{d.base}/insights/{key}", params=params)
    assert r.status_code == status, r.text
    return r.json()


def tiles(rep) -> dict:
    return {t["key"]: t["value"] for t in rep["tiles"]}


def section(rep, key) -> list[dict]:
    return next(s["rows"] for s in rep["sections"] if s["key"] == key)


def put(d, path, body, user, status=200):
    r = d.client.put(f"{d.base}{path}", json=body, headers={"X-User": user})
    assert r.status_code == status, (path, r.status_code, r.text)
    return r.json()


def add(d, *rows):
    """Records written straight into the hub (times in the past cannot be given through the API for deployments and code changes)."""
    with d.c.session_factory() as db:
        for r in rows:
            r.tenant_id, r.project_id = d.tenant, d.ws
            db.add(r)
        db.commit()
        return [r.id for r in rows]


def dep(env, version, hours_ago, status="succeeded", release_id=None):
    return DiDeployment(environment=env, version=version, status=status, deployed_at=NOW - timedelta(hours=hours_ago), release_id=release_id, created_by="ci")


def routes_to(q: str) -> str:
    from app.assistant.capabilities import CAPABILITIES, load
    load()
    return max(CAPABILITIES.values(), key=lambda c: c.score(q.lower().replace("?", ""))).key


# ------------------------------------------------------------------ environment management

def test_environment_management_versions_drift_reservations_and_health(op, monkeypatch):
    d = op
    empty = ins(d, "environment_management")
    assert empty["records"] == 0 and tiles(empty)["environments"] == 5 and "No deployments" in " ".join(empty["notes"])

    # environments: release managers add and change them; anyone who plans work adds the ones of the settings
    post(d, "/environments", {"name": "dev", "url": "https://dev.example.invalid"}, user=DEV, status=403)
    post(d, "/environments", {"name": "moon"}, user=DM, status=422)
    post(d, "/environments", {"name": "dev", "url": "ftp://dev"}, user=DM, status=422)
    e = post(d, "/environments", {"name": "dev", "url": "https://dev.example.invalid", "owner": "dev"}, user=DM, status=201).json()
    assert e["kind"] == "dev" and e["position"] == 10
    post(d, "/environments", {"name": "dev"}, user=DM, status=409)
    post(d, "/environments/sync", {}, user=LEAD, status=403)
    s = post(d, "/environments/sync", {}, user=DEV, status=201).json()
    assert s["added"] == ["qa", "staging", "uat", "production"]
    envs = {x["name"]: x for x in s["environments"]}
    assert [x["name"] for x in s["environments"]] == ["dev", "qa", "uat", "staging", "production"]
    assert envs["production"]["kind"] == "production" and envs["staging"]["position"] == 40
    put(d, f"/environments/{envs['staging']['id']}", {"name": "staging", "status": "down", "owner": "pia"}, user=PM, status=403)
    assert put(d, f"/environments/{envs['staging']['id']}", {"name": "staging", "status": "down", "owner": "pia"}, user=DM)["status"] == "down"
    listed = d.client.get(f"{d.base}/environments").json()
    assert listed["missing"] == [] and len(listed["environments"]) == 5

    # reservations: someone else's live reservation is refused, except for a release manager
    qa_id = envs["qa"]["id"]
    r = post(d, f"/environments/{qa_id}/reserve", {"hours": 4, "reserved_for": "regression of R1"}, user=DEV, status=200).json()
    assert r["reserved_by"] == DEV and r["reserved"]
    assert "held by dev" in post(d, f"/environments/{qa_id}/reserve", {}, user=PM, status=409).json()["detail"]
    post(d, f"/environments/{qa_id}/release", {}, user=PM, status=409)
    assert post(d, f"/environments/{qa_id}/reserve", {"hours": 1}, user=DM, status=200).json()["reserved_by"] == DM
    post(d, f"/environments/{qa_id}/release", {}, user=DEV, status=409)
    assert post(d, f"/environments/{qa_id}/release", {}, user=DM, status=200).json()["reserved_by"] == ""
    post(d, f"/environments/{qa_id}/reserve", {"until": (NOW - timedelta(hours=1)).isoformat()}, user=DEV, status=422)
    post(d, f"/environments/{qa_id}/reserve", {"hours": 8, "reserved_for": "regression of R1"}, user=DEV, status=200)

    # health check: one GET of the address
    from app.delivery.intel import operations_api
    post(d, f"/environments/{qa_id}/check", {}, user=DEV, status=422)          # no address
    answers = iter([(200, 120, ""), (200, 2600, ""), (None, 5000, "ConnectTimeout")])

    async def probe(url):
        return next(answers)
    monkeypatch.setattr(operations_api, "probe", probe)
    dev_id = envs["dev"]["id"]
    got = post(d, f"/environments/{dev_id}/check", {}, user=DEV, status=200).json()
    assert got["status"] == "available" and got["check"]["http_status"] == 200 and got["checked_at"]
    assert post(d, f"/environments/{dev_id}/check", {}, user=DEV, status=200).json()["status"] == "degraded"
    assert post(d, f"/environments/{dev_id}/check", {}, user=DEV, status=200).json()["status"] == "down"
    put(d, f"/environments/{dev_id}", {"name": "dev", "url": "http://dev.example.invalid"}, user=DM)
    from app import tenancy
    monkeypatch.setattr(tenancy, "container_of_project", lambda c, ws: SimpleNamespace(settings=SimpleNamespace(public_hosts_only=True)))
    assert "https://" in post(d, f"/environments/{dev_id}/check", {}, user=DEV, status=422).json()["detail"]
    monkeypatch.undo()
    put(d, f"/environments/{dev_id}", {"name": "dev", "url": "https://dev.example.invalid", "status": "available"}, user=DM)

    # deployments: dev ahead of qa, qa's last deployment failed, production far behind staging and stale
    add(d, dep("dev", "1.0.0", 240), dep("dev", "1.1.0", 72), dep("qa", "1.0.0", 216), dep("qa", "1.1.0", 24, "failed"),
        dep("uat", "1.0.0", 200), dep("staging", "1.0.0", 192), dep("production", "0.9.0", 480))
    rep = ins(d, "environment_management")
    t = tiles(rep)
    assert (t["environments"], t["down_degraded"], t["drift"], t["reserved"], t["stale"]) == (5, 1, 2, 1, 1)
    rows = {r["environment"]: r for r in section(rep, "environments")}
    assert rows["qa"]["version"] == "1.0.0" and rows["qa"]["last_deployment"] == "failed" and rows["qa"]["drift"] == "behind by 1 version of dev"
    assert rows["uat"]["drift"] == "in step" and rows["production"]["drift"] == "behind by 1 version of staging" and rows["production"]["stale"] == "stale"
    assert rows["dev"]["pending"] == "1.1.0 → qa" and rows["staging"]["pending"] == "1.0.0 → production"
    assert rows["qa"]["reservation"].startswith("dev until") and rows["staging"]["status"] == "down"
    assert [(w["version"], w["to"]) for w in section(rep, "promotions")] == [("1.1.0", "qa"), ("1.0.0", "production")]
    text = " ".join(f["statement"] for f in rep["findings"])
    assert "staging is down" in text and "last deployment to qa" in text and "skipped" not in text
    assert {p["title"] for p in rep["proposals"]} == {"Restore staging", "Promote 1.0.0 to production"}

    md = d.client.get(f"{d.base}/insights/environment_management/report")
    assert md.status_code == 200 and "| Environments | 5 |" in md.text and "## Promotions waiting" in md.text
    out = post(d, "/agents/environment_management/runs", {"params": {"propose": True}}, user=DEV, status=201).json()["output"]
    assert {m["key"]: m["value"] for m in out["metrics"]}["environment_management.drift"] == 2 and len(out["decisions"]) == 2
    with d.c.session_factory() as db:
        kinds = set(db.scalars(select(AuditEvent.action).where(AuditEvent.workspace_id == d.ws)))
    assert {"di.environment.added", "di.environment.reserved", "di.environment.checked", "di.environment.synced"} <= kinds
    assert d.client.delete(f"{d.base}/environments/{envs['uat']['id']}", headers={"X-User": DEV}).status_code == 403
    assert d.client.delete(f"{d.base}/environments/{envs['uat']['id']}", headers={"X-User": DM}).status_code == 204


# ------------------------------------------------------------------ release intelligence

def test_release_intelligence_plan_impact_risk_readiness_and_rollback(op):
    d = op
    a = item(d, "Sign-in with code", "story", release_id=d.rel, status="done", module="auth-service")
    b = item(d, "Card payment", "story", release_id=d.rel, status="in_progress", module="payments", remaining_hours=10, priority="critical")
    c = item(d, "Receipt not sent", "bug", release_id=d.rel, priority="high", estimate_hours=4)
    item(d, "Dropped idea", "story", release_id=d.rel, status="cancelled")
    e = item(d, "Gateway contract", "task")
    case_id = add(d, DiTestCase(key="TC-1", title="Pay by card", item_id=b["id"]))[0]
    add(d, DiDependency(from_item_id=e["id"], to_item_id=b["id"], kind="blocks"),
        DiCodeChange(kind="pull_request", repo="org/app", ref="12", title=f"{a['key']} sign-in", status="merged", item_keys=[a["key"]],
                     services=["auth-service", "gateway"], additions=800, deletions=400),
        DiCodeChange(kind="pull_request", repo="org/app", ref="13", title="unrelated", status="merged", item_keys=["ZZZ-1"], additions=9000),
        DiSecurityFinding(tool="trivy", severity="critical", identifier="CVE-2026-1", title="RCE", package="lib", found_on=date.today()),
        DiTestRun(case_id=case_id, result="failed", executed_on=date.today(), release_id=d.rel),
        dep("staging", "1.9.0", 300), dep("production", "1.9.0", 280), dep("staging", "2.0.0", 50, release_id=d.rel),
        dep("production", "2.0.0", 30, "rolled_back", release_id=d.rel), dep("production", "2.0.1", 5, release_id=d.rel))
    rep = ins(d, "release_intelligence")
    assert rep["scope"]["release"] == "R1" and rep["options"]["release_id"][0]["value"] == d.rel
    t = tiles(rep)
    assert (t["done_share"], t["remaining_hours"], t["services"], t["pull_requests"]) == (0.333, 14, 3, 1)
    risk = {r["factor"]: (r["value"], r["points"]) for r in section(rep, "risk")}
    assert risk["Size: lines changed"] == (1200, 1) and risk["Open critical items and high bugs"] == (2, 4)
    assert risk["Open critical or high security findings"] == (1, 2) and risk["Failing or blocked tests"] == (1, 1) and risk["Open dependencies"] == (1, 1)
    assert t["risk_score"] == 10 and next(x for x in rep["tiles"] if x["key"] == "risk_score")["hint"] == "high"
    plan = {r["kind"]: r for r in section(rep, "plan")}
    assert plan["story"]["items"] == 3 and plan["story"]["done"] == 1 and plan["story"]["cancelled"] == 1 and plan["bug"]["todo"] == 1
    assert [(x["item"], x["waits_for"], x["outside"]) for x in section(rep, "dependencies")] == [(b["key"], e["key"], "yes")]
    gates = section(rep, "gates")
    assert gates and {g["status"] for g in gates} <= {"passed", "failed"} and any(g["gate"] == "Release items done" and g["status"] == "failed" for g in gates)
    rb = {r["environment"]: r for r in section(rep, "rollback")}
    assert (rb["production"]["version"], rb["production"]["target"], rb["production"]["rolled_back"]) == ("2.0.1", "1.9.0", "yes")
    assert (rb["staging"]["target"], rb["staging"]["rolled_back"]) == ("1.9.0", "no")
    assert [h["version"] for h in section(rep, "history")] == ["2.0.1", "2.0.0", "2.0.0"]
    assert rep["proposals"] and rep["proposals"][0]["title"] == "Lower the risk of R1"
    ins(d, "release_intelligence", status=404, release_id=d.s1)
    md = d.client.get(f"{d.base}/insights/release_intelligence/report", params={"release_id": d.rel})
    assert "| Risk | 10 |" in md.text and "## Rollback" in md.text
    out = post(d, "/agents/release_intelligence/runs", {"params": {"release_id": d.rel, "propose": True}}, user=DEV, status=201).json()["output"]
    assert out["decisions"] and {m["key"]: m["value"] for m in out["metrics"]}["release_intelligence.risk_score"] == 10
    _ = c


# ------------------------------------------------------------------ production monitoring and its records

def test_incidents_service_measures_and_production_monitoring(op):
    d = op
    one = post(d, "/incidents", {"title": "Sign-in is down", "severity": "sev1", "service": "auth-service", "started_at": (NOW - timedelta(hours=2)).isoformat()},
               user=DEV, status=201).json()
    assert one["key"] == "INC-1" and one["status"] == "open"
    post(d, "/incidents", {"title": "Slow report", "severity": "sev3", "status": "resolved", "service": "report-service",
                           "started_at": (NOW - timedelta(hours=30)).isoformat(), "resolved_at": (NOW - timedelta(hours=20)).isoformat()}, user=DEV, status=201)
    post(d, "/incidents", {"key": "OPS-7", "title": "Payment errors", "severity": "sev2", "status": "resolved", "service": "payment-service",
                           "started_at": (NOW - timedelta(days=5)).isoformat(), "resolved_at": (NOW - timedelta(days=5) + timedelta(hours=4)).isoformat()},
         user=DEV, status=201)
    post(d, "/incidents", {"title": "QA box full", "environment": "qa", "severity": "sev1"}, user=DEV, status=201)
    post(d, "/incidents", {"key": "OPS-7", "title": "Twice"}, user=DEV, status=409)
    post(d, "/incidents", {"title": "Bad", "environment": "mars"}, user=DEV, status=422)
    post(d, "/incidents", {"title": "Bad", "severity": "sev9"}, user=DEV, status=422)
    post(d, "/incidents", {"title": "Bad", "started_at": NOW.isoformat(), "resolved_at": (NOW - timedelta(hours=1)).isoformat()}, user=DEV, status=422)
    post(d, "/incidents", {"title": "Not allowed"}, user=LEAD, status=403)
    changed = put(d, f"/incidents/{one['id']}", {"title": "Sign-in is down", "severity": "sev1", "status": "investigating", "service": "auth-service"}, user=DEV)
    assert changed["key"] == "INC-1" and changed["status"] == "investigating"
    assert len(d.client.get(f"{d.base}/incidents", params={"status": "active"}).json()["incidents"]) == 2

    # figures pushed by a monitoring tool
    ms = [{"service": "auth-service", "metric": "availability", "value": 0.99}, {"service": "auth-service", "metric": "p95_ms", "value": 500},
          {"service": "auth-service", "metric": "error_rate", "value": 0.005}, {"service": "report-service", "metric": "availability", "value": 0.999},
          {"service": "payment-service", "metric": "p95_ms", "value": 300, "measured_at": (NOW - timedelta(hours=20)).isoformat()},
          {"service": "payment-service", "metric": "p95_ms", "value": 300, "measured_at": (NOW - timedelta(hours=15)).isoformat()},
          {"service": "payment-service", "metric": "p95_ms", "value": 600, "measured_at": (NOW - timedelta(hours=5)).isoformat()}]
    assert post(d, "/service-measures", ms, user=DEV, status=201).json()["added"] == 7
    assert post(d, "/service-measures", {"service": "x", "metric": "throughput", "value": 120}, user=DEV, status=201).json()["added"] == 1
    post(d, "/service-measures", {"service": "x", "metric": "cpu", "value": 1}, user=DEV, status=422)
    post(d, "/service-measures", {"service": "x", "metric": "availability", "value": 99.5}, user=DEV, status=422)
    post(d, "/service-measures", {"service": "x", "metric": "p95_ms", "value": 1, "environment": "mars"}, user=DEV, status=422)
    post(d, "/service-measures", {"service": "x", "metric": "p95_ms", "value": 1}, user=LEAD, status=403)
    assert len(d.client.get(f"{d.base}/service-measures", params={"service": "auth-service"}).json()["measures"]) == 3
    add(d, dep("production", "3.1.0", 10))

    rep = ins(d, "production_monitoring")
    t = tiles(rep)
    assert (t["open"], t["open_bad"], t["mttr_hours"], t["incidents"], t["breached"], t["error_budget"]) == (1, 1, 7, 3, 1, -1.0)
    svc = {r["service"]: r for r in section(rep, "services")}
    assert svc["auth-service"]["availability_status"] == "breached" and svc["auth-service"]["p95_status"] == "met" and svc["auth-service"]["status"] == "breached"
    assert svc["report-service"]["budget"] == 0.8 and svc["payment-service"]["p95_ms"] == 400
    after = section(rep, "after_deployment")
    assert after == [{"service": "payment-service", "metric": "p95_ms", "before": 300, "after": 600, "change": 1.0, "status": "degraded"}]
    assert "1 incident(s) of other environments are left out (qa)." in rep["notes"]
    assert {p["title"] for p in rep["proposals"]} == {"Handle 1 open sev1/sev2 incident(s)", "Bring 1 service(s) back within target"}
    only = ins(d, "production_monitoring", service="report-service", days=7)
    assert tiles(only)["open"] == 0 and tiles(only)["incidents"] == 1
    ins(d, "production_monitoring", status=422, days=0)
    md = d.client.get(f"{d.base}/insights/production_monitoring/report")
    assert "| MTTR | 7 h |" in md.text
    out = post(d, "/agents/production_monitoring/runs", {"params": {"propose": True}}, user=DEV, status=201).json()["output"]
    assert len(out["decisions"]) == 2


def test_sentry_and_servicenow_connectors_bring_incidents(op):
    d = op
    kinds = {k["kind"]: k for k in d.client.get(f"{d.base}/connectors").json()["kinds"]}
    assert kinds["sentry"]["mode"] == "mock" and kinds["sentry"]["brings"] == "incidents" and "project" in kinds["sentry"]["fields"]
    assert kinds["servicenow_incidents"]["needs"] == []
    s = post(d, "/connectors", {"name": "Sentry", "kind": "sentry", "settings": {"project": "learner-portal"}}, user=PM, status=201).json()
    got = post(d, f"/connectors/{s['id']}/pull", {}, user=PM, status=201).json()
    assert got["mock"] and got["incidents"]["added"] == 6 and got["summary"].startswith("Sentry: 6 error group(s); 6 new")
    again = post(d, f"/connectors/{s['id']}/pull", {}, user=PM, status=201).json()
    assert again["incidents"]["added"] == 0 and again["incidents"]["updated"] == 0
    rows = {i["key"]: i for i in d.client.get(f"{d.base}/incidents", params={"kind": "error"}).json()["incidents"]}
    tok = rows["SENTRY-4101"]
    assert (tok["service"], tok["severity"], tok["status"], tok["occurrences"], tok["users_affected"], tok["version"]) == ("auth-service", "sev2", "open", 1840, 412, "2.4.0")
    assert rows["SENTRY-4104"]["severity"] == "sev3" and rows["SENTRY-4105"]["status"] == "resolved" and rows["SENTRY-4106"]["status"] == "closed"
    sn = post(d, "/connectors", {"name": "SN incidents", "kind": "servicenow_incidents", "settings": {}}, user=PM, status=201).json()
    got = post(d, f"/connectors/{sn['id']}/pull", {}, user=PM, status=201).json()
    assert got["incidents"]["added"] == 3
    rows = {i["key"]: i for i in d.client.get(f"{d.base}/incidents", params={"kind": "incident"}).json()["incidents"]}
    assert (rows["INC0012003"]["severity"], rows["INC0012003"]["status"]) == ("sev1", "open")
    assert (rows["INC0012001"]["severity"], rows["INC0012001"]["status"]) == ("sev2", "investigating") and rows["INC0012002"]["status"] == "resolved"
    errors = section(ins(d, "production_monitoring"), "errors")
    assert errors[0]["key"] == "SENTRY-4104" and errors[0]["occurrences"] == 2210


# ------------------------------------------------------------------ root cause intelligence

def test_root_cause_ranks_deployments_changes_stories_and_similar_incidents(op):
    d = op
    story = item(d, "Token refresh", "story", module="auth-service")
    old = post(d, "/incidents", {"key": "INC-OLD", "title": "Sign-in token expired errors", "severity": "sev2", "status": "resolved", "service": "auth-service",
                                 "started_at": (NOW - timedelta(days=20)).isoformat(), "resolved_at": (NOW - timedelta(days=20) + timedelta(hours=2)).isoformat()},
               user=DEV, status=201).json()
    post(d, f"/incidents/{old['id']}/cause", {"kind": "other", "note": "Clock skew between nodes"}, user=DEV, status=200)
    inc = post(d, "/incidents", {"title": "Sign-in fails: token expired", "severity": "sev2", "service": "auth-service", "version": "2.0",
                                 "started_at": (NOW - timedelta(hours=1)).isoformat()}, user=DEV, status=201).json()
    v1, v2 = add(d, dep("production", "1.0", 101), dep("production", "2.0", 3, release_id=d.rel))
    pr10, pr11, pr9 = add(d, DiCodeChange(kind="pull_request", repo="org/app", ref="10", title="Refresh tokens", status="merged", item_keys=[story["key"]],
                                          services=["auth-service"], merged_at=NOW - timedelta(hours=51)),
                          DiCodeChange(kind="pull_request", repo="org/app", ref="11", title="Report", status="merged", services=["report-service"],
                                       merged_at=NOW - timedelta(hours=51)),
                          DiCodeChange(kind="pull_request", repo="org/app", ref="9", title="Older", status="merged", services=["auth-service"],
                                       merged_at=NOW - timedelta(hours=121)))
    rep = ins(d, "root_cause")
    t = tiles(rep)
    assert (t["incidents"], t["with_suspect"], t["confirmed"], t["linked_release"]) == (1, 1, 0, 0)
    cands = section(rep, "candidates")
    assert [(c["cause_kind"], c["ref"], c["score"]) for c in cands] == [("code_change", pr10, 78), ("work_item", story["id"], 78), ("deployment", v2, 73),
                                                                         ("other", "", 55)]
    assert "touches auth-service" in cands[0]["why"] and "confirmed cause of the similar incident INC-OLD" in cands[3]["why"]
    row = section(rep, "incidents")[0]
    assert row["key"] == inc["key"] and row["suspect"] == "PR 10: Refresh tokens" and row["similar"] == ["INC-OLD"]
    assert section(rep, "recurring")[0]["service"] == "auth-service" and section(rep, "recurring")[0]["incidents"] == 2
    assert rep["proposals"][0]["title"] == f"Confirm the cause of {inc['key']}"
    assert any("Feature flags" in n for n in rep["notes"])
    ins(d, "root_cause", status=404, incident_key="INC-404")
    assert tiles(ins(d, "root_cause", incident_key="INC-OLD"))["confirmed"] == 1
    out = post(d, "/agents/root_cause/runs", {"params": {"propose": True}}, user=DEV, status=201).json()["output"]
    assert out["decisions"] and out["findings"][0]["evidence"][0]["ref"] == f"code_change:{pr10}"

    # a person confirms the cause and raises a bug for the fix
    post(d, f"/incidents/{inc['id']}/cause", {"kind": "deployment", "ref": v2}, user=LEAD, status=403)
    post(d, f"/incidents/{inc['id']}/cause", {"kind": "rumour", "ref": v2}, user=DEV, status=422)
    post(d, f"/incidents/{inc['id']}/cause", {"kind": "deployment", "ref": "nope"}, user=DEV, status=404)
    post(d, f"/incidents/{inc['id']}/cause", {"kind": "work_item"}, user=DEV, status=422)
    done = post(d, f"/incidents/{inc['id']}/cause", {"kind": "deployment", "ref": v2, "note": "Rolled back", "raise_bug": True}, user=DEV, status=200).json()
    assert done["cause"]["kind"] == "deployment" and done["cause"]["by"] == DEV and done["cause"]["title"].startswith("Deployment of 2.0 to production")
    assert done["bug_key"] and done["bug_id"]
    again = post(d, f"/incidents/{inc['id']}/cause", {"kind": "code_change", "ref": pr10, "raise_bug": True}, user=DEV, status=200).json()
    assert again["bug_id"] == done["bug_id"]          # one bug per incident
    with d.c.session_factory() as db:
        bug = db.get(DiWorkItem, done["bug_id"])
        assert (bug.kind, bug.priority, bug.module) == ("bug", "high", "auth-service")
        assert db.scalar(select(AuditEvent.id).where(AuditEvent.action == "di.incident.cause"))
    rep = ins(d, "root_cause")
    assert tiles(rep)["confirmed"] == 1 and section(rep, "incidents")[0]["confirmed"] == "PR 10: Refresh tokens"
    _ = (v1, pr11, pr9)


def test_operations_modules_must_be_on(ph):  # noqa: F811
    d = ph
    assert d.client.get(f"{d.base}/insights/environment_management").status_code == 409
    assert post(d, "/incidents", {"title": "Sign-in is down"}, user=DEV).status_code == 409


# ------------------------------------------------------------------ demonstration data and the assistant

def test_demo_adds_operations_records_once(op):
    d = op
    from app.delivery.intel import operations
    add(d, dep("production", "2.4.0", 50, release_id=d.rel))
    with d.c.session_factory() as db:
        got = operations.demo(db, d.tenant, d.ws)
        db.commit()
        assert got == {"added": True, "environments": 5, "incidents": 5, "measures": 3 * 56 * 3}
        assert operations.demo(db, d.tenant, d.ws)["added"] is False
    env = ins(d, "environment_management")
    assert tiles(env)["down_degraded"] == 1 and tiles(env)["reserved"] == 1
    mon = ins(d, "production_monitoring")
    assert tiles(mon)["open"] == 2 and tiles(mon)["breached"] >= 1
    rc = ins(d, "root_cause")
    assert tiles(rc)["with_suspect"] >= 1 and section(rc, "candidates")[0]["cause_kind"] == "deployment"


@pytest.mark.parametrize("q,key", [
    ("What is the status of the environments?", "environment_management"),
    ("Which version is running in staging?", "environment_management"),
    ("Who holds the UAT environment?", "environment_management"),
    ("Is there version drift between environments?", "environment_management"),
    ("What is the change impact of this release?", "release_intelligence"),
    ("What would we roll back to if the release fails?", "release_intelligence"),
    ("Show the deployment history of the release", "release_intelligence"),
    ("How risky is this release?", "release_intelligence"),
    ("How many production incidents are open?", "production_monitoring"),
    ("Are we meeting our SLOs?", "production_monitoring"),
    ("What is the MTTR of production incidents?", "production_monitoring"),
    ("What are the top errors in production?", "production_monitoring"),
    ("What caused the incident in production?", "root_cause"),
    ("Which deployment caused the outage?", "root_cause"),
    ("Which code change introduced the login errors?", "root_cause"),
    ("What is the root cause of INC-3?", "root_cause"),
])
def test_questions_reach_the_operations_insights(q, key):
    assert routes_to(q) == f"insight.{key}"
