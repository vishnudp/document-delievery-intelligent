"""Delivery Intelligence, phases 3 to 6: sizing versions, baselines, trends, capacity, scope impact, what-if, QA and releases,
meetings, reports, maturity, finance, portfolio, integrations, Jira as a source, templates and effort from a sheet."""
from __future__ import annotations

import base64
import json
from datetime import date, timedelta

import pytest

from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_hierarchy import get, item, patch, period

DM, QA = "dora", "quinn"


def put(d, path, body, user="local-user", status=200):
    r = d.client.put(f"{d.base}{path}", json=body, headers={"X-User": user})
    assert r.status_code == status, (path, r.status_code, r.text)
    return r.json()


def approve(d, dec, user="local-user", status=200):
    r = d.client.post(f"{d.base}/decisions/{dec['id']}/decide", json={"verdict": "approve"}, headers={"X-User": user})
    assert r.status_code == status, r.text
    return r.json()


def b64(x) -> str:
    return base64.b64encode(x.encode() if isinstance(x, str) else x).decode()


@pytest.fixture
def ph(di):  # noqa: F811
    d = di
    for user, roles in ((DM, ["delivery_manager"]), (QA, ["qa_lead"]), ("client.owner", ["product_reviewer"])):
        assert d.client.put(f"/api/workspaces/{d.ws}/members", json={"user": user, "display_name": user, "roles": roles}).status_code == 200
    for m in ("estimation", "forecasting", "spreadsheets", "ticketing", "qa", "uat", "automation_testing", "release", "sonarqube", "cicd", "meetings",
              "documents", "portfolio", "financial"):
        r = d.client.put(f"{d.base}/config/module.{m}.enabled", json={"value": True})
        assert r.status_code == 200, (m, r.text)
    d.q = period(d, kind="quarter", name="Q1", starts_on="2026-01-01", ends_on="2026-03-31")
    d.s1 = period(d, kind="sprint", name="S1", parent_id=d.q, starts_on="2026-01-05", ends_on="2026-01-16", capacity_hours=80)
    d.rel = period(d, kind="release", name="R1", parent_id=d.q, starts_on="2026-01-01", ends_on="2026-03-31")
    return d


def test_sizing_versions_and_restore_need_estimation_approval(ph):
    d = ph
    put(d, "/config/estimation.tshirt_hours", {"value": {"XS": 4, "S": 8, "M": 20, "L": 40, "XL": 80, "XXL": 160}})
    vs = get(d, "/sizing/versions")["versions"]
    assert [(v["version"], v["origin"], v["table"]["M"]) for v in vs] == [(2, "setting", 20), (1, "first", 16)]
    dec = post(d, "/sizing/restore", {"version": 1, "reason": "20 was too much"}, user=PM, status=201).json()
    approve(d, dec, user=PM, status=403)                       # only estimation_approve
    approve(d, dec, user=DM)
    assert get(d, "/sizing/versions")["versions"][0]["table"]["M"] == 16 and get(d, "/sizing/versions")["versions"][0]["origin"] == "restore"


def test_baseline_compare_trends_scope_impact_and_what_if(ph):
    d = ph
    a = item(d, "A", "story", estimate_hours=30, period_id=d.s1)
    b = item(d, "B", "story", estimate_hours=20, period_id=d.s1)
    dec = post(d, "/baselines", {"period_id": d.s1}, user=PM, status=201).json()
    approve(d, dec)
    base = get(d, "/baselines")["baselines"][0]
    assert base["totals"]["estimate_h"] == 50 and base["sizing_version"] == 1
    patch(d, f"/items/{a['id']}", {"status": "done"})
    patch(d, f"/items/{b['id']}", {"period_id": None})
    c = get(d, f"/baselines/{base['id']}/compare")
    assert c["say_do"] == 0.6 and [x["title"] for x in c["removed"]] == ["B"] and c["scope_change_h"] == -20
    t = get(d, "/trends")["quarters"][0]
    assert t["quarter"] == "Q1" and t["committed_from"] == "estimate now"
    # the hours a scope change adds are shown before anybody decides
    patch(d, f"/periods/{d.s1}", {"status": "active"}, user=PM)
    x = item(d, "New", "story", estimate_hours=60)
    dec = post(d, "/decisions", {"action": "work.scope_change", "title": "Take in New", "payload": {"period_id": d.s1, "add": [x["id"]]}}, user=DEV, status=201).json()
    assert dec["impact"]["added_h"] == 60 and dec["impact"]["committed_after_h"] == 90 and dec["impact"]["load_after"] == 1.12
    # what-if changes nothing and proposes nothing
    out = post(d, "/agents/delivery_forecast/runs", {"params": {"add_hours": 100, "velocity_factor": 1.5}}, user=DEV, status=201).json()["output"]
    assert out["assumptions"][0].startswith("What-if") and out["decisions"] == []


