"""Gold questions for the assistant: the example questions of the master prompts (chatbot, delivery intelligence, documentation
pipeline) with the capability that must answer them. "a|b" means either is right. A tuple means the question has more than one
part and each part must be answered.

Used by tests/test_assistant.py (routing must be right for every one) and by `python -m tests.assistant_gold` (a report).
"""
from __future__ import annotations

SIGNED_IN: list[tuple[str, str | tuple[str, ...]]] = [
    # the question that started this list
    ("please share the deployment guide and release plan for last sprint", ("pipeline.document", "release.plan")),
    ("Share the deployment guide", "pipeline.document"),
    ("What is the release plan for the last sprint?", "release.plan"),
    # chatbot 7.1: documents
    ("Generate an HLD for this project.", "pipeline.generate"),
    ("Create an API documentation report.", "pipeline.generate"),
    ("Generate the sprint closure report.", "delivery.sprint_report"),
    ("Summarise the latest release documentation.", "pipeline.document|pipeline.documents"),
    ("Show missing documentation.", "pipeline.missing_docs"),
    ("Compare the latest requirements against implementation.", "pipeline.document"),
    ("Generate the quarter estimation effectiveness report.", "delivery.sprint_report"),
    ("Which documents does this project have?", "pipeline.documents"),
    ("Show me the HLD", "pipeline.document"),
    ("Where is the pipeline of this project?", "pipeline.run_status"),
    ("Which step waits for approval?", "pipeline.run_status"),
    # advanced level S3: free-form analytics, as a checked query
    ("How many open bugs per priority?", "analytics.query"),
    ("Total estimate of stories by sprint", "analytics.query"),
    ("How many deployments failed by environment?", "analytics.query"),
    ("Number of decisions by status", "analytics.query"),
    ("How many items does each assignee have?", "analytics.query"),
    ("Average story points of finished stories by size", "analytics.query"),
    # chatbot 7.2: delivery
    ("What is the current delivery status?", "delivery.status"),
    ("Which stories are delayed?", "delivery.delayed"),
    ("What is the expected completion date?", "delivery.forecast"),
    ("Which dependencies are blocking the sprint?", "delivery.dependencies"),
    ("What is the current project health?", "delivery.status"),
    ("What is the impact of adding this requirement?", "delivery.add_task|delivery.capacity"),
    ("Which projects are at risk this quarter?", "delivery.portfolio"),
    # chatbot 7.3: estimation
    ("How accurate was our T-shirt sizing in Q2?", "delivery.estimation"),
    ("Compare estimated effort with actual effort.", "delivery.estimation"),
    ("Which T-shirt sizes are consistently underestimated?", "delivery.estimation"),
    ("What was the actual development versus QA effort?", "delivery.estimation"),
    ("Which stories had the highest estimation variance?", "delivery.estimation"),
    ("Did our estimation accuracy improve over the last three quarters?", "delivery.trends"),
    ("Share the link of documentation for AI tutor", "pipeline.document"),
    ("Where is the user manual of the tutor feature?", "pipeline.document"),
    ("Is the HLD approved?", "pipeline.document"),
    ("Share the public docs site link", "pipeline.document|pipeline.documents"),
    ("Which features have documentation?", "pipeline.documents"),
    ("documentation of this project", "pipeline.documents"),
    ("Show the estimation history quarter by quarter", "delivery.estimate_history"),
    ("Which estimates changed this quarter?", "delivery.estimate_history"),
    ("Why were stories re-estimated in Q3?", "delivery.estimate_history"),
    ("Show the deviation report", "delivery.deviation"),
    ("Which items are outside the estimation tolerance?", "delivery.deviation"),
    ("What is the estimate deviation by quarter?", "delivery.deviation"),
    ("What should we change in next quarter's sizing model?", "delivery.sizing_advice"),
    ("Compare the old and proposed sizing models.", "delivery.sizing_advice"),
    # chatbot 7.4: QA
    ("What is the current QA status?", "qa.status"),
    ("Which test cases failed?", "qa.status"),
    ("Which defects are blocking release?", "qa.blocking_defects"),
    ("What is the regression coverage?", "qa.status"),
    ("How much QA effort remains?", "qa.status"),
    ("Which defects were reopened?", "qa.status|qa.blocking_defects"),
    ("What is the current UAT status?", "release.readiness"),
    # chatbot 7.5: release
    ("Is this release ready?", "release.readiness"),
    ("Which quality gates have failed?", "release.readiness"),
    ("What is the SonarQube status?", "quality.code"),
    ("Are there any outstanding approvals?", "delivery.decisions"),
    ("Is production deployment permitted?", "release.readiness|release.deploy"),
    ("What are the risks of releasing now?", "release.readiness"),
    ("Generate the release readiness report.", "delivery.sprint_report|release.readiness"),
    # chatbot 7.6 and delivery: knowledge
    ("Why was this feature delayed?", "knowledge.search|delivery.delayed"),
    ("What decisions were made last quarter?", "delivery.decisions"),
    ("Have we implemented similar functionality?", "knowledge.search"),
    ("Which integration issues occurred previously?", "knowledge.search"),
    ("What were the lessons learned from the previous release?", "knowledge.search"),
    ("What decisions were made regarding this integration?", "knowledge.search|delivery.decisions"),
    ("Which dependencies affected this release?", "delivery.dependencies"),
    ("Have we implemented something similar before?", "knowledge.search"),
    ("What were the major QA issues in the previous release?", "qa.status|qa.blocking_defects"),
    ("What caused the previous estimation variance?", "delivery.estimation"),
    ("Search the meeting notes for payment", "knowledge.search"),
    # chatbot 7.7: data hub
    ("When was this project data last synchronised?", "delivery.sync"),
    ("Which records failed during Excel import?", "delivery.sync"),
    ("Are there conflicts between Jira and Excel?", "delivery.sync"),
    ("Which fields are missing?", "delivery.data_health"),
    ("Which source is authoritative for actual effort?", "delivery.sync"),
    ("How many records are stale?", "delivery.data_health|delivery.sync"),
    # chatbot 8: analytics
    ("Show all active projects.", "pipeline.projects|delivery.portfolio"),
    ("Which projects are delayed?", "delivery.portfolio"),
    ("Show the current sprint status.", "delivery.period"),
    ("Compare Q1 and Q2 T-shirt sizing accuracy.", "delivery.trends|delivery.estimation"),
    ("Show actual versus estimated development effort.", "delivery.estimation"),
    ("Identify the top five estimation variances.", "delivery.estimation"),
    ("Which team members are overallocated?", "delivery.capacity"),
    ("Show resource utilisation by project.", "delivery.capacity|delivery.portfolio"),
    ("Identify upcoming capacity gaps.", "delivery.capacity"),
    ("Show defect trends by module.", "qa.status"),
    ("Compare planned and actual QA effort.", "qa.status|delivery.estimation"),
    ("Which stories are awaiting retesting?", "qa.status"),
    ("Which releases are ready for UAT?", "release.plan"),
    ("Which releases have failed quality gates?", "release.plan|release.readiness"),
    ("Show pending production approvals.", "delivery.decisions"),
    ("Show all at-risk projects.", "delivery.portfolio"),
    ("Compare delivery performance across projects.", "delivery.portfolio"),
    ("Identify recurring delivery bottlenecks.", "delivery.dependencies|delivery.delayed|delivery.trends"),
    # delivery master prompt: copilot
    ("What is the current delivery risk?", "delivery.status|delivery.forecast"),
    ("Which stories are likely to miss the sprint?", "delivery.delayed"),
    ("What is the remaining effort?", "delivery.forecast"),
    ("Which teams are overloaded?", "delivery.capacity"),
    ("What is the expected portfolio delivery position?", "delivery.portfolio"),
    ("Which dependencies are blocking development?", "delivery.dependencies"),
    ("Which modules have recurring technical issues?", "qa.status|quality.code"),
    ("What is the current test coverage?", "qa.status|quality.code"),
    ("Which defects are delaying release?", "qa.blocking_defects"),
    ("How accurate were our estimates?", "delivery.estimation"),
    ("Which vendors are meeting commitments?", "delivery.portfolio"),
    ("What is the overall delivery health?", "delivery.status"),
    # chatbot 13.3: contextual
    ("Compare estimate versus actual.", "delivery.estimation"),
    ("Show T-shirt sizing variance.", "delivery.estimation"),
    ("Generate next-quarter recommendations.", "delivery.sizing_advice"),
    ("Show failed test cases.", "qa.status"),
    ("Identify release-blocking defects.", "qa.blocking_defects"),
    ("Check release readiness.", "release.readiness"),
    ("Show failed quality gates.", "release.readiness"),
    ("List pending approvals.", "delivery.decisions"),
    # chatbot 9: actions (prepared or shown the way, never done silently)
    ("Create a project.", "app.navigate"),
    ("Create a task.", "delivery.add_task"),
    ("Upload a document.", "app.navigate"),
    ("Start an Excel import.", "app.navigate"),
    ("Generate a report.", "delivery.sprint_report"),
    ("Create a test scenario.", "app.navigate"),
    ("Assign an authorised resource.", "app.navigate"),
    ("Create a change request.", "delivery.scope_change|app.navigate"),
    ("Submit an approval request.", "app.navigate|delivery.decisions"),
    ("Generate release documentation.", "pipeline.generate|delivery.sprint_report"),
    ("Update a project description.", "app.navigate"),
    # chatbot 21: scenarios
    ("Show me the current delivery status of my project.", "delivery.status"),
    ("Which tasks are assigned to me and what are their dependencies?", "delivery.my_tasks"),
    ("Which defects are currently blocking release?", "qa.blocking_defects"),
    ("Compare our T-shirt sizing against actual development and QA effort for the previous quarter.", "delivery.estimation"),
    ("What changes should we make to our T-shirt sizing for next quarter?", "delivery.sizing_advice"),
    ("What is the budget of this project?", "finance.summary"),
    ("Change the sprint commitment and add this new task.", "delivery.add_task"),
    ("Deploy this release to production.", "release.deploy"),
    ("Generate the project HLD and sprint closure report.", ("pipeline.generate", "delivery.sprint_report")),
    # the platform, asked by someone signed in
    ("How does T-shirt sizing work?", "help.search"),
    ("How can I connect Jira?", "help.search"),
    ("How can I check whether my project delivery is delayed?", "help.search"),
    ("What does the AI Copilot do?", "help.search"),
    ("What is Project Delivery Intelligence?", "help.search"),
    ("How do I navigate to the release page?", "help.search|app.navigate"),
]

