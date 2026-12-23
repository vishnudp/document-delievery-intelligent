"""What goes into each document (A-J). `llm` sections are written by the model from cited evidence;
sections with a `diagram` are drawn from what the model describes (app/domain/drawing.py), and the rows of a `table` are filled by it.
<FeatureName> stands for the name of the feature, in titles too. Every other section is built directly from
approved data, so it cannot contain invented content. A project or a feature can change the guidance of an `llm` section
(app/domain/project.py)."""
from __future__ import annotations

ORDER = ["B", "A", "BR", "PR", "FR", "C", "D", "E", "J", "F", "I", "IP", "G", "H"]   # respects every dependency in documents.py

FILE_NAMES = {"A": "overview.md", "B": "key-links.md", "C": "srs.md", "D": "api.md", "E": "context-diagrams.md",
              "F": "hld.md", "G": "lld.md", "H": "sdd.md", "I": "user-manual.md", "J": "gap-analysis.md",
              "IP": "user-manual-with-playwright.md", "BR": "brd.md", "PR": "prd.md", "FR": "frs.md"}

# `needs`: the section is about code, so without any item from these pools it is marked unknown straight away
# instead of asking the model a question the evidence cannot answer.
S = lambda key, title, guidance, pools, audience="product and engineering teams", needs=(): {  # noqa: E731
    "key": key, "title": title, "guidance": guidance, "pools": pools, "audience": audience, "llm": True,
    "needs": list(needs)}
D = lambda key, title: {"key": key, "title": title, "llm": False}  # noqa: E731

_TOPIC_POOLS = ["SNIP", "REPO", "API", "MODEL", "CODE"]


def for_topic(code: str, spec: list[dict]) -> list[dict]:
    """The same document for a platform topic: written from the whole system, with or without requirements."""
    out = []
    for s in TOPIC_OVERVIEW if code == "A" else spec:
        if s["llm"]:
            text = s["guidance"].replace("the feature", "this part of the platform").replace("The feature", "This part of the platform")
            s = {**s, "guidance": text, "pools": list(dict.fromkeys([*s["pools"], *_TOPIC_POOLS])),
                 "needs": [*s["needs"], "SNIP"] if s["needs"] else []}
        elif (code, s["key"]) == ("A", "facts"):
            s = {**s, "title": "Code this is based on"}
        out.append(s)
        if (code, s["key"]) == ("E", "context"):
            out.append(D("parts", "Parts of the system"))
    return out


# A diagram the model describes and app/domain/drawing.py draws, with an explanation under it.
P = lambda key, title, kind, guidance, pools, audience="product and engineering teams", needs=(): {  # noqa: E731
    **S(key, title, guidance, pools, audience, needs), "diagram": kind}

# A table the model fills, every row with its evidence, and an explanation under it.
T = lambda key, title, columns, guidance, pools, audience="product and engineering teams", needs=(): {  # noqa: E731
    **S(key, title, guidance, pools, audience, needs), "table": columns}

READERS = "product owners, analysts, architects, developers, testers, administrators and providers"
BUSINESS = "business sponsors, product owners and stakeholders"
PRODUCT = "product owners, designers, analysts and the delivery team"
FUNCTIONAL = "analysts, developers, testers and product owners"

