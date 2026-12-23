"""Across projects (phase 6): the portfolio of an organisation, grouped by business unit, client and vendor, and the
marketplace of integrations.

A person sees the projects in which they may work on delivery; an administrator of the organisation sees all. Figures are the
latest stored results (data health, forecast); nothing is recalculated here, and the date of each figure is shown.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.delivery import config, modules
from app.delivery.models import DiAgentRun, DiBusinessUnit, DiDecision, DiProjectProfile, DiWorkItem
from app.models import Workspace
from app.roles import can


def _last(db: Session, project_id: str, agent: str) -> DiAgentRun | None:
    return db.scalar(select(DiAgentRun).where(DiAgentRun.project_id == project_id, DiAgentRun.agent == agent, DiAgentRun.status == "succeeded")
                     .order_by(DiAgentRun.created_at.desc()).limit(1))


def portfolio(db: Session, settings, tenant_id: str, user: str, admin: bool) -> dict:
    units = {u.id: u.name for u in db.scalars(select(DiBusinessUnit).where(DiBusinessUnit.tenant_id == tenant_id))}
    rows = []
    for ws in db.scalars(select(Workspace).where(Workspace.tenant_id == tenant_id).order_by(Workspace.name)):
        if not modules.state(db, settings, tenant_id, ws.id, "delivery").on:
            continue
        if not admin and "delivery_work" not in can(db, ws.id, user):
            continue
        prof = db.get(DiProjectProfile, ws.id)
        counts = dict(db.execute(select(DiWorkItem.status, func.count()).where(DiWorkItem.project_id == ws.id, DiWorkItem.archived.is_(False))
                                 .group_by(DiWorkItem.status)).all())
        total = sum(counts.values())
        open_dec = db.scalar(select(func.count()).select_from(DiDecision).where(DiDecision.project_id == ws.id, DiDecision.status.in_(("proposed", "recommended", "deferred")))) or 0
        health = _last(db, ws.id, "data_health")
        fc = _last(db, ws.id, "delivery_forecast")
        fh = next((m for m in ((fc.output or {}).get("metrics") or []) if m.get("key") == "forecast.health"), None) if fc else None
        rows.append({"id": ws.id, "name": ws.name, "business_unit": units.get(prof.business_unit_id) if prof else None,
                     "client": prof.client if prof else "", "vendor": prof.vendor if prof else "", "methodology": prof.methodology if prof else "",
                     "items": total, "done": counts.get("done", 0), "done_share": round(counts.get("done", 0) / total, 3) if total else None,
                     "open_decisions": open_dec,
                     "data_health": ((health.output or {}).get("metrics") or [{}])[0].get("value") if health else None,
                     "data_health_at": health.created_at.isoformat() if health else None,
                     "forecast": (fh or {}).get("inputs", {}).get("health") if fh else None, "forecast_likely": (fh or {}).get("inputs", {}).get("likely") if fh else None,
                     "forecast_at": fc.created_at.isoformat() if fc else None})
    def group(key):
        g: dict[str, dict] = {}
        for r in rows:
            k = r[key] or "–"
            x = g.setdefault(k, {"name": k, "projects": 0, "items": 0, "done": 0, "open_decisions": 0, "red": 0})
            x["projects"] += 1
            x["items"] += r["items"]
            x["done"] += r["done"]
            x["open_decisions"] += r["open_decisions"]
            x["red"] += r["forecast"] == "red"
        return sorted(g.values(), key=lambda x: x["name"])
    return {"projects": rows, "by_business_unit": group("business_unit"), "by_client": group("client"), "by_vendor": group("vendor")}


# ------------------------------------------------------------------ integration marketplace

CATALOG = [
    # key, title, what, module, how it connects, status
    ("spreadsheet", "Excel and CSV", "Work items from spreadsheets, re-uploaded as often as needed", "spreadsheets", "upload", "built"),
    ("jira", "Jira", "Issues, epics, sprints and estimates", "ticketing", "the project's Jira connection (Integrations)", "built"),
    ("junit", "JUnit XML (Playwright, Selenium, Cypress, pytest, Newman)", "Automated test results", "automation_testing", "upload", "built"),
    ("jira_tests", "Jira test cases and test-results sheets", "Daily test results for the test progress of a sprint", "qa",
     "Jira test issues pulled on a schedule (for example every morning), or the QA team's daily sheet uploaded", "built"),
    ("sonarqube", "SonarQube / SonarCloud", "Coverage, bugs, vulnerabilities, quality gate", "sonarqube", "API pull (on a schedule) or upload of the measures export", "built"),
    ("cicd", "CI/CD (GitHub Actions, Jenkins, GitLab)", "Deployments per environment", "cicd", "GitHub Actions runs, Jenkins builds and GitLab deployments pulled on a schedule, by hand, or by API call", "built"),
    ("hr_leave", "HR system (leave)", "Approved leave of the team, counted in sprint capacity", "forecasting", "API pull of approved time off (BambooHR style), or CSV upload", "built"),
    ("teams", "Microsoft Teams", "Transcripts of meetings; notices of decisions that wait", "meetings", "transcript upload; incoming webhook", "built"),
    ("confluence", "Confluence", "Delivery reports as pages", "documents", "through the documentation pipeline's Confluence connection, after approval", "built"),
    ("azure_devops", "Azure DevOps Boards", "Work items and iterations", "ticketing", "API pull (on a schedule), staged for approval", "built"),
    ("github_issues", "GitHub Issues and Projects", "Issues and project boards", "ticketing", "API pull (on a schedule), staged for approval", "built"),
    ("servicenow", "ServiceNow", "Incidents and changes for support projects", "ticketing", "API pull (on a schedule), staged for approval", "built"),
    # phase 7: engineering and operations (app/delivery/intel/)
    ("github_code", "GitHub pull requests and commits", "Code changes linked to the stories they name, review figures", "code",
     "API pull (on a schedule) or upload of a JSON export from any Git host", "built"),
    ("cicd_builds", "CI builds (GitHub Actions, Jenkins, GitLab)", "Every pipeline run: failures, durations, DORA figures", "cicd_insights",
     "the CI/CD connectors above, or upload of a JSON export", "built"),
    ("test_suites", "Test suites in CI", "Start automated test suites and receive their results", "test_orchestration",
     "GitHub Actions workflow_dispatch, Jenkins buildWithParameters or a GitLab pipeline; results by call-back or JUnit XML", "built"),
    ("dependabot", "GitHub Dependabot and security scanners", "Vulnerabilities and vulnerable dependencies", "security",
     "Dependabot alerts pulled on a schedule; Trivy, OWASP Dependency-Check, npm audit or SARIF reports uploaded", "built"),
    ("sentry", "Sentry", "Production error groups with their occurrences and users affected", "monitoring", "API pull (on a schedule)", "built"),
    ("servicenow_incidents", "ServiceNow incidents", "Production incidents with severity and times", "monitoring", "API pull (on a schedule)", "built"),
    ("service_measures", "Monitoring figures (Prometheus, Grafana, Datadog, New Relic…)", "Error rate, response time, availability", "monitoring",
     "pushed by API call from the monitoring tool", "built"),
]
config.register(config.Key("integrations.disabled", "Integrations the organisation does not allow", "list", [], ("platform", "tenant", "business_unit", "project"),
                           "Integrations"))


def marketplace(db: Session, settings, tenant_id: str, project_id: str | None) -> list[dict]:
    off = set(config.value(db, tenant_id, project_id, "integrations.disabled"))
    out = []
    for key, title, what, module, how, status in CATALOG:
        m = modules.state(db, settings, tenant_id, project_id, module) if project_id else None
        out.append({"key": key, "title": title, "what": what, "module": module, "how": how, "status": status, "allowed": key not in off,
                    "module_on": m.on if m else None, "module_reason": m.reason if m else None})
    return out
