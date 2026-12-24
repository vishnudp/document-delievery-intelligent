# How to use Delivery Intelligence

Delivery Intelligence keeps the delivery data of a project in one place: quarters, sprints, releases and phases, work items, effort and dependencies. It checks how complete and current that data is. When somebody, or the app, proposes a change that matters, such as changing an active sprint or closing a quarter, the change waits in **Decisions** until a person with the right role approves it.

It is separate from the documentation pipeline. A project can use either one, or both. With Delivery Intelligence off, the pipeline works exactly as before.

```mermaid
flowchart LR
  A("Switch it on") --> B("Describe the project")
  B --> C("Periods")
  C --> D("Work items")
  D --> E("Effort and dependencies")
  E --> F("Data health")
  F --> G("Decide in Decisions")
  G --> H("Record the outcome")
```

## Who can do what

| Role | Can |
|---|---|
| Delivery manager | Everything below, change the settings of the project, approve estimates, see figures per person, see finance and set rates |
| Project manager | Work, import, approve changes of scope and the closing of periods |
| Team member | Add and change work items, record effort, propose changes |
| QA lead | Work, test cases and results, JUnit and SonarQube uploads, deployments, builds, security reports, test suites and starting them |
| Release manager | Work, approve releases, record UAT sign-off for a stakeholder, add and change environments, accept a security risk |

An administrator gives these roles in the project's **Settings** (top menu), **People and roles**, in the same place as the roles of the pipeline. A role of the pipeline, for example reviewer, does not give delivery rights by itself. Your own roles are shown when you press your name at the top right.

![The account menu with the organisation and project roles, and Log out](img/d12-account.webp)

1. Your role in the organisation and your roles in the project that is open.
2. **Log out**.

## Step by step, with pictures

Follow the orange numbers in each picture. The strip above each picture shows where you are: green is done, orange is now. The pictures show the demo project *Delivery demo (mock data)* with made-up data.

### Step 1. Switch it on

![You are at step 1 of 8](img/flow-d1.svg)

![A project where Delivery Intelligence is off](img/d01a-off.webp)

1. Press **Delivery Intelligence** at the top (the middle of the three parts, after Requirement Intelligence). It opens on the list of delivery projects. Press **Open** on a project, or choose it under **Project**.
   - **A new project:** press **Create project**. The form is the same for all three parts: fill in the name, client, vendor, way of working, where the plan comes from and the dates, and press **Create project**. On the page that follows, press **Open in Delivery Intelligence**. Delivery Intelligence is switched on for it straight away, so you can go on with *Describe the project*.
   - **A project of the pipeline:** it is listed under *Not set up yet*. A delivery manager or an administrator presses **Set up Delivery Intelligence** on it. Its menu at the top follows the agile cycle: Overview, Requirements, Work, Plan, Team, Engineering Intelligence, Quality and testing, DevOps and release, Production and incidents, Agile process; then Reports, Meetings, Decisions, Workflows, Finance, Import and Settings. Help → *The complete cycle, step by step* explains the order.
2. If it says *Delivery intelligence is off for this project*, a delivery manager or an administrator presses **Open the settings to switch it on**.

![The setting Delivery core being switched on](img/d01b-switch.webp)

1. In *Modules*, press **Change** next to **Delivery core** and choose **On**.
2. Press **Save**.

To switch it on for every project at once, an organisation administrator does the same in **Organisation**, **Delivery** (see *Settings for the whole organisation* below). It can also be off because the organisation's plan does not include it, or because the person who runs the server switched it off. Modules marked *planned* are not built yet and cannot be switched on.

**➜ Next: describe the project.**

### Step 2. Describe the project

![You are at step 2 of 8](img/flow-d2.svg)

Open the **Settings** tab of Delivery.

![How the project is run, with five places marked](img/d02-profile.webp)

1. **Operating model**: platform-native, spreadsheet-driven, external tools (Jira and others) or hybrid.
2. **Methodology**: Scrum, Kanban, waterfall, hybrid or your own.
3. **Business unit** the project belongs to. Settings of that unit then apply to the project.
4. The people in the main roles: delivery manager, project owner, technical lead and others.
5. Press **Save**.

**➜ Next: plan the periods.**

### Step 3. Plan quarters, sprints, releases and phases

![You are at step 3 of 8](img/flow-d3.svg)

Open the **Work** tab. It has two cards: **Quarters, sprints, releases and phases** at the top, **Work items** below.

Each quarter is a card of its own, with its sprints, releases and phases inside. The running quarter is first and open, with its running sprint first and marked; every other quarter is one line with its dates, what is inside and how far its items are. Press a quarter to open or close it, or use **Expand all** and **Collapse all**. The quarter's own buttons are next to *Items of the quarter*.

![Periods with four places marked](img/d03a-periods.webp)

1. Add a period in the box **Add a quarter, sprint, release or phase**: kind, name, the quarter it belongs to, dates and capacity in hours. Press **Add**.
2. Press **Start** when the period begins. It becomes *active*.
3. **Change scope** of an active sprint: see below.
4. **Propose closing** when a period ends: choose where open items go. The proposal waits in **Decisions**; when it is approved, open items move, the period closes and a snapshot of it is kept.

#### Changing an active sprint

Once a sprint or phase is active, items are not moved into or out of it directly: the change is proposed and decided.

![Changing the scope of Sprint 3](img/d03b-scope.webp)

1. Tick what to take in and what to take out, choose where removed items go, and write why.
2. Press **Propose**. Items taken into an active period are marked *Taken in after the period started*.

**➜ Next: add the work.**

### Step 4. Add work items

![You are at step 4 of 8](img/flow-d4.svg)

![Work items with three places marked](img/d04-items.webp)

1. Find items by period, status, title or key.
2. **Parent**: the epic of a story, or the story of a task. The list offers only what the kind may belong to (see *The plan* below). A task needs no sprint: it is in the sprint of its story.
3. Add an item in the box **Add a work item**: title, kind, parent, T-shirt size, story points, estimate in hours, sprint, quarter, assignee. Press **Add**. Keys such as `DDMD-4` are made from the project's initials.
4. The **Parent** column shows where each item belongs. Press a key to open the item; the status can be changed directly in the list.

**➜ Next: record effort and dependencies.**

### Step 5. Record effort and dependencies

![You are at step 5 of 8](img/flow-d5.svg)

![An open item with its effort and dependencies](img/d05-effort.webp)

1. **Effort**: hours, date and category (development, code review, manual QA and others). Press **Record**. A date in the future is refused.
2. **Dependencies**: choose the kind (blocks, depends on, relates), type the key of the other item and press **Add**. A dependency that would make a circle is refused.

**➜ Next: check the data.**

### Step 6. Check the data health

![You are at step 6 of 8](img/flow-d6.svg)

Open the **Overview** tab.

![Project data health with four places marked](img/d06-health.webp)

1. The score from 0 to 100%, its grade and its confidence.
2. **Check now** computes it again.
3. **How it is calculated**: every part with its formula and weight.
4. **Findings** name the items they are about. *Assumptions* and *Limitations* below say what the figure cannot know.

| Part | Weight | What it measures |
|---|---|---|
| Completeness | 35% | Items with what analyses need: a period, an estimate (for kinds that are estimated) and an assignee once work has started |
| Actuals | 20% | Finished items with effort recorded |
| Freshness | 20% | Open items changed within the last 14 days |
| Duplicates | 15% | Items of the same kind with the same title |
| Dependencies | 10% | Dependencies that point to an item that exists, and are not blocked by a cancelled item |

A part with nothing to measure, such as actuals before anything is finished, is left out. With fewer than 8 items it says **Insufficient data** instead of a score: a figure from so little data would mislead. Advice, for example "Record effort for 1 finished item(s)", appears in **Decisions**.

**➜ Next: decide what is waiting.**

### Step 7. Decide in Decisions

![You are at step 7 of 8](img/flow-d7.svg)

![The register of decisions](img/d07a-register.webp)

1. The number next to **Decisions** counts what waits for a person.
2. Show what is open, carried out, rejected, or all.
3. Press a decision to open it.

![A decision waiting for approval](img/d07b-decision.webp)

1. What exactly will change.
2. **Approve**: the app carries out exactly this.
3. **Change before approving**: approve a smaller version.
4. **Reject**, with a reason. **Defer** keeps it for later.

![Approving a changed version](img/d07c-modify.webp)

1. Write the reason.
2. Untick what you do not approve.
3. Press **Approve the changed version**. Both the proposal and what you approved are kept.

Rules that always apply:

