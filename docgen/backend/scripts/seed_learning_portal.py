"""Learning Portal: one project through the whole cycle (Requirement Intelligence, Delivery Intelligence, Documentation), for the pilot.

    cd backend && .venv/bin/python -m scripts.seed_learning_portal          (the database in .env)
    DATABASE_URL=sqlite:////path/copy.db STORAGE_DIR=/path/storage .venv/bin/python -m scripts.seed_learning_portal   (a copy first)

Runs the app in this process, through the same API the screens use, so every rule and approval applies. Jira, Confluence and GitHub
answer from the built-in mock data; no model is asked: section text is taken from the input documents by quoting them with their
citations (tests/fake_llm.py). Creates six accounts (password below) and the project; stops when the project exists.
"""
from __future__ import annotations

import io
import os
import sys
import time

from fastapi.testclient import TestClient

PROJECT = "Learning Portal"
PASSWORD = "Demo-pass-2026"
PEOPLE = [  # user, name, organisation admin, roles in the project
    ("lp.admin", "Lata (administrator)", True, ["admin"]),
    ("lp.po", "Omar (product owner)", False, ["product_reviewer", "documentation_lead"]),
    ("lp.pm", "Priya (project manager)", False, ["project_manager", "delivery_manager"]),
    ("lp.dev", "Dev (developer)", False, ["team_member"]),
    ("lp.qa", "Quinn (QA lead)", False, ["qa_lead"]),
    ("lp.viewer", "Vikram (viewer)", False, ["read_only"]),
]

# ------------------------------------------------------------------ the inputs of the requirement phase
BRD = [  # heading, lines
    ("1. Purpose", ["The Competency Passbook shows each learner the competencies earned through courses, events and assessments.",
                    "This document records the business requirements agreed with the ministry for release 1.0."]),
    ("2. Business requirements", [
        "The system shall show every learner a passbook with all competencies earned, grouped by competency area.",
        "The system shall add a competency to the passbook within 1 hour after a course is completed.",
        "The system shall let a learner download the passbook as a PDF signed by the platform.",
        "The system shall let a supervisor see the passbook of each member of the team.",
    ]),
    ("3. Non-functional requirements", [
        "The passbook page must load within 3 seconds for a learner with 200 competencies.",
        "The passbook must meet WCAG 2.1 AA accessibility.",
    ]),
    ("4. Ad-hoc requests from the client workshop (14 Nov 2026)", [
        "ADH-01: The system shall let a learner share a single competency on LinkedIn.",
        "ADH-02: The system shall send the learner an e-mail when a competency is added.",
        "ADH-03: The system shall let an administrator revoke a competency with a reason.",
    ]),
]
MEETING = """Passbook discovery with the ministry
Anita: Must: Learners can filter the passbook by competency level
AC: The filter offers the levels 1 to 5
Ravi: Must: A competency must reach the passbook within 24 hours after the course
Q: Do competencies from external providers count in the passbook?
Q: How long must a revoked competency stay visible?
Action: Omar to send the competency framework @lp.po"""


def brd_docx() -> bytes:
    import docx
    d = docx.Document()
    d.add_heading("Competency Passbook - Business Requirements v1.2", 0)
    for head, lines in BRD:
        d.add_heading(head, 1)
        for ln in lines:
            d.add_paragraph(ln)
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


# ------------------------------------------------------------------ helpers
def app_client():
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from app.config import Settings, settings as app_settings
    from app.container import build_container
    from app.main import create_app
    from tests.conftest import FakeProvider, LLMConfig
    from tests.fake_llm import respond
    over = {k.lower(): v for k, v in os.environ.items() if k in ("DATABASE_URL", "STORAGE_DIR", "PUBLIC_SITE_DIR", "CACHE_PATH")}
    s = Settings(**{**over, "use_mock_integrations": True, "auth_mode": "local", "process_workers": 1, "requirement_mode": "quick",
                    "redis_url": None, "assistant_embed_url": "http://127.0.0.1:9"})
    for k in ("storage_dir", "public_site_dir"):
        setattr(app_settings, k, getattr(s, k))
    cfg = LLMConfig.model_validate({
        "providers": {"prepared": {"type": "fake"}},
        "models": {"prepared-text": {"provider": "prepared", "model": "prepared:1", "locality": "local", "structured_output": "schema"}},
        "routes": {"default": ["prepared-text"], "probe": ["prepared-text"], "agent": ["prepared-text"], "requirements": ["prepared-text"]},
        "policy": {"allow_online": False, "block_online_for_classifications": ["restricted"], "max_retries_per_model": 1}})
    writer = FakeProvider(cfg.providers["prepared"], lambda alias, req: respond(
        req.system, req.messages[-1]["content"] if len(req.messages) == 1 else req.messages[0]["content"]))
    return s, TestClient(create_app(build_container(s, llm_config=cfg, providers={"prepared": writer})))


