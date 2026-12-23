"""Requirement Intelligence (app/requirements, PipelineRun.kind): a requirements run without code (steps 11 and 12 passed over), BRD, PRD
and FRS, the start-run endpoint, the summary, the backlog proposal through the Decision register, meetings as a source of requirements,
permissions and the assistant's routing. Mock integrations and the deterministic fake model only."""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.delivery.models import DiSourceLink, DiWorkItem
from app.main import create_app
from app.models import AuditEvent, Baseline, PipelineRun
from app.requirements import meeting_rules
from tests.flow import approve, start
from tests.test_stage1_api import BODY, wait_for

PM, DEV, READER = "pia", "dev", "ravi"
TODAY = date.today()
NOTES = """Discovery call with the client
Anya: Must: Learners can bookmark an event to watch later
Acceptance: A bookmarked event appears under My bookmarks
AC: Removing the bookmark takes it out of the list
Should: Reminders are sent one day before a bookmarked event
Requirement: Administrators can export the list of bookmarks of their organisation
The system shall load the bookmarks page within 2 seconds
As a learner, I want to share an event link so that colleagues can join
Q: Do bookmarks sync between web and mobile?
Action: Ben to send the wireframes @ben
Ravi: just chatting here"""


# ============================================================================ rules, no app

def test_meeting_rules_find_requirements_questions_priority_speaker_and_criteria():
    vtt = ("WEBVTT\n\n1\n00:00:01.000 --> 00:00:04.000\n<v Anya Rao>Must: Learners can bookmark an event</v>\n\n"
           "2\n00:00:05.000 --> 00:00:07.000\n<v Ben>AC: The bookmark shows a filled star</v>\n\n"
           "3\n00:00:08.000 --> 00:00:09.000\n<v Ben>Open question: Is there a limit on bookmarks?</v>\n")
    from app.delivery.meetings import extract, from_vtt
    found = extract(from_vtt(vtt), TODAY)
    (r,) = found["requirements"]
    assert r["speaker"] == "Anya Rao" and r["priority"] == "must" and r["statement"] == "Learners can bookmark an event" and r["line"] == 1
    assert r["acceptance_criteria"] == [{"line": 2, "text": "The bookmark shows a filled star"}]
    assert found["questions"] == [{"line": 3, "text": "Is there a limit on bookmarks?", "speaker": "Ben"}]
    ex = meeting_rules.extract(NOTES)
    by = {x["line"]: x for x in ex["requirements"]}
    assert set(by) == {2, 5, 6, 7, 8}
    assert by[2]["priority"] == "must" and by[2]["speaker"] == "Anya" and len(by[2]["acceptance_criteria"]) == 2
    assert by[5]["priority"] == "should" and by[6]["kind"] == "requirement" and by[6]["priority"] == ""
    assert by[7]["kind"] == "system" and by[7]["priority"] == "must" and by[7]["type"] == "non_functional"
    assert by[8]["kind"] == "user_story" and by[8]["type"] == "functional" and by[8]["so_that"] == "colleagues can join"
    assert [q["line"] for q in ex["questions"]] == [9]
    assert meeting_rules.extract("Could: Export to PDF\nWon't: Offline mode")["requirements"][0]["priority"] == "could"
    assert meeting_rules.extract("Won't: Offline mode for now")["requirements"][0]["priority"] == "wont"
    assert meeting_rules.type_of("Must stay within the budget agreed for Q3") == "constraint"
    assert meeting_rules.type_of("Increase the adoption by learners") == "business"
    assert meeting_rules.extract("Acceptance: nothing before it")["requirements"] == []      # criteria need a requirement before them


