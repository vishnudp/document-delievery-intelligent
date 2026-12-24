# The platform: three verticals on one foundation

State: 24 December 2026.

The application has three verticals. Each has its own documents, its own help in the app, and its own code. They share the foundation: organisations, people, roles, sign-in, audit, jobs and the model router.

| Vertical | What it does | Architecture | Help in the app | Code |
|---|---|---|---|---|
| **Documentation pipeline** | Turns approved sources (Jira, Confluence, code, Swagger, Postman, files) into reviewed documents in 19 steps with 5 approval gates, and publishes them | [documentation-pipeline/](documentation-pipeline/architecture.md) | Help, "Documentation pipeline" ([source](../frontend/src/guide/how-to-use.md)) | `backend/app/pipeline`, `backend/app/domain`, `frontend/src/stages` |
| **Requirement Intelligence** | Meeting notes, Word and PDF files, Confluence and Jira become an approved requirement baseline: contradictions decided, open questions clarified (answer, who, when, how), then the BRD, PRD and FRS, signed off and handed over to the Delivery backlog | [documentation-pipeline/](documentation-pipeline/architecture.md) (a run of kind *requirements*: steps 11 and 12 are passed over) | Help, "The complete cycle, step by step" ([source](../frontend/src/guide/agile-cycle.md)) | `backend/app/requirements`, `backend/app/pipeline`, `frontend/src/stages` |
| **Delivery Intelligence** | Project data from the platform, spreadsheets and tools in one model; estimation, delivery, QA and release intelligence; every consequential change decided by a person | [delivery-intelligence/](delivery-intelligence/README.md) | Help, "Delivery Intelligence" ([source](../frontend/src/guide/delivery/how-to-use.md)) | `backend/app/delivery`, `frontend/src/delivery` |

One assistant (chatbot) serves all three verticals and every step as a shared service: the **Ask** button on every page, for visitors and signed-in people. Design: [assistant/00-assessment-and-plan.md](assistant/00-assessment-and-plan.md). Built, status and pending: [assistant/01-built-and-status.md](assistant/01-built-and-status.md). User guide: Help, Assistant.

Report across all master prompts (what is done, tests, what is open): [final-report.md](final-report.md).

Each vertical can be used without the others. Delivery Intelligence is switched on per installation (`DELIVERY_INTELLIGENCE`), per organisation (its plan) and per project. With it off, the documentation pipeline is exactly as before.

## The three verticals together

![The three verticals on the shared foundation](platform-overview.svg)

The same diagram as text ([platform-overview.mmd](platform-overview.mmd)), so it can be changed and drawn again with `npx mmdc -i docs/platform-overview.mmd -o docs/platform-overview.svg` in `frontend`:

```mermaid
flowchart TB
  subgraph USERS["People, by role"]
    direction LR
    U0["Product owner, business analyst"]
    U1["Documentation lead, reviewers"]
    U2["Delivery manager, project manager,<br/>team member, QA lead, release manager"]
    U3["Administrators of the<br/>organisation and the platform"]
  end
  subgraph SRC["Sources (read only; live when credentials are set, else labelled mock data)"]
    direction LR
    S1["Jira, Confluence, GitHub,<br/>Swagger, Postman, Word, PDF, meeting notes"]
    S2["Spreadsheets, timesheets, SonarQube, CI/CD,<br/>Xray, Zephyr, Figma, Miro, ServiceNow, monitoring"]
  end
  subgraph V0["Vertical 1: Requirement Intelligence"]
    R1["Inputs and their approval"] --> R2["Consolidate the requirements:<br/>contradictions, open questions"] --> R3["Clarify open questions:<br/>answer, who, when, how"] --> R4["Requirement baseline<br/>(approval)"] --> R5["BRD, PRD, FRS,<br/>signed off"]
  end
  subgraph V2["Vertical 2: Delivery Intelligence"]
    D1["Project Data Hub: periods, work items,<br/>effort, tests, builds, deployments, incidents"] --> D2["Agents and rules: estimation, delivery,<br/>QA, release, engineering, production"]
    D2 -->|"proposals"| D3["Decision and Approval Register"]
    D4["Workflows: agent, condition<br/>and approval steps"] --> D2
    D3 -->|"approved actions only"| D1
    D5["Traceability hub: requirement → design → code<br/>→ build → test → deployment → production"]
    D1 --> D5
  end
  subgraph V1["Vertical 3: Documentation pipeline"]
    P1["19 steps, gates A to E"] --> P2["Requirements, code and API analysis"] --> P3["Documents with versions and diagrams"] --> P4["Docs site, Confluence, pull request"]
    P4 --> P5["Continuous documentation:<br/>change impact, update proposals"]
  end
  subgraph A["One shared assistant"]
    A1["Questions and actions for every part,<br/>within each person's permissions"]
  end
  subgraph F["Shared foundation"]
    direction LR
    F1["Organisations,<br/>business units, plans"]
    F2["Accounts, roles, permissions,<br/>guard before every request"]
    F3["Inherited settings<br/>with origin and locks"]
    F4["Audit, jobs, scheduler,<br/>Teams and Slack notices, signed webhooks"]
    F5["Model router with guard,<br/>local models only"]
  end
  U0 --> R1
  U1 --> P1
  U2 --> D1
  U3 --> F1
  S1 --> R1
  S1 --> P1
  S2 --> D1
  R5 -->|"backlog proposal, approved in the register"| D3
  R4 -.->|"requirement IDs"| D5
  D2 -.->|"reports through the DocumentRequest contract"| P3
  A1 -.-> V0
  A1 -.-> V2
  A1 -.-> V1
  P4 ~~~ F2
  D3 ~~~ F3
```

| Link between the verticals | How | State |
|---|---|---|
| Same project | A delivery project is a workspace of the pipeline: same people, roles and address | Built |
| Same foundation | Both verticals run on the shared foundation: every request of either passes the same guard, roles and audit | Built |
| Same rights | Delivery permissions are rows in the same role tables; documentation roles get no delivery rights by themselves | Built |
| Same audit | Both write `audit_events`; delivery actions start with `di.` | Built |
| Reports as documents | Delivery reports are written and approved in Delivery; sending them to the pipeline (Confluence) through one contract | Reports built; the hand-over is pending |
| Jira | The pipeline reads Jira for documents; Delivery reads issues, sprints and estimates through the same tool | Built |
| One assistant | Both verticals register capabilities in `app/assistant`; the assistant reads with the user's rights and sends changes to the Decision register | Built (basic level) |
| No coupling in code | Nothing in `app/pipeline` imports `app/delivery`; a test checks it | Built |
