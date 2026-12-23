"""Daily test progress of a sprint: results from a sheet and Jira, figures for any day, the agent, the report and the assistant."""
from __future__ import annotations

from datetime import date

from app.delivery import test_progress as tp
from app.delivery.assistant import _asked_day
from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_hierarchy import get, item
from tests.test_delivery_phases import QA, b64, ph  # noqa: F401  (ph is a fixture)

SHEET = """Test case ID,Title,Story,Result,Executed on,Executed by,Environment,Note
TC-1,Pay with a card,{s1},Passed,2026-01-06,Asha,qa,
TC-2,Pay with a wrong card,{s1},Failed,2026-01-07,Asha,qa,Declined twice
TC-3,Refund a payment,{s2},Blocked,2026-01-07,Ravi,qa,QA environment down
TC-4,Refund half a payment,{s2},Not run,,,,
"""


def sheet(d, text, apply, user=QA, status=200):
    r = d.client.post(f"{d.base}/qa/results/sheet", json={"file_name": "daily.csv", "content_base64": b64(text), "apply": apply}, headers={"X-User": user})
    assert r.status_code == status, r.text
    return r.json()


def progress(d, day, **q):
    r = d.client.get(f"{d.base}/qa/progress", params={"period_id": d.s1, "day": day, **q})
    assert r.status_code == 200, r.text
    return r.json()


def test_the_daily_sheet_gives_the_progress_of_each_day_by_feature(ph):  # noqa: F811
    d = ph
    epic = item(d, "Payments", "epic")
    s1 = item(d, "Card payments", "story", parent=epic["id"], period_id=d.s1)
    s2 = item(d, "Refunds", "story", period_id=d.s1)
    text = SHEET.format(s1=s1["key"], s2=s2["key"])

    sheet(d, text, apply=True, user=PM, status=403)                        # recording results is QA work
    pre = sheet(d, text, apply=False)
    assert [r["status"] for r in pre["rows"]] == ["new case", "new case", "new case", "new case"] and not pre["applied"]
    assert get(d, "/qa")["cases"] == []                                  # a preview records nothing
    done = sheet(d, text, apply=True)
    assert done["applied"] and done["counts"]["new case"] == 4
    again = sheet(d, text, apply=True)                                          # the same sheet the next morning adds nothing twice
    assert again["counts"].get("unchanged") == 3 and again["counts"].get("new case") is None

    day1 = progress(d, "2026-01-06")
    t1 = day1["totals"]
    assert (t1["cases"], t1["passed"], t1["not_run"], t1["executed"], t1["execution"]) == (4, 1, 3, 1, 0.25)
    day2 = progress(d, "2026-01-07")
    t = day2["totals"]
    assert (t["passed"], t["failed"], t["blocked"], t["not_run"], t["pending"], t["execution"]) == (1, 1, 1, 1, 3, 0.5)
    assert day2["change"]["execution"] == 0.25 and day2["on_the_day"]["results"] == 2 and day2["on_the_day"]["sources"] == {"sheet": 2}
    by = {f["key"]: f for f in day2["features"]}
    assert by[epic["key"]]["cases"] == 2 and by[epic["key"]]["execution"] == 1.0           # the epic is the feature of its story
    assert by[s2["key"]]["status"] == "blocked"                                            # a story without an epic is its own feature
    assert [b["key"] for b in day2["blockers"] if b["kind"] == "blocked test"] == ["TC-3"]
    assert {p["case"]: p["state"] for p in day2["pending"]} == {"TC-3": "blocked", "TC-2": "failed", "TC-4": "not run"}
    assert day2["expected"] is not None and "S1" in day2["summary"]
    assert progress(d, "2026-01-06")["totals"]["executed"] == 1                            # an earlier day stays as it was

    # a result from before the sprint started does not count for it
    tc4 = next(c for c in get(d, "/qa")["cases"] if c["key"] == "TC-4")
    post(d, f"/qa/cases/{tc4['id']}/runs", {"result": "passed", "executed_on": "2026-01-02"}, user=QA, status=201)
    assert progress(d, "2026-01-07")["totals"]["not_run"] == 1

    days = get(d, f"/qa/progress/series?period_id={d.s1}")["days"]
    assert days[0]["day"] == "2026-01-05" and days[-1]["day"] == "2026-01-16" and days[2]["execution"] == 0.5

    run = post(d, "/agents/test_progress/runs", {"params": {"period_id": d.s1, "day": "2026-01-07"}}, user=DEV, status=201).json()
    m = {x["key"]: x["value"] for x in run["output"]["metrics"]}
    assert m["qa.execution"] == 0.5 and m["qa.pending"] == 3 and run["output"]["proposals"] == []
    md = d.client.get(f"{d.base}/qa/progress/report", params={"period_id": d.s1, "day": "2026-01-07"})
    assert md.status_code == 200 and "## Blockers" in md.text and "TC-3" in md.text
    assert d.client.get(f"{d.base}/qa/progress", params={"day": "2999-01-01"}).status_code == 422


