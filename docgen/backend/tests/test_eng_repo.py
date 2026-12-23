"""Engineering Intelligence A and B (app/delivery/intel/eng_repo.py, app/tools/eng_repos.py): the code connectors of GitHub, GitLab and
Bitbucket with branches and changed files, SonarQube's analysis of pull requests, repository intelligence (evidence ladder, status
mismatches, progress, activity, files, cross-repository work) and the quality gate of open pull requests."""
from __future__ import annotations

import asyncio
from datetime import date, timedelta

import httpx
import pytest
from sqlalchemy import select

from app.delivery.models import DiCodeChange, DiQualityMeasure, DiSecurityFinding
from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_hierarchy import get, period
from tests.test_delivery_phases import ph  # noqa: F401  (ph is a fixture)
from tests.test_intel_code import ago, change, insight, item, routes_to, section, tiles


@pytest.fixture
def eng(ph):  # noqa: F811
    d = ph
    for m in ("code", "code_review", "repository"):
        r = d.client.put(f"{d.base}/config/module.{m}.enabled", json={"value": True})
        assert r.status_code == 200, (m, r.text)
    return d


def connector(d, name, kind, **settings):
    r = post(d, "/connectors", {"name": name, "kind": kind, "settings": settings}, user=PM)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def pull(d, sid):
    return post(d, f"/connectors/{sid}/pull", {}, user=PM, status=201).json()


def changes(d, **q):
    return get(d, "/code/changes?" + "&".join(f"{k}={v}" for k, v in {"limit": 1000, **q}.items()))["changes"]


# ------------------------------------------------------------------ connectors in mock mode

