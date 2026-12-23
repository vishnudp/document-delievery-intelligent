"""The pipeline insights (app/delivery/intel/pipeline*.py): CI/CD intelligence, automated test orchestration and security intelligence,
each on a small data set with known figures, through the endpoint, the Markdown report, the agent and the assistant."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.delivery.models import DiBuild, DiCodeChange, DiDeployment, DiIncident, DiSecurityFinding, DiTestJob, DiTestSuite
from app.models import AuditEvent, Workspace
from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_hierarchy import get
from tests.test_delivery_phases import DM, QA, b64, ph  # noqa: F401  (ph is a fixture)


@pytest.fixture
def pp(ph):  # noqa: F811
    d = ph
    for m in ("cicd_insights", "test_orchestration", "security"):
        r = d.client.put(f"{d.base}/config/module.{m}.enabled", json={"value": True})
        assert r.status_code == 200, (m, r.text)
    return d


def ins(d, key, **params):
    r = d.client.get(f"{d.base}/insights/{key}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def tiles(rep) -> dict:
    return {t["key"]: t["value"] for t in rep["tiles"]}


def section(rep, key) -> list[dict]:
    return next(s for s in rep["sections"] if s["key"] == key)["rows"]


def put(d, path, body, user, status=200):
    r = d.client.put(f"{d.base}{path}", json=body, headers={"X-User": user})
    assert r.status_code == status, (path, r.status_code, r.text)
    return r.json()


def tenant(d) -> str:
    with d.c.session_factory() as db:
        return db.get(Workspace, d.ws).tenant_id


def routes(q: str) -> str:
    from app.assistant.capabilities import CAPABILITIES, load
    load()
    return max(CAPABILITIES.values(), key=lambda c: c.score(q)).key


NOW = datetime.now(timezone.utc).replace(microsecond=0)


def at(days: float, minutes: float = 0) -> str:
    return (NOW - timedelta(days=days) + timedelta(minutes=minutes)).isoformat()


# ------------------------------------------------------------------ CI/CD intelligence

def test_cicd_figures_dora_and_advice(pp):
    d = pp
    builds = [("build", "main", "c1", "failed", at(10), 600, "tests"), ("build", "main", "c1", "succeeded", at(10, 30), 600, ""),
              ("build", "main", "c2", "succeeded", at(5), 1200, ""), ("build", "main", "c3", "failed", at(2), 1200, "tests"),
              ("deploy", "main", "c9", "succeeded", at(3), 300, ""), ("deploy", "main", "c9", "cancelled", at(1), 60, "")]
    for n, (pipe, br, sha, st, start, dur, stage) in enumerate(builds):
        post(d, "/builds", {"pipeline": pipe, "branch": br, "commit_sha": sha, "status": st, "started_at": start, "duration_s": dur,
                            "failed_stage": stage, "source_id": f"b{n}", "url": f"https://ci.example.invalid/{n}"}, user=DEV, status=201)
    again = post(d, "/builds", {"pipeline": "build", "branch": "main", "commit_sha": "c1", "status": "failed", "started_at": builds[0][4], "duration_s": 600,
                                "failed_stage": "tests", "source_id": "b0", "url": "https://ci.example.invalid/0"}, user=DEV, status=201).json()
    assert again["state"] == "unchanged"
    post(d, "/builds", {"pipeline": "x", "status": "fine", "started_at": at(1)}, user=DEV, status=422)
    post(d, "/builds", {"pipeline": "x", "status": "failed", "started_at": at(1)}, user=PM, status=403)        # no qa_work

    tid = tenant(d)
    with d.c.session_factory() as db:
        for days, status in ((20, "succeeded"), (15, "failed"), (14, "succeeded"), (6, "succeeded")):
            db.add(DiDeployment(tenant_id=tid, project_id=d.ws, environment="production", version=f"1.{days}", status=status,
                                deployed_at=NOW - timedelta(days=days), source="manual"))
        db.add(DiIncident(tenant_id=tid, project_id=d.ws, key="INC-1", title="Checkout down", environment="production",
                          started_at=NOW - timedelta(days=6) + timedelta(hours=2), resolved_at=NOW - timedelta(days=6) + timedelta(hours=5)))
        for ref, days in (("1", 21), ("2", 7), ("3", 1)):
            db.add(DiCodeChange(tenant_id=tid, project_id=d.ws, kind="pull_request", repo="acme/app", ref=ref, status="merged",
                                opened_at=NOW - timedelta(days=days + 1), merged_at=NOW - timedelta(days=days)))
        db.commit()

    r = ins(d, "cicd_intelligence")
    t = tiles(r)
    assert t["success_rate"] == 0.6 and t["builds"] == 6                      # 3 of 5 finished (cancelled left out)
    assert t["median_minutes"] == 10 and t["failing_now"] == 1 and t["flaky_pipelines"] == 1
    assert t["time_to_fix_build"] == 0.5                                       # failed c1 → passed 30 minutes later
    assert t["deployment_frequency"] == round(3 / (30 / 7), 2)                 # 0.7 a week: medium
    assert t["lead_time"] == 24 and t["change_failure_rate"] == 0.5 and t["time_to_restore"] == 3
    classes = {x["figure"]: x["class"] for x in section(r, "dora")}
    assert classes == {"Deployment frequency": "medium", "Lead time for changes": "high", "Change failure rate": "low", "Time to restore": "high"}
    p90 = next(x for x in r["tiles"] if x["key"] == "median_minutes")["inputs"]["p90"]
    assert p90 == 20
    failing = section(r, "failing")
    assert failing[0]["pipeline"] == "build" and failing[0]["stage"] == "tests" and 47 < failing[0]["hours"] < 48.1
    assert {x["pipeline"] for x in section(r, "flaky")} == {"build"}
    assert section(r, "stages") == [{"stage": "tests", "failures": 2, "pipelines": ["build"]}]
    assert any("1 merged pull request" in n for n in r["notes"])               # PR 3 is not deployed yet
    assert ins(d, "cicd_intelligence", pipeline="deploy")["tiles"][0]["value"] == 1.0
    assert {o["value"] for o in r["options"]["pipeline"]} == {"", "build", "deploy"}

    md = d.client.get(f"{d.base}/insights/cicd_intelligence/report")
    assert md.status_code == 200 and "| Build success rate | 60% |" in md.text and "## DORA figures" in md.text
    out = post(d, "/agents/cicd_intelligence/runs", {"params": {"propose": True}}, user=DEV, status=201).json()["output"]
    assert {m["key"]: m["value"] for m in out["metrics"]}["cicd_intelligence.success_rate"] == 0.6
    assert out["decisions"] and any("build" in p["title"] for p in out["proposals"])

    for q in ("Which pipelines are failing right now?", "show the dora metrics", "what is our change failure rate", "which builds are flaky"):
        assert routes(q) == "insight.cicd_intelligence", q


def test_cicd_without_records_and_builds_from_uploads_and_connectors(pp):
    d = pp
    r = ins(d, "cicd_intelligence")
    assert r["records"] == 0 and "Connectors" in r["summary"]
    rows = [{"name": "nightly", "result": "SUCCESS", "started": at(2), "duration": 120, "id": 7, "branch": "main"},
            {"pipeline": "nightly", "status": "failed"}]
    prev = post(d, "/builds/upload", {"builds": rows}, user=QA, status=201).json()
    assert prev["counts"] == {"new": 1, "error": 1} and not prev["applied"]
    assert get(d, "/builds")["builds"] == []
    done = post(d, "/builds/upload", {"content_base64": b64(json.dumps(rows[:1])), "apply": True}, user=QA, status=201).json()
    assert done["counts"] == {"new": 1}
    assert post(d, "/builds/upload", {"builds": rows[:1], "apply": True}, user=QA, status=201).json()["counts"] == {"unchanged": 1}
    b = get(d, "/builds")["builds"][0]
    assert b["status"] == "succeeded" and b["pipeline"] == "nightly" and b["duration_s"] == 120

    c = post(d, "/connectors", {"name": "Actions", "kind": "cicd", "settings": {"repo": "acme/app"}}, PM, 201).json()
    post(d, f"/connectors/{c['id']}/pull", {}, PM, 201)
    post(d, f"/connectors/{c['id']}/pull", {}, PM, 201)                         # pulled again: nothing doubled
    with d.c.session_factory() as db:
        got = list(db.scalars(select(DiBuild).where(DiBuild.project_id == d.ws, DiBuild.source == "github_actions")))
    assert len(got) == 5 and sum(1 for x in got if x.status == "failed") == 1 and all(x.commit_sha for x in got)


# ------------------------------------------------------------------ automated test orchestration

JUNIT_FAIL = ('<testsuites><testsuite name="api"><testcase classname="orders" name="creates"/>'
              '<testcase classname="orders" name="cancels"><failure message="500"/></testcase></testsuite></testsuites>')


def test_test_suites_start_report_back_after_deploy_and_insight(pp):
    d = pp
    body = {"name": "API", "tool": "jenkins", "target": "app/api-tests", "environment": "qa", "kind": "api"}
    post(d, "/test-suites", {**body, "tool": "github_actions"}, user=QA, status=422)            # owner/repo:workflow.yml needed
    post(d, "/test-suites", {**body, "environment": "moon"}, user=QA, status=422)
    post(d, "/test-suites", body, user=PM, status=403)
    api = post(d, "/test-suites", body, user=QA, status=201).json()
    post(d, "/test-suites", body, user=QA, status=409)
    ui = post(d, "/test-suites", {"name": "UI smoke", "tool": "github_actions", "target": "acme/app:smoke.yml", "environment": "staging",
                                  "kind": "smoke", "after_deploy": True}, user=QA, status=201).json()
    r = ins(d, "test_orchestration")
    assert tiles(r)["suites"] == 2 and tiles(r)["runs"] == 0

    post(d, f"/test-suites/{api['id']}/run", {}, user=PM, status=403)
    j1 = post(d, f"/test-suites/{api['id']}/run", {"version": "2.0"}, user=QA, status=201).json()
    assert j1["status"] == "running" and j1["mock"] and "jenkins.example.invalid" in j1["url"]
    with d.c.session_factory() as db:
        assert db.scalar(select(AuditEvent).where(AuditEvent.action == "di.test.started")) is not None
    done = post(d, f"/test-jobs/{j1['id']}/result", {"junit_base64": b64(JUNIT_FAIL)}, user=QA, status=201).json()
    assert done["status"] == "failed" and done["totals"] == {"passed": 1, "failed": 1, "skipped": 0, "total": 2}
    post(d, f"/test-jobs/{j1['id']}/result", {"status": "passed"}, user=QA, status=409)
    j2 = post(d, f"/test-suites/{api['id']}/run", {}, user=QA, status=201).json()
    post(d, f"/test-jobs/{j2['id']}/result", {}, user=QA, status=422)
    post(d, f"/test-jobs/{j2['id']}/result", {"status": "failed", "totals": {"passed": 8, "failed": 2}}, user=QA, status=201)
    assert get(d, "/qa")["results"]["failed"] == 1                               # the JUnit report became test results

    post(d, "/deployments", {"environment": "staging", "version": "2.1"}, user=DEV, status=201)       # requests the UI smoke run
    post(d, "/deployments", {"environment": "qa", "version": "2.1"}, user=DEV, status=201)           # API has not run since: stale
    post(d, "/deployments", {"environment": "staging", "version": "2.2", "status": "failed"}, user=DEV, status=201)   # a failure requests nothing
    jobs = get(d, "/test-jobs")["jobs"]
    waiting = [j for j in jobs if j["status"] == "requested"]
    assert len(waiting) == 1 and waiting[0]["suite"] == "UI smoke" and waiting[0]["trigger"] == "after_deploy" and waiting[0]["version"] == "2.1"

    r = ins(d, "test_orchestration")
    t = tiles(r)
    assert (t["suites"], t["runs"], t["pass_rate"], t["waiting"], t["stale"], t["failing"]) == (2, 3, 0.0, 1, 1, 1)
    rows = {x["suite"]: x for x in section(r, "suites")}
    assert rows["API"]["state"] == "failing" and rows["API"]["totals"] == "8 passed, 2 failed, 0 skipped" and rows["UI smoke"]["state"] == "waiting"
    assert d.client.get(f"{d.base}/insights/test_orchestration/report").text.count("| Waiting | 1 |") == 1
    out = post(d, "/agents/test_orchestration/runs", {"params": {"propose": True}}, user=DEV, status=201).json()["output"]
    assert out["decisions"] and {p["title"] for p in out["proposals"]} == {"Run the 1 stale test suite(s)", "Look at the 1 failing test suite(s)"}

    started = post(d, "/test-jobs/start-requested", {}, user=QA, status=201).json()
    assert started["started"] == 1 and started["jobs"][0]["status"] == "running"
    assert tiles(ins(d, "test_orchestration"))["waiting"] == 0
    gone = d.client.delete(f"{d.base}/test-suites/{api['id']}", headers={"X-User": QA}).json()
    assert gone["switched_off"]                                                  # it has runs: kept, switched off
    post(d, f"/test-suites/{api['id']}/run", {}, user=QA, status=409)
    assert put(d, f"/test-suites/{ui['id']}", {"name": "UI smoke", "tool": "gitlab", "target": "group/web", "environment": "staging"}, QA)["tool"] == "gitlab"

    for q in ("which test suites are failing", "did the regression suite run after the last deployment", "which automated test runs are waiting"):
        assert routes(q) == "insight.test_orchestration", q


def test_flaky_automated_tests(pp):
    d = pp
    post(d, "/test-suites", {"name": "Web", "tool": "gitlab", "target": "group/web", "environment": "qa"}, user=QA, status=201)
    for failed in (False, True, False):
        x = '<testcase classname="login" name="signs in">' + ('<failure message="x"/>' if failed else "") + "</testcase>"
        post(d, "/qa/reports", {"file_name": "r.xml", "content_base64": b64(f"<testsuite>{x}</testsuite>")}, user=QA, status=201)
    r = ins(d, "test_orchestration")
    flaky = section(r, "flaky")
    assert len(flaky) == 1 and flaky[0]["flips"] == 2 and flaky[0]["last"] == "passed"
    assert routes("show the flaky automated tests") == "insight.test_orchestration"


# ------------------------------------------------------------------ security intelligence

TRIVY = {"SchemaVersion": 2, "ArtifactName": "api:2.0", "Results": [
    {"Target": "api:2.0 (alpine 3.18)", "Class": "os-pkgs", "Vulnerabilities": [
        {"VulnerabilityID": "CVE-2023-44487", "PkgName": "nghttp2-libs", "InstalledVersion": "1.51.0", "FixedVersion": "1.57.0", "Severity": "HIGH", "Title": "Rapid reset"},
        {"VulnerabilityID": "CVE-2023-5363", "PkgName": "libssl3", "InstalledVersion": "3.1.2", "FixedVersion": "3.1.4", "Severity": "MEDIUM"}]},
    {"Target": "app/pom.xml", "Class": "lang-pkgs", "Vulnerabilities": [
        {"VulnerabilityID": "CVE-2021-44228", "PkgName": "org.apache.logging.log4j:log4j-core", "InstalledVersion": "2.14.1", "FixedVersion": "2.15.0",
         "Severity": "CRITICAL", "Title": "Log4Shell"}]}]}
DEPCHECK = {"reportSchema": "1.1", "projectInfo": {"name": "billing"}, "dependencies": [
    {"fileName": "jackson-databind-2.12.1.jar", "packages": [{"id": "pkg:maven/com.fasterxml.jackson.core/jackson-databind@2.12.1"}],
     "vulnerabilities": [{"name": "CVE-2020-36518", "severity": "HIGH", "description": "Deep nesting"}]}]}
NPM = {"auditReportVersion": 2, "vulnerabilities": {
    "lodash": {"name": "lodash", "severity": "high", "via": [{"source": 1, "title": "Command injection", "url": "https://github.com/advisories/GHSA-35jh-r3h4-6jhm",
                                                             "severity": "high", "range": "<4.17.21"}], "fixAvailable": {"name": "lodash", "version": "4.17.21"}},
    "parent": {"name": "parent", "severity": "high", "via": ["lodash"], "fixAvailable": True}}}
SARIF = {"version": "2.1.0", "runs": [{"tool": {"driver": {"name": "CodeQL", "rules": [
    {"id": "js/sql-injection", "properties": {"security-severity": "8.8"}}, {"id": "js/log-injection", "defaultConfiguration": {"level": "note"}}]}},
    "results": [{"ruleId": "js/sql-injection", "level": "error", "message": {"text": "Query built from user input"},
                 "locations": [{"physicalLocation": {"artifactLocation": {"uri": "src/db.js"}}}]},
                {"ruleId": "js/log-injection", "message": {"text": "Log entry from user input"},
                 "locations": [{"physicalLocation": {"artifactLocation": {"uri": "src/log.js"}}}]}]}]}


def test_scanner_reports_findings_and_gate(pp):
    d = pp
    assert ins(d, "security_intelligence")["records"] == 0
    up = lambda rep, apply=True, user=QA, **kw: post(d, "/security/upload", {"file_name": "r.json", "content_base64": b64(json.dumps(rep)), "apply": apply, **kw},  # noqa: E731
                                                     user=user, status=201).json()
    prev = up(TRIVY, apply=False)
    assert prev["tool"] == "trivy" and prev["component"] == "api:2.0" and prev["counts"]["new"] == 3 and not prev["applied"]
    assert get(d, "/security/findings")["findings"] == []
    up(TRIVY)
    assert up(DEPCHECK)["counts"]["new"] == 1 and get(d, "/security/findings?tool=dependency-check")["findings"][0]["package"] == "com.fasterxml.jackson.core:jackson-databind"
    npm = up(NPM, component="web")
    assert npm["counts"]["new"] == 1 and npm["rows"][0]["identifier"] == "GHSA-35jh-r3h4-6jhm" and npm["rows"][0]["fixed_in"] == "4.17.21"
    sarif = up(SARIF, component="web")
    assert sarif["tool"] == "codeql" and {r["severity"] for r in sarif["rows"]} == {"high", "low"}
    post(d, "/security/upload", {"content_base64": b64(json.dumps({"x": 1}))}, user=QA, status=422)
    post(d, "/security/upload", {"content_base64": b64(json.dumps(TRIVY))}, user=PM, status=403)

    # a new Trivy report without log4j: it is fixed
    fixed = json.loads(json.dumps(TRIVY))
    fixed["Results"] = fixed["Results"][:1]
    assert up(fixed, apply=False)["counts"] == {"new": 0, "known": 2, "reopened": 0, "fixed": 1}
    up(fixed)
    log4j = next(f for f in get(d, "/security/findings")["findings"] if f["identifier"] == "CVE-2021-44228")
    assert log4j["status"] == "fixed" and log4j["fixed_on"] == date.today().isoformat()

    # an old high finding entered by hand is overdue (30 days for high)
    old = post(d, "/security/findings", {"identifier": "PT-1", "title": "Session not invalidated", "severity": "high", "category": "code",
                                         "component": "web", "found_on": (date.today() - timedelta(days=40)).isoformat()}, user=QA, status=201).json()
    assert old["overdue"]
    post(d, "/security/findings", {"identifier": "PT-1", "title": "again", "severity": "high", "component": "web"}, user=QA, status=409)

    r = ins(d, "security_intelligence")
    t = tiles(r)
    # open: nghttp2 (high), libssl3 (medium), jackson (high), lodash (high), sql-injection (high), log-injection (low), PT-1 (high)
    assert (t["open"], t["critical"], t["high"], t["overdue"], t["gate"]) == (7, 0, 5, 1, "failed")
    assert t["mean_time_to_fix"] == 0.0 and t["new_vs_fixed"] == 7 - 1                # PT-1 was found 40 days ago
    assert [g["state"] for g in section(r, "gate")] == ["passed", "failed"]
    ups = {u["package"]: u["fixed_in"] for u in section(r, "upgrades")}
    assert ups["lodash"] == "4.17.21" and ups["nghttp2-libs"] == "1.57.0"
    assert section(r, "overdue")[0]["identifier"] == "PT-1" and section(r, "overdue")[0]["days_over"] == 10
    out = post(d, "/agents/security_intelligence/runs", {"params": {"propose": True}}, user=DEV, status=201).json()["output"]
    assert out["decisions"] and "PT-1" in out["proposals"][0]["summary"]
    assert "| Security gate | failed |" in d.client.get(f"{d.base}/insights/security_intelligence/report").text

    # accepting the risk needs release_approve and a reason; then the gate passes
    put(d, f"/security/findings/{old['id']}", {"status": "accepted", "note": "compensating control"}, QA, status=403)
    put(d, f"/security/findings/{old['id']}", {"status": "accepted"}, DM, status=422)
    acc = put(d, f"/security/findings/{old['id']}", {"status": "accepted", "note": "compensating control in the gateway"}, DM)
    assert acc["status"] == "accepted" and "compensating control" in acc["note"]
    assert tiles(ins(d, "security_intelligence"))["gate"] == "passed"
    assert put(d, f"/security/findings/{old['id']}", {"status": "fixed"}, QA)["fixed_on"] == date.today().isoformat()
    put(d, f"/security/findings/{old['id']}", {"status": "bogus"}, QA, status=422)

    # with a release: only its findings and those found before it ends (R1 ends 2026-03-31)
    rel = ins(d, "security_intelligence", release_id=d.rel)
    assert rel["scope"]["release"] == "R1"
    assert d.client.get(f"{d.base}/insights/security_intelligence", params={"release_id": "nope"}).status_code == 404

    from app.delivery.intel.pipeline_security import release_gate
    from app.delivery.models import DiPeriod
    with d.c.session_factory() as db:
        g = release_gate(db, tenant(d), d.ws, db.get(DiPeriod, d.rel))
    assert set(g) == {"passed", "value", "need", "how"}

    for q in ("are there critical vulnerabilities open", "does the release pass the security gate", "which dependencies do we need to upgrade",
              "which security findings are overdue"):
        assert routes(q) == "insight.security_intelligence", q


def test_dependabot_connector_in_mock_mode(pp):
    d = pp
    c = post(d, "/connectors", {"name": "Dependabot", "kind": "dependabot", "settings": {"repo": "acme/app"}}, PM, 201).json()
    kinds = {k["kind"]: k for k in get(d, "/connectors")["kinds"]}
    assert kinds["dependabot"]["mode"] == "mock" and kinds["dependabot"]["brings"] == "security"
    got = post(d, f"/connectors/{c['id']}/pull", {}, PM, 201).json()
    assert got["mock"] and got["security"] == {"new": 8, "updated": 0, "open": 6}
    fs = {f["identifier"]: f for f in get(d, "/security/findings")["findings"]}
    assert fs["CVE-2022-22965"]["status"] == "fixed" and fs["CVE-2022-24999"]["status"] == "accepted" and fs["CVE-2021-44228"]["severity"] == "critical"
    # a decision taken here stays while Dependabot still says open
    put(d, f"/security/findings/{fs['CVE-2022-25883']['id']}", {"status": "false_positive", "note": "only in a test tool"}, DM)
    again = post(d, f"/connectors/{c['id']}/pull", {}, PM, 201).json()
    assert again["security"]["new"] == 0 and again["security"]["open"] == 5
    t = tiles(ins(d, "security_intelligence"))
    assert t["critical"] == 1 and t["gate"] == "failed"


# ------------------------------------------------------------------ demonstration data

def test_demo_adds_records_once_and_the_insights_use_them(pp):
    d = pp
    from app.delivery.intel.pipeline import demo
    with d.c.session_factory() as db:
        first = demo(db, tenant(d), d.ws)
        db.commit()
        second = demo(db, tenant(d), d.ws)
        db.commit()
        suites = db.scalars(select(DiTestSuite).where(DiTestSuite.project_id == d.ws)).all()
        jobs = db.scalars(select(DiTestJob).where(DiTestJob.project_id == d.ws)).all()
        findings = db.scalars(select(DiSecurityFinding).where(DiSecurityFinding.project_id == d.ws)).all()
    assert first["builds"] > 40 and first["suites"] == 2 and first["jobs"] == 6 and first["findings"] == 11
    assert second == {"builds": 0, "findings": 0, "suites": 0, "jobs": 0}
    assert len(suites) == 2 and len(jobs) == 6 and len(findings) == 11
    c = ins(d, "cicd_intelligence")
    assert tiles(c)["failing_now"] >= 1 and tiles(c)["flaky_pipelines"] >= 1
    assert tiles(ins(d, "test_orchestration"))["waiting"] == 1
    assert tiles(ins(d, "security_intelligence"))["gate"] == "failed"