- The person who proposed cannot approve it, unless the organisation allows it.
- If an item changed after the proposal, the approval fails instead of overwriting newer work. Propose again.
- Advice is never carried out by the app: **Accept the advice** or **Dismiss** it, and act yourself.
- Every step is kept in the decision's **History** and in the activity of the organisation.

**➜ Next: say how it turned out.**

### Step 8. Record the outcome

![You are at step 8 of 8](img/flow-d8.svg)

Open the decision under **Carried out**.

![A carried-out decision with its outcome form](img/d08-outcome.webp)

1. **Result**: what the app did.
2. **How did it turn out?** Better than expected, as expected, worse or unknown, with a note.
3. Press **Record**.

These answers show later how good the recommendations were. The app does not learn from them by itself.

## The plan: quarters, sprints, epics, stories and tasks

**Compact view** (top right of the Plan page) hides the explanations and the dependencies section and keeps the plan itself; **Show details** brings them back. It is the same choice as on Home.

The **Plan** tab shows the whole plan as a hierarchy, with the estimate, capacity and effort at every level. It follows the way Scrum and SAFe-style teams work:

```mermaid
flowchart TB
  Q("Quarter") --> S("Sprint")
  Q --> R("Release")
  Q --> E("Epic, with a T-shirt size")
  E --> ST("Story, with points and a size or hours")
  S -. "is committed to" .- ST
  ST --> T("Task, in hours")
  T --> SB("Sub-task")
```

| Level | Belongs to | Planned in | Estimated as |
|---|---|---|---|
| Quarter | – | – | capacity: the sum of its sprints' capacity |
| Sprint | a quarter | – | capacity in hours |
| Release | a quarter | – | – |
| Epic | – | a quarter (and release); it spans sprints, so never in one sprint | T-shirt size, which the sizing table turns into hours |
| Story, requirement, spike, support | an epic | a sprint | story points, and a T-shirt size or hours |
| Bug | an epic or a story | a sprint | hours or a size |
| Task, sub-task | a story or bug (a task) | always in the sprint of its parent, and moves with it | hours |

### How the estimate is worked out

1. **Quarter planning**: each epic gets a T-shirt size. The sizing table turns it into hours: by default XS 4, S 8, M 16, L 40, XL 80, XXL 160 (setting *Hours per T-shirt size* on the Settings tab). The sized epics are compared with the capacity of the quarter's sprints.
2. **Refinement**: the epic is split into stories with points and a size or hours.
3. **Sprint planning**: stories are committed to a sprint and split into tasks in hours. What the sprint commits is compared with its capacity.
4. **Roll-up**: an item's estimate is the sum of its parts when they are estimated (shown with **Σ**). Otherwise it is its own hours, or its size in hours (shown with **T**). An epic shows its size next to what its stories add up to. More than 25% apart (setting *Allowed difference between a size and its parts*) is flagged.
5. **Effort**: recorded effort adds up the same way, split into development and QA (setting *Categories that count as QA effort*).
6. **Review and calibration**: at the sprint review and at quarter closure, effort is compared with the estimate. When finished work of one size keeps taking longer, a new sizing table is proposed. It changes only when someone who may approve estimation approves it.

### By quarter and sprint

![The plan by quarter and sprint](img/d14a-plan.webp)

1. **How the plan and estimation work**: the same explanation, inside the app, with the project's own sizing table.
2. Three views: by quarter and sprint, by epic, and estimation.
3. Filters: quarter, sprint, epic, status, kind, assignee, *Only flagged* and a search. **Clear filters** shows everything again.

The running quarter is on top and open, with its running sprint first and open; then the other quarters and sprints, newest first. Every closed quarter and sprint is one line with its dates, what is done and what is committed. Press a title to open or close it. **Expand all** and **Collapse all** work on the whole plan; inside a quarter, **Expand all sprints** and **Collapse all sprints** work on its sprints only. While a filter is on, everything that matches is open. In **By epic**, the epics of the running quarter are on top and open. **Before and during the sprint: dependencies**, at the end of the page, is a closed card: press it to see the dependencies, each part in a card of its own. The page remembers whether you left it open.
4. The quarter: its epics by size, and what is committed to its sprints, each against the capacity. Orange means nearly full; red means over.
5. The epics of the quarter: size, size in hours, what their stories add up to, effort and flags.

![One sprint with its stories and tasks](img/d14b-sprint.webp)

1. The sprint: committed hours against capacity, done, points, effort (development and QA), remaining hours, and items without an estimate.
2. A story with its tasks below it. Press ▾ to fold it.
3. **18 Σ**: the story's estimate is the sum of its tasks. **T** means "from its T-shirt size".
4. *unplanned*: the item was taken into the sprint after it started, by an approved scope change.
5. Flags: *No estimate*, *Parts above size*, *Parts below size*, *Over estimate*. Hold the pointer on a flag to see what it means.

### Changing an estimate

To change only estimates, use **Plan**, **Estimation**, **Edit estimates** (below). To read an item without changing it, press **View** next to it on the **Plan** tab: its details, description, effort, estimate history and dependencies, with the same estimate and effort as its row (with its parts). To change more, press **Edit** on an item on the **Plan** tab (or open the item on the **Work** tab) to open **Estimate and plan**. There you can change the T-shirt size (its hours are shown next to it), story points, estimate and remaining hours, the parent, sprint, quarter, release, assignee and title. Press **Save**; only what you changed is saved.

- A task or sub-task has no sprint of its own: it follows its parent.
- Moving an item into or out of an **active** sprint is refused here. Propose it with **Change scope**, so that it is decided.
- If somebody else changed the item since you opened it, saving is refused. Close the form and open it again.

### By epic

![The plan by epic](img/d15-epics.webp)

1. The epic's T-shirt size and its hours.
2. Its stories against the size, and its effort against the estimate.
3. *Parts below size*: the stories add up to much less than the size. Either stories are still missing, or the size was too big.

Work that belongs to no epic is listed at the end under *Without an epic*.

### Estimation

The **Estimation** view has four parts: **Edit estimates**, **History by quarter**, **Deviation report** and **By T-shirt size and review**.

#### Edit estimates

![Changing estimates in place](img/d16a-edit.webp)

1. **Edit estimates** lists every item: its quarter and sprint, size, points and hours, the estimate the plan uses now, the first estimate, how often it was re-estimated, and the effort so far.
2. Filter by quarter, kind, *Not finished*, *Without an estimate* or *Re-estimated*, or search by key or title.
3. Change the T-shirt size (its hours are shown next to it)...
4. ...or the story points or hours. A changed row is highlighted.
5. When the item's sprint is **active** or **closed**, the item is committed, so you must say why the estimate changes (*scope change*, *underestimated*, *technical discovery* and so on; setting *estimation.revision_reasons*). Before that, a reason is optional and the change counts as refinement.
6. **Save** the row, or **Undo** to drop the change. The first estimate never changes; every save is kept as a re-estimate.

![The estimate history of one item](img/d16b-item-history.webp)

1. **Show** in the *History* column opens the item's estimates: when, size, points, hours, the reason, the sprint's status at that moment, who and the note.
2. *first estimate* is the original; each later line is a *re-estimate*.

#### History by quarter

![Estimates quarter by quarter](img/d16c-history.webp)

1. Per quarter: items estimated, the sum of their first estimates, the sum of their estimates now, and the change in hours and per cent.
2. How many re-estimates there were, how many were made while the item was committed, how many went up and down, and the reasons.
3. The bars compare the first estimate (grey) with the estimate now (blue) for each quarter.
4. **Re-estimates by quarter**: every change, from and to (size · points · hours), the reason, the sprint's status then, who and the note. Closed quarters start folded.

#### Deviation report

![Effort against estimate](img/d16d-deviation.webp)

1. How many finished items stayed within the tolerance (setting *estimation.size_tolerance*), and how many went over or under.
2. Items outside the tolerance with no variance reason yet, and the reasons given so far.
3. **Download the deviation report (CSV)**: one line per item with its quarter, sprint, size, first estimate, estimate, effort, deviation and reasons.
4. **By quarter**: estimate against effort, deviation in hours and per cent, the share within tolerance, and the reasons. Press a quarter to filter the items.
5. **By T-shirt size**: which sizes are estimated too low or too high. Here M took 36% more than estimated.

![Deviation per item](img/d16e-deviation-items.webp)

1. Show all counted items, only those outside the tolerance, those not explained, or those over or under the estimate.
2. The deviation per item; orange is outside the tolerance. An open item that already took more than its estimate is counted too, marked *open, already over*.
3. **Add a reason** says why effort differed (setting *estimation.variance_reasons*), with the hours it explains. A task is counted with its story when the story has an estimate.

#### Sizing tables per kind and per team