def test_code_connectors_record_prs_commits_branches_and_paths_then_sonarqube_quality(eng):
    d = eng
    sprint = period(d, kind="sprint", name="S50", starts_on="2026-12-07", ends_on="2026-12-20")
    for n in range(1, 16):
        item(d, f"Story {n}", "story", key=f"DDMD-{n}", period_id=sprint, status="in_progress" if n in (13, 15) else "todo")

    gh = connector(d, "GitHub", "github_code", repo="example/learning-portal", branches="yes")
    got = pull(d, gh)
    assert got["mock"] and got["summary"].startswith("8 pull request(s), 12 commit(s) and 7 branch(es) recorded"), got["summary"]
    gl = pull(d, connector(d, "GitLab", "gitlab_code", project="example/learning-api"))
    assert gl["mock"] and gl["summary"].startswith("4 pull request(s), 5 commit(s) and 3 branch(es) recorded"), gl["summary"]
    bb = pull(d, connector(d, "Bitbucket", "bitbucket_code", repo="example/mobile-app"))
    assert bb["mock"] and bb["summary"].startswith("3 pull request(s), 4 commit(s) and 2 branch(es) recorded"), bb["summary"]
    assert pull(d, gh)["counts"]["unchanged"] == 27                       # nothing twice, branches included

    allc = changes(d)
    by = {(x["repo"], x["kind"], x["ref"]): x for x in allc}
    pr = by[("example/learning-portal", "pull_request", "101")]
    assert pr["paths"][0] == "auth/otp.py" and pr["services"] == ["auth", "web"] and pr["source"] == "github"
    mr = by[("example/learning-api", "pull_request", "41")]
    assert mr["source"] == "gitlab" and mr["status"] == "merged" and mr["paths"] and mr["url"].startswith("https://gitlab.com/")
    assert by[("example/mobile-app", "pull_request", "14")]["status"] == "draft" and by[("example/mobile-app", "pull_request", "14")]["source"] == "bitbucket"
    br = by[("example/learning-portal", "branch", "feature/DDMD-15-feedback")]
    assert br["item_keys"] == ["DDMD-15"] and br["opened_at"].startswith("2026-12-18")
    assert ("example/learning-portal", "branch", "main") not in by and ("example/learning-api", "branch", "main") not in by
    assert {x["source"] for x in allc} == {"github", "gitlab", "bitbucket"}

    sq = pull(d, connector(d, "Sonar", "sonarqube_prs", project="learning-portal", repo="example/learning-portal"))
    assert sq["mock"] and sq["summary"] == "5 pull request(s) given their SonarQube analysis, 0 unchanged, 0 not matched.", sq["summary"]
    q = {x["ref"]: x["quality"] for x in changes(d, kind="pull_request") if x["repo"] == "example/learning-portal"}
    assert q["103"]["gate"] == "ERROR" and q["103"]["bugs"] == 2 and q["102"]["gate"] == "OK" and q["104"] is None
    assert pull(d, connector(d, "Sonar 2", "sonarqube_prs", project="learning-portal"))["counts"] == {"unchanged": 5}
    # a later pull of the code host keeps the analysis
    pull(d, gh)
    assert {x["ref"]: x["quality"] for x in changes(d, kind="pull_request") if x["repo"] == "example/learning-portal"}["103"]["gate"] == "ERROR"

    r = insight(d, "repository_intelligence", period_id=sprint)
    rows = {x["key"]: x for x in section(r, "ladder")}
    assert rows["DDMD-15"]["step"] == "commits" and rows["DDMD-15"]["branch"] and not rows["DDMD-15"]["pr_opened"] and not rows["DDMD-15"]["mismatch"]
    assert rows["DDMD-13"]["step"] == "branch" and rows["DDMD-3"]["step"] == "merged"           # merged on GitLab, open on GitHub and Bitbucket
    assert "To do, but code exists" in rows["DDMD-5"]["mismatch"]
    cross = {x["key"]: x for x in section(r, "cross_repo")}
    assert cross["DDMD-3"]["repos"] == ["example/learning-api", "example/learning-portal", "example/mobile-app"]
    assert cross["DDMD-3"]["still_open"] == ["example/learning-portal", "example/mobile-app"] and cross["DDMD-3"]["merge_order"][0].startswith("example/learning-api #41")
    act = {x["repo"]: x for x in section(r, "activity")}
    assert set(act) == {"example/learning-portal", "example/learning-api", "example/mobile-app"} and act["example/learning-api"]["contributors"] == 3
    assert "author" not in act["example/learning-portal"] and section(r, "weekly")
    files = {x["key"]: x for x in section(r, "files")}
    assert files["DDMD-3"]["basis"] == "files" and "auth/otp_service.py" in files["DDMD-3"]["paths"] and files["DDMD-15"]["basis"] == "nothing said"

    g = insight(d, "code_quality_gate", repo="example/learning-portal")
    v = {x["ref"]: x for x in section(g, "pull_requests")}
    assert v["103"]["verdict"] == "hold" and "quality gate failed" in v["103"]["why"] and v["103"]["gate"] == "ERROR"
    assert v["102"]["verdict"] == "ready" and v["102"]["coverage"] == 0.915
    assert tiles(g)["gate_failed"] == 2 and tiles(g)["analysed"] == 1.0


def test_connectors_need_their_settings(eng):
    d = eng
    for kind in ("gitlab_code", "bitbucket_code", "sonarqube_prs"):
        assert post(d, "/connectors", {"name": kind, "kind": kind, "settings": {}}, user=PM).status_code == 422
    text = d.client.get(f"{d.base}/connectors").text
    assert all(k in text for k in ("gitlab_code", "bitbucket_code", "sonarqube_prs"))


# ------------------------------------------------------------------ the ladder, mismatches, progress, cross-repository

