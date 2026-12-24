# Agile process intelligence: the complete cycle

This page follows one piece of work through the whole cycle, and says for each step who does it, where in the platform, how the record arrives and what the platform checks. The cycle has three products in this order:

1. **Requirement Intelligence**: before development. Requirements are captured in meetings and read from Jira, Confluence and files; the business, product and functional requirements (**BRD**, **PRD**, **FRS**) are written from them, approved, and turned into the backlog.
2. **Delivery Intelligence**: during development. Planning, sprints, code, tests, deployments, releases and production, all linked to the stories.
3. **Documentation Pipeline**: after development. What was built is documented from the code (**SRS**, **HLD**, **LLD**, API documentation), and the **GAP analysis** compares it with the requirements.

Production problems, code changes and the lessons of each sprint then go back to the requirements.

Agile process intelligence is not one screen. It is what you get when every step is recorded against the same requirement and story. Then the platform answers questions from real records, such as *"Which requirements have no story?"*, *"Which stories are likely to spill over?"* or *"Which release introduced the most production issues?"*, instead of from a dashboard someone maintains by hand. Delivery → **Agile process** brings the retrospective, the maturity assessment and the measures of the process together.

## The cycle at a glance

```mermaid
flowchart LR
  RI["1 · Requirement Intelligence<br/>BRD, PRD, FRS, backlog"] --> DI["2 · Delivery<br/>backlog, releases, sprints"]
  DI --> EI["3 · Engineering<br/>branch, commits, PR, review"]
  EI --> QA["4 · Build and test"]
  QA --> DR["5 · DevOps and release"]
  DR --> DOC["6 · Documentation Pipeline<br/>SRS, HLD, LLD, GAP"]
  DR --> PI["7 · Production<br/>monitoring, incidents"]
  PI -.->|"defects, lessons, new needs"| RI
  DOC -.->|"gaps against the requirements"| RI
```

| Phase | Where in the platform | Main roles |
|---|---|---|
| 1. Requirement Intelligence | **Requirement Intelligence** (top switch); Delivery → **Requirements** | Product owner, business analyst |
| 2. Delivery | Delivery → **Work**, **Plan**, **Team**, **Overview** | Project manager, scrum master, delivery manager |
| 3. Engineering | Delivery → **Engineering Intelligence** | Developers, reviewers |
| 4. Build and test | Delivery → **DevOps and release** (builds), **Quality and testing**, **Engineering Intelligence** (Test automation) | QA lead, testers, DevOps |
| 5. DevOps and release | Delivery → **DevOps and release** | DevOps, release manager |
| 6. Documentation of what was built | **Documentation Pipeline** (top switch) | Documentation lead, architect, reviewers |
| 7. Production | Delivery → **Production and incidents** | Operations, SRE |
| Learning from the cycle | Delivery → **Agile process** | Scrum master, delivery manager, management |

The tabs of Delivery follow the same order: Overview, Requirements, Work, Plan, Team, Engineering Intelligence, Quality and testing, DevOps and release, Production and incidents, Agile process; then Reports, Meetings, Decisions, Workflows, Finance, Import and Settings.

## The chain of records

Every requirement has an id (for example `REQ-PAY-F-003`) and every story a key (for example `DDMD-12`). A story made from a requirement keeps the requirement's id, and code, tests, builds, deployments and incidents name the story. That is what connects the parts.

```mermaid
flowchart TB
  P["Project"] --> E["Feature / epic"] --> R["Requirements<br/>BRD, PRD, FRS"]
  M["Meetings<br/>workshops, client calls"] --> R
  R --> S["User story<br/>DDMD-12, from REQ-PAY-F-003"]
  S --> SP["Release and sprint"] --> DEV["Developer"] --> B["Git branch"] --> C["Commits"] --> PR["Pull request"] --> CR["Code review"]
  CR --> BU["Build pipeline"] --> T["Test execution"] --> DP["Deployment"] --> RL["Release"] --> PRD["Production"] --> I["Incident"]
  RL --> D["Documents of what was built<br/>SRS, HLD, LLD, API, GAP"]
  I -.->|"defect, after approval"| S
  D -.->|"gaps"| R
```

