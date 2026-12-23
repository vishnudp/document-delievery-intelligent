"""Actions the assistant does not carry out itself: it says where and how, and opens the page (master prompt section 9).

Creating a project, uploading files, starting an import, writing a test case or changing who works on what all have their own
screens with their own checks. The assistant shows the steps and a card that opens the right page; it never does them silently.
"""
from __future__ import annotations

import re

from app.assistant.capabilities import Ask, Capability, Result, register

# (pattern, title, page under the project or None for a page of the app, steps)
WAYS: list[tuple[str, str, str | None, str]] = [
    (r"\b(create|add|new|start|set ?up) (a |new |another )?project\b", "Create a project", "#projects",
     "Open Projects and press Add project. Type the name, choose the quarters and press Create project and check readiness. Then give people their roles under the project's Settings, People and roles."),
    (r"\bupload (a |the |some )?(documents?|files?|pdfs?)\b", "Upload files for a feature", "pipeline",
     "Open the feature in the pipeline, choose Uploaded files only beside Read from, and press Upload files. For a Swagger or Postman file use Upload Swagger or Postman file."),
    (r"\b(start|run|do|begin|new)\s+(an? )?(excel|spreadsheet|csv|workbook) import\b|^\W*import (an? |the )?(excel|spreadsheet|csv|workbook)\b", "Import a spreadsheet", "delivery/import",
     "In Delivery, Import: choose a source, pick the .xlsx or .csv file and press Upload and preview. Check the preview, then Propose applying; it is approved in Decisions."),
    (r"\b(create|add|new|write) (an? )?(test (scenario|case)s?|scenarios?)\b", "Add a test case", "delivery/quality",
     "In Delivery, Quality and testing, Test cases: Add a case with the story it covers and its priority. Results are recorded on the case."),
    (r"\bassign\b.*\b(resources?|person|people|members?|someone|developer|tester)\b|\b(add|allocate) (a )?(resource|team member)\b", "Assign people", "delivery/team",
     "Give the person a role under the project's Settings, People and roles; add them to the team with their availability in Delivery, Team; then set them as assignee on the items in Work."),
    (r"\b(submit|raise|create|send) (an? )?approval( request)?\b", "Ask for an approval", "delivery/decisions",
     "Changes with impact become proposals by themselves: change the sprint scope, propose an import, calibrate sizes or check a release, and the proposal waits in Decisions for a person with the right."),
    (r"\b(update|change|edit) (the |a |our )?project (description|name|details|profile)\b", "Change the project's description", "settings/general",
     "Open the project's Settings, General, change the description and save. How the project is run (methodology, team model) is in Delivery, Settings."),
    (r"\b(navigate|go|take me|get) to (the )?(\w+ ?){1,3}(page|tab|screen)?\b|\bwhere (is|do i find|can i find) the (\w+ ?){1,3}(page|tab|screen)\b", "Find a page", None,
     "The menu at the top holds the project's pages: Pipeline, Features and documents, Docs site, Delivery (Overview, Requirements, Work, Plan, Team, Engineering Intelligence, Quality and testing, DevOps and release, Production and incidents, Agile process, Reports, Meetings, Decisions, Workflows, Finance, Import, Settings) and Settings."),
]
PAGES = {"release": "delivery/devops", "deploy": "delivery/devops", "quality": "delivery/quality", "test": "delivery/quality", "requirement": "delivery/requirements",
         "retrospective": "delivery/agile", "maturity": "delivery/agile", "agile": "delivery/agile", "engineering": "delivery/engineering", "incident": "delivery/operations", "production": "delivery/operations", "decision": "delivery/decisions", "approval": "delivery/decisions",
         "plan": "delivery/plan", "sprint": "delivery/plan", "team": "delivery/team", "import": "delivery/import", "finance": "delivery/finance",
         "report": "delivery/reports", "work": "delivery/work", "overview": "delivery/overview", "docs": "docs", "document": "docs", "pipeline": "pipeline",
         "setting": "settings/general"}


def _navigate(a: Ask) -> Result:
    for pat, title, page, steps in WAYS:
        if not re.search(pat, a.words):
            continue
        if page is None:
            page = next((v for k, v in PAGES.items() if k in a.words), None)
        if page is None:
            return Result(steps)
        link = page if page.startswith("#") else (f"#ws-{a.project_id}/{page}" if a.project_id else "#projects")
        note = "" if page.startswith("#") or a.project_id else " Open a project first."
        res = Result(f"I don't do this in the chat; it has its own screen with its own checks. {steps}{note}")
        res.card = {"kind": "open", "title": title, "link": link, "summary": "Opens the page; nothing is changed until you do it there."}
        return res
    return Result("Tell me what you want to do, for example \"create a project\" or \"start an Excel import\".", outcome="clarify")


register(Capability(
    "app.navigate", "Where and how to do something", "help", None, None, "internal", "read",
    tuple(p for p, *_ in WAYS), _navigate, needs_project=False, weight=1.8,
    examples=("Create a project.", "Upload a document.", "Start an Excel import.", "Create a test scenario.", "Assign an authorised resource.",
              "Submit an approval request.", "Update a project description.", "Take me to the release page"),
    description="The way to an action the assistant does not carry out itself"))
