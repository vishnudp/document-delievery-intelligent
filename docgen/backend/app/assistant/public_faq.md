# Frequent questions

## What can the assistant do?

Visitors get answers about the product: what it does, how the documentation pipeline and Delivery Intelligence work, and how to use them. The answers come only from the public help.

After you sign in, the same assistant answers about the projects you may open: delivery status, your tasks and their dependencies, sprints and quarters, data health, decisions that wait, estimation against actual effort, forecasts, tests and release readiness, documents and the docs site. It can prepare changes, such as adding a task or changing a sprint, which go to the Decision register for approval.

## Why does the assistant not show project information before I sign in?

Information about projects, people, documents and figures belongs to the organisations that use the platform. It needs sign-in and a role in the project. The assistant does not say whether a project exists.

## How do I sign in?

Open the app and sign in with the account your administrator gave you, or with your organisation's single sign-on. If you have no account, ask the administrator of your organisation.

## Can the assistant change things?

Only after you confirm, and only through the Decision register. Changes with impact, such as sprint commitments, sizing models, releases and publishing, always need a person with the right role to approve them. Asking in a chat is never an approval in itself.

## Which AI models are used?

Only models that run on the organisation's own server (local models). Figures always come from the records; a model may only rephrase them.

## Who can see my conversations?

Only you. Administrators see counts and which tools were used, for auditing, not the text of your questions. Conversations are deleted after the period your organisation sets.



## How do I connect Jira, Confluence or GitHub?

An administrator of the organisation opens **Organisation**, **Connections**, enters the address and an account or token for Jira, Confluence and GitHub (and Postman if used), and presses **Save and test**. A saved token is kept encrypted and never shown again. Every project of the organisation uses these connections. For Delivery Intelligence, switch on the module *Ticketing*, then in Delivery, **Import**, add a **Jira source** with a JQL query and press **Pull**. The issues land in a preview; nothing changes until the import is approved in Decisions.

## How do I upload an Excel workbook or a CSV file?

In a project, open Delivery, **Import** (the module *Spreadsheets* must be on). Choose a new source, pick an .xlsx or .csv file and press **Upload and preview**. Columns such as ID, Summary, Issue Type, Status, Sprint and Original Estimate are mapped by themselves. Check the preview (new, changed, duplicate, error), then **Propose applying**; a person with the right approves it in Decisions. **Templates** gives an empty sheet with the right columns.

## How do I create a project?

Open **Projects** and press **Add project**. Type the name, choose the quarters, and press **Create project and check readiness**. The app checks the connections and the models. Then give people their roles in the project's **Settings**, **People and roles**.

## How does T-shirt sizing work?

Each epic gets a T-shirt size when the quarter is planned. A sizing table turns the size into hours, by default XS 4, S 8, M 16, L 40, XL 80, XXL 160 (setting *Hours per T-shirt size*). After work is finished, estimation intelligence compares the sizes with the effort actually recorded and can propose a new table; changing the table always goes through Decisions.

## How does approval work?

Everything with impact is first a proposal in the Decision register: sprint and scope changes, sizing tables, releases, backlogs from requirements, writing back to Jira, and publishing documents. A person whose role has the right to approve that kind of change approves, defers or rejects it, with a reason when rejecting; the person who proposed it may not approve it unless the organisation allows that. In the Documentation Pipeline the gates (sources, requirements, architecture, documents, publishing) are approved by the roles named on each gate. Nothing is changed before the approval, and every decision is kept with its history.

## How does estimation intelligence work?

It compares estimates (T-shirt sizes, story points and hours) with the effort recorded on finished work, per size and per kind of work, and shows how far off the estimates were, with the evidence. It can advise a change to the sizing table for the next quarter. The figures are calculated by rules; the approved sizing model changes only when someone with the right approves the proposal.

## How does release management work?

A release has quality gates: pass rate of tests, open critical defects, scope done, coverage, UAT sign-off and staging. Delivery, **DevOps and release** shows each gate and why it passes or not. When every gate passes, approving the release is proposed in Decisions, and a release manager decides. The platform never deploys by itself.

## What is the difference between manual QA and automation testing?

Manual test cases are written and run by people, who record each result (passed, failed, blocked) in Delivery, **Quality and testing**. Automated tests run in a tool such as Playwright, Selenium, Cypress, pytest or Newman; upload their JUnit XML and each test becomes an automated case with its result. Both count towards the release gates.

## How do I generate project documentation?

Open the project's **Pipeline**. Choose the features and documents, collect sources (Jira, Confluence, GitHub, API specifications, files) and requirements, then step 13 writes the documents and step 15 is where a person approves them. Approved documents appear in the project's docs site.

## How do I configure an organisation?

An administrator opens **Organisation**: its name and logo, the menu of each project, people and roles, connections, limits and models, Delivery settings (business units, policies, rates, workflows, integrations) and the Assistant. Settings are inherited from the organisation to business units and projects, and each screen shows where a value comes from.

## Which integrations are supported?

Jira, Confluence, GitHub and Postman for the documentation pipeline; for Delivery Intelligence spreadsheets (Excel and CSV), Jira, effort sheets, JUnit XML, SonarQube exports, deployments and Teams transcripts by upload. Organisation, Delivery, **Integrations** lists what is built and what is planned, and lets an administrator forbid any of them.

## What packages or plans are available?

The platform administrator assigns each organisation a plan (basic, professional or enterprise) under **Platform**, **Delivery plans**; the plan decides which Delivery modules the organisation may switch on. Ask the platform's administrator about the plan for your organisation.

## How do I register or request access?

Accounts are created by the administrator of your organisation, or come from your organisation's single sign-on. Ask that administrator for an account and for a role in the projects you need.