class Api:
    def __init__(self, cl, user):
        self.cl, self.h = cl, {"X-User": user}

    def __call__(self, method, path, body=None, ok=(200, 201, 202), **kw):
        r = self.cl.request(method, path, json=body, headers=self.h, **kw)
        if r.status_code not in ok:
            sys.exit(f"{method} {path}: {r.status_code} {r.text[:400]}")
        return r.json() if r.content else {}


def wait(api, run, n, timeout=180):
    end = time.time() + timeout
    while time.time() < end:
        st = api("GET", f"/api/runs/{run}")["stages"][n - 1]
        if st["status"] != "running":
            return st
        time.sleep(0.3)
    sys.exit(f"step {n} did not finish")


def step(api, run, n, want, **body):
    api("POST", f"/api/runs/{run}/stages/{n}/start", body)
    st = wait(api, run, n)
    if st["status"] not in want:
        sys.exit(f"step {n}: {st['status']} {st.get('error')} {st.get('warnings')}")
    return st


# ------------------------------------------------------------------ the phases
def requirement_phase(admin, po, pm, ws):
    run = admin("POST", f"/api/workspaces/{ws}/runs", {"kind": "requirements"})["run_id"]
    admin("POST", f"/api/runs/{run}/imports", {"name": "scope", "text": "Competency Passbook"})
    wait(admin, run, 2)
    for n in (3, 4):
        step(admin, run, n, ("awaiting_review",))
        admin("POST", f"/api/runs/{run}/stages/{n}/confirm")
    step(admin, run, 5, ("awaiting_review",))
    admin("POST", f"/api/runs/{run}/stages/5/confirm")
    step(admin, run, 6, ("awaiting_review",))
    view = admin("GET", f"/api/runs/{run}/sources")
    fid = view["features"][0]["feature"]["id"]
    # only the inputs of this project: the BRD with its ad-hoc requests, and the discovery meeting
    mock = [s["id"] for f in view["features"] for s in f["sources"] if not (s.get("category") == "jira_issue" and s.get("doc_type") == "epic")]
    if mock:
        admin("PATCH", f"/api/runs/{run}/sources", {"ids": mock, "included": False})
    r = admin.cl.post(f"/api/runs/{run}/features/{fid}/source-files", params={"name": "Competency Passbook - Business Requirements v1.2.docx",
                      "doc_type": "brd"}, content=brd_docx(), headers=admin.h)
    if r.status_code != 201:
        sys.exit(f"upload: {r.status_code} {r.text[:300]}")
    B = f"/api/projects/{ws}/delivery"
    m = pm("POST", f"{B}/meetings", {"title": "Passbook discovery with the ministry", "kind": "discovery", "held_on": "2026-11-14",
                                     "attendees": ["Anita", "Ravi", "lp.po"], "notes": MEETING})
    admin("PUT", f"/api/workspaces/{ws}/runs/{run}/meeting-sources", {"meeting_ids": [m["id"]]})
    admin("POST", f"/api/runs/{run}/stages/6/confirm")
    step(admin, run, 7, ("awaiting_review",))
    po("POST", f"/api/runs/{run}/gates/7/decision", {"decision": "approve", "comment": "The BRD v1.2 and the discovery meeting are the inputs."})
    step(admin, run, 8, ("completed",))
    step(admin, run, 9, ("completed",), mode="quick")
    step(admin, run, 10, ("awaiting_review",))
    feats = admin("GET", f"/api/runs/{run}/requirements")["features"]
    f = feats[0]
    reqs = f["requirements"]
    print(f"  requirements found: {len(reqs)}, conflicts: {len(f['set']['conflicts'])}, open questions: {len(f['set']['open_questions'])}")
    # after the discussion: contradictions decided, questions clarified, wording changed (all shown in yellow)
    for i, cf in enumerate(f["set"]["conflicts"]):
        po("POST", f"/api/runs/{run}/features/{fid}/conflicts/{i}", {"resolution": "prefer", "prefer": cf["requirements"][0],
                                                                    "note": "Agreed with the ministry on 20 Dec 2026."})
    qs = [q for q in f["set"]["open_questions"] if "?" in q]
    if qs:
        po("POST", f"/api/runs/{run}/features/{fid}/clarifications", {
            "question": qs[0], "answer": "Yes, when the provider is on the approved list of the ministry.", "answered_by": "Anita, ministry",
            "channel": "email", "answered_on": "2026-12-18", "req_type": "business",
            "statement": "The system shall count competencies from external providers on the approved list in the passbook."})
    pdf = next((r for r in reqs if "PDF" in r["statement"]), None)
    if pdf:
        po("PATCH", f"/api/runs/{run}/requirements", {"ids": [pdf["id"]], "note": "Changed in the review on 20 Dec 2026.",
                                                      "statement": "The system shall let a learner download the passbook as a PDF with a QR code that verifies it."})
    po("POST", f"/api/runs/{run}/gates/10/decision", {"decision": "approve", "comment": "Baseline for release 1.0.", "accept_problems": True})
    for n in (13, 14):
        step(admin, run, n, ("completed",))
    step(admin, run, 15, ("awaiting_review",))
    ids = [d["id"] for d in admin("GET", f"/api/runs/{run}/documents")["documents"]]
    po("POST", f"/api/runs/{run}/gates/15/decision", {"decision": "approve", "comment": "Signed off.", "documents": ids, "accept_problems": True})
    admin("POST", f"/api/runs/{run}/finish-without-publishing")
    wait(admin, run, 18)
    st = admin("GET", f"/api/runs/{run}")["stages"][17]
    if st["status"] != "completed":
        step(admin, run, 18, ("completed",))
    # hand over to Delivery: the backlog through a decision
    types = sorted({r["type"] for r in admin("GET", f"/api/runs/{run}/requirements")["features"][0]["requirements"]})
    p = pm("POST", f"/api/projects/{ws}/requirements/{run}/backlog-proposal", {"include_types": types, "note": "Release 1.0 backlog."})
    return run, p["decision"]["id"]


