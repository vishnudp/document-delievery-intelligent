"""Production defects and production quality (app/delivery/intel/prod_defects.py, app/tools/prod_defects.py): a defect proposed from an
incident, approved by another person in the Decision register, then created in Delivery and written to Jira and ServiceNow (mocks here; no
write before the approval), failures and retries, duplicates, stale proposals; the five questions of production quality against figures
worked out by hand; MTTR across the projects a person may open; permissions, the module switch, the demo and the assistant's routing."""
from __future__ import annotations

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from app.delivery.models import DiDecision, DiDeployment, DiIncident, DiSourceLink, DiWorkItem
from app.models import AuditEvent, Workspace
from app.tools.base import ToolRegistry
from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_hierarchy import period
from tests.test_delivery_phases import DM, ph  # noqa: F401  (ph is a fixture)
from tests.test_intel_operations import NOW, add, ins, routes_to, section, tiles
from tests.test_stage1_api import BODY

REVIEWER = "client.owner"           # product_reviewer: may see, may not propose
WRITES = ("jira.create_issue", "servicenow.create")


@pytest.fixture
def pd(ph, monkeypatch):  # noqa: F811
    d = ph
    for m in ("monitoring", "root_cause", "production_defects"):
        r = d.client.put(f"{d.base}/config/module.{m}.enabled", json={"value": True})
        assert r.status_code == 200, (m, r.text)
    with d.c.session_factory() as db:
        d.tenant = db.get(Workspace, d.ws).tenant_id

    def no_network(*a, **k):        # every write goes to a labelled mock: any real HTTP call fails the test
        raise AssertionError("an outside system was called")
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", no_network)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", no_network)

    d.calls = []
    real = ToolRegistry.call

    async def spy(self, name, args, allowed=None, allow_write=False, refresh=False):
        d.calls.append((name, allow_write, args))
        return await real(self, name, args, allowed=allowed, allow_write=allow_write, refresh=refresh)
    monkeypatch.setattr(ToolRegistry, "call", spy)
    return d


def get(d, path, user="local-user", code=200, **params):
    r = d.client.get(f"{d.base}{path}", params=params, headers={"X-User": user})
    assert r.status_code == code, (path, r.status_code, r.text)
    return r.json()


def cfg(d, key, value):
    r = d.client.put(f"{d.base}/config/{key}", json={"value": value})
    assert r.status_code == 200, r.text


def decide(d, dec_id, verdict, user, status=200, reason=""):
    r = d.client.post(f"{d.base}/decisions/{dec_id}/decide", json={"verdict": verdict, "reason": reason}, headers={"X-User": user})
    assert r.status_code == status, r.text
    return r.json()


def writes(d) -> list[str]:
    return [n for n, w, _ in d.calls if n in WRITES]


def sent_after_approval(d, inc_id, user=DEV):
    """The decide route sends the queued targets right after the approval (prod_defects.send_after_decision): nothing is left queued."""
    st = get(d, f"/incidents/{inc_id}/defect")
    assert not any(t.get("state") == "queued" for k, t in st["targets"].items() if k != "delivery"), st["targets"]
    return st


def jira_source(d):
    post(d, "/imports/jira-sources", {"name": "Jira board", "jql": "project = MOCK ORDER BY key"}, user=PM, status=201)


def incident(**kw):
    base = dict(title="Checkout fails with 502", severity="sev2", status="resolved", environment="production", service="pay",
                started_at=NOW - timedelta(hours=10), resolved_at=NOW - timedelta(hours=6), occurrences=40, users_affected=12, created_by="t")
    return DiIncident(**{**base, **kw})


# ------------------------------------------------------------------ proposal → approval → Delivery, Jira, ServiceNow