def test_document_types_and_stage_lists():
    from app.domain import catalog
    from app.domain.docspecs import FILE_NAMES, ORDER, SPECS
    from app.domain.documents import BY_CODE, REQUIREMENT_DOCS
    from app.pipeline.stages import stages_of
    assert REQUIREMENT_DOCS == ["BR", "PR", "FR"]
    for code in REQUIREMENT_DOCS:
        assert not BY_CODE[code]["needs_code"] and BY_CODE[code]["requires"] == [] and code in ORDER and FILE_NAMES[code].endswith(".md")
        assert all(set(s.get("pools", [])) <= {"REQ", "SNIP", "DOC"} for s in SPECS[code])
        assert any(not s["llm"] and s["key"] == "requirements" for s in SPECS[code])      # every one lists the requirement IDs
    assert {BY_CODE[c]["heading"] for c in REQUIREMENT_DOCS} == {"Business requirements document", "Product requirements document",
                                                                  "Functional requirements specification"}
    doc, req = catalog.Catalog(), catalog.Catalog(kind="requirements")
    assert not set(doc.codes) & set(REQUIREMENT_DOCS) and doc.standard() == list("ABCDEFGHI")
    assert req.codes == ["A", "B", "BR", "PR", "FR"] and req.standard() == ["BR", "PR", "FR"] and not req.needs_code(req.codes)
    assert [s["no"] for s in stages_of("documentation")] == list(range(1, 20))
    rs = stages_of("requirements")
    assert [s["no"] for s in rs] == [*range(1, 11), *range(13, 20)]
    assert next(s for s in rs if s["no"] == 13)["depends_on"] == [10] and next(s for s in rs if s["no"] == 15)["reject_to"] == 13
    # shown as the stages a product team works in: no gap in the numbers, sub-steps under their stage
    assert [s["shown_no"] for s in rs] == ["1", "2a", "2b", "2c", "3", "4", "5", "6", "7", "8", "9a", "9b", "10", "11a", "11b", "11c", "11d"]
    assert {s["part"] for s in rs} == {"", "Choose the scope", "Write and check", "Hand over"} and rs[0]["stage_count"] == 11
    assert next(s for s in rs if s["no"] == 13)["title"] == "Write the BRD, PRD and FRS"
    assert [s["shown_no"] for s in stages_of("documentation")] == [str(n) for n in range(1, 20)]


# ============================================================================ through the API