| Link in the chain | Where it lives | How the record arrives | What ties it to the next one |
|---|---|---|---|
| Project, feature or epic | Requirement Intelligence (features); Delivery → **Work** | Jira, Confluence, files | The feature's Jira key |
| Requirements, BRD, PRD, FRS | **Requirement Intelligence** | Extracted from Jira, Confluence, files and meeting notes; approved in stage 8 (Approve the requirements); documents signed off in stage 10 | Requirement ids |
| Story | Delivery → **Work**, **Requirements** | Made from approved requirements (after approval), created by hand, or imported from Jira, Azure DevOps or a spreadsheet | The requirement id, its key and its epic |
| Release, sprint | Delivery → **Plan** | Planned in the platform, or imported | The release and sprint of the item |
| Developer | Delivery → **Team**, **Work** | People of the project, assignee of the item | Assignee |
| Branch, commits, pull request, code review | Delivery → **Engineering Intelligence** | Import → Connectors: **GitHub code**, **GitLab code**, **Bitbucket code** | The story key in the branch name, commit message or PR title |
| Build pipeline | Delivery → **DevOps and release** | Connectors for GitHub Actions, Jenkins and GitLab CI; container registry | The commit of the build |
| Test execution | Delivery → **Quality and testing**, **Engineering Intelligence** (Test automation) | Results by hand, JUnit XML or report uploads (Playwright, Cypress, Selenium, Newman, JMeter, k6), BrowserStack | The story a test case covers |
| Deployment, release | Delivery → **DevOps and release** | CI/CD connectors, `POST …/deployments/record`, Kubernetes, Argo CD; releases planned in the platform | Commit, artifact, version; stories of the release |
| Documents of what was built | **Documentation Pipeline** | Written from the requirements and the code, approved at the gates | Jira keys and the code evidence each section cites |
| Production, incident | Delivery → **Production and incidents** | Datadog, Prometheus, Grafana, Sentry, PagerDuty, ServiceNow, alert webhook | Correlated: deployment → commits and PRs → stories |

## Before you start: set up once

1. **One project for all three products.** Requirement Intelligence, Delivery Intelligence and the Documentation Pipeline work on the same project, with the same people and the same Jira.
2. **Switch the modules on.** Delivery → **Settings → Modules**. For the whole cycle switch on the Delivery core, Requirement readiness, QA, Release, CI/CD, the Engineering Intelligence modules, DevOps and release, Monitoring with Incidents and Production defects, and Retrospective. An organisation administrator can switch them on for every project under **Organisation → Delivery**.
3. **Connect your tools.** For requirements and documents: Jira, Confluence and, for the Documentation Pipeline, the code repositories. In Delivery → **Import → Connectors**: Jira, your Git host, your CI/CD, your registry or Kubernetes, your monitoring and incident tools. Every connector only reads. Without credentials it shows demonstration data marked *mock*.
4. **Agree the naming rule with the team:** every branch, commit message or pull request title names its story key, for example `feature/DDMD-12-login` or `DDMD-12: validate the token`. This one habit makes the whole chain work. Code intelligence lists changes that name no story.
5. **Give the roles.** The project's **Settings** in the top menu → **People and roles**: product owner and reviewers for requirements and documents; delivery manager, project manager, team member, QA lead and release manager for Delivery. Approvals need a different person from the one who proposed.

## Phase 1. Requirement Intelligence

The cycle starts with the product: what should be built and why. Nothing is planned until its requirements are agreed.

```mermaid
flowchart TB
  subgraph INP["Inputs"]
    direction LR
    M["Meetings<br/>notes, Teams transcripts"]
    J["Jira<br/>epics, features, issues"]
    C["Confluence pages<br/>existing PRD, BRD"]
    F["Files<br/>Word, PDF, scans"]
  end
  subgraph RUN["Requirement run: 11 stages"]
    direction LR
    S1["1-4 · Start, scope,<br/>documents, inputs"] --> G5{{"5 · Approve<br/>the inputs"}}
    G5 --> S6["6-7 · Read the inputs,<br/>consolidate"]
    S6 --> G8{{"8 · Approve the<br/>requirements"}}
  end
  subgraph OUT["Documents and hand-over"]
    direction LR
    S9["9 · Write and check<br/>BRD, PRD, FRS"] --> G10{{"10 · Sign off<br/>the documents"}}
    G10 --> S11["11 · Hand over<br/>preview, publish, to Delivery"]
  end
  INP --> S1
  G8 --> S9
  LM[("Local model<br/>on your server")] -.-> S6
  LM -.-> S9
  S11 --> BL["Delivery backlog<br/>proposed, then approved"]
  S11 --> DS["Docs site (optional)"]
  S11 -.->|"11d · inputs change"| S6
```

