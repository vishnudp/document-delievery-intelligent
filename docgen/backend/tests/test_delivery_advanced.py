"""Advanced level of delivery intelligence: a local model for meetings and reports (checked), Jenkins and GitLab, leave from an HR
system, burndown and burn-up, Monte Carlo and what-if per item and person, maturity across projects, estimates from similar items,
and two-way sync after approval."""
from __future__ import annotations

import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import default_responder
from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_hierarchy import get, item, patch, period
from tests.test_delivery_import import approve
from tests.test_delivery_pending import put_config
from tests.test_stage1_api import BODY

ANSWERS: dict[str, list[str]] = {"meeting": [], "report": []}


def responder(alias, req):
    if "notes of a project meeting" in req.system and ANSWERS["meeting"]:
        return ANSWERS["meeting"].pop(0)
    if "summary of a project delivery report" in req.system and ANSWERS["report"]:
        return ANSWERS["report"].pop(0)
    return default_responder(alias, req)


@pytest.fixture
def dm(make_container):
    """Like di, with a local model whose answers the test sets."""
    c = make_container(responder=responder)
    with TestClient(create_app(c)) as client:
        ws = client.post("/api/workspaces", json={**BODY, "name": "Advanced"}).json()["id"]
        for user, roles in ((PM, ["project_manager"]), (DEV, ["team_member"])):
            assert client.put(f"/api/workspaces/{ws}/members", json={"user": user, "display_name": user, "roles": roles}).status_code == 200
        base = f"/api/projects/{ws}/delivery"
        assert client.put(f"{base}/config/module.delivery.enabled", json={"value": True}).status_code == 200
        yield type("DI", (), dict(c=c, client=client, ws=ws, base=base))
    for v in ANSWERS.values():
        v.clear()


NOTES = """Standup notes
Ravi said the login page is slow in the morning.
Anya will look into the cache before the release, by 2027-01-15.
Action: @ben write the test plan
We agreed to keep the old export for one more sprint."""


def test_meeting_suggestions_of_the_local_model_are_checked_before_anyone_sees_them(dm):
    d = dm
    put_config(d, "module.meetings.enabled", True)
    post(d, "/people", {"person": "anya", "display_name": "Anya"}, PM, 201)
    m = post(d, "/meetings", {"title": "Standup", "kind": "standup", "held_on": "2026-12-01", "attendees": ["Anya", "ben", "Ravi"], "notes": NOTES}, PM, 201).json()
    assert [a["line"] for a in m["extracted"]["actions"]] == [4]                 # the rules see only the line that starts with Action:
    ANSWERS["meeting"].append(json.dumps({
        "actions": [{"title": "Look into the cache", "owner": "Anya", "due": "2027-01-15", "quote": "Anya will look into the cache before the release"},
                    {"title": "Buy a new server", "owner": "Zed", "due": "", "quote": "we will buy a server"},            # not in the notes
                    {"title": "Write the test plan", "owner": "ben", "quote": "write the test plan"}],                    # the rules have it
        "decisions": [{"text": "Keep the old export one more sprint", "quote": "keep the old export for one more sprint"}],
        "risks": [{"text": "Slow login", "quote": "the login page is slow in the morning"}]}))
    r = post(d, f"/meetings/{m['id']}/suggest", {}, PM, 200).json()["suggested"]
    assert [(a["line"], a["assignee"], a["due_on"], a["by"]) for a in r["actions"]] == [(3, "anya", "2027-01-15", "model")]
    assert r["dropped"][0]["title"] == "Buy a new server" and r["model"] == "local-good"
    assert [x["line"] for x in r["decisions"]] == [5] and [x["line"] for x in r["risks"]] == [2]
    dec = post(d, f"/meetings/{m['id']}/propose", {"lines": [], "suggested": [3]}, PM, 201).json()
    assert "suggested by a local model" in dec["summary"]
    approve(d, dec["id"])
    made = [i for i in get(d, "/items")["items"] if i["title"] == "Look into the cache"]
    assert made and made[0]["assignee"] == "anya" and made[0]["due_on"] == "2027-01-15"
    put_config(d, "ai.enabled", False)
    r = post(d, f"/meetings/{m['id']}/suggest", {}, PM, 503).json()
    assert "switched off" in r["detail"]


