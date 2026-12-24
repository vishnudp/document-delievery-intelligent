# How to use the documentation pipeline

This app turns Jira issues, Confluence pages and code into documents: overview, SRS, HLD, LLD, SDD, API documentation, diagrams and a user manual. You decide what is used, read the drafts and approve them. You choose which version appears in the docs site, and can write it to Confluence.

```mermaid
flowchart LR
  A("Choose features") --> B("Approve sources")
  B --> C("Approve requirements")
  C --> D("Write documents")
  D --> E("Review and approve")
  E --> F("Docs site")
  C -.-> G("GAP analysis, optional")
  D -.-> H("User Manual and Gap Analysis with Playwright, optional")
```

## Step by step, with pictures

Follow the orange numbers in each picture, in order. The strip above each picture shows where you are: green is done, orange is now. The pictures show a demo project with made-up data.

### Step 1. Create the project

![You are at step 1 of 10](img/flow-1.svg)

Press **Documentation Pipeline** at the top. It opens on its list of projects.

![The Projects page with the button Create project marked](img/01a-projects.webp)

1. Press **Create project**.

![The form for a new project with three places marked](img/01b-new.webp)

1. Type the name of the project. Product, client, vendor and description are optional.
2. Under **Document and publish**, choose the first release (quarter) to document. The fields under **Plan and deliver** are for Delivery Intelligence; you can leave them as they are.
3. Press **Create project**. A page says that the project is ready. Press **Open in the Documentation Pipeline**.

The pipeline opens at step 1, **Start**. Run it once with **Run readiness check**: it checks whether Jira, Confluence, GitHub and the model answer. Under **Models to check**, choose the model the project uses: every model checked is loaded into memory. Local models are checked one after another, so the computer is not overloaded, but checking all of them takes longer. If a model answers but fails the check, the step says so and the table of models shows why: choose another model and run the step again. While the check runs, **Stop this step** ends it, for example when it takes too long or the computer gets busy; run it again later. **Features from Jira** works only after this step is done.

> A new project starts with Jira, Confluence and GitHub switched off. Before step 2, an administrator ticks them in the project's **Settings**, **Sources and code**, under **Sources**, and saves.

**➜ Next: choose what to document.**

### Step 2. Choose the features

![You are at step 2 of 10](img/flow-2.svg)

Open **Features and documents** in the menu.

![Choosing features from Jira, with four places marked](img/02-features.webp)

1. Press **Features from Jira**.
2. Choose the quarter.
3. Tick the features.
4. Press **Create documents**. A new run opens at step 5 of the pipeline.

