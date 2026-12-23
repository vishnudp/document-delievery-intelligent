"""Findings of the platform QA pass: one forecast for the assistant and Overview, one data health figure, a report summary whose
meaning is checked as well as its figures, and Requirement Intelligence in the menu of each project."""
from __future__ import annotations

import asyncio
import json

from app.assistant import engine
from app.assistant.capabilities import CAPABILITIES, Ask, load
from app.delivery.agents.data_health import pct
from app.delivery.reports import meaning_problems
from app.models import Workspace
from tests.test_delivery_advanced import ANSWERS, _history, dm  # noqa: F401  (dm is a fixture)
from tests.test_delivery_foundation import DEV, PM, _fill, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_hierarchy import get, item, patch, period
from tests.test_delivery_pending import put_config


def _ask(d, key: str, text: str):
    load()
    with d.c.session_factory() as db:
        tid = db.get(Workspace, d.ws).tenant_id
        a = Ask(db=db, settings=d.c.settings, tenant_id=tid, user=PM, project_id=d.ws, may=frozenset({"see", "delivery_work"}), text=text,
                words=engine.normalise(text))
        r = CAPABILITIES[key].run(a)
        return asyncio.run(r) if asyncio.iscoroutine(r) else r


# ------------------------------------------------------------------ 1. one forecast

def test_the_assistant_gives_the_forecast_of_overview_not_an_old_or_what_if_run(di):  # noqa: F811
    d = di
    put_config(d, "module.forecasting.enabled", True)
    q = _history(d)
    item(d, "Big story", "story", estimate_hours=60, quarter_id=q)
    item(d, "Other", "story", estimate_hours=30, quarter_id=q)
    # Overview → Delivery forecast with the quarter chosen
    page = post(d, "/agents/delivery_forecast/runs", {"params": {"period_id": q, "propose": True}}, PM, 201).json()["output"]
    # a what-if is stored as the latest run; it must not become the project's forecast
    post(d, "/agents/delivery_forecast/runs", {"params": {"period_id": q, "add_hours": 500, "velocity_factor": 0.5}}, PM, 201)
    # and work added since an old run is counted
    status = _ask(d, "delivery.status", "What is the status of the project?")
    answer = _ask(d, "delivery.forecast", "When will we finish?")
    assert "Forecast: " + page["summary"] in status.text
    assert answer.text == page["summary"]
    m = {x["key"]: x["value"] for x in page["metrics"]}
    assert {r["metric"]: r["value"] for r in answer.rows}["Velocity"] == m["forecast.velocity_h"]
    assert {r["metric"]: r["value"] for r in answer.rows}["Remaining work"] == m["forecast.remaining_h"] == 90
    item(d, "Late addition", "story", estimate_hours=10, quarter_id=q)
    again = post(d, "/agents/delivery_forecast/runs", {"params": {"period_id": q}}, PM, 201).json()["output"]
    assert "Forecast: " + again["summary"] in _ask(d, "delivery.status", "Status?").text and "100 h of open work" in again["summary"]
    # forecasting off: no forecast in the status, also not an old stored one
    put_config(d, "module.forecasting.enabled", False)
    assert "Forecast:" not in _ask(d, "delivery.status", "Status?").text


# ------------------------------------------------------------------ 2. one data health figure

def test_data_health_says_the_same_percent_on_the_page_in_the_sentence_and_in_the_assistant(di):  # noqa: F811
    d = di
    # rounded half up from the stored value, as the page does with Math.round(value * 100)
    assert pct(0.975) == "98%" and pct(round(0.97496, 3)) == "98%" and pct(0.974) == "97%" and pct(0.0) == "0%" and pct(1.0) == "100%"
    assert f"{0.97496:.0%}" == "97%"            # what the sentence said before: the raw score, rounded on its own
    q = period(d, kind="quarter", name="Q2")
    for i in _fill(d, 9, quarter_id=q, assignee="dev", estimate_hours=4):
        patch(d, f"/items/{i['id']}", {"status": "done"}, user=DEV)
    _fill(d, 3, estimate_hours=2)
    out = post(d, "/agents/data_health/runs", {}, DEV, 201).json()["output"]
    score = out["metrics"][0]["value"]
    assert score is not None and out["summary"].startswith(f"Data health {pct(score)} (")
    status = _ask(d, "delivery.status", "What is the status of the project?")
    assert f"Data health {pct(score)} (as of" in status.text
    assert next(r["value"] for r in status.rows if r["what"] == "Data health") == pct(score)


