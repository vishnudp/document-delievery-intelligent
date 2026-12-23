"""Demo project with made-up delivery data, to try Delivery Intelligence and its approvals.

    cd backend && .venv/bin/python -m app.delivery.demo [http://127.0.0.1:8000]
    cd backend && .venv/bin/python -m app.delivery.demo --extend   (adds the data of phases 2 to 6 to an older demo project)
    cd backend && .venv/bin/python -m app.delivery.demo --history  (adds a closed Q3 2026, re-estimates and variance reasons)
    cd backend && .venv/bin/python -m app.delivery.demo --engineering  (switches on the engineering and operations modules of
                  phase 7 and adds their demonstration records: skills, dependencies, code changes, builds, security findings,
                  test suites, environments, incidents and service figures)

Needs a running backend with AUTH_MODE=password. It creates five demo accounts in the default organisation (password
DEMO_PASSWORD, change or deactivate them afterwards), then fills the project "Delivery demo (mock data)" through the
same API the screens use, so every rule and approval applies. Everything is made up. Run it once; a second run stops
when the project exists.
"""
from __future__ import annotations

import base64

import sys

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.api.auth import create
from app.config import settings
from app.db import make_engine
from app.models import Account

DEMO_PASSWORD = "Demo-pass-2026"
PROJECT = "Delivery demo (mock data)"
PEOPLE = [  # user, name, organisation admin, roles in the project
    ("demo.admin", "Demo Admin", True, ["admin"]),
    ("demo.dm", "Dina (delivery manager)", False, ["delivery_manager"]),
    ("demo.pm", "Pia (project manager)", False, ["project_manager"]),
    ("demo.dev", "Dev (team member)", False, ["team_member"]),
    ("demo.qa", "Quinn (QA lead)", False, ["qa_lead"]),
]


def accounts() -> None:
    with Session(make_engine(settings.database_url)) as db:
        for user, name, admin, _ in PEOPLE:
            if db.get(Account, user) is None:
                try:
                    create(db, user, name, DEMO_PASSWORD, admin, "delivery demo")
                except HTTPException as e:
                    sys.exit(f"{user}: {e.detail}")


class As:
    def __init__(self, base: str, user: str):
        self.c = httpx.Client(base_url=base, timeout=60)
        r = self.c.post("/api/auth/login", json={"user": user, "password": DEMO_PASSWORD})
        if r.status_code != 200:
            sys.exit(f"{user} could not sign in ({r.status_code}). Is the backend running with AUTH_MODE=password?")

    def __call__(self, method: str, path: str, body: dict | None = None) -> dict:
        r = self.c.request(method, path, json=body)
        if r.status_code >= 400:
            sys.exit(f"{method} {path}: {r.status_code} {r.text[:300]}")
        return r.json() if r.content else {}