> **No Jira for some features, or for all of them?** See [Use files instead of Jira](#use-files-instead-of-jira).

**➜ Next: choose the documents for these features.**

**To see what you have for a quarter:**

![The quarter list, and the link to the features Jira has for a quarter that is still empty](img/02b-quarters.webp)

1. Choose the quarter. The number is how many of its features are in your list.
2. When it is 0, press this link to choose from the features Jira has for that quarter.

> The **Quarter** list on this page has every quarter of the project. A quarter that is missing is added in **Settings, General**.

### Step 3. Choose the documents

![You are at step 3 of 10](img/flow-3.svg)

![Step 5 of the pipeline, with the list of documents marked](img/03-documents.webp)

1. **All** ticks every document, **Recommended** only those the app advises, and **Choose** lets you tick them yourself. A new feature starts with **All**.
2. Tick the documents you want. "Needs C." means that the document is built on C, so keep C ticked.
3. Press **Confirm documents**.

**➜ Next: say where the information is.**

### Step 4. Add the code and check the sources

![You are at step 4 of 10](img/flow-4.svg)

**First, add the code.**

![Step 6 of the pipeline, adding repositories](img/04a-repositories.webp)

1. Paste the link of a repository under its kind, such as frontend or backend.
2. Press **Add repository**. With **Set branch** you can choose another branch.
3. Press **Discover sources**. The app looks for documents in Jira and Confluence.

To use your own files for a feature instead, open the feature, choose **Uploaded files only** beside **Read from**, and press **Upload files**.

**Then, check what was found.** This decides how good the documents will be.

![The list of sources, with the column Use and the column Found because marked](img/04b-sources.webp)

1. Untick everything that is about another feature.
2. "Found because" helps you decide. Look closely at sources marked "Suggested": only their title fits.

**For API documentation, add Swagger or Postman.** This is optional.

![The part Swagger and Postman, with the link field, Add link and the upload marked](img/04d-swagger.webp)

1. Paste the link of the Swagger page or of its JSON or YAML file, or a Postman collection link.
2. Press **Add link**. It appears in the list above with its number of operations.
3. If the link needs a sign-in or is inside your office network, press **Upload Swagger or Postman file** instead.

For a link that every run should read, use **Settings, Sources and code, Swagger links**. See [Swagger and Postman](#swagger-and-postman).

**Last, finish the step.**

![The button Confirm sources at the end of the page](img/04c-confirm.webp)

1. Press **Confirm sources** at the end of the page.

**➜ Next: approve these sources.**

### Step 5. Approve the sources

![You are at step 5 of 10](img/flow-5.svg)

![Gate A, with the summary, the comment and the button Approve marked](img/05-approve-sources.webp)

1. Check the summary of each feature.
2. Write a comment, if you like.
3. Press **Approve**. The versions of the sources are now fixed, and the app reads them.

**➜ Next: wait for steps 8 and 9, then check the requirements.**

### Step 6. Approve the requirements

![You are at step 6 of 10](img/flow-6.svg)

![Gate B, with a contradiction and the buttons Accept and Reject marked](img/06a-requirements.webp)

1. Decide each contradiction: which of the two is correct?
2. **Accept** or **Reject** requirements. **Edit wording** changes the text. What you do not reject is accepted when you approve.

![The decision at the end of Gate B](img/06b-approve.webp)

1. Write a comment, if you like.
2. Press **Approve**.

Step 11 then reads the code. In step 12, a technical person approves what was found there, in the same way.

**➜ Next: let the app write.**

### Step 7. Write the documents

![You are at step 7 of 10](img/flow-7.svg)

After Gate C, step 13 opens but does not start by itself: choose the **Model** that writes and press **Generate documents**. This can take hours with a local model. You can close the page, but do not restart the backend: a restart stops the writing, and the step must then be run again. To end it early, press **Stop this step** while it runs: the documents that are finished are kept, and running the step again writes only the rest. While a step runs, its progress shows the time so far, the share done and, once it can be judged, about how many minutes are left. **Tell me when it's done** shows a notice from the browser and a ✓ in the tab title when the step ends, so you do not need to watch the page.

When it has finished:

![Step 13 when it has finished, with Edit, Regenerate and Regenerate all marked](img/07-write.webp)

1. **Edit** corrects a text yourself. No model is needed.
2. **Regenerate** writes one document again.
3. **Regenerate all** writes every document of the feature again.

Regenerate asks first:

![The window of Regenerate, with the model, what should change and the button marked](img/07b-regenerate.webp)

1. Choose the model under **Written by**. A smaller model, such as local-fast, writes faster on a computer without a graphics card, but less well.
2. Write what should change, if you like.
3. Press the button. When nothing has changed and you choose no other model, the saved text is used again and no model is called.

If step 13 stopped, for example after a restart, choose the model and press **Run again: generate documents**.

Step 14 then draws the diagrams and checks the documents.

**➜ Next: read what was written.**

### Step 8. Read, correct and approve

![You are at step 8 of 10](img/flow-8.svg)

![Step 15, with Preview, Edit and Approve marked in the row of a document](img/08a-review.webp)

1. **Preview** opens the document in a panel on the right, over the page. Read it there; **HTML** and **Markdown** download it, **Close** (or Esc) closes the panel. In the document reader of a step and on the docs site, **Open in side panel** opens the same panel.
2. **Edit** lets you correct it yourself, without a model.
3. **Approve** it when it is right.

**To correct a text,** press **Edit**:

![The editor, with four places marked](img/08b-edit.webp)

1. Choose the section.
2. Press **Edit** next to a paragraph and change the text.
3. Press **Apply**.
4. Press **Save as draft**, or **Save and approve**.

**➜ Next: show the documents to your readers.**

### Step 9. Publish in the docs site

![You are at step 9 of 10](img/flow-9.svg)

Open **Features and documents** in the menu.

![The list of all documents, with three places marked](img/09a-publish.webp)

1. Tick the documents.
2. Press **Show selected in the docs site**. A window lists the versions; press **Show**.
3. Press **Open docs site**. It opens in a new window, so your list stays open.

This is what readers see:

![The home page of the docs site](img/09b-docs.webp)

In the docs site:

- **Back to the project** (top left) returns to the pipeline of the project.
- **Version**, above each document, lists every version of it. Choose one to read it. With the right to choose versions, **Show version N on the site** makes readers see it from then on.
- **Search** (Ctrl K) leaves out filler words such as *how*, *to*, *in*, finds plurals and the start of words, and lists the sections that match most words first.

**➜ Next, if you want: compare the requirements with the code.**

### Step 10. GAP analysis

![You are at step 10 of 10](img/flow-10.svg)

Open **Pipeline** in the menu and choose **GAP analysis** at the end of the list of steps. Then open a feature.

![The GAP analysis, with five places marked](img/10a-gap.webp)

1. Choose **Without Playwright** or **With Playwright**. With it, the running portal is opened as well.
2. Choose the repositories and their branches.
3. Type words to look for, if the code uses other names than the feature.
4. Choose how much the model should check.
5. Press **Generate GAP analysis**.

When it has finished, you see the results in groups:

![The result of a GAP analysis](img/10b-gap-result.webp)

Open a group to see each requirement and the code that was found. Check the results in the code before you rely on them.

Then decide for each result what happens with it:

![The three buttons under a result](img/10c-actions.webp)

- **Create ticket** prepares a ticket. You read it, change it and send it.
- **Link existing ticket** shows open Jira tickets about the same subject.
- **Dismiss / false positive** takes the result out of the gaps, with your reason.

![A prepared ticket](img/10d-ticket.webp)

Before the first ticket, an administrator or a documentation lead chooses the tool in **Settings**, **Tickets**. More under [GAP analysis](#gap-analysis-is-it-in-the-code).

**➜ Next, if you want: add a user manual with pictures of the real screens.**

### Extra. Add User Manual/Gap Analysis with Playwright

This adds one new document. No step of the pipeline runs again, and the other documents stay as they are.

**First, once for the project:** open **Settings**, **Portals**.

![The settings of a portal, with three places marked](img/11a-portal.webp)

1. Enter the name and the address of the portal.
2. Choose how each role opens it. A new role opens it **as a visitor**: no account and no sign-in. For screens behind a sign-in, press **Sign in**. This saves the settings too. To go back, press **Open as visitor**.
3. Without a sign-in, press **Save settings**.

![Signing in to the portal inside the app, with three places marked](img/11f-sign-in.webp)

1. Enter the user name and the password of a **test account** and press **Fill in**.
2. In the picture, tick "I'm not a robot" if it is there, and press the log in button of the portal.
3. When the app says that the page no longer asks for a sign-in, press **Save the sign-in**.

**Then, for each feature:** open **Pipeline**, choose **User Manual and Gap Analysis with Playwright** at the end of the list of steps, and open the feature.

![What Playwright does for a feature, with five places marked](img/11b-setup.webp)

1. Tick **Use Playwright for this feature**.
2. Choose what it is used for.
3. Choose the portal and the role.
4. Enter the start pages of the feature, one on each line. A visitor cannot open pages that ask for a log in. Leave the field empty, and the app starts at the home page of the portal.
5. Press **Save**.

![The tab User Manual/Gap Analysis with Playwright and its button, marked](img/11c-add.webp)

1. Choose the tab **User Manual/Gap Analysis with Playwright**.
2. Press **Add User Manual/Gap Analysis**. It takes about 5 seconds for each page.

The document also shows your last GAP analysis **with Playwright**. To have it inside from the start, run the GAP analysis (step 10) with **With Playwright** first, and then add the document.

![The finished manual and the pictures of the screens, with four places marked](img/11d-result.webp)

1. Open the manual, read it, and approve it there.
2. Press **Show in the docs site**.
3. After a new GAP analysis with Playwright, press **Make a new version with the newest screens and GAP analysis**. Approve this version too, and show it in the docs site.
4. Look at the screens that were read, and at the screen check below them.

This is a part of the manual:

![A screen in the manual, with what can be done on it](img/11e-manual.webp)

**✔ Done.** The rest of this page explains each part in more detail.

## Use files instead of Jira

For each feature you decide whether its documents come from Jira and Confluence, or from files that you upload. Some features can use files while the others use Jira. You can also switch all of them at once.

> Did you start from **Features and documents**? Then the run begins at step 5. Make the choice in step 6, and upload the files there.

1. **In step 2,** save the list of features. The column **Documents** then has a choice for each feature. Choose **Uploaded files only** where you want files. For all features, press **Use uploaded files for all**. If you know before saving that all of them use files, choose that above **Save import**.
2. Continue to **step 3.** A feature that uses files only is not looked up in Jira. Under each feature, choose the **Type** of the document and press **Upload files**. You can pick several at once: PDF, Word, text, Markdown, HTML or images, up to 20 MB each. Scans are read in step 8.
3. Go on as usual. Step 6 reads nothing from Jira and Confluence for these features. Code, Swagger and Postman work as before.

![Step 2, with the choice for all features and the column Documents](img/02c-files-or-jira.webp)

**1** switches all features to uploaded files. **2** switches one feature.

![Step 3, with one feature that uses Jira and one that uses an uploaded file](img/04f-files.webp)

**1** is where the documents of the feature come from. **2** is an uploaded file with its type. **3** uploads more files.

![Step 6, with a feature that uses uploaded files only](img/04g-files-step6.webp)

**1** asks for the code of the feature: add a repository, or write why it is fine without one and press **Continue without it**. **2** is the same choice as in step 3. **3** lists the uploaded files that will be read.

- **Both together:** leave a feature on **Jira and Confluence** and upload files as well.
- **Change your mind:** change it in step 3 or in step 6. If you go back to Jira in step 6, press **Discover sources again**. If no Jira issue fits for certain, open step 3 and choose it.
- **Switching to files in step 6** takes out what was found in Jira and Confluence for that feature. Files and links that people added stay.
- **The next run** starts with the same choice and the same files.
- **Jira off for the whole project:** untick it in **Settings**.

## Without a Jira issue

Have no Jira issue for a topic, such as deployment or security? Use **Features and documents**, **Create without Jira**. You name the topic, choose the code and get drafts without the other steps.

## The pages

The top line says where you are. The name of each level stands above its choice, and the level you are on is highlighted.

![The top line with Platform, Organisation and Project, each with its choice](img/14-top.webp)

| At the top | What to do there |
|---|---|
| **Platform** | Only for administrators of the platform. Press **All organisations** to manage them |
| **Organisation** | Press its name to see its projects. The arrow beside it changes the organisation, if you belong to more than one |
| **Project** | **Start here:** open **Choose a project** and pick one. **All projects** in the same list leads back |

The menu below belongs to the level you are on:

| Level | Menu | Who sees it |
|---|---|---|
| Platform | Organisations, Models, Administrators | Administrators of the platform |
| Organisation | Projects, Features and documents, Docs sites, Organisation | Everybody; **Organisation** only for its administrators |
| Project | Pipeline, Features and documents, Settings, Docs site | The people of the project. Readers see the docs site |

**Before logging in**, the public home page shows the sparkle logo of the platform, **Docs site** and **Log in** at the top, what the platform does, and the form to log in. **Ask the assistant** (bottom right) answers questions about the platform, and the round button on the right edge switches between Light, Dark and the computer's theme.

**After logging in**, the **Home** dashboard opens. On top, **Parts of the platform**: Requirement Intelligence (step 1, define the product), Delivery Intelligence (step 2, plan and deliver) and the Documentation Pipeline (step 3, document what was built), with how many projects you can open, the Assistant and the Help centre.

Under the welcome:

* **First steps** (one short line once all are done): connect Jira, add people, create a project, start a requirement run and a documentation run, plan the first sprint. Each is ticked by itself from what is recorded; **Next** (at the top right) opens the page for the next one. **Hide** removes the list in this browser.
* **My work**: the open items assigned to you in Delivery Intelligence, blocked items and those of a running sprint first. Home starts with what matters to you: people who approve see **Waiting for me** first, people who do the work see **My work** first.
* **Waiting for me**: every approval across the three parts that your roles allow you to give, the oldest first: run steps at an approval gate, Delivery decisions (not your own proposals) and documentation update proposals. **Open** goes to the page where you decide.
* **Compact view** (top right of the welcome, and on the Plan page) hides the explanations and secondary sections and keeps every figure, for example on a projector; **Show details** brings them back. The choice is kept in this browser.
* Words with a dotted underline show their meaning when you point at them; all of them are in the **Glossary** (Help centre, Platform). For showing the platform to others, see the **Demo walkthrough** in the same place.

Below them, **Across your projects** shows the state of every project you may see, read from the records by fixed rules (no model):

```mermaid
flowchart TB
  subgraph REC["Records of each project you may see"]
    R1["Requirement runs"]
    R2["Quarters, sprints,<br/>work items, worklogs"]
    R3["Dependencies"]
    R4["Test cases, runs, bugs,<br/>UAT sign-offs"]
    R5["Deployments"]
    R6["Documentation runs"]
  end
  RULES["Fixed rules<br/>(the Plan page's rules for effort;<br/>no model)"]
  REC --> RULES
  RULES --> K1["1 · Define<br/>requirement runs"]
  RULES --> K2["2 · Plan<br/>the quarter"]
  RULES --> K3["3-5 · Deliver<br/>sprint, effort, blockers and risk"]
  RULES --> K6["6 · Test<br/>tests and bugs"]
  RULES --> K7["7 · Release<br/>deployments"]
  RULES --> K8["8 · Document<br/>documentation runs"]
```

*The eight cards follow the life of a project. Every figure is computed from the records when the page opens; each one links to the page that details it.*

![Across your projects on Home: the Project, Quarter and Sprint filters, the tiles, and the cards 1 Define to 4 Deliver effort](img/home-figures.webp)

* **Project**, **Quarter** and **Sprint** narrow the figures. Quarter and Sprint can be chosen once a project is: Quarter lists that project's quarters (or the running one), and Sprint the sprints of the chosen quarter. **Clear** shows every project again.
* The tiles: open work items, effort logged against the estimate, **Blockers** (share of open items that are blocked, or that wait on an item not finished), **At risk** (share of open items past their due date, or left in a sprint that has ended), deployments succeeded and decisions waiting. A green, amber or red edge shows how the share stands.
* The cards follow the life of a project, each with its stage: **1 Define** requirement runs, **2 Plan** the quarter, **3 Deliver** the sprint, **4** effort, **5** blockers, risk and forecast, **6 Test** tests and bugs (QA), **7 Release** deployments, **8 Document** documentation runs. Each card says in one sentence what it shows, for example "3 of 23 open items are blocked (13%)".
* **Full view** opens a card in a large popup, as a chart or as a table of its figures. The table has a drop-down for each column that names something (Project, Quarter, Sprint, Environment, Status), a search box, **Sort by** with **Order**, and **In sections** to keep the rows under their project or quarter. Finished work and successes are green, failures and effort past the estimate red; **Clear filters** shows every row again.
* **Quarters and sprints:** with every project shown, the Quarter card lists each project's quarters and the Sprint card the sprints of its running quarter, the running one first. Effort, blockers and risk, tests and bugs, and deployments show each project as a whole, then each of its quarters as a section that opens and closes (▸ / ▾), with a row for every sprint of it; the running sprint is marked ●. Only the running quarter of the top project is open at first; **Expand all** and **Collapse all** open or close every section. Under each project's name, its own **Quarter** and **Sprint** drop-downs narrow that project's rows. The full view's chart also has a **Project** drop-down, and its table Project, Quarter and Sprint columns with their own drop-downs. With a project chosen and every quarter, the cards show each quarter, and every sprint under its quarter.
* Counts by state (runs waiting for a person, running, failed and completed; deployments succeeded, failed and rolled back) show as coloured chips; a zero is faded.
* **Many projects:** a card shows **All projects** first, then the 5 latest projects (those with a running quarter or sprint first, then by their latest period or run). Each project is a section that opens and closes (▸ / ▾): only the top one is open at first, and **Open ↗** goes to the project. A card shows the last 3 quarters of each project and the last 3 sprints of each quarter (the running one, then the latest begun, then those to come). **Full view** shows every project and every quarter and sprint; its table's sections open and close too, with **Expand all** and **Collapse all**.
* **Every figure is a link.** A figure of one project opens the page that details it (Plan, Work, Quality and testing, DevOps and release, Decisions). With every project shown, a tile scrolls to its card and a figure in a sentence opens the card's full view. The figures in a table link too.
* **Effort past the estimate is red**, past the dashed line at 100%, with the hours over. The note below lists how many items took more effort than estimated and how many have no reason yet: click the figure for the list. Each item opens on the Work page, already found and open, where the reason is recorded (the reasons are also on Plan, Estimation, **Deviation report**).
* **Tests and bugs:** the pass rate opens the test cases by latest result (Passed, Failed, Blocked, Skipped, Not run yet), each with the work item it tests and the bug it raised; the bug figures open the open bugs, critical or high first.
* With a quarter or sprint chosen, the cards show that period: its items, its effort, its tests, and the deployments made between its dates. Runs and decisions waiting stay for the whole project. The top bar starts with the organisation's logo (its initials until an administrator adds one under **Organisation**, **General**), then the **Home** icon. Theme (Light, Dark or the computer's) is the round icon beside your name, and **Help** is the last item of the menu.

**One project for both parts.** A project follows the agile life cycle: it is planned and delivered in Delivery Intelligence, then documented and published by the Documentation Pipeline. **Create project** (on Home and on both lists of projects) opens one form: the project, how it is delivered (way of working, dates) and how it is documented (first release, docs site address). The project then appears in both parts. Jira, Confluence, repositories and models are set afterwards in its **Settings**.

The platform has two parts, switched at the top: **Delivery Intelligence** (first) and **Documentation Pipeline**. Each opens on its own list of projects with a button to create one, and has its own name in the top left and its own menu; Delivery Intelligence is not opened from the pipeline's menu. A first visit opens the part you used last, or Delivery Intelligence.

**Help** at the top opens the guide of the part you are in. **← Help centre** above every guide lists the guides of all parts: Delivery Intelligence, Documentation Pipeline, Assistant and Platform. Your name at the top right opens the profile menu: your roles, **Theme** (Light, Dark or System), Change password, Help and Log out.

A project opens on **Pipeline**. Every menu item and tab is a link: it can be opened in a new tab, and the browser's Back and Forward move between pages. A page your role may not open (an old link to Platform or Organisation, for example) takes you to the projects.

An administrator can switch off items of the project menu, see "Choose the menu of each project". So a page can be missing in your project.

| Page | What it is for |
|---|---|
| Projects | All projects. Create, open, archive or delete one. |
| Pipeline | The 19 steps of a run, for one or more features. Below them: **GAP analysis** and **User Manual and Gap Analysis with Playwright**. |
| Features and documents | Every feature with every version of its documents. Write, regenerate, download or delete single documents. |
| Docs site ↗ | The documents as a website, with search. It opens in a new window. |
| Settings | Jira queries, repositories, portals, models, master prompt, people and roles, the docs site, Confluence, and tickets. |
| Help | At the top right: this guide, "What it can do", and for administrators "Deployment": how to run the app on a server. |
| Organisation | For administrators of the organisation: its name and logo, the menu of each project, its people, its connections to Jira, Confluence, GitHub and other tools, its limits, what was changed, and **Usage and cost**. |
| Platform | For administrators of the platform: all organisations on this installation, the models, and who else runs the platform. |

## The 19 steps

Most steps run by themselves. These need you:

| Step | What you do |
|---|---|
| 1 Start | Name the project and choose quarters, sources and models. |
| 2 Bulk import | Pick features from Jira, or paste names, keys or links. Choose for each feature, or for all: Jira and Confluence, or uploaded files. |
| 3 Parse and resolve | Choose the right Jira issue where several fit. One feature can have several issues. Upload files for a feature here. |
| 4 Action per feature | Create, update or skip. |
| 5 Document selection | Choose the documents. You can add a document type of your own. |
| 6 Source discovery | Check sources, repositories and branches. The repositories are listed by part, such as frontend and backend; untick what the feature does not need. Upload files, or switch a feature between Jira and files. Add Swagger or Postman. |
| 7 Gate A | Approve the sources. Their versions are then fixed. |
| 10 Gate B | Approve the requirements and decide conflicts. |
| 12 Gate C | Approve what was found in the code. Can be switched off in Settings, Documents. |
| 15 Gate D | Approve the documents, edit them, or request changes. |
| 17 Gate E | Publish with a pull request. Only with a docs repository. |

Steps 8, 9, 11, 13, 14, 16 and 18 work by themselves. Step 14 also draws the diagrams. Step 19 checks whether sources have changed since the documents were written.

### Change something later

Every finished step can be changed, also the approvals. Nothing is deleted.

| You want to | Do this |
|---|---|
| Add or take out documents | Open step 5 and tick or untick them. Sources and approvals stay. Press **Write them now** for new ones. |
| Write a document again | Press **Regenerate** next to it in step 13 or 15. The app asks first. |
| Change sources, requirements or features | Open the step and press **Change this step**. The steps after it then have to run again. |
| Use files instead of Jira, or Jira again | Open step 3 or step 6 and choose it beside **Read from**. The steps after it then have to run again. |
| Go back because you opened a step by mistake | Press **Put it back**. This works as long as you have changed nothing. |

**When a step shows a problem,** you can often go on: "Continue anyway" in steps 3 to 6, "Approve with the known errors" in step 15, and "Finish without publishing" in steps 16 and 17. The app records what you accepted.

### Choosing the right branch

The main branch is not always the newest. In step 6 each branch shows the date of its latest commit. Choose one from the list, or choose **Type or pick another branch…** to use any other.

### Checking the sources in step 6

This step decides how good the documents will be. Jira issues often link to documents of other features. Untick those, or the text will describe both features.

You can still do this after the documents are written: press **Change this step**, untick them, and approve the sources and the requirements again. The documents that exist stay readable, but keep the old content until you write them again in step 13.

### Scanned PDFs and photos of pages

You can add old documents that exist only as a scan, with **Upload files** in step 3 or step 6, or as an attachment in Jira or Confluence. Step 8 reads them on your own server.

1. Open step 8 when it has finished. Scanned sources are marked **Check it**.
2. Press the title of the source. You see the text that was read.
3. Press **Compare with the page**. The page appears beside the text.
4. Compare the numbers, dates and names. Approve a requirement in step 10 only when it agrees with the page.

![Step 8, with the text of a scan on the left and the page on the right](img/04e-scan.webp)

**1** hides the page again. Here the times were read as "from08:00to20:00": the numbers are right, only the spaces are missing.

| What you see | What it means |
|---|---|
| "read from a scan by OCR" | The text was read from a picture. Check it. |
| "hard to read" | Words or whole lines can be wrong or missing. |
| "could not be read well enough" | Nothing from this page is used. Type the important text into a Word or text file and add that. |

- English and Hindi are read. An administrator can add Tamil and Telugu. Handwriting is not read.
- A page takes about 2 to 4 seconds. Pages that were read once are not read again.
- You cannot correct the text in step 8. If a requirement is wrong because of it, change the requirement in step 10.
- A scan that was added before this was possible is read when you run step 8 again.

### Swagger and Postman

Both describe an API, and both can be used together. They can be added for one feature or for every feature of the run.

| What you have | What the API documentation contains |
|---|---|
| Code and Swagger | The endpoints found in the code, with the descriptions, parameters, fields and responses from Swagger. It lists what is only in the code and what is only in Swagger. |
| Code and Postman | The same, with names, descriptions and example requests from Postman. |
| Swagger, but no endpoint found in code | The operations from Swagger. The document says that they were not checked against code. |
| Code only | The endpoints found in the code. |

- Swagger 2.0 and OpenAPI 3 are read, as JSON or YAML, up to 8 MB.
- A Swagger file of the whole platform has many operations. For one feature, only those that mention its name are listed.
- Keys, tokens and passwords in examples are removed before the file is stored.
- A document that exists already does not change. Add Swagger in a new run, or open step 6 with **Change this step** and run the steps after it again.

## Write, replace or delete one document

**Regenerate** is in the list of all documents under **Features and documents**, and in steps 13 and 15. Tick several to regenerate them together. Each document gets the next version, as a draft. The earlier versions stay, and an approved one stays readable until you approve the new one in step 15.

**The app asks before it writes.** The window says what happens, and nothing starts before you agree:

| The window says | What happens |
|---|---|
| **Nothing has changed, so no model is called.** | The saved text is used again. This takes seconds. |
| **A model will be called.** Below it you see what has changed. | The model writes the document again. Sections whose request is still the same come from the cache. |

A change is another model, another prompt, other approved sources or requirements, a new code analysis, another choice of repositories, a new version of a document it builds on, a reviewer's comment, or your text under "What should change". Your own edits of the text are no change of a setting: regenerating brings back the text of the app, and the window says so.

**Choose the code (optional).** Under "Code to use" the repositories of the feature are listed by part, such as Frontend and Backend.

1. Untick a whole part or single repositories. If you change nothing, all are used, or those you chose last time.
2. Press the button to write. The document says at its end which repositories were used. The next time, the same choice is ticked.

- You see only repositories that step 11 has read. Others are named below the list. Add them in step 6 and run the steps after it again.
- Documents that are not written from code, such as the SRS, have no such choice.
- Without a backend repository, the API documentation has no endpoints from code.
- Documents that it builds on keep their own choice, so their text can still mention other parts. Tick them too to write all from the same code.
- Platform topics, such as System Architecture, have their own choice of repositories when you create them.

**Delete** also asks first. A deleted version cannot be brought back.

**Do not restart the backend while something is being written or checked.** That stops it. What is finished is kept, and you start the rest again.

If the model cannot write a section from the sources, the section says that the information is missing, and the document is finished without it. Most sections are tried again before that. The "Evolution timeline" is tried once only, because it takes longest. Add the text yourself with **Edit**, or regenerate the document with another model.

While a document is being written, its row shows the section, the time and a progress bar. You can leave the page. When it ends, the list says whether the new version is there or why it was not written.

To write a document that does not exist yet, open the feature under **Features and documents**.

- **Write one:** tick it under "Write single documents" and press **Write**. The others are not touched. An existing document gets a new version.
- **Delete one:** press **Delete** next to it in the table below. It then shows "not created", and you can write only this one again.
- **Choose another model once:** use "Written by" next to the Write button.

This works when steps 5 to 12 were finished once for the feature.

## Choose the model: Rovo or your own

Open **Settings**, **Models**. Rovo is the default for every task. The list has one row for every task and every type of document. A choice further down wins over the ones above it. The last column shows which model does it now.

- **Rovo** can also open the Jira issues by their keys. Jira texts and parts of the code are sent to Atlassian. Your own model takes over when Rovo does not answer. Press **Check connection** to test it.
- **A local model** runs on your own computer. Nothing is sent to Rovo. To use local models only, untick **Allow Rovo and other online models**. Without a graphics card, expect about one to three minutes for each section of a document with Qwen3 4B, so an hour or more for an overview. A larger model takes several times as long.

Rovo is used only when **Allow Rovo and other online models** is ticked. Each request uses Rovo credits of your Atlassian site. Steps that work with rules need no model; they are listed below the table.

You can choose Rovo before it is set up. The dialog then shows what is missing. Press **Check again** when you have done it.

**Rovo without any setup:** press **Rovo Chat** next to a document on the feature page. Copy the request, paste it into Rovo Chat in Jira, and paste the answer back. It is saved as a draft.

## Change what the documents say

| You want to change | Where |
|---|---|
| Tone and focus of all documents of one feature | Settings, Master prompt, and choose the feature. Or **Master prompt of this feature** on its page |
| What one section of a document says, for one feature | The same page, "Prompt of each document". Or **Prompt** next to the document on the feature page |
| Either of them for every feature | Settings, Master prompt, and choose "Every feature" |
| Some text in a finished document | **Edit** next to the document, see "Correct a document yourself" |

There is one master prompt for all features. The app fills in the name of the feature, its Jira issues and the platform, so you see the finished text when you choose a feature. The text for every feature has placeholders in these places: `<FeatureName>`, `<JiraIssues>`, `<JiraKeys>`, `<Platform>`, `<DocumentName>` and `<Audience>`.

A text that you save for one feature is used for this feature only. It then no longer follows the master prompt of the project, nor new Jira issues of the feature. **Use the project's master prompt again** undoes that. Every save of the text for every feature is a version that you can load again. A changed prompt is used the next time a document is written.

## Correct a document yourself

**Edit** is next to the latest version of every document: under **Features and documents**, in the preview, and in steps 13 and 15. It works before and after approval and uses no AI model.

1. Choose a section on the left.
2. Change, add or remove a paragraph, a list or a table row. **Apply** puts a change into the text, and **Undo** takes back the last one. You can also rename, add or remove a whole section.
3. Choose **Save as draft**, or **Save and approve** if you are allowed to approve documents.

Each save makes a new version, and the earlier ones stay. Readers keep the version they see now until you choose **Show in docs site** for the new one.

Good to know:

- Numbers such as `[^3]` link a statement to its source. A source that no statement uses any more leaves the list at the end.
- If a check finds a problem, the document is saved as a draft and the app says what to look at.
- Step 13 does not overwrite a document that a person edited. **Regenerate** for that document writes it again, as a new version without your changes.
- A diagram can be removed here, but not redrawn. The GAP analysis is changed on its own page.
- You cannot save while a step of this run is working.

## Review and approve

Read each draft in step 15 before you approve it. Correct small things yourself with **Edit**; you do not need to write the document again for them. Look for three things:

1. **Is it about this feature?** If not, remove the wrong source in step 6.
2. **Does the source support the sentence?** The small numbers lead to the sources. The app checks that a source exists, not that it fully proves the sentence.
3. **What is missing?** "Not stated in the approved sources" marks what nobody has written down yet.

Use **Request changes** with a comment to have a document written again with your comment.

## GAP analysis: is it in the code?

The GAP analysis compares the approved requirements with the code. It is optional and available after step 10. You find it below the list of steps.

1. Open the feature there and choose **Without Playwright** or **With Playwright**. The app asks each time.
2. Choose the repository and branch. You can choose several repositories, for example frontend and backend.
3. Type **Words to look for in the code**, separated by commas, if the code uses other words than the name of the feature.
4. Choose how many requirements the model checks.
5. Press **Generate GAP analysis**.

The page shows how much is done and how long it will still take. You can leave it. If you press **Stop**, or the app restarts, the results so far are kept and you can continue.

The result becomes the "Implementation" column of the SDD, as a new draft. The approved SDD stays in the docs site until you approve the new one and choose it. If you think a result is wrong, use **Change result** and say why.

Use it as a list to check, not as proof. A model, above all a small local one, can miss code that is there. Look at the code before you act on "Not found in code".

| | Without Playwright | With Playwright |
|---|---|---|
| Compared with | The code | The code, and the screens of the running portal |
| Extra column | None | **On screen**: the screen that shows the words of the requirement |
| The report says | That the portal was not opened, so nothing is said about its screens | Which screens were opened and when |

The result from the code is the same both ways. "On screen" compares words. It shows you where to look, and does not prove that a function works or is missing. Requirements about speed or security are not looked up. If the portal cannot be opened, the analysis goes on without it and says so.

### Tickets and dismissed results

Every result has three buttons. **The app never creates a ticket by itself.**

**Create ticket**

1. Press **Create ticket**. The title, description, acceptance criteria, and code and screen evidence are filled in from the requirement and the result.
2. Look at the open tickets that the app shows as similar. If one is about the same, press **Link this ticket** and you are done.
3. Read every field and change what you want. If the requirement has no acceptance criteria of its own, its sentence is used: make it testable.
4. With Playwright, a picture of the screen can be attached to a Jira ticket. Check that it shows no personal data, or untick it.
5. Press **Create ticket in …**. The number of the new ticket then stands beside the result.

If no tool is chosen yet, you can copy the text.

**Link existing ticket** searches Jira for open tickets with words of the requirement. You can also type a key or other words, or include closed tickets. The link is kept in this app; the ticket is not changed. For another tool, type the number and the address.

**Dismiss / false positive** asks for a reason:

- **False positive:** the result is wrong, there is no gap.
- **Not needed:** the gap is real, but nobody will close it.

The result moves to the group **Dismissed, with the reason** and is no longer counted as a gap. The reason is also in the report and in the new draft of the SDD. **Count it again** takes it back.

**In the next run** you see the tickets and the dismissed results again, as long as the requirement has the same wording. When the wording has changed, you get a hint with what was decided before, and decide again.

**Update the ticket status** asks Jira for the present status. If a ticket is closed and the gap is still found, the result says so.

Who may do it: create and link, everybody who works on documents. Dismiss and change results, the people who approve documents (step 15).

**Settings, Tickets** (administrator or documentation lead): tick **Allow people of this project to create tickets**, choose Jira or the other tool, and for Jira the project, the type of the tickets and labels. If Jira needs more fields for this type, they appear there. Saving creates nothing.

## User Manual and Gap Analysis with Playwright

Playwright opens the running portal in a browser on the server and reads what is on the screens. It is optional: the SRS, HLD, LLD, SDD, API documentation and every other document are written without it.

The new manual contains the text of your User Manual, when there is one, and for each screen a picture, its fields, buttons and links. At the end it lists each requirement with its result in the code and on the portal, from your last GAP analysis with Playwright. On the docs site it is the tab **User Manual/Gap Analysis with Playwright**. The User Manual of the pipeline is not changed.

Everybody who can read this document in the docs site of the project also sees the GAP results in it. On the public site they are left out.

### What you can set

| Level | What you choose |
|---|---|
| Feature | Whether Playwright is used for it at all. It is off at first |
| Purpose | User Manual, GAP analysis, screen check, pictures, and API calls of the screens |
| Portal and role | Which portals are opened, and as whom |

The choice is kept with the feature and counts for later runs too.

### What the browser does

- It opens the start pages and follows links about the feature on the same portal, up to the number of pages you set.
- It never presses a button or fills in a field by itself. It does so only if you write it down under **Steps to walk through**. These steps become "Step by step, with pictures" in the manual.
- Steps are done exactly as written. Use a test portal when they change something.
- E-mail addresses and long numbers are taken out of the text. **A picture shows everything on the screen**, so use a test account without real personal data.

### As a visitor, without a sign-in

This is how every new role starts. Press **Open as visitor** beside a role that was set to a sign-in before.

A visitor sees only what the portal shows to everybody. On the iGOT portal that is the home page; pages such as the table of contents of a course ask for a log in. So leave the start pages empty, which means the home page, or enter only pages that open without a log in. The result says which pages asked for one.

### Screens behind a sign-in

Press **Sign in** beside the role, in **Settings**, **Portals** or on the page **User Manual and Gap Analysis with Playwright**. Only an administrator or a documentation lead of the project can do this.

- The picture is the portal's own page. Click in it and type, for example a one-time code.
- Enter the user name and password of a test account, press **Fill in**, and press the log in button in the picture. If the robot check does not accept you, press **Use a window on this computer**. A Chrome window opens on the computer where the app runs. Sign in there, leave it open, and press **Save the sign-in** in the app.
- Your password goes to the portal only. The app keeps the session that the portal gives.
- A session ends after some time. The app then says that the portal asks for a sign-in. Press **Sign in again**.
- **Sign out, open as visitor** deletes the saved session.

### When the portal changes

Press **Open the portal and make a new version**. Earlier versions are kept.

## Continuous documentation

Under the pipeline steps, press **+ Continuous documentation**. It works on the newest run whose documents are published, or else on the newest run whose code was analysed at step 11. Nothing in it calls a model.

```mermaid
flowchart LR
  A("Pull request merged") --> B("Impact analysed")
  B --> C("Update proposal")
  C --> D{"Your decision"}
  D -- approve --> E("Update run: only the affected documents")
  E --> F("Step 15: review and approve")
  F --> G("Step 17: publish")
  D -- reject --> H("Closed, with your reason")
```

### Update proposals

A proposal says what changed, which documents it affects and why, and which sections of them. Open **Show impact** to see the changed files, APIs, data models, requirements, diagrams, tests and components.

- **Approve and start the update:** untick the documents that do not need it. The app records the change, marks those documents as out of date, and starts an update run with only these documents recommended. Press **Open the update run**, and go through it as usual: the documents are regenerated, you review and approve them at step 15, and they are published at step 17. The proposal shows how far its update run has got
- **Reject:** write why the documents need no update. The reason is kept
- Only someone who may handle later changes (the **Publish** right, normally the documentation lead) decides. Anyone who can see the project can read the proposals

Proposals are made in three ways:

| Way | How to set it up |
|---|---|
| GitHub webhook | In GitHub, add a webhook to the repository: payload URL `<app address>/api/hooks/github/<project id>`, content type `application/json`, the secret of `GITHUB_WEBHOOK_SECRET` on the server, and the **Pull requests** event. A merged pull request is analysed within seconds |
| Delivery Intelligence | When its GitHub connector brings pull requests, press **Check merged pull requests now**, or let the scheduled check do it |
| Scheduled check | With automatic checks switched on in the project settings, merged pull requests are analysed after each check of step 19 |

Each pull request is analysed once. A pull request that touches no file the documents used makes no proposal.

### Change impact

Choose the repository and enter a pull request number, or paste the changed files (one per line; start a line with `+` for a new file or `-` for a deleted one). **Analyse** only shows the impact. **Create a proposal** also records it for a decision.

The impact names:

- the features whose analysed files changed, and the components (services, consumers, data stores) involved
- the endpoints, data models and calls between services that were added, removed or changed. The app reads the code again at the merge commit
- the requirements that the changed code realises, and new endpoints that no requirement covers (then the SRS is proposed for an update)
- the diagrams, and the test cases: those in Delivery Intelligence that test the feature's stories, and test files in the change
- the documents and sections affected: those that cite the changed code, and those whose subject changed (API documentation and LLD for endpoints, context diagrams and HLD for calls, LLD and SDD for data models)

### Architecture drift, API contracts and technical debt

Each has its own tab with a **Run** button. Earlier results are kept, and each can be downloaded as a report. When documents are affected, a proposal is made (once for the same findings).

| Check | Compares | Proposes an update of |
|---|---|---|
| Architecture drift | The code at the head of each approved branch with the approved architecture, HLD, LLD and context diagrams | API documentation, LLD, HLD, context diagrams, SDD |
| API contracts | The specification of the deployed API with the approved one. Give its address, choose an environment of Delivery Intelligence, or upload the file. Addresses inside your network must be allowed in `SWAGGER_PRIVATE_HOSTS` | API documentation and LLD |
| Technical debt | Deprecated APIs, deprecated or loosely pinned libraries, open dependency findings of Delivery Intelligence, calls without an endpoint, endpoints no document cites, shared data stores, very large files | HLD and SDD (their limitations). The register downloads as Markdown |

### Engineering documents

Tick the document types you need and press **Add to the project's document types**. You need the **Settings** right. You can add:

- **Test:** test strategy; test scenarios and traceability
- **Security:** security architecture; threat model; compliance evidence
- **Release:** release notes; deployment guide; rollback procedure
- **Operations:** runbook; troubleshooting guide; incident playbook
- **Technical debt:** technical debt register

They become ordinary added document types. Choose them for a feature at step 3 of a run, or in an update run. They are written from cited evidence, checked, approved and published like the other documents.

Under **Generated from data**, download Markdown that is built directly from the records, without a model:

- the traceability matrix
- release notes: merged pull requests by story, API changes, deployments and the rollback
- the operations pack: environments, services, incidents and what to check first

### Knowledge graph

The graph shows stories, requirements, features, APIs, data models, repositories and services, data stores, tests, documents, pull requests and proposals in columns. Every line comes from evidence: a citation, the code analysis, or a link a record holds. Click an item to see only what it connects to; filter by type or search by name. Below it, the **traceability matrix** gives one row per requirement with its stories, APIs, services, tests and documents, and flags gaps: no story, no API, no test, not documented, or a document that is out of date.

### From the assistant, agents and MCP

Ask the assistant, for example "Which documentation updates wait for approval?", "Has the architecture drifted from the approved HLD?", "What does pull request 41 affect in the documentation?" or "Which requirements have no test?". It answers from the stored proposals and checks; approving stays on this page. The same functions are listed on the **Agents** page and as MCP tools (`docs_change_impact`, `docs_update_proposals`, `docs_architecture_drift`, `docs_api_contract`, `docs_tech_debt`, `docs_knowledge_graph`).

An administrator of the organisation can switch **Continuous documentation** off for a project in the project's menu settings.

## The docs site

The docs site shows the versions that you choose. Writing a document again, or approving it, changes nothing there. At the top, choose whether you see the site as the team does or as readers do.

It opens in a new window, and the page you were working on stays open. Close the window to go back to it. In the app, every link with ↗ does this.

### Choose which version is shown

A new document appears in the docs site when you choose its version. This needs a role that may choose the versions, at first the documentation lead.

| For | Where |
|---|---|
| One version | **Features and documents**: press **Show in docs site** next to the version. Filter "All versions" to see older ones. Or tick several and press **Show selected in the docs site** |
| All documents of a feature | Its page, **Versions in the docs site**: choose the version of each document, or "Not in the docs site" |
| The whole project | **Settings**, **Docs site**: the same list for every feature, and one link to show the newest approved version of everything now |

Readers and the public never see a draft. If you choose a draft, they keep the version they have until it is approved.

You can also let a project or a feature follow the newest version by itself. Choose this in the same place, under "Every feature" or "This feature".

### Arrange the menu

Press **Arrange the menu** at the bottom of the docs site menu.

- **Change the order:** drag a feature to its place, or use the arrows.
- **Make a submenu:** choose the parent under "Shown under". You can also do this on the feature page.
- **Make a heading:** use a feature without documents as the parent. Add one with **Features and documents**, **Add features**.

The menu can have three levels. The order is the same for everyone who uses the project.

### The public site

People without an account read the public site. It is separate from the app and shows only approved documents of the types you release. Open **Settings**, **Docs site**, set the public address of the project, choose the types and press the button. The address shows only this project; every project has its own. When several organisations use the installation, it names both: `…/organisation/project/`. The logo of your organisation is at the top. If an address changes, links to the old one lead to the new one. After you choose other versions, press **Update the public site**. Sources, Jira facts, open questions and internal links are left out.

### Write to Confluence

1. **Allow it once:** open **Settings**, **Confluence**, tick "Allow writing documents to Confluence", and choose the space. You can also name a parent page. Saving writes nothing.
2. **Choose documents:** in the list below, or under **Confluence** on the feature page. Choose the version of each document and tick it.
3. **Write:** press **Write to Confluence** and confirm.

Every feature gets a page "Feature – Documentation", with one page for each document below it. Another version replaces the text of that page, and Confluence keeps the history. Nothing is written by itself, also not when a document is written again.

If somebody changed the page in Confluence, the app asks before it replaces the change. It never touches pages that it did not write. The Confluence account of the app needs permission to add pages and attachments in the space.

### Publish to GitHub

Set the documentation repository in **Settings**, **Documents**. Step 16 then prepares the files, and step 17 opens a pull request. Nothing changes on the public site until someone merges it. Without a repository you can still read and download everything.

## Organisations

Several organisations can use the same installation. Each has its own projects, people, connections and documents, and sees nothing of the others. If you work for more than one, press the arrow beside its name at the top, under **Organisation**.

### Set up your organisation

For its administrators, under **Organisation**:

1. **General:** enter the name, choose a logo, and set the address for public links. The logo appears at the top of the app and of the docs sites for everybody in your organisation. On the public site it appears when you press **Update the public site**.
2. **Connections:** connect Jira, Confluence and GitHub with an account of your organisation, and Postman or another ticketing tool if you use them. Press **Save and test**. A saved token is kept encrypted and is never shown again. Every project of the organisation uses these connections.
3. **People:** create an account for each person, and press **Roles** to give them one. An administrator of the organisation may do everything in each of its projects.
4. **Projects:** create the first one, as in step 1 at the top of this page.

![Name, logo and address of an organisation](img/12e-general.webp)

![The connections of an organisation](img/12a-connections.webp)

**Limits and models** shows how many projects, people and tokens your organisation may use, and which models. When the tokens of a month are used up, no model is asked until the next month. Finished work stays. **Activity** shows who changed what.

To use an online service that your organisation pays for, press **Add an online model with our own key** there. Choose the service, and enter the model and the key. The app asks the model one short question before it saves it. Each project still decides under **Settings**, **Models**, whether its text may go to online models. Models on the server are added by the administrator of the platform.

### Choose the menu of each project

For administrators of the organisation, under **Organisation**, **Menu**. Each project has a line, and each item of its menu a tick.

![The menu of each project](img/12d-menu.webp)

- **Switch something off:** untick it. It disappears for everybody in that project, also for administrators. Nothing is deleted.
- **For every project:** use the line **All projects**.
- **Pipeline** takes **GAP analysis** and **User Manual and Gap Analysis with Playwright** with it, because they are opened there.
- **Delivery tabs** (below the table): choose a project and untick the Delivery Intelligence tabs it does not use, such as Finance, Workflows or Import for a demo. Overview and Settings always stay. **Use these tabs in all projects** copies the choice to every project. A link to a hidden tab opens the Overview.
- **Docs site** is the one inside the app. The public site stays as it is.
- A link to a page that is off says so, and offers administrators the way back.

This decides what people see. What they may do is set under **Roles and permissions**.

### Add, edit or delete an organisation

For administrators of the platform, under **Platform**, **Organisations**:

1. Press **Add organisation**. Enter its name and its first administrator, choose a logo if you have one, and choose limits and models. The owner of the key pays for an online model, so one that you release is paid by you.
2. Give that person the first password. They connect their own Jira and GitHub; the connections of other organisations are never used.

![All organisations on the platform](img/12b-platform.webp)

- **Open** goes to the organisation, if you belong to it.
- **Edit** changes its name, logo, address, limits and models.
- **Pause** stops it without deleting anything.
- **Delete** works only when it has no projects. The organisation that runs the server cannot be deleted.

**Public links change with the second organisation.** From then on they name the organisation and the project, for example `https://docs.example.com/igot/portal/` instead of `https://docs.example.com/portal/`. This happens at once. Links to the old addresses lead to the new ones.

![The public site with the logo of the organisation](img/12f-public.webp)

An administrator of the platform sees the figures of an organisation, and no project or document of one they do not belong to.

### Add more models

For administrators of the platform. Press **Add another model** while you add or edit an organisation, or **Add model** under **Platform**, **Models**.

1. Choose where the model runs:
   - **On this server:** choose an installed model. If it is not in the list, enter its name from ollama.com/library and press **Download**. Steps that run are not interrupted. You can close the window meanwhile.
   - **On another server of our own:** enter its address and the model. The server must answer like OpenAI, as vLLM and LM Studio do, and must not be on the internet.
   - **At an online service:** OpenAI, Google Gemini, Claude, or another one with the same interface as OpenAI. Enter the model and the key.
2. Give it a name for the app, or leave the name of the model.
3. While you edit an organisation, tick **Only for** that organisation if nobody else may have it. (A new organisation does not show this yet.)
4. Press the button. A model on another server or at a service is asked one short question first, and is added only when it answers.
5. Press **Save** (or **Add organisation** for a new one) in the window of the organisation. Its projects can then choose the model under **Settings**, **Models**.

![Adding a model while adding an organisation](img/12c-add-model.webp)

Under **Platform**, **Models** you see every model, and can remove those that were added there. Projects that used a removed model go back to the automatic choice.

## People and roles

What somebody may see and do follows from their roles. Roles add up.

### Give people their roles

- **In every project:** open **Organisation**, **People**, and press **Roles** beside the name. You set the roles for all projects, also new ones, and for single projects.
- **In one project:** open the project, **Settings**, **People and roles**, and tick the roles.

These are the standard roles:

| Role | May |
|---|---|
| Reader | Read approved documents in the docs site |
| Technical reviewer | Work in the pipeline, approve the architecture and documents |
| Product reviewer | Work in the pipeline, approve requirements and documents |
| Documentation lead | Approve everything, change settings, choose the versions of the docs site, update the public site, write to Confluence, publish |
| Administrator | Everything in this project, including its people and deleting it |

### Change what a role may do

1. Open **Organisation**, **Roles and permissions**. An administrator of the organisation can do this.
2. Tick or untick what a role may do, and press **Save changes**. It counts at once, in every project.
3. If no role fits, add one under **Add a role**, for example "Client reviewer", who sees drafts and approves documents but changes nothing.

![What each role may do](img/13-roles.webp)

**Different in one project?** An administrator of the project changes the same table in the project, under **Settings**, **People and roles**. It can also have roles of its own. **Reset** makes a role follow the organisation again. The table of the organisation names the projects that differ.

- The administrator always has every right, so that nobody is locked out.
- A role can be deleted when nobody has it any more.
- Somebody who may add people, but is no administrator, can only give roles that allow no more than their own.

### Accounts

When login is switched on, everybody uses an account. An administrator of the organisation creates it under **Organisation**, **People**. **Log out** is at the top right. The public docs site and this guide need no account. Without login, **Acting as** at the top only says under which name an approval is recorded.

## Usage and cost

Administrators of the organisation find this page under **Organisation**. It counts every request to a model for the projects of the organisation.

- **Tokens** are pieces of words. Models are priced by what is sent to them and by what they write. Choose a part of the platform (**All parts**, **Delivery Intelligence**, **Documentation Pipeline** or **Assistant**), a project, a feature, a document type or a time at the top; everything below follows. Feature and document type are only for the pipeline.
- **Which part uses the most tokens, and why** puts the three parts side by side: their tokens and share, the number of requests, the time of the model, the cost, what the tokens were for (for example *Meetings: actions read from the notes* or *Answers put in plain words*), the projects that used most, and the reasons, such as long meeting notes sent whole or answers asked for again.
- **What uses the most tokens, and why** compares document versions, document types, features, sections or steps, the largest first. Blue is text that the request before had sent too, orange is new text, green is what the model wrote.
- **What the same work would cost with other models** applies the list prices of GPT, Gemini and Claude to your measured tokens. It is an estimate, and the notes under the table say what can change it.
- **Every document and version** has the exact numbers. Open a document to see its sections.

An answer from the cache uses no tokens and is counted apart. Rovo does not say how much it used, so its numbers are estimated from the length of the text and marked.

**Langfuse** is optional, and only administrators of the platform see it here. It shows the same requests on a timeline and lets you build your own charts. It gets names, numbers and times, never the text of prompts or documents. The page says how to connect it.

## When something does not work

| What you see | What to do |
|---|---|
| A page is missing in the menu, or "is switched off" | An administrator of your organisation switched it off for this project, under **Organisation**, **Menu**. |
| A step is locked | An earlier step is not finished. Its page names the step. |
| "Mock data" or example branches | Jira, Confluence or GitHub is not connected. An administrator does that under **Organisation**, **Connections**. |
| "has used its … tokens of this month" | Ask the administrator of the platform for a higher limit, or go on next month. |
| "is paused" after signing in | The administrator of the platform has paused your organisation. Nothing is deleted. |
| "cannot be read" beside a connection | The key of the server has changed. Enter the token again. |
| "`backend/.env` was changed" | Restart the backend. |
| 0 files in step 11 | No repository is linked, or the branch has no code with the feature's name. Check step 6. |
| Rovo: "the command line tool is not installed" | Install it on the computer that runs the backend. See the README, "Writing with Rovo". |
| Rovo: "could not sign in" | Check `ROVO_EMAIL` and `ROVO_API_TOKEN`. They must belong to the same Atlassian account. |
| "OCR is not installed" | Scanned pages cannot be read yet. Ask the administrator: **Help**, **Deployment**, "Scanned PDF files". |
| "limits how often it may be asked" | Jira, Confluence or GitHub wants a break. Start the step again after the time in the message. |
| "Somebody changed … after the preview was made" | Nothing was published. Run step 16 again, look at the new differences, then approve step 17. |
| A model is "not installed" | The administrator of the platform opens **Platform**, **Models**, and presses **Download** beside it. |
| "The model did not answer" when adding one | Check the address, the name of the model and the key. The message has what the service said. |
| "No file was uploaded for this feature yet" | The feature uses uploaded files only. Upload one in step 3 or step 6, or write why it goes on without one. |
| "was not started: Step 13 of this run is working" | One feature writes one batch at a time. Regenerate the others when it has finished. |
| You may not approve, or change something | Your role does not allow it. The message names the roles that may. An administrator can give you one, or change what yours may do. |
| Writing takes hours | Choose an online model or Rovo: they write several sections at once, so a document takes minutes. With a local model, choose the smallest one, write fewer documents at a time, and see README, "Writing faster". |
| "With Playwright" cannot be chosen | The line below it says why: no portal yet, or Playwright is off for this feature. Press **Set up Playwright**. |
| "The portal asks … to sign in" | Press **Sign in** beside the role, or choose start pages that visitors can see. |
| No or too few screens | Enter the start pages of the feature, and raise the number of pages. |
| "inside a private network" when opening a portal | Only for the organisation that runs the server, its administrator can add the host to `PLAYWRIGHT_PRIVATE_HOSTS` in `backend/.env`. |
| "inside a private network" when adding Swagger | Upload the file. Only for the organisation that runs the server, its administrator can add the host to `SWAGGER_PRIVATE_HOSTS` in `backend/.env`. |

## For the person who runs the app

How to run the app and the public site on a server is under **Help**, **Deployment**, which administrators of the platform can open. Installation on your own computer is in the README. Enter tokens under **Organisation**, **Connections**, or in `backend/.env`. Never put them in `.env.example` or in a prompt.