def test_a_suggested_title_not_in_the_notes_and_a_garbled_owner_are_taken_from_the_line(dm):
    d = dm
    put_config(d, "module.meetings.enabled", True)
    post(d, "/people", {"person": "demo.qa"}, PM, 201)
    notes = "Review\ndemo.qa should check the refund screen on phones before the demo on 6 January."
    m = post(d, "/meetings", {"title": "Review", "kind": "review", "held_on": "2026-12-21", "attendees": ["demo.qa"], "notes": notes}, PM, 201).json()
    ANSWERS["meeting"].append(json.dumps({"actions": [{"title": "Anya to check with the client", "owner": "demo.q:qa", "due": "6 January",
                                                       "quote": "should check the refund screen on phones"}]}))
    a = post(d, f"/meetings/{m['id']}/suggest", {}, PM, 200).json()["suggested"]["actions"][0]
    assert a["title"] == "demo.qa should check the refund screen on phones before the demo on 6 January"
    assert (a["line"], a["assignee"], a["due_on"]) == (2, "demo.qa", "2027-01-06")


def test_report_summary_of_the_local_model_is_kept_only_with_figures_of_the_report(dm):
    d = dm
    put_config(d, "module.documents.enabled", True)
    x = item(d, "Done story", "story", estimate_hours=10)
    patch(d, f"/items/{x['id']}", {"status": "done"})
    item(d, "Open story", "story", estimate_hours=30)
    rep = post(d, "/reports", {"kind": "project"}, PM, 201).json()
    ANSWERS["report"] += [json.dumps({"summary": "The project has 2 items and 1 is done. The team will need 999 more hours to finish everything."}),
                          json.dumps({"summary": "The project has 2 items, of which 1 is done. The estimate is 40 h; effort is not recorded yet."})]
    bad = post(d, f"/reports/{rep['id']}/summary", {}, PM, 422).json()
    assert "999" in bad["detail"] and "Summary in words" not in get(d, f"/reports/{rep['id']}")["markdown"]
    ok = post(d, f"/reports/{rep['id']}/summary", {}, PM, 200).json()
    md = ok["report"]["markdown"]
    assert md.index("## Summary in words") < md.index("## Summary\n") and "local model local-good" in md
    assert ok["report"]["data"]["ai_summary"]["model"] == "local-good"


def test_jenkins_gitlab_and_leave_from_the_hr_system(di):  # noqa: F811
    d = di
    for m in ("release", "cicd", "forecasting"):
        put_config(d, f"module.{m}.enabled", True)
    kinds = {k["kind"] for k in get(d, "/connectors")["kinds"]}
    assert {"jenkins", "gitlab", "hr_leave"} <= kinds
    j = post(d, "/connectors", {"name": "Jenkins", "kind": "jenkins", "settings": {"job": "app/deploy"}}, PM, 201).json()
    r = post(d, f"/connectors/{j['id']}/pull", {}, PM, 201).json()
    assert sorted((x["environment"], x["status"]) for x in r["deployments"]) == [("production", "succeeded"), ("qa", "succeeded"),
                                                                                   ("staging", "failed"), ("staging", "succeeded")]
    g = post(d, "/connectors", {"name": "GitLab", "kind": "gitlab", "settings": {"project": "group/app"}}, PM, 201).json()
    r = post(d, f"/connectors/{g['id']}/pull", {}, PM, 201).json()
    assert sorted(x["environment"] for x in r["deployments"]) == ["dev", "production", "production", "uat"]
    anya = post(d, "/people", {"person": "anya", "display_name": "Anya"}, PM, 201).json()
    post(d, "/people", {"person": "ben"}, PM, 201)
    hr = post(d, "/connectors", {"name": "HR", "kind": "hr_leave", "settings": {}, "schedule_minutes": 1440}, PM, 201).json()
    r = post(d, f"/connectors/{hr['id']}/pull", {}, PM, 201).json()
    assert (r["leave"]["added"], r["leave"]["unmatched"]) == (2, ["Someone else"]) and r["mock"]
    assert post(d, f"/connectors/{hr['id']}/pull", {}, PM, 201).json()["leave"]["added"] == 0           # pulled again: nothing doubled
    listed = get(d, "/leave")["leave"]
    assert {(x["person"], x["source"]) for x in listed} == {("anya", "hr"), ("ben", "hr")}
    assert d.client.delete(f"{d.base}/leave/{listed[0]['id']}", headers={"X-User": PM}).status_code == 409    # changed in the HR system only
    # leave typed in and uploaded counts in the capacity of a sprint, holidays and weekends left out
    q = period(d, kind="quarter", name="Q1", starts_on="2027-01-01", ends_on="2027-03-31")
    s = period(d, kind="sprint", name="S1", parent_id=q, starts_on="2027-01-18", ends_on="2027-01-29")         # 10 working days
    post(d, "/holidays", {"on_date": "2027-01-21", "name": "Local day"}, PM, 201)
    post(d, "/leave", {"person_id": anya["id"], "starts_on": "2027-01-20", "ends_on": "2027-01-24", "kind": "vacation"}, PM, 201)   # Wed-Sun: 2 days
    r = post(d, "/leave/import", {"text": "person,from,to,days,kind\nben,2027-01-25,2027-01-26,1,sick\nnobody,2027-01-25,,,\n"}, PM, 200).json()
    assert r["added"] == 1 and r["errors"][0]["row"] == 2
    by = {p["person"]: p for p in get(d, f"/periods/{s}/capacity")["people"]}
    assert by["anya"]["leave_days"] == 2 and by["ben"]["leave_days"] == 1
    focus = by["anya"]["hours"] / ((10 - 1 - 2) * 8)
    assert by["ben"]["hours"] == round((10 - 1 - 1) * 8 * focus, 1)