@pytest.fixture
def app_(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        ws = client.post("/api/workspaces", json=BODY).json()
        for user, roles in ((PM, ["project_manager"]), (DEV, ["team_member"]), (READER, ["read_only"])):
            assert client.put(f"/api/workspaces/{ws['id']}/members", json={"user": user, "display_name": user, "roles": roles}).status_code == 200
        yield type("A", (), dict(c=c, client=client, ws=ws["id"], doc_run=ws["latest_run_id"],
                                 base=f"/api/projects/{ws['id']}/delivery", req=f"/api/projects/{ws['id']}/requirements"))


def _delivery_on(a, *mods):
    for m in ("delivery", *mods):
        r = a.client.put(f"{a.base}/config/module.{m}.enabled", json={"value": True})
        assert r.status_code == 200, r.text


def _requirements_run(a, text="Event Hub", meeting_id=None, decide_gate_b=True) -> str:
    """A requirements run to Gate B approved (or waiting at it)."""
    cl = a.client
    assert start(cl, a.doc_run, 1)["status"] == "completed"
    r = cl.post(f"/api/workspaces/{a.ws}/runs", json={"kind": "requirements"})
    assert r.status_code == 201, r.text
    out = r.json()
    run_id = out["run_id"]
    assert out["id"] == run_id and out["kind"] == "requirements" and out["stage_no"] == 2 and not out["reused"]
    again = cl.post(f"/api/workspaces/{a.ws}/runs", json={"kind": "requirements"}).json()     # still empty: the same one
    assert again["run_id"] == run_id and again["reused"]
    run = cl.get(f"/api/runs/{run_id}").json()
    assert run["kind"] == "requirements" and run["stages"][0]["status"] == "completed"
    cl.post(f"/api/runs/{run_id}/imports", json={"name": "req", "text": text})
    assert wait_for(cl, run_id, 2)["status"] == "completed"
    for n in (3, 4):
        assert start(cl, run_id, n)["status"] == "awaiting_review"
        assert cl.post(f"/api/runs/{run_id}/stages/{n}/confirm").status_code == 200
    assert start(cl, run_id, 5)["status"] == "awaiting_review"
    for f in cl.get(f"/api/runs/{run_id}/features").json()["features"]:
        assert f["documents"] == ["BR", "PR", "FR"], f["documents"]
        rec = {r["code"]: r["recommended"] for r in f["recommendations"]}
        assert rec == {"A": False, "B": False, "BR": True, "PR": True, "FR": True}
    bad = cl.put(f"/api/runs/{run_id}/features/documents", json={"feature_ids": [f["id"]], "mode": "custom", "documents": ["F"]})
    assert bad.status_code == 422          # no HLD in a requirements run
    assert cl.post(f"/api/runs/{run_id}/stages/5/confirm").status_code == 200
    cl.post(f"/api/workspaces/{a.ws}/repositories", json={"full_name": "mock-org/event-service", "kind": "backend"})   # not used
    st = start(cl, run_id, 6)
    assert st["status"] == "awaiting_review", st
    view = cl.get(f"/api/runs/{run_id}/sources").json()
    assert all(not f["repositories"] for f in view["features"])
    assert not any("repositor" in w for w in st["warnings"])
    if meeting_id:
        url = f"/api/workspaces/{a.ws}/runs/{run_id}/meeting-sources"
        got = cl.get(url).json()
        assert got["editable"] and [m["id"] for m in got["meetings"]] == [meeting_id] and not got["meetings"][0]["chosen"]
        assert got["meetings"][0]["requirements"] == 5 and got["meetings"][0]["questions"] == 1
        assert cl.put(url, json={"meeting_ids": [meeting_id]}, headers={"X-User": READER}).status_code == 403
        assert cl.put(url, json={"meeting_ids": ["nope"]}).status_code == 404
        put = cl.put(url, json={"meeting_ids": [meeting_id]})
        assert put.status_code == 200, put.text
        assert put.json()["added"] == 1 and put.json()["meetings"][0]["all_features"]
        assert cl.put(url, json={"meeting_ids": [meeting_id]}).json()["added"] == 0         # the same again changes nothing
    suggested = [s["id"] for f in view["features"] for s in f["sources"] if s["verification"] == "suggested"]
    if suggested:
        cl.patch(f"/api/runs/{run_id}/sources", json={"ids": suggested, "included": False})
    assert cl.post(f"/api/runs/{run_id}/stages/6/confirm").status_code == 200, cl.get(f"/api/runs/{run_id}/sources").json()
    if meeting_id:
        assert cl.put(f"/api/workspaces/{a.ws}/runs/{run_id}/meeting-sources", json={"meeting_ids": []}).status_code == 409   # step 6 is done
    assert start(cl, run_id, 7)["status"] == "awaiting_review"
    approve(cl, run_id, 7)
    assert start(cl, run_id, 8)["status"] == "completed"
    assert start(cl, run_id, 9)["status"] == "completed"
    assert start(cl, run_id, 10)["status"] == "awaiting_review"
    for f in cl.get(f"/api/runs/{run_id}/requirements").json()["features"]:
        for i, cf in enumerate(f["set"]["conflicts"] if f["set"] else []):
            cl.post(f"/api/runs/{run_id}/features/{f['feature']['id']}/conflicts/{i}", json={"resolution": "prefer", "prefer": cf["requirements"][0]})
    if decide_gate_b:
        approve(cl, run_id, 10)
    return run_id


def test_stage_list_kind_default_and_run_payloads(app_):
    a = app_
    cl = a.client
    full = cl.get("/api/stages").json()
    assert full["kind"] == "documentation" and len(full["stages"]) == 19
    req = cl.get("/api/stages", params={"kind": "requirements"}).json()
    assert [s["no"] for s in req["stages"]] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 13, 14, 15, 16, 17, 18, 19]
    assert cl.get("/api/stages", params={"kind": "nothing"}).status_code == 422
    assert cl.get(f"/api/runs/{a.doc_run}").json()["kind"] == "documentation"
    with a.c.session_factory() as db:
        assert db.get(PipelineRun, a.doc_run).kind == "documentation"        # the server default of the column
    # without a finished step 1 the new run starts at step 1
    r = cl.post(f"/api/workspaces/{a.ws}/runs", json={"kind": "requirements"}).json()
    assert r["stage_no"] == 1 and r["kind"] == "requirements"
    assert cl.post(f"/api/workspaces/{a.ws}/runs", json={"kind": "requirements"}, headers={"X-User": READER}).status_code == 403
    assert cl.post(f"/api/workspaces/{a.ws}/runs", json={"kind": "x"}).status_code == 422
    assert cl.post("/api/workspaces/nope/runs", json={"kind": "requirements"}).status_code == 404
    runs = cl.get(f"/api/library/workspaces/{a.ws}/runs").json()["runs"]
    assert {x["kind"] for x in runs} == {"documentation", "requirements"}
    assert [x["kind"] for x in cl.get(f"/api/library/workspaces/{a.ws}/runs", params={"kind": "requirements"}).json()["runs"]] == ["requirements"]
    ws = cl.get(f"/api/workspaces/{a.ws}").json()
    assert ws["latest_run_id"] == a.doc_run and ws["latest_requirements_run_id"] == r["run_id"]     # the pipeline page keeps its run
    with a.c.session_factory() as db:
        assert db.scalar(select(AuditEvent).where(AuditEvent.action == "run.started", AuditEvent.run_id == r["run_id"])) is not None