def test_ladder_mismatches_progress_and_cross_repo(eng):
    d = eng
    epic = item(d, "Sign-up", "epic")
    a = item(d, "Branch only", "story", period_id=d.s1, status="in_progress", parent_id=epic["id"])
    b = item(d, "Nothing yet", "story", period_id=d.s1, status="in_progress", starts_on="2026-01-05")
    c = item(d, "Done, PR open", "story", period_id=d.s1, status="done")
    e = item(d, "To do with a commit", "story", period_id=d.s1, status="todo")
    f = item(d, "In review, no PR", "story", period_id=d.s1, status="in_review")
    g = item(d, "Done, two repositories", "story", period_id=d.s1, status="done", parent_id=epic["id"])
    item(d, "User guide", "story", period_id=d.s1, requirement_type="documentation")
    change(d, kind="branch", repo="o/r", ref=f"feature/{a['key']}-x", opened_at="2026-01-06T09:00:00Z")
    change(d, kind="pull_request", repo="o/r", ref="1", title=f"{c['key']} c", opened_at="2026-01-07T09:00:00Z")
    change(d, kind="commit", repo="o/r", ref="e1", message=f"{e['key']} start", opened_at="2026-01-07T10:00:00Z", author="lena")
    change(d, kind="commit", repo="o/r", ref="f1", message=f"{f['key']} work", opened_at="2026-01-08T10:00:00Z", author="dev")
    change(d, kind="pull_request", repo="o/s", ref="7", title=f"{g['key']} api", status="merged", opened_at="2026-01-06T09:00:00Z",
           first_review_at="2026-01-06T12:00:00Z", merged_at="2026-01-07T09:00:00Z", approvals=1, paths=["api/a.py", "api/b.py"])
    change(d, kind="pull_request", repo="o/r", ref="2", title=f"{g['key']} web", status="merged", opened_at="2026-01-08T09:00:00Z",
           merged_at="2026-01-09T09:00:00Z", approvals=1, paths=["web/a.tsx", "api/a.py"])

    r = insight(d, "repository_intelligence", period_id=d.s1)
    t = tiles(r)
    assert t["need_code"] == 6 and t["started"] == 5 and t["code_progress"] == 0.167 and t["status_progress"] == 0.286, t
    assert t["mismatches"] == 4 and t["cross_repo"] == 1 and t["repos"] == 2, t
    rows = {x["key"]: x for x in section(r, "ladder")}
    assert rows[a["key"]]["step"] == "branch" and not rows[a["key"]]["mismatch"]
    assert rows[b["key"]]["step"] == "none" and rows[b["key"]]["mismatch"].startswith("In progress for")
    assert rows[c["key"]]["step"] == "pr opened" and rows[c["key"]]["suggested"] == "in_review"
    assert rows[e["key"]]["mismatch"].startswith("To do, but code exists") and rows[e["key"]]["suggested"] == "in_progress"
    assert rows[f["key"]]["mismatch"] == "In review, but no pull request is open"
    assert rows[g["key"]]["step"] == "merged" and rows[g["key"]]["reviewed"] and not rows[g["key"]]["mismatch"]
    assert len(rows) == 6                                                # documentation is left out
    prog = {x["epic"]: x for x in section(r, "progress")}
    sign_up = prog[f"{epic['key']} Sign-up"]
    assert sign_up["need_code"] == 2 and sign_up["merged"] == 1 and sign_up["branch"] == 1 and sign_up["code_progress"] == 0.5
    assert prog["Total"]["stories"] == 7 and prog["Total"]["none"] == 1
    cross = section(r, "cross_repo")[0]
    assert cross["key"] == g["key"] and cross["merge_order"] == ["o/s #7 (2026-01-07)", "o/r #2 (2026-01-09)"] and cross["still_open"] == []
    files = {x["key"]: x for x in section(r, "files")}
    assert files[g["key"]]["paths"][0] == "api/a.py" and files[g["key"]]["files"] == 3 and files[g["key"]]["services"] == ["api", "web"]
    act = {x["repo"]: x for x in section(r, "activity")}
    assert act["o/r"]["commits"] == 2 and act["o/r"]["prs_opened"] == 2 and act["o/r"]["prs_merged"] == 1 and act["o/r"]["contributors"] == 2
    assert any(b["key"] in n["statement"] and n["severity"] == "warning" for n in r["findings"])
    assert {p["title"].split(" ")[0] for p in r["proposals"]} == {"Check", "Link"}

    out = post(d, "/agents/repository_intelligence/runs", {"params": {"period_id": d.s1, "propose": True}}, user=DEV, status=201).json()["output"]
    assert {m["key"]: m["value"] for m in out["metrics"]}["repository_intelligence.mismatches"] == 4 and out["decisions"]
    md = d.client.get(f"{d.base}/insights/repository_intelligence/report", params={"period_id": d.s1})
    assert md.status_code == 200 and "## Status mismatches" in md.text and "## Cross-repository work" in md.text
    only = insight(d, "repository_intelligence", period_id=d.s1, repo="o/s")
    assert tiles(only)["cross_repo"] == 0