def test_sprint_burndown_and_burn_up(di):  # noqa: F811
    d = di
    today = date.today()
    start = today - timedelta(days=today.weekday() + 7)                      # Monday of last week
    q = period(d, kind="quarter", name="Q", starts_on=(start - timedelta(days=30)).isoformat(), ends_on=(start + timedelta(days=60)).isoformat())
    s = period(d, kind="sprint", name="S", parent_id=q, starts_on=start.isoformat(), ends_on=(start + timedelta(days=18)).isoformat())
    a = item(d, "A", "story", estimate_hours=10, period_id=s)
    item(d, "B", "story", estimate_hours=20, period_id=s)
    patch(d, f"/items/{a['id']}", {"status": "done"})
    b = get(d, f"/periods/{s}/burndown")
    assert b["committed_h"] == 30 and len(b["days"]) == 15 and b["days"][0]["ideal"] == 30 and b["days"][-1]["ideal"] == 0
    past = [x for x in b["days"] if x["remaining"] is not None]
    assert past[0]["remaining"] == 30 and all(x["scope"] == 30 for x in past)
    if today.weekday() < 5:
        assert past[-1]["remaining"] == 20 and past[-1]["done"] == 10 and b["done_h"] == 10
    assert all(x["remaining"] is None for x in b["days"] if x["date"] > today.isoformat())
    nodate = period(d, kind="sprint", name="No dates", parent_id=q)
    assert d.client.get(f"{d.base}/periods/{nodate}/burndown").status_code == 422
    assert d.client.get(f"{d.base}/periods/{q}/burndown").status_code == 422


def _history(d):
    q = period(d, kind="quarter", name="Q1", starts_on="2026-01-01", ends_on="2026-06-30")
    for n, (h, s0) in enumerate(((20, "2026-01-05"), (40, "2026-01-19"), (30, "2026-02-02"))):
        sp = period(d, kind="sprint", name=f"S{n}", parent_id=q, starts_on=s0, ends_on=(date.fromisoformat(s0) + timedelta(days=11)).isoformat())
        x = item(d, f"Done {n}", "story", estimate_hours=h, period_id=sp)
        patch(d, f"/items/{x['id']}", {"status": "done"})
        approve(d, post(d, "/decisions", {"action": "period.close", "title": "Close", "payload": {"period_id": sp}}, user=PM, status=201).json()["id"])
    return q