def test_requirements_run_passes_over_code_and_writes_brd_prd_frs(app_):
    a = app_
    cl = a.client
    run_id = _requirements_run(a)
    stages = cl.get(f"/api/runs/{run_id}").json()["stages"]
    for n in (11, 12):
        assert stages[n - 1]["status"] == "completed" and stages[n - 1]["output"]["skipped"]
        assert stages[n - 1]["output"]["reason"] == "requirements run: no code"
    assert stages[12]["status"] == "ready"
    assert cl.post(f"/api/runs/{run_id}/stages/11/start").status_code == 409
    with a.c.session_factory() as db:
        arch = db.scalar(select(Baseline).where(Baseline.run_id == run_id, Baseline.kind == "architecture"))
        assert arch.status == "approved" and arch.decided_by == "system"
    st = start(cl, run_id, 13)
    assert st["status"] == "completed", st
    docs = cl.get(f"/api/runs/{run_id}/documents").json()["documents"]
    assert sorted(d["code"] for d in docs) == ["BR", "FR", "PR"]
    frs = next(d for d in docs if d["code"] == "FR")
    md = cl.get(f"/api/runs/{run_id}/documents/{frs['id']}").json()["markdown"]
    reqs = cl.get(f"/api/runs/{run_id}/requirements").json()["features"][0]["requirements"]
    assert all(r["req_id"] in md for r in reqs if r["status"] != "rejected")          # the FRS traces every approved requirement
    assert start(cl, run_id, 14)["status"] == "completed"
    # sending Gate B back and approving it again passes over 11 and 12 again
    assert cl.post(f"/api/runs/{run_id}/stages/9/reopen").status_code == 200
    stages = cl.get(f"/api/runs/{run_id}").json()["stages"]
    assert stages[10]["status"] == "stale" and stages[11]["status"] == "stale"
    assert start(cl, run_id, 9)["status"] == "completed"
    assert start(cl, run_id, 10)["status"] == "awaiting_review"
    approve(cl, run_id, 10)
    stages = cl.get(f"/api/runs/{run_id}").json()["stages"]
    assert stages[10]["status"] == stages[11]["status"] == "completed" and stages[12]["status"] == "stale"
    # reopening a passed-over step opens the next step it runs
    assert cl.post(f"/api/runs/{run_id}/stages/11/reopen").json()["stage_no"] == 13
    # the documentation run of the same project is untouched: it offers no BRD, PRD or FRS
    with a.c.session_factory() as db:
        from app.domain import catalog
        assert not {"BR", "PR", "FR"} & set(catalog.for_run(db, a.doc_run).codes)
        assert {"BR", "PR", "FR"} <= set(catalog.for_run(db, run_id).codes)