def main(base: str) -> None:
    if settings.auth_mode != "password":
        sys.exit("Set AUTH_MODE=password in backend/.env and restart the backend first.")
    accounts()
    admin, dm, pm, dev, qa = (As(base, p[0]) for p in PEOPLE)
    if any(w["name"] == PROJECT for w in admin("GET", "/api/workspaces")):
        sys.exit(f"'{PROJECT}' exists already. Delete it in Projects to make it again.")

    ws = admin("POST", "/api/workspaces", {"name": PROJECT, "platform": "Citizen Services Portal", "description": "Made-up data to try Delivery Intelligence",
                                          "releases": ["Q1"], "docs_site_url": "", "enabled_integrations": [],
                                          "llm_policy": {"allow_online": False, "data_classification": "internal"}})["id"]
    for user, name, _, roles in PEOPLE:
        admin("PUT", f"/api/workspaces/{ws}/members", {"user": user, "display_name": name, "roles": roles})
    units = admin("GET", "/api/organisation/delivery")["business_units"]
    unit = next((u["id"] for u in units if u["name"] == "Digital Services"), None) or admin("POST", "/api/organisation/delivery/units", {"name": "Digital Services"})["id"]

    B = f"/api/projects/{ws}/delivery"
    dm("PUT", f"{B}/config/module.delivery.enabled", {"value": True})
    dm("PUT", f"{B}/profile", {"business_unit_id": unit, "operating_model": "hybrid", "methodology": "scrum", "client": "State IT Department",
                               "vendor": "Demo vendor", "starts_on": "2026-10-01", "ends_on": "2027-06-30",
                               "people": {"delivery_manager": "demo.dm", "project_owner": "demo.pm", "technical_lead": "demo.dev"}})

    dm("PUT", f"{B}/config/module.estimation.enabled", {"value": True})
    dm("PUT", f"{B}/config/module.spreadsheets.enabled", {"value": True})
    dm("PUT", f"{B}/config/module.forecasting.enabled", {"value": True})
    for m in PHASE_MODULES:
        dm("PUT", f"{B}/config/module.{m}.enabled", {"value": True})
    period = lambda **b: pm("POST", f"{B}/periods", b)["id"]  # noqa: E731
    # time: quarters, sprints of four weeks in each, a release in Q4
    q4 = period(kind="quarter", name="Q4 2026", starts_on="2026-10-01", ends_on="2026-12-31", goal="Citizens can sign in, upload documents and pay")
    q1 = period(kind="quarter", name="Q1 2027", starts_on="2027-01-01", ends_on="2027-03-31", goal="Notifications and grievances")
    rel = period(kind="release", name="Release 1.0", parent_id=q4, starts_on="2026-10-01", ends_on="2026-12-31")
    s1 = period(kind="sprint", name="Sprint 1", parent_id=q4, starts_on="2026-10-05", ends_on="2026-10-30", capacity_hours=120, goal="Sign-in")
    s2 = period(kind="sprint", name="Sprint 2", parent_id=q4, starts_on="2026-11-02", ends_on="2026-11-27", capacity_hours=120, goal="Profile and uploads")
    s3 = period(kind="sprint", name="Sprint 3", parent_id=q4, starts_on="2026-11-30", ends_on="2026-12-24", capacity_hours=120, goal="Viewer and payments")
    s4 = period(kind="sprint", name="Sprint 4", parent_id=q1, starts_on="2027-01-04", ends_on="2027-01-29", capacity_hours=120)
    period(kind="sprint", name="Sprint 5", parent_id=q1, starts_on="2027-02-01", ends_on="2027-02-26", capacity_hours=120)
    period(kind="sprint", name="Sprint 6", parent_id=q1, starts_on="2027-03-01", ends_on="2027-03-26", capacity_hours=120)

    def add(who, title, kind, parent=None, **more) -> str:
        return who("POST", f"{B}/items", {"title": title, "kind": kind, "parent_id": parent, **more})["id"]

    # quarter planning: epics with a T-shirt size, in a quarter and a release (never in one sprint)
    e1 = add(pm, "Citizen sign-in and profile", "epic", tshirt_size="XL", quarter_id=q4, release_id=rel, status="in_progress")
    e2 = add(pm, "Document upload", "epic", tshirt_size="XL", quarter_id=q4, release_id=rel, status="in_progress")
    e3 = add(pm, "Online payments", "epic", tshirt_size="XXL", quarter_id=q4, release_id=rel, status="in_progress")
    e4 = add(pm, "Accessibility and audit", "epic", tshirt_size="L", quarter_id=q4, release_id=rel, status="in_progress")
    e5 = add(pm, "Notifications", "epic", tshirt_size="L", quarter_id=q1)
    add(pm, "Grievance tracking", "epic", quarter_id=q1)                       # not sized yet: quarter planning will say so

    # refinement: stories with points and a size; sprint planning puts them in sprints, with tasks in hours
    st = {}
    stories = [  # key, epic, title, size, points, sprint, status, assignee
        ("otp", e1, "Sign in with OTP", "M", 5, s1, "done", "demo.dev"),
        ("profile", e1, "Citizen profile page", "S", 3, s1, "done", "demo.dev"),
        ("reset", e1, "Reset a forgotten password", "M", 5, s1, "done", "demo.dev"),
        ("session", e1, "Keep the session alive", "S", 2, s2, "done", "demo.dev"),
        ("photo", e1, "Profile photo", "S", 2, s2, "done", "demo.dev"),
        ("upload", e2, "Upload documents", "L", 8, s2, "done", "demo.dev"),
        ("scan", e2, "Virus scan of uploads", "M", 5, s2, "done", "demo.dev"),
        ("a11y", e4, "Accessibility fixes on sign-in", "M", 5, s2, "done", "demo.dev"),
        ("viewer", e2, "Document viewer", "M", 5, s3, "in_progress", "demo.dev"),
        ("gateway", e3, "Payment gateway integration", "L", 8, s3, "in_progress", "demo.dev"),
        ("receipts", e3, "Payment receipts", "M", 5, s3, "todo", "demo.dev"),
        ("auditlog", e4, "Audit log export", "M", 5, s3, "todo", ""),
        ("limits", e2, "Upload size limits", "S", 2, None, "todo", ""),
        ("refunds", e3, "Refunds", "L", 8, None, "todo", ""),
        ("recon", e3, "Reconciliation report", "M", 5, None, "todo", ""),
        ("mail", e5, "Notification e-mails", "M", 5, s4, "todo", ""),
        ("sms", e5, "SMS alerts", "S", 3, None, "todo", ""),
    ]
    for key, epic, title, size, points, sprint, status, who in stories:
        st[key] = add(dev, title, "story", epic, tshirt_size=size, story_points=points, period_id=sprint, status=status, assignee=who)
    st["search"] = add(dev, "Search services", "story", period_id=s3)            # no epic and no estimate: both are flagged
    add(dev, "Search services", "story", tshirt_size="M")                         # a likely duplicate, for data health
    st["timeout"] = add(dev, "Session times out during upload", "bug", e2, tshirt_size="S", estimate_hours=4, assignee="demo.dev")
    tasks = [  # story, title, hours, status, assignee
        ("otp", "OTP service", 8, "done", "demo.dev"), ("otp", "Sign-in screen", 6, "done", "demo.dev"), ("otp", "Sign-in test cases", 4, "done", "demo.qa"),
        ("viewer", "Viewer component", 8, "done", "demo.dev"), ("viewer", "Page thumbnails API", 6, "in_progress", "demo.dev"),
        ("viewer", "Test the viewer on phones", 4, "todo", "demo.qa"),
        ("gateway", "Bank API integration", 16, "in_progress", "demo.dev"), ("gateway", "Payment error handling", 8, "todo", "demo.dev"),
        ("gateway", "Payment test cases", 8, "todo", "demo.qa"),
        ("receipts", "Receipt PDF", 8, "todo", ""), ("receipts", "Receipt e-mail", 4, "todo", ""),
    ]
    tk = {}
    for story, title, hours, status, who in tasks:
        tk[title] = add(dev, title, "task", st[story], estimate_hours=hours, status=status, assignee=who)

    # recorded effort (development and QA), so estimate against actual has something to learn from
    logs = [  # item, hours, day, category, person
        (tk["OTP service"], 11, "2026-10-08", "development", dev), (tk["Sign-in screen"], 7, "2026-10-12", "development", dev),
        (tk["Sign-in test cases"], 4, "2026-10-14", "manual_qa", qa),
        (st["profile"], 7, "2026-10-19", "development", dev), (st["profile"], 2, "2026-10-20", "manual_qa", qa),
        (st["reset"], 18, "2026-10-26", "development", dev), (st["reset"], 5, "2026-10-28", "manual_qa", qa),
        (st["session"], 6, "2026-11-05", "development", dev), (st["session"], 2, "2026-11-06", "manual_qa", qa),
        (st["photo"], 6, "2026-11-10", "development", dev), (st["photo"], 1, "2026-11-11", "manual_qa", qa),
        (st["upload"], 18, "2026-11-17", "development", dev), (st["upload"], 16, "2026-11-18", "development", dev), (st["upload"], 8, "2026-11-20", "manual_qa", qa),
        (st["scan"], 16, "2026-11-23", "development", dev), (st["scan"], 4, "2026-11-24", "manual_qa", qa),
        (st["a11y"], 17, "2026-11-25", "development", dev), (st["a11y"], 6, "2026-11-26", "manual_qa", qa),
        (tk["Viewer component"], 9, "2026-12-04", "development", dev), (tk["Page thumbnails API"], 4, "2026-12-10", "development", dev),
        (tk["Bank API integration"], 12, "2026-12-14", "development", dev),
    ]
    for i, hours, day, cat, who in logs:
        who("POST", f"{B}/items/{i}/worklogs", {"hours": hours, "on_date": day, "category": cat})
    dev("POST", f"{B}/items/{st['receipts']}/dependencies", {"to_item_id": st["gateway"], "kind": "depends_on", "note": "A receipt needs a payment"})
    dev("POST", f"{B}/items/{st['viewer']}/dependencies", {"to_item_id": st["upload"], "kind": "depends_on"})

    rev = lambda i: dev("GET", f"{B}/items/{i}")["revision"]  # noqa: E731
    propose = lambda who, body: who("POST", f"{B}/decisions", body)["id"]  # noqa: E731
    # Sprint 1 ran and was closed by a decision; Sprint 2 by the sprint review workflow
    pm("PATCH", f"{B}/periods/{s1}", {"status": "active"})
    c = propose(pm, {"action": "period.close", "title": "Close Sprint 1", "summary": "All three stories are done.", "payload": {"period_id": s1}})
    dm("POST", f"{B}/decisions/{c}/decide", {"verdict": "approve", "reason": "Reviewed in the sprint review."})
    pm("PATCH", f"{B}/periods/{s2}", {"status": "active"})
    run = pm("POST", f"{B}/workflows/runs", {"workflow": "sprint_review", "period_id": s2})
    if run.get("waiting_for"):
        dm("POST", f"{B}/decisions/{run['waiting_for']}/decide", {"verdict": "approve", "reason": "Sprint 2 reviewed with the client."})
    pm("PATCH", f"{B}/periods/{s3}", {"status": "active"})

    # Sprint 3 is running: one change approved (with its outcome), one rejected, one waiting
    a = propose(dev, {"action": "work.scope_change", "title": "Take upload size limits into Sprint 3",
                      "summary": "Large scans fill the storage; the client asked for limits now.", "payload": {"period_id": s3, "add": [st["limits"]], "revisions": {st["limits"]: rev(st["limits"])}}})
    pm("POST", f"{B}/decisions/{a}/decide", {"verdict": "approve", "reason": "Small, and it protects the storage."})
    dm("POST", f"{B}/decisions/{a}/outcome", {"rating": "as_expected", "note": "Limits are live; no storage alerts since."})
    r = propose(dev, {"action": "work.scope_change", "title": "Move the payment gateway to Sprint 4",
                      "summary": "The bank's test system is late.", "payload": {"period_id": s3, "remove": [st["gateway"]], "move_removed_to": s4, "revisions": {st["gateway"]: rev(st["gateway"])}}})
    pm("POST", f"{B}/decisions/{r}/decide", {"verdict": "reject", "reason": "The bank confirmed the test system for Monday; keep it."})
    propose(dev, {"action": "work.scope_change", "title": "Take the session timeout bug into Sprint 3, move the audit log export to Sprint 4",
                  "summary": "Citizens are logged out while uploading; the client asked for a fix in this sprint.",
                  "payload": {"period_id": s3, "add": [st["timeout"]], "remove": [st["auditlog"]], "move_removed_to": s4,
                              "revisions": {st["timeout"]: rev(st["timeout"]), st["auditlog"]: rev(st["auditlog"])}}})
    # analyses and workflows that wait for a person
    dev("POST", f"{B}/agents/data_health/runs", {"params": {"propose": True}})
    phases(B, admin, dm, pm, dev, qa, st, rel=rel, q1=q1, s2=s2, s3=s3)
    history(B, dm, pm, dev)
    pm("POST", f"{B}/workflows/runs", {"workflow": "quarter_planning", "period_id": q1})       # stops at: are the epics sized?
    dm("POST", f"{B}/workflows/runs", {"workflow": "estimation_review"})                      # proposes calibrating size M
    engineering(base)       # phase 7: engineering and operations
    print(f"Done. Open the project '{PROJECT}' and its Delivery menu.\nAccounts (password {DEMO_PASSWORD}): "
          + ", ".join(f"{u} ({', '.join(roles)})" for u, _, _, roles in PEOPLE))