def test_with_nothing_recorded_says_how_to_bring_code(eng):
    d = eng
    item(d, "Sign in", "story", period_id=d.s1)
    r = insight(d, "repository_intelligence", period_id=d.s1)
    assert r["records"] == 0 and "GitLab code" in r["notes"][0]
    g = insight(d, "code_quality_gate")
    assert g["records"] == 0 and any("developer's decision" in n for n in g["notes"])


# ------------------------------------------------------------------ quality gate of pull requests

def test_quality_gate_verdict_combines_readiness_sonarqube_and_security(eng):
    d = eng
    k = item(d, "Payments", "story", period_id=d.s1)["key"]
    ok = dict(approvals=1, checks="passed", mergeable=True, first_review_at=ago(5), opened_at=ago(10))
    change(d, ref="1", repo="o/r", title=f"{k} gate fails", services=["web"], quality={"gate": "ERROR", "bugs": 3, "coverage": 40}, **ok)
    change(d, ref="2", repo="o/r", title=f"{k} touches payments", paths=["payments/charge.py"], quality={"gate": "OK"}, **ok)
    change(d, ref="3", repo="o/r", title=f"{k} clean", services=["web"], quality={"gate": "OK", "duplicated_lines_density": "2.5"}, **ok)
    change(d, ref="4", repo="o/r", title=f"{k} no analysis", services=["docs"], **ok)
    change(d, ref="5", repo="o/r", title=f"{k} waiting", services=["web"], opened_at=ago(2))
    change(d, ref="6", repo="o/r", title=f"{k} merged", status="merged", opened_at=ago(30), merged_at=ago(20), quality={"gate": "ERROR"})
    assert post(d, "/code/changes", {"ref": "9", "quality": {"bugs": "many"}}, user=DEV).status_code == 422
    assert post(d, "/code/changes", {"ref": "9", "paths": ["x" * 401]}, user=DEV).status_code == 422
    with d.c.session_factory() as db:
        tenant = db.scalar(select(DiCodeChange.tenant_id).limit(1))
        db.add_all([DiSecurityFinding(tenant_id=tenant, project_id=d.ws, tool="semgrep", category="code", severity="high", identifier="python.sqli",
                                      title="SQL injection", package="payments/db.py", component="", found_on=date.today()),
                    DiSecurityFinding(tenant_id=tenant, project_id=d.ws, tool="semgrep", category="code", severity="low", identifier="style",
                                      package="web/app.ts", component="", found_on=date.today()),
                    DiSecurityFinding(tenant_id=tenant, project_id=d.ws, tool="trivy", severity="critical", identifier="CVE-1", component="web",
                                      status="fixed", found_on=date.today() - timedelta(days=9)),
                    DiQualityMeasure(tenant_id=tenant, project_id=d.ws, metric="duplicated_lines_density", value=4.0, source="sonarqube"),
                    DiQualityMeasure(tenant_id=tenant, project_id=d.ws, metric="sqale_index", value=600, source="sonarqube")])
        db.commit()

    r = insight(d, "code_quality_gate")
    rows = {x["ref"]: x for x in section(r, "pull_requests")}
    assert set(rows) == {"1", "2", "3", "4", "5"}
    assert rows["1"]["verdict"] == "hold" and rows["1"]["why"] == "SonarQube quality gate failed" and rows["1"]["coverage"] == 0.4
    assert rows["2"]["verdict"] == "hold" and "1 open critical/high security finding(s) in payments/db.py" in rows["2"]["why"] and rows["2"]["security"] == 1
    assert rows["3"]["verdict"] == "ready" and rows["3"]["duplication"] == 0.025 and rows["3"]["findings"] == ["low style"]
    assert rows["4"]["verdict"] == "ready, not analysed"
    assert rows["5"]["verdict"] == "hold" and rows["5"]["readiness"] == "waiting for review"
    t = tiles(r)
    assert t["open"] == 5 and t["gate_failed"] == 1 and t["security"] == 1 and t["ready"] == 2 and t["analysed"] == 0.6, t
    assert t["duplication"] == 0.04 and t["debt_hours"] == 10.0
    assert [s for s in section(r, "security") if s["ref"] == "2"][0]["findings"] == ["high python.sqli"]
    assert "developer's decision" in r["summary"] and r["proposals"][0]["title"].startswith("Hold 2 pull request(s)")
    out = post(d, "/agents/code_quality_gate/runs", {"params": {"propose": True}}, user=DEV, status=201).json()["output"]
    assert out["decisions"] and {m["key"]: m["value"] for m in out["metrics"]}["code_quality_gate.gate_failed"] == 1