def test_people_capacity_from_days_and_leave(ph):
    d = ph
    p = post(d, "/people", {"person": "asha", "role": "developer", "hours_per_day": 8, "allocation": 0.5}, user=PM, status=201).json()
    post(d, "/people", {"person": "asha"}, user=PM, status=409)
    put(d, f"/people/{p['id']}/away", {"period_id": d.s1, "days_off": 2}, user=PM)
    item(d, "Work", "story", estimate_hours=30, period_id=d.s1, assignee="asha")
    cap = get(d, f"/periods/{d.s1}/capacity")
    row = cap["people"][0]
    assert cap["workdays"] == 10 and row["hours"] == 25.6 and row["assigned_h"] == 30 and row["load"] == 1.17   # (10-2) × 8 × 0.5 × 0.8
    put(d, f"/people/{p['id']}", {"person": "asha", "role": "lead", "hours_per_day": 8, "allocation": 1}, user=PM)
    post(d, f"/items/{item(d, 'Logged', 'story')['id']}/worklogs", {"hours": 2, "on_date": "2026-01-06", "person": "asha"}, user=DEV, status=201)
    assert d.client.delete(f"{d.base}/people/{p['id']}", headers={"X-User": PM}).status_code == 409


def test_qa_cases_results_defects_junit_uat_gates_and_release_approval(ph):
    d = ph
    s = item(d, "Login", "story", estimate_hours=8, release_id=d.rel)
    c = post(d, "/qa/cases", {"title": "Signs in", "item_id": s["id"]}, user=QA, status=201).json()
    post(d, "/qa/cases", {"title": "Not allowed"}, user=PM, status=403)       # project managers do not write tests
    r = post(d, f"/qa/cases/{c['id']}/runs", {"result": "failed", "release_id": d.rel, "raise_defect": True, "defect_priority": "critical"}, user=QA, status=201).json()
    bug = get(d, f"/items/{r['defect_id']}")
    assert bug["kind"] == "bug" and bug["parent_id"] == s["id"] and bug["release_id"] == d.rel and bug["priority"] == "critical"
    assert d.client.delete(f"{d.base}/qa/cases/{c['id']}", headers={"X-User": QA}).status_code == 409   # has results: archive
    junit = ('<testsuites><testsuite name="web"><testcase classname="login.spec" name="signs in"/>'
             '<testcase classname="login.spec" name="locks out"><failure message="timeout"/></testcase>'
             '<testcase classname="x" name="later"><skipped/></testcase></testsuite></testsuites>')
    out = post(d, "/qa/reports", {"file_name": "results.xml", "content_base64": b64(junit), "tool": "playwright", "release_id": d.rel}, user=QA, status=201).json()
    assert (out["tests"], out["new_cases"], out["passed"], out["failed"], out["skipped"]) == (3, 3, 1, 1, 1)
    bad = post(d, "/qa/reports", {"file_name": "x.xml", "content_base64": b64('<!DOCTYPE x [<!ENTITY a "b">]><x/>')}, user=QA)
    assert bad.status_code == 422
    post(d, "/quality/sonar", {"content_base64": b64(json.dumps({"component": {"measures": [{"metric": "coverage", "value": "81.5"}]},
                                                                 "projectStatus": {"status": "OK"}})), "release_id": d.rel}, user=QA, status=201)
    g = get(d, f"/releases/{d.rel}/readiness")
    assert not g["all_passed"] and {x["key"] for x in g["gates"] if not x["passed"]} >= {"scope", "tests", "defects", "uat"}
    # make every gate pass
    patch(d, f"/items/{s['id']}", {"status": "done"})
    patch(d, f"/items/{bug['id']}", {"status": "done"})
    for case in get(d, "/qa")["cases"]:
        post(d, f"/qa/cases/{case['id']}/runs", {"result": "passed", "release_id": d.rel}, user=QA, status=201)
    so = post(d, f"/releases/{d.rel}/uat", {"stakeholder": "client.owner"}, user=PM, status=201).json()
    r = d.client.put(f"{d.base}/uat/{so['id']}", json={"status": "approved"}, headers={"X-User": DEV})
    assert r.status_code == 403
    r = d.client.put(f"{d.base}/uat/{so['id']}", json={"status": "rejected"}, headers={"X-User": "client.owner"})
    assert r.status_code == 422                                                 # a rejection says why
    put(d, f"/uat/{so['id']}", {"status": "approved", "note": "fine"}, user="client.owner")
    run = post(d, "/agents/release_readiness/runs", {"params": {"period_id": d.rel}}, user=QA, status=201).json()
    assert "every quality gate passes" in run["output"]["summary"] and len(run["output"]["decisions"]) == 1
    dec = get(d, f"/decisions/{run['output']['decisions'][0]}")
    assert dec["action"] == "release.approve" and dec["status"] == "proposed"
    approve(d, dec, user=PM, status=403)                       # needs release_approve
    approve(d, dec, user=DM)
    assert next(p for p in get(d, "/periods")["periods"] if p["id"] == d.rel)["status"] == "closed"


