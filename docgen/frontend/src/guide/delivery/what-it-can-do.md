# What Delivery Intelligence can do

Delivery Intelligence is the first half of a project's life cycle: **plan and deliver**. It keeps the delivery data of a project in one place: quarters, sprints, releases, work items, effort, tests, code, builds, environments, incidents, meetings and money. It checks how far that data can be trusted, forecasts when the work will be done, and turns what it finds into proposals that a person approves. The second half, **document and publish**, is the Documentation Pipeline, on the same project.

Every figure comes from the records, with its formula and inputs, so anyone can work it out again. Nothing important changes without a person: proposals wait in **Decisions** until somebody with the right role approves them.

```mermaid
flowchart LR
  RI("Requirement Intelligence: BRD, PRD, FRS") --> R("Requirements: stories from requirements, readiness")
  R --> B("Work and effort")
  B --> A("Plan")
  A --> K("Engineering Intelligence: code, reviews, tests, productivity")
  K --> E("Quality and testing")
  E --> V("DevOps and release: builds, deployments, releases, environments")
  V --> O("Production and incidents: alerts, incidents, root cause, defects")
  O --> F("Agile process: retrospective, maturity")
  O -.->|"defects after approval"| B
  B --> C("Data health")
  C --> D("Forecast and reviews")
  C --> G("Decisions")
  D --> G
  K --> G
  O --> G
```

## Plan

- **Quarters, sprints, releases and phases**, with their dates and capacity
- **Epics, stories and tasks** in one tree, sized by T-shirt size (epics) or hours (stories and tasks)
- **Requirement readiness** before sprint planning: each story is checked against the definition of ready (description, acceptance criteria, estimate, priority, epic, open dependencies, test cases, size), with a score, what is missing and the stories to refine first
- **Plan check** before a sprint or quarter: is the work estimated, and does it fit the capacity?
- **Dependency intelligence**: dependencies across teams and across services or modules, recorded or found in the text and in pull requests; chains, cycles, the teams that wait on each other, and the dependencies that put a date at risk
- **Change an active sprint** through a proposal, so the change of scope is approved and recorded
- **Freeze a baseline** of the committed scope, and compare it later: added, removed, re-estimated, say/do ratio
- **Suggest an estimate** from similar finished items

## Deliver

- **Work items** by hand, from a spreadsheet, or from Jira, Azure DevOps Boards, GitHub Issues and ServiceNow, with a preview and conflicts to resolve before anything is saved
- **Effort and dependencies**: record hours per person; see what blocks what
- **Team and capacity**: people, allocation, hours per day, leave, teams, locations and holidays
- **Resource skill intelligence**: the skills each item needs matched with the people who have them and their free hours in the sprint; suggested assignees, people over capacity, skills nobody has, and skills only one person has
- **Write back** to Jira and Azure DevOps after approval
- **Burndown and burn-up** of a sprint, on the project dashboard

## Check and forecast

- **Data health**: a score from completeness, recorded effort, freshness, duplicates and dependencies, each with its records. Below the minimum sample it says "insufficient data" instead of a misleading number
- **Delivery forecast**: green, amber, red or grey against the end date, from the velocity of closed sprints; how likely each date is (50%, 85%, 95%) from a Monte Carlo draw
- **What if**: take items out, or change a person's time, and see the new forecast
- **Estimation review**: estimate against actual by T-shirt size, development against QA, and a proposed new sizing table
- **Sprint and quarter review**: done against committed, spill-over, unplanned work and the QA share

## Quality and testing

- **Test cases** linked to the story they cover; results by hand or from **JUnit XML** (Playwright, Selenium, Cypress, pytest, Newman)
- **Daily test progress** of a sprint for any day you pick: how much of each feature's testing is done, against what is expected by now, what is pending and what blocks it. Results come from the team's sheet, Jira test cases (pulled on a schedule) and automated runs, so nobody consolidates them by hand; a Markdown report to download and an optional morning digest in Teams
- **Defects** raised from a failed result
- **Code quality** from a SonarQube export
- **Test management tools**: test cases and their latest results from **Xray** and **Zephyr Scale**, recorded like any other result
- **Traceability hub** (Delivery → Requirements): every story and bug from its requirement through design (Figma, Miro), code, build, tests and deployment to production, with what is missing
- On **DevOps and release**: **release readiness** (checks every quality gate and proposes approving the release only when all pass), **UAT sign-off** by each stakeholder of a release, and **deployments** per environment

