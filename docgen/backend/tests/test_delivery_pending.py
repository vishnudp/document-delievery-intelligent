"""The pending phases: sizing tables per kind and per team, holiday calendars by location."""
from __future__ import annotations

from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_hierarchy import get, item, patch, period


def put_config(d, key, value, status=200):
    r = d.client.put(f"{d.base}/config/{key}", json={"value": value})
    assert r.status_code == status, r.text
    return r


def node(d, key):
    def walk(ns):
        for n in ns:
            if n["key"] == key:
                return n
            if (f := walk(n["children"])) is not None:
                return f
        return None
    p = get(d, "/plan")
    return walk([*p["epics"], *p["without_epic"]])


def test_sizing_tables_per_kind_and_team(di):  # noqa: F811
    d = di
    put_config(d, "module.estimation.enabled", True)
    put_config(d, "estimation.tshirt_hours_by_kind", {"bug": {"S": 4, "M": 10}})
    put_config(d, "estimation.tshirt_hours_by_team", {"Payments": {"M": 20}})
    put_config(d, "estimation.tshirt_hours_by_team", {"Payments": {}}, status=422)               # a table needs sizes
    put_config(d, "estimation.tshirt_hours_by_kind", {"bug": {"S": "four"}}, status=422)
    post(d, "/people", {"person": "pay.dev", "team": "Payments", "location": "Pune"}, PM, 201)
    s = item(d, "Plain story", "story", tshirt_size="M")
    b = item(d, "A bug", "bug", tshirt_size="S")
    bm = item(d, "A bigger bug", "bug", tshirt_size="L")
    t = item(d, "Payments story", "story", tshirt_size="M", assignee="pay.dev")
    assert (node(d, s["key"])["size_h"], node(d, s["key"])["size_table"]) == (16, "project")
    assert (node(d, b["key"])["size_h"], node(d, b["key"])["size_table"]) == (4, "kind bug")
    assert (node(d, bm["key"])["size_h"], node(d, bm["key"])["size_table"]) == (40, "project")       # L is not in the bug table
    assert (node(d, t["key"])["size_h"], node(d, t["key"])["size_table"]) == (20, "team Payments")
    assert get(d, f"/items/{t['id']}")["estimates"][0]["size_hours"] == 20                          # the original keeps the hours of its table


def test_holidays_by_location_lower_capacity(di):  # noqa: F811
    d = di
    q = period(d, kind="quarter", name="Q1", starts_on="2027-01-01", ends_on="2027-03-31")
    s = period(d, kind="sprint", name="S1", parent_id=q, starts_on="2027-01-18", ends_on="2027-01-29", capacity_hours=100)   # 10 working days
    post(d, "/people", {"person": "anya", "location": "Pune", "hours_per_day": 8}, PM, 201)
    post(d, "/people", {"person": "ben", "location": "Berlin", "hours_per_day": 8}, PM, 201)
    org = d.client.post("/api/organisation/delivery/holidays", json={"on_date": "2027-01-26", "name": "Republic Day", "location": "Pune"})
    assert org.status_code == 201, org.text
    assert d.client.post("/api/organisation/delivery/holidays", json={"on_date": "2027-01-26", "name": "Again", "location": "Pune"}).status_code == 409
    post(d, "/holidays", {"on_date": "2027-01-23", "name": "Saturday", "location": ""}, PM, 201)        # a Saturday: no working day lost
    r = post(d, "/holidays/import", {"text": "date,name,location\n2027-01-20,Team day,\nnot a date,x,y\n2027-01-26,Republic Day,Pune\n"}, PM, 200).json()
    assert r["added"] == 2 and r["skipped"] == 0 and len(r["errors"]) == 1       # the project calendar is another calendar than the organisation one
    cap = get(d, f"/periods/{s}/capacity")
    by = {p["person"]: p for p in cap["people"]}
    assert by["anya"]["holidays"] == 2 and by["ben"]["holidays"] == 1                 # Pune: Republic Day and the team day; Berlin: the team day
    focus = cap["focus_factor"]
    assert by["anya"]["hours"] == round(8 * 8 * focus, 1) and by["ben"]["hours"] == round(9 * 8 * focus, 1)
    listed = get(d, "/holidays?year=2027")["holidays"]
    assert {h["scope"] for h in listed} == {"project", "organisation"} and len(listed) == 4
    own = next(h for h in listed if h["name"] == "Team day")
    orgh = next(h for h in listed if h["scope"] == "organisation")
    assert d.client.delete(f"{d.base}/holidays/{orgh['id']}", headers={"X-User": PM}).status_code == 404    # removed in the organisation only
    assert d.client.delete(f"{d.base}/holidays/{own['id']}", headers={"X-User": PM}).status_code == 200
    assert {p["person"]: p["holidays"] for p in get(d, f"/periods/{s}/capacity")["people"]} == {"anya": 1, "ben": 0}      # a date counts once per person


