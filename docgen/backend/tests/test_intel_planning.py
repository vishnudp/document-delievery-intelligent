"""The planning insights (app/delivery/intel/planning*.py): requirement readiness, dependency intelligence, resource skills and the
automated retrospective, each on a small data set with known figures, through the endpoint, the Markdown report, the agent and the assistant."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.delivery.models import DiBuild, DiCodeChange, DiDependency, DiPerson, DiWorkItem
from app.models import AuditEvent, Workspace
from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_hierarchy import item, patch, period
from tests.test_delivery_phases import QA, ph  # noqa: F401  (ph is a fixture)

OUTSIDER = "client.owner"          # product_reviewer: may look, may not run analyses or change work
WORDS = "The customer pays an open invoice by card from the invoice page and receives a receipt by mail within a minute."


@pytest.fixture
def pl(ph):  # noqa: F811
    d = ph
    for m in ("requirements", "dependencies", "skills", "retrospective"):
        r = d.client.put(f"{d.base}/config/module.{m}.enabled", json={"value": True})
        assert r.status_code == 200, (m, r.text)
    return d


def mk(d, title, kind, **more):
    """A work item with any field, status included."""
    return post(d, "/items", {"title": title, "kind": kind, **more}, user=DEV, status=201).json()


def ins(d, key, **params):
    r = d.client.get(f"{d.base}/insights/{key}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def tiles(rep) -> dict:
    return {t["key"]: t["value"] for t in rep["tiles"]}


def section(rep, key) -> list[dict]:
    return next(s["rows"] for s in rep["sections"] if s["key"] == key)


def person(d, who, team, skills, **more):
    post(d, "/people", {"person": who, "team": team, "skills": skills, **more}, user=PM, status=201)


def routes_to(q: str) -> str:
    from app.assistant.capabilities import CAPABILITIES, load
    load()
    return max(CAPABILITIES.values(), key=lambda c: c.score(q.lower())).key


# ------------------------------------------------------------------ requirement readiness

def test_requirement_readiness_checks_the_definition_of_ready(pl):
    d = pl
    s2 = period(d, kind="sprint", name="S2", starts_on="2026-01-19", ends_on="2026-01-30")
    s3 = period(d, kind="sprint", name="S3", starts_on="2026-02-02", ends_on="2026-02-13")
    epic = item(d, "Payments", "epic")
    good = dict(description=WORDS + "\nAcceptance criteria: a receipt is sent.", estimate_hours=8, priority="high", assignee=DEV, module="payments")
    a = item(d, "Pay by card", "story", parent=epic["id"], period_id=s2, **good)
    b = item(d, "Something vague", "story", period_id=s2)
    c = item(d, "Refunds", "story", parent=epic["id"], period_id=s2, **{**good, "estimate_hours": 60})
    later = item(d, "Bank link", "story", period_id=s3, assignee=DEV)
    post(d, f"/items/{c['id']}/dependencies", {"to_item_id": later["id"], "kind": "depends_on"}, user=DEV, status=201)
    post(d, "/qa/cases", {"title": "Card payment works", "item_id": a["id"]}, user=QA, status=201)

    rep = ins(d, "requirement_readiness", period_id=s2)
    assert tiles(rep) == {"items": 3, "ready_share": 0.333, "not_ready": 1, "top_gap": "Linked test cases"}
    rows = {r["key"]: r for r in section(rep, "items")}
    assert rows[a["key"]]["status"] == "ready" and rows[a["key"]]["score"] == 1.0
    assert rows[b["key"]]["score"] == 0.2 and rows[b["key"]]["status"] == "not ready"
    assert rows[c["key"]]["score"] == 0.7 and rows[c["key"]]["status"] == "partly ready"
    assert set(rows[c["key"]]["missing"]) == {"Open dependencies", "Linked test cases", "Small enough"}
    assert f"{later['key']} (planned later)" in rows[c["key"]]["detail"] and "60 h: split it" in rows[c["key"]]["detail"]
    gaps = {g["check"]: g["failed"] for g in section(rep, "gaps")}
    assert gaps["Linked test cases"] == 2 and gaps["Description"] == 1
    assert rep["proposals"][0]["title"] == "Refine 2 items before planning S2"

    # a lower bar: 0.7 is ready; switching checks off changes the score
    assert tiles(ins(d, "requirement_readiness", period_id=s2, min_score=0.7))["ready_share"] == 0.667
    assert d.client.put(f"{d.base}/config/requirements.definition_of_ready", json={"value": ["description", "estimate"]}).status_code == 200
    assert tiles(ins(d, "requirement_readiness", period_id=s2))["not_ready"] == 1          # b fails both
    assert d.client.put(f"{d.base}/config/requirements.definition_of_ready", json={"value": ["nonsense"]}).status_code == 200
    rep = ins(d, "requirement_readiness", period_id=s2)                                   # unknown names: every check, and a note
    assert tiles(rep)["ready_share"] == 0.333 and any("nonsense" in n for n in rep["notes"])

    # acceptance criteria in custom; validation; unknown sprint; the report and the agent
    patch(d, f"/items/{b['id']}", {"custom": {"acceptance_criteria": "Given x When y Then z"}, "revision": b["revision"]}, user=DEV)
    assert d.client.get(f"{d.base}/insights/requirement_readiness", params={"min_score": 5}).status_code == 422
    assert d.client.get(f"{d.base}/insights/requirement_readiness", params={"period_id": "nope"}).status_code == 404
    md = d.client.get(f"{d.base}/insights/requirement_readiness/report", params={"period_id": s2})
    assert md.status_code == 200 and "| Items checked | 3 |" in md.text and "## Items and what they miss" in md.text
    out = post(d, "/agents/requirement_readiness/runs", {"params": {"period_id": s2, "propose": True}}, user=DEV, status=201).json()["output"]
    assert out["decisions"] and any(m["key"] == "requirement_readiness.items" and m["value"] == 3 for m in out["metrics"])
    post(d, "/agents/requirement_readiness/runs", {"params": {"period_id": s2}}, user=OUTSIDER, status=403)


def test_requirement_readiness_without_sprints_looks_at_the_backlog(di):  # noqa: F811
    d = di
    assert d.client.put(f"{d.base}/config/module.requirements.enabled", json={"value": True}).status_code == 200
    rep = ins(d, "requirement_readiness")
    assert rep["records"] == 0 and "no open stories" in rep["summary"]
    item(d, "Loose story", "story")
    mk(d, "Finished", "story", status="done")
    rep = ins(d, "requirement_readiness")
    assert rep["records"] == 1 and rep["scope"]["sprint"] == "the backlog"
    assert "test_cases" not in rep["scope"]["checks"] and "Linked test cases" not in rep["scope"]["checks"]      # QA is off


# ------------------------------------------------------------------ dependency intelligence

def test_dependency_intelligence_finds_cross_team_risk_chains_and_circles(pl):
    d = pl
    person(d, DEV, "payments", ["java"])
    person(d, PM, "web", ["react"])
    s2 = period(d, kind="sprint", name="S2", starts_on="2026-01-19", ends_on="2026-01-30")
    s3 = period(d, kind="sprint", name="S3", starts_on="2026-02-02", ends_on="2026-02-13")
    x = item(d, "Checkout API", "story", period_id=s2, assignee=DEV, module="payments")
    y = item(d, "Checkout page", "story", period_id=s3, assignee=PM, module="web")
    z = item(d, "Checkout tests", "story", period_id=s2, assignee=DEV, module="payments", description=f"Needs {x['key']} first.")
    w = mk(d, "Design tokens", "story", assignee=PM, module="web", status="done")
    p = item(d, "Loop one", "task")
    q = item(d, "Loop two", "task")
    post(d, f"/items/{x['id']}/dependencies", {"to_item_id": y["id"], "kind": "depends_on"}, user=DEV, status=201)
    post(d, f"/items/{w['id']}/dependencies", {"to_item_id": x["id"], "kind": "blocks"}, user=DEV, status=201)
    post(d, f"/items/{p['id']}/dependencies", {"to_item_id": q["id"], "kind": "blocks"}, user=DEV, status=201)
    with d.c.session_factory() as db:          # the API refuses circles; an import may still bring one
        ws = db.get(Workspace, d.ws)
        db.add(DiDependency(tenant_id=ws.tenant_id, project_id=ws.id, from_item_id=q["id"], to_item_id=p["id"], kind="blocks"))
        db.commit()

    rep = ins(d, "dependency_intelligence")
    assert tiles(rep) == {"dependencies": 5, "cross_team": 2, "cross_service": 2, "at_risk": 3, "cycles": 1, "longest_chain": 2}
    rows = {(r["dependent"], r["blocker"]): r for r in section(rep, "dependencies")}
    xy = rows[(x["key"], y["key"])]
    assert xy["status"] == "at risk" and "planned in S3, after S2" in xy["why"] and xy["cross_team"] and xy["dependent_team"] == "payments"
    assert rows[(z["key"], x["key"])]["origin"] == "inferred" and rows[(z["key"], x["key"])]["status"] == "waiting"
    assert rows[(x["key"], w["key"])]["status"] == "ok"
    assert section(rep, "cycles") == [{"items": sorted([p["key"], q["key"]])}]
    assert section(rep, "hubs")[0]["item"] in (x["key"], p["key"], q["key"], y["key"], w["key"])
    matrix = {(m["from_team"], m["to_team"]): m for m in section(rep, "matrix")}
    assert matrix[("payments", "web")]["count"] == 2 and matrix[("payments", "web")]["at_risk"] == 1
    assert y["key"] in rep["summary"] or "Longest open chain" in rep["summary"]

    assert tiles(ins(d, "dependency_intelligence", team="web"))["dependencies"] == 2
    assert tiles(ins(d, "dependency_intelligence", period_id=s3))["dependencies"] == 1
    assert d.client.get(f"{d.base}/insights/dependency_intelligence", params={"period_id": "nope"}).status_code == 404
    out = post(d, "/agents/dependency_intelligence/runs", {"params": {"propose": True}}, user=DEV, status=201).json()["output"]
    assert out["decisions"] and any(f["severity"] == "problem" for f in out["findings"])
    assert "| At risk | 3 |" in d.client.get(f"{d.base}/insights/dependency_intelligence/report").text


def test_dependency_intelligence_infers_links_from_pull_requests(pl):
    d = pl
    a = mk(d, "Order service", "story", status="in_progress")
    b = item(d, "Stock service", "story")
    with d.c.session_factory() as db:
        ws = db.get(Workspace, d.ws)
        db.add(DiCodeChange(tenant_id=ws.tenant_id, project_id=ws.id, kind="pull_request", repo="shop", ref="7", title="Reserve stock",
                            item_keys=[a["key"], b["key"]], services=["orders", "stock"]))
        db.commit()
    rep = ins(d, "dependency_intelligence")
    assert tiles(rep)["dependencies"] == 1 and section(rep, "dependencies")[0]["kind"] == "shared change"
    assert section(rep, "dependencies")[0]["status"] == "linked" and section(rep, "dependencies")[0]["dependent_service"] == "orders, stock"
    assert rep["proposals"] == []


# ------------------------------------------------------------------ resource skills

def test_resource_skills_matches_work_with_skills_and_capacity(pl):
    d = pl
    person(d, DEV, "payments", ["java:4", "spring"])
    person(d, PM, "web", ["react:5", "typescript"])
    person(d, QA, "quality", ["java:2"], allocation=0.5)
    assert d.client.put(f"{d.base}/config/skills.by_module", json={"value": "payments: java, spring; web: react"}).status_code == 200
    s1 = item(d, "Card payments", "story", period_id=d.s1, module="payments", assignee=DEV, estimate_hours=20)
    s2 = item(d, "Payment page", "story", period_id=d.s1, module="web", assignee=DEV, estimate_hours=10)
    s3 = item(d, "Profile page", "story", period_id=d.s1, module="web", estimate_hours=10)
    s4 = item(d, "Android wallet", "story", period_id=d.s1, assignee=QA, custom={"skills": ["kotlin"]})
    s5 = item(d, "Tune the TypeScript build", "task", period_id=d.s1, assignee=PM, estimate_hours=100)

    rep = ins(d, "resource_skills", period_id=d.s1)
    assert tiles(rep) == {"matched": 2, "no_skilled_person": 1, "skill_gaps": 1, "over_capacity": 1, "bus_factor_1": 3}
    rows = {r["key"]: r for r in section(rep, "items")}
    assert rows[s1["key"]]["status"] == "ok" and rows[s1["key"]]["needs"] == ["java", "spring"] and rows[s1["key"]]["source"] == "module payments"
    assert rows[s2["key"]]["status"] == "missing skill" and rows[s2["key"]]["candidates"][0].startswith(PM)
    assert rows[s3["key"]]["status"] == "waiting for assignee" and "unassigned" in rows[s3["key"]]["problems"]
    assert rows[s4["key"]]["needs"] == ["kotlin"] and rows[s4["key"]]["candidates"] == []
    assert rows[s5["key"]]["needs"] == ["typescript"] and rows[s5["key"]]["status"] == "overloaded"
    gaps = {g["skill"]: g["status"] for g in section(rep, "gaps")}
    assert gaps == {"kotlin": "missing", "react": "risk: one person", "spring": "risk: one person", "typescript": "risk: one person"}
    people = {p["person"]: p for p in section(rep, "people")}
    assert people[PM]["status"] == "overloaded" and people[DEV]["used"] == ["java", "spring"]
    sug = rep["proposals"][0]
    assert sug["title"] == "Suggested assignees for 2 items in S1" and s2["key"] in sug["summary"] and s3["key"] in sug["summary"]
    out = post(d, "/agents/resource_skills/runs", {"params": {"period_id": d.s1, "propose": True}}, user=DEV, status=201).json()["output"]
    assert out["decisions"]
    with d.c.session_factory() as db:            # suggesting never assigns
        assert db.get(DiWorkItem, s3["id"]).assignee == ""
    md = d.client.get(f"{d.base}/insights/resource_skills/report", params={"period_id": d.s1}).text
    assert "## Skill gaps and single points of knowledge" in md


def test_resource_skills_with_nobody_on_the_team_says_what_is_missing(pl):
    d = pl
    item(d, "Something", "story", period_id=d.s1)
    rep = ins(d, "resource_skills")
    assert any("Nobody is on the team list" in n for n in rep["notes"])


# ------------------------------------------------------------------ retrospective

def _at(db, item_id: str, status: str, when: datetime):
    e = [x for x in db.scalars(select(AuditEvent).where(AuditEvent.action == "di.item.changed")) if (x.detail or {}).get("item") == item_id
         and (x.detail or {}).get("after", {}).get("status") == status][0]
    e.at = when


def test_retrospective_finds_what_slowed_the_sprint(pl):
    d = pl
    s0 = period(d, kind="sprint", name="S0", starts_on="2025-12-15", ends_on="2025-12-26")
    mk(d, "Old one", "story", period_id=s0, status="done")
    mk(d, "Old two", "story", period_id=s0, status="done")
    r1 = item(d, "Login", "story", period_id=d.s1, estimate_hours=10)
    r2 = item(d, "Logout", "story", period_id=d.s1, estimate_hours=10)
    item(d, "Reset password", "story", period_id=d.s1, estimate_hours=8)
    r4 = item(d, "Hotfix", "bug", period_id=d.s1, estimate_hours=4)
    rev = r1["revision"]
    for st in ("blocked", "in_review", "done"):
        rev = patch(d, f"/items/{r1['id']}", {"status": st, "revision": rev}, user=DEV)["revision"]
    patch(d, f"/items/{r2['id']}", {"status": "done", "revision": r2["revision"]}, user=DEV)
    post(d, f"/items/{r1['id']}/worklogs", {"hours": 12, "on_date": "2026-01-07"}, user=DEV, status=201)
    post(d, f"/items/{r2['id']}/worklogs", {"hours": 10, "on_date": "2026-01-08"}, user=DEV, status=201)
    utc = timezone.utc
    with d.c.session_factory() as db:
        ws = db.get(Workspace, d.ws)
        _at(db, r1["id"], "blocked", datetime(2026, 1, 6, tzinfo=utc))
        _at(db, r1["id"], "in_review", datetime(2026, 1, 8, tzinfo=utc))
        _at(db, r1["id"], "done", datetime(2026, 1, 9, tzinfo=utc))
        _at(db, r2["id"], "done", datetime(2026, 1, 10, tzinfo=utc))
        db.get(DiWorkItem, r4["id"]).unplanned = True
        db.add(DiCodeChange(tenant_id=ws.tenant_id, project_id=ws.id, kind="pull_request", repo="app", ref="1", item_keys=[r1["key"]],
                            opened_at=datetime(2026, 1, 7, 9, tzinfo=utc), first_review_at=datetime(2026, 1, 9, 9, tzinfo=utc),
                            merged_at=datetime(2026, 1, 9, 12, tzinfo=utc)))
        for n, st in enumerate(("failed", "succeeded")):
            db.add(DiBuild(tenant_id=ws.tenant_id, project_id=ws.id, pipeline="ci", status=st, source_id=f"b{n}",
                           started_at=datetime(2026, 1, 8 + n, tzinfo=utc)))
        from app.delivery.models import DiPeriod
        for pid in (s0, d.s1):
            db.get(DiPeriod, pid).status = "closed"
        db.commit()

    rep = ins(d, "retrospective")                  # the last closed sprint: S1
    assert rep["scope"]["sprint"] == "S1" and rep["scope"]["compared with"] == "S0"
    assert tiles(rep) == {"done_share": 0.5, "carried_over": 2, "unplanned": 1, "review_wait": 48.0, "time_blocked": 2.0, "escaped_defects": 0}
    slow = {s["what"]: s for s in section(rep, "slowed")}
    assert slow["Work was blocked"]["lost"] == 2.0 and r1["key"] in slow["Work was blocked"]["evidence"]
    assert slow["Work waited in review"]["lost"] == 1.0
    assert slow["Pull requests waited for a first review"]["lost"] == 2.0
    assert "Builds failed" in slow
    actions = [a["action"] for a in section(rep, "try_next")]
    assert any(a.startswith("Review time median 2.0 d: agree a first review within one working day") for a in actions)
    assert any(a.startswith("Done share 50%") for a in actions)
    well = {w["what"] for w in section(rep, "went_well")}
    assert "Estimates held" in well                # 22 h logged on 20 h estimated: 10% over
    trend = {f["figure"]: f for f in section(rep, "figures")}
    assert trend["Done share"]["trend"] == "worse" and trend["Done share"]["before_text"] == "100%"
    out = post(d, "/agents/retrospective/runs", {"params": {"propose": True}}, user=DEV, status=201).json()["output"]
    assert out["decisions"] and out["proposals"][0]["title"] == "Actions for the sprint after S1"
    assert "## What slowed us down" in d.client.get(f"{d.base}/insights/retrospective/report").text


def test_retrospective_needs_a_sprint(di):  # noqa: F811
    d = di
    assert d.client.put(f"{d.base}/config/module.retrospective.enabled", json={"value": True}).status_code == 200
    assert d.client.get(f"{d.base}/insights/retrospective").status_code == 409
    assert d.client.get(f"{d.base}/insights/retrospective", params={"period_id": "nope"}).status_code == 404


def test_a_module_that_is_off_hides_its_insight(ph):  # noqa: F811
    d = ph
    assert d.client.get(f"{d.base}/insights/requirement_readiness").status_code in (403, 409)


# ------------------------------------------------------------------ demo data and the assistant

def test_demo_adds_skills_acceptance_criteria_and_dependencies_once(pl):
    from app.delivery.intel.planning import demo
    d = pl
    for n in range(4):
        item(d, f"Story {n}", "story", period_id=d.s1)
    with d.c.session_factory() as db:
        ws = db.get(Workspace, d.ws)
        first = demo(db, ws.tenant_id, ws.id)
        db.commit()
        assert first["people"] == 3 and first["acceptance_criteria"] == 2 and first["dependencies"] == 3
        again = demo(db, ws.tenant_id, ws.id)
        assert again["skipped"] and again["dependencies"] == 0
        assert len(list(db.scalars(select(DiPerson).where(DiPerson.project_id == ws.id)))) == 3
    assert tiles(ins(d, "dependency_intelligence"))["dependencies"] == 3
    assert ins(d, "requirement_readiness", period_id=d.s1)["records"] == 4


@pytest.mark.parametrize("q,key", [
    ("Which stories are not ready for sprint planning?", "requirement_readiness"),
    ("Which stories have no acceptance criteria?", "requirement_readiness"),
    ("Check the definition of ready for the next sprint", "requirement_readiness"),
    ("Are the requirements of the next sprint ready?", "requirement_readiness"),
    ("Which cross-team dependencies are at risk?", "dependency_intelligence"),
    ("Show dependencies between microservices", "dependency_intelligence"),
    ("Are there circular dependencies?", "dependency_intelligence"),
    ("Which items are most depended on?", "dependency_intelligence"),
    ("Which skills are missing in the team?", "resource_skills"),
    ("Who should take the unassigned stories?", "resource_skills"),
    ("Which modules have a bus factor of one?", "resource_skills"),
    ("What went well in the last sprint?", "retrospective"),
    ("What slowed us down last sprint?", "retrospective"),
    ("Run the retrospective for the last sprint", "retrospective"),
])
def test_the_assistant_routes_questions_to_the_planning_insights(q, key):
    assert routes_to(q) == f"insight.{key}"