## Engineering Intelligence

Delivery Intelligence knows whether a story is planned, estimated, assigned, done and tested. The Documentation Pipeline knows whether the code matches the requirements. **Engineering Intelligence** shows what the engineering work itself says: branches, commits, pull requests, reviews, test runs and builds. It is the **Engineering Intelligence** tab, in five areas.

```mermaid
flowchart LR
  J("Jira story: In progress") --> Q{"Evidence in the code?"}
  Q --> B1("Branch created") --> B2("Commits") --> B3("Pull request") --> B4("Reviewed") --> B5("Merged")
  B5 --> T("Tests run: automation results")
  T --> P("Process figures: cycle time, rework, failures")
  Q -.->|"none after a few days"| M("Status mismatch: advice in Decisions")
```

### A. Repository intelligence

- **GitHub, GitLab and Bitbucket**: branches, commits and pull requests (merge requests on GitLab), with the files each one changes, read only
- **Story-to-code evidence**: for each story of the sprint, how far its code has got (branch, commits, pull request, review, merge), with links
- **Status mismatches**: a story *In progress* with no branch or commit after a few days, *Done* with nothing merged, *To do* with code already pushed, *In review* with no open pull request
- **Progress from the code**: per epic, the share of stories whose code is merged, next to the share that Jira says is done
- **Repository activity**, **files changed per feature** and **cross-repository work** (stories whose code spans several repositories, and what is still open in each)
- Together with **Code intelligence**: untracked changes, keys that do not exist, churn by module

### B. Code review and quality

- **Code review intelligence**: time to first review and to merge, review rounds, pull request size, merges without review, reviewers' load, merge readiness
- **Quality gate of pull requests**: the SonarQube analysis of each open pull request (quality gate, bugs, code smells, duplication, coverage), with open security findings (for example Semgrep or CodeQL through SARIF) in the services it touches. Merging stays a developer's decision; this only advises
- **Security intelligence** and **Technical debt intelligence**, as before

### C. Development assistance

- **A brief for each assigned story**: its acceptance criteria and blockers, the HLD, LLD and API sections of the approved documents that cover it, the existing code it touches (files, endpoints, data models), a suggested approach, and the unit tests to write, one per acceptance criterion
- **Context file for coding assistants**: the same brief as a Markdown file to save for GitHub Copilot, Cursor or Claude Code, without secrets
- **Drafts by the local model**: an approach, a code suggestion, unit tests or an explanation of existing code, marked as written by a model. Only a model on your server is used. Nothing is committed, pushed, opened as a pull request or merged: the developer owns the implementation and the merge
- **Developer workbench**, as before: one person's day

### D. Test automation

- **Reports of Playwright, Cypress, Selenium (JUnit or TestNG), Postman/Newman, JMeter and BrowserStack**, uploaded or pulled: each result with its duration and evidence (error, screenshot, trace, video, browser or device)
- **Regressions** (passed last time, failing now), **flaky tests**, **failure clusters** (the same error), the slowest tests, UI results by browser and device, API test results, and **load tests** (response times and error rate per request, against targets)
- **Test cases from acceptance criteria**: positive, negative and boundary cases proposed per story; saved only when a person picks them
- **Defect evidence**: for a failed result, one pack with the error, attachments, environment, version and the code merged since it last passed, which can become a defect
- The results land in the same test records, so the **daily QA status** counts them. **Automated test orchestration** still starts suites in CI

### E. Engineering productivity

- **Development cycle time** (first code to merge, per story), **pull request cycle time**, **code review delays**, **rework** (pull requests that needed changes, and code changed again within 21 days), **development against QA effort**, **build failure rate**, **defect introduction rate** and the **technical debt trend**, by week, repository and service
- These figures describe **the process, never a person**. Nothing is broken down by person, and the assistant declines to rank developers by commits or lines of code
- Build and deployment figures, with the DORA figures, are under **DevOps and release**

## DevOps and release

CI/CD is its own module, not part of QA: it has its own tools, its own life cycle (build, deploy, release, run) and its own data. It is the **DevOps and release** tab, in four areas. The platform never builds, deploys, rolls back or switches a flag: it records, compares and asks people to approve, and your pipelines ask it whether they may deploy.