def delivery_phase(admin, pm, dev, qa, ws, handover):
    B = f"/api/projects/{ws}/delivery"
    for m in ("estimation", "spreadsheets", "ticketing", "qa", "uat", "release", "cicd", "meetings", "documents"):
        pm("PUT", f"{B}/config/module.{m}.enabled", {"value": True})
    admin("POST", f"{B}/decisions/{handover}/decide", {"verdict": "approve", "reason": "The approved requirements become the backlog."})
    items = pm("GET", f"{B}/items")
    items = items["items"] if isinstance(items, dict) else items
    stories = [i for i in items if i["kind"] == "story"]
    epic = next((i["id"] for i in items if i["kind"] == "epic"), None)
    period = lambda **b: pm("POST", f"{B}/periods", b)["id"]  # noqa: E731
    q = period(kind="quarter", name="Q4 2026", starts_on="2026-10-01", ends_on="2026-12-31", goal="Competency Passbook 1.0")
    rel = period(kind="release", name="Release 1.0", parent_id=q, starts_on="2026-10-01", ends_on="2026-12-31")
    s1 = period(kind="sprint", name="Sprint 1", parent_id=q, starts_on="2026-11-23", ends_on="2026-12-04", capacity_hours=160, goal="Passbook and sync")
    s2 = period(kind="sprint", name="Sprint 2", parent_id=q, starts_on="2026-12-07", ends_on="2026-12-18", capacity_hours=160, goal="Download, sharing, admin")
    team = ["lp.dev", "lp.qa"]
    for k, s in enumerate(stories):
        sp = s1 if k < len(stories) // 2 else s2
        pm("PATCH", f"{B}/items/{s['id']}", {"period_id": sp, "release_id": rel, "story_points": [3, 5, 2, 8, 3][k % 5],
                                              "status": "done" if sp == s1 else ["in_progress", "todo", "in_review", "done"][k % 4],
                                              "assignee": "lp.dev", "revision": s["revision"]}, ok=(200,))
    tasks = ["Passbook API", "Passbook screen", "PDF service", "QR verification", "Sync job", "E-mail template", "Admin revoke screen",
             "Department export", "Accessibility review", "Performance test"]
    for k, t in enumerate(tasks):
        dev("POST", f"{B}/items", {"title": t, "kind": "task", "parent_id": stories[k % len(stories)]["id"], "estimate_hours": [8, 6, 12, 4][k % 4],
                                   "status": ["done", "in_progress", "todo"][k % 3], "assignee": team[k % 2] if "test" in t.lower() or "review" in t.lower() else "lp.dev"})
    adhoc = ["Hotfix: passbook empty for learners with old accounts", "Ministry demo data set", "Add Hindi labels to the passbook",
             "Investigate slow export for large departments", "Security review of the share link"]
    for k, t in enumerate(adhoc):
        dev("POST", f"{B}/items", {"title": t, "kind": "task", "period_id": s2, "estimate_hours": 4 + k,
                                   "status": ["done", "in_progress", "todo", "todo", "in_review"][k], "assignee": "lp.dev",
                                   "labels": ["ad-hoc"]})
    # 40 QA bugs, linked to the stories, with their status, priority and environment
    areas = ["passbook list", "PDF download", "QR code", "sync", "e-mail", "share link", "revoke", "export", "filters", "supervisor view"]
    faults = ["shows a blank page", "takes more than 10 s", "wrong date format", "missing translation", "crashes on Safari"]
    statuses = ["todo", "in_progress", "in_review", "done", "blocked"]
    for k in range(40):
        st_ = stories[k % len(stories)]
        qa("POST", f"{B}/items", {"title": f"Bug {k + 1:02d}: {areas[k % 10]} {faults[k % 5]}", "kind": "bug", "parent_id": st_["id"],
                                  "priority": ["critical", "high", "medium", "low"][k % 4], "status": statuses[k % 5],
                                  "assignee": "lp.dev", "period_id": s1 if k < 18 else s2, "release_id": rel,
                                  "description": f"Found in {['qa', 'staging', 'uat', 'dev'][k % 4]}. Steps: open the {areas[k % 10]}; "
                                                 f"expected it to work; it {faults[k % 5]}."})
    for sid, state in ((s1, "active"), (s2, "active")):
        pm("PATCH", f"{B}/periods/{sid}", {"status": state})
    for i, s in enumerate(stories[:6]):
        c = qa("POST", f"{B}/qa/cases", {"title": f"Check: {s['title'][:80]}", "item_id": s["id"], "priority": "high"})["id"]
        qa("POST", f"{B}/qa/cases/{c}/runs", {"result": "passed" if i % 3 else "failed", "release_id": rel, "environment": "qa"})
    for env, ver, status in (("dev", "1.0.0-b12", "succeeded"), ("qa", "1.0.0-b12", "succeeded"), ("staging", "1.0.0-rc1", "failed"),
                             ("staging", "1.0.0-rc2", "succeeded")):
        dev("POST", f"{B}/deployments", {"environment": env, "version": ver, "status": status, "build_ref": f"pipeline #{ver[-2:]}",
                                         "release_id": rel})
    return rel


