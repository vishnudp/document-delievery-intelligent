"""Estimation over time: the editable sheet, history by quarter and the deviation report (app/delivery/estimation_report.py)."""
from __future__ import annotations

from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_hierarchy import get, item, patch, period
from tests.test_delivery_import import imp  # noqa: F401  (a fixture)


def log(d, i, hours, day="2026-01-07", cat="development"):
    post(d, f"/items/{i}/worklogs", {"hours": hours, "on_date": day, "category": cat}, DEV, 201)


def test_sheet_history_and_deviation(imp):  # noqa: F811
    d = imp
    assert d.client.put(f"{d.base}/config/module.estimation.enabled", json={"value": True}).status_code == 200
    q2 = period(d, kind="quarter", name="Q2", starts_on="2026-04-01", ends_on="2026-06-30")
    a = item(d, "Sign-in", "story", tshirt_size="M", story_points=5, period_id=d.s1)          # M = 16 h
    b = item(d, "Profile", "story", tshirt_size="S", period_id=d.s1)                          # S = 8 h
    c = item(d, "Later work", "story", estimate_hours=10, quarter_id=q2)
    t = item(d, "Search", "story", period_id=d.s1)                                            # no estimate
    patch(d, f"/periods/{d.s1}", {"status": "active"}, user=PM)

    sheet = get(d, "/estimation/sheet")
    rows = {r["key"]: r for r in sheet["items"]}
    assert rows[a["key"]]["committed"] and rows[a["key"]]["original_h"] == 16 and rows[a["key"]]["quarter"] == "Q1"
    assert rows[t["key"]]["estimate_h"] is None and rows[c["key"]]["committed"] is False
    assert "underestimated" in sheet["revision_reasons"] and sheet["sizes"]["M"] == 16

    # editing from the sheet goes through the item update: a committed item needs a reason, an uncommitted one does not
    r = d.client.patch(f"{d.base}/items/{a['id']}", json={"tshirt_size": "L", "revision": rows[a["key"]]["revision"]})
    assert r.status_code == 422
    patch(d, f"/items/{a['id']}", {"estimate_hours": 24, "estimate_reason": "underestimated", "estimate_note": "two providers"})
    patch(d, f"/items/{c['id']}", {"estimate_hours": 12})

    h = {q["quarter"]: q for q in get(d, "/estimation/history")["quarters"]}
    assert h["Q1"]["original_h"] == 24 and h["Q1"]["current_h"] == 32 and h["Q1"]["change"] == round(32 / 24 - 1, 3)
    assert h["Q1"]["revisions"] == 1 and h["Q1"]["committed_revisions"] == 1 and h["Q1"]["reasons"] == [{"reason": "underestimated", "count": 1}]
    ch = h["Q1"]["changes"][0]
    assert ch["from"]["hours"] == 16 and ch["to"]["hours"] == 24 and ch["change_h"] == 8 and ch["note"] == "two providers"
    assert h["Q2"]["committed_revisions"] == 0 and h["Q2"]["reasons"] == [{"reason": "refinement", "count": 1}] and h["Q2"]["increased"] == 1

    # deviation: a is done at 36 h on 24 (+50 %, outside 25 %), b is done at 8 on 8, t has no estimate and is not counted
    log(d, a["id"], 20)
    log(d, a["id"], 16, "2026-01-08", "manual_qa")
    log(d, b["id"], 8)
    log(d, c["id"], 20, "2026-04-07")                       # open and already over its 12 h
    for i in (a, b):
        patch(d, f"/items/{i['id']}", {"status": "done"})
    dev = get(d, "/estimation/deviation")
    items = {r["key"]: r for r in dev["items"]}
    assert set(items) == {a["key"], b["key"], c["key"]}
    assert items[a["key"]]["deviation"] == 0.5 and not items[a["key"]]["within"] and items[a["key"]]["original_h"] == 16 and items[a["key"]]["revisions"] == 1
    assert items[b["key"]]["within"] and items[c["key"]]["finished"] is False and items[c["key"]]["direction"] == "over"
    q1 = next(q for q in dev["quarters"] if q["quarter"] == "Q1")
    assert q1["finished"] == 2 and q1["estimate_h"] == 32 and q1["spent_h"] == 44 and q1["within_share"] == 0.5 and q1["unexplained"] == 1
    assert next(q for q in dev["quarters"] if q["quarter"] == "Q2")["open_over"] == 1
    assert {s["size"] for s in dev["sizes"]} == {"M", "S", ""}

    post(d, f"/items/{a['id']}/variance", {"category": "technical_complexity", "hours": 10}, DEV, 201)
    dev = get(d, "/estimation/deviation")
    assert next(q for q in dev["quarters"] if q["quarter"] == "Q1")["unexplained"] == 0
    csv = d.client.get(f"{d.base}/estimation/deviation.csv")
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    assert "technical_complexity (10 h)" in csv.text and a["key"] in csv.text


def test_estimation_reports_need_the_module(imp):  # noqa: F811
    d = imp
    d.client.put(f"{d.base}/config/module.estimation.enabled", json={"value": False})
    for path in ("/estimation/sheet", "/estimation/history", "/estimation/deviation"):
        assert d.client.get(f"{d.base}{path}").status_code in (403, 404, 409)