def test_proposal_approved_by_another_person_creates_bug_then_writes_jira_and_servicenow(pd):
    d = pd
    jira_source(d)
    cfg(d, "incidents.defect_targets", ["delivery", "jira", "servicenow"])
    story = post(d, "/items", {"title": "Pay with saved card", "kind": "story"}, user=DEV, status=201).json()
    corr = {"service": {"value": "pay", "rule": "alert names the service", "confidence": 0.9}, "version": "1.2.0",
            "deployment": {"id": "dep-1", "version": "1.2.0", "environment": "production", "rule": "last deployment before the start"},
            "prs": [{"ref": "#12", "rule": "merged into 1.2.0", "confidence": 0.8}], "commits": ["abc1234"],
            "stories": [{"key": story["key"], "rule": "named by PR #12", "confidence": 0.8}], "release_id": d.rel}
    (inc_id,) = add(d, incident(key="INC-7", correlation=corr, url="https://sentry.example.invalid/7"))

    post(d, f"/incidents/{inc_id}/defect-proposal", {}, user=REVIEWER, status=403)
    st = post(d, f"/incidents/{inc_id}/defect-proposal", {"note": "Customers cannot pay.", "targets": ["delivery", "jira", "servicenow"]},
              user=DEV, status=201).json()
    assert st["state"] == "proposed" and st["bug"] is None and st["decision"]["targets"] == ["jira", "servicenow"]
    dec = get(d, f"/decisions/{st['decision']['id']}")
    assert (dec["action"], dec["status"], dec["mode"], dec["risk"]) == ("incident.defect", "proposed", "approval", "high")
    p = dec["payload"]
    assert p["title"] == "Fix INC-7: Checkout fails with 502" and p["priority"] == "high" and p["module"] == "pay"
    assert p["caused_by"] == [story["key"]] and p["found_in_release"] == "R1"
    for bit in ("#12 (merged into 1.2.0, confidence 0.8)", story["key"], "abc1234", "Release: R1 (correlation)", "Occurrences: 40; users affected: 12",
                "https://sentry.example.invalid/7", "Customers cannot pay."):
        assert bit in p["description"], bit
    assert writes(d) == []                                                             # nothing written before the approval
    post(d, f"/incidents/{inc_id}/defect-proposal", {}, user=DEV, status=409)           # one open proposal per incident
    with d.c.session_factory() as db:
        assert db.get(DiIncident, inc_id).bug_id is None

    decide(d, dec["id"], "approve", DEV, status=403)                                    # needs "Approve delivery decisions"
    assert writes(d) == []
    out = decide(d, dec["id"], "approve", PM)
    assert out["status"] == "executed" and out["result"]["queued"] == ["jira", "servicenow"]
    st = sent_after_approval(d, inc_id)
    assert st["state"] == "created" and st["via"] == "proposal" and st["failed"] == []
    jira, snow = st["targets"]["jira"], st["targets"]["servicenow"]
    assert jira["state"] == "written" and jira["key"].startswith("MOCK-") and jira["mock"] is True
    assert snow["state"] == "written" and snow["key"].startswith("PRB") and snow["mock"] is True and snow["table"] == "problem"
    assert sorted(writes(d)) == sorted(WRITES) and all(w for n, w, _ in d.calls if n in WRITES)
    jargs = next(a for n, _, a in d.calls if n == "jira.create_issue")["fields"]
    assert jargs["project"] == {"key": "MOCK"} and jargs["issuetype"] == {"name": "Bug"} and jargs["summary"] == "Fix INC-7: Checkout fails with 502"
    sargs = next(a for n, _, a in d.calls if n == "servicenow.create")
    assert sargs["table"] == "problem" and sargs["fields"]["impact"] == "2" and sargs["fields"]["urgency"] == "1" and sargs["fields"]["correlation_id"] == "INC-7"

    with d.c.session_factory() as db:
        inc = db.get(DiIncident, inc_id)
        bug = db.get(DiWorkItem, inc.bug_id)
        assert (bug.kind, bug.priority, bug.module, bug.title) == ("bug", "high", "pay", "Fix INC-7: Checkout fails with 502")
        c = bug.custom
        assert (c["incident"], c["found_in"], c["found_in_release"], c["caused_by"], c["jira_key"], c["jira_mock"]) == \
               ("INC-7", "production", "R1", [story["key"]], jira["key"], True)
        assert inc.external["jira"]["defect"]["key"] == jira["key"] and inc.external["servicenow"]["defect"]["key"] == snow["key"]
        links = {(x.source_system, x.source_record_id) for x in db.scalars(select(DiSourceLink).where(DiSourceLink.entity_id == bug.id))}
        assert links == {("jira", jira["key"]), ("servicenow", snow["key"])}
        acts = {e.action for e in db.scalars(select(AuditEvent).where(AuditEvent.workspace_id == d.ws))}
        assert {"di.incident.defect_proposed", "di.incident.defect_created", "di.incident.defect_written"} <= acts
    post(d, f"/incidents/{inc_id}/defect-proposal", {}, user=DEV, status=409)           # it has a bug now
    post(d, f"/incidents/{inc_id}/defect/retry", {"target": "jira"}, user=DEV, status=409)   # nothing failed
    rep = ins(d, "production_defects")
    row = section(rep, "defects")[0]
    assert (row["incident"], row["jira"], row["servicenow"], row["fixed"]) == ("INC-7", f"{jira['key']} (demonstration)", f"{snow['key']} (demonstration)", "open")
    assert tiles(rep)["created"] == 1 and tiles(rep)["without"] == 0