# ------------------------------------------------------------------ uploads from GitLab and Bitbucket

def test_upload_understands_gitlab_and_bitbucket_files_branches_and_approvals(eng):
    d = eng
    k = item(d, "Sign in", "story", period_id=d.s1)["key"]
    rows = [{"iid": 8, "title": f"{k} api", "author": {"username": "lena"}, "source_branch": f"feature/{k}", "target_branch": "main", "state": "opened",
             "created_at": "2026-01-06T10:00:00Z", "changes": [{"old_path": "api/a.py", "new_path": "api/a.py"}, {"new_path": "api/b.py"}]},
            {"id": 3, "title": f"{k} mobile", "author": {"nickname": "pia", "display_name": "Pia"}, "source": {"branch": {"name": f"feature/{k}-m"}},
             "destination": {"branch": {"name": "main"}}, "state": "DECLINED", "created_on": "2026-01-06T11:00:00Z", "comment_count": 4,
             "participants": [{"user": {"nickname": "dev"}, "role": "REVIEWER", "approved": True}, {"user": {"nickname": "lena"}, "role": "PARTICIPANT", "approved": False}],
             "diffstat": [{"new": {"path": "app/src/x.ts"}, "old": None}], "links": {"html": {"href": "https://bitbucket.org/o/m/pull-requests/3"}}},
            {"hash": "abc1", "message": f"{k} fix", "date": "2026-01-06T08:00:00Z", "author": {"raw": "Lena <l@example.org>"}},
            {"name": f"feature/{k}-x", "commit": {"id": "c0ffee", "committed_date": "2026-01-05T08:00:00Z", "author_name": "Dev"}, "merged": True,
             "web_url": "https://gitlab.com/o/r/-/tree/x"},
            {"name": f"feature/{k}-y", "target": {"hash": "beef", "date": "2026-01-05T09:00:00Z", "author": {"user": {"nickname": "pia"}}}, "type": "branch"}]
    r = post(d, "/code/changes/upload", {"changes": rows, "repo": "o/r", "apply": True}, user=DEV).json()
    assert r["counts"]["new"] == 5 and [x["kind"] for x in r["rows"]] == ["pull_request", "pull_request", "commit", "branch", "branch"], r
    got = {x["ref"]: x for x in changes(d)}
    assert got["8"]["paths"] == ["api/a.py", "api/b.py"] and got["8"]["services"] == ["api"] and got["8"]["files_changed"] == 2
    bb = got["3"]
    assert bb["status"] == "closed" and bb["approvals"] == 1 and bb["reviewers"] == ["dev"] and bb["comments"] == 4 and bb["branch"] == f"feature/{k}-m"
    assert bb["url"].startswith("https://bitbucket.org/") and bb["paths"] == ["app/src/x.ts"] and bb["author"] == "pia"
    assert got["abc1"]["kind"] == "commit" and got["abc1"]["author"] == "Lena"
    assert got[f"feature/{k}-x"]["status"] == "merged" and got[f"feature/{k}-x"]["author"] == "Dev" and got[f"feature/{k}-y"]["author"] == "pia"
    assert post(d, "/code/changes/upload", {"changes": rows, "repo": "o/r", "apply": True}, user=DEV).json()["counts"]["unchanged"] == 5


# ------------------------------------------------------------------ live mode reads only

def _serve(routes: dict[str, object], seen: list):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path))
        for suffix, body in sorted(routes.items(), key=lambda kv: -len(kv[0])):
            if request.url.path.endswith(suffix):
                return httpx.Response(200, json=body)
        return httpx.Response(404, json={})
    return httpx.MockTransport(handler)