VISITOR = [
    "What is this platform?", "What are its main features?", "What is Project Delivery Intelligence?", "How does T-shirt sizing work?",
    "How does estimation intelligence work?", "How can I connect Jira?", "How can I upload an Excel workbook?", "How do I create a project?",
    "What is the difference between manual QA and automation testing?", "How does release management work?",
    "How do I generate project documentation?", "How can I configure an organisation?", "What integrations are supported?",
    "What does the AI Copilot do?", "What are the available subscription packages?", "How can I register or request access?",
    "How can I check whether my project delivery is delayed?",
]


def expected(e: str | tuple[str, ...]) -> list[set[str]]:
    return [set(x.split("|")) for x in (e if isinstance(e, tuple) else (e,))]


# Other wording, without the words the phrases look for: what embeddings are for. Reported with --embed, not required.
PARAPHRASES = [
    ("When are we realistically wrapping up everything that is still open?", "delivery.forecast"),
    ("Is anybody on the team carrying too much next sprint?", "delivery.capacity"),
    ("How healthy is the codebase according to static analysis?", "quality.code"),
    ("How much cash have we burned compared with what was planned?", "finance.summary"),
    ("Which pieces of work are stuck and holding others up?", "delivery.blockers|delivery.dependencies|delivery.risks"),
    ("Did our guesses about effort turn out right last quarter?", "delivery.estimate_accuracy|delivery.deviation|delivery.estimate_history"),
    ("Are we fit to push the new version to customers?", "release.readiness"),
    ("What did we agree on in the steering call?", "knowledge.search|delivery.meetings"),
]