def test_meetings_find_actions_and_turn_them_into_work_after_approval(ph):
    d = ph
    notes = ("Standup\nAction: write the OTP service @asha by 2026-01-20\nDecision: SMS gateway is Acme\n- Risk: the bank API is late\n"
             "Ravi: TODO update the test plan owner: ravi\nplain line")
    m = post(d, "/meetings", {"title": "Planning 1", "kind": "planning", "held_on": "2026-01-05", "period_id": d.s1, "notes": notes}, user=DEV, status=201).json()
    ex = m["extracted"]
    assert [(a["title"], a["assignee"], a["due_on"]) for a in ex["actions"]] == [("write the OTP service", "asha", "2026-01-20"),
                                                                              ("update the test plan", "ravi", None)]
    assert ex["decisions"][0]["text"] == "SMS gateway is Acme" and ex["risks"][0]["line"] == 4
    vtt = "WEBVTT\n\n1\n00:00:01.000 --> 00:00:04.000\n<v Meera>Action: book the UAT room @meera</v>\n"
    t = post(d, "/meetings", {"title": "Client call", "kind": "client", "held_on": "2026-01-06", "transcript_vtt": vtt}, user=DEV, status=201).json()
    assert t["source"] == "teams" and t["extracted"]["actions"][0]["assignee"] == "meera"
    dec = post(d, f"/meetings/{m['id']}/propose", {"lines": [2]}, user=DEV, status=201).json()
    assert dec["status"] == "proposed" and [i for i in get(d, "/items")["items"] if "OTP service" in i["title"]] == []
    approve(d, dec)
    it = next(i for i in get(d, "/items")["items"] if i["title"] == "write the OTP service")
    assert it["assignee"] == "asha" and it["due_on"] == "2026-01-20"
    r = post(d, "/meetings", {"title": "Future", "held_on": (date.today() + timedelta(days=3)).isoformat(), "notes": "x"}, user=DEV)
    assert r.status_code == 422
    assert d.client.delete(f"{d.base}/meetings/{t['id']}", headers={"X-User": DEV}).status_code == 200


def test_reports_are_written_from_records_and_approved(ph):
    d = ph
    s = item(d, "Story", "story", estimate_hours=10, period_id=d.s1)
    patch(d, f"/items/{s['id']}", {"status": "done"})
    r = post(d, "/reports", {"kind": "sprint", "period_id": d.s1}, user=PM, status=201).json()
    assert "# " in r["markdown"] and "| Done | 1 |" in r["markdown"] and r["status"] == "draft"
    post(d, "/reports", {"kind": "sprint", "period_id": d.q}, user=PM, status=422)
    md = d.client.get(f"{d.base}/reports/{r['id']}/markdown")
    assert md.status_code == 200 and md.text.startswith("# ")
    dec = post(d, f"/reports/{r['id']}/propose", {}, user=PM, status=201).json()
    approve(d, dec)
    assert get(d, f"/reports/{r['id']}")["status"] == "approved"
    assert d.client.post(f"{d.base}/reports/{r['id']}/rewrite", headers={"X-User": PM}).status_code == 409
    assert d.client.delete(f"{d.base}/reports/{r['id']}", headers={"X-User": PM}).status_code == 409
    q = post(d, "/reports", {"kind": "release", "period_id": d.rel}, user=PM, status=201).json()
    assert "## Quality gates" in q["markdown"]


