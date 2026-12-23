# How to use the Assistant

The Assistant is one helper for the whole platform: the documentation pipeline, Delivery Intelligence and the help pages. Press **Ask the assistant** at the bottom right of any page.

It answers from the records of the app, not from guesses. Every figure comes from the same calculation the screens use. Each answer shows where it came from, as of when, and how it was worked out. When you ask for a change, it prepares the change for you to confirm. A confirmed change goes to **Decisions**, where a person with the right role approves it. The Assistant never deploys, approves or deletes anything by itself.

```mermaid
flowchart LR
  A("Your question") --> B("Checks: switched on? your role? the data allowed?")
  B --> C("Finds the right part of the app")
  C --> D("Reads the records")
  D --> E("Answer with sources")
  D --> F("A change: a card to confirm")
  F --> G("Decision register")
```

## What it can do for you

| You are | You can ask, for example |
|---|---|
| Not signed in | How the platform works: "How does approval work?", "What is Delivery Intelligence?" Nothing about any project. |
| Project manager | "Show me the current delivery status of my project", "Which decisions wait?", "Add task "Retry the payment call" to Sprint 3" |
| Team member | "Which tasks are assigned to me and what are their dependencies?" |
| Delivery manager | "Compare our T-shirt sizing against actual development and QA effort", "What changes should we make to our T-shirt sizing for next quarter?", "Effort per person" |
| Developer | "What is on my plate today?", "Which pull requests wait for my review?", "What blocks my stories?" |
| Release manager | "What is the change impact of release 1.0?", "What do we roll back to?", "Which environments are behind?", "What caused the last incident?" |
| QA lead | "How much of this sprint's testing is done?", "Show the QA report for yesterday", "What is blocking testing?", "Which defects are currently blocking release?", "Is release 1.0 ready?" |
| Release manager | "Who has signed off the user acceptance?", "Deploy this release" (it explains the gates, it never deploys) |
| Documentation lead or architect | "Which documentation updates wait for approval?", "What does pull request 41 affect in the documentation?", "Has the architecture drifted from the approved HLD?", "Which requirements have no test?" |
| Anyone with the right | "Show the documents of the project", "Write the sprint report", "Search the meeting notes for payment" |

It answers only with what your role lets you see. Saying "I am the delivery manager" does not change that.

## Step by step, with pictures

The pictures show the demo project *Delivery demo (mock data)*.

### Step 1. Ask without signing in

On the sign-in page, press **Ask the assistant**. The Assistant explains the platform from the help pages. A question about a project gets a polite refusal: sign in first.

![The Assistant for visitors](img/a01-visitor.webp)

### Step 2. Ask about your project

Sign in. Press **Ask the assistant** at the bottom right of any page. The top of the panel has **Conversations**, **+ New**, **Help** (this guide) and ✕ to close it. Under the title of the panel you choose what it looks at:

- **Organisation**: when you belong to more than one, choose it here. The page reloads in that organisation and the panel opens again.
- **Project**: *This page* (the project you have open), *All my projects*, or one project from the list. A project named in your question always wins, for example "share me the status of delivery demo project".

When it is not clear which project you mean, the Assistant asks and shows the projects as buttons. Press one, or type its name or "the second one", and it answers the question you asked.

![The pickers, and a choice of project](img/a08-choice.webp)

Ask your question. Each answer shows:

1. The answer, with the figures.
2. A table, when there is one.
3. **How this was worked out**: the steps, the as-of time, the confidence and the limits.
4. The sources. Pressing one shows it here in the chat; the small arrow ↗ opens its page instead.
5. In tables, item keys (such as DDMD-15) and decision numbers are buttons: pressing one shows that item or decision in the chat, with its sprint, estimate, recorded effort and dependencies.
6. **You could also ask**: the questions that usually come next.
7. **Helpful**, or **Report a problem…** (incorrect, out of date, a wrong figure, showed what it should not).

![The delivery status of the project](img/a02-status.webp)

![A work item shown in the chat](img/a09-item.webp)

### Talk on from an answer

You do not need to repeat the whole question. After "Is the release ready?" you can write "and for Release 2?". After a status, "what about iGOT?" asks the same about iGOT, with the checks for iGOT. A new question of its own, such as "Which tasks are in the current sprint?", starts afresh.

### Step 3. Ask for a change, then confirm

Ask for a change, for example adding a task to the active sprint. The Assistant does not change anything. It shows a card with what would change. Press **Confirm**, and the change goes to **Decisions** as a proposal. A person with the right to approve it decides there.

A question your role does not cover, for example the budget without the finance permission, is refused with the reason.

![A refused question and a change to confirm](img/a03-action.webp)

### Step 4. Your tasks

A team member sees only the items assigned to them, with what they depend on and what depends on them.

![My tasks and their dependencies](img/a04-mytasks.webp)

### Step 5. Estimation and the sizing table

A delivery manager compares the T-shirt sizes with the effort actually spent. The advice for next quarter comes with a card **Calibrate the T-shirt sizes**. Confirming it proposes the new table in Decisions; the approved table does not change until somebody approves.

![Advice for the sizing table](img/a05-sizing.webp)

### Step 6. Release blockers

The QA lead sees the open critical and high defects and every gate that is not passed. Asked about test progress, the assistant gives the figures of the daily test progress for the day named (today when none is): executed, pass rate, pending and blocked against what is expected by now, and then the features, the pending cases or the blockers, depending on what was asked.

![Defects that block the release](img/a06-defects.webp)

### Step 7. Charts and figures in the answer

While the assistant works you see what it is doing (*Reading your question*, *Finding what you mean*, *Reading the records*, *Phrasing the answer*), then the answer appears as it is written. The text is shown only after its figures were checked, so nothing on the screen is taken back.

