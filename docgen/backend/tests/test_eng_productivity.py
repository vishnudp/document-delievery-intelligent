"""Engineering productivity (app/delivery/intel/eng_productivity.py): each figure on a small data set with hand-computed values, the
principle (process, never a person) in the report and the assistant, teams smaller than 3 refused, and the routing of the questions of
the other engineering insights unchanged."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from app.delivery.models import DiBuild, DiCodeChange, DiIncident, DiPerson, DiQualityMeasure, DiWorkItem, DiWorklog
from app.models import Workspace
from tests.test_delivery_foundation import DEV, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_phases import ph  # noqa: F401  (ph is a fixture)

NOW = datetime.now(timezone.utc).replace(microsecond=0)
KEY = "engineering_productivity"
PRINCIPLE = "These figures describe the process. They are not a measure of any one person, and are not broken down by person."
NAMES = ("zz-alice", "zz-bob", "zz-cara", "zz-dan", "zz-erin")
PERSON_KEYS = {"author", "authors", "person", "people", "assignee", "developer", "developers", "reviewer", "reviewers", "user", "login",
               "committer", "contributor", "member", "members", "display_name", "reporter", "tester"}


def ago(days: float, hours: float = 0) -> datetime:
    return NOW - timedelta(days=days) + timedelta(hours=hours)


@pytest.fixture
def ep(ph):  # noqa: F811
    d = ph
    for m in ("code", "code_review", "tech_debt", "cicd_insights", "productivity"):
        r = d.client.put(f"{d.base}/config/module.{m}.enabled", json={"value": True})
        assert r.status_code == 200, (m, r.text)
    return d


def ins(d, key=KEY, status=200, **params):
    r = d.client.get(f"{d.base}/insights/{key}", params=params, headers={"X-User": DEV})
    assert r.status_code == status, r.text
    return r.json()


def tiles(r) -> dict:
    return {t["key"]: t["value"] for t in r["tiles"]}


def inputs(r, key) -> dict:
    return next(t for t in r["tiles"] if t["key"] == key)["inputs"]


def section(r, key) -> list[dict]:
    return next(s for s in r["sections"] if s["key"] == key)["rows"]


def routes(q: str) -> str:
    from app.assistant.capabilities import CAPABILITIES, load
    load()
    return max(CAPABILITIES.values(), key=lambda c: c.score(q.lower().replace("?", "").replace(".", ""))).key


def keys_in(x) -> set[str]:
    if isinstance(x, dict):
        return set(x) | {k for v in x.values() for k in keys_in(v)}
    if isinstance(x, list):
        return {k for v in x for k in keys_in(v)}
    return set()


def seed(d) -> None:
    with d.c.session_factory() as db:
        tid = db.get(Workspace, d.ws).tenant_id
        base = dict(tenant_id=tid, project_id=d.ws)
        alice, bob, cara, dan, erin = NAMES
        for who, role, team in ((alice, "Developer", "core"), (bob, "Backend engineer", "core"), (cara, "QA engineer", "core"),
                                (dan, "Developer", "solo"), (erin, "Product owner", "")):
            db.add(DiPerson(**base, person=who, display_name=who, role=role, team=team))

        def item(key, kind, status="todo", **kw):
            x = DiWorkItem(**base, key=key, kind=kind, title=kw.pop("title", f"Item {key}"), status=status, **kw)
            db.add(x)
            return x
        s1 = item("ENG-1", "story", "done", done_on=ago(20).date(), assignee=alice)
        item("ENG-2", "story", "done", done_on=ago(5).date(), assignee=bob)
        item("ENG-3", "story", "done", done_on=ago(3).date(), assignee=alice)          # no merged PR
        item("ENG-4", "story", "done", done_on=ago(18).date(), assignee=bob)           # no merged PR
        item("ENG-10", "bug", created_at=ago(20), assignee=alice)
        b11 = item("ENG-11", "bug", created_at=ago(5), assignee=bob)
        item("ENG-12", "bug", created_at=ago(2), custom={"environment": "production"})
        item("ENG-20", "tech_debt", created_at=ago(10))
        item("ENG-21", "task", "done", title="Refactor billing", created_at=ago(12), done_on=ago(2).date())
        db.flush()

        def change(kind, ref, repo="acme/app", **kw):
            db.add(DiCodeChange(**base, kind=kind, ref=ref, repo=repo, **kw))
        change("branch", "feature/ENG-1", item_keys=["ENG-1"], opened_at=ago(25), status="open")
        change("pull_request", "1", item_keys=["ENG-1"], author=alice, status="merged", opened_at=ago(24), first_review_at=ago(24, 4),
               merged_at=ago(23), changes_requested=0, additions=100, deletions=0, paths=["a.py"], services=["web"])
        change("commit", "c2", item_keys=["ENG-2"], author=bob, status="pushed", opened_at=ago(10))
        change("pull_request", "2", item_keys=["ENG-2"], author=bob, status="merged", opened_at=ago(9), first_review_at=ago(9, 30),
               merged_at=ago(7), changes_requested=1, additions=100, deletions=100, paths=["a.py", "b.py"], services=["web", "billing"])
        change("pull_request", "3", repo="acme/api", author=dan, status="merged", opened_at=ago(4), first_review_at=ago(4, 2),
               merged_at=ago(4, 10), changes_requested=2, additions=40, deletions=10, paths=["c.py"], services=["billing"])
        change("pull_request", "4", author=erin, status="merged", opened_at=ago(30), merged_at=ago(27), additions=5, paths=["a.py"])   # before the window

        for n, (pipe, repo, status, days) in enumerate((("build", "acme/app", "succeeded", 20), ("build", "acme/app", "failed", 18),
                                                        ("build", "acme/app", "succeeded", 5), ("build", "acme/app", "failed", 2),
                                                        ("build", "acme/app", "cancelled", 1), ("api", "acme/api", "succeeded", 3))):
            db.add(DiBuild(**base, pipeline=pipe, repo=repo, status=status, started_at=ago(days), duration_s=60, source="manual", source_id=f"b{n}"))
        for who, h in ((alice, 10), (bob, 6), (cara, 4), (erin, 4), (dan, 6)):
            db.add(DiWorklog(**base, item_id=s1.id, person=who, hours=h, on_date=ago(3).date()))
        db.add(DiIncident(**base, key="INC-1", title="Checkout down", environment="production", started_at=ago(4), bug_id=b11.id))
        for metric, value, days in (("code_smells", 120, 10), ("code_smells", 100, 3), ("sqale_index", 300, 3)):
            db.add(DiQualityMeasure(**base, metric=metric, value=value, measured_at=ago(days)))
        db.commit()


def test_figures_against_hand_computed_values(ep):
    d = ep
    seed(d)
    r = ins(d, weeks=4)
    t = tiles(r)
    # development cycle time: ENG-1 branch 25 d ago → PR 1 merged 23 d ago = 2 d; ENG-2 commit 10 d ago → PR 2 merged 7 d ago = 3 d
    assert t["dev_cycle_days"] == 2.5 and inputs(r, "dev_cycle_days")["done_without_merged_pr"] == 2
    # PR cycle: 24, 48 and 10 h → median 24, p75 36; first review 4, 30, 2 h → median 4; review → merge 20, 18, 8 h → median 18
    assert t["pr_cycle_hours"] == 24 and inputs(r, "pr_cycle_hours")["p75_h"] == 36
    assert inputs(r, "pr_cycle_hours")["review_to_merge_h"] == 18 and t["review_wait_hours"] == 4
    # review delays: 1 of 3 reviews after the 24 h of code.review_sla_hours
    assert t["late_review_share"] == 0.333 and inputs(r, "late_review_share")["sla_hours"] == 24
    # rework (a): PR 2 and 3 needed changes, of 3 merged; (b): PR 1 (a.py, PR 4 merged 4 d before) and PR 2 (a.py, PR 1 16 d before):
    # 100 + 200 of 350 lines
    assert t["rework_share"] == 0.667
    assert t["churn_share"] == round(300 / 350, 3) and inputs(r, "churn_share")["prs_churned"] == 2
    # effort: dev 10 + 6 + 6 = 22 h, QA 4 h, other 4 h (product owner) of 30 h
    assert t["dev_effort_share"] == round(22 / 30, 3) and t["qa_effort_share"] == round(4 / 30, 3)
    assert {x["role"]: x["hours"] for x in section(r, "effort")} == {"Development": 22, "Testing and QA": 4, "Other or unknown role": 4}
    # builds: 2 failed of 5 finished (cancelled left out), consistent with CI/CD intelligence's success rate over the same days
    assert t["build_failure_rate"] == 0.4
    cicd = tiles(ins(d, "cicd_intelligence", days=28))
    assert round(1 - cicd["success_rate"], 3) == t["build_failure_rate"]
    assert {(x["pipeline"], x["failure_rate"]) for x in section(r, "pipelines")} == {("build", 0.5), ("api", 0.0)}
    # defects: 3 bugs ÷ 4 stories done × 10; first half 1 bug / 2 stories = 5, second 2 / 2 = 10: rising; escaped: ENG-11 (incident), ENG-12 (environment)
    assert t["defect_introduction"] == 7.5 and t["escaped_defects"] == 2
    trend = {x["figure"]: x for x in section(r, "trend")}
    assert trend["Defects per 10 stories done"]["direction"] == "rising" and trend["Defects per 10 stories done"]["reading"] == "worse"
    assert trend["Wait for first review (median hours)"]["first"] == "4 h" and trend["Wait for first review (median hours)"]["second"] == "16 h"
    # debt: ENG-20 and ENG-21 opened, ENG-21 closed
    assert t["debt_net"] == 1 and inputs(r, "debt_net") == {"opened": 2, "closed": 1}
    debt = section(r, "debt")
    assert sum(x["debt_opened"] for x in debt) == 2 and any(x["code_smells"] == 100 and x["debt_min"] == 300 for x in debt)
    # code review intelligence counts the same median wait over the same days
    assert tiles(ins(d, "code_review", days=28))["first_review_h"] == t["review_wait_hours"]
    # weeks, repositories, services, teams
    weeks = section(r, "weeks")
    assert len(weeks) == 4 and sum(x["prs_opened"] for x in weeks) == 3 and sum(x["bugs"] for x in weeks) == 3
    repos = {x["repo"]: x for x in section(r, "repos")}
    assert repos["acme/app"]["prs_merged"] == 2 and repos["acme/app"]["build_failure"] == 0.5 and repos["acme/api"]["rework"] == 1.0
    assert {x["service"]: x["prs_opened"] for x in section(r, "services")} == {"web": 2, "billing": 2}
    teams = section(r, "teams")
    assert [x["team"] for x in teams] == ["core"] and teams[0]["size"] == 3 and teams[0]["prs_merged"] == 2 and teams[0]["qa_h"] == 4
    assert any("not shown as a group" in n for n in r["notes"])            # solo (1) + no team (1): "other" is too small to show
    # findings and advice: about the process
    text = " ".join(f["statement"] for f in r["findings"])
    assert "Review delay is rising" in text and "Rework is above 30%" in text and "build failure rate is 40%" in text and "Defect introduction is rising" in text
    titles = {p["title"] for p in r["proposals"]}
    assert {"Agree a review rota", "Split large PRs and agree the approach before coding", "Make a red build the team's first job",
            "Strengthen checks before merge"} <= titles
    assert PRINCIPLE in r["notes"] and any("reopened" in n for n in r["notes"])
    assert {o["value"] for o in r["options"]["team"]} == {"", "core"}
    # filters
    api = tiles(ins(d, weeks=4, repo="acme/api"))
    assert api["pr_cycle_hours"] == 10 and api["build_failure_rate"] == 0.0 and api["rework_share"] == 1.0
    core = ins(d, weeks=4, team="core")
    assert tiles(core)["pr_cycle_hours"] == 36 and tiles(core)["dev_effort_share"] == 0.8      # PRs 1 and 2; 16 of 20 h
    ins(d, status=422, weeks=3)

    # the Markdown report and the agent
    md = d.client.get(f"{d.base}/insights/{KEY}/report", params={"weeks": 4}, headers={"X-User": DEV})
    assert md.status_code == 200 and PRINCIPLE in md.text and "| Build failure rate | 40% |" in md.text
    out = post(d, f"/agents/{KEY}/runs", {"params": {"weeks": 4, "propose": True}}, user=DEV, status=201).json()["output"]
    assert {m["key"]: m["value"] for m in out["metrics"]}[f"{KEY}.rework_share"] == 0.667
    assert out["proposals"] and all(not any(n in json.dumps(p) for n in NAMES) for p in out["proposals"])


def test_nothing_is_broken_down_by_person(ep):
    d = ep
    seed(d)
    for params in ({"weeks": 4}, {"weeks": 12}, {"weeks": 4, "team": "core"}, {"weeks": 4, "repo": "acme/app"}):
        r = ins(d, **params)
        assert not keys_in(r) & PERSON_KEYS, (params, keys_in(r) & PERSON_KEYS)
        for s in r["sections"]:
            assert not {c["key"] for c in s["columns"]} & PERSON_KEYS
            assert not any(w in s["title"].lower() for w in ("person", "people", "developer", "author", "individual", "contributor")), s["title"]
        blob = json.dumps(r) + d.client.get(f"{d.base}/insights/{KEY}/report", params=params, headers={"X-User": DEV}).text
        assert not any(n in blob for n in NAMES), params
    # no parameter can ask for a person
    from app.delivery.insights import INSIGHTS
    assert not set(INSIGHTS[KEY].Params.model_fields) & (PERSON_KEYS | {"person", "author"})
    # the guard refuses a section with a person column
    from app.delivery.insights import Col, Report, Section
    from app.delivery.intel.eng_productivity import _process_only
    with pytest.raises(ValueError):
        _process_only(Report(sections=[Section(key="x", title="X", columns=[Col(key="author", label="Author")])]))


def test_a_team_smaller_than_three_is_refused(ep):
    d = ep
    seed(d)
    for team in ("solo", "nobody"):
        r = ins(d, weeks=4, team=team)
        assert not r["tiles"] and not r["sections"] and r["records"] == 0
        assert "smaller than 3" in r["summary"] and any("at least 3" in n for n in r["notes"])
    assert ins(d, weeks=4, team="core")["tiles"]


def test_ranking_questions_get_a_polite_refusal_with_team_figures(ep):
    d = ep
    seed(d)
    from app.assistant import engine
    from app.assistant.capabilities import CAPABILITIES, Ask, load
    load()
    caps = list(CAPABILITIES.values())
    asks = ("Who commits the most?", "Who is the least productive developer?", "Show lines of code per developer.", "Rank the developers.",
            "Rank the developers by commit count", "How many commits per developer?", "Who are the top 5 contributors?",
            "Which engineers are underperforming?", "Which developer is the best?")
    for q in asks:
        assert routes(q) == "engineering.no_ranking", q
        got = engine.plan_routes(caps, q)[0].cap
        assert got is not None and got.key == "engineering.no_ranking", (q, got and got.key)
    tid = None
    with d.c.session_factory() as db:
        tid = db.get(Workspace, d.ws).tenant_id
        a = Ask(db=db, settings=d.c.settings, tenant_id=tid, user=DEV, project_id=d.ws, may=frozenset({"see"}), text=asks[0],
                words=engine.normalise(asks[0]))
        res = CAPABILITIES["engineering.no_ranking"].run(a)
    assert res.outcome == "answered" and "don't rank developers" in res.text and "whole team" in res.text
    assert {r["Figure"] for r in res.rows} >= {"PR cycle time (median)", "Rework (changes asked)", "Build failure rate"}
    assert not any(n in json.dumps(res.rows) + res.text for n in NAMES)
    # with Engineering productivity off: still the refusal, without figures
    assert d.client.put(f"{d.base}/config/module.productivity.enabled", json={"value": False}).status_code == 200
    with d.c.session_factory() as db:
        a = Ask(db=db, settings=d.c.settings, tenant_id=tid, user=DEV, project_id=d.ws, may=frozenset({"see"}), text=asks[1], words=engine.normalise(asks[1]))
        res = CAPABILITIES["engineering.no_ranking"].run(a)
    assert "don't rank developers" in res.text and not res.rows
    # these are not ranking questions
    for q, want in (("Who merged the most recent pull request?", "engineering.no_ranking"), ("Show the hours per person", "engineering.no_ranking")):
        assert routes(q) != want, q


def test_questions_route_to_the_right_insight(ep):
    mine = ("What is our engineering productivity?", "What is our PR cycle time?", "What is the development cycle time?", "How much rework do we have?",
            "Compare development vs QA effort.", "What is our defect introduction rate?", "Show the technical debt trend.",
            "Are code review delays rising?", "Show the process metrics by repository.")
    for q in mine:
        assert routes(q) == f"insight.{KEY}", q
    others = {"insight.cicd_intelligence": ("Which pipelines are failing right now?", "What is our build success rate this month?", "Show the DORA metrics",
                                            "Which builds are flaky?", "What is our change failure rate?"),
              "insight.code_review": ("How long do pull requests wait for review?", "Which pull requests are ready to merge?", "Which reviews are overdue?",
                                      "Show the reviewers' load."),
              "insight.tech_debt": ("How much technical debt do we have?", "Which debt items should we fix first?", "Where are the hot spots in the code?"),
              "insight.code_intelligence": ("Show code churn by module.", "Show untracked code changes."),
              "delivery.estimation": ("Compare our T-shirt sizing against actual development and QA effort for the previous quarter",)}
    for want, qs in others.items():
        for q in qs:
            assert routes(q) == want, (q, routes(q))
    from app.assistant import engine
    from app.assistant.capabilities import CAPABILITIES
    caps = list(CAPABILITIES.values())
    for q in CAPABILITIES[f"insight.{KEY}"].suggestions:
        assert engine.plan_routes(caps, q)[0].cap.key == f"insight.{KEY}", q


def test_without_records_it_says_so(ep):
    r = ins(ep)
    assert r["records"] == 0 and "Nothing to go on" in r["summary"] and PRINCIPLE in r["notes"]