One table of hours per T-shirt size rarely fits all work: a *bug* of size M is not a *story* of size M, and teams differ. In **Settings** → *Estimation*:

- `estimation.tshirt_hours_by_kind`: tables per kind of work, written as `bug: S=4, M=10, L=20; spike: S=6, M=12`.
- `estimation.tshirt_hours_by_team`: tables per team (the team is set on the person in **Team**), for example `Payments: M=20, L=40`.

The hours of an item's size come from its team's table, else its kind's table, else the project's table (`estimation.tshirt_hours`); a size missing from a table falls back to the next one. The plan shows which table was used, the original estimate keeps the hours of its table, and the estimation review checks each table on its own and says which setting to change.

#### By T-shirt size and review

![Estimation by T-shirt size](img/d16-estimation.webp)

1. Finished items with effort, how many met their estimate, and effort against estimate overall.
2. Per size: the median effort of finished items against the table.
3. **Run the estimation review** to propose a new sizing table when sizes are off. The proposal goes to **Decisions**:

![The proposal to calibrate the sizing table](img/d17-calibrate.webp)

1. The proposal, for example *M 16 → 23 h*, with the finished items as evidence.
2. Only a person with the permission *Approve sizing models and calibration* (the delivery manager) can approve it. Approving changes the project's sizing table; finished work keeps its figures. If somebody changed the table in the meantime, the decision fails instead of overwriting it.

#### Suggest an estimate from similar items

When you add or edit an item, **Suggest from similar finished items** compares its title and description with the finished items, and suggests hours and a size from the ones that look most alike. No model is used: words that are rare count more, the title counts twice, and the same kind counts a little more.

![An estimate suggested from similar finished items](img/d28-similar.webp)

1. **Suggest from similar finished items**, in *this project* or in *all projects of the organisation* you may see.
2. The suggestion: the middle (median) of the effort the similar items took (their estimate when no effort was recorded), the nearest size in the sizing table, and how sure it is: *high* with four or more very similar items, *medium* with two, else *low*. **Use it in the form** copies the hours and size; nothing is saved until you press **Save**.
3. The similar items with their similarity, estimate, effort and the difference between them.

When nothing is similar enough, no hours are suggested and it says so.

## Workflows

A workflow runs steps in order and stops where a person must decide. The standard workflows follow the usual delivery cadence:

```mermaid
flowchart LR
  QP("Quarter planning") --> SP("Sprint planning")
  SP --> W("The sprint")
  W --> SR("Sprint review and closing")
  SR --> SP
  SR --> QC("Quarter closure with estimation review")
  QC --> QP
```

| Workflow | Run for | What it does | Where a person decides |
|---|---|---|---|
| Quarter planning (PI planning) | a quarter | checks the data, the epics' sizes, and the sized work against the capacity | if the data health is below 0.6, fewer than 80% of the epics are sized, or the work does not fit; then *Commit the quarter plan* |
| Sprint planning | a sprint | checks that the sprint is estimated and fits its capacity | if under 90% is estimated or the load is over 100%; then *Commit the sprint backlog* |
| Sprint review and closing | a sprint | done against committed, spill-over, unplanned work, effort against estimate | if done work has no effort or under 80% was done; then *Close the sprint* (open items go back to the backlog) |
| Quarter closure with estimation review | a quarter | delivery and estimation review, a calibration proposal if sizes are off | *Accept the figures*, then *Close the quarter* |
| Estimation review | the project | estimate against actual by size, development against QA | *Accept the review* (a calibration is a separate decision) |
| Data health review | the project | the data health score | if the score is below 0.7; then *Accept the data* |

![Workflows](img/d09-workflows.webp)

1. A workflow with its steps. Each step says what it checks and what happens when the check fails.
2. Workflows that are run for a sprint or quarter ask for it first. Choose it, then press **Start**.
3. A step that proposes a real change, such as closing the sprint, puts it in **Decisions**. The change is made only when it is approved.

![Runs of workflows](img/d09b-runs.webp)

1. A run, with the sprint or quarter it is for and everything it did.
2. A waiting run shows **Open the decision it waits for**. When that decision is approved, the workflow goes on; when it is rejected, it stops.

The estimation workflows need the module *Estimation intelligence* to be switched on (Settings tab, Modules). An organisation administrator can add the organisation's own workflows and switch workflows off.

## Import work from a spreadsheet

Delivery → **Import**. For teams that plan in Excel or export from another tool. The module *Spreadsheets* must be on.

1. Choose **A new source** (or a source you uploaded before), pick an `.xlsx` or `.csv` file and press **Upload and preview**. The first row holds the column names; columns such as *ID*, *Summary*, *Issue Type*, *Status*, *Epic Link*, *Sprint*, *Story Points* and *Original Estimate* are mapped by themselves.
2. Check the preview. Each row is **New**, **Changed** (with the old and new value), **Unchanged**, **Duplicate**, **Error** (with the reason) or **Missing from file**. Nothing is in the hub yet.
3. **Download errors and warnings (CSV)** to fix the sheet, or **Change the mapping** and preview again.
4. **Propose applying**. A person with the right approves it in **Decisions**; only then are the items created or changed. Each item remembers the file, sheet and row it came from.

Upload the same source again later: rows are matched by their ID, an empty cell leaves the field as it is, and items no longer in the file are kept, marked or archived as the source says. Never deleted.

![Preview of an uploaded spreadsheet](img/d18-import.webp)

### Templates, Jira, effort and conflicts

![Templates, Jira sources, effort upload and conflicts](img/d30-import-more.webp)

1. **Templates**: download an empty sheet for work items or for effort, with the right column names.
2. **Jira sources** (module *Ticketing*): give a name and a JQL query, then **Pull**. The issues come through the project's Jira connection and land in the same preview as a spreadsheet; nothing changes until the import is approved.
3. **Effort upload**: a sheet of *Item ID*, *Person*, *Date*, *Hours*. The preview marks each row as new, duplicate or error; **Propose** puts the effort in Decisions.
4. **Conflicts**: rows that changed in this hub after the preview was made, so the import did not overwrite them. Fields that this hub owns (setting `sync.hub_owned_fields`) are never overwritten by an import; each skipped change is listed here.

### Connectors: SonarQube, CI/CD, GitHub Issues, Azure DevOps, ServiceNow, HR

Delivery → **Import** → **Connectors**. They read (only *Write back*, below, writes, and only after approval). Without credentials on the server each one uses demonstration data and says *mock*; with credentials (see *Settings for the server* in the README: `SONAR_BASE_URL`, `SONAR_TOKEN`, `GITHUB_TOKEN`, `AZURE_DEVOPS_URL`, `AZURE_DEVOPS_TOKEN`, `SERVICENOW_BASE_URL`, `SERVICENOW_USER`, `SERVICENOW_PASSWORD`) it is *live*.

![Connectors with their schedule](img/d19-connectors.webp)

1. **Connectors**: what each system brings. SonarQube brings quality measures and CI/CD brings deployments straight away. GitHub Issues, Azure DevOps and ServiceNow bring work items into the same preview as a spreadsheet; nothing changes until the import is approved in Decisions.
2. Each connector has a **name**, its **settings** (a SonarQube project key, a repository `owner/name`, an Azure DevOps project and query, a ServiceNow table and query) and a **schedule**: by hand, every 15 minutes, hour, 6 hours, day or week. *Last pull* and *Next* show when.
3. **Test** checks the connection without bringing anything in: *live* or *mock*, whether the system answered, how many records it could read, and how long it took. Use it after putting credentials on the server.
4. **Pull now** pulls at once. A CI/CD run is recorded once, in the environment its name points to (`deploy-uat` → *uat*); give *environments* (`deploy-stg=staging`) when the names differ.
5. **Add a connector**, **Edit** or **Delete** it. Deleting a connector keeps what it brought. Jira sources are listed here too, so they can be scheduled.

![Adding a connector](img/d19b-connector-form.webp)

CI/CD can also come from **Jenkins** (setting *job*, for example `learn/deploy`; server settings `JENKINS_BASE_URL`, `JENKINS_USER`, `JENKINS_TOKEN`) and **GitLab** (setting *project*, for example `group/learn`; `GITLAB_BASE_URL`, `GITLAB_TOKEN`). Their builds and deployments are recorded like those of GitHub Actions. **HR system (leave)** brings leave into *Team* (`HR_BASE_URL`, `HR_TOKEN`).

![Jenkins and HR connectors](img/d29-connectors-more.webp)

1. An HR connector, pulled every day, so leave follows the HR system.
2. A Jenkins connector, pulled by hand.

### Write back to Jira and Azure DevOps