def test_targets_self_approval_failure_retry_stale_and_reject(pd, monkeypatch):
    d = pd
    a, b, c, e = add(d, incident(key="INC-8", severity="sev1"), incident(key="INC-9", severity="sev3", service="search"),
                     incident(key="INC-10", severity="sev4"), incident(key="INC-11", severity="sev2"))
    # only Delivery is allowed by default
    assert get(d, "/production-defects")["allowed_targets"] == ["delivery"]
    post(d, f"/incidents/{a}/defect-proposal", {"targets": ["jira"]}, user=DEV, status=422)
    cfg(d, "incidents.defect_targets", ["delivery", "jira", "servicenow"])
    cfg(d, "incidents.servicenow_table", "incident")

    # the proposer may not approve their own (setting governance.self_approval)
    st = post(d, f"/incidents/{a}/defect-proposal", {"targets": ["jira", "servicenow"]}, user=PM, status=201).json()
    assert get(d, f"/decisions/{st['decision']['id']}")["risk"] == "critical"
    decide(d, st["decision"]["id"], "approve", PM, status=403)

    # Jira: no project known; ServiceNow refuses: both fail, the bug in Delivery stays
    from app.tools import mock
    real = mock.FIXTURES["servicenow.create"]

    def refuse(args):
        raise ValueError("ServiceNow refused it: no rights on problem")
    monkeypatch.setitem(mock.FIXTURES, "servicenow.create", refuse)
    assert decide(d, st["decision"]["id"], "approve", DM)["status"] == "executed"
    st = sent_after_approval(d, a)
    assert st["state"] == "created" and st["bug"]["key"] and sorted(st["failed"]) == ["jira", "servicenow"]
    assert "No Jira project" in st["targets"]["jira"]["error"] and "refused" in st["targets"]["servicenow"]["error"]
    rep = ins(d, "production_defects")
    assert tiles(rep)["failed_writes"] == 2 and any(f["severity"] == "problem" for f in rep["findings"])

    # retry only the failed target asked for
    monkeypatch.setitem(mock.FIXTURES, "servicenow.create", real)
    st = post(d, f"/incidents/{a}/defect/retry", {"target": "servicenow"}, user=DEV, status=200).json()
    assert st["targets"]["servicenow"]["state"] == "written" and st["targets"]["servicenow"]["key"].startswith("INC")
    assert st["targets"]["jira"]["state"] == "failed" and st["targets"]["servicenow"]["attempts"] == 2
    post(d, f"/incidents/{a}/defect/retry", {"target": "servicenow"}, user=DEV, status=409)
    post(d, f"/incidents/{a}/defect/retry", {"target": "jira"}, user=REVIEWER, status=403)
    jira_source(d)
    st = post(d, f"/incidents/{a}/defect/retry", {}, user=DEV, status=200).json()
    assert st["targets"]["jira"]["state"] == "written" and st["failed"] == []
    with d.c.session_factory() as db:
        bugs = db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == d.ws, DiWorkItem.kind == "bug")).all()
        assert len(bugs) == 1                                                           # retries never add a second bug

    # stale: the incident changed after the proposal → the decision fails, no bug
    st = post(d, f"/incidents/{b}/defect-proposal", {"targets": ["delivery"]}, user=DEV, status=201).json()
    with d.c.session_factory() as db:
        db.get(DiIncident, b).cause = {"kind": "other", "ref": "", "title": "Index missing"}
        db.commit()
    n = len(d.calls)
    out = decide(d, st["decision"]["id"], "approve", PM)
    assert out["status"] == "failed" and out["result"]["stale"] is True and "changed after the proposal" in out["result"]["error"]
    st = get(d, f"/incidents/{b}/defect")
    assert st["state"] == "failed" and st["bug"] is None and st["can_propose"] is True and "Index missing" in st["preview"]["description"]
    assert writes(d)[n:] == []

    # Delivery only: no external write at all; a rejected proposal can be proposed again
    st = post(d, f"/incidents/{c}/defect-proposal", {"targets": ["delivery"]}, user=DEV, status=201).json()
    n = len(writes(d))
    decide(d, st["decision"]["id"], "approve", PM)
    st = get(d, f"/incidents/{c}/defect")
    assert st["state"] == "created" and set(st["targets"]) == {"delivery"} and len(writes(d)) == n
    post(d, f"/incidents/{c}/defect/retry", {}, user=DEV, status=409)
    st = post(d, f"/incidents/{e}/defect-proposal", {}, user=DEV, status=201).json()
    decide(d, st["decision"]["id"], "reject", PM, reason="Duplicate of INC-8")
    assert get(d, f"/incidents/{e}/defect")["state"] == "rejected"
    post(d, f"/incidents/{e}/defect-proposal", {}, user=DEV, status=201)
    rep = ins(d, "production_defects")
    assert tiles(rep)["waiting"] == 1 and [r["incident"] for r in section(rep, "waiting")] == ["INC-11"]