PHASE_MODULES = ("ticketing", "qa", "uat", "automation_testing", "release", "sonarqube", "cicd", "meetings", "documents", "portfolio", "financial")


def phases(B, admin, dm, pm, dev, qa, st, *, rel, q1, s2, s3) -> None:
    """The data of phases 2 to 6: team, QA and release, a meeting, a report, rates, a baseline, maturity, a forecast."""
    # the team and its capacity
    for user, role, share in (("demo.dev", "developer", 1), ("demo.qa", "tester", 0.5), ("demo.pm", "project manager", 0.25)):
        pm("POST", f"{B}/people", {"person": user, "role": role, "hours_per_day": 8, "allocation": share})
    # QA for Release 1.0: test cases on stories, results, a defect, an automation report, code quality, a deployment, UAT
    cases = {k: qa("POST", f"{B}/qa/cases", {"title": t, "item_id": st[k], "priority": pr})["id"] for k, t, pr in (
        ("otp", "Sign in with a valid OTP", "high"), ("reset", "Reset password link expires after 15 minutes", "medium"),
        ("upload", "Upload a 5 MB PDF", "high"), ("gateway", "Pay with a test card", "critical"))}
    for k in ("otp", "reset", "upload"):
        qa("POST", f"{B}/qa/cases/{cases[k]}/runs", {"result": "passed", "release_id": rel, "environment": "qa"})
    qa("POST", f"{B}/qa/cases/{cases['gateway']}/runs", {"result": "failed", "release_id": rel, "environment": "qa", "raise_defect": True,
                                                         "defect_priority": "high", "note": "Timeout after 30 s on the bank's test system"})
    junit = ('<testsuite name="web"><testcase classname="signin.spec" name="shows the OTP field"/><testcase classname="signin.spec" name="locks after 5 tries"/>'
             '<testcase classname="upload.spec" name="refuses an .exe"><failure message="accepted the file"/></testcase></testsuite>')
    qa("POST", f"{B}/qa/reports", {"file_name": "playwright-results.xml", "content_base64": base64.b64encode(junit.encode()).decode(), "tool": "playwright", "release_id": rel})
    qa("POST", f"{B}/quality", {"metric": "coverage", "value": 71.5, "release_id": rel})
    qa("POST", f"{B}/quality", {"metric": "vulnerabilities", "value": 0, "release_id": rel})
    dev("POST", f"{B}/deployments", {"environment": "staging", "version": "1.0.0-rc1", "status": "succeeded", "build_ref": "pipeline #418", "release_id": rel})
    pm("POST", f"{B}/releases/{rel}/uat", {"stakeholder": "demo.pm"})
    # a meeting with action items, decisions and risks
    m = pm("POST", f"{B}/meetings", {"title": "Sprint 3 planning", "kind": "planning", "held_on": "2026-11-30", "period_id": s3,
                                     "attendees": ["demo.pm", "demo.dev", "demo.qa"],
                                     "notes": "Sprint 3 planning\nDecision: receipts are PDF only in this release\nAction: ask the bank for a longer test window @demo.pm by 2026-12-04\n"
                                              "Action: add retry to the payment call @demo.dev\nRisk: the bank's test system is down on weekends"})
    pm("POST", f"{B}/meetings/{m['id']}/propose", {"lines": None})
    # a sprint report, rates, a baseline of Q1 and a maturity assessment
    pm("POST", f"{B}/reports", {"kind": "sprint", "period_id": s2})
    admin("POST", "/api/organisation/delivery/rates", {"rate": 1500, "bill_rate": 2200, "currency": "INR", "valid_from": "2026-01-01"})
    dm("POST", f"{B}/rates", {"role": "tester", "rate": 1100, "bill_rate": 1700, "currency": "INR", "valid_from": "2026-01-01"})
    dm("PUT", f"{B}/config/finance.budget", {"value": 900000})
    b = pm("POST", f"{B}/baselines", {"period_id": q1})
    dm("POST", f"{B}/decisions/{b['id']}/decide", {"verdict": "approve", "reason": "Q1 scope agreed with the client."})
    mm = dm("GET", f"{B}/maturity")["model"]["questions"]
    dm("POST", f"{B}/maturity", {"answers": {q["id"]: (q["evidence"] or {}).get("suggested") or 2 for q in mm}, "note": "First assessment"})
    dm("POST", f"{B}/agents/delivery_forecast/runs", {"params": {"period_id": q1}})