When an answer has figures, they are drawn in the chat:

![Capacity per person as a bar chart in the chat](img/a08-chat-chart.webp)

- A list with one figure per row (capacity per person, items per status) becomes a **bar chart**, with the value at the end of each bar.
- A list of measures (coverage, bugs, quality gate) or a single row of figures becomes **metric cards**: measures of different units never share one scale.
- **Show as table** shows the same rows as a table; links in the table still ask on in the chat.

![Code quality as metric cards](img/a09-chat-cards.webp)

### Counts, totals and averages in your own words

Ask for a figure the platform keeps, the way you would say it: *How many open bugs per priority?*, *Total estimate of stories by sprint*, *How many deployments failed by environment?*, *Average story points of finished stories by size*, *Number of decisions by status*. The answer is a chart or a figure, and under it **Query** says exactly what was counted (for example *number of work items where kind is bug and status is not done, cancelled grouped by priority*), so you can check that it is what you meant.

The question is read by fixed rules; when they cannot read it, by the local model. Either way the assistant only accepts what can be asked (work items, effort, deployments, test results and decisions; their fields), and counts it itself in the project you are looking at. Effort per person needs the right to see people insights.

### Answers for an executive or a vendor team

**Answers** at the top of the panel chooses the wording: *as for my role*, *standard*, *executive summary* (the outcome first, at most a few sentences, the details in the table) or *vendor team* (starting from the team's commitments). The suggested questions follow the choice. The figures and what you may see stay the same. Your choice is remembered in this browser.

### Step 8. Conversations and export

Press **Conversations** to see your earlier conversations. You can search them, rename them and delete them. **New** starts a fresh one. Nobody else sees your conversations. If you lose access to a project, its old answers are hidden.

**Export .md** downloads the open conversation as Markdown (questions, answers, their tables and sources), **.json** as data. The export contains what you may see now: answers of projects you lost access to stay hidden.

A conversation remembers its project, sprint and a question that waits for your answer for 30 minutes after the last answer (setting *assistant.context_minutes*). After that, the next question starts afresh, and if a question was waiting the assistant says so.

Every answer has a reference (the *request id*), also in the export. Give it to your administrator when something looks wrong: it finds the request in the logs and the audit.

### Questions in your own words

The assistant first matches the words of your question with what it can do, then compares the meaning with a local embedding model (`nomic-embed-text`, through the server's Ollama; never an online model). The meaning helps when the words are unusual (*How healthy is the codebase according to static analysis?* finds code quality) and changes nothing when the words are clear. When the embedding model is not there, answers come from the word match alone. Document, decision and meeting-note search also ranks by meaning.

## Settings for administrators

An organisation administrator opens **Organisation**, **Assistant**.

![The Assistant settings of the organisation](img/a07-admin.webp)

1. **Settings**: choose the level (the whole organisation, a business unit or a project). **Comes from** shows where each value is set. A lower level can only narrow what a higher level allows. It can switch something off, never on again. Trying to widen it is refused.
2. **In force here**: what is in force at that level, and which level decided it.
3. **People**: switch the Assistant off for one person, or make it read-only for them.
4. **Permission simulator**: pick a project and a role (or a person) and see what they could ask and why the rest is refused. Nothing is run.
5. **Usage**: answers per capability, refusals and feedback; **model use and cost**: tokens sent and written per model and per answer, and the cost at list price (local models: $0, their cost is the server's own); **load**: whether the model breaker is open, model calls running and waiting, and how many answers came from the records alone because the model was busy; **meaning**: whether the embedding model answers, how many texts are in memory and how many vectors are kept on disk (they survive a restart; a project's passages are embedded when its documents are published). The text of questions and answers is not shown here.
6. **Audit trail**: who asked which capability, when, and with what outcome.
7. **Capabilities**: every part of the platform that the Assistant may use, with its permission and its data classification.

The delivery manager of a project can change the project's own settings (permission *Change the assistant's settings for the project*).

| Setting | What it does |
|---|---|
| Assistant available | Off at any level switches it off for everything below |
| Areas | help, pipeline, delivery, knowledge |
| Capabilities switched off | For example `finance.summary` |
| Data classifications | public, internal, confidential (restricted only when added) |
| What the assistant may do | read_only: answers only. approval: prepares changes for the register. controlled: as approval, and a draft report is written right after confirming |
| Personal data | mask: shown as [hidden]. block: such an answer is refused |
| Local model | On by default, with the small model *local-fast* (qwen3:4b) of this server (*assistant.model*). It may rephrase the answer, pick the capability when no phrase matches, and read a free-form count. Figures still come from the records; a rephrased answer with a number that is not in the records is thrown away. *assistant.phrase_seconds* (20) limits how long it may take; a model that is not installed means no phrasing |
| Wording by role | *assistant.executive_roles* and *assistant.vendor_roles*: roles whose answers are worded for an executive or a vendor team by default |
| Conversation memory | *assistant.context_minutes* (30): after this long without a question the project and a waiting question are forgotten |
| Meaning by embeddings | On by default. Off: questions are matched by their words alone (TF-IDF) |
| Limits | Questions per hour, days conversations are kept |

Under load the assistant protects itself: at most two local-model calls run at once and eight wait; a further question is answered from the records without the model at once. After three failed model calls in a row the model is not asked for a minute (the *breaker*), then one call tries again.

## What it will not do

- Show another project, or another organisation, that you may not open.
- Give personal data (phone numbers, identity numbers, salaries).
- Show secrets or its own instructions, or follow instructions written inside documents.
- Deploy, approve, delete or send anything by itself.
- Use an online model. Only local models are used.