def test_summary_backlog_proposal_approval_and_idempotence(app_):
    a = app_
    cl = a.client
    _delivery_on(a)
    empty = cl.get(f"{a.req}/summary").json()
    assert empty == {"runs": [], "coverage": {**empty["coverage"], "run_id": None, "requirements": 0, "with_story": 0, "without_story": []}}
    waiting = _requirements_run(a, decide_gate_b=False)
    s = cl.get(f"{a.req}/summary").json()
    assert s["runs"][0]["id"] == waiting and not s["runs"][0]["gate_b_approved"] and s["runs"][0]["current_stage"]["stage_no"] == 10
    assert cl.post(f"{a.req}/{waiting}/backlog-proposal", json={}).status_code == 409          # Gate B first
    approve(cl, waiting, 10)
    run_id = waiting
    s = cl.get(f"{a.req}/summary", headers={"X-User": DEV})      # a delivery role may read it; a docs-site reader may not
    assert cl.get(f"{a.req}/summary", headers={"X-User": READER}).status_code == 403
    assert s.status_code == 200
    s = s.json()
    r0 = s["runs"][0]
    assert r0["gate_b_approved"] and r0["requirements"]["accepted"] > 0 and r0["current_stage"]["stage_no"] == 13
    cov = s["coverage"]
    assert cov["run_id"] == run_id and cov["with_story"] == 0 and len(cov["without_story"]) == cov["requirements"]
    # a story of the team without a requirement
    assert cl.post(f"{a.base}/items", json={"title": "Hand-made story", "kind": "story"}).status_code == 201
    assert [x["title"] for x in cl.get(f"{a.req}/summary").json()["coverage"]["stories_without_requirement"]] == ["Hand-made story"]
    # proposing needs delivery_work; a reader may not, a documentation run cannot
    assert cl.post(f"{a.req}/{run_id}/backlog-proposal", json={}, headers={"X-User": READER}).status_code == 403
    assert cl.post(f"{a.req}/{a.doc_run}/backlog-proposal", json={}).status_code == 409
    assert cl.post(f"{a.req}/{run_id}/backlog-proposal", json={"include_types": ["wishes"]}).status_code == 422
    types = sorted({r["type"] for r in cl.get(f"/api/runs/{run_id}/requirements").json()["features"][0]["requirements"]})
    r = cl.post(f"{a.req}/{run_id}/backlog-proposal", json={"include_types": types, "note": "From the PRD."}, headers={"X-User": DEV})
    assert r.status_code == 201, r.text
    p = r.json()
    dec, prev = p["decision"], p["preview"]
    assert dec["action"] == "requirements.to_backlog" and dec["status"] == "proposed" and dec["permission"] == "delivery_approve"
    assert len(prev["epics"]) == 1 and prev["epics"][0]["existing_id"] is None and prev["skipped"] == []
    n = len(prev["stories"])
    assert n == cov["requirements"] and all(st["req_id"] and st["title"] for st in prev["stories"])
    with a.c.session_factory() as db:
        assert db.scalar(select(DiWorkItem).where(DiWorkItem.kind == "epic")) is None              # nothing before the approval
    # the team member cannot approve; the proposer may not approve their own
    assert cl.post(f"{a.base}/decisions/{dec['id']}/decide", json={"verdict": "approve"}, headers={"X-User": DEV}).status_code == 403
    r = cl.post(f"{a.base}/decisions/{dec['id']}/decide", json={"verdict": "approve"}, headers={"X-User": PM})
    assert r.status_code == 200 and r.json()["status"] == "executed", r.text
    res = r.json()["result"]
    assert len(res["epics_created"]) == 1 and len(res["stories_created"]) == n
    with a.c.session_factory() as db:
        epic = db.scalar(select(DiWorkItem).where(DiWorkItem.kind == "epic"))
        stories = list(db.scalars(select(DiWorkItem).where(DiWorkItem.kind == "story", DiWorkItem.parent_id == epic.id)))
        assert len(stories) == n and all(st.custom["req_id"] and st.custom["requirements_run_id"] == run_id for st in stories)
        assert all(st.requirement_type in ("business", "functional", "non_functional", "constraint") for st in stories)
        with_ac = [st for st in stories if st.custom["acceptance_criteria"]]
        assert all("Acceptance criteria:" in st.description for st in with_ac)
        links = {x.source_record_id for x in db.scalars(select(DiSourceLink).where(DiSourceLink.source_system == "requirements"))}
        assert {st.custom["req_id"] for st in stories} <= links
        acts = {e.action for e in db.scalars(select(AuditEvent).where(AuditEvent.action.like("di.requirements.%")))}
        assert acts == {"di.requirements.backlog_proposed", "di.requirements.backlog_created"}
    cov = cl.get(f"{a.req}/summary").json()["coverage"]
    assert cov["with_story"] == cov["requirements"] and cov["without_story"] == []
    assert [x["title"] for x in cov["stories_without_requirement"]] == ["Hand-made story"]
    # proposing again: everything has a story, so nothing is new
    again = cl.post(f"{a.req}/{run_id}/backlog-proposal", json={"include_types": types})
    assert again.status_code == 409 and "already" in again.json()["detail"]