def test_monte_carlo_range_and_what_if_per_item_and_person(di):  # noqa: F811
    d = di
    put_config(d, "module.forecasting.enabled", True)
    q = _history(d)
    big = item(d, "Big story", "story", estimate_hours=60, quarter_id=q)
    item(d, "Other", "story", estimate_hours=30, quarter_id=q)
    post(d, "/people", {"person": "anya", "hours_per_day": 8}, PM, 201)
    post(d, "/people", {"person": "ben", "hours_per_day": 8}, PM, 201)
    run = lambda **p: post(d, "/agents/delivery_forecast/runs", {"params": {"period_id": q, "propose": False, **p}}, PM, 201).json()["output"]  # noqa: E731
    m = lambda out: {x["key"]: x for x in out["metrics"]}  # noqa: E731
    base = run()
    mc = m(base)["forecast.monte_carlo"]["inputs"]
    assert mc["runs"] == 2000 and mc["p50"] <= mc["p85"] <= mc["p95"] and sum(c for _, c in mc["weeks"]) == 2000
    assert 0 <= m(base)["forecast.on_time_probability"]["value"] <= 1 and "simulated futures" in base["summary"]
    assert run()["metrics"] == base["metrics"]                                      # seeded: the same data gives the same range
    rem = m(base)["forecast.remaining_h"]["value"]
    out = run(without=["ADV-404", big["key"], f"{big['key']}"])
    assert m(out)["forecast.remaining_h"]["value"] == rem - 60 and any("ADV-404" in f["statement"] for f in out["findings"])
    slower = m(run(people=[{"person": "ben", "change_pct": -100}]))
    assert slower["forecast.velocity_h"]["value"] == pytest.approx(m(base)["forecast.velocity_h"]["value"] / 2, abs=0.1)
    faster = run(people=[{"person": "new.dev", "change_pct": 100}])
    assert m(faster)["forecast.velocity_h"]["value"] == pytest.approx(m(base)["forecast.velocity_h"]["value"] * 1.5, abs=0.1)
    assert any("joins" in a for a in faster["assumptions"])
    off = run(simulations=0)
    assert "forecast.monte_carlo" not in m(off)


def test_estimate_suggested_from_similar_finished_items(di):  # noqa: F811
    d = di
    put_config(d, "module.estimation.enabled", True)
    for title, h, spent in (("Export the learner report as PDF", 8, 12), ("Export the course report as PDF", 10, 10),
                            ("Sign-in with a one-time code", 16, 20), ("Payment gateway retry", 20, None)):
        x = item(d, title, "story", estimate_hours=h)
        if spent:
            for k in range(0, spent, 6):
                post(d, f"/items/{x['id']}/worklogs", {"hours": min(6, spent - k), "on_date": "2026-11-02", "person": "dev"}, DEV, 201)
        patch(d, f"/items/{x['id']}", {"status": "done"})
    r = post(d, "/estimation/suggest", {"title": "Export the team report as PDF", "kind": "story"}, DEV, 200).json()
    keys = [s["title"] for s in r["similar"]]
    assert keys[:2] == ["Export the course report as PDF", "Export the learner report as PDF"] or keys[:2] == ["Export the learner report as PDF", "Export the course report as PDF"]
    assert r["hours"] == 11 and r["size"] == "S" and r["confidence"] in ("low", "medium") and r["compared_with"] == 4
    assert {s["basis"] for s in r["similar"][:2]} == {"effort"}
    none = post(d, "/estimation/suggest", {"title": "Quantum teleportation of servers"}, DEV, 200).json()
    assert none["hours"] is None and none["confidence"] == "insufficient"
    # across the organisation: only projects the person may work in, so no title of another project leaks
    other = d.client.post("/api/workspaces", json={**BODY, "name": "Secret"}).json()["id"]
    o = type("DI", (), dict(client=d.client, ws=other, base=f"/api/projects/{other}/delivery"))
    put_config(o, "module.delivery.enabled", True)
    put_config(o, "module.estimation.enabled", True)
    secret = post(o, "/items", {"title": "Export the secret report as PDF", "kind": "story", "estimate_hours": 30}, "local-user", 201).json()
    patch(o, f"/items/{secret['id']}", {"status": "done"})
    ask = {"title": "Export the team report as PDF", "kind": "story", "scope": "organisation"}
    found = [s["title"] for s in post(d, "/estimation/suggest", ask, "local-user", 200).json()["similar"]]
    assert "Export the secret report as PDF" in found                          # local mode: one person, who may see everything
    from app.delivery import similar
    with d.c.session_factory() as db:
        hidden = similar.suggest(db, "default", d.ws, similar.SuggestIn(**ask), may_see=lambda pid: pid != other)
    assert "Export the secret report as PDF" not in [s["title"] for s in hidden["similar"]]