def engineering(ws):
    """Environments with their checks, builds, deployments to production and incidents: the records each area adds for a pilot."""
    import importlib

    from sqlalchemy.orm import Session

    from app.config import settings
    from app.db import make_engine
    from app.models import Workspace
    got = {}
    with Session(make_engine(settings.database_url)) as db:
        w = db.get(Workspace, ws)
        for name in ("planning", "code", "pipeline", "operations", "eng_repo", "eng_tests", "devops_builds", "devops_deploy", "devops_release",
                     "devops_env", "prod_observability", "prod_incidents", "prod_defects"):
            try:
                g = importlib.import_module(f"app.delivery.intel.{name}")
            except ModuleNotFoundError:
                continue
            if hasattr(g, "demo"):
                got[name] = g.demo(db, w.tenant_id, ws, "lp.admin")
        db.commit()
    return got


def documentation_phase(admin, ws, doc_run):
    """The technical documents of the passbook from the code (mock GitHub), through all 19 steps up to Finish without publishing."""
    run = doc_run
    step(admin, run, 1, ("completed",))
    admin("POST", f"/api/runs/{run}/imports", {"name": "scope", "text": "Competency Passbook"})
    wait(admin, run, 2)
    for n in (3, 4):
        step(admin, run, n, ("awaiting_review",))
        admin("POST", f"/api/runs/{run}/stages/{n}/confirm")
    step(admin, run, 5, ("awaiting_review",))
    admin("POST", f"/api/runs/{run}/stages/5/confirm")
    for name, kind in (("mock-org/igot-portal", "frontend"), ("mock-org/event-service", "backend")):
        admin("POST", f"/api/workspaces/{ws}/repositories", {"full_name": name, "kind": kind})
    step(admin, run, 6, ("awaiting_review",))
    view = admin("GET", f"/api/runs/{run}/sources")
    sug = [s["id"] for f in view["features"] for s in f["sources"] if s["verification"] == "suggested"]
    if sug:
        admin("PATCH", f"/api/runs/{run}/sources", {"ids": sug, "included": False})
    admin("POST", f"/api/runs/{run}/stages/6/confirm")
    step(admin, run, 7, ("awaiting_review",))
    admin("POST", f"/api/runs/{run}/gates/7/decision", {"decision": "approve", "comment": "ok"})
    for n in (8, 9):
        step(admin, run, n, ("completed",))
    step(admin, run, 10, ("awaiting_review",))
    admin("POST", f"/api/runs/{run}/gates/10/decision", {"decision": "approve", "comment": "ok", "accept_problems": True})
    step(admin, run, 11, ("completed",))
    step(admin, run, 12, ("awaiting_review",))
    admin("POST", f"/api/runs/{run}/gates/12/decision", {"decision": "approve", "comment": "ok"})
    for n in (13, 14):
        step(admin, run, n, ("completed",))
    step(admin, run, 15, ("awaiting_review",))
    ids = [d["id"] for d in admin("GET", f"/api/runs/{run}/documents")["documents"]]
    admin("POST", f"/api/runs/{run}/gates/15/decision", {"decision": "approve", "comment": "Signed off.", "documents": ids, "accept_problems": True})
    admin("POST", f"/api/runs/{run}/finish-without-publishing")
    return len(ids)