def test_connectors_pull_quality_deployments_and_staged_items(di):  # noqa: F811
    d = di
    for m in ("release", "sonarqube", "cicd", "ticketing"):
        put_config(d, f"module.{m}.enabled", True)
    kinds = {k["kind"]: k for k in get(d, "/connectors")["kinds"]}
    assert set(kinds) >= {"sonarqube", "cicd", "github_issues", "azure_devops", "servicenow"} and kinds["cicd"]["mode"] == "mock"
    post(d, "/connectors", {"name": "Sonar", "kind": "sonarqube", "settings": {}}, PM, 422)                  # needs the component
    post(d, "/connectors", {"name": "Sonar", "kind": "sonarqube", "settings": {"component": "app"}, "schedule_minutes": 5}, PM, 422)
    post(d, "/connectors", {"name": "Sonar", "kind": "sonarqube", "settings": {"component": "app"}}, DEV, 403)
    sonar = post(d, "/connectors", {"name": "Sonar", "kind": "sonarqube", "settings": {"component": "app"}, "schedule_minutes": 60}, PM, 201).json()
    r = post(d, f"/connectors/{sonar['id']}/pull", {}, PM, 201).json()
    assert r["mock"] and "coverage" in r["measures"] and r["source"]["last_pulled_at"] and r["source"]["next_pull_at"]
    ci = post(d, "/connectors", {"name": "Actions", "kind": "cicd", "settings": {"repo": "org/app"}}, PM, 201).json()
    r = post(d, f"/connectors/{ci['id']}/pull", {}, PM, 201).json()
    envs = sorted(x["environment"] for x in r["deployments"])
    assert envs == ["dev", "production", "qa", "uat", "uat"] and [x["status"] for x in r["deployments"] if x["environment"] == "uat"] == ["failed", "succeeded"]
    assert post(d, f"/connectors/{ci['id']}/pull", {}, PM, 201).json()["deployments"] == []                   # each run is recorded once
    for kind, settings, keys in (("github_issues", {"repo": "org/app"}, "GH-1"), ("azure_devops", {"project": "Learn"}, "AB-502"),
                                 ("servicenow", {"table": "incident"}, "INC0012003")):
        s = post(d, "/connectors", {"name": kind, "kind": kind, "settings": settings}, PM, 201).json()
        r = post(d, f"/connectors/{s['id']}/pull", {}, PM, 201).json()
        assert r["run"]["status"] == "previewed", r["run"]
        assert any(x.get("key") == keys or (x.get("normalised") or {}).get("key") == keys for x in r["run"]["rows"]), r["run"]["rows"][:1]
    r = d.client.put(f"{d.base}/connectors/{ci['id']}/schedule", json={"schedule_minutes": 30})
    assert r.status_code == 200 and r.json()["schedule_minutes"] == 30
    listed = get(d, "/connectors")["connectors"]
    assert len(listed) == 5 and {c["kind"] for c in listed} >= {"sonarqube", "servicenow"}
    from app.delivery import connectors
    with d.c.session_factory() as db:
        assert connectors.due(db) == []                     # all pulled just now
    assert d.client.delete(f"{d.base}/connectors/{sonar['id']}").status_code == 204