def history(B, dm, pm, dev) -> None:
    """Estimation history: a closed pilot quarter before Q4 with re-estimates made while its sprints ran, re-estimates in the
    running quarter, and variance reasons on items that took longer than estimated."""
    period = lambda **b: pm("POST", f"{B}/periods", b)["id"]  # noqa: E731
    add = lambda title, kind, parent=None, **more: dev("POST", f"{B}/items", {"title": title, "kind": kind, "parent_id": parent, **more})["id"]  # noqa: E731
    rev = lambda i: dev("GET", f"{B}/items/{i}")["revision"]  # noqa: E731

    def change(i, why="", note="", **fields):
        body = {**fields, "revision": rev(i)}
        if why:
            body.update(estimate_reason=why, estimate_note=note)
        dev("PATCH", f"{B}/items/{i}", body)

    def close(p, name):
        c = pm("POST", f"{B}/decisions", {"action": "period.close", "title": f"Close {name}", "summary": "Everything in it is done.", "payload": {"period_id": p}})["id"]
        dm("POST", f"{B}/decisions/{c}/decide", {"verdict": "approve", "reason": "Reviewed."})

    q3 = period(kind="quarter", name="Q3 2026", starts_on="2026-07-01", ends_on="2026-09-30", goal="Pilot: service catalogue")
    pa = period(kind="sprint", name="Pilot sprint 1", parent_id=q3, starts_on="2026-07-06", ends_on="2026-07-31", capacity_hours=100, goal="Catalogue")
    pb = period(kind="sprint", name="Pilot sprint 2", parent_id=q3, starts_on="2026-08-03", ends_on="2026-08-28", capacity_hours=100, goal="Search and feedback")
    epic = add("Pilot: service catalogue", "epic", tshirt_size="L", quarter_id=q3, status="in_progress")
    pilot = [  # title, sprint, size, points, re-estimate while the sprint runs (fields, reason, note), effort (dev, qa), variance (category, hours, note)
        ("Service catalogue listing", pa, "M", 5, ({"tshirt_size": "L", "story_points": 8}, "requirement_clarified", "The client added filters by district."),
         (30, 6), None),
        ("Service detail page", pa, "S", 3, None, (9, 2), None),
        ("Department master data", pa, "S", 2, ({"estimate_hours": 4}, "overestimated", "The master list came ready from the department."), (4, 0), None),
        ("Search by department", pb, "M", 5, None, (24, 6), ("technical_complexity", 10, "Department names are spelled many ways; needed fuzzy matching.")),
        ("Citizen feedback form", pb, "S", 2, None, (6, 1), None),
        ("Pilot usage analytics", pb, "M", 5, ({"estimate_hours": 24}, "underestimated", "Three dashboards, not one."), (22, 4), None),
    ]
    ids = {}
    for title, sprint, size, points, *_ in pilot:
        ids[title] = add(title, "story", epic, tshirt_size=size, story_points=points, period_id=sprint, assignee="demo.dev")
    for sprint, start in ((pa, "2026-07"), (pb, "2026-08")):
        pm("PATCH", f"{B}/periods/{sprint}", {"status": "active"})
        for n, (title, s_, _, _, re, (d, q), var) in enumerate(pilot):
            if s_ != sprint:
                continue
            i = ids[title]
            if re:
                change(i, re[1], re[2], **re[0])
            for k, (hours, cat) in enumerate([*[(min(8, d - x), "development") for x in range(0, d, 8)], *([(q, "manual_qa")] if q else [])]):
                dev("POST", f"{B}/items/{i}/worklogs", {"hours": hours, "on_date": f"{start}-{7 + n * 3 % 12 + k:02d}", "category": cat})
            if var:
                dev("POST", f"{B}/items/{i}/variance", {"category": var[0], "hours": var[1], "note": var[2]})
            change(i, status="done")
        close(sprint, "the pilot sprint")
    change(epic, status="done")
    close(q3, "Q3 2026")

    # the running quarter: re-estimates with their reasons, and why some finished items took longer
    items = {i["title"]: i["id"] for i in dev("GET", f"{B}/items?limit=500")["items"]}
    for title, fields, why, note in (
        ("Payment gateway integration", {"tshirt_size": "XL", "story_points": 13}, "technical_discovery", "The bank's API needs a signed callback and a status poll."),
        ("Payment receipts", {"story_points": 8}, "scope_change", "Receipts must also be sent by SMS."),
        ("Audit log export", {"tshirt_size": "S", "story_points": 3}, "overestimated", "The export library does most of it."),
        ("Notification e-mails", {"tshirt_size": "L", "story_points": 8}, "", ""),           # Q1 is not committed yet: no reason needed
    ):
        if title in items:
            change(items[title], why, note, **fields)
    for title, cat, hours, note in (
        ("Reset a forgotten password", "requirement_unclear", 5, "The link expiry rule changed twice during the sprint."),
        ("Accessibility fixes on sign-in", "rework", 4, "The audit found contrast issues after the first fix."),
        ("Upload documents", "defects", 6, "Large files failed on slow networks."),
    ):
        if title in items:
            dev("POST", f"{B}/items/{items[title]}/variance", {"category": cat, "hours": hours, "note": note})