Items that came from Jira or Azure DevOps can be changed here (title, status, estimate) and the change written back to the source, so both stay the same. This is off by default: switch on the setting `sync.write_back` (and choose the fields in `sync.write_back_fields`; the Jira field of story points is `sync.jira_points_field`).

![Changes to write back](img/d30-write-back.webp)

1. **Write back to Jira and Azure DevOps** lists the items changed here since the last pull.
2. **Changes**: each field, from the value in the source to the value here.
3. Tick the items and **Propose writing back**. It waits in Decisions and always needs a person (action *sync.write_back*). Once approved the fields are written; *Last write* shows when. An item changed again after the proposal is left out, so only what was approved is written. When the source did not answer, **Try the failed again** writes them without a new approval.

## Change, archive and delete

- **Periods**: *Edit* changes the name, dates, capacity and goal. *Delete* is offered only for a planned, empty period; a running one is closed through the register.
- **Work items**: open an item. *Delete* works only for an item without effort, parts, an import or a decision; otherwise *Archive* it (it leaves lists and figures and keeps its history). Tick *Show archived items only* to find it and *Restore* it.
- **Effort**: *edit* or *remove* on a row of Effort. Only the person who recorded it, or a delivery manager. Effort in a closed sprint stays as it was measured.
- **Estimates**: every change is kept in *Estimate history*. In an active or closed sprint a reason is asked (for example *technical discovery*).
- **Why effort differed**: add a reason from the list on the item.

## The project dashboard

Overview shows a dashboard above the forecast. Every figure is read from the records by fixed rules; no model is used.

![Figures and the sprints chart](img/d17a-dashboard.webp)

1. **Figures**: share of the scope done (by estimate, with the hours), decisions waiting, open critical and high bugs, and the share of deployments that succeeded in the last 30 days.
2. **Sprints: committed and finished**: for each of the last eight sprints, the estimate in the sprint (blue) and the estimate of what was finished in it (orange). Point at a sprint (or move to it with Tab) to see its figures, effort and number of items.
3. **Table**: every chart can be shown as a table, with the same figures.

![The figures of one sprint](img/d17b-sprint-tooltip.webp)

![Work by status, open work by kind, deployments and code quality](img/d17c-status-deploys.webp)

1. **Work by status** and **Open work by kind**: counts of items (cancelled items left out).
2. **Deployments, last 30 days**: per environment, succeeded (✓, green) and failed (✕, red), from CI/CD connectors, the API or by hand.
3. **Code quality**: the latest value of each SonarQube measure and the quality gate.

### Burndown and burn-up of a sprint

Under the dashboard, **Sprint burndown** draws one sprint day by day.

![Sprint burndown](img/d22-burndown.webp)

1. The line under the title says what was committed, what is done and what is left today.
2. Choose a sprint; the running sprint is chosen first.
3. **Burndown** shows the hours left each working day against the *ideal* (dashed): a straight line from the committed hours to zero on the last day. **Burn-up** shows the work done rising towards the scope.

![Sprint burn-up](img/d22b-burnup.webp)

In the burn-up the *scope* line rises when work is added to the sprint after it started, so added scope is visible apart from slow progress. An item counts as done on the day it was finished (*done on*); an older item without that date uses the day it last changed, and the chart says so under it. Point at a day to see its figures, or press **Table**.

## Delivery forecast

Overview → **Delivery forecast** → choose a quarter or release → **Forecast**. The velocity comes from the work finished in the last closed sprints. You see the likely finish with an earliest and latest date, and a colour against the end date. **Grey** means there is not enough data (fewer than two closed sprints, or too little estimated), and the reason is said. When it is red, advice goes into Decisions.

![Delivery forecast](img/d19-forecast.webp)

### How likely each date is

The forecast also plays the rest of the work out 2,000 times (setting `forecast.simulations`). Each simulated future takes, sprint after sprint, the velocity of one of the closed sprints at random. This shows how sure a date is, not only the likely date.

![Range of simulated futures](img/d23-monte-carlo.webp)

1. **Range of 2,000 simulated futures**: how many futures finish in each week.
2. Half of the futures are done by the first date (*50%*), 85% by the second and 95% by the third. **Chance to be done by** the end date is the share of futures that finish in time.
3. The dashed lines mark the 50%, 85% and 95% dates. **Table** shows the same counts.

The same data always gives the same range, so a forecast can be checked again. A date to commit to is usually the 85% one.

### What if…

Under the forecast, **What if…** works the forecast out again with a change, without changing anything in the project and without advice in Decisions.

![What-if scenarios side by side](img/d18-what-if.webp)

1. **What if…**: for the period chosen above (or the whole project).
2. **Work added (h)**: hours added, or taken out with a minus. **Capacity change (%)**: +20 for one more person in a team of five, −20 for two people of ten on leave. Give the scenario a **name** and press **Compare**.
3. Each scenario is a row next to *As planned*: remaining work, velocity, sprints left, likely finish and range, how many days earlier or later than planned, and the health colour. **Clear** starts again.

A scenario can also take out single items and change single people:

![What if an item is taken out and a person leaves](img/d24-what-if-people.webp)

1. **Items taken out**: keys separated by commas (for example `DDMD-18`). Their open hours leave the remaining work; an unknown key is reported.
2. **People**: choose a person of the team, or *someone new*, and the change: *leaves (−100%)*, *half time (−50%)*, *joins* and so on. Each choice becomes a chip; × removes it. A person's share of the velocity is their hours per day × their time on the project against the whole team's; someone new counts as 8 hours a day.
3. The row shows the new velocity and finish, **85% sure** (from the simulated futures) and the **Chance by end date**.

## Team and capacity

Delivery → **Team**. Add the people of the project with their role, hours per day and the share of their time on this project (*share 0.5* is half time).

![Team and the capacity of a sprint](img/d20-team.webp)

1. **Edit** or **Remove** a person. A person with recorded effort cannot be removed; untick *active* instead.
2. **Capacity of a sprint**: choose a sprint. Capacity is *(working days − days off) × hours per day × share × focus factor*. The focus factor is a setting (`capacity.focus_factor`, 0.8).
3. Enter days off per person. **Use X h** copies the computed capacity onto the sprint.
4. **Load** compares what is assigned to each person with their capacity.

### Leave

Leave is a period with dates for one person: vacation, sick leave, training. Its working days inside a sprint (weekends and holidays left out) are taken off that person's capacity there; the capacity table shows them in **Leave**.

![Leave of the team](img/d27-leave.webp)

1. **Leave** in the capacity of a sprint: the days of leave of each person in that sprint.
2. **Leave**: every period of the chosen year.
3. **From where**: added by hand, uploaded as CSV, or from the **HR system**. Leave from the HR system is changed in the HR system only: the next pull adds, changes or removes it here.
4. **Add leave**: person, from, to, days (empty means every working day; *0.5* for half a day) and kind. **Upload leave as CSV** takes `person,from,to,days,kind`; the person is the name in the team, and unknown people are listed.

The HR system is a connector (*HR system (leave)* on the Import tab, see *Connectors*). It reads time off from 30 days back to 13 weeks ahead; people are matched by their name or e-mail in the team.

### Teams, locations and holidays

Each person can have a **team** (for example *Payments*) and a **location** (for example *Bengaluru*). The team chooses the sizing table of the person's items (below, *Sizing tables per kind and per team*); the location chooses their holidays.

![Holiday calendar of the project](img/d21-holidays.webp)

1. **Holiday calendar**: the project's own days. The organisation's calendar (Organisation settings → Delivery → *Holiday calendar*) applies to every project.
2. Each holiday has a date, a name and a location. A holiday without a location applies to everybody. Saturdays and Sundays are not counted, as they are not working days anyway.
3. **Add holiday**, **Delete**, or **Import a calendar** as CSV (`date,name,location`, up to 2,000 rows; rows already there are skipped, wrong rows are listed).

The capacity of a sprint now subtracts the holidays of each person's location: the table shows *holidays* per person, and the formula says so.

When a change of scope is proposed, Decisions shows its impact: hours added and removed, and the load of the sprint after the change.

### Test management, design tools, Slack and automation

More connectors under **Import** → **Connectors**, all read only, with demonstration data until the server has their credentials:

