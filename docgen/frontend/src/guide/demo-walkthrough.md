# Demo walkthrough: from requirement to production in 10 minutes

A script for showing the platform to people who have not seen it: what to open, in which order, and what to say. It follows one product through the agile cycle: **define** it in Requirement Intelligence, **plan and deliver** it in Delivery Intelligence, **document** what was built in the Documentation Pipeline, then back to the requirements.

## Before the demo (5 minutes, the day before)

| Check | Why |
|---|---|
| Sign in as a person with all roles (an organisation administrator) | Every page and every approval is then visible. |
| Open **Home** and see **Waiting for me**, **First steps** and **Across your projects** filled | The first screen tells the story; empty figures do not. |
| Have one requirement run and one documentation run with their steps **done** | Model steps take minutes. Show finished steps; do not start a model step live. |
| Have a project with a running quarter and sprint, some work, tests, bugs and a deployment | The Home cards, the Plan page and the Decisions register then show real figures. |
| Leave one Delivery decision **proposed** by another person | You approve it live: the safest live action, it takes a second. |
| Close other heavy programs; keep the laptop on power | The local model and the browser share the machine. |
| Open the tabs you will use in this order: Home, the requirement run, Delivery Plan, Decisions, the documentation run, the docs site | Switching tabs is faster than navigating while people watch. |

## The 10 minutes

### 0:00 – 1:00 · Home: one screen for every project

Open **Home**.

- **Waiting for me**: *"Everything that waits for my approval, from all three parts, the oldest first. I never look for what needs me."* Point at a word with a dotted underline: the meaning appears.
- **Across your projects**: the eight cards follow the cycle from requirements to production. *"Each figure is computed by fixed rules from the records, not by a model. Click any number to see the items behind it."* Click the red effort figure: the items that took more effort than estimated, each with its reason.

### 1:00 – 3:00 · Requirement Intelligence: define the product

Switch to **Requirement Intelligence** and open the requirement run.

- The step list on the left: stages with *"X of N steps done"*. *"The product team recognises these steps: gather the sources, extract the requirements, consolidate them, approve them, write the BRD, PRD and FRS, sign them off, make the backlog."*
- Open an **approval gate** step: *"Nothing moves on until a person with the right role approves. The model drafts; people decide."*
- Show a requirement with its sources: *"Every requirement cites where it came from: the meeting, the Jira issue, the page of the document."*

### 3:00 – 6:00 · Delivery Intelligence: plan and deliver

Switch to **Delivery Intelligence** and open the project.

- **Plan**: the running quarter and sprint are open first. *"Effort against the estimate, per sprint; overruns are red and need a reason."*
- **Work**: stories carry the requirement id they came from. *"From a requirement to its story, its code, its tests, its deployment."*
- **Quality and testing**, **DevOps and release**: tests passed at their latest run, open bugs, deployments.
- **Decisions**: approve the proposed decision live. *"The platform proposes; it never commits, merges, deploys or rolls back by itself. Writing to Jira happens only after an approved decision."*

### 6:00 – 8:00 · Documentation Pipeline: document what was built

Switch to **Documentation Pipeline** and open the documentation run.

- The documents written from the code and the approved requirements: SRS, HLD, LLD, API documentation. Open one and show the review and the corrections.
- The **docs site**: *"Approved documents are published here, by version; the public site shows only what the project allows."*
- **GAP analysis**: *"Is every requirement in the code? Gaps go back to the requirements."*

### 8:00 – 9:00 · The Assistant

Open the **Assistant** (the green button) and ask a question about the project, such as *"Which items took more effort than estimated this sprint?"* *"One assistant for all three parts. It answers from the records your role may see, with a local model: nothing leaves this machine."*

### 9:00 – 10:00 · Back to the start

- **Production and incidents** and **Continuous documentation**: *"A production defect becomes a story after approval; a change to the code proposes a documentation update. The cycle closes."*
- End on **Home**: *"Three parts, one set of projects, one set of records, one place for my approvals."*

## Questions people ask

| Question | Answer |
|---|---|
| Does any data go to an online model? | No. The models run locally (Ollama). |
| Does it change Jira or deploy by itself? | No. It proposes; a person with the right role approves; only then does it write to Jira. It never commits, merges, deploys, rolls back or switches flags. |
| Does it measure people? | No. Every figure is about the process and the work, never about one person's productivity. |
| How long does a run take? | Steps with a model take minutes each, depending on the machine. The steps done by fixed rules take seconds. |
| Can we use our own Jira, Confluence and GitHub? | Yes: Organisation → **Connections**. Without them, files can be uploaded instead. |

## If something goes wrong during the demo

| What happens | What to do |
|---|---|
| A page shows no figures | The project has no periods or work yet: switch to the project prepared for the demo. |
| A model step is slow | Do not wait: open a run whose steps are already done and explain the step from there. |
| The laptop gets slow or hot | Stop the run with **Stop this step**; everything done so far is kept. |
| Signed out | Sign in again; nothing is lost. |

See also the **Glossary** for the words used on the pages.
