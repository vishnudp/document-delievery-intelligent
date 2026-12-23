"""The modules of Delivery Intelligence, and the five separate questions before one of them may do anything:

1. Is it built and switched on for this installation?  (status "available", Settings.delivery_intelligence)
2. Is it in the organisation's plan?                   (app/delivery/entitlements.py)
3. Is it switched on for the organisation, business unit or project?  (config key module.<key>.enabled)
4. May this person use it?                             (permissions, app/roles.py)
5. Is the workflow active?                             (app/delivery/workflows.py)

`state` answers 1 to 3 with the reason, so that a screen, a job and a scheduled trigger all refuse in the same way.
A module that is only planned can never be switched on: it says which phase builds it.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session


@dataclass(frozen=True)
class Module:
    key: str
    title: str
    description: str
    status: str                      # available | planned
    phase: int
    depends_on: tuple[str, ...] = ()


MODULES: list[Module] = [
    Module("delivery", "Delivery core", "Native project management, the Project Data Hub, the decision register and data health", "available", 1),
    Module("spreadsheets", "Spreadsheet projects", "Excel and CSV as a continuous source, with mappings, validation and sync", "available", 2, ("delivery",)),
    Module("ticketing", "Ticketing integration", "Jira and other ticketing tools as a source", "available", 2, ("delivery",)),
    Module("estimation", "Estimation intelligence", "T-shirt sizing, estimate versus actual, quarter closure and calibration", "available", 3, ("delivery",)),
    Module("forecasting", "Delivery forecasting", "Forecasts, capacity, scope changes and what-if", "available", 3, ("delivery",)),
    Module("qa", "QA and testing", "Test cases, executions, defects and traceability", "available", 4, ("delivery",)),
    Module("uat", "UAT management", "UAT scope, stakeholders and sign-off", "available", 4, ("qa",)),
    Module("automation_testing", "Automation testing", "Results of Playwright, Selenium, Cypress, Newman", "available", 4, ("qa",)),
    Module("release", "Release management", "Environments, quality gates and release approval", "available", 4, ("delivery",)),
    Module("sonarqube", "SonarQube", "Code quality from SonarQube or SonarCloud", "available", 4, ("release",)),
    Module("cicd", "CI/CD", "Builds and deployments", "available", 4, ("release",)),
    Module("meetings", "Meeting intelligence", "Meeting notes, decisions and proposed action items; Microsoft Teams optional", "available", 5, ("delivery",)),
    Module("documents", "Delivery documents", "Reports written through the documentation pipeline", "available", 5, ("delivery",)),
    Module("portfolio", "Portfolio intelligence", "Across projects", "available", 6, ("delivery",)),
    Module("knowledge", "Project knowledge", "Questions answered from project records, with sources", "planned", 6, ("delivery",)),
    Module("copilot", "Delivery copilot", "A role-aware assistant; never acts by itself", "planned", 6, ("knowledge",)),
    Module("financial", "Financial intelligence", "Cost, budget and margin, behind its own permission", "available", 6, ("forecasting",)),
    # phase 7: engineering and operations (app/delivery/insights.py, app/delivery/intel/)
    Module("requirements", "Requirement readiness", "Checks that stories are complete enough before sprint planning (definition of ready)", "available", 7, ("delivery",)),
    Module("dependencies", "Dependency intelligence", "Cross-team and cross-service dependencies, chains, cycles and the ones that put dates at risk", "available", 7, ("delivery",)),
    Module("workbench", "Developer workbench", "One view for a developer: assigned stories, dependencies, code, builds, tests and documents", "available", 7, ("delivery",)),
    Module("code", "Code intelligence", "Pull requests, commits and branches linked to the stories they name", "available", 7, ("delivery",)),
    Module("code_review", "Code review intelligence", "Review turnaround, review quality and merge readiness", "available", 7, ("code",)),
    Module("test_orchestration", "Automated test orchestration", "Start automated test suites in CI and track what came of them", "available", 7, ("automation_testing",)),
    Module("security", "Security intelligence", "Vulnerabilities, vulnerable dependencies and the security gate", "available", 7, ("release",)),
    Module("cicd_insights", "CI/CD intelligence", "Builds, failures, pipeline durations and the four DORA figures", "available", 7, ("cicd",)),
    Module("environments", "Environment management", "Development, QA, UAT, staging and production: versions, drift, health and reservations", "available", 7, ("release",)),
    Module("release_insights", "Release intelligence", "Release plan, change impact, rollback and deployment history", "available", 7, ("release",)),
    Module("monitoring", "Production monitoring", "Production incidents, errors and performance against targets", "available", 7, ("release",)),
    Module("root_cause", "Root cause intelligence", "Incidents connected to the releases, deployments, code changes and stories behind them", "available", 7, ("monitoring",)),
    Module("tech_debt", "Technical debt intelligence", "Measures technical debt and puts it in order of what to pay back first", "available", 7, ("delivery",)),
    Module("retrospective", "Automated retrospective", "Process bottlenecks of a sprint and what to improve, from the records", "available", 7, ("delivery",)),
    Module("skills", "Resource skill intelligence", "Matches the skills work needs with the people who have them and their free capacity", "available", 7, ("forecasting",)),
    # Engineering Intelligence (app/delivery/intel/engineering.py): what the code, the reviews, the tests and the process actually show
    Module("repository", "Repository intelligence", "Branches, commits and pull requests of GitHub, GitLab and Bitbucket against each story's status: evidence of progress", "available", 7, ("code",)),
    Module("dev_assist", "Development assistance", "A brief for each assigned story: its documents, the code it touches, an approach and unit tests; local model drafts only", "available", 7, ("workbench",)),
    Module("test_automation", "Test automation intelligence", "Playwright, Cypress, Selenium, Newman, JMeter and BrowserStack results: regressions, flaky tests, load and defect evidence", "available", 7, ("automation_testing",)),
    # DevOps and release (app/delivery/intel/devops.py): its own tab, with build, deployment, release and environment intelligence
    Module("builds", "Build intelligence", "Build history, success, duration, artifacts (Docker images, packages) and the commits and stories each build carries", "available", 7, ("cicd",)),
    Module("deployments", "Deployment intelligence", "Deployments per environment and service: approvals, success rate, failures and rollbacks", "available", 7, ("release",)),
    Module("service_versions", "Service versions", "The version of each microservice running in each environment, from deployments, Kubernetes and Argo CD", "available", 7, ("environments",)),
    Module("feature_flags", "Feature flags", "LaunchDarkly flags per environment, the stories behind them and the stale ones", "available", 7, ("release",)),
    # Production and incident intelligence (app/delivery/intel/production.py): the end of the loop, back to the stories
    Module("observability", "Monitoring and alerts", "Alerts and metrics of Datadog, Prometheus and Grafana, and which became incidents", "available", 7, ("monitoring",)),
    Module("incidents", "Incident intelligence", "Incidents from alerts, PagerDuty and ServiceNow, correlated with release, version, commit, pull request and story", "available", 7, ("monitoring",)),
    Module("production_defects", "Production defects", "Defect proposals from incidents, approved before they reach Delivery, Jira or ServiceNow; leakage, MTTR and effort on production defects", "available", 7, ("monitoring",)),
    Module("productivity", "Engineering productivity", "Cycle times, review delays, rework, build failures and defect introduction of the process, never of a person", "available", 7, ("code",)),
]
BY_KEY = {m.key: m for m in MODULES}


@dataclass(frozen=True)
class ModuleState:
    key: str
    on: bool
    reason: str          # why it is off, or "" when it is on


def state(db: Session, settings, tenant_id: str, project_id: str | None, key: str) -> ModuleState:
    from app.delivery import config, entitlements
    m = BY_KEY.get(key)
    if m is None:
        return ModuleState(key, False, "There is no such module.")
    if not getattr(settings, "delivery_intelligence", True):
        return ModuleState(key, False, "Delivery Intelligence is switched off for this installation.")
    if m.status != "available":
        return ModuleState(key, False, f"{m.title} is not built yet (phase {m.phase}).")
    if not entitlements.includes(db, tenant_id, key):
        return ModuleState(key, False, f"{m.title} is not in your organisation's plan.")
    v = config.resolve(db, tenant_id, project_id, f"module.{key}.enabled")
    if not v.value:
        where = {"platform": "for the platform", "tenant": "for the organisation", "business_unit": "for the business unit",
                 "project": "for this project"}.get(v.origin, "")
        return ModuleState(key, False, f"{m.title} is switched off {where}".strip() + ".")
    for d in m.depends_on:
        s = state(db, settings, tenant_id, project_id, d)
        if not s.on:
            return ModuleState(key, False, f"{m.title} needs {BY_KEY[d].title}: {s.reason}")
    return ModuleState(key, True, "")


def all_states(db: Session, settings, tenant_id: str, project_id: str | None) -> list[dict]:
    out = []
    for m in MODULES:
        s = state(db, settings, tenant_id, project_id, m.key)
        out.append({"key": m.key, "title": m.title, "description": m.description, "status": m.status, "phase": m.phase,
                    "depends_on": list(m.depends_on), "on": s.on, "reason": s.reason})
    return out
