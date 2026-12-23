"""The pipeline insights of engineering (phase 7): from the build to the release gate.

    cicd_intelligence       pipeline_cicd.py      builds, failures, durations, flaky and broken pipelines, the four DORA figures
    test_orchestration      pipeline_tests.py     automated test suites started in CI, their runs, stale and failing suites, flaky tests
    security_intelligence   pipeline_security.py  vulnerabilities and vulnerable dependencies, days to fix, the security gate

Each module registers its insight (app/delivery/insights.py) and the routes that write its records. Integrations (Dependabot, and the CI
tools that start test suites) are in app/tools/eng_pipeline.py. `demo` adds a small, plausible set of records to a project.
"""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import insights
from app.delivery.intel import pipeline_cicd, pipeline_security, pipeline_tests  # noqa: F401  (they register themselves)
from app.delivery.models import DiBuild, DiPeriod, DiSecurityFinding, DiTestJob, DiTestSuite

__all__ = ["demo", "pipeline_cicd", "pipeline_security", "pipeline_tests"]


def demo(db: Session, tenant_id: str, project_id: str, actor: str = "demo") -> dict:
    """Demonstration records for the pipeline insights: builds of three pipelines over the last four weeks (one flaky, one failing now),
    Dependabot findings and a container scan, two test suites and a few of their runs. Does nothing for a kind of record that exists already."""
    from app.tools.eng_pipeline import _alerts
    now = insights.now().replace(minute=0, second=0, microsecond=0)
    out = {"builds": 0, "findings": 0, "suites": 0, "jobs": 0}
    repo = "example/learning-portal"

    if db.scalar(select(DiBuild.id).where(DiBuild.project_id == project_id).limit(1)) is None:
        def build(pipe: str, branch: str, sha: str, status: str, at, minutes: float, stage: str = "", trigger: str = "push"):
            n = out["builds"] = out["builds"] + 1
            db.add(DiBuild(tenant_id=tenant_id, project_id=project_id, pipeline=pipe, repo=repo, branch=branch, commit_sha=sha, status=status,
                           failed_stage=stage if status == "failed" else "", trigger=trigger, started_at=at, finished_at=at + timedelta(minutes=minutes),
                           duration_s=minutes * 60, url=f"https://ci.example.invalid/{pipe}/{1000 + n}", source="demo", source_id=f"demo-{pipe}-{n}"))
        for d in range(28, 0, -1):          # build-and-test on main: daily, getting slower; two flaky reruns
            at = now - timedelta(days=d, hours=3)
            sha = f"{d:02d}a7c3e9f0b1d2c3e4f5a6b7c8d9e0f1a2b3c4d5"[:40]
            mins = 9 + (28 - d) * 0.25
            if d in (20, 9):
                build("build-and-test", "main", sha, "failed", at, mins, "unit tests")
                build("build-and-test", "main", sha, "succeeded", at + timedelta(minutes=40), mins, trigger="manual")
            else:
                build("build-and-test", "main", sha, "succeeded", at, mins)
            if d % 3 == 0:
                build("build-and-test", f"feature/LP-{100 + d}", sha[::-1], "failed" if d % 6 == 0 else "succeeded", at + timedelta(hours=2), mins, "lint",
                      "pull_request")
        for d in (26, 19, 12, 5):           # deploy-staging: weekly
            build("deploy-staging", "main", f"{d:02d}b0", "succeeded" if d != 12 else "failed", now - timedelta(days=d, hours=1), 14,
                  "smoke check", "manual")
        for d in range(14, 0, -1):          # e2e-nightly: failing for the last two nights
            build("e2e-nightly", "main", f"{d:02d}n1", "failed" if d <= 2 else "succeeded", now - timedelta(days=d, hours=22), 35, "checkout flow", "schedule")

    if db.scalar(select(DiSecurityFinding.id).where(DiSecurityFinding.project_id == project_id).limit(1)) is None:
        rel = db.scalar(select(DiPeriod.id).where(DiPeriod.project_id == project_id, DiPeriod.kind == "release", DiPeriod.status != "closed")
                        .order_by(DiPeriod.starts_on).limit(1))
        src = SimpleNamespace(id="demo", name="Demonstration", defaults={"connector": {"repo": repo}})
        pipeline_security._dependabot(db, tenant_id, project_id, actor, src, _alerts({"repo": repo, "state": "all"}), True)
        scan = [pipeline_security._f("CVE-2023-44487", "HTTP/2 rapid reset can exhaust the server", "high", "container", "nghttp2-libs", "1.51.0-r1", "1.57.0-r0"),
                pipeline_security._f("CVE-2023-5363", "Wrong key or IV length in OpenSSL", "medium", "container", "libssl3", "3.1.2-r0", "3.1.4-r0"),
                pipeline_security._f("AWS-0086", "S3 bucket does not block public access", "low", "configuration", "infra/storage.tf")]
        pipeline_security.apply_findings(db, tenant_id, project_id, actor, "trivy", "learning-portal-api:2.4", scan, True, rel,
                                         (now - timedelta(days=10)).date())
        out["findings"] = db.query(DiSecurityFinding).filter(DiSecurityFinding.project_id == project_id).count()

    if db.scalar(select(DiTestSuite.id).where(DiTestSuite.project_id == project_id).limit(1)) is None:
        api = DiTestSuite(tenant_id=tenant_id, project_id=project_id, name="API regression", tool="jenkins", target="learning-portal/api-regression",
                          ref="main", environment="qa", kind="api", after_deploy=False, created_by=actor)
        ui = DiTestSuite(tenant_id=tenant_id, project_id=project_id, name="UI smoke", tool="github_actions", target=f"{repo}:ui-smoke.yml",
                         ref="main", environment="staging", kind="smoke", after_deploy=True, created_by=actor)
        db.add_all([api, ui])
        db.flush()
        out["suites"] = 2
        runs = [(api, 9, "passed", 42, {"passed": 212, "failed": 0, "skipped": 4}), (api, 5, "failed", 45, {"passed": 205, "failed": 7, "skipped": 4}),
                (api, 2, "failed", 44, {"passed": 208, "failed": 4, "skipped": 4}), (ui, 6, "passed", 12, {"passed": 38, "failed": 0, "skipped": 0}),
                (ui, 1, "passed", 11, {"passed": 38, "failed": 0, "skipped": 0})]
        for s, ago, status, mins, totals in runs:
            at = now - timedelta(days=ago, hours=2)
            db.add(DiTestJob(tenant_id=tenant_id, project_id=project_id, suite_id=s.id, trigger="manual" if s is api else "after_deploy", status=status,
                             environment=s.environment, version=f"2.4.{10 - ago}", totals={**totals, "total": sum(totals.values())},
                             url=f"https://ci.example.invalid/{s.name.lower().replace(' ', '-')}/{ago}", mock=True, requested_by=actor,
                             requested_at=at, finished_at=at + timedelta(minutes=mins), note="Demonstration run."))
            out["jobs"] += 1
        db.add(DiTestJob(tenant_id=tenant_id, project_id=project_id, suite_id=ui.id, trigger="after_deploy", status="requested", environment="staging",
                         version="2.4.10", requested_by=actor, requested_at=now - timedelta(hours=3), note="Requested by the deployment of 2.4.10 to staging."))
        out["jobs"] += 1
    db.flush()
    return out