def test_permissions_and_module_switch(pd):
    d = pd
    (inc_id,) = add(d, incident(key="INC-20"))
    get(d, "/production-defects", user=REVIEWER)                                        # anyone in the project may read
    post(d, f"/incidents/{inc_id}/defect-proposal", {}, user=REVIEWER, status=403)
    post(d, "/incidents/nope/defect-proposal", {}, user=DEV, status=404)
    cfg(d, "incidents.defect_targets", ["delivery", "email"])                           # an unknown target is never offered
    assert get(d, "/production-defects")["allowed_targets"] == ["delivery"]
    cfg(d, "module.production_defects.enabled", False)
    post(d, f"/incidents/{inc_id}/defect-proposal", {}, user=DEV, status=409)
    get(d, f"/incidents/{inc_id}/defect", code=409)
    ins(d, "production_defects", status=409)
    ins(d, "production_quality", status=409)
    with d.c.session_factory() as db:
        assert db.scalar(select(DiDecision.id).where(DiDecision.project_id == d.ws, DiDecision.action == "incident.defect")) is None


def test_old_raise_bug_path_still_works_and_counts_as_a_defect(pd):
    d = pd
    (inc_id,) = add(d, incident(key="INC-30", severity="sev1"))
    out = post(d, f"/incidents/{inc_id}/cause", {"kind": "other", "note": "Pool too small", "raise_bug": True}, user=DEV, status=200).json()
    assert out["bug_key"]
    st = get(d, f"/incidents/{inc_id}/defect")
    assert st["state"] == "created" and st["via"] == "root cause (raise bug)" and st["can_propose"] is False
    post(d, f"/incidents/{inc_id}/defect-proposal", {}, user=DEV, status=409)


# ------------------------------------------------------------------ production quality: the five questions