def test_live_integrations_only_read_and_answer_in_one_shape():
    from app.tools import eng_repos
    seen: list = []
    gl = eng_repos.GitLabCodeIntegration("https://gitlab.example.org", "t")
    gl.http._transport = _serve({
        "/merge_requests": [{"iid": 5, "title": "DDMD-1 x", "author": {"username": "a"}, "source_branch": "feature/DDMD-1", "target_branch": "main",
                             "state": "merged", "created_at": "2026-12-01T09:00:00Z", "merged_at": "2026-12-02T09:00:00Z", "web_url": "https://g/5",
                             "reviewers": [{"username": "b"}], "user_notes_count": 2}],
        "/merge_requests/5": {"head_pipeline": {"status": "success"}, "detailed_merge_status": "mergeable"},
        "/merge_requests/5/approvals": {"approved_by": [{"user": {"username": "b"}}]},
        "/merge_requests/5/changes": {"changes": [{"new_path": "svc/a.py", "diff": "+x\n+y\n-z"}], "changes_count": "1"},
        "/merge_requests/5/notes": [{"system": True, "created_at": "2026-12-01T09:30:00Z", "author": {"username": "b"}},
                                    {"system": False, "created_at": "2026-12-01T10:00:00Z", "author": {"username": "b"}}],
        "/repository/commits": [{"id": "abc", "message": "DDMD-1 x", "author_name": "A", "committed_date": "2026-12-01T08:00:00Z"}],
        "/repository/branches": [{"name": "feature/DDMD-2", "commit": {"id": "def", "committed_date": "2026-12-03T08:00:00Z"}}]}, seen)
    out = asyncio.run(gl.merge_requests("grp/api", with_commits=True, with_branches=True)).data
    p = out["pulls"][0]
    assert p["merged"] and p["approvals"] == 1 and p["additions"] == 2 and p["deletions"] == 1 and p["checks"] == "passed" and p["mergeable"] is True
    assert p["paths"] == ["svc/a.py"] and p["first_review_at"] == "2026-12-01T10:00:00Z" and out["commits"][0]["sha"] == "abc" and out["branches"][0]["name"] == "feature/DDMD-2"

    bb = eng_repos.BitbucketCodeIntegration("u", "p", "https://bitbucket.example.org/2.0")
    bb.http._transport = _serve({
        "/pullrequests": {"values": [{"id": 3, "title": "DDMD-1 m", "author": {"nickname": "a"}, "state": "OPEN", "created_on": "2026-12-01T09:00:00Z",
                                      "source": {"branch": {"name": "feature/DDMD-1-m"}}, "destination": {"branch": {"name": "main"}}}]},
        "/pullrequests/3": {"participants": [{"user": {"nickname": "b"}, "role": "REVIEWER", "approved": True, "participated_on": "2026-12-01T11:00:00Z"}],
                            "comment_count": 1},
        "/pullrequests/3/diffstat": {"values": [{"new": {"path": "app/x.ts"}, "lines_added": 5, "lines_removed": 1}]},
        "/pullrequests/3/statuses": {"values": [{"state": "INPROGRESS"}]},
        "/commits": {"values": [{"hash": "h1", "message": "DDMD-1", "date": "2026-12-01T08:00:00Z", "author": {"raw": "A <a@x>"}}]},
        "/refs/branches": {"values": [{"name": "feature/DDMD-1-m", "target": {"hash": "h1", "date": "2026-12-01T08:00:00Z"}}]}}, seen)
    out = asyncio.run(bb.pulls("ws/mobile", with_commits=True, with_branches=True)).data
    p = out["pulls"][0]
    assert p["approvals"] == 1 and p["reviewers"] == ["b"] and p["checks"] == "pending" and p["paths"] == ["app/x.ts"] and p["additions"] == 5
    assert out["commits"][0]["author"] == "A" and out["branches"][0]["sha"] == "h1"

    sq = eng_repos.SonarPrIntegration("https://sonar.example.org", "t")
    sq.http._transport = _serve({
        "/api/project_pull_requests/list": {"pullRequests": [{"key": "5", "branch": "feature/DDMD-1", "status": {"qualityGateStatus": "ERROR", "bugs": 2}}]},
        "/api/measures/component": {"component": {"measures": [{"metric": "new_coverage", "period": {"value": "61.5"}}, {"metric": "new_bugs", "value": "2"}]}}}, seen)
    out = asyncio.run(sq.pull_requests("proj")).data
    assert out["pull_requests"][0]["quality"] == {"gate": "ERROR", "bugs": "2", "coverage": "61.5"}
    assert seen and {m for m, _ in seen} == {"GET"}                        # nothing is written to another system


