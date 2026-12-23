# Delivery Intelligence: progress report, phase 1 (foundation)

Date: 18 December 2026. Plan: [00-assessment-and-plan.md](00-assessment-and-plan.md).

## What was built

| Item of phase 1 | State | Where |
|---|---|---|
| Module catalogue, with the five checks (installation, plan, toggle, permission, workflow) and a reason for each refusal | Built | `modules.py`, `entitlements.py`, `config.py` |
| Settings that inherit (platform → organisation → business unit → project → period → repository → environment → workflow), with origin, locks and type checks | Built | `config.py`, Settings tab, Organisation and Platform pages |
| Plans and entitlements, separate from toggles and permissions; starter plans basic, professional, enterprise | Built | `entitlements.py`, Platform, Delivery plans |
| Business units and departments, nested | Built | Organisation, Delivery |
| Project profile: operating model, methodology, client, vendor, dates, people | Built | Overview |
| Delivery roles and permissions in the existing role tables | Built | `app/roles.py` |
| Project Data Hub: periods (quarter, sprint, release, milestone, phase), work items, effort, dependencies, provenance table | Built | `work.py`, Work tab |
| Decision and Approval Register: propose, approve, change and approve, reject, defer, withdraw, outcome; manual, approval and auto policies; no self-approval by default; stale check | Built | `governance.py`, Decisions tab |
| Changes to an active period and closing a period only through the register | Built | `work.scope_change`, `period.close` |
| Agent contract and orchestrator (timeouts, retries, persisted runs, recovery after a restart, no duplicate proposals) | Built | `agents/base.py`, `orchestrator.py` |
| First agent: data health, deterministic, "insufficient data" below the minimum sample | Built | `agents/data_health.py` |
| Workflows as data (agent, condition, approval steps); built-in and the organisation's own; switch off per level | Built | `workflows.py`, Workflows tab |
| Audit of every step (`di.` events) | Built | shared `audit_events` |
| Separate documents and help for each vertical, and one diagram of both | Built | `docs/`, Help |

## Database changes

One migration, `0028_delivery_foundation`, adds 15 tables, all starting with `di_`. No existing table is changed. Removing the migration (`alembic downgrade 0027`) removes Delivery Intelligence and leaves the pipeline as it was.

## APIs

Three new groups of routes, only when `DELIVERY_INTELLIGENCE=true`:

- `/api/projects/{id}/delivery/...`: 28 routes for one project.
- `/api/organisation/delivery/...`: units, settings, workflows.
- `/api/platform/delivery/...`: plans, entitlements, settings.

The full list is in [lld.md](lld.md#api). No existing route changed.

## Tests

| Suite | Result |
|---|---|
| `tests/test_delivery_foundation.py` (new): off by default, plans, inheritance and locks, native work, isolation between organisations, change-and-approve, stale approvals, self-approval, policies, data health, workflows, the boundary between the verticals, the installation switch, quarter scope | 13 passed |
| `tests/test_roles.py` (changed): pipeline roles unchanged, delivery roles get only delivery rights | passed |
| Whole backend suite | 341 passed, none failed (23 minutes) |
| Frontend type check (`tsc -b`) and build | passed |

The screens were also checked in a browser with a demo project: overview, work, decisions (a change approved in a changed version and carried out), workflows, settings, organisation and platform pages, and the three Help pages.

## Limits

- Only the data health agent exists. Estimation, forecasts, QA, release and the other modules are in the catalogue as *planned* and cannot be switched on.
- No connectors yet: data is entered in the app. Spreadsheets and Jira come in phase 2.
- Workflows run when a person starts them; there is no schedule yet.
- No language model is used in phase 1. Later agents will use the existing model router with local models only.

## Next: phase 2 (Project Data Hub sources)

1. Spreadsheets (XLSX and CSV) as a continuous source: mapping templates, validation, preview, sync and reconciliation, with each row kept in `di_source_links`.
2. Jira as a source: issues, sprints, worklogs; field mapping; conflicts proposed in the register, not overwritten.
3. Data health over imported data, with conflicts and stale sources.