def test_production_quality_answers_the_five_questions(pd):
    d = pd
    r2 = period(d, kind="release", name="R2", parent_id=d.q, starts_on="2026-01-01", ends_on="2026-03-31")
    it = lambda title, kind, **kw: post(d, "/items", {"title": title, "kind": kind, **kw}, user=DEV, status=201).json()  # noqa: E731
    e1 = it("Payments", "epic")
    s1 = it("Pay by card", "story", parent_id=e1["id"], release_id=d.rel, status="done")
    s2 = it("Refunds", "story", parent_id=e1["id"], release_id=d.rel, status="done")
    s3 = it("Search", "story", release_id=r2, status="done")
    b1 = it("Card declined wrongly", "bug", parent_id=s1["id"], module="pay")
    b2 = it("Search empty", "bug", parent_id=s3["id"], module="search", custom={"found_in": "production", "found_in_release_id": r2})
    it("Typo on card page", "bug", parent_id=s1["id"])            # found before production
    it("Refund rounding", "bug", parent_id=s2["id"])              # found before production
    it("Loose bug", "bug")                                         # found before production, no feature
    pool = {"kind": "other", "ref": "", "title": "Pool too small"}
    add(d, DiDeployment(environment="production", version="2.0", release_id=r2, deployed_at=NOW - timedelta(days=6), created_by="ci"),
        incident(key="A", severity="sev1", release_id=d.rel, started_at=NOW - timedelta(days=30), resolved_at=NOW - timedelta(days=30) + timedelta(hours=2),
                 cause=pool, bug_id=b1["id"]),
        incident(key="B", severity="sev2", correlation={"release_id": d.rel}, started_at=NOW - timedelta(days=20),
                 resolved_at=NOW - timedelta(days=20) + timedelta(hours=4), cause=pool),
        incident(key="C", severity="sev3", version="2.0", started_at=NOW - timedelta(days=5), resolved_at=NOW - timedelta(days=5) + timedelta(hours=6)),
        incident(key="D", severity="sev3", service="search", release_id=r2, status="open", started_at=NOW - timedelta(days=3), resolved_at=None),
        incident(key="E", severity="sev4", environment="qa", started_at=NOW - timedelta(days=2), resolved_at=NOW - timedelta(days=2) + timedelta(hours=1)),   # not production
        incident(key="F", started_at=NOW - timedelta(days=200), resolved_at=NOW - timedelta(days=199)))                                       # out of the window
    day = (NOW - timedelta(days=1)).date().isoformat()
    for x, h in ((b1, 5), (b2, 3), (s1, 12)):
        post(d, f"/items/{x['id']}/worklogs", {"hours": h, "on_date": day, "person": "asha"}, user=DEV, status=201)

    rep = ins(d, "production_quality")
    t = tiles(rep)
    # 1. releases: R1 = A, B (b1 is A's) → 2 issues, 2 stories → 10 per 10; R2 = C (version 2.0 → deployment → R2), D, b2 → 3 issues, 1 story → 30
    rel = {r["release"]: r for r in section(rep, "releases")}
    assert (rel["R1"]["incidents"], rel["R1"]["defects"], rel["R1"]["issues"], rel["R1"]["stories"], rel["R1"]["per_10_stories"]) == (2, 1, 2, 2, 10.0)
    assert (rel["R2"]["incidents"], rel["R2"]["defects"], rel["R2"]["issues"], rel["R2"]["stories"], rel["R2"]["per_10_stories"]) == (2, 1, 3, 1, 30.0)
    assert section(rep, "releases")[0]["release"] == "R2" and t["top_release"] == "R2"
    assert any(f["statement"].startswith("R2 introduced the most production issues: 3") for f in rep["findings"])
    # 2. recurring: pay had A, B, C (10 and 15 days apart), A and B share a cause → 2/3, all in the second half → rising; search had one
    rec = section(rep, "recurring")
    assert len(rec) == 1 and t["recurring"] == 1
    assert (rec[0]["service"], rec[0]["incidents"], rec[0]["median_gap_days"], rec[0]["mean_gap_days"], rec[0]["same_cause"], rec[0]["trend"]) == \
           ("pay", 3, 12.5, 12.5, 0.667, "rising")
    # 3. effort: 5 + 3 of 20 h on production defects
    assert t["effort_share"] == 0.4
    assert {r["service"]: r["hours"] for r in section(rep, "effort_service")} == {"pay": 5.0, "search": 3.0}
    assert [(r["production_hours"], r["all_hours"], r["share"]) for r in section(rep, "effort_sprint")] == [(8.0, 20.0, 0.4)]
    # 4. leakage: Search 1 of 1, Payments 1 of 3, no feature 0 of 1; overall 2 of 5
    leak = section(rep, "leakage")
    assert [(r["feature"].split(" ", 1)[1], r["production"], r["pre_production"], r["leakage"]) for r in leak] == \
           [("Search", 1, 0, 1.0), ("Payments", 1, 2, 0.333), ("feature)", 0, 1, 0.0)]
    assert t["leakage"] == 0.4 and any("Search has the highest defect leakage: 100%" in f["statement"] for f in rep["findings"])
    # 5. MTTR: 2, 4 and 6 h → median 4, mean 4; per severity
    assert (t["mttr_median"], t["mttr_mean"]) == (4.0, 4.0)
    sev = {r["severity"]: r for r in section(rep, "mttr")}
    assert (sev["sev1"]["median_hours"], sev["sev2"]["median_hours"], sev["sev3"]["median_hours"], sev["sev3"]["open"]) == (2.0, 4.0, 6.0, 1)
    md = d.client.get(f"{d.base}/insights/production_quality/report")
    assert md.status_code == 200 and "## Releases by production issues" in md.text and "## Defect leakage by feature" in md.text
    short = ins(d, "production_quality", days=10)                                     # only C and D are in a 10-day window
    assert tiles(short)["mttr_median"] == 6.0 and tiles(short)["recurring"] == 0

    # production defects: A has its bug (b1), B and C have none (C is sev3), D is open sev3
    pdr = ins(d, "production_defects")
    assert [r["incident"] for r in section(pdr, "without")] == ["B", "C", "D", "E"]
    assert any("B (sev2) has no defect" in f["statement"] for f in pdr["findings"])
    out = post(d, "/agents/production_defects/runs", {"params": {"propose": True}}, user=DEV, status=201).json()["output"]
    assert [p["title"] for p in out["proposals"]] == ["Propose a production defect for B"]


