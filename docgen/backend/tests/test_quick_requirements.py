"""Step 9 in quick mode: requirements by rules, without the model."""
import asyncio
import time
from urllib.parse import quote

from fastapi.testclient import TestClient

from app.domain import requirement_rules as rules
from app.main import create_app
from app.pipeline.jobs import JobManager
from tests.flow import start, to_gate_b


def doc(code, doc_type, *sections, title="Page", kind="confluence_page"):
    return {"code": code, "title": title, "kind": kind, "doc_type": doc_type,
            "sections": [{"id": f"{code}#{i}", "heading": h, "text": t} for i, (h, t) in enumerate(sections, 1)]}


def statements(found):
    return [g[0]["statement"] for g in found["groups"]]


def test_statements_are_quotes_and_lists_belong_to_their_sentence():
    d = doc("D1", "srs", ("Scope", "Background of the hub.\nThe learner shall be able to open past events.\n"
                          "MDOs can sort events into these types: \n- \nUpcoming – not started yet.  - \nPast – already over.\nDone."))
    found = rules.extract([d])
    assert statements(found) == ["The learner shall be able to open past events.", "MDOs can sort events into these types:"]
    assert [a["statement"] for a in found["groups"][1][0]["acceptance_criteria"]] == ["Upcoming – not started yet.", "Past – already over."]
    body = " ".join(d["sections"][0]["text"].split())
    assert all(e["quote"] in body for g in found["groups"] for m in g for e in m["evidence"])


def test_story_becomes_one_requirement_with_its_criteria():
    d = doc("D2", "story", ("Summary", "KB-1 | Cancel event"),
            ("Description", "As an MDO Admin I want to cancel an event so that nobody joins it."),
            ("User Story Acceptance Criteria", "The event moves to the Cancelled tab.\nLearners get an email about it."), kind="jira_issue")
    (group,) = rules.extract([d])["groups"]
    assert group[0]["statement"].startswith("As an MDO Admin I want to cancel")
    assert len(group[0]["acceptance_criteria"]) == 2


def test_merges_the_same_rule_but_not_a_different_one():
    a = doc("D1", "brd", ("", "The learner shall be able to view past events in the calendar."))
    b = doc("D2", "frs", ("", "Learners should be able to view past events in the calendar.\nLearners should be able to view upcoming events in the calendar."))
    groups = rules.extract([a, b])["groups"]
    assert [len(g) for g in groups] == [2, 1]


def test_conflicting_values_are_reported_not_merged():
    a = doc("D1", "brd", ("", "The session must end after 5 minutes without activity."))
    b = doc("D2", "srs", ("", "The session must end after 15 minutes without activity."))
    found = rules.extract([a, b])
    assert len(found["groups"]) == 2 and len(found["conflicts"]) == 1


def test_what_is_not_read_is_counted():
    text = ("", "The learner must see the event list on the page.")
    found = rules.extract([
        doc("D1", "srs", text), doc("D2", "srs", text), doc("D3", "design", ("", "Every click must send an event to the server."), title="Telemetry Design"),
        doc("D4", "story", ("Description", "Steps to reproduce: open it. Expected: it should open."), kind="jira_issue"),
        doc("D5", "other", ("", "This value must be set before the start."), title="migrate.py")])
    assert found["read"] == 1 and sum(found["skipped"].values()) == 4 and len(found["groups"]) == 1


def test_limit_keeps_the_strongest():
    weak = doc("D1", "other", ("", "\n".join(f"The page number {i} should have a title of its own." for i in range(30))))
    strong = doc("D2", "srs", ("", "The learner must log in before joining an event."))
    found = rules.extract([weak, strong], limit=5)
    assert len(found["groups"]) == 5 and found["left_out"] == 26 and "log in" in statements(found)[0]


def test_hundreds_of_sources_take_seconds():
    docs = [doc(f"D{i}", "srs", ("", "\n".join(f"Role {i} must be able to open screen {i}-{j} of area {j % 7} within the portal." for j in range(12)))) for i in range(400)]
    t = time.monotonic()
    rules.extract(docs)
    assert time.monotonic() - t < 30


def test_step_9_quick_then_gate_b(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, _ = to_gate_b(client)
        assert client.post(f"/api/runs/{run_id}/stages/9/reopen").status_code == 200
        st = start(client, run_id, 9, inputs={"mode": "quick", "force": True})
        assert st["status"] == "completed", st
        hub = next(f for f in client.get(f"/api/runs/{run_id}/requirements").json()["features"] if "Event Hub" in f["feature"]["label"])
        assert hub["set"]["stats"]["mode"] == "quick" and hub["set"]["models"] == [] and hub["requirements"]
        for r in hub["requirements"]:
            e = r["evidence"][0]
            text = client.get(f"/api/runs/{run_id}/snippets/{quote(e['snippet'], safe='')}").json()["text"]
            assert " ".join(e["quote"].split()) in " ".join(text.split())
        assert start(client, run_id, 10)["status"] == "awaiting_review"


async def test_server_stop_does_not_wait_for_a_long_step():
    jobs = JobManager()
    jobs.submit("run:9", lambda: asyncio.sleep(3600))
    t = time.monotonic()
    await jobs.stop(grace=0.1)
    assert time.monotonic() - t < 2 and not jobs.is_running("run:9")