def test_approved_report_is_published_to_confluence_after_approval(di):  # noqa: F811
    d = di
    put_config(d, "module.documents.enabled", True)
    put_config(d, "governance.self_approval", True)
    rep = post(d, "/reports", {"kind": "project"}, PM, 201).json()
    post(d, f"/reports/{rep['id']}/publish", {"space_key": "MOCK"}, PM, 409)                 # a draft cannot be published
    dec = post(d, f"/reports/{rep['id']}/propose", {}, PM, 201).json()
    assert post(d, f"/decisions/{dec['id']}/decide", {"verdict": "approve"}, "local-user", 200).json()["status"] in ("executed", "auto_executed")
    post(d, f"/reports/{rep['id']}/publish", {}, PM, 422)                                     # no space anywhere
    pub = post(d, f"/reports/{rep['id']}/publish", {"space_key": "MOCK"}, PM, 201).json()
    assert pub["status"] == "proposed" and pub["action"] == "report.publish"
    assert get(d, f"/reports/{rep['id']}")["published"]["state"] == "proposed"
    r = post(d, f"/decisions/{pub['id']}/decide", {"verdict": "approve"}, "local-user", 200).json()
    assert r["status"] == "executed", r
    p = get(d, f"/reports/{rep['id']}")["published"]
    assert p["state"] == "published" and p["mock"] and p["page_id"] and p["version"] == 1, p
    again = post(d, f"/reports/{rep['id']}/publish", {"space_key": "MOCK"}, PM, 201).json()       # once more: the page is updated, not duplicated
    post(d, f"/decisions/{again['id']}/decide", {"verdict": "approve"}, "local-user", 200)
    p2 = get(d, f"/reports/{rep['id']}")["published"]
    assert p2["page_id"] == p["page_id"] and p2["version"] == 2
    bad = post(d, f"/reports/{rep['id']}/publish", {"space_key": "NOPE"}, PM, 201).json()
    post(d, f"/decisions/{bad['id']}/decide", {"verdict": "approve"}, "local-user", 200)
    assert get(d, f"/reports/{rep['id']}")["published"]["state"] == "failed"


def test_dashboard_figures_and_what_if_forecast(di):  # noqa: F811
    d = di
    q = period(d, kind="quarter", name="Q1", starts_on="2026-01-01", ends_on="2026-03-31")
    s1 = period(d, kind="sprint", name="S1", parent_id=q, starts_on="2026-01-05", ends_on="2026-01-16")
    x = item(d, "Done story", "story", estimate_hours=10, period_id=s1)
    patch(d, f"/items/{x['id']}", {"status": "done", "revision": x["revision"]})
    item(d, "Open story", "story", estimate_hours=30, period_id=s1)
    item(d, "High bug", "bug", estimate_hours=2, priority="high")
    dash = get(d, "/dashboard")
    tiles = {t["key"]: t for t in dash["tiles"]}
    assert tiles["done"]["value"] == 24 and tiles["bugs"]["value"] == 1 and tiles["deploys"]["value"] is None     # 10 of 42 h
    assert [s["name"] for s in dash["sprints"]] == ["S1"] and dash["sprints"][0]["committed_h"] == 40 and dash["sprints"][0]["done_h"] == 10
    assert {s["status"]: s["count"] for s in dash["status"]} == {"todo": 2, "done": 1}
    put_config(d, "module.forecasting.enabled", True)
    base = post(d, "/agents/delivery_forecast/runs", {"params": {"propose": False}}, PM, None).json()
    more = post(d, "/agents/delivery_forecast/runs", {"params": {"propose": False, "add_hours": 40, "velocity_factor": 0.5}}, PM, None).json()
    rem = lambda r: next(m["value"] for m in r["output"]["metrics"] if m["key"] == "forecast.remaining_h")  # noqa: E731
    assert rem(more) == rem(base) + 40 and any("What-if" in a for a in more["output"]["assumptions"])