def test_mttr_across_projects_only_where_the_person_may_work(pd):
    d = pd
    add(d, incident(key="X1", started_at=NOW - timedelta(days=2), resolved_at=NOW - timedelta(days=2) + timedelta(hours=3)))
    other = d.client.post("/api/workspaces", json={**BODY, "name": "Other project"}).json()["id"]
    off = d.client.post("/api/workspaces", json={**BODY, "name": "Third project"}).json()["id"]
    for ws, mods in ((other, ("delivery", "release", "monitoring", "production_defects")), (off, ("delivery",))):
        for m in mods:
            r = d.client.put(f"/api/projects/{ws}/delivery/config/module.{m}.enabled", json={"value": True})
            assert r.status_code == 200, (m, r.text)
    with d.c.session_factory() as db:
        db.add(incident(key="Y1", tenant_id=d.tenant, project_id=other, started_at=NOW - timedelta(days=1), resolved_at=NOW - timedelta(days=1) + timedelta(hours=1)))
        db.commit()
    admin = d.client.get("/api/organisation/delivery/production-quality").json()
    assert {r["name"]: r["median_hours"] for r in admin["projects"]} == {"Delivery test": 3.0, "Other project": 1.0}
    assert [s["name"] for s in admin["skipped"]] == ["Third project"]
    # local mode signs in one person who may see everything; a member of one project only sees that one
    from app.delivery.intel import prod_defects as P
    with d.c.session_factory() as db:
        mine = P.across_projects(db, d.c.settings, d.tenant, DEV, False, 90)
    assert [r["name"] for r in mine["projects"]] == ["Delivery test"] and mine["skipped"] == []
    assert mine["projects"][0]["incidents"] == 1 and mine["projects"][0]["resolved"] == 1

    # the assistant answers it without a project, with the same limit
    from types import SimpleNamespace
    with d.c.session_factory() as db:
        a = SimpleNamespace(db=db, settings=d.c.settings, tenant_id=d.tenant, user=DEV, admin=False, words="what is the mttr for each project", project_id=None)
        res = P._answer_across(a)
    assert [r["project"] for r in res.rows] == ["Delivery test"] and res.rows[0]["MTTR median (h)"] == 3.0