def test_integrations_are_registered_and_their_code_never_writes():
    from app.tools import engineering, mock
    ints = engineering.load()
    assert {"gitlab_code", "bitbucket_code", "sonar_prs"} <= set(ints)
    assert {"gitlab.merge_requests", "bitbucket.pulls", "sonar.pull_requests"} <= set(mock.FIXTURES)
    src = open("app/tools/eng_repos.py").read() + open("app/delivery/intel/eng_repo.py").read()
    for verb in (".post(", ".put(", ".patch(", ".delete(", ".send(", ".query(", ".upload("):
        assert verb not in src, verb


# ------------------------------------------------------------------ modules, demo, assistant

def test_module_off_is_refused(eng):
    d = eng
    item(d, "Sign in", "story", period_id=d.s1)
    assert d.client.put(f"{d.base}/config/module.repository.enabled", json={"value": False}).status_code == 200
    assert d.client.get(f"{d.base}/insights/repository_intelligence", params={"period_id": d.s1}).status_code == 409
    listed = {i["key"]: i for i in get(d, "/insights")["insights"]}
    assert listed["repository_intelligence"]["on"] is False and listed["repository_intelligence"]["group"] == "repository"
    assert listed["code_quality_gate"]["group"] == "review" and listed["code_quality_gate"]["on"] is True
    assert d.client.put(f"{d.base}/config/module.code_review.enabled", json={"value": False}).status_code == 200
    assert d.client.get(f"{d.base}/insights/code_quality_gate").status_code == 409


def test_demo_adds_branches_other_hosts_and_quality_once(eng):
    d = eng
    a = item(d, "Sign in", "story", period_id=d.s1, assignee=DEV)
    item(d, "Search", "story", period_id=d.s1, assignee="lena")
    from app.delivery.intel import code as code_mod
    from app.delivery.intel import eng_repo
    from app.models import Workspace
    with d.c.session_factory() as db:
        tenant = db.get(Workspace, d.ws).tenant_id
        assert eng_repo.demo(db, tenant, d.ws)["added"] == 0                  # needs the code demo first
        code_mod.demo(db, tenant, d.ws)
        got = eng_repo.demo(db, tenant, d.ws)
        assert got["added"] == 28 and got["analysed"] == 5, got
        db.commit()
        assert eng_repo.demo(db, tenant, d.ws)["added"] == 0
        rows = list(db.scalars(select(DiCodeChange).where(DiCodeChange.project_id == d.ws)))
        assert {x.repo for x in rows} == {"example/learning-portal", "example/learning-api", "example/mobile-app"}
        assert any(x.kind == "branch" for x in rows) and not any(k.startswith("DDMD-") for x in rows for k in x.item_keys)
        assert a["key"] in {k for x in rows for k in x.item_keys} and any(x.quality for x in rows) and any(x.paths for x in rows)
    r = insight(d, "repository_intelligence", period_id=d.s1)
    assert r["records"] > 0 and any(x["step"] != "none" for x in section(r, "ladder"))


@pytest.mark.parametrize("q,key", [
    ("has a branch been created for the stories in progress", "insight.repository_intelligence"),
    ("show status mismatches between jira and the code", "insight.repository_intelligence"),
    ("what is the evidence of development progress this sprint", "insight.repository_intelligence"),
    ("show repository activity", "insight.repository_intelligence"),
    ("which files changed for each feature", "insight.repository_intelligence"),
    ("which stories are cross-repo", "insight.repository_intelligence"),
    ("what is the quality gate of the open pull requests", "insight.code_quality_gate"),
    ("which pull requests are safe to merge", "insight.code_quality_gate"),
    ("show the sonarqube analysis of the pull requests", "insight.code_quality_gate"),
    # the questions of the existing code insights keep their answer
    ("which pull requests are ready to merge", "insight.code_review"),
    ("which reviews are overdue", "insight.code_review"),
    ("which stories are done without any code", "insight.code_intelligence"),
    ("show untracked code changes", "insight.code_intelligence"),
    ("which commits name no jira story", "insight.code_intelligence"),
    ("show my pull requests and their state", "insight.developer_workbench"),
    ("what is the sonarqube status?", "quality.code"),
])
def test_assistant_routes_repository_questions(q, key):
    assert routes_to(q) == key, (q, routes_to(q))