# ------------------------------------------------------------------ 3. a summary in words means what the report says

def test_meaning_check_of_a_summary_in_words():
    none_done = {"items": 3, "done": 0, "estimate_h": 158, "spent_h": 28, "done_estimate_h": 0, "done_spent_h": 0}
    assert meaning_problems("Effort 28 h is less than the estimate 158 h for the work done.", none_done)
    assert meaning_problems("2 of 3 items are done.", none_done)
    assert not meaning_problems("No item is done yet, so effort cannot be compared with the estimate of finished work.", none_done)
    assert not meaning_problems("The quarter has 3 items and nothing is done. 158 h are estimated and 28 h recorded.", none_done)
    one_done = {"items": 2, "done": 1, "estimate_h": 40, "spent_h": 12, "done_estimate_h": 10, "done_spent_h": 12}
    assert not meaning_problems("The project has 2 items, of which 1 is done. The estimate is 40 h; effort is not recorded yet.", one_done)
    assert not meaning_problems("The finished work took 12 h against 10 h estimated.", one_done)
    assert meaning_problems("The work done used 28 h against an estimate of 158 h.", one_done)
    assert meaning_problems("Effort of 50 h is less than the estimate of 40 h.", one_done) == ["it says 50 h is less than 40 h"]
    assert meaning_problems("Effort of 12 h is more than the estimate of 40 h.", one_done) == ["it says 12 h is more than 40 h"]
    assert meaning_problems("Nothing to check here.", {}) == []          # a report without figures is not checked


def test_a_summary_that_compares_work_done_when_nothing_is_done_is_refused(dm):  # noqa: F811
    d = dm
    put_config(d, "module.documents.enabled", True)
    q = period(d, kind="quarter", name="Q4 2026", starts_on="2026-10-01", ends_on="2026-12-31")
    item(d, "Open story", "story", estimate_hours=158, quarter_id=q)
    rep = post(d, "/reports", {"kind": "quarter", "period_id": q}, PM, 201).json()
    assert rep["data"]["done"] == 0 and rep["data"]["done_estimate_h"] == 0
    wrong = json.dumps({"summary": "The quarter has 1 item. Effort 0 h is less than the estimate 158 h for the work done."})
    ANSWERS["report"] += [wrong, wrong]                     # wrong twice: refused, nothing changed
    bad = post(d, f"/reports/{rep['id']}/summary", {}, PM, 422).json()
    assert "no item is done" in bad["detail"] and "Nothing was changed" in bad["detail"]
    assert "Summary in words" not in get(d, f"/reports/{rep['id']}")["markdown"]
    ANSWERS["report"] += [wrong, json.dumps({"summary": "The quarter has 1 item and nothing is done yet. The estimate is 158 h and no effort is recorded."})]
    ok = post(d, f"/reports/{rep['id']}/summary", {}, PM, 200).json()      # wrong, then told why and right
    assert "nothing is done yet" in ok["summary"] and "## Summary in words" in ok["report"]["markdown"]


# ------------------------------------------------------------------ 5. Requirement Intelligence in the menu of each project

def test_requirement_intelligence_is_a_column_of_the_project_menu(di):  # noqa: F811
    d = di
    m = d.client.get("/api/organisation/menu").json()
    keys = [i["key"] for i in m["items"]]
    assert "requirements" in keys and keys.index("requirements") < keys.index("delivery")
    ri = next(i for i in m["items"] if i["key"] == "requirements")
    assert ri["title"] == "Requirement Intelligence" and "meetings" in ri["about"] and ri["inside"] is None
    assert all("requirements" not in p["off"] for p in m["projects"])                # on for every project, as before
    off = d.client.put("/api/organisation/menu", json={"project_ids": [d.ws], "item": "requirements", "on": False}).json()
    assert next(p for p in off["projects"] if p["id"] == d.ws)["off"] == ["requirements"]
    on = d.client.put("/api/organisation/menu", json={"project_ids": [d.ws], "item": "requirements", "on": True}).json()
    assert next(p for p in on["projects"] if p["id"] == d.ws)["off"] == []