def test_maturity_evidence_and_comparison_across_projects(di):  # noqa: F811
    d = di
    model = get(d, "/maturity")["model"]
    measured = [q for q in model["questions"] if q["evidence"]]
    assert model["version"] == 2 and len(measured) == len(model["questions"]) - 1
    item(d, "Owned", "story", estimate_hours=5, assignee="dev")
    answers = {q["id"]: 3 for q in model["questions"]}
    post(d, "/maturity", {"answers": answers}, "local-user", 201)
    other = d.client.post("/api/workspaces", json={**BODY, "name": "Second"}).json()["id"]
    d.client.put(f"/api/projects/{other}/delivery/config/module.delivery.enabled", json={"value": True})
    r = d.client.get("/api/organisation/delivery/maturity").json()
    by = {p["name"]: p for p in r["projects"]}
    assert by["Delivery test"]["basis"] == "assessment" and by["Delivery test"]["overall"] == 3
    assert by["Second"]["basis"] == "measured only" and by["Second"]["assessed"] is None
    assert set(r["average"]) == set(r["dimensions"]) and by["Delivery test"]["rank"] >= 1


def test_two_way_sync_writes_back_only_what_was_approved(di):  # noqa: F811
    d = di
    put_config(d, "module.ticketing.enabled", True)
    put_config(d, "module.spreadsheets.enabled", True)
    for n in (11, 12):
        period(d, kind="sprint", name=f"Sprint {n}")
    az = post(d, "/connectors", {"name": "Boards", "kind": "azure_devops", "settings": {"project": "Learn"}}, PM, 201).json()
    run = post(d, f"/connectors/{az['id']}/pull", {}, PM, 201).json()["run"]
    dec = post(d, f"/imports/runs/{run['id']}/propose", {}, PM, 201).json()
    approve(d, dec["id"])
    items = {i["key"]: i for i in get(d, "/items")["items"]}
    story = items["AB-502"]
    assert get(d, "/sync/changes")["items"] == []                                  # nothing changed since the pull
    patch(d, f"/items/{story['id']}", {"title": "Weekly progress mail to learners", "estimate_hours": 12})
    ch = get(d, "/sync/changes")
    assert not ch["enabled"] and ch["items"][0]["changes"]["title"]["to"] == "Weekly progress mail to learners"
    post(d, "/sync/write-back", {"item_ids": [story["id"]]}, PM, 409)              # off by default: the hub only reads
    put_config(d, "sync.write_back", True)
    post(d, "/sync/write-back", {"item_ids": [story["id"]]}, DEV, 403)
    wb = post(d, "/sync/write-back", {"item_ids": [story["id"]]}, PM, 201).json()
    assert wb["status"] == "proposed" and wb["action"] == "sync.write_back"     # always a person
    from app.tools import delivery_connectors as dc
    before = len(dc.WRITES)
    assert approve(d, wb["id"])["status"] == "executed"
    sent = dc.WRITES[before:]
    assert sent == [{"system": "azure_devops", "project": "Learn", "id": 502,
                     "fields": {"System.Title": "Weekly progress mail to learners", "Microsoft.VSTS.Scheduling.OriginalEstimate": 12}}]
    assert get(d, f"/items/{story['id']}")["custom"]["write_back"]["state"] == "written"
    assert get(d, "/sync/changes")["items"] == []                                  # written: no longer offered
    # a change made after the proposal is not written
    patch(d, f"/items/{story['id']}", {"title": "Changed again"})
    wb2 = post(d, "/sync/write-back", {"item_ids": [story["id"]]}, PM, 201).json()
    patch(d, f"/items/{story['id']}", {"title": "And once more"})
    assert approve(d, wb2["id"])["status"] in ("failed", "stale")
    assert len(dc.WRITES) == before + 1