# What a platform topic (architecture, monitoring and so on) gets instead of the overview of a feature.
TOPIC_OVERVIEW = [
        S("purpose", "Purpose", "What the feature is, the problem it solves, for whom, and what is better with it. Start with one sentence that a person "
          "outside the project understands. Three or four paragraphs.", ["REQ", "SNIP"], "anyone new to the feature"),
        S("evolution", "How the feature evolved", "How the feature came to its present form, oldest change first. For each Epic or larger Story: the quarter or release "
          "when the sources name it, what was there before, what it added, changed or corrected, and why. Say what is delivered, what is in progress and what is "
          "only planned. Two to five paragraphs.", ["SNIP", "REQ"], "anyone new to the feature"),
        S("users", "Who uses it", "Every role named in the sources: what this role wants, what it can do with the feature and what it cannot. One bullet of two "
          "or three sentences per role.", ["REQ", "SNIP"], "anyone new to the feature"),
        S("consumption", "How it is consumed", "Through which screens, apps, services or APIs the feature is used, what a person or system begins with and what it gets. "
          "Then what other features or services take from it, and what it needs from them. Figures for use only when a source states them. Two to four "
          "paragraphs.", ["REQ", "SNIP"], "anyone new to the feature"),
        S("how_it_works", "How it works", "The normal use from start to finish as a short story: who begins, what the system does, what the person sees, how it "
          "ends. Two to four paragraphs.", ["REQ", "SNIP"], "anyone new to the feature"),
        P("flow", "The feature at a glance", "process", "The normal use of the feature from the first action to the result.", ["REQ", "SNIP"], "anyone new to the feature"),
        S("capabilities", "Main capabilities", "The five to ten main capabilities, most important first. One bullet each: name it, then explain in two sentences "
          "what it does and why it matters.", ["REQ", "SNIP"], "anyone new to the feature"),
        D("facts", "Releases and status"),
        D("documents", "Documents in this set"),
]