def main():
    s, cl = app_client()
    with cl:
        from sqlalchemy.orm import Session

        from app.api.auth import create
        from app.db import make_engine
        from app.models import Account
        with Session(make_engine(s.database_url)) as db:
            for user, name, is_admin, _ in PEOPLE:
                if db.get(Account, user) is None:
                    create(db, user, name, PASSWORD, is_admin, "learning portal pilot")
        admin = Api(cl, "lp.admin")
        if any(w["name"] == PROJECT for w in admin("GET", "/api/workspaces")):
            sys.exit(f"'{PROJECT}' exists already.")
        w = admin("POST", "/api/workspaces", {"name": PROJECT, "description": "Competency Passbook for the learning portal: requirements, delivery and documentation.",
                                              "releases": ["Q7"], "docs_site_url": "", "enabled_integrations": ["jira", "confluence", "github"],
                                              "llm_policy": {"allow_online": False, "data_classification": "internal"}})
        ws, doc_run = w["id"], w["latest_run_id"]
        for user, name, _, roles in PEOPLE:
            admin("PUT", f"/api/workspaces/{ws}/members", {"user": user, "display_name": name, "roles": roles})
        po, pm, dev, qa = (Api(cl, u) for u in ("lp.po", "lp.pm", "lp.dev", "lp.qa"))
        pm("PUT", f"/api/projects/{ws}/delivery/config/module.delivery.enabled", {"value": True})
        pm("PUT", f"/api/projects/{ws}/delivery/config/module.meetings.enabled", {"value": True})
        print("1/4 documentation run (code, 19 steps) ...")
        print(f"  {documentation_phase(admin, ws, doc_run)} technical documents signed off")
        print("2/4 requirement run ...")
        run, handover = requirement_phase(admin, po, pm, ws)
        print("3/4 delivery ...")
        delivery_phase(admin, pm, dev, qa, ws, handover)
        print("4/4 environments, builds, deployments, incidents ...")
        print(" ", engineering(ws))
        admin("PUT", f"/api/projects/{ws}/site/versions", {"mode": "approved"})     # the docs site shows the signed-off versions
        print(f"Done: project {ws}, requirement run {run}, documentation run {doc_run}")


if __name__ == "__main__":
    main()
