"""The code insights (app/delivery/intel/code*.py): developer workbench, code intelligence, code review intelligence and technical debt,
their records (code changes by hand, upload and the connector GitHub code) and the demonstration data."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.delivery.models import DiBuild, DiCodeChange, DiIncident, DiQualityMeasure, DiTestCase, DiTestRun
from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_hierarchy import get, period
from tests.test_delivery_phases import ph  # noqa: F401  (ph is a fixture)

NOW = datetime.now(timezone.utc)


def ago(hours: float) -> str:
    return (NOW - timedelta(hours=hours)).isoformat()


@pytest.fixture
def code(ph):  # noqa: F811
    d = ph
    for m in ("workbench", "code", "code_review", "tech_debt"):
        r = d.client.put(f"{d.base}/config/module.{m}.enabled", json={"value": True})
        assert r.status_code == 200, (m, r.text)
    return d


def item(d, title, kind, **fields):
    r = post(d, "/items", {"title": title, "kind": kind, **fields}, user=DEV)
    assert r.status_code == 201, (title, r.text)
    return r.json()


def change(d, expect=201, **body):
    r = post(d, "/code/changes", body, user=DEV)
    assert r.status_code == expect, r.text
    return r.json()


def insight(d, key, **params):
    r = d.client.get(f"{d.base}/insights/{key}", params=params, headers={"X-User": DEV})
    assert r.status_code == 200, r.text
    return r.json()


def tiles(r) -> dict:
    return {t["key"]: t["value"] for t in r["tiles"]}


def section(r, key) -> list[dict]:
    return next(s for s in r["sections"] if s["key"] == key)["rows"]


def routes_to(q: str) -> str:
    from app.assistant.capabilities import CAPABILITIES, load
    load()
    return max(CAPABILITIES.values(), key=lambda c: c.score(q)).key


# ------------------------------------------------------------------ code intelligence

def test_code_intelligence_traces_stories_to_code(code):
    d = code
    a = item(d, "Sign in", "story", period_id=d.s1, status="done", assignee=DEV, module="auth")
    b = item(d, "Profile page", "story", period_id=d.s1, status="done", assignee=DEV)
    c = item(d, "Search", "story", period_id=d.s1, status="in_progress", starts_on="2026-01-05")
    e = item(d, "Write the user guide", "story", period_id=d.s1, status="done", requirement_type="documentation")
    f = item(d, "Reports", "story", period_id=d.s1, status="todo", module="reports")
    prefix = a["key"].rsplit("-", 1)[0]
    pr1 = change(d, kind="pull_request", repo="o/r", ref="1", title=f"{a['key']} sign in", status="merged", additions=100, deletions=20,
                 services=["auth"], opened_at="2026-01-06T09:00:00Z", merged_at="2026-01-07T09:00:00Z", approvals=1)
    assert pr1["item_keys"] == [a["key"]] and pr1["state"] == "new"
    change(d, kind="pull_request", repo="o/r", ref="2", title="Reports page", branch=f"feature/{f['key'].lower()}-reports", additions=50, deletions=10,
           opened_at="2026-01-08T09:00:00Z")
    change(d, kind="commit", repo="o/r", ref="abc123", message="Fix typo", author="lena", opened_at="2026-01-09T10:00:00Z")
    change(d, kind="commit", repo="o/r", ref="def456", message=f"{prefix}-999 missing story", author="lena", opened_at="2026-01-10T10:00:00Z")
    change(d, kind="commit", repo="o/r", ref="old1", message="Old work", opened_at="2025-12-01T10:00:00Z")
    assert change(d, kind="pull_request", repo="o/r", ref="1", title=f"{a['key']} sign in", status="merged", additions=100, deletions=20,
                  services=["auth"], opened_at="2026-01-06T09:00:00Z", merged_at="2026-01-07T09:00:00Z", approvals=1)["state"] == "unchanged"

    r = insight(d, "code_intelligence", period_id=d.s1)
    t = tiles(r)
    assert t == {"stories_with_code": 2, "done_without_code": 1, "untracked": 1, "prs_open": 1, "linked_share": 0.5}, t
    rows = {x["key"]: x for x in section(r, "stories")}
    assert rows[a["key"]]["state"] == "merged" and rows[a["key"]]["lines"] == 120 and rows[a["key"]]["services"] == ["auth"]
    assert rows[b["key"]]["state"] == "missing code" and rows[c["key"]]["state"] == "stale, no code"
    assert rows[e["key"]]["state"] == "not code work" and rows[f["key"]]["state"] == "in review" and rows[f["key"]]["prs_open"] == 1
    assert [x["ref"] for x in section(r, "untracked")] == ["abc123"]
    assert section(r, "unknown_keys")[0]["keys"] == [f"{prefix}-999"]
    assert any(b["key"] in n["statement"] for n in r["findings"]) and any(c["key"] in n["statement"] for n in r["findings"])
    assert r["proposals"] and r["records"] > 0

    md = d.client.get(f"{d.base}/insights/code_intelligence/report", params={"period_id": d.s1})
    assert md.status_code == 200 and "| Done without code | 1 |" in md.text and "## Untracked changes" in md.text

    out = post(d, "/agents/code_intelligence/runs", {"params": {"period_id": d.s1, "propose": True}}, user=DEV, status=201).json()["output"]
    assert {m["key"]: m["value"] for m in out["metrics"]}["code_intelligence.done_without_code"] == 1
    assert out["decisions"] and out["proposals"][0]["title"].startswith("Link code to stories")

    listed = get(d, f"/code/changes?item_key={a['key']}")["changes"]
    assert [x["ref"] for x in listed] == ["1"]
    assert len(get(d, "/code/changes?kind=commit")["changes"]) == 3
    assert d.client.get(f"{d.base}/code/changes", params={"kind": "nonsense"}).status_code == 422
    assert d.client.get(f"{d.base}/insights/code_intelligence", params={"period_id": "nope"}).status_code == 404


def test_code_changes_validation_permissions_and_delete(code):
    d = code
    assert post(d, "/code/changes", {"kind": "pull_request"}, user=DEV).status_code == 422                     # no ref
    assert post(d, "/code/changes", {"ref": "1", "status": "shipped"}, user=DEV).status_code == 422
    assert post(d, "/code/changes", {"ref": "1", "url": "javascript:alert(1)"}, user=DEV).status_code == 422
    assert post(d, "/code/changes", {"ref": "1", "opened_at": "2026-01-05T00:00:00Z", "merged_at": "2026-01-01T00:00:00Z"}, user=DEV).status_code == 422
    assert post(d, "/code/changes", {"ref": "1"}, user="stranger").status_code == 403
    x = change(d, ref="7", title="Something")
    assert x["status"] == "open" and x["item_keys"] == []
    assert d.client.delete(f"{d.base}/code/changes/{x['id']}", headers={"X-User": "stranger"}).status_code == 403
    assert d.client.delete(f"{d.base}/code/changes/{x['id']}", headers={"X-User": DEV}).status_code == 200
    assert d.client.delete(f"{d.base}/code/changes/{x['id']}", headers={"X-User": DEV}).status_code == 404
    # the module must be on
    d.client.put(f"{d.base}/config/module.code_review.enabled", json={"value": False})
    d.client.put(f"{d.base}/config/module.code.enabled", json={"value": False})
    assert post(d, "/code/changes", {"ref": "8"}, user=DEV).status_code == 409


def test_upload_previews_then_records_github_and_gitlab_exports(code):
    d = code
    a = item(d, "Sign in", "story", period_id=d.s1)
    rows = [{"number": 11, "title": f"{a['key']} sign in", "user": {"login": "dev"}, "head": {"ref": "feature/x"}, "base": {"ref": "main"},
             "state": "closed", "merged_at": "2026-01-07T10:00:00Z", "created_at": "2026-01-06T10:00:00Z", "html_url": "https://github.com/o/r/pull/11"},
            {"iid": 4, "title": "Draft: tidy", "author": {"username": "lena"}, "source_branch": "tidy", "target_branch": "main", "state": "opened",
             "work_in_progress": True, "created_at": "2026-01-08T10:00:00Z", "web_url": "https://gitlab.com/o/r/-/merge_requests/4"},
            {"sha": "abc", "commit": {"message": f"{a['key']} fix", "author": {"name": "Dev", "date": "2026-01-06T08:00:00Z"}}},
            {"number": 12, "created_at": "not a date"}]
    r = post(d, "/code/changes/upload", {"changes": rows, "repo": "o/r", "apply": False}, user=DEV).json()
    assert r["counts"] == {"new": 3, "changed": 0, "unchanged": 0, "error": 1} and not r["applied"]
    assert [x["kind"] for x in r["rows"][:3]] == ["pull_request", "pull_request", "commit"] and r["rows"][0]["story"] and not r["rows"][1]["story"]
    assert get(d, "/code/changes")["changes"] == []                     # a preview records nothing
    r = post(d, "/code/changes/upload", {"changes": rows, "repo": "o/r", "apply": True}, user=DEV).json()
    assert r["counts"]["new"] == 3 and r["applied"]
    got = {x["ref"]: x for x in get(d, "/code/changes")["changes"]}
    assert got["11"]["status"] == "merged" and got["11"]["author"] == "dev" and got["11"]["branch"] == "feature/x"
    assert got["4"]["status"] == "draft" and got["4"]["author"] == "lena" and got["abc"]["item_keys"] == [a["key"]]
    assert post(d, "/code/changes/upload", {"changes": rows, "repo": "o/r", "apply": True}, user=DEV).json()["counts"]["unchanged"] == 3
    assert post(d, "/code/changes/upload", {"changes": [], "apply": True}, user=DEV).status_code == 422
    assert post(d, "/code/changes/upload", {"changes": rows, "apply": True}, user="stranger").status_code == 403


# ------------------------------------------------------------------ code review

def test_code_review_turnaround_and_merge_readiness(code):
    d = code
    a = item(d, "Sign in", "story", period_id=d.s1)
    k = a["key"]
    change(d, ref="1", title=f"{k} one", author="lena", reviewers=["dev"], opened_at=ago(48))                                    # overdue
    change(d, ref="2", title=f"{k} two", author="dev", reviewers=["lena"], opened_at=ago(10), first_review_at=ago(8), approvals=1,
           checks="passed", mergeable=True)                                                                                      # ready
    change(d, ref="3", title=f"{k} three", author="dev", reviewers=["lena"], opened_at=ago(30), first_review_at=ago(20), changes_requested=1,
           checks="failed")                                                                                                       # checks failing
    change(d, ref="4", title=f"{k} four", author="pia", reviewers=["dev"], status="merged", opened_at=ago(72), first_review_at=ago(70),
           merged_at=ago(60), approvals=1, additions=500)                                                                         # large
    change(d, ref="5", title="five", author="pia", status="merged", opened_at=ago(120), merged_at=ago(119))                    # unreviewed
    change(d, ref="6", title="old", author="pia", status="merged", opened_at=ago(24 * 60), merged_at=ago(24 * 59))              # outside the window

    r = insight(d, "code_review")
    t = tiles(r)
    assert t["opened"] == 5 and t["first_review_h"] == 2.0 and t["merge_h"] == 6.5 and t["approved_share"] == 0.5
    assert t["overdue"] == 1 and t["large_share"] == 0.2 and t["ready"] == 1 and t["rounds"] == 0.33
    assert next(x for x in r["tiles"] if x["key"] == "first_review_h")["inputs"]["p75_h"] == 6.0
    ready = {x["ref"]: x["state"] for x in section(r, "readiness")}
    assert ready == {"1": "overdue for review", "2": "ready", "3": "checks failing"}
    load = {x["reviewer"]: x for x in section(r, "reviewers")}
    assert load["dev"]["open"] == 1 and load["dev"]["overdue"] == 1 and load["lena"]["open"] == 2
    assert {x["ref"]: x["state"] for x in section(r, "merged")} == {"4": "reviewed", "5": "unreviewed"}
    assert any(f["severity"] == "problem" and "5" in f["statement"] for f in r["findings"])
    out = post(d, "/agents/code_review/runs", {"params": {"days": 30, "propose": True}}, user=DEV, status=201).json()["output"]
    assert out["decisions"] and out["proposals"][0]["title"].startswith("Review 1 pull request")
    assert d.client.get(f"{d.base}/insights/code_review", params={"days": 0}).status_code == 422
    # the required approvals are a setting
    assert d.client.put(f"{d.base}/config/code.required_approvals", json={"value": 2}).status_code == 200
    assert {x["ref"]: x["state"] for x in section(insight(d, "code_review"), "readiness")}["2"] == "waiting for review"


def test_code_review_with_nothing_recorded_says_how_to_bring_code(code):
    r = insight(code, "code_review")
    assert r["records"] == 0 and "GitHub code" in r["notes"][0]


# ------------------------------------------------------------------ developer workbench

def test_developer_workbench_of_one_person(code):
    d = code
    post(d, "/people", {"person": DEV, "display_name": "Dev Eloper", "hours_per_day": 8}, user=PM, status=201)
    w1 = item(d, "Payment receipts", "story", period_id=d.s1, assignee=DEV, status="in_progress", remaining_hours=10, module="Payments",
              description="Design: https://wiki.example.org/payments-design")
    w2 = item(d, "Profile settings", "story", period_id=d.s1, assignee="Dev Eloper", remaining_hours=6)
    w3 = item(d, "Old export", "task", assignee=DEV, due_on="2026-01-01")
    x = item(d, "Gateway", "story", period_id=d.s1, assignee="lena", status="in_progress")
    y = item(d, "Dashboard", "story", period_id=d.s1, assignee=PM)
    bug = item(d, "Crash on save", "bug", assignee=DEV, priority="high")
    item(d, "Someone else's", "story", period_id=d.s1, assignee="lena")
    post(d, f"/items/{x['id']}/dependencies", {"to_item_id": w1["id"], "kind": "blocks"}, user=DEV, status=201)
    post(d, f"/items/{w2['id']}/dependencies", {"to_item_id": y["id"], "kind": "blocks"}, user=DEV, status=201)
    change(d, ref="21", title=f"{w1['key']} receipts", author=DEV, branch="feature/receipts", checks="failed", opened_at=ago(5))
    change(d, ref="22", title="Gateway", author="lena", reviewers=[DEV], opened_at=ago(30))
    change(d, ref="23", title="Not mine", author="lena", reviewers=["pia"], opened_at=ago(30))
    from app.models import DocumentVersion, Feature, MasterFeature, PipelineRun
    with d.c.session_factory() as db:
        tenant = db.scalar(select(DiCodeChange.tenant_id).limit(1))
        db.add_all([DiBuild(tenant_id=tenant, project_id=d.ws, pipeline="ci", branch="feature/receipts", status="succeeded", source_id="b1",
                            started_at=NOW - timedelta(hours=4)),
                    DiBuild(tenant_id=tenant, project_id=d.ws, pipeline="ci", branch="feature/receipts", status="failed", failed_stage="unit tests",
                            source_id="b2", started_at=NOW - timedelta(hours=1))])
        case = DiTestCase(tenant_id=tenant, project_id=d.ws, key="TC-1", title="Receipt shows the amount", item_id=w1["id"])
        db.add(case)
        db.flush()
        db.add_all([DiTestRun(tenant_id=tenant, project_id=d.ws, case_id=case.id, result="passed", executed_on=date(2026, 1, 6)),
                    DiTestRun(tenant_id=tenant, project_id=d.ws, case_id=case.id, result="failed", executed_on=date(2026, 1, 8))])
        run = PipelineRun(workspace_id=d.ws)
        db.add(run)
        m = MasterFeature(workspace_id=d.ws, name="Payments checkout", canon="paymentscheckout", jira_key=w1["key"])
        db.add(m)
        db.flush()
        f = Feature(run_id=run.id, master_id=m.id, position=1, input_label="Payments", resolution="manual", name="Payments checkout", documents=["F"])
        db.add(f)
        db.flush()
        db.add(DocumentVersion(run_id=run.id, feature_id=f.id, master_id=m.id, code="F", doc_key="hld", version=1, is_latest=True, status="approved",
                               origin="model", title="Payments checkout: HLD", inputs_fingerprint="x", markdown="", content={}, diagrams=[], citations=[],
                               open_questions=[], models=[], issues=[]))
        db.commit()

    r = insight(d, "developer_workbench", period_id=d.s1)          # the signed-in user (dev) by default
    t = tiles(r)
    assert t == {"open_items": 4, "blocked": 1, "reviews_waiting": 1, "my_prs_waiting": 1, "failing": 2, "hours_remaining": 16}, t
    items = {x["key"]: x for x in section(r, "items")}
    assert set(items) == {w1["key"], w2["key"], w3["key"]} and items[w3["key"]]["where"] == "overdue"
    assert items[w1["key"]]["blocked_by"] == [x["key"]] and items[w2["key"]]["blocks"] == [y["key"]] and items[w1["key"]]["prs"] == ["21"]
    assert [x["ref"] for x in section(r, "reviews")] == ["22"] and section(r, "reviews")[0]["state"] == "overdue for review"
    assert section(r, "prs")[0]["state"] == "checks failing"
    assert section(r, "failing")[0]["stage"] == "unit tests" and section(r, "tests")[0]["case"] == "TC-1"
    assert [x["key"] for x in section(r, "defects")] == [bug["key"]]
    docs = section(r, "documents")
    assert docs[0]["link"].startswith(f"#ws-{d.ws}/docs/") and docs[0]["link"].endswith("/hld") and docs[0]["why"] == "same Jira key"
    assert docs[1]["link"] == "https://wiki.example.org/payments-design"
    assert any("blocked by" in f["statement"] for f in r["findings"]) and any("failed" in f["statement"] for f in r["findings"])
    assert r["scope"]["person"] == DEV and any(o["value"] == DEV for o in r["options"]["person"])
    # someone else's view
    other = insight(d, "developer_workbench", period_id=d.s1, person="lena")
    assert tiles(other)["open_items"] == 2 and tiles(other)["reviews_waiting"] == 0
    md = d.client.get(f"{d.base}/insights/developer_workbench/report", params={"period_id": d.s1}, headers={"X-User": DEV})
    assert md.status_code == 200 and "## Reviews asked of me" in md.text
    out = post(d, "/agents/developer_workbench/runs", {"params": {"period_id": d.s1, "person": DEV}}, user=DEV, status=201).json()["output"]
    assert {m["key"]: m["value"] for m in out["metrics"]}["developer_workbench.blocked"] == 1


def test_workbench_with_nothing_assigned(code):
    r = insight(code, "developer_workbench", person="nobody")
    assert r["records"] == 0 and "Nothing is assigned to nobody" in r["notes"][0]


# ------------------------------------------------------------------ technical debt

def test_technical_debt_inventory_hot_spots_and_advice(code):
    d = code
    s2 = period(d, kind="sprint", name="S2", starts_on="2027-01-04", ends_on="2027-01-15", capacity_hours=100)
    d1 = item(d, "Split the payment service", "task", custom={"labels": ["tech-debt"]}, module="payments", priority="high", estimate_hours=16)
    d2 = item(d, "Refactor login form", "story", module="auth")
    item(d, "Upgrade logging library", "story", status="done")
    normal = item(d, "Checkout", "story", module="payments", period_id=d.s1)
    item(d, "Crash one", "bug", module="payments")
    item(d, "Crash two", "bug", module="payments")
    change(d, ref="31", title="Payments clean", services=["payments"], additions=150, deletions=50, opened_at=ago(24))
    post(d, f"/items/{d1['id']}/worklogs", {"hours": 4, "on_date": "2026-01-06", "category": "development"}, user=DEV, status=201)
    post(d, f"/items/{normal['id']}/worklogs", {"hours": 12, "on_date": "2026-01-07", "category": "development"}, user=DEV, status=201)
    with d.c.session_factory() as db:
        tenant = db.scalar(select(DiCodeChange.tenant_id).limit(1))
        db.add(DiIncident(tenant_id=tenant, project_id=d.ws, key="INC-1", title="Payments down", service="payments", started_at=NOW - timedelta(days=2)))
        db.add_all([DiQualityMeasure(tenant_id=tenant, project_id=d.ws, metric="code_smells", value=120),
                    DiQualityMeasure(tenant_id=tenant, project_id=d.ws, metric="coverage", value=55)])
        db.commit()

    r = insight(d, "tech_debt")
    t = tiles(r)
    assert t == {"debt_items": 2, "debt_hours": 24, "code_smells": 120, "coverage": 0.55, "top_hot_spot": "payments", "debt_share": 0.25}, t
    rows = section(r, "items")
    assert [x["key"] for x in rows] == [d1["key"], d2["key"]] and rows[0]["score"] == 7.0 and rows[1]["score"] == 2.0
    assert rows[1]["effort_basis"] == "default 8 h"
    spots = {x["module"]: x for x in section(r, "hot_spots")}
    assert spots["payments"]["score"] == 13 and spots["payments"]["lines"] == 200 and spots["auth"]["score"] == 2
    assert r["proposals"][0]["title"] == "Plan the top 1 debt item(s) into S2"
    out = post(d, "/agents/tech_debt/runs", {"params": {"propose": True}}, user=DEV, status=201).json()["output"]
    assert out["decisions"] and out["proposals"][0]["payload"]["items"] == [d1["key"]] and out["proposals"][0]["payload"]["period_id"] == s2
    only = insight(d, "tech_debt", module="auth")
    assert [x["key"] for x in section(only, "items")] == [d2["key"]]


# ------------------------------------------------------------------ connector, demo, assistant

def test_connector_github_code_in_mock_mode(code):
    d = code
    for n in range(1, 4):
        item(d, f"Story {n}", "story", key=f"DDMD-{n}", period_id=d.s1)
    r = post(d, "/connectors", {"name": "Code", "kind": "github_code", "settings": {"repo": "example/learning-portal"}}, user=PM)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    got = post(d, f"/connectors/{sid}/pull", {}, user=PM, status=201).json()
    assert got["mock"] and got["summary"] == "8 pull request(s), 12 commit(s) and 7 branch(es) recorded, 20 naming no story.", got["summary"]
    again = post(d, f"/connectors/{sid}/pull", {}, user=PM, status=201).json()
    assert again["counts"]["unchanged"] == 27       # branches are recorded by default (setting branches=no leaves them out)
    with d.c.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(DiCodeChange).where(DiCodeChange.project_id == d.ws)) == 27
    assert "github_code" in d.client.get(f"{d.base}/connectors").text
    assert post(d, "/connectors", {"name": "Code 2", "kind": "github_code", "settings": {}}, user=PM).status_code == 422


def test_demo_adds_code_naming_the_projects_items_once(code):
    d = code
    a = item(d, "Sign in", "story", period_id=d.s1, assignee=DEV)
    item(d, "Search", "story", period_id=d.s1, assignee="lena")
    from app.delivery.intel import code as code_mod
    from app.models import Workspace
    with d.c.session_factory() as db:
        tenant = db.get(Workspace, d.ws).tenant_id
        assert code_mod.demo(db, tenant, d.ws)["added"] == 20
        db.commit()
        assert code_mod.demo(db, tenant, d.ws)["added"] == 0
        keys = {k for x in db.scalars(select(DiCodeChange).where(DiCodeChange.project_id == d.ws)) for k in x.item_keys}
        assert a["key"] in keys and not any(k.startswith("DDMD-") for k in keys)
    r = insight(d, "code_intelligence", period_id=d.s1)
    assert r["records"] > 0


@pytest.mark.parametrize("q,key", [
    ("what needs my attention today", "insight.developer_workbench"),
    ("which reviews are waiting for me", "insight.developer_workbench"),
    ("show my pull requests and their state", "insight.developer_workbench"),
    ("show the developer workbench", "insight.developer_workbench"),
    ("which stories are done without any code", "insight.code_intelligence"),
    ("show untracked code changes", "insight.code_intelligence"),
    ("which commits name no jira story", "insight.code_intelligence"),
    ("which pull requests are ready to merge", "insight.code_review"),
    ("how long do pull requests wait for review", "insight.code_review"),
    ("which reviews are overdue", "insight.code_review"),
    ("were any pull requests merged without review", "insight.code_review"),
    ("how much technical debt do we have", "insight.tech_debt"),
    ("which debt items should we fix first", "insight.tech_debt"),
    ("where are the hot spots in the code", "insight.tech_debt"),
])
def test_assistant_routes_code_questions(q, key):
    assert routes_to(q) == key, (q, routes_to(q))


def test_existing_questions_keep_their_capability():
    assert routes_to("which tasks are assigned to me?") == "delivery.my_tasks"
    assert routes_to("what is the sonarqube status?") == "quality.code"