- **Xray** (setting *jql*, for example `project = DDMD AND issuetype = Test`; server settings `XRAY_CLIENT_ID`, `XRAY_CLIENT_SECRET`) and **Zephyr Scale** (setting *project*, the Jira project key; server setting `ZEPHYR_TOKEN`) bring test cases and the result of their latest run. They are recorded like a JUnit upload: a new case goes under the story it names, a result is added only when it changed, so **Quality and testing**, the daily test progress and Home show them.
- **Figma** (setting *file*: the file's address) and **Miro** (setting *board*: the board's address) link each frame or board item that names a story key (`DDMD-12`) or a requirement id (`REQ-PAY-F-003`) to that story. Nothing is changed in the design tools or in the work items. Server settings `FIGMA_TOKEN`, `MIRO_TOKEN`.
- **Slack**: put a Slack incoming-webhook address in the setting **notify.slack_webhook** (Settings, *Notifications*). Decisions that wait and the daily test digest then go to Slack as they go to Teams (`notify.teams_webhook`).
- **n8n, Temporal and other workflow engines**: put the engine's webhook address in **automation.webhook_url** (Settings, *Automation*) and a secret in the server setting `AUTOMATION_WEBHOOK_SECRET`. Each event of a decision (proposed, approved, carried out, rejected, deferred, failed; choose them in **automation.events**) is posted as JSON, signed in the header `X-Docgen-Signature` (`sha256=` HMAC of the body), after it is saved. For Temporal, point the address at a small bridge that starts or signals the workflow. The engine only hears what happened: to change something it calls the API, and its changes go through Decisions like everybody's.

## Quality and testing

Delivery → **Quality and testing** (modules *QA*, *Automation testing*, *SonarQube*). Release readiness, UAT sign-off and deployments are on **DevOps and release** (modules *Release*, *UAT*, *CI/CD*).

![Test cases, results and defects](img/d21-tests.webp)

1. **Test cases**: add, edit or archive a case, with the story it covers and its priority. A case with results is archived, not deleted.
2. **Record a result**: passed, failed or blocked. For a failure, tick *raise a defect*: a bug is created under the covered story.
3. **Upload JUnit XML** from Playwright, Selenium, Cypress, pytest or Newman. Each test becomes an automated case with its result.
4. **Defects**: the open bugs, with their severity.

### Daily test progress of a sprint

Every morning the QA team used to copy the results of their sheets and Jira into one report: how much of each feature's testing is done, what is pending and what blocks it. Delivery Intelligence now does that for them. **Quality and release** opens on **Daily test progress**, and the **Overview** shows the same figures in a card.

![Daily test progress of a sprint](img/d33-test-progress.webp)

1. **Choose the sprint and the day.** The current sprint and today come first. Pick any earlier day to see the report *as it was on that day*: only results recorded from the start of the sprint up to that day count. A day in the future is refused.
2. **The figures.** Test cases in the sprint (those linked to its stories, tasks and their epics), **executed** (passed or failed), the **pass rate**, **pending** (not run, blocked or failed) and **blocked**. Each figure shows the change since the day before, and *On the day* says how many results came in that day and from where (sheet, Jira, JUnit, by hand).
3. **Expected by now.** The share of the sprint's working days gone by. The trend chart draws execution and pass rate for each day against that line.
4. **By feature.** Each epic is a feature; a story without an epic is its own. A feature is **blocked** when a test is blocked or a high-priority defect is open under it, **behind** when its execution is more than the margin below the expected share (setting `qa.progress_margin`, default 0.15), **done** when every case passed or was skipped, otherwise **on track**.
5. **Blockers**: blocked tests, open defects against the sprint's work and blocked items, each with its reason. **Pending**: every case still to do, with its state, story and last note; search and pages for long lists.
6. **Download report** gives the day's report in Markdown, ready to paste into a mail, Teams or Confluence.

If no result has arrived for more than two days, the page says the figures may be stale, so nobody reads an old picture as today's.

#### How the results arrive

- **The team's sheet.** **Download the template** (CSV with *Test case ID, Title, Story, Result, Executed on, Executed by, Environment, Defect, Note*), or keep your own sheet: usual column names (*TC ID*, *Status*, *Execution date*, *Tester*, *Bug*…) are recognised, and words such as *Pass*, *OK*, *Fail*, *N/A* or *To do* become results. **Upload the sheet** shows a preview row by row (*new case*, *new result*, *unchanged*, or *error* with the reason) and records nothing; **Record the results** records it. Uploading the same sheet again the next morning adds only what changed. A case not known yet is created under the story given. It needs the permission to record test results (QA lead, team member or delivery manager); the others see the figures.
- **Jira test cases.** Import → Connectors → **Add a connector** → *Jira test cases*, with a JQL such as `project = LEARN AND issuetype = Test AND sprint in openSprints()`. A test issue counts for the story it *tests* (issue link) or else its parent; its status becomes the result through the setting `qa.jira_results` (for example `passed=passed, to do=not run, retest=failed`). Set the schedule to **every day** (or every hour) and the figures are ready before the stand-up, with nobody consolidating by hand.
- **Automated runs.** JUnit XML uploads (above) count the same way.
- **The Teams digest.** Switch on `qa.daily_digest` (with `notify.teams_webhook`) and after each scheduled Jira pull the day's summary is posted to Teams, at most once a day.

#### The agent, the assistant and MCP

The figures come from the agent **Daily test progress** (`test_progress`). It uses no language model: every number is counted from the records and can be checked. Run it from **Agents** with a sprint and a day; with *propose* it puts advice for behind or blocked features into Decisions. Ask the assistant *"How much of this sprint's testing is done?"*, *"What is blocking testing?"* or *"Show the QA report for yesterday"* (also *last Monday*, *18 Dec*, *2026-12-18*). It answers with the same figures and the day it used. From outside the platform, the same agent is the MCP tool `delivery_test_progress` (Help → Platform → *MCP: use the agents elsewhere*) and the endpoints `GET /api/projects/{id}/delivery/qa/progress`, `…/qa/progress/series` and `…/qa/progress/report` (Help → Platform → *API reference*).

![Code quality](img/d23-codequality.webp)

**Code quality**: record a measure by hand or upload a SonarQube export (JSON of `api/measures/component`).

### Release readiness, UAT sign-off and deployments

Delivery → **DevOps and release**, at the top.

![Release readiness with its gates and UAT sign-off](img/d22-readiness.webp)

1. Choose a release. Each **gate** shows its result, what is needed and how it was worked out. The gates are settings (`qa.gate_*`): pass rate, open critical defects, scope done, coverage, UAT and staging.
2. **Check and propose the release**: when every gate passes, approving the release is proposed in Decisions. It always needs a person. If the results change before approval, the decision is stale and must be proposed again.
3. **UAT sign-off**: add a stakeholder (a member of the project). Each stakeholder approves or rejects for themselves; a rejection needs a note.
4. **Deployments**: record a deployment per environment, with version, status and build. The list shows ten at a time; the arrows below it page through the rest.

## Traceability hub

Delivery → **Requirements** → **Traceability hub**: one line per story and bug, from its requirement to production.

- The row of boxes on top counts the stories that reached each step: **Requirement**, **Design**, **Code**, **Build**, **Tested**, **Deployed**, **In production**.
- Each line shows the requirement id (point at it for the statement) and its BRD, PRD and FRS; the Figma and Miro links; pull requests and commits; builds; tests passed; where it is deployed; incidents; and **what is missing**: no requirement, no code names it, no test case, failing or blocked tests, done but not deployed, an open incident.
- **Only with something missing** narrows the list to the gaps; search finds a key, a title or a requirement id.
- A link exists only when a record names the other one: the requirement id on the story, the story key in a pull request, commit, design item or incident. Nothing is guessed.

## Engineering and operations

Twenty-nine capabilities help between planning and production. Each one is a module: switch it on in **Settings → Modules** (they are off at first). They are shown where they are used:

| Where | What |
|---|---|
| **Requirements** | Requirement readiness |
| **Plan** | Dependency intelligence |
| **Team** | Resource skill intelligence |
| **Engineering Intelligence** | A. Repository: Code intelligence, Repository intelligence · B. Code review and quality: Code review intelligence, Pull request quality gate, Security intelligence, Technical debt intelligence · C. Development assistance: Development assistance, Developer workbench · D. Test automation: Automated test orchestration, Test automation intelligence · E. Engineering productivity: Engineering productivity |
| **DevOps and release** | Build: CI/CD intelligence, Build intelligence · Deployment: Deployment intelligence · Release: Release intelligence, Release readiness and notes, Feature flags · Environment: Environment management, Service versions |
| **Production and incidents** | Monitoring: Production monitoring, Monitoring and alerts · Incidents: Incident intelligence · Root cause and defects: Root cause intelligence, Production defects · Production quality |
| **Agile process** | Automated retrospective |