if __name__ == "__main__":      # a report: python -m tests.assistant_gold [--embed]
    import asyncio
    import sys
    from app.assistant import embed, engine
    from app.assistant.capabilities import load
    caps = list(load().values())
    use = "--embed" in sys.argv
    emb = embed.embedder() if use else None
    meaning = (lambda q: asyncio.run(embed.route_scores(emb, caps, engine.normalise(q)))) if use else (lambda q: None)  # noqa: E731
    bad = 0
    for q, ex in PARAPHRASES if use else []:
        got = engine.plan_routes(caps, q)[0]
        got_e = engine.plan_routes(caps, q, meaning(q))[0]
        print("PARAPHRASE", q, "| TF-IDF:", got.cap.key if got.cap else None, got.confident, "| with embeddings:", got_e.cap.key if got_e.cap else None,
              got_e.confident, "OK" if got_e.cap and got_e.cap.key in ex.split("|") else f"want {ex}")
    for q, e in SIGNED_IN:
        got = engine.plan_routes(caps, q, meaning(q))
        want = expected(e)
        ok = len(got) == len(want) and all((g.cap.key if g.cap else "-") in w for g, w in zip(got, want))
        bad += not ok
        print("OK " if ok else "BAD", q, "->", [(g.cap.key if g.cap else None, round(g.score, 2), g.confident) for g in got], "" if ok else f"want {e}")
    print(f"{len(SIGNED_IN) - bad} of {len(SIGNED_IN)} right")
