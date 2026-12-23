# What the Assistant can do

The Assistant is one helper for the whole platform: Delivery Intelligence, the Documentation Pipeline and the help pages. Press **Ask the assistant** at the bottom right of any page, or on Home. It answers from the records of the app, never from guesses, and only with what your role may see.

```mermaid
flowchart LR
  A("Your question") --> B("Checks: switched on, your role, the data allowed")
  B --> C("Chooses a capability")
  C --> D("Reads the records")
  D --> E("Answer with sources and how it was worked out")
  D --> F("A change: a card to confirm")
  F --> G("Decisions")
```

## Ask about delivery

- **Status** of a project, a sprint or a quarter; what is delayed and why
- **Your tasks** and their dependencies; effort per person (for those allowed to see it)
- **Forecast**: when the work is likely to be done, and how sure that is
- **Estimation**: estimate against actual by T-shirt size, and what to change in the sizing table
- **Data health**, scope changes, deviation from the baseline, trends and capacity
- **Engineering and operations**: requirement readiness, dependencies across teams and services, skills against free time, one developer's work, code linked to stories, review turnaround and merge readiness, builds and DORA figures, automated test runs, security findings and the security gate, technical debt, environments and drift, release impact and rollback, production incidents and service targets, the likely cause of an incident, and the retrospective of a sprint
- **Engineering Intelligence**: how far a story's code has got (branch, commits, pull request, review, merge) and where Jira's status disagrees, repository activity and work across repositories, the quality gate of open pull requests, a brief for a story with its documents, code and unit tests (*"How do I implement DDMD-12?"*), automated test results with regressions, flaky tests and load tests, and process figures such as cycle time, rework and build failure rate. It declines to rank developers
- **DevOps and release**: the commits and stories in a build and its image, failed deployments and rollbacks, deployment approvals (*"Which deployments went to production without approval?"*), whether a release is ready to deploy and its release notes, feature flags, and which version of each service runs in each environment (*"Is QA testing the same version as UAT?"*)
- **Production and incidents**: what is firing now and alerts that have no incident, incidents linked to the deployment, commits, pull requests, stories and release before them (*"Which deployment is behind INC-12?"*), MTTA and MTTR, defects proposed from incidents, and production quality (*"Which release introduced the most production issues?"*, *"Which microservices have recurring incidents?"*, *"What is the MTTR for each project?"*)
- **Quality and testing**: the daily test progress of the sprint (for today, yesterday or any day named: "How much of this sprint's testing is done?", "What is blocking testing?"), blocking defects, test status, code quality, release readiness and UAT sign-offs
- **Finance** summary, for people with the finance right
- **Portfolio** across projects, for organisation administrators

## Ask about documentation

- Your **projects**, the **documents** of a project and their state, or one document by name
- **Missing documents**: what a project should have and does not yet
- Where a run is in the **pipeline** (run status), and what waits for a person
- **Generate documents**: starts it through the pipeline, after you confirm
- **Search** documents, decisions and meeting notes
- **Documentation update proposals**: which wait for a decision, and how far approved updates have got. Approving stays on the Continuous documentation page
- **Change impact**: which documents, APIs, requirements and tests a pull request affects ("What does pull request 41 affect in the documentation?")
- **Architecture drift, API contracts, technical debt**: the latest check and its findings ("Has the architecture drifted from the approved HLD?", "Does the deployed API match the Swagger?")
- **Traceability**: requirements without a story, API, test or document ("Which requirements have no test?")

## Count in your own words

- "How many open bugs per priority?", "Total estimate of stories by sprint": counts, totals and averages, grouped and filtered as asked
- Answers can carry a **chart** or a small table, with the figures behind it

## Ask for a change

- "Add task "Retry the payment call" to Sprint 3", "Propose closing Sprint 2"
- The Assistant prepares a card; you **confirm** it, and it goes to **Decisions**, where a person with the right role approves it
- It never deploys, approves, deletes or sends anything by itself

## Learn the platform

- Without signing in: how the platform works, what each part does, how approval works
- Signed in: how to do something, with a link to the right screen and help page

## Conversations

- Talk on from an answer: the project and period you asked about are remembered for a while
- Answers worded for an executive, a vendor team or the standard way
- Keep, rename, delete and **export** conversations
- Panel as a popup, docked at the side, full window or minimised

## For administrators

- Switch it on or off for the organisation, a business unit, a project or a person; a lower level can only narrow what a higher level allows
- Choose areas, capabilities, data classifications, what it may do (read only, approval, controlled) and how personal data is treated
- **Permission simulator**: what a role could ask, and why the rest is refused
- **Usage, audit trail and capabilities**: every capability, with its permission and data classification

## How it stays safe

- The same calculation as the screens: a figure in an answer is the figure on the screen
- The local model may only reword an answer or pick a capability; a reworded answer with a number that is not in the records is thrown away
- Refuses other projects and organisations, personal data, secrets, its own instructions and instructions hidden in documents
- Under load it answers from the records without the model, and a failing model is rested for a minute
- Only local models. No question or answer leaves your server