def test_a_sheet_with_errors_says_which_rows(ph):  # noqa: F811
    d = ph
    bad = "Test case ID,Title,Story,Result,Executed on\nTC-9,Something,NOPE-1,Passed,2026-01-06\nTC-8,Other,,Maybe,2026-01-06\n"
    rows = sheet(d, bad, apply=False)["rows"]
    assert [r["status"] for r in rows] == ["error", "error"] and "NOPE-1" in rows[0]["problem"] and "Maybe" in rows[1]["problem"]
    r = d.client.post(f"{d.base}/qa/results/sheet", json={"file_name": "x.csv", "content_base64": b64("Name,Owner\na,b\n"), "apply": False}, headers={"X-User": QA})
    assert r.status_code == 422 and "Result column" in r.json()["detail"]


def test_jira_test_issues_become_rows_with_their_story_and_result():
    issues = [{"key": "T-1", "fields": {"summary": "Login works", "status": {"name": "Passed"}, "updated": "2026-01-07T10:00:00.000+0000",
                                        "issuelinks": [{"type": {"outward": "tests", "inward": "is tested by"}, "outwardIssue": {"key": "ST-1"}},
                                                       {"type": {"outward": "tests", "inward": "is tested by"}, "inwardIssue": {"key": "T-9"}}]}},
              {"key": "T-2", "fields": {"summary": "Logout", "status": {"name": "To Do"}, "parent": {"key": "ST-2"}, "updated": "2026-01-07"}}]
    rows = tp.jira_rows(issues)
    assert [(r["case"], r["story"], r["date"]) for r in rows] == [("T-1", "ST-1", "2026-01-07"), ("T-2", "ST-2", "2026-01-07")]
    m = {"passed": "passed", "to do": "not run"}
    assert [tp.result_of(r["result"], m) for r in rows] == ["passed", "not run"]
    assert tp.result_of("N/A") == "skipped" and tp.result_of("FAIL") == "failed" and tp.result_of("whatever") is None


def test_the_assistant_finds_the_day_and_the_capability():
    from app.assistant import capabilities
    caps = capabilities.load()
    assert date.today().toordinal() - _asked_day("test progress yesterday").toordinal() == 1
    assert _asked_day("show the QA report for 2026-01-07") == date(2026, 1, 7)
    for q in ("how much of this sprint's test cases are completed", "what is the test progress today", "which test cases are pending in the sprint",
              "what is blocking testing", "show the daily qa report for yesterday"):
        best = max(caps.values(), key=lambda c: c.score(q))
        assert best.key == "qa.test_progress", (q, best.key)
    assert max(caps.values(), key=lambda c: c.score("which defects are blocking release")).key == "qa.blocking_defects"


def test_the_assistant_answers_with_the_figures_of_the_day_asked(ph):  # noqa: F811
    d = ph
    s1 = item(d, "Card payments", "story", period_id=d.s1)
    sheet(d, SHEET.format(s1=s1["key"], s2=s1["key"]), apply=True)
    h = {"X-User": QA}

    def ask(text):
        cid = d.client.post("/api/assistant/conversations", json={}, headers=h).json()["id"]
        r = d.client.post(f"/api/assistant/conversations/{cid}/messages", json={"text": text, "page": {"project_id": d.ws}}, headers=h)
        assert r.status_code == 201, r.text
        return r.json()

    a = ask("How much of the sprint's test cases were completed on 2026-01-07?")
    assert a["intent"] == "qa.test_progress" and a["outcome"] == "answered", (a["intent"], a["text"])
    assert "50%" in a["text"] and "2026-01-07" in a["text"], a["text"]
    b = ask("What is blocking testing on 2026-01-07?")
    assert b["intent"] == "qa.test_progress" and "TC-3" in str(b.get("data")), b
