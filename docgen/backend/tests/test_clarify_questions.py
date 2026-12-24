"""Clarify open questions: between Consolidate the requirements (step 9) and Approve the requirements (step 10)."""
from __future__ import annotations

from sqlalchemy import select

from app.domain import docbuild
from app.models import Baseline, Requirement, RequirementSet
from tests.flow import approve, start
from tests.test_requirements_pipeline import DEV, READER, _requirements_run, app_  # noqa: F401  (fixture)

Q1, Q2 = "Do bookmarks sync between web and mobile?", "Which browsers are supported?"


def test_answers_add_requirements_survive_step_9_and_reach_the_documents(app_):  # noqa: F811
    a = app_
    cl = a.client
    run_id = _requirements_run(a, decide_gate_b=False)
    with a.c.session_factory() as db:
        rs = db.scalar(select(RequirementSet).where(RequirementSet.run_id == run_id))
        rs.open_questions = [*rs.open_questions, Q1, Q2]
        fid = rs.feature_id
        db.commit()
    url = f"/api/runs/{run_id}/clarifications"
    got = cl.get(url).json()
    assert got["why_locked"] is None and got["answered"] == 0 and got["open"] >= 2
    rows = {q["question"]: q for q in got["features"][0]["questions"]}
    assert rows[Q1]["asked"] and rows[Q1]["answer"] is None

    post = f"/api/runs/{run_id}/features/{fid}/clarifications"
    answer = {"question": Q1, "answer": "Yes, within a minute.", "answered_by": "Asha Rao (product owner)", "channel": "email",
              "answered_on": "2026-12-20", "statement": "Bookmarks are the same on web and mobile within one minute."}
    assert cl.post(post, json=answer, headers={"X-User": READER}).status_code == 403
    assert cl.post(post, json={**answer, "answered_by": ""}).status_code == 422                  # who answered is needed
    assert cl.post(post, json={**answer, "question": "Not asked?"}).status_code == 404
    assert cl.post(post, json=answer, headers={"X-User": DEV}).status_code == 403     # a delivery team member does not write requirements
    r = cl.post(post, json=answer)
    assert r.status_code == 200, r.text
    req_id = r.json()["req_id"]
    assert req_id and "-FR-" in req_id and r.json()["source"] == "answered by Asha Rao (product owner) on 2026-12-20 by email"
    assert cl.post(post, json={"question": Q2, "outcome": "not_needed", "answer": "Out of scope: web only for now."}).status_code == 200
    with a.c.session_factory() as db:
        added = db.scalar(select(Requirement).where(Requirement.run_id == run_id, Requirement.req_id == req_id))
        assert added.origin == "human" and added.status == "proposed" and added.citations == []
    got = cl.get(url).json()
    assert got["answered"] == 2
    # answering again replaces the answer and its requirement
    r2 = cl.post(post, json={**answer, "statement": "Bookmarks sync between web and mobile within one minute."}).json()
    with a.c.session_factory() as db:
        assert db.scalar(select(Requirement).where(Requirement.run_id == run_id, Requirement.req_id == r2["req_id"])).statement.startswith("Bookmarks sync")
        assert len(db.scalars(select(Requirement).where(Requirement.run_id == run_id, Requirement.origin == "human")).all()) == 1

    # the gate's snapshot: answered questions are no longer open, the answers are kept
    approve(cl, run_id, 10)
    with a.c.session_factory() as db:
        b = db.scalar(select(Baseline).where(Baseline.run_id == run_id, Baseline.kind == "requirement", Baseline.status == "approved"))
        f = b.snapshot["features"][0]
        assert Q1 not in f["open_questions"] and Q2 not in f["open_questions"]
        assert [c["outcome"] for c in f["clarifications"]] == ["answered", "not_needed"]
        assert any(x["req_id"] == r2["req_id"] for x in f["requirements"])
    text = " ".join(x["text"] for x in docbuild.c_questions(f) if "text" in x)
    assert "Answer (answered by Asha Rao (product owner) on 2026-12-20 by email)" in text and f"adds requirement {r2['req_id']}" in text
    assert "Not needed: Out of scope" in text
    # approved: answers cannot change
    assert cl.get(url).json()["why_locked"]
    assert cl.post(post, json=answer).status_code == 409

    # step 9 again keeps the answers and the requirement they added
    assert cl.post(f"/api/runs/{run_id}/stages/9/reopen").status_code == 200
    assert start(cl, run_id, 9)["status"] == "completed"
    with a.c.session_factory() as db:
        assert db.scalar(select(Requirement).where(Requirement.run_id == run_id, Requirement.origin == "human")) is not None
    st = start(cl, run_id, 10)
    assert st["status"] == "awaiting_review"
    # taking an answer back opens the question again and removes the requirement
    cid = next(q["answer"]["id"] for q in cl.get(url).json()["features"][0]["questions"] if q["question"] == Q1)
    assert cl.delete(f"{url}/{cid}").status_code == 200
    with a.c.session_factory() as db:
        assert db.scalar(select(Requirement).where(Requirement.run_id == run_id, Requirement.origin == "human")) is None


def test_a_rejected_added_requirement_is_named_as_rejected():
    f = {"open_questions": [], "rejected": ["EH-FR-009"], "clarifications": [
        {"question": "Q?", "outcome": "answered", "answer": "A.", "source": "answered by X", "req_id": "EH-FR-009"}]}
    text = " ".join(x["text"] for x in docbuild.c_questions(f) if "text" in x)
    assert "EH-FR-009, was rejected" in text


def test_the_same_limit_worded_differently_is_a_contradiction():
    from app.domain.requirement_rules import conflicts
    hour = {"statement": "The system shall add a competency to the passbook within 1 hour after a course is completed.", "citations": ["D1#2"]}
    day = {"statement": "A competency must reach the passbook within 24 hours after the course", "citations": ["D2#3"]}
    same = {"statement": "The system shall add a competency to the passbook within 60 minutes after a course is completed.", "citations": ["D3#1"]}
    other = {"statement": "Search results must load within 2 seconds.", "citations": ["D1#6"]}
    found = [(a["citations"][0], b["citations"][0]) for a, b in conflicts([hour, day, same, other])]
    assert ("D1#2", "D2#3") in found and ("D1#2", "D3#1") not in found and not any("D1#6" in p for p in found)