```mermaid
flowchart LR
  C("Commit and PR") --> B("Build and artifact")
  B --> D1("Dev") --> D2("QA") --> D3("UAT") --> D4("Staging") --> D5("Production")
  D4 -.->|"approval in Decisions"| D5
  R("Release: scope, tests, UAT, security, flags") --> D5
```

| Tool | What it brings |
|---|---|
| Jenkins, GitHub Actions, GitLab CI/CD | Builds and deployments (as before) |
| Docker registries (Docker Hub, GHCR, Harbor and other registries) | Images with their tag, digest and the commit they were built from |
| Kubernetes | The version of each service running in each namespace, and its health |
| Argo CD | Applications: sync state, health, revision and deployment history |
| LaunchDarkly | Feature flags in each environment |
| SonarQube | Quality gates (as before) |

### Build intelligence

- **CI/CD intelligence**: build history, success and failure, durations, flaky and broken pipelines, and the four DORA figures
- **Artifacts**: each image or package, its version and digest, the build that made it and where it is deployed now
- **Build to commit**: the commit of each build, the pull requests it belongs to and the stories they name; builds without a commit, and deployed artifacts that no known build made

### Deployment intelligence

- Deployments by **environment and service**: history, success rate, duration, last version
- **Failed deployment analysis**: the reason, the same reasons grouped, the build, commits and stories it carried, and incidents that followed
- **Rollback tracking**: from which version to which, how long it took, and the rollback rate per environment
- **Deployment approval**: a request to deploy a version of a service to an environment (production by default) goes to **Decisions**, with its checks (release gates, security gate, tested in the previous environment, open incidents, failing test runs). The pipeline asks before it deploys and gets *allowed* only after a person approved. A production deployment without an approval is flagged

### Release intelligence

- **Release intelligence**: plan, risk, change impact, readiness gates, rollback version and deployment history (as before)
- **Release readiness and notes**: one page per release with its scope, the stories it includes, their pull requests and commits, builds, test results, UAT approvals, security and quality checks, deployment readiness, the feature flags of its stories, and a verdict with reasons
- **Release notes** written by rules from the records: features, fixes, improvements, known issues, flags, and the versions to deploy and to roll back to
- **Feature flags**: each flag in each environment, stale flags, flags on in production but off before it, flags whose stories are done, flags that name no story

### Environment intelligence

- **Environment management**: the registry (development, QA, UAT, staging, production) with versions, health, reservations, drift and waiting promotions (as before)
- **Service versions**: the version of **each microservice in each environment**, from Kubernetes, Argo CD or recorded deployments. It says in plain words when *QA tests one version while UAT or production runs another*, flags a later environment running a version an earlier one never had, test results that ran against an older version, deployments recorded as one version while another is running, and unhealthy or out-of-sync services

## Production and incidents

The last step of the loop: a problem in production is traced back to the development work behind it, and a defect goes back into the plan after a person approves it. It is the **Production and incidents** tab, in four areas.

```mermaid
flowchart TB
  D("Production deployment") --> M("Monitoring: Datadog, Prometheus, Grafana, Sentry")
  M --> E("Error or performance problem: alerts")
  E --> I("Incident: from alerts, PagerDuty or ServiceNow")
  I --> C("Correlated with release, deployment, version, commit, PR, microservice, Jira story")
  C --> R("Root cause: confirmed by a person")
  R --> P("Defect proposal")
  P --> A{"Approval in Decisions"}
  A -->|"approved"| J("Bug in Delivery, and in Jira or ServiceNow")
  J --> DI("Delivery Intelligence: planned and fixed like any bug")
```

| Tool | What it brings |
|---|---|
| Sentry | Application errors (as before) |
| Datadog | Monitors that alert, and metrics of each service |
| Prometheus and Alertmanager | Alerts that fire, and metrics of each service |
| Grafana | Alerts, with links to their dashboards |
| PagerDuty | Incidents, when they were acknowledged and resolved |
| ServiceNow | Incidents (as before), change requests, and the defect after approval |

### Monitoring and observability

- **Production monitoring**: open incidents, time to restore, error groups, and error rate, response time and availability of each service against its targets (as before)
- **Monitoring and alerts**: what is firing now, alerts by service, alerts that started soon after a deployment of the same service, alerts that did not become an incident, and noisy alerts. Tools can also push alerts to the platform