def add_history(base: str) -> None:
    """Adds the estimation history to a demo project made before it existed."""
    admin, dm, pm, dev = (As(base, p[0]) for p in PEOPLE[:4])
    ws = next((w["id"] for w in admin("GET", "/api/workspaces") if w["name"] == PROJECT), None)
    if not ws:
        sys.exit(f"'{PROJECT}' does not exist. Run without --history to make it.")
    B = f"/api/projects/{ws}/delivery"
    if any(p["name"] == "Q3 2026" for p in pm("GET", f"{B}/periods")["periods"]):
        sys.exit("The demo project has Q3 2026 already: the estimation history is there.")
    history(B, dm, pm, dev)
    print(f"Done. The project '{PROJECT}' has a closed Q3 2026, re-estimates and variance reasons now.")


def extend(base: str) -> None:
    """Adds the data of phases 2 to 6 to a demo project made before they existed, without touching what is there."""
    if settings.auth_mode != "password":
        sys.exit("Set AUTH_MODE=password in backend/.env and restart the backend first.")
    admin, dm, pm, dev, qa = (As(base, p[0]) for p in PEOPLE)
    ws = next((w["id"] for w in admin("GET", "/api/workspaces") if w["name"] == PROJECT), None)
    if not ws:
        sys.exit(f"'{PROJECT}' does not exist. Run without --extend to make it.")
    B = f"/api/projects/{ws}/delivery"
    for m in PHASE_MODULES:
        dm("PUT", f"{B}/config/module.{m}.enabled", {"value": True})
    if dm("GET", f"{B}/people")["people"]:
        sys.exit("The demo project has a team already: the data of phases 2 to 6 is there.")
    periods = {p["name"]: p["id"] for p in pm("GET", f"{B}/periods")["periods"]}
    titles = {"otp": "Sign in with OTP", "reset": "Reset a forgotten password", "upload": "Upload documents", "gateway": "Payment gateway integration"}
    items = {i["title"]: i["id"] for i in pm("GET", f"{B}/items?limit=500")["items"]}
    missing = [t for t in titles.values() if t not in items] + [n for n in ("Release 1.0", "Q1 2027", "Sprint 2", "Sprint 3") if n not in periods]
    if missing:
        sys.exit("Not found in the demo project: " + ", ".join(missing))
    phases(B, admin, dm, pm, dev, qa, {k: items[t] for k, t in titles.items()},
           rel=periods["Release 1.0"], q1=periods["Q1 2027"], s2=periods["Sprint 2"], s3=periods["Sprint 3"])
    print(f"Done. The project '{PROJECT}' has the data of phases 2 to 6 now.")