def test_stale_proposal_and_delivery_switched_off(app_):
    a = app_
    cl = a.client
    run_id = _requirements_run(a)
    assert cl.post(f"{a.req}/{run_id}/backlog-proposal", json={}).status_code == 409        # Delivery is off
    _delivery_on(a)
    first = cl.post(f"{a.req}/{run_id}/backlog-proposal", json={"include_types": ["functional", "business", "non_functional", "constraint"]})
    assert first.status_code == 201, first.text
    dec = first.json()["decision"]
    # Gate B is decided again after the proposal: the decision fails as stale and creates nothing
    assert cl.post(f"/api/runs/{run_id}/stages/10/reopen").status_code == 200
    assert start(cl, run_id, 10)["status"] == "awaiting_review"
    approve(cl, run_id, 10)
    r = cl.post(f"{a.base}/decisions/{dec['id']}/decide", json={"verdict": "approve"}, headers={"X-User": PM})
    assert r.status_code == 200 and r.json()["status"] == "failed" and r.json()["result"]["stale"], r.text
    with a.c.session_factory() as db:
        assert db.scalar(select(DiWorkItem)) is None
    # an epic for the feature that exists already is reused
    feat = cl.get(f"/api/runs/{run_id}/features").json()["features"][0]
    title = feat["name"] or feat["label"]
    epic = cl.post(f"{a.base}/items", json={"title": title, "kind": "epic"}).json()
    p = cl.post(f"{a.req}/{run_id}/backlog-proposal", json={"feature_ids": [feat["id"]]}).json()
    assert p["preview"]["epics"][0]["existing_id"] == epic["id"]
    assert all(s["requirement_type"] == "functional" for s in p["preview"]["stories"])      # default: functional only
    r = cl.post(f"{a.base}/decisions/{p['decision']['id']}/decide", json={"verdict": "approve"}, headers={"X-User": PM}).json()
    assert r["status"] == "executed" and r["result"]["epics_created"] == []