Each one opens as a pill. You choose its parameters at the top (a sprint, a release, a person, a number of days), and see a one-line summary, the figures (hover a figure to see how it is worked out), what needs attention, and tables with search and pages. **Download report** gives the same in Markdown. Under some of them is a form to bring data in. When there is no data yet, the screen says what is missing and where it comes from.

### Where the data comes from

| Data | How it comes in |
|---|---|
| Acceptance criteria, skills, dependencies | Forms under Requirement readiness, Dependency intelligence and Resource skill intelligence; the work item itself; the setting `skills.by_module` (for example `payments: java, spring; web: react`) |
| Pull requests and commits | Import → Connectors → **GitHub code** (needs `GITHUB_TOKEN` on the server), or a JSON export uploaded under Code intelligence (GitHub and GitLab field names are understood). A change belongs to the stories it names, for example *DDMD-12* in its title or branch |
| Builds | The CI/CD connectors (GitHub Actions, Jenkins, GitLab) now record every run as a build as well; other CI systems: JSON upload under CI/CD intelligence, or `POST …/builds` |
| Test suites and runs | Add a suite under Automated test orchestration: a GitHub Actions workflow (`owner/repo:workflow.yml`), a Jenkins job or a GitLab project. **Start** runs it in CI; *after deploy* queues it each time its environment gets a successful deployment (press **Start requested runs**). The CI job sends its result back to `POST …/test-jobs/{id}/result`, as figures or as JUnit XML |
| Security findings | Import → Connectors → **Dependabot**, or upload a Trivy, OWASP Dependency-Check, npm audit or SARIF report under Security intelligence. A new report of the same tool marks what disappeared as fixed |
| Environments | Under Environment management: **Add the environments from settings**, then edit each (address, owner). Reserve an environment for a test; **Check** calls its address |
| Incidents and errors | Import → Connectors → **Sentry** (`SENTRY_TOKEN`, `SENTRY_ORG`, optional `SENTRY_BASE_URL`) or **ServiceNow incidents**; or the form under Production monitoring |
| Error rate, response time, availability | Pushed by your monitoring tool to `POST …/service-measures` (an example is in Help → Platform → API reference) |

Without credentials on the server, each connector uses demonstration data and says *mock*.

### What each one tells you

- **Requirement readiness** checks every story of the next sprint against the definition of ready: description (`requirements.min_description_words`), acceptance criteria, estimate, priority, assignee, epic, open dependencies, module, test cases, and size (`requirements.max_item_hours`). The checks are a setting (`requirements.definition_of_ready`). Ready, partly ready or not ready, with what is missing.
- **Dependency intelligence** reads recorded dependencies, keys named in descriptions, and pull requests that name two items. It marks each one cross-team (from the team of each assignee) and cross-service (module), and *at risk* when the item waited for is open and planned later, due later, unassigned or blocked. It also finds chains and circles.
- **Resource skill intelligence** matches the skills an item needs (`custom.skills`, or `skills.by_module`) with people's skills (*python:4*, a level from 1 to 5) and their free hours in the sprint; it suggests people, and shows skills nobody has or only one person has.
- **Developer workbench** is one person's page: choose the person (yourself by default).
- **Code intelligence** and **Code review intelligence**: limits in the settings `code.stale_days`, `code.large_pr_lines`, `code.review_sla_hours` and `code.required_approvals`.
- **CI/CD intelligence** gives the four DORA figures from deployments to production (`cicd.production_environments`) with their band (elite, high, medium, low).
- **Security intelligence** counts days against `security.sla_days` and checks the gate `security.gate` (by default: no open critical, no overdue high). When the module is on, the security gate is also one of the gates of **Release readiness**. Accepting a risk or marking a false positive needs the right to approve releases and a note.
- **Technical debt intelligence** shows each item's score with its formula; its advice fits `tech_debt.capacity_share` of the next sprint.
- **Environment management**: stale after `environments.stale_days`; long drift after `environments.drift_days`.
- **Production monitoring** compares each service with `monitoring.slo` (availability, response time p95, error rate).
- **Root cause intelligence** looks `root_cause.window_hours` back from each incident. Confirm a cause under it, and tick *raise a bug* to make a bug of it.
- **Automated retrospective** works on the last closed sprint by default.

### Engineering Intelligence

The **Engineering Intelligence** tab groups its insights in five rows, A to E. It answers what the engineering work itself shows, next to what the plan says (Delivery) and what the documents say (Documentation Pipeline). Switch on the modules **Repository intelligence**, **Development assistance**, **Test automation intelligence** and **Engineering productivity** in Settings → Modules; they need Code intelligence, the Developer workbench and Automation testing.

**Where its data comes from**

| Data | How it comes in |
|---|---|
| GitHub branches, commits, pull requests and the files they change | Import → Connectors → **GitHub code** (`GITHUB_TOKEN`). Branches are recorded too; the setting `branches=no` leaves them out |
| GitLab merge requests, commits, branches | Import → Connectors → **GitLab code**, setting `project` (`GITLAB_TOKEN`, optional `GITLAB_BASE_URL`) |
| Bitbucket pull requests, commits, branches | Import → Connectors → **Bitbucket code**, setting `repo` (`BITBUCKET_USERNAME`, `BITBUCKET_APP_PASSWORD`) |
| SonarQube analysis of each pull request | Import → Connectors → **SonarQube pull requests**, setting `project` (`SONAR_BASE_URL`, `SONAR_TOKEN`). Matched to pull requests by number and branch |
| Semgrep, CodeQL and other scanner findings | Upload the SARIF report under Security intelligence, as before |
| Playwright, Cypress, Selenium (JUnit or TestNG), Newman, JMeter, k6 | Upload the report under **Test automation intelligence**: the format is recognised, you see a preview, then **Record**. The same file twice adds nothing twice |
| BrowserStack sessions | Import → Connectors → **BrowserStack** (`BROWSERSTACK_USERNAME`, `BROWSERSTACK_ACCESS_KEY`), or upload its sessions JSON |

Every connector only reads. Without credentials each one uses demonstration data and says *mock*.

**A. Repository intelligence**: choose a sprint (and a repository). Each story that needs code shows the furthest step its code has reached: *branch → commits → pull request → reviewed → merged*, with links. **Status mismatches** lists stories whose Jira status disagrees with the code (for example *In progress* with no branch after `code.stale_days` days, or *Done* with nothing merged) and the status that would fit; with *propose*, the advice goes to Decisions and a person decides. You also get progress by epic from the code next to progress from the status, activity per repository and per week, files changed per feature, and stories whose code spans several repositories.

**B. Pull request quality gate**: for each open pull request, its SonarQube gate and figures, open critical or high findings in the services and files it touches, and a verdict: *ready*, *ready, not analysed* or *hold*, with the reasons. Merging stays the developer's decision.

**C. Development assistance**: choose a story (by default your first open story of the sprint). The brief shows its acceptance criteria and blockers, the sections of the approved HLD, LLD, API and SRS documents that cover it, the existing files, endpoints and data models it touches, a suggested approach, and one unit test to write per acceptance criterion.
1. **Download context file** gives the brief as Markdown for a coding assistant: save it as `.github/copilot-instructions.md` (GitHub Copilot), `.cursor/rules/<key>.mdc` (Cursor) or reference it from `CLAUDE.md` (Claude Code). Tokens and passwords are removed.
2. **Draft with the local model** (needs the right to work on delivery): an approach, a code suggestion, unit tests or an explanation of a file of the brief. Only a model on your server is asked (`ai.enabled`, `ai.model`); with none, nothing is drafted. The draft is marked as written by a model and is not kept. The platform never commits, pushes, opens a pull request or merges.

**D. Test automation intelligence**: pass rate by tool and by type (UI, API, regression, load), **regressions** (passed last time, failing now), **flaky tests**, **failure clusters** (the same error), the slowest tests, results by browser and device, API tests, and **load tests** per request against `testing.load_p95_ms` (1000) and `testing.load_error_rate` (0.01).
1. **Generate test cases**: pick a story or the sprint. Positive, negative and boundary cases are proposed from its acceptance criteria; tick the ones to keep and **Save selected**. Nothing is saved before that.
2. **Evidence**: a failed result without a defect has a link to its evidence pack: error, stack excerpt, screenshot, trace and video links, browser or device, environment, version, and the code merged since it last passed. **Raise a defect** (needs *qa_work*) files a bug with that pack.
3. Recorded results are ordinary test results, so the **daily QA status** counts them.