def test_maturity_finance_portfolio_and_integrations(ph):
    d = ph
    m = get(d, "/maturity")["model"]
    ids = [q["id"] for q in m["questions"]]
    assert "est.method" in ids and next(q for q in m["questions"] if q["id"] == "est.method")["evidence"] is not None
    post(d, "/maturity", {"answers": {i: 3 for i in ids[:-1]}}, user=DM, status=422)        # every question
    a = post(d, "/maturity", {"answers": {i: 3 for i in ids} | {ids[0]: 5}}, user=DM, status=201).json()
    assert a["scores"]["planning"] == 3.67 and 3 < a["overall"] < 3.5          # planning has three questions since model version 2
    post(d, "/maturity", {"answers": {i: 3 for i in ids}}, user=DEV, status=403)
    # finance: rates by person, role and default; budget; nobody without the right sees it
    s = item(d, "Paid work", "story", estimate_hours=20)
    for who, h in (("asha", 5), ("ravi", 5), ("nobody", 2)):
        post(d, f"/items/{s['id']}/worklogs", {"hours": h, "on_date": "2026-01-06", "person": who}, user=DEV, status=201)
    post(d, "/people", {"person": "ravi", "role": "tester"}, user=PM, status=201)
    post(d, "/rates", {"person": "asha", "rate": 1000, "bill_rate": 1500, "valid_from": "2026-01-01"}, user=DM, status=201)
    post(d, "/rates", {"role": "tester", "rate": 600, "valid_from": "2026-01-01"}, user=DM, status=201)
    post(d, "/rates", {"rate": 99, "valid_from": "2027-01-01"}, user=DM, status=201)          # not yet valid
    post(d, "/rates", {"rate": 1, "valid_from": "2026-01-01"}, user=PM, status=403)
    put(d, "/config/finance.budget", {"value": 20000})
    f = d.client.get(f"{d.base}/finance", headers={"X-User": DM}).json()
    assert f["cost"] == 8000 and f["revenue"] == 7500 and f["hours_without_rate"] == {"nobody": 2} and f["health"] in ("green", "amber", "red")
    assert d.client.get(f"{d.base}/finance", headers={"X-User": PM}).status_code == 403
    port = d.client.get("/api/organisation/delivery/portfolio").json()
    assert any(p["id"] == d.ws for p in port["projects"]) and port["by_client"]
    integ = get(d, "/integrations")["integrations"]
    assert {i["key"] for i in integ} >= {"jira", "spreadsheet", "junit", "sonarqube", "teams"} and all("allowed" in i for i in integ)


def test_jira_source_previews_like_a_sheet_and_hub_owned_fields_stay(ph):
    d = ph
    s = post(d, "/imports/jira-sources", {"name": "Jira board", "jql": "project = MOCK ORDER BY key"}, user=PM, status=201).json()
    assert s["kind"] == "jira" and s["mapping"]["title"] == "Summary"
    out = post(d, f"/imports/sources/{s['id']}/pull", {}, user=PM, status=201).json()["run"]
    assert out["status"] == "previewed" and out["counts"]["new"] > 0 and out["counts"]["error"] == 0
    approve(d, post(d, f"/imports/runs/{out['id']}/propose", {}, user=PM, status=201).json())
    first = next(i for i in get(d, "/items")["items"] if i["source_system"] == f"sheet:{s['id']}")
    put(d, "/config/sync.hub_owned_fields", {"value": ["title"]})
    patch(d, f"/items/{first['id']}", {"title": "Renamed in the hub"})
    again = post(d, f"/imports/sources/{s['id']}/pull", {}, user=PM, status=201).json()["run"]
    row = next(r for r in again["rows"] if r["item_id"] == first["id"])
    assert "title" not in row["changes"] and any("owned by the hub" in w["message"] for w in row["warnings"])


def test_templates_and_effort_from_a_sheet(ph):
    d = ph
    t = d.client.get(f"{d.base}/imports/template", params={"kind": "items"})
    assert t.status_code == 200 and t.text.startswith("ID (key),Title")
    s = item(d, "Story", "story", estimate_hours=8)
    csv = f"Item key,Person,Date,Hours,Category,Note\n{s['key']},asha,2026-01-06,6,development,api\n{s['key']},asha,2026-01-07,30,development,\nNOPE-1,x,2026-01-06,1,development,\n"
    pv = post(d, "/imports/effort", {"file_name": "effort.csv", "content_base64": b64(csv)}, user=PM, status=200).json()
    assert pv["counts"] == {"new": 1, "duplicate": 0, "error": 2}
    dec = post(d, "/imports/effort/propose", {"file_name": "effort.csv", "rows": pv["apply"]}, user=PM, status=201).json()
    approve(d, dec)
    wl = get(d, f"/items/{s['id']}")["worklogs"]
    assert [(w["person"], w["hours"], w["source_system"]) for w in wl] == [("asha", 6, "sheet")]
    again = post(d, "/imports/effort", {"file_name": "effort.csv", "content_base64": b64(csv)}, user=PM, status=200).json()
    assert again["counts"]["duplicate"] == 1