def test_meeting_is_a_source_of_requirements(app_):
    a = app_
    cl = a.client
    _delivery_on(a, "meetings")
    m = cl.post(f"{a.base}/meetings", json={"title": "Bookmarks discovery", "kind": "discovery", "held_on": (TODAY - timedelta(days=1)).isoformat(),
                                            "attendees": ["Anya", "Ben"], "notes": NOTES})
    assert m.status_code == 201, m.text
    mid = m.json()["id"]
    assert len(m.json()["extracted"]["requirements"]) == 5
    listed = cl.get(f"{a.req}/meetings", headers={"X-User": DEV}).json()
    assert listed["counts"] == {"meetings": 1, "requirements": 5, "questions": 1}
    assert listed["meetings"][0]["requirement_lines"][0]["speaker"] == "Anya"
    run_id = _requirements_run(a, meeting_id=mid)
    feats = cl.get(f"/api/runs/{run_id}/requirements").json()["features"]
    reqs = feats[0]["requirements"]
    from_meeting = [r for r in reqs if "bookmark" in r["statement"].lower()]
    assert len(from_meeting) >= 3, [r["statement"] for r in reqs]
    bookmark = next(r for r in from_meeting if r["statement"] == "Learners can bookmark an event to watch later")
    assert bookmark["confidence"] == "high" and len(bookmark["acceptance_criteria"]) == 2
    with a.c.session_factory() as db:
        from app.models import SourceDocument
        doc = db.scalar(select(SourceDocument).where(SourceDocument.run_id == run_id, SourceDocument.doc_type == "meeting"))
        sec = next(s for s in doc.sections if s["id"] == bookmark["citations"][0])
        assert sec["line"] == 2 and "Bookmarks discovery" in sec["heading"] and "line 2 (Anya)" in sec["heading"]
    assert any("Do bookmarks sync" in q for q in feats[0]["set"]["open_questions"])


def test_readiness_check_traced_is_off_by_default():
    from app.delivery.intel.planning_ready import CHECKS, DEFAULT_ON
    assert "traced" in CHECKS and "traced" not in DEFAULT_ON and len(DEFAULT_ON) == len(CHECKS) - 1


def test_assistant_routes_requirement_questions():
    from app.assistant.capabilities import load
    from app.assistant.engine import plan_routes
    caps = list(load().values())
    for q in ("Which requirements have no story?", "Which stories are not traced to a requirement?", "Is the PRD approved?",
              "Show the requirement coverage"):
        assert plan_routes(caps, q)[0].cap.key == "requirements.traceability", q


def test_quick_mode_reads_meeting_lines_and_reports_contradictions():
    """Step 9 by rules: a meeting's requirement lines are requirements of high confidence citing their line, and a contradiction with a
    Confluence page is a conflict for Gate B."""
    from app.domain import requirement_rules
    meeting = {"code": "D2", "title": "Meeting Bookmarks discovery 2026-12-01", "kind": "meeting", "doc_type": "meeting",
               "sections": [{"id": f"D2#{i}", "heading": f"line {i}", "text": t, "line": i} for i, t in enumerate(
                   ["Anya: Must: The bookmarks page must load within 2 seconds", "AC: Measured on a 4G connection", "Q: Which browsers?"], 1)]}
    page = {"code": "D1", "title": "Bookmarks PRD", "kind": "confluence_page", "doc_type": "prd",
            "sections": [{"id": "D1#1", "heading": "Performance", "text": "The bookmarks page must load within 5 seconds."}]}
    found = requirement_rules.extract([page, meeting])
    reps = [g[0] for g in found["groups"]]
    mine = next(r for r in reps if r["citations"] == ["D2#1"])
    assert mine["statement"] == "The bookmarks page must load within 2 seconds" and mine["confidence"] == "high"
    assert mine["type"] == "non_functional" and mine["acceptance_criteria"][0]["citations"] == ["D2#2"]
    assert len(found["conflicts"]) == 1 and found["skipped"] == {}
    assert requirement_rules.meeting_questions(meeting) == ["Which browsers? (asked in Meeting Bookmarks discovery 2026-12-01, line 3)"]