def test_demo_adds_defects_once(pd):
    d = pd
    from app.delivery.intel import operations
    from app.delivery.intel import prod_defects as P
    with d.c.session_factory() as db:
        operations.demo(db, d.tenant, d.ws)
        first = P.demo(db, d.tenant, d.ws)
        again = P.demo(db, d.tenant, d.ws)
        db.commit()
        assert first["added"] and len(first["defects"]) == 2 and first["worklogs"] == 3 and again == {"added": False, "defects": [], "worklogs": 0}
        i5 = db.scalar(select(DiIncident).where(DiIncident.project_id == d.ws, DiIncident.key == "INC-5"))
        assert i5.external["defect"]["targets"]["jira"]["mock"] is True and i5.bug_id
    rep = ins(d, "production_defects")
    rows = {r["incident"]: r for r in section(rep, "defects")}
    assert rows["INC-3"]["fixed"] == "fixed" and rows["INC-3"]["jira"] is None and rows["INC-5"]["jira"].endswith("(demonstration)")
    assert tiles(ins(d, "production_quality"))["effort_share"] == 1.0


# ------------------------------------------------------------------ the assistant

@pytest.mark.parametrize("q,key", [
    ("Which release introduced the most production issues?", "insight.production_quality"),
    ("Which microservices have recurring incidents?", "insight.production_quality"),
    ("How much development effort is spent on production defects?", "insight.production_quality"),
    ("Which features have the highest defect leakage?", "insight.production_quality"),
    ("What is the MTTR for each project?", "delivery.production_quality_projects"),
    ("Which incidents have no defect yet?", "insight.production_defects"),
    ("Show the production defects and where they are", "insight.production_defects"),
    ("Which defect proposals are waiting?", "insight.production_defects"),
    # not taken from the insights that answer them already
    ("What is the MTTR of production incidents?", "insight.production_monitoring"),
    ("Show recurring incidents by service", "insight.root_cause"),
    ("What caused the incident in production?", "insight.root_cause"),
    ("show the dora metrics", "insight.cicd_intelligence"),
    ("Which defects are blocking release?", "qa.blocking_defects"),
])
def test_questions_reach_the_right_place(q, key):
    assert routes_to(q) == key


def test_other_questions_are_not_taken():
    for q in ("Which modules have recurring technical issues?", "What were the major QA issues in the previous release?", "Show defect trends by module.",
              "Which defects were reopened?"):
        assert routes_to(q) not in ("insight.production_quality", "insight.production_defects", "delivery.production_quality_projects"), q


def test_send_after_decision_writes_what_the_approval_queued(pd):
    """What the decide route calls right after incident.defect is approved (as writeback.send_queued for sync.write_back)."""
    import asyncio

    from app.delivery.intel import prod_defects as P
    jira_source(d := pd)
    cfg(d, "incidents.defect_targets", ["delivery", "jira"])
    (inc_id,) = add(d, incident(key="INC-40"))
    st = post(d, f"/incidents/{inc_id}/defect-proposal", {}, user=DEV, status=201).json()
    assert asyncio.run(_send(P, d, st["decision"]["id"])) is None or writes(d) == []     # not approved yet: nothing
    decide(d, st["decision"]["id"], "approve", PM)
    if get(d, f"/incidents/{inc_id}/defect")["targets"]["jira"]["state"] == "queued":
        out = asyncio.run(_send(P, d, st["decision"]["id"]))
        assert [w["target"] for w in out["written"]] == ["jira"]
    assert get(d, f"/incidents/{inc_id}/defect")["targets"]["jira"]["state"] == "written" and writes(d) == ["jira.create_issue"]


async def _send(P, d, decision_id):
    with d.c.session_factory() as db:
        out = await P.send_after_decision(db, d.c, d.tenant, d.ws, decision_id)
        db.commit()
        return out


def test_routes_take_the_incident_key_too(pd):
    d = pd
    (inc_id,) = add(d, incident(key="INC-K-1", title="Key lookup", severity="sev3"))
    assert get(d, f"/incidents/{inc_id}/defect")["state"] == "none"
    assert get(d, "/incidents/INC-K-1/defect")["state"] == "none"
    get(d, "/incidents/INC-NOPE/defect", code=404)