### Incidents

- **Incident identification**: serious alerts of the same service within a short time become one incident; alerts of a service that already has an open incident join it
- **Correlation**: for each incident, the version running when it started, the deployment that brought it, its artifact and build, the commits and pull requests in it, the stories they name, the feature and the release, change requests just before it, and earlier incidents of the same service, each link with its rule and how sure it is
- **MTTA and MTTR** by severity and service, incidents per release, incidents after change requests

### Root cause and defects

- **Root cause intelligence**: the likely causes in order, confirmed by a person (as before)
- **Defect proposals**: from an incident, a defect with all its evidence goes to **Decisions**. After approval it becomes a bug in Delivery, linked to the incident and to the stories it came from, and, if your settings say so, an issue in Jira or a problem in ServiceNow. Nothing is written to Jira or ServiceNow before that approval

### Production quality

Answers to:
- *Which release introduced the most production issues?*
- *Which microservices have recurring incidents?*
- *How much development effort is spent on production defects?*
- *Which features have the highest defect leakage?*
- *What is the MTTR for each project?* (across the projects you may open)

## Meetings, reports and money

- **Meetings**: notes or a Teams transcript; actions, decisions and risks are found in the text, and the local model can suggest actions written in plain sentences. They become tasks only after approval
- **Reports** for a sprint, quarter, release or the project, written by rules from the records; an optional short summary by the local model, refused if it contains a number that is not in the report. Publish an approved report to Confluence
- On **Agile process**: the **automated retrospective** of a sprint: committed against done, carry-over, unplanned work, estimate deviation, time spent blocked and waiting for review, failed builds, defects found and escaped; what went well, what slowed the team down, and actions to try next sprint
- **Trends and maturity**: velocity, effort against estimate and say/do ratio by quarter; a maturity assessment from 1 to 5, partly measured from the records
- **Finance** (delivery managers): cost and revenue from effort × rates, budget, burn, estimate at completion and margin

## Decide and automate

- **Decisions**: every proposal (from a person, an agent, a workflow or the assistant) with its evidence, options and risk. Approve, reject, and record the outcome later
- **Policies** per kind of change: manual, needs approval (the default) or automatic where allowed
- **Workflows**: period start, quarter and sprint planning, sprint and quarter review. Each step is an agent, a condition, an approval or an action. Organisations can copy and change them in the workflow designer
- **Agents** do the analysis; see Help → Platform → **Agents** for what each one does and how
- **Notices and automation**: decisions that wait and the daily test digest go to **Teams** and **Slack**; every decision event can be sent, signed, to **n8n**, a **Temporal** bridge or another engine

## Reusable everywhere

Each capability above is defined once and can be used in five ways, always with the same figures:

1. **On its screen**: Plan, Team, Engineering Intelligence, DevOps and release, Production and incidents or Reports, with a report to download in Markdown
2. **As an agent**: run by hand, in a workflow or on a schedule; with *propose*, its advice goes into Decisions
3. **From the assistant**: ask in plain words, for example *"Which stories are not ready for the next sprint?"*, *"Which pull requests wait for review?"*, *"What caused the last production incident?"*
4. **Through the API**: `GET /api/projects/{id}/delivery/insights/{name}` (Help → Platform → **API reference**)
5. **Through MCP**: the tool `delivery_{name}` in Claude Desktop, VS Code, Cursor or any MCP client (Help → Platform → **MCP**)

## For the organisation

- **Business units** and settings that every project inherits, with locks
- **Portfolio** of every project, with its latest data health and forecast
- **Maturity across projects**, and the gap of each project to the organisation's average
- **Plans and modules**: the platform decides which modules each organisation may use; a switched-off module runs no job

## What it will not do

- Change anything important without a person's approval, unless a policy allows it for that kind of change
- Make up a figure: when the data is not enough, it says so and proposes nothing
- Use an online model. Meeting suggestions, report summaries and development drafts use a local model on your server; the engineering and operations figures use no model at all
- Rank developers. Engineering figures describe the process, by team, repository or service, never by person
- Write code into your repositories. Development assistance gives briefs and drafts; developers commit, open pull requests and merge
- Merge, deploy, roll back or switch a feature flag by itself. It says what is ready and what to roll back to, and records approvals; people and your CI/CD system do it