ENGINEERING_MODULES = ["cicd", "release", "qa", "automation_testing", "forecasting", "requirements", "dependencies", "workbench", "code",
                       "code_review", "test_orchestration", "security", "cicd_insights", "environments", "release_insights", "monitoring",
                       "root_cause", "tech_debt", "retrospective", "skills", "repository", "dev_assist", "test_automation", "productivity",
                       "builds", "deployments", "service_versions", "feature_flags",
                       "observability", "incidents", "production_defects"]


def engineering(base: str) -> None:
    """Phase 7: switches on the engineering and operations modules (through the API, as the delivery manager) and adds the
    demonstration records of each group (app/delivery/intel/*.demo). Each group adds nothing when its records exist already."""
    from sqlalchemy import select

    from app.delivery.intel import code, operations, pipeline, planning
    from app.models import Workspace
    if settings.auth_mode != "password":
        sys.exit("Set AUTH_MODE=password in backend/.env and restart the backend first.")
    admin, dm = As(base, PEOPLE[0][0]), As(base, PEOPLE[1][0])
    ws = next((w["id"] for w in admin("GET", "/api/workspaces") if w["name"] == PROJECT), None)
    if not ws:
        sys.exit(f"'{PROJECT}' does not exist. Run without options to make it.")
    for m in ENGINEERING_MODULES:
        dm("PUT", f"/api/projects/{ws}/delivery/config/module.{m}.enabled", {"value": True})
    with Session(make_engine(settings.database_url)) as db:
        w = db.get(Workspace, ws)
        got = {g.__name__.rsplit(".", 1)[-1]: g.demo(db, w.tenant_id, ws, "demo") for g in (planning, code, pipeline, operations)}
        import importlib       # Engineering Intelligence: each area that has demonstration records adds them (nothing twice)
        for name in ("eng_repo", "eng_tests", "devops_builds", "devops_deploy", "devops_release", "devops_env", "prod_observability", "prod_incidents", "prod_defects"):
            try:
                g = importlib.import_module(f"app.delivery.intel.{name}")
            except ModuleNotFoundError:
                continue
            if hasattr(g, "demo"):
                got[name] = g.demo(db, w.tenant_id, ws, "demo")
        db.commit()
    for k, v in got.items():
        print(f"{k}: {v}")
    print(f"Done. Open the project '{PROJECT}': Plan, Team, Engineering Intelligence, DevOps and release, Production and incidents and Reports show the new insights.")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a not in ("--extend", "--history", "--engineering")]
    (extend if "--extend" in sys.argv else add_history if "--history" in sys.argv else engineering if "--engineering" in sys.argv
     else main)(args[0] if args else "http://127.0.0.1:8000")