SPECS: dict[str, list[dict]] = {
    "A": [
        S("summary", "Executive summary", "What <FeatureName> is, whom it serves, why it exists and where it stands today. Start with one sentence that a person outside the project "
          "understands. Then the most important steps of its evolution, and how it is used now. Three or four paragraphs.", ["REQ", "SNIP"], READERS),
        S("background", "Feature background and business context", "The situation before <FeatureName>: which problem existed, for whom, and what started the work (initiative, epic or request). "
          "Why the platform needed this feature and not an existing one. Two to four paragraphs.", ["SNIP", "REQ"], READERS),
        S("objectives", "Business objectives", "The goals that the sources give for <FeatureName>. One bullet each: the goal, for whom it matters, and how the feature serves it.",
          ["REQ", "SNIP"], READERS),
        S("scope", "Feature scope", "What belongs to <FeatureName> and what does not, by functional area: creation and use, access and segmentation, catalog and search, screens and navigation, "
          "providers and reporting, related epics. One bullet for each area, with what it covers here. Say in one sentence when an area does not apply to <FeatureName>.", ["REQ", "SNIP"], READERS),
        P("ecosystem", "<FeatureName>: ecosystem", "architecture", "<FeatureName> in the middle, with its users, providers and administrators, its screens, the services and stores behind it, and the "
          "outside systems.", ["REQ", "REPO", "API", "SNIP"], READERS),
        D("inventory", "Sources and Jira reference inventory"),
        T("evolution", "Evolution timeline", ["Release or quarter", "Epic or story", "Original requirement", "Change introduced", "Business reason", "Functional impact", "Technical impact"],
          "The milestones of <FeatureName>, oldest first: first concept, creation and management, access control, segmentation, discovery, screens, provider features, reporting, integrations, latest "
          "changes. One row for each epic or larger story that changed something. Then explain in two or three paragraphs how the feature came to its present form.", ["SNIP", "REQ"], READERS),
        S("creation", "Core capabilities: creation and setup", "How an item of <FeatureName> comes into being: who creates it, what is entered or configured, which information describes it, how it is "
          "checked, approved and published, and which states it passes through. Three to five paragraphs.", ["REQ", "SNIP", "CODE"], READERS),
        S("management", "Core capabilities: management", "How it is kept up afterwards: who may change, assign, activate, deactivate or withdraw it, how versions and visibility are handled, and what "
          "differs between providers or organisations. Two to four paragraphs.", ["REQ", "SNIP", "CODE"], READERS),
        S("consumption", "Core capabilities: access and consumption", "How a user gets to <FeatureName>, starts it, works through it, completes it and sees the result, progress or score. Include repeated "
          "use and what is saved. Say where this differs from similar features, if a source says so. Three to five paragraphs.", ["REQ", "SNIP", "CODE"], READERS),
        T("access", "Access control and user segmentation", ["User type or role", "What they see", "What they can open or use", "What they can manage", "Condition"],
          "Every role, profile or group that the sources name for <FeatureName>, only with rights that a source supports. Then explain how the user is recognised, which attributes (organisation, MDO, "
          "ministry, department, designation, verified status, group) decide, how unauthorised use is prevented, and how these rules changed over time and why.", ["REQ", "SNIP", "CODE"], READERS),
        T("discovery", "Catalog, search and listing filters", ["Filter or search option", "Business purpose", "Logic", "Who uses it", "Jira issue", "Status"],
          "Every filter, search option and listing through which users find <FeatureName>. Then explain how it is listed, what a card shows, how eligibility changes the list, and how discovery improved "
          "over time.", ["REQ", "SNIP", "CODE"], READERS),
        S("screens", "Screens, navigation and player", "The screens of <FeatureName> in the order a user meets them: how the content is structured (for example a table of contents), how one moves "
          "through it, what shows progress, what is saved, how it is submitted and how the result appears. Name the screens as the sources do. Three to six paragraphs.", ["REQ", "SNIP", "CODE"], READERS),
        S("provider", "Provider and administration capabilities", "Who operates <FeatureName> (providers, organisation or platform administrators), what each of them sets up and does, and how the "
          "responsibilities are divided. Two to four paragraphs.", ["REQ", "SNIP", "CODE"], READERS),
        S("reporting", "Dashboards and reporting", "Which data <FeatureName> produces, where it is collected, which dashboards, figures, reports and exports show it, and who may see them. Keep what was "
          "required, what is implemented and what is pending apart. Two to four paragraphs.", ["REQ", "SNIP", "CODE", "API"], READERS),
        T("related", "Additional related epics and stories", ["Jira issue", "Why it is related", "Area it touches", "What it adds or changes", "Dependency or independent"],
          "Epics and stories beyond the main ones that influence <FeatureName>. Leave out issues that only share a word with it. Then say in one paragraph which of them matter most.", ["SNIP", "REQ"], READERS),
        S("workflows", "End-to-end workflows", "The workflows of <FeatureName>: creation, access, discovery, use, and monitoring. For each one a paragraph that says what it is for and whether it is current, "
          "historical, proposed or not implemented, followed by its steps (kind \"step\") with who does what.", ["REQ", "SNIP", "CODE"], READERS),
        P("lifecycle", "<FeatureName>: complete life cycle", "process", "The life of <FeatureName> from creation and publishing through access, discovery and use to completion and reporting. Only stages that the "
          "sources show.", ["REQ", "SNIP"], READERS),
        S("journey", "User journey on desktop and mobile", "The way of a user from login to the result, as a connected story. Name the differences between web and mobile app and how they came about, where the "
          "sources describe them. Two to four paragraphs.", ["REQ", "SNIP", "CODE"], READERS),
        P("journey_diagram", "<FeatureName>: user journey", "process", "What a user of <FeatureName> does and sees, from login and discovery to completion and result, with the checks on the way.", ["REQ", "SNIP"], READERS),
        S("provider_journey", "Provider journey", "The way of a provider or administrator of <FeatureName>, from login and setup to following its use. Two or three paragraphs.", ["REQ", "SNIP"], READERS),
        T("architecture", "Technical architecture and component interactions", ["Component", "Responsibility", "Input", "Output", "Connected components"],
          "The real screens, services, stores and integrations of <FeatureName>, named as in the code or the documents. Then explain how a request passes through them.", ["REPO", "CODE", "API", "MODEL", "SNIP"], READERS),
        D("apis", "API and integration overview"),
        S("data_flow", "Data flow and reporting life cycle", "Which data <FeatureName> creates and changes on the way from the user's action to storage and reports: what is sent, where it is kept, who reads it. "
          "Two to four paragraphs.", ["CODE", "API", "MODEL", "REQ", "SNIP"], READERS),
        T("gaps", "Requirement-to-implementation gap analysis", ["Functional area", "Original requirement", "Latest requirement", "Implemented behaviour", "Gap", "Status", "Jira issue"],
          "The requirements of <FeatureName> against what the code or a release reference shows, most important gaps first. Use only the status words of the instructions. Then explain the gaps that matter most: "
          "missing capabilities, incomplete journeys, conflicting requirements, dependencies.", ["REQ", "CODE", "API", "SNIP"], READERS),
        T("before_after", "Functional evolution: before and after", ["Area", "Before", "After", "Kind of change", "Jira issue"],
          "What was different before, area by area. Kind of change is one of: Added, Modified, Enhanced, Replaced, Deprecated.", ["SNIP", "REQ"], READERS),
        S("dependencies", "Dependencies and external integrations", "What <FeatureName> needs from other features, services and outside systems, what is exchanged, and what happens when one is not available. One "
          "bullet each.", ["REQ", "CODE", "API", "SNIP"], READERS),
        S("value", "Business value and platform impact", "What <FeatureName> changes for learners, providers, ministry and department administrators, platform administrators and operations. One bullet each. "
          "Measured results only when a source states them.", ["REQ", "SNIP"], READERS),
        T("comparison", "Comparison with similar features", ["Capability", "<FeatureName>", "Similar feature", "Difference"],
          "Compare <FeatureName> with the similar features or types that the sources themselves describe: creation, ownership, access, catalog, screens, use, results, reporting. Name the similar feature in its "
          "cell. No row for a comparison that no source supports.", ["SNIP", "REQ"], READERS),
        S("current", "Current functional state", "What <FeatureName> can do today, for whom and where, with the evidence for it. Then what is in progress or planned according to the sources. Two or three paragraphs.",
          ["CODE", "API", "REQ", "SNIP"], READERS),
        S("limits", "Known limitations and pending enhancements", "Limits, open defects of weight, requirements without an implementation and enhancements that are still open. One bullet each, with the Jira issue.",
          ["SNIP", "REQ", "CODE"], READERS),
        S("observations", "Key observations and recommendations", "What stands out when all the evidence on <FeatureName> is read together, such as overlaps, risks and unclear ownership, and what follows from it. One "
          "bullet each: the observation with its evidence, then the recommendation, beginning with \"Inferred:\".", ["REQ", "SNIP", "CODE"], READERS),
        D("trace", "Jira and document traceability matrix"),
        D("documents", "Documents in this set"),
    ],
    "B": [D("links", "Key links")],
    "C": [
        S("introduction", "Introduction and scope", "Purpose of the feature, the situation before it, the goals, and the scope of this specification: what is "
          "covered and, if the sources say so, what is not. Say which requirements are original and which came later. Three or four paragraphs.", ["REQ", "SNIP"]),
        S("users", "Users and roles", "Each role that takes part, its goal, its rights and its limits. One bullet of two or three sentences per role.", ["REQ", "SNIP"]),
        T("access", "Access rules", ["Role or group", "What they see", "What they can do", "Condition", "Status"],
          "Who may see and use what in <FeatureName>, only with rights that a source supports. Then explain which attributes of a user decide and what happens when access is refused.", ["REQ", "SNIP"]),
        P("usecases", "Use cases", "usecase", "The roles and what each of them can do with the feature.", ["REQ", "SNIP"]),
        S("behaviour", "How the feature behaves", "The behaviour the requirements describe, as connected text by topic: the normal course, the rules and conditions, "
          "what is shown, what is stored, what happens when something is missing or not allowed. Take these topics in turn, as far as they apply: creation and setup, access, catalog and search, screens and navigation, use and completion, provider work, reporting. Where a later story replaced a requirement, describe the present rule and say what it replaced. Five to ten paragraphs.", ["REQ", "SNIP"]),
        P("process", "Main process", "process", "The main business process with its conditions, as the requirements describe it.", ["REQ", "SNIP"]),
        S("quality", "Quality requirements and limits", "Performance, security, access, languages, devices and limits, each explained with what it means for the "
          "user or the system.", ["REQ", "SNIP"]),
        D("requirements", "Requirements"),
        D("decisions", "Reviewer decisions"),
        D("questions", "Open questions"),
    ],
    "D": [S("purpose", "What the API is for", "What other parts of the system do with these endpoints, how they belong together and in which order they are used. Say how a caller is authenticated and authorised, what goes in and what comes out, as far as the code shows it. Two to "
            "four paragraphs.", ["API", "CODE", "MODEL", "REQ"], "engineers", ["API"]),
          D("overview", "Overview"), D("endpoints", "Endpoints"), D("reconciliation", "Swagger or Postman compared with the code"),
          D("spec", "OpenAPI specification")],
    "E": [
        S("surroundings", "The feature and its surroundings", "Where the feature sits in the platform: who uses it, which parts of the platform it needs, which outside "
          "systems take part, and what passes between them. Three or four paragraphs.", ["REQ", "REPO", "CODE", "API", "SNIP"]),
        P("overview_diagram", "Context", "architecture", "The feature in the middle, with the people, the parts of the platform and the outside systems around it.",
          ["REQ", "REPO", "CODE", "API", "SNIP"]),
        P("interaction", "Main interaction", "sequence", "The most important interaction between a user, the screens, the services and outside systems.",
          ["REQ", "CODE", "API", "SNIP"]),
        P("creation", "Creation and publishing", "process", "How an item of <FeatureName> is created, configured, checked and published, with who does each step.", ["REQ", "SNIP", "CODE"]),
        P("access", "Access control", "process", "How <FeatureName> decides whether a user may see and open it: recognising the user, reading the profile, checking role and attributes, allowing or refusing.", ["REQ", "SNIP", "CODE"]),
        P("segmentation", "User segmentation and eligibility", "process", "Which attributes of a user (organisation, MDO, department, designation, group, verified status) lead to which view or right in <FeatureName>.",
          ["REQ", "SNIP", "CODE"]),
        P("discovery", "Catalog, search and filters", "process", "How a user finds <FeatureName> through catalog, search, filters and details.", ["REQ", "SNIP", "CODE"]),
        P("screens", "Screens and navigation", "sequence", "How the screens of <FeatureName> work together while it is used: opening, moving through it, saving, submitting and showing the result.", ["REQ", "CODE", "API", "SNIP"]),
        P("provider", "Provider and administration workflow", "process", "What a provider or administrator of <FeatureName> does, from setup to following its use.", ["REQ", "SNIP"]),
        P("reporting", "Dashboard and reporting data flow", "architecture", "Where the data of <FeatureName> comes from, through which services and stores it passes, and which dashboards or reports show it.",
          ["REQ", "SNIP", "CODE", "API"]),
        P("services", "Services and APIs", "sequence", "The calls between the screens, services, stores and outside systems of <FeatureName>, with request and answer.", ["API", "CODE", "REPO", "MODEL"], "engineers", ["CODE", "API"]),
        P("history", "Before and now", "architecture", "The parts of <FeatureName> that existed first and the parts added or replaced later. Say in each edge since when, if a source names it. Only when the sources describe both states.",
          ["SNIP", "REQ"]),
        D("context", "Found in the code"), D("sequences", "Calls found in the code"), D("basis", "What the diagrams from code are based on")],
    "F": [
        S("overview", "Architecture overview", "How the feature is built at a high level: the idea of the design, the repositories, services and screens that take part, "
          "what each is responsible for and why the work is divided this way. Four to six paragraphs.",
          ["REPO", "API", "MODEL", "DOC", "REQ", "CODE"], "architects and engineers"),
        P("architecture", "Architecture diagram", "architecture", "Users, screens, services, stored data and outside systems of the feature, and what passes between them.",
          ["REPO", "API", "MODEL", "REQ", "CODE"], "architects and engineers"),
        T("components", "Components", ["Component", "Responsibility", "Input", "Output", "Connected components"],
          "Each real screen, service, store and integration of <FeatureName>, named as in the code. Then explain how they work together and which of them are shared with other features.",
          ["REPO", "CODE", "API", "MODEL", "REQ"], "architects and engineers"),
        D("diagram", "Components and calls found in the code"),
        S("data_flow", "Data flow", "How data moves for the main user actions, from the screen to storage and back: what is sent, who changes it, where it is kept. Name "
          "only calls and endpoints that the code or the sources show.", ["API", "CODE", "MODEL", "REQ", "DOC"], "architects and engineers"),
        P("data_flow_diagram", "Data flow diagram", "sequence", "The main user action, from the screen through the services to storage and back.",
          ["API", "CODE", "MODEL", "REQ"], "architects and engineers"),
        S("integrations", "Integrations", "External systems, other services and background jobs: what each is used for, what is exchanged, and what happens when it "
          "does not answer.", ["CODE", "API", "REQ", "DOC"], "architects and engineers"),
        S("nfr", "Quality requirements", "How the non-functional requirements and constraints (performance, security, access, limits) are addressed, and where the "
          "code differs from them. Give each one a status in the words of the instructions.", ["REQ", "CODE", "DOC"], "architects and engineers"),
    ],
    "G": [
        S("modules", "Modules", "Each relevant file or module: its responsibility, its most important functions by name, and who uses it. One bullet of two to four "
          "sentences each.", ["CODE", "DOC"], "engineers", ["CODE"]),
        P("module_diagram", "Module diagram", "modules", "The files, components and services of the feature and how they use each other.", ["CODE", "API", "MODEL"],
          "engineers", ["CODE"]),
        D("endpoint_table", "Endpoints and handlers"),
        S("logic", "How the code works", "The main functions step by step: what starts them, what they check, what they call, what they store or show. Name the functions and "
          "fields as in the code. Four to eight paragraphs.", ["CODE", "API"], "engineers", ["CODE"]),
        P("logic_diagram", "Sequence of the main function", "sequence", "The main function of the feature as calls between the modules, services and stores in the code.",
          ["CODE", "API", "MODEL"], "engineers", ["CODE"]),
        P("states", "States", "state", "The states that the main object or screen of the feature goes through, as the code or the requirements show.", ["CODE", "REQ"], "engineers"),
        D("models", "Data models"),
        S("errors", "Errors and edge cases", "Error responses and edge cases visible in the code: when each happens, what the code does and what the user sees.",
          ["CODE", "API"], "engineers", ["CODE"]),
    ],
    "H": [
        S("scope", "Design scope", "What this design covers, the goals it serves and its limits, based on the HLD and LLD. Two or three paragraphs.", ["DOC", "REQ"], "engineers and reviewers"),
        P("solution", "Solution at a glance", "architecture", "The whole solution: users, screens, services, stored data and outside systems.", ["REQ", "REPO", "API", "MODEL", "CODE"],
          "engineers and reviewers"),
        S("decisions", "Design decisions", "Design decisions that are visible in the code or stated in the sources. For each: what was decided, what it leads to, and the reason "
          "if a source gives one. Say when a later change replaced an earlier decision.", ["CODE", "DOC", "SNIP"], "engineers and reviewers"),
        S("data", "Data design", "Stored data: what each record stands for, its fields, where it is stored, who writes and who reads it.", ["MODEL", "CODE", "DOC"],
          "engineers and reviewers", ["MODEL", "CODE"]),
        S("interfaces", "Interfaces", "The interfaces this feature offers and uses: purpose, what goes in, what comes out.", ["API", "CODE", "DOC"], "engineers and reviewers", ["API", "CODE"]),
        S("security", "Security and access", "Who may do what, which attributes of a user decide, where in the code this is checked, what happens on refusal, and how personal or restricted data is protected.", ["REQ", "CODE", "DOC"], "engineers and reviewers"),
        D("traceability", "Requirement traceability"),
    ],
    "I": [
        S("about", "What you can do with it", "What the feature gives the user, in two short paragraphs without technical words.", ["REQ", "SNIP"], "end users"),
        S("getting_started", "Before you start", "Who can use the feature, what they need first (role, organisation, verified profile or other conditions) and where they find it on the web and in the mobile app.",
          ["REQ", "SNIP", "CODE"], "end users"),
        P("journey", "The way through", "process", "What the user does and sees, from opening the feature to the result.", ["REQ", "SNIP"], "end users"),
        S("tasks", "How to", "The tasks users can do, each as numbered steps (kind \"step\"). Say before the steps of a task, as a paragraph, what it is for and when it is "
          "needed. Say in each step what to do and what appears then. Begin with finding and opening it, then using it, then seeing the result. Tasks of providers or administrators come last. Use only actions the sources describe.", ["REQ", "SNIP", "CODE"], "end users"),
        S("troubleshooting", "If something goes wrong", "Messages or refusals users may see (for example a missing field or no permission), what they mean and what to do.",
          ["CODE", "REQ"], "end users"),
    ],
    "J": [D("summary", "Summary"), D("table", "Requirement by requirement"), D("questions", "Questions for engineering")],
    "IP": [],      # made from screens, app/pipeline/ui_manual.py
    # ---- Requirement Intelligence (requirements runs): before development, from Jira, Confluence and files only, never from code.
    # Each cites the requirement IDs of the approved inventory (Gate B), so stories in Delivery trace back to them.
    "BR": [
        S("goals", "Business goals", "Why the organisation wants <FeatureName>: the business problem, the opportunity and the goals, each with the requirement IDs "
          "that state it. One bullet per goal: the goal, for whom it matters and how it is measured, if a source says so.", ["REQ", "SNIP", "DOC"], BUSINESS),
        T("stakeholders", "Stakeholders", ["Stakeholder", "Interest", "Responsibility", "Requirement IDs"],
          "Every stakeholder, sponsor, user group and team that the sources name for <FeatureName>. Then say in one paragraph who decides and who signs off.",
          ["REQ", "SNIP"], BUSINESS),
        S("scope", "Scope", "What is in scope and what is out of scope for <FeatureName>, as two lists of bullets (In scope, Out of scope). Name the requirement IDs "
          "of each item in scope. Say what the sources leave open.", ["REQ", "SNIP", "DOC"], BUSINESS),
        S("business_requirements", "Business requirements", "The business requirements of <FeatureName>, one bullet each, beginning with its requirement ID: "
          "what the business needs and why. Keep the wording of the approved requirement; do not add requirements.", ["REQ", "SNIP"], BUSINESS),
        T("kpis", "Success metrics and KPIs", ["Metric or KPI", "Target", "How it is measured", "Requirement IDs"],
          "The measures of success that the sources give for <FeatureName>. Only targets a source states; else write Not documented.", ["REQ", "SNIP"], BUSINESS),
        S("assumptions", "Assumptions", "The assumptions the requirements and sources rest on, one bullet each, with the requirement IDs they concern.", ["REQ", "SNIP", "DOC"], BUSINESS),
        S("constraints", "Constraints", "Budget, time, regulatory, organisational and technical constraints that the sources name, one bullet each, with requirement IDs.",
          ["REQ", "SNIP"], BUSINESS),
        T("risks", "Risks", ["Risk", "Impact", "Likelihood", "Mitigation", "Requirement IDs"],
          "The business risks of <FeatureName> that the sources show or that follow from open questions and conflicts. Mark a risk that no source states with Inferred.",
          ["REQ", "SNIP", "DOC"], BUSINESS),
        D("requirements", "Requirement inventory (business and constraints)"),
    ],
    "PR": [
        S("problem", "Problem statement", "The problem <FeatureName> solves, for whom, and what happens today without it. Start with one sentence that a person "
          "outside the project understands. Two or three paragraphs, citing requirement IDs.", ["REQ", "SNIP", "DOC"], PRODUCT),
        T("personas", "Users and personas", ["Persona or role", "Goal", "Pain today", "What they need from the product"],
          "Every user role and persona that the sources name for <FeatureName>, only with needs that a source supports.", ["REQ", "SNIP"], PRODUCT),
        S("goals", "Goals and non-goals", "The product goals of <FeatureName> and what it deliberately does not do, as two lists of bullets (Goals, Non-goals), "
          "each with requirement IDs where a requirement states it.", ["REQ", "SNIP", "DOC"], PRODUCT),
        T("features", "Features and user stories", ["Feature", "User story", "Requirement IDs", "Priority"],
          "The features of <FeatureName> with their user stories, written as: As a role, I want something, so that benefit. One row per story, citing the "
          "requirement IDs it covers. Priority only when a source gives it. Then say in one paragraph how the features belong together.", ["REQ", "SNIP"], PRODUCT),
        P("journey", "User journey", "process", "The main way a user goes through <FeatureName>, from the first action to the result, as the requirements describe it.",
          ["REQ", "SNIP"], PRODUCT),
        S("journeys", "User journeys", "The main user journeys of <FeatureName>, each as a short story: who starts, what they do and see, how it ends. Name the "
          "requirement IDs on the way. Two to four paragraphs.", ["REQ", "SNIP"], PRODUCT),
        S("release_scope", "Release scope and MVP", "What the first release (minimum viable product) of <FeatureName> must contain and what can follow later, "
          "as two lists of bullets with requirement IDs. Say when the sources do not decide it.", ["REQ", "SNIP", "DOC"], PRODUCT),
        S("metrics", "Success metrics", "How the product team will know that <FeatureName> works: adoption, use, quality and outcome measures that the sources give, "
          "one bullet each, with targets only when a source states them.", ["REQ", "SNIP"], PRODUCT),
        S("open_questions", "Open questions", "The product questions that are still open for <FeatureName>: missing decisions, conflicting requirements and unclear "
          "rules, one bullet each, with the requirement IDs concerned.", ["REQ", "SNIP", "DOC"], PRODUCT),
        D("requirements", "Requirement inventory (business and functional)"),
        D("questions", "Open questions of the requirement review"),
    ],
    "FR": [
        S("purpose", "Purpose and scope", "What this specification covers for <FeatureName> and for whom it is written: the functions it specifies, what it leaves "
          "to other documents (the BRD for business goals, the PRD for product scope), and what is out of scope. Two paragraphs.", ["REQ", "SNIP", "DOC"], FUNCTIONAL),
        T("functions", "Functional requirements by feature", ["Requirement ID", "Function", "Input", "Processing", "Output"],
          "Every functional requirement of <FeatureName>, grouped by feature or area, one row per requirement ID: what goes in, what the system does with it, and "
          "what comes out. Keep the approved wording; write Not documented where a source does not say.", ["REQ", "SNIP"], FUNCTIONAL),
        S("behaviour", "Functional behaviour", "For each area of <FeatureName>, the behaviour the requirements describe: the normal course, the conditions, what is "
          "shown and stored, and what happens when something is missing, wrong or not allowed. Name the requirement IDs. Three to eight paragraphs.", ["REQ", "SNIP"], FUNCTIONAL),
        T("rules", "Business rules", ["Rule", "Condition", "Result", "Requirement IDs"],
          "The business rules and validations of <FeatureName>: limits, eligibility, states and calculations, only as the sources state them.", ["REQ", "SNIP"], FUNCTIONAL),
        T("acceptance", "Acceptance criteria", ["Requirement ID", "Given", "When", "Then"],
          "The acceptance criteria of each functional requirement of <FeatureName>, one row per criterion, in the form given, when, then. Use the acceptance criteria "
          "of the approved requirements; add none of your own.", ["REQ", "SNIP"], FUNCTIONAL),
        S("non_functional", "Non-functional requirements", "Performance, security, availability, accessibility, languages, devices and limits that the requirements "
          "state, one bullet each beginning with its requirement ID, with what it means for the user or the system.", ["REQ", "SNIP"], FUNCTIONAL),
        T("interfaces", "Interfaces at a functional level", ["Interface", "With whom or what", "What is exchanged", "Requirement IDs"],
          "The screens, notifications, reports, imports, exports and other systems that <FeatureName> works with, as the requirements describe them, without technical "
          "detail such as endpoints or data models.", ["REQ", "SNIP", "DOC"], FUNCTIONAL),
        P("process", "Main functional flow", "process", "The main functional flow of <FeatureName> with its decisions, as the requirements describe it.", ["REQ", "SNIP"], FUNCTIONAL),
        T("traceability", "Traceability to the BRD and PRD", ["Requirement ID", "Business goal or requirement (BRD)", "Feature or user story (PRD)"],
          "For each functional requirement of <FeatureName>, the business goal or requirement of the BRD and the feature or user story of the PRD it serves, by their "
          "requirement IDs or section names. Write Not documented when no link can be shown.", ["REQ", "DOC"], FUNCTIONAL),
        D("requirements", "Requirement inventory"),
        D("questions", "Open questions"),
    ],
}