*The inputs at the top; then the stages of a requirement run, with its three approvals (the six-sided shapes); what it hands over at the bottom. Only the reading and the writing use the model, which runs on your own server. Every requirement keeps the source it came from.*

### Step 1. Capture requirements in meetings

**Who:** product owner, business analyst. **Where:** **Requirement Intelligence → Meetings** (recording uses Delivery's meeting notes, so the Meetings module must be on).

![Requirement Intelligence, Meetings, with a discovery workshop and what was found in it](img/rq-meetings.webp)

- **1** records a meeting. **2** is a requirement found in the notes, with its priority, its type, its line and its acceptance criterion. **3** lists the open questions.

1. Record each discovery workshop, client call or refinement session: type or paste the notes, or upload the Microsoft Teams transcript (.vtt).
2. Write requirements so the rules can find them, one per line:
   - `Requirement:`, `Need:`, or `The system shall …`
   - `Must:`, `Should:`, `Could:`, `Won't:` (sets the MoSCoW priority)
   - `As a … I want … so that …` (a user story)
   - `AC:` or `Acceptance:` (an acceptance criterion of the line before)
   - `Q:` or `Open question:` (an open question)
3. The meeting page lists each requirement line with its priority, type, speaker and line number, and the open questions. No model is needed.

### Step 2. Features and their sources

**Who:** product owner. **Where:** **Requirement Intelligence** in the top switch → **New requirement run**.

![Requirement Intelligence in the top switch, with New requirement run and Meetings for each project](img/rq-home.webp)

- **1** opens Requirement Intelligence. **2** starts a requirement run for the project. **3** opens its meetings.

A requirement run has 11 stages, named the way a product team works. A stage with several steps shows them as 2a, 2b and so on, under the stage's name. In the list of steps such a stage opens and closes like a submenu (▸ / ▾): its heading shows how many of its steps are done, and it opens by itself while it holds the step you are on or work to do. The step you are on is highlighted with a bar at the left and its title in blue. It uses the same engine, checks and approvals as the Documentation Pipeline, without the steps that read code.

| Stage | What happens | Who |
|---|---|---|
| **1. Start** | The project and the readiness check of Jira, Confluence and the model | Product owner |
| **2. Choose the scope** | **2a** choose the product areas (features or epics, from Jira or pasted), **2b** confirm them (duplicates, which Jira issue is meant), **2c** new or updated requirements for each area | Product owner |
| **3. Choose the documents** | BRD, PRD and FRS; the overview and key links are optional | Product owner |
| **4. Gather the inputs** | Meeting notes, files, Confluence pages and Jira issues. No code is needed | Product owner, business analyst |
| **5. Approve the inputs** | Approval: the inputs are fixed, so everybody knows what the requirements come from | Product owner |
| **6. Read the inputs** | Every input is read, also scanned pages, and divided into parts that can be quoted | The platform |
| **7. Consolidate the requirements** | The requirements with their sources, contradictions and open questions | The platform, then the business analyst |
| **? Clarify open questions** | Between 7 and 8: the answer to each open question, who gave it, when and how. An answer can add a requirement | Business analyst |
| **8. Approve the requirements** | Approval: accept, change or reject each requirement and settle each contradiction | Product owner |
| **9. Write and check** | **9a** write the BRD, PRD and FRS, **9b** check them | The platform |
| **10. Sign off the documents** | Approval: each document is approved, sent back with a comment or rejected | Stakeholders |
| **11. Hand over** | **11a** preview and **11b** publish (both optional: *Finish without publishing* passes them), **11c** hand over to Delivery: propose the backlog, download the report, **11d** watch the inputs for changes | Product owner |

![A requirement run: 11 stages, with steps inside Choose the scope, Write and check and Hand over](img/rq-stages.webp)

*1. A stage with steps inside it (Choose the scope: 2a to 2c). 2. An approval stage. 3. Hand over: optional preview and publish, then the hand-over to Delivery. The step marked **?**, Clarify open questions, comes after step 7.*

1. **Stages 1 to 3:** choose the project, the product areas (Jira epics or features, or pasted) and the documents.
2. **Stage 4:** say where the information is: the Jira issues, Confluence pages (for example an existing PRD or BRD page), attachments, files and **meetings**. Under **Meetings**, tick the meetings to use, for all product areas or for one.
3. **Stage 5, Approve the inputs:** a person approves them.

### Step 3. Requirement analysis

**Who:** product owner, business analyst. **Where:** Requirement Intelligence, stages 6 to 8, up to **8. Approve the requirements**.

1. The platform reads the sources and builds the requirement inventory: business, functional and non-functional requirements and constraints, each with an id, acceptance criteria and the place it comes from. A requirement heard in a meeting cites the meeting, its date and line.
2. It shows **contradictions** between sources (for example a meeting against a Jira story) and **open questions**, including those asked in meetings: decide which source is correct.
3. **Clarify open questions** (the **?** below stage 7 in the list of steps) lists every open question with *N open, M answered*. Ask the stakeholders, then for each question click **Answer**:
   - write **the answer**, **Answered by** (name and role), **How** (meeting, email, call, chat, document) and **On** (the date);
   - or choose **Not needed** and say why;
   - tick **The answer adds a requirement** to write it, with its type. It gets the next ID of the product area and waits in stage 8 like every other requirement; the product owner accepts or rejects it.

   ![Clarify open questions: one question answered by email, which adds a requirement, and one still open](img/rq-clarify.webp)

   **Change** and **Take the answer back** stay possible until the requirements are approved. The answers are kept when stage 7 runs again, and the requirements they added are added again. No model is asked. Unanswered questions do not stop the approval: stage 8 says how many are left, and they appear in the documents as open questions. The answered ones appear in the documents under *Answered before the requirements were approved*, with who answered, when and how.
4. **Accept**, **Reject** or **Edit** each requirement, then **Approve** in stage 8. Only approved requirements go further.

### Step 4. BRD, PRD and FRS

**Who:** product owner, business analyst, reviewers. **Where:** Requirement Intelligence, stages 9 and 10, up to **10. Sign off the documents**.

1. The platform writes the documents from the approved requirements only:
   - **BRD** (business requirements): goals, stakeholders, scope, business requirements, success measures, assumptions, constraints and risks;
   - **PRD** (product requirements): the problem, users, goals and non-goals, features with user stories, user journeys, the first release and open questions;
   - **FRS** (functional requirements): each function with its id, inputs, processing and outputs, business rules, acceptance criteria, non-functional requirements and the trace to BRD and PRD.
2. A check confirms that the FRS lists every approved requirement.
3. Stakeholders read, correct and sign them off in stage 10. Publishing them on the docs site (11a and 11b) is optional; **11c, Hand over to Delivery** has the button **Propose the Delivery backlog**, which opens the next step. Once the backlog is in Delivery, the button says **Open the backlog in Delivery** and the line above it how many approved requirements have a story. The document names in the list of 11c open each document.
4. **Changed after discussion, in yellow.** In the requirement review (stage 8), in Clarify open questions and in the documents, a yellow background marks what changed after a discussion: requirements reworded or added by the reviewer, questions answered and contradictions decided. Above the BRD, PRD and FRS (and the SRS), the box **What changed after discussion** lists each of them: the wording before and now, who changed it and why, and for an answered question who answered, when and how. It reads the run's records, so it also explains documents written before.

   ![A BRD in the side panel: What changed after discussion lists a requirement added from an answer, a reworded one with its earlier wording, and the answered question](img/rq-discussion.webp)

### Step 5. From requirements to the backlog

**Who:** product owner proposes; a delivery manager or project manager approves. **Where:** Delivery → **Requirements**.

![Delivery, Requirements, with the link to Requirement Intelligence and the requirements found in meetings](img/ag-requirements.webp)

- **1** opens Requirement Intelligence. **2** counts the requirement lines and open questions of the meetings. Below, the requirements are compared with the backlog.

1. **Propose backlog from requirements**: choose the requirement run and the kinds of requirement (functional by default). The proposal shows one epic per feature and one story per requirement, with its acceptance criteria and requirement id. Requirements that already have a story are skipped.
2. Another person approves it in **Decisions**. Only then are the epics and stories created.
3. The **Requirements** tab then shows requirements without a story and stories without a requirement, and **Requirement readiness** checks each story against the definition of ready: description, acceptance criteria, estimate, priority, assignee, epic, dependencies, linked test cases and size.

**Ask:** *"Which requirements have no story?"*, *"Which requirements are not ready for development?"*

## Phase 2. Delivery

Ready stories become a plan: estimated, ordered, staffed and tracked.

### Step 6. Backlog: estimates and dependencies

**Who:** project manager, team. **Where:** Delivery → **Work** and **Plan**.

1. Estimate the stories (hours, story points or a T-shirt size). The platform suggests an estimate from similar finished items.
2. Record dependencies between stories, teams and services.

**The platform checks:** data health (items without an estimate, owner or epic); **Dependency intelligence** (stories that wait on later or blocked work).

**Ask:** *"Which stories depend on another team?"*

### Step 7. Release and sprint planning

**Who:** project manager, scrum master. **Where:** Delivery → **Plan** and **Team**.

1. Plan the quarter, the releases and the sprints with their dates and capacity.
2. Move ready stories into the sprint. Capacity, leave and holidays come from **Team**.
3. **Resource skill intelligence** shows whether the skills a story needs are free in the sprint.
4. Changes to an active sprint's scope go to **Decisions** for approval.

**The platform checks:** over-commitment against capacity; stories planned before what they depend on.

### Step 8. Track the sprint

**Who:** scrum master, delivery manager. **Where:** Delivery → **Overview** and **Plan** (burndown, forecast).

1. The burndown and burn-up show progress; the **Delivery forecast** shows how likely each date is.
2. Late and at-risk work, blocked items and risks are listed with their reasons.

**Ask:** *"Which stories are likely to spill over?"*

## Phase 3. Engineering

### Step 9. Developer picks up the story

**Who:** developer. **Where:** Delivery → **Engineering Intelligence** (Development assistance, Developer workbench).

1. The story is assigned to the developer.
2. **Development assistance** gives a story brief: the story and its acceptance criteria, its documents (HLD, LLD), the code it touches, a suggested approach and unit tests. The draft is written by a local model. The developer decides and writes the code.
3. **Developer workbench** shows one developer's open work, reviews waiting for them and their dependencies.

**Ask:** *"How do I implement DDMD-12?"*, *"Show the technical dependencies for my assigned story."*

### Step 10. Branch, commits and pull request

**Who:** developer. **Where:** the Git host; seen in **Engineering Intelligence** (Code intelligence, Repository intelligence).

1. Create a branch that names the story: `feature/DDMD-12-login`.
2. Commit with the key in the message.
3. Open a pull request with the key in the title.

![Engineering Intelligence, Code intelligence, with a story that is done but has no merged pull request](img/ag-engineering.webp)

- **1** opens Code intelligence. **2** is a story whose Jira status disagrees with the code.

**The platform shows** each story's ladder: *branch → commits → pull request → reviewed → merged*, and where the Jira status disagrees with the code (a story *done* with an open PR, or *in progress* for days with no branch). It also lists work across repositories and code changes that name no story.

**Ask:** *"Which stories in this sprint have no code yet?"*

### Step 11. Code review

**Who:** reviewers. **Where:** **Engineering Intelligence** (Code review intelligence, Pull request quality gate).

1. Reviewers review the pull request in the Git host.
2. SonarQube and Semgrep results come in through their connectors and uploads.

**The platform checks:** time to first review against `code.review_sla_hours`, required approvals, large pull requests, the quality gate and security findings, and whether a PR is ready to merge. Merging stays with the developer and the reviewers; the platform never merges.

**Ask:** *"Which pull requests wait for review?"*

## Phase 4. Build and test

### Step 12. Build pipeline

**Who:** CI/CD, automatically. **Where:** **DevOps and release** (CI/CD intelligence, Build intelligence).

1. The merge starts a build in GitHub Actions, Jenkins or GitLab CI.
2. The build and its image (from the container registry) are recorded with their commit.

**The platform shows** each build with its commit, the pull requests and stories behind it and its artifacts; success rate, duration and the DORA figures.

**Ask:** *"Which builds failed this week?"*

### Step 13. Test execution

**Who:** QA, automation. **Where:** **Quality and testing** and **Engineering Intelligence** (Test automation).

1. Test cases are linked to the stories they cover.
2. Results come in by hand, as JUnit XML, or as reports of Playwright, Cypress, Selenium, Newman, JMeter, k6 and BrowserStack.
3. A failed test can raise a defect under its story.

**The platform shows** the daily test progress of the sprint, regressions, flaky tests, load-test results and story coverage.

**Ask:** *"What is the actual testing progress of this sprint?"*

## Phase 5. DevOps and release

### Step 14. Deployment

**Who:** DevOps, release manager. **Where:** **DevOps and release** (Deployment intelligence, Service versions).

1. Before production, ask for a **deployment approval**. The platform works out the checks (release gates, security gate, tested in the previous environment, open incidents, failing tests). Another person approves it in **Decisions**.
2. Your pipeline asks the platform whether the deployment is allowed, then deploys and records it with the approval.
3. Kubernetes or Argo CD report which version runs in each environment.

**The platform shows** deployments per environment, failures and rollbacks, deployments without approval, and where QA, UAT and production run different versions. It never deploys or rolls back.

**Ask:** *"Which deployments failed today?"*, *"Is QA testing the same version as UAT?"*

### Step 15. Release

**Who:** release manager. **Where:** **DevOps and release** (Release readiness and notes, Release intelligence, Feature flags).

1. Choose the release and the target environment.
2. **Release readiness** gathers everything on one page: scope and stories, pull requests and commits, builds, test results, UAT sign-offs, security and quality checks, approvals and feature flags, and gives a verdict *ready* or *not ready* with the reasons.
3. **Download release notes**.

![DevOps and release, Release readiness, with the release, its verdict and the button to propose it](img/ag-devops.webp)

- **1** chooses the release. **2** is the verdict; the table below gives each gate with its result and the reason. **3** proposes the release in **Decisions** when it is ready.

**Ask:** *"Is release 2.4 ready for production?"*

## Phase 6. Documentation of what was built

### Step 16. SRS, HLD, LLD and GAP analysis

**Who:** documentation lead, architect, reviewers. **Where:** **Documentation Pipeline** in the top switch.

1. Run the pipeline on the features of the release. It reads Jira, Confluence and **the code**, and has a technical person approve what it found (Gate C).
2. It writes the documents of what was built: **SRS** (what it does), **HLD** and **LLD** (how it is built), API documentation, context diagrams, SDD and the user manual. Reviewers approve them, and they are published in the docs site and to Confluence if you choose.
3. **GAP analysis** compares the requirements with the code, and with the running portal when Playwright is used: what is missing, partial or not covered. Gaps go back to the product owner.
4. **Continuous documentation** keeps the documents current: each merged pull request is checked for its impact, and an update is proposed.

**Ask:** *"Has the architecture drifted from the approved HLD?"*, *"Which requirements have no test?"*

## Phase 7. Production

### Step 17. Production

**Who:** operations, SRE. **Where:** **Production and incidents** (Monitoring and alerts, Production monitoring).

1. Alerts arrive from Datadog, Prometheus or Grafana, by pull or by webhook. Errors arrive from Sentry.
2. The platform shows what is firing, alerts that started soon after a deployment, critical alerts with no incident, service targets and error budgets.

**Ask:** *"What is firing in production now?"*

### Step 18. Incident and root cause

**Who:** operations, the team. **Where:** **Production and incidents** (Incident intelligence, Root cause intelligence).

1. Incidents come from PagerDuty or ServiceNow, or the platform identifies them from production alerts.
2. **Correlation** links each incident to the deployment before it, the version, the build, the commits and pull requests since the previous deployment, their **stories** and epic, the release and change requests. Each link shows its rule and how sure it is.
3. **Root cause intelligence** ranks the suspects; a person confirms the cause.

![Production and incidents, Incident intelligence, with an incident that began soon after a deployment](img/ag-production.webp)

- **1** opens Incident intelligence. **2** is an incident that began 40 minutes after a deployment, with the story that the deployment carried.

**Ask:** *"Which deployment is behind INC-12?"*, *"What caused the last incident?"*

## Closing the loop: back to Requirement Intelligence

Every phase feeds back into the first one. Production problems, code changes and the lessons of each sprint become corrected requirements, updated documents and new stories.

```mermaid
flowchart LR
  I["Incident"] --> B["Correlated with release,<br/>commit, PR, service, story"] --> C["Root cause"] --> D["Defect proposal"] --> E["Approval in Decisions"] --> F["Bug in Delivery;<br/>Jira, ServiceNow"] --> G["Planned in a sprint"]
  PR["Merged pull request"] --> H["Impact on requirements<br/>and documents"] --> J["Update proposal, approval"] --> K["SRS, HLD, LLD updated"]
  RT["Retrospective, production quality"] --> L["Actions and new needs"] --> M["Requirements and stories"]
```

### From production back to the backlog

1. Under the incident, **Propose a defect**. The title, priority, service, release, the stories that caused it and the evidence are filled in.
2. Someone with *Approve delivery decisions*, not the person who proposed it, approves it in **Decisions**.
3. The bug is created in Delivery, marked *found in production*, linked to the release and the stories. As the project's settings say, it is also written to Jira and ServiceNow.
4. The bug is planned into a sprint like any other item: **Step 7** again. If the incident shows that a requirement was wrong or missing, the product owner corrects it in Requirement Intelligence: **Step 3** again.


### From code back to the documents and the requirements

When a pull request is merged, the Documentation Pipeline's **Continuous documentation** works out which requirements, APIs, data models, diagrams and documents it affects, and proposes an update. After approval it starts an update run, and the documents go through review and publishing again. **Architecture drift** compares the running code with the approved HLD. New endpoints that no requirement covers are flagged, and the SRS is proposed for an update.

### From the sprint to the next sprint: Agile process

Delivery → **Agile process** → **Automated retrospective**. Choose the sprint. From the records, compared with the sprint before, it shows:

| What | From |
|---|---|
| Done share and carried-over work | Items of the sprint |
| Unplanned work and scope removed | Items added or moved during the sprint |
| Estimate against actual | Logged hours against estimates |
| Time blocked, in review and in QA | The history of status changes |
| Review wait | Pull requests of the sprint |
| Build failure rate | Builds of the sprint |
| Defects and escaped defects | Bugs of the sprint, and production incidents of its releases or naming its stories |
| Test pass rate | Test runs of the sprint |

![The automated retrospective of a sprint](img/ag-retro.webp)

1. **Period**: the sprint. *Default* is the last closed sprint.
2. The figures of the sprint, each compared with the sprint before.
3. **What went well**, with the evidence for each point.
4. **What slowed us down**, ranked by the days lost.
5. **Try next sprint**: what to change. **Download report** gives the whole retrospective in Markdown.

With *propose*, the actions go into **Decisions**.

### Measuring the process: production quality and maturity

- **Production and incidents → Production quality**: the release with the most production issues, services with recurring incidents, effort spent on production defects, defect leakage per feature and MTTR.
- **Engineering Intelligence → Engineering productivity**: cycle time, rework and build failure rate. These measure the process, never individual developers; the platform declines to rank people.
- Delivery → **Agile process** → **Delivery maturity**: levels 1–5 per dimension, suggested from the records (items estimated, capacity set, baselines frozen, releases checked against gates, automated tests and deployments recorded). Scores are kept, so later assessments show progress. **Organisation → Delivery** compares maturity across projects.

## Who does what

| Role | Main steps | A question to ask |
|---|---|---|
| Product owner, business analyst | 1–5, gaps from 16 | *"Which requirements have no story?"* |
| Project manager, scrum master | 5 (approve), 6–8, Agile process | *"Which stories are likely to spill over?"* |
| Developer | 9–11 | *"Show the technical dependencies for my assigned story."* |
| QA lead | 13, 15 | *"What is the actual testing progress of this sprint?"* |
| DevOps, release manager | 12, 14, 15 | *"Which deployments failed today?"* |
| Architect, documentation lead | 11, 16 | *"Has the architecture drifted from the approved HLD?"* |
| Operations | 17, 18, defects | *"Which microservices have recurring incidents?"* |
| Engineering manager, management | Agile process, production quality | *"What is the MTTR for each project?"* |

The assistant answers each person only from what their role may see.

## What people decide, and what the platform never does

The platform reads, links, checks and proposes. People decide. Requirements are approved at Gate B (stage 8 of a requirement run) and their documents at Gate D (stage 10). These always wait for a person in **Decisions**, and the proposer cannot approve their own: stories made from requirements, scope changes, estimate changes, deployment approvals, defects from incidents, documentation updates, write-backs to Jira and ServiceNow, and publishing reports.

The platform never commits, merges, deploys, rolls back or switches a feature flag. Its insights use rules, not a model; drafts such as a story brief use a local model only.

## What is not there yet

- **One story timeline.** Each link of the chain is visible in its own screen today. A single page showing one story's whole path, from requirement to incident, is planned.
- **One engineering health score** across delivery, quality, DevOps and production, per project and for the organisation.
- **Retrospective actions followed up** to the next sprints, and whether they helped.
- **Xray and Zephyr** for test management, **Slack**, and **Figma** and **Miro**.
- The integrations have been built and tested with demonstration data. Try each one with a test account of your own before relying on it.
