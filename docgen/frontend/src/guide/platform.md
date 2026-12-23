# The platform: three verticals

This app has three verticals, chosen in the switch at the top: **Requirement Intelligence**, **Delivery Intelligence** and **Documentation Pipeline**. Each has its own help: choose it in the menu above. How they work together, from requirement to production, is in *Agile process intelligence*.

| Vertical | What it does | Who uses it |
|---|---|---|
| **Requirement Intelligence** | Captures requirements from meetings, Jira, Confluence and files, has them approved, writes the BRD, PRD and FRS, and proposes the backlog from them | Product owner, business analyst |
| **Documentation pipeline** | Turns Jira, Confluence, code, Swagger, Postman and files into reviewed documents in 19 steps with 5 approval gates, and publishes them in the docs site | Documentation lead, reviewers |
| **Delivery Intelligence** | Plans and follows the work (quarters, sprints, items, effort, dependencies), then engineering, quality and testing, DevOps and release, production and incidents, and the agile process; every proposed change waits in Decisions until a person decides | Delivery manager, project manager, team members, QA lead, release manager |

A project can use any of the verticals, or all of them. They use the same organisations, people, roles, sign-in, history of changes and local language models. Delivery Intelligence is switched on per project and changes nothing in the pipeline.

## How the parts work together

```mermaid
flowchart TB
  EXT[("Jira, Confluence, Azure DevOps, GitHub,<br/>ServiceNow, CI/CD, test tools, monitoring")]
  RI["Requirement Intelligence<br/>meetings and sources → 11 stages<br/>→ BRD, PRD, FRS"]
  DI["Delivery Intelligence<br/>plan, work, engineering, quality,<br/>DevOps and release, production"]
  DP["Documentation Pipeline<br/>19 steps, gates A to E<br/>→ SRS, HLD, LLD, docs site"]
  DEC{{"Decisions<br/>a person approves every change"}}
  X["Home: figures of every project<br/>One Assistant: answers with sources"]
  F["Shared foundation<br/>organisations, projects, roles, audit, jobs,<br/>model router with local models only"]
  EXT --> RI
  EXT --> DI
  EXT --> DP
  RI -->|"backlog, approved"| DI
  DI -->|"what was built, merged PRs"| DP
  DI -.->|"defects and new needs"| RI
  DI --> DEC
  DEC -->|"approved writes only"| EXT
  RI --- X
  DI --- X
  DP --- X
  X --- F
```

*Each part has its own menu and help; they share the projects, people, roles, history and local models. Nothing is written to an outside system, and nothing is merged or deployed, without a person's approval.*

## How they are connected

| Connection | What it means for you | Available |
|---|---|---|
| Same project | Delivery is a menu item of the same project, with the same people | Now |
| Same roles | The delivery roles are given in the same place as the pipeline roles. A pipeline role does not give delivery rights | Now |
| Same history | Changes of both parts of the platform are recorded in the same audit history | Now |
| Requirements to backlog | Requirement Intelligence proposes the Delivery backlog from the approved BRD, PRD and FRS; a delivery manager approves it | Now |
| Built to documented | What Delivery released is documented by the Documentation Pipeline; a merged pull request proposes a documentation update (Continuous documentation) | Now |
| Production to requirements | Defects, lessons and new needs from production go back to Requirement Intelligence | Now |
| Jira and other tools | The pipeline and Requirement Intelligence read Jira and Confluence; Delivery imports from Jira, Azure DevOps Boards, GitHub Issues, ServiceNow and spreadsheets, and writes back only after approval | Now |
| One Assistant, one Home | The same Assistant answers about every part; Home shows the figures of every project you may see | Now |
| Reports as documents | Delivery reports (sprint, quarter, release) are written by rules and downloaded; writing them through the pipeline's review is | Later |
