# Delivery Intelligence: progress of phases 2 to 6

State: 19 December 2026. Phase 1 is in [progress-phase-1.md](progress-phase-1.md); the full list of done and pending is in [plan-and-status.md](plan-and-status.md).

## Summary

All 30 phase points are built at a **basic level**; point 30 (knowledge questions and copilot) through the one shared assistant on 19 December 2026. Basic level means:

- every record can be added, viewed, edited and deleted or archived;
- every change that matters goes through the Decision and Approval Register;
- everything is configurable through inherited settings;
- figures are computed by rules, with no language model.

The advanced level comes after the user has checked the flow.

| Point | Status |
|---|---|
| 1–21 | Done earlier (foundation, work, hierarchy, estimation, calibration, import, forecast, CRUD) |
| 22. Jira as a source, templates, effort import, hub-owned fields and conflicts | Done |
| 23. Team, availability and capacity | Done |
| 24. Sizing versions, baselines, trends, scope change impact, what-if | Done |
| 25. QA: test cases, results, JUnit, defects | Done |
| 26. Release: UAT, SonarQube, deployments, gates, release approval | Done |
| 27. Meetings and Teams, reports, workflow designer | Done |
| 28. Maturity assessment | Done |
| 29. Portfolio, finance, integration marketplace | Done |
| 30. Knowledge questions and copilot | Done through the shared assistant (`docs/assistant/01-built-and-status.md`) |

## Files

Backend (`backend/app/delivery`):

- **New files**: `api_more.py`, `sizing.py`, `capacity.py`, `qa.py`, `meetings.py`, `reports.py`, `maturity.py`, `finance.py`, `portfolio.py`, `jira_source.py`.
- **Changed files**:
  - `imports.py`: effort import, templates and hub-owned fields.
  - `api.py`: scope impact and sizing versions.
  - `agents/estimation.py`: versions on calibration.
  - `agents/forecast.py`: what-if.
  - `modules.py`: modules set to available.
  - `demo.py`: richer demo data.
  - `app/roles.py`: the permissions `qa_work`, `finance_view` and `finance_manage`.

Frontend (`frontend/src/delivery`):

- **New files**: `Team.tsx`, `Quality.tsx`, `Meetings.tsx`, `Reports.tsx`, `Finance.tsx`, `OrgExtras.tsx` (portfolio, workflow designer, integrations, rates) and `common.tsx`.
- **Changed files**: `DeliveryPage.tsx` (new tabs), `Import.tsx` (templates, Jira, effort, conflicts), `Decisions.tsx` (impact), `DeliveryAdmin.tsx` and `client.ts`.

## Database

Migration `0030_delivery_phases_3_to_6` adds 13 tables:

- `di_sizing_versions`, `di_baselines`
- `di_people`, `di_availability`
- `di_test_cases`, `di_test_runs`, `di_uat_signoffs`
- `di_quality_measures`, `di_deployments`
- `di_meetings`, `di_reports`
- `di_maturity_assessments`, `di_rates`

The migration only adds tables, and it is applied by itself when the app starts.

## New actions in the register

| Action | Who approves | Notes |
|---|---|---|
| `sizing.restore` | Estimation approver | Always needs approval |
| `baseline.freeze` | Delivery approver | |
| `release.approve` | Release approver | Critical; always needs approval; stale if the gates change |
| `meeting.actions` | Delivery work | Turns meeting actions into tasks |
| `report.approve` | Delivery approver | Stale if the report text changes |
| `import.effort` | Import right | Adds effort from a sheet |

## Tests

- `tests/test_delivery_import.py`: 7 tests.
- `tests/test_delivery_phases.py`: 9 tests. They cover:
  - sizing restore, baselines, trends, scope impact and what-if;
  - capacity;
  - QA, JUnit, UAT, gates and release approval;
  - meetings and reports;
  - maturity, finance, portfolio and integrations;
  - Jira with hub-owned fields;
  - templates and effort import.
- `tests/test_roles.py` was extended for the new permissions and the module check `_gate`.
- The frontend type check (`tsc`) and the build pass.
- Every new tab was opened in a browser with the demo accounts, without errors.

## Limits of the basic level

Since 20 December 2026 the last seven rows of this table are built (SonarQube and CI/CD pulls on a schedule, the what-if screen, holiday calendars, charts and the dashboard, sizing tables per kind and team, Confluence publishing, and connectors for Azure DevOps, GitHub Issues and ServiceNow): see `plan-and-status.md` and `../final-report.md`.

| Today | Advanced level |
|---|---|
| Meeting items are found by fixed words (Action, Decision, Risk) | A local model reads the notes and suggests owners and dates |
| Reports are written from templates | A local model improves the text; the figures stay checked |
| SonarQube and CI/CD come in by upload or by hand | Live pulls on a schedule |
| What-if exists only as API parameters | A what-if screen |
| Days off are entered by hand | Holiday calendars per location |
| Maturity levels are suggested from a few figures | More evidence and comparison across projects |
| Figures are shown in tables | Charts and a project dashboard |
| One sizing table per project | Tables per kind of work and per team |
| Confluence, Azure DevOps, GitHub Issues and ServiceNow are listed as planned | Connectors for them |