**E. Engineering productivity**: choose a number of weeks (and a repository or a team of at least three people). Development cycle time, pull request cycle time with the wait for review, review delays against `code.review_sla_hours`, rework, development against QA effort (from logged hours and people's roles), build failure rate, defect introduction rate and the technical debt trend, each with its formula, by week, repository and service. **These figures describe the process. They are never broken down by person**, and the assistant declines questions such as *"rank the developers by commits"*.

### DevOps and release

The **DevOps and release** tab is its own module, with four rows: Build, Deployment, Release and Environment intelligence. Switch on **Build intelligence**, **Deployment intelligence**, **Service versions** and **Feature flags** in Settings → Modules (they need CI/CD, Release management and Environment management). CI/CD intelligence, Release intelligence and Environment management have moved here from Engineering and Operations; they work as before.

**Where its data comes from**

| Data | How it comes in |
|---|---|
| Builds and deployments | The CI/CD connectors (GitHub Actions, Jenkins, GitLab), as before; or `POST …/deployments/record` with the service, commit, artifact, duration and failure reason; or a JSON upload under Deployment intelligence |
| Container images | Import → Connectors → **Container registry**, setting `repository` (`DOCKER_REGISTRY_URL`, `DOCKER_REGISTRY_USERNAME`, `DOCKER_REGISTRY_PASSWORD`; empty address: Docker Hub). An image is linked to its build by the commit in its `org.opencontainers.image.revision` label. Other artifacts: JSON upload under Build intelligence |
| Versions running in each environment | Import → Connectors → **Kubernetes**, setting `namespaces` such as `dev=learning-dev, qa=learning-qa, uat=learning-uat, production=learning-prod` (`KUBERNETES_API_URL`, `KUBERNETES_TOKEN`, `KUBERNETES_CA_FILE`), and/or **Argo CD** (`ARGOCD_BASE_URL`, `ARGOCD_TOKEN`). Or record a version by hand under Service versions |
| Feature flags | Import → Connectors → **LaunchDarkly**, setting `project_key`, optional `environments` such as `production=prod` (`LAUNCHDARKLY_TOKEN`, optional `LAUNCHDARKLY_BASE_URL`) |

Every connector only reads. Without credentials each one uses demonstration data and says *mock*.

**Build intelligence** shows each build with its commit, the pull requests and stories behind that commit, and its artifacts; each artifact with its digest, build and where it is deployed now; builds without a commit, artifacts never deployed, and deployments of artifacts no known build made. Success rate, durations and the DORA figures stay in **CI/CD intelligence**.

**Deployment intelligence** shows deployments by environment and service, the failures with their reasons and what they carried, rollbacks and the rollback rate, and the approvals.
1. **Ask for a deployment approval**: environment, service, version and a note. The checks are worked out (release gates and security gate, tested in the previous environment, open incidents, failing test runs) and the request waits in **Decisions**. Environments that need an approval: `deployments.approval_required` (production by default); an approval stays valid `deployments.approval_hours` (24). Nobody approves their own request.
2. **Your pipeline asks** before it deploys: `GET /api/projects/{id}/delivery/deployments/approval?environment=production&service=payment-service&version=2.4.1` answers `allowed` true or false with the reason. When it then records the deployment with that `approval_id`, the approval is used. A deployment to production without one is flagged.
3. **Record a rollback** that your CD tool did: the bad deployment is marked rolled back and the version rolled back to is recorded. The platform itself never deploys or rolls back.

**Release readiness and notes**: choose a release and the target environment. One page with the scope, stories, pull requests and commits, builds and artifacts, test results, UAT, security and quality checks, the deployment readiness of each environment, approvals and feature flags, and a verdict *ready* or *not ready* with every reason. **Download release notes** gives Markdown written by rules: features, fixes, improvements, known issues, flags, versions to deploy and to roll back to. Risk and rollback stay in **Release intelligence**.

**Feature flags**: each flag in each environment in promotion order; stale flags (`flags.stale_days`, 30), flags on in production but off in an earlier environment, flags whose stories are all done, and flags that name no story.

**Service versions**: the version of each service in each environment, from Kubernetes or Argo CD when seen within `environments.observation_hours` (24), otherwise from deployments with a service or a version recorded by hand. It says in plain words where QA, UAT and production differ (*"web: QA is testing 2.0.3 while UAT has 2.1.0 and production has 2.0.3"*), flags **skipped testing** (a later environment runs a version an earlier one never had), test results that ran against an older version, a recorded deployment that differs from what is running, unhealthy or out-of-sync services and services missing from an environment.

### Production and incidents

The **Production and incidents** tab follows a problem from production back to the work that caused it, in four rows: Monitoring and observability, Incidents, Root cause and defects, and Production quality. Switch on **Monitoring and alerts**, **Incident intelligence** and **Production defects** in Settings → Modules (they need Monitoring).

**Where its data comes from**

| Data | How it comes in |
|---|---|
| Alerts and metrics | Import → Connectors → **Datadog** (`DATADOG_API_KEY`, `DATADOG_APP_KEY`, `DATADOG_SITE`), **Prometheus** (`PROMETHEUS_URL`, optional `ALERTMANAGER_URL`, `PROMETHEUS_TOKEN`) or **Grafana** (`GRAFANA_URL`, `GRAFANA_TOKEN`). Optional settings: `services`, `environments` such as `prod=production`, and `metrics` such as `error_rate=<query with {service}>` |
| Alerts pushed by the tool | A webhook to `POST /api/hooks/alerts/{project id}/prometheus` (or `grafana`, `datadog`, `generic`) with the header `X-Alert-Token: <ALERT_WEBHOOK_SECRET>`. Without the secret set the address answers *not found* |
| Errors | **Sentry**, as before |
| Incidents | Import → Connectors → **PagerDuty** (`PAGERDUTY_TOKEN`; settings `services`, `service_map`, `days`), ServiceNow incidents as before, or incidents identified from alerts |
| Change requests | Import → Connectors → **ServiceNow changes** (table `change_request`) |

Every connector only reads. Without credentials each one uses demonstration data and says *mock*.

**Monitoring and alerts**: what is firing now, alerts by service, alerts that started soon after a deployment (`observability.after_deploy_hours`, 2), critical alerts that have no incident, and noisy alerts that fire again and again (`observability.noisy_count`, 5).

**Incident intelligence**:
1. **Identify incidents from alerts**: firing critical or error alerts in production become an incident, or join an open one of the same service that started within `incidents.group_minutes` (30).
2. **Correlate**: each incident is linked to the deployment before it, the version running, the build and image, the commits and pull requests between that deployment and the previous one, their stories and epic, the release, and change requests in the `incidents.change_hours` (24) before it. Each link shows the rule that made it and how sure it is (high, medium or low), and whether the root-cause analysis agrees. Correlation runs by itself after each pull of alerts or incidents; **Correlate again** reruns it.
3. MTTA and MTTR by severity and by service, incidents per release, and incidents after change requests.

**Root cause** works as before and ranks the suspects.

**Production defects**: under an incident, **Propose a defect**. The defect's title, priority, service, release, stories and the evidence of the correlation are filled in. The proposal waits in **Decisions**; someone with *Approve delivery decisions*, and not the person who proposed it, approves it. Only then is the bug created in Delivery and, as `incidents.defect_targets` says (`delivery`, `jira`, `servicenow`), written to Jira and to ServiceNow (table `incidents.servicenow_table`: `problem` or `incident`). If a write fails, the Delivery bug stays and **Retry** sends it again under the same approval. If the incident changed after the proposal, nothing is created.

**Production quality** answers:
- *Which release introduced the most production issues?* Issues per release, and per ten stories.
- *Which microservices have recurring incidents?* Services with two or more, the days between them, and how often the cause is the same.
- *How much development effort is spent on production defects?* Hours on production defects against all hours logged, by service and by sprint.
- *Which features have the highest defect leakage?* Production defects against all defects of each feature.
- *What is the MTTR for each project?* Help → ask the assistant, or `GET /api/organisation/delivery/production-quality`, which lists only projects you may open.

### The agents, the assistant and MCP

Each of the twenty-nine is also an agent with the same name (Help → Platform → **Agents**). Run it by hand, in a workflow or on a schedule; with *propose*, its advice goes into **Decisions**. Nothing is changed by an agent: it never assigns, merges, deploys or rolls back. Ask the assistant, for example *"Which stories are not ready for the next sprint?"*, *"Which pull requests wait for review?"*, *"What is our deployment frequency?"*, *"Which environments are behind?"* or *"What caused the last incident?"*. Outside the platform, each one is the MCP tool `delivery_<name>` and the endpoint `GET /api/projects/{id}/delivery/insights/<name>`.

## Meetings

Delivery → **Meetings**. Record a meeting with its notes, or upload a Teams transcript (`.vtt`). **Preview** on each meeting opens its notes in a panel on the right, as they were recorded, with line numbers; the same is under Requirement Intelligence → Meetings (**Preview notes**) and in step 4 of a requirement run.

![A meeting with the items found in its notes](img/d24-meeting.webp)

1. **View** a meeting. Lines that start with *Action*, *TODO* or `[ ]` become action items; *Decision* or *Agreed* become decisions; *Risk* or *Blocker* become risks. `@name` or *owner: name* gives the owner, *by 4 Dec* the due date.
2. Tick the actions to keep and **Propose as work items**. After approval in Decisions they become tasks in the project.
3. A Teams webhook (setting `notify.teams_webhook`) posts a notice to a channel whenever a decision waits for a person.

### Suggestions by the local model

The rules find only lines written in a fixed way. **Ask the local model** reads the notes for actions written in plain sentences, such as *Ben will add tests by 8 January*. The model runs on this server (setting `ai.model`, default *local-fast*); nothing goes to an online service. It can be switched off with `ai.enabled`.

![Actions suggested by the local model](img/d25-meeting-model.webp)

1. **Suggested by the local model**: which model and when. Every suggestion is checked: its quote must be in the notes, the owner must be an attendee or in the team, and the due date must be after the meeting. What fails is left out and listed, with the reason.
2. Each suggestion is marked *model*, with its owner, due date and the line it was read from.
3. Tick the ones to keep and **Propose as work items**. As with the rules, they become tasks only after approval in Decisions.
4. **Ask the local model again** replaces the suggestions.

## Reports, trends and maturity

Delivery → **Reports**. The maturity assessment and the retrospective are on Delivery → **Agile process**.

![A sprint report](img/d25-report.webp)

1. **Write a report** for a sprint, quarter, release or the whole project. Every figure comes from the records; the text is written by rules, not by a model, so it is the same each time.
2. **View**, **Download** (Markdown), **Rewrite** after the data changed, or **Propose** it for approval. An approved report is marked so; if the data changes, the approval goes stale.

### Publish a report to Confluence

An approved report can become a page in Confluence. Publishing is an action of the register (*report.publish*) and always needs an approval.

![A report published to Confluence](img/d20-report-published.webp)

1. **Publish to Confluence** asks for the space key (or uses the setting `reports.confluence_space`; `reports.confluence_parent` puts pages under a parent page). It waits in Decisions. Once approved the page is written: a page with the same title in the space is updated (a new version), otherwise it is created. The row then shows **in Confluence** with a link (*demo* when Confluence is not connected).
2. **Publish again** after a later approval updates the same page. When Confluence did not answer, the row says *publishing failed* and **Try publishing again** writes the page without a new approval.

### A summary in words

**Add a summary in words** asks the local model to write a short paragraph from the figures of the report, under *Summary in words*. The rest of the report stays as the rules wrote it.

![A report with a summary in words](img/d26-report-summary.webp)

1. **summary by model** marks a report with such a paragraph, and the paragraph says which model wrote it.
2. **Summary in words again** writes it again, for example after *Write again*.

The paragraph is checked before it is kept: every number in it must be in the report. A summary with a number that is not (an invented figure) is refused and nothing changes. Approval of the report covers the summary too.

![Trends across quarters](img/d26-trends.webp)

Per quarter: committed hours (from the baseline, or the estimate), delivered hours, effort against estimate, say/do ratio and velocity.

![Baselines of a quarter](img/d27-baselines.webp)

1. **Freeze a baseline**: a snapshot of the committed scope of a quarter or sprint. It is proposed in Decisions.
2. **Compare**: what was added, removed or re-estimated since the baseline, and the say/do ratio.

![Versions of the sizing table](img/d28b-sizing.webp)

Every change of the T-shirt sizing table (by hand or by calibration) keeps the old table as a version. **Restore** an older version; it always needs approval.

![Delivery maturity assessment](img/d28-maturity.webp)

Answer each question with a level from 1 to 5. The app suggests a level from the records where it can, and shows what it looked at: items estimated, capacity set on sprints, baselines frozen, the sizing table calibrated, releases checked against their gates, automated tests and deployments recorded. Scores per dimension and overall are kept, so later assessments show progress. The dimensions are a setting (`maturity.dimensions`).

Organisation administrators see **Maturity across projects** under Organisation → Delivery:

![Maturity across projects](img/d31-maturity-compare.webp)

Each project with its overall level and the level per dimension (from the last assessment, else what the records suggest, marked *measured only*), next to the gap to the organisation's average. A gap of more than 0.4 below the average is marked.

## Finance

Delivery → **Finance** (only with the right *finance_view*, held by delivery managers).

![Finance of a project](img/d29-finance.webp)

1. Cost and revenue come from recorded effort × the rate of each person. A rate is chosen for the person, else their role, else the default; a project rate goes before an organisation rate.
2. **Budget** (setting `finance.budget`), burn, estimate at completion, margin and a health colour (amber from `finance.amber_burn`).
3. **Hours without a rate** shows effort that is not costed yet. It is shown only when some effort has no rate, so it is not in the picture.
4. **Rates** of the project: add, change or remove.

## Policies and where settings come from

Each kind of change has a policy:

- **Manual**: the app only recommends; people act themselves.
- **Needs approval**: the default. A person approves before the app acts.
- **Automatic**: the app acts by itself and records it. Only for changes that allow it; advice and the continuation of a workflow always need a person.

![A setting with where its value comes from](img/d10-settings.webp)

1. The setting, here the default policy.
2. **Comes from**: the platform, the organisation, a business unit or this project.
3. **Change** sets a value for this project; **Inherit** removes it again. A value locked above shows **Cannot change here**.

## Settings for the whole organisation

**Organisation**, **Delivery** (organisation administrators):

![Delivery settings of the organisation](img/d11-organisation.webp)

1. **Settings that projects inherit**: open it to set a value for the whole organisation or one unit. **Lock** stops lower levels from changing a value. For example, switch **Delivery core** on for every project under *Modules*.
2. Business units and departments.
3. Add a unit, inside another one if needed.

The same page also holds:

![Portfolio of the organisation](img/d31-portfolio.webp)

- **Portfolio**: every project you may see, grouped by business unit, client and vendor, with its latest data health and forecast.

![Workflow designer, integrations and rates](img/d32-designer.webp)

- **Workflow designer**: **Copy and change** a standard workflow, or start a **New workflow**. Each step is an agent, a condition, an approval or an action; move steps up or down. Your own workflows can be deleted; standard ones cannot.
- **Integrations**: what can connect (built or planned) and the module each needs. Untick *Allowed* to forbid one for the organisation.
- **Rates of the organisation**: default and per-role cost and bill rates, from a date.

**Platform**, **Delivery plans** (administrator of the platform):

![Plans and what each organisation may use](img/d13-platform.webp)

1. Which modules each plan contains: one row for each module, one column for each plan. Modules marked * are planned and not built yet.
2. The plan of each organisation, and what it may use. *No restriction* means every module that is built. Planned modules are listed after it, as not built yet.

## Try it with the demo project

The person who runs the server can create the demo project of these pictures, with five demo accounts (delivery manager, project manager, team member, QA lead, administrator):

```
cd backend && .venv/bin/python -m app.delivery.demo
```

A demo project made before 19 December 2026 gets the data of the new tabs (team, tests, meeting, report, rates, baseline, maturity) with `.venv/bin/python -m app.delivery.demo --extend`; nothing already there is changed.

The demo project has two quarters with six sprints, sized epics, stories with tasks, and recorded effort. Sprints 1 and 2 are closed, and Sprint 3 is running. Quarter planning for Q1 2027 waits because an epic has no size, and a calibration of size M is proposed. It also has a team, test cases with results and a defect, a JUnit report, code quality, a staging deployment, a UAT stakeholder, a meeting, a sprint report, rates and a budget, a frozen Q1 baseline, a maturity assessment and a forecast.

Sign in as `demo.dev` to propose, as `demo.pm` to approve and to sign UAT, as `demo.qa` for tests, as `demo.dm` for the settings, finance and to approve estimation and releases, and as `demo.admin` for the organisation pages. Change or deactivate the demo accounts in **Organisation**, **People** when you are done.

## What comes next

All integrations of the catalogue are built: spreadsheets, Jira, JUnit, SonarQube, CI/CD (GitHub Actions), Teams transcripts, Confluence (reports), Azure DevOps Boards, GitHub Issues and ServiceNow. Live connections need their credentials on the server; without them each one uses labelled demonstration data. Jenkins, GitLab and an HR system (leave) are built too, and changes can be written back to Jira and Azure DevOps after approval. Meeting notes and report summaries can be read and written by a local model, always checked against the records. Next: the assistant answers about burndown and the range of the forecast.
