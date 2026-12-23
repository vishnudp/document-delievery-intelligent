"""DevOps and release, Release intelligence (app/delivery/intel/devops_release.py, app/tools/devops_flags.py): the release dossier and its
verdict, the rule-based release notes, the LaunchDarkly connector (mock and live, read only) and the feature flags insight."""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from app.delivery.models import (DiBuild, DiBuildArtifact, DiCodeChange, DiDeployment, DiDeploymentApproval, DiFeatureFlag, DiTestCase, DiTestRun)
from app.docops.models import DocProposal
from app.models import Workspace
from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_phases import ph  # noqa: F401  (ph is a fixture)

NOW = datetime.now(timezone.utc).replace(microsecond=0)


@pytest.fixture
def rel(ph):  # noqa: F811
    d = ph
    for m in ("release_insights", "feature_flags", "environments"):
        r = d.client.put(f"{d.base}/config/module.{m}.enabled", json={"value": True})
        assert r.status_code == 200, (m, r.text)
    with d.c.session_factory() as db:
        d.tenant = db.get(Workspace, d.ws).tenant_id
    return d


def item(d, title, kind, **more):
    return post(d, "/items", {"title": title, "kind": kind, **more}, user=DEV, status=201).json()


def ins(d, key, status=200, **params):
    r = d.client.get(f"{d.base}/insights/{key}", params=params)
    assert r.status_code == status, r.text
    return r.json()


def tiles(rep) -> dict:
    return {t["key"]: t["value"] for t in rep["tiles"]}


def section(rep, key) -> list[dict]:
    return next(s["rows"] for s in rep["sections"] if s["key"] == key)


def add(d, *rows):
    with d.c.session_factory() as db:
        for r in rows:
            r.tenant_id, r.project_id = d.tenant, d.ws
            db.add(r)
        db.commit()
        return [r.id for r in rows]


def dep(env, version, hours_ago, status="succeeded", release_id=None):
    return DiDeployment(environment=env, version=version, status=status, deployed_at=NOW - timedelta(hours=hours_ago), release_id=release_id, created_by="ci")


def connector(d, name, kind, **settings):
    r = post(d, "/connectors", {"name": name, "kind": kind, "settings": settings}, user=PM)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def pull(d, sid):
    return post(d, f"/connectors/{sid}/pull", {}, user=PM, status=201).json()


def routes_to(q: str) -> str:
    from app.assistant.capabilities import CAPABILITIES, load
    load()
    return max(CAPABILITIES.values(), key=lambda c: c.score(q.lower().replace("?", ""))).key


def _release_world(d):
    """R1 with a done story, an open story, a done bug, an open high bug and a done task; code, a build, tests, UAT, deployments, flags."""
    a = item(d, "Sign in with OTP", "story", key="DDMD-3", release_id=d.rel, status="done", assignee="asha", module="auth")
    b = item(d, "New password reset", "story", key="DDMD-5", release_id=d.rel, status="in_progress", assignee="ravi")
    c = item(d, "OTP not resent", "bug", key="DDMD-6", release_id=d.rel, status="done", assignee="meera", priority="medium")
    bug = item(d, "Reset link expires early", "bug", key="DDMD-8", release_id=d.rel, priority="high")
    t = item(d, "Upgrade the SMS library", "task", key="DDMD-9", release_id=d.rel, status="done", assignee="asha")
    item(d, "Not in the release", "story", key="DDMD-20", status="done")
    sha = "abcdef1234567890"
    case_a, case_b, _ = add(d, DiTestCase(key="TC-1", title="Sign in with a code", item_id=a["id"]),
                            DiTestCase(key="TC-2", title="Reset the password", item_id=b["id"], kind="automated"),
                            DiTestCase(key="TC-3", title="Reset link lifetime", item_id=bug["id"]))
    build_id = add(d, DiBuild(pipeline="ci", repo="org/app", branch="main", commit_sha=sha, status="succeeded", source="jenkins", source_id="b-1",
                              started_at=NOW - timedelta(hours=60)))[0]
    add(d, DiCodeChange(kind="pull_request", repo="org/app", ref="12", title="DDMD-3 sign in with OTP", status="merged", item_keys=["DDMD-3"],
                        author="asha", branch="feature/DDMD-3-otp", merged_at=NOW - timedelta(days=3)),
        DiCodeChange(kind="pull_request", repo="org/app", ref="14", title="DDMD-5 reset", status="open", item_keys=["DDMD-5"], author="ravi",
                     branch="feature/DDMD-5-reset"),
        DiCodeChange(kind="pull_request", repo="org/app", ref="15", title="DDMD-5 abandoned", status="closed", item_keys=["DDMD-5"], author="ravi"),
        DiCodeChange(kind="commit", repo="org/app", ref=sha, title="DDMD-3 OTP service", status="pushed", item_keys=["DDMD-3"], author="kiran"),
        DiCodeChange(kind="pull_request", repo="org/app", ref="99", title="DDMD-20 other", status="merged", item_keys=["DDMD-20"], author="zoe"),
        DiBuildArtifact(build_id=build_id, name="registry.example.org/app", version="2.0.0", commit_sha=sha, source="jenkins", source_id="a-1"),
        DiTestRun(case_id=case_a, result="failed", executed_on=date.today() - timedelta(days=2), release_id=d.rel),
        DiTestRun(case_id=case_a, result="passed", executed_on=date.today(), release_id=d.rel),
        DiTestRun(case_id=case_b, result="failed", executed_on=date.today(), source="playwright"),
        dep("staging", "1.9.0", 300), dep("production", "1.9.0", 280), dep("staging", "2.0.0", 50, release_id=d.rel),
        DiDeploymentApproval(release_id=d.rel, environment="production", version="2.0.0", status="requested", requested_by="pia"),
        DiFeatureFlag(key="ddmd-3-otp", environment="staging", on=True, rollout=1.0, item_keys=["DDMD-3"]),
        DiFeatureFlag(key="ddmd-3-otp", environment="production", on=True, rollout=0.25, item_keys=["DDMD-3"]),
        DiFeatureFlag(key="ddmd-5-reset", environment="staging", on=True, rollout=1.0, item_keys=["DDMD-5"]),
        DiFeatureFlag(key="ddmd-5-reset", environment="production", on=False, rollout=0.0, item_keys=["DDMD-5"]),
        DocProposal(workspace_id=d.ws, run_id="r1", trigger="pull_request", source_ref="org/app#12", title="Update the API for OTP", fingerprint="f1",
                    impact={"apis": [{"api": "POST /api/otp", "change": "added"}]}))
    assert post(d, f"/releases/{d.rel}/uat", {"stakeholder": "client.owner"}, user=PM).status_code == 201
    return a, b, c, bug, t


# ------------------------------------------------------------------ the dossier and its verdict

def test_release_dossier_collects_the_release_and_says_why_it_is_not_ready(rel):
    d = rel
    a, b, c, bug, t = _release_world(d)
    rep = ins(d, "release_dossier")
    assert rep["scope"]["release"] == "R1" and rep["scope"]["environment"] == "production" and rep["scope"]["version"] == "2.0.0"
    tl = tiles(rep)
    assert tl["verdict"] == "not ready" and tl["done_share"] == 0.6 and tl["prs_merged"] == 1 and tl["test_pass_rate"] == 0.5
    assert tl["uat_approved"] == 0 and tl["dark_launches"] == 1
    scope = {r["kind"]: r for r in section(rep, "scope")}
    assert scope["story"]["done"] == 1 and scope["story"]["progress"] == 1 and scope["bug"]["items"] == 2 and scope["task"]["done"] == 1
    items = {r["key"]: r for r in section(rep, "items")}
    assert set(items) == {"DDMD-3", "DDMD-5", "DDMD-6", "DDMD-8", "DDMD-9"} and items["DDMD-3"]["done"] == "yes" and items["DDMD-5"]["assignee"] == "ravi"
    code = {(r["kind"], r["ref"]): r for r in section(rep, "code")}
    assert set(code) == {("pull request", "12"), ("pull request", "14"), ("commit", "abcdef123456")}           # closed and other releases left out
    assert code[("pull request", "14")]["merged"] == "no" and code[("pull request", "12")]["items"] == ["DDMD-3"]
    assert [r["status"] for r in section(rep, "builds")] == ["succeeded"] and section(rep, "artifacts")[0]["version"] == "2.0.0"
    tests = {r["kind"]: r for r in section(rep, "tests")}
    assert (tests["manual"]["passed"], tests["automated"]["failed"], tests["not run"]["cases"]) == (1, 1, 1)
    assert [r["case"] for r in section(rep, "failing")] == ["TC-2"]
    assert [(r["stakeholder"], r["status"]) for r in section(rep, "uat")] == [("client.owner", "pending")]
    envs = {r["environment"]: r for r in section(rep, "environments")}
    assert envs["staging"]["succeeded"] == "yes" and envs["staging"]["role"] == "before the target" and envs["production"]["role"] == "target"
    assert section(rep, "approvals")[0]["status"] == "requested"
    flags = {r["flag"]: r for r in section(rep, "flags")}
    assert flags["ddmd-5-reset"]["dark"] == "yes" and flags["ddmd-3-otp"]["dark"] == "no" and flags["ddmd-3-otp"]["target"] == "on 25%"
    problems = " ".join(f["statement"] for f in rep["findings"] if f["severity"] == "problem")
    for words in ("org/app#14", "Test TC-2", "UAT of client.owner is pending", "Gate not met: Open critical or high defects",
                  "deployment approval for production is requested"):
        assert words in problems, words
    assert "staging" not in problems                                  # the release did succeed in the environment before production
    assert any("DDMD-5 is a dark launch" in f["statement"] for f in rep["findings"])
    titles = [p["title"] for p in rep["proposals"]]
    assert any(x.startswith("Finish or move") for x in titles) and any("switch on the flags" in x for x in titles) and any("UAT" in x for x in titles)
    notes = {r["part"] for r in section(rep, "release_notes")}
    assert {"New feature", "Fix", "Improvement", "Known issue", "Feature flag"} <= notes
    assert any("Release intelligence" in n for n in rep["notes"])

    # another target: staging, whose environment before it (uat) has no deployment of the release
    st = ins(d, "release_dossier", environment="staging", release_id=d.rel)
    assert st["scope"]["environment"] == "staging" and any("no successful deployment in uat" in f["statement"] for f in st["findings"])
    ins(d, "release_dossier", status=404, release_id=d.s1)
    md = d.client.get(f"{d.base}/insights/release_dossier/report")
    assert md.status_code == 200 and "## Feature flags" in md.text and "| Verdict | not ready |" in md.text
    out = post(d, "/agents/release_dossier/runs", {"params": {"release_id": d.rel, "propose": True}}, user=DEV, status=201).json()["output"]
    assert out["decisions"]


def test_dossier_is_ready_when_nothing_stands_against_it(rel):
    d = rel
    for k in ("qa.gate_require_uat", "qa.gate_require_staging"):
        d.client.put(f"{d.base}/config/{k}", json={"value": False})
    s = item(d, "Profile", "story", release_id=d.rel, status="done")
    cid = add(d, DiTestCase(key="TC-9", title="Profile shows", item_id=s["id"]))[0]
    add(d, DiTestRun(case_id=cid, result="passed", executed_on=date.today(), release_id=d.rel), dep("staging", "3.0.0", 5, release_id=d.rel))
    rep = ins(d, "release_dossier")
    assert tiles(rep)["verdict"] == "ready", [f["statement"] for f in rep["findings"]]
    assert not [f for f in rep["findings"] if f["severity"] == "problem"] and rep["summary"].startswith("R1 for production: ready.")


# ------------------------------------------------------------------ release notes

def test_release_notes_markdown_is_written_by_rule(rel):
    d = rel
    _release_world(d)
    r = d.client.get(f"{d.base}/releases/{d.rel}/notes.md")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/markdown") and "release-notes-r1.md" in r.headers["content-disposition"]
    md = r.text
    assert md.startswith("# Release notes: R1") and "nothing here is written by a model" in md
    feats = md.split("## New features")[1].split("## Fixes")[0]
    assert "**DDMD-3** Sign in with OTP (auth)" in feats and "DDMD-5" not in feats and "DDMD-20" not in feats
    assert "**DDMD-6** OTP not resent" in md.split("## Fixes")[1].split("## Improvements")[0]
    assert "**DDMD-9** Upgrade the SMS library" in md.split("## Improvements")[1].split("## Known issues")[0]
    assert "| DDMD-8 | Reset link expires early | high | to do |" in md
    assert "## Not finished" in md and "| DDMD-5 | story | New password reset | in progress |" in md
    assert "## API changes" in md and "`POST /api/otp`" in md and "org/app#12" in md
    assert "| ddmd-5-reset | DDMD-5 |" in md and "Dark launch in production: DDMD-5 (flag ddmd-5-reset)" in md
    assert "| staging | 2.0.0 | succeeded |" in md and "Deploy 2.0.0 to production" in md and "latest: requested by pia" in md
    assert "| staging | 2.0.0 | succeeded | 1.9.0 |" in md                       # the rollback target of Release intelligence
    assert "3 contributor(s)" in md                                         # asha, meera (done items), kiran (commit); not ravi or zoe
    assert d.client.get(f"{d.base}/releases/{d.s1}/notes.md").status_code == 404
    assert d.client.get(f"{d.base}/releases/{d.rel}/notes.md", params={"environment": "staging"}).text.count("target environment staging") == 1


# ------------------------------------------------------------------ LaunchDarkly connector and feature flags

def _flags_world(d):
    for n, status in ((2, "done"), (3, "done"), (5, "in_progress"), (7, "done"), (9, "todo"), (11, "in_progress"), (13, "todo")):
        item(d, f"Story {n}", "story", key=f"DDMD-{n}", release_id=d.rel if n in (3, 5) else None, status=status)


def test_launchdarkly_mock_pull_records_flags_once_and_marks_removed(rel, monkeypatch):
    d = rel
    _flags_world(d)
    sid = connector(d, "LaunchDarkly", "launchdarkly", project_key="default")
    got = pull(d, sid)
    assert got["mock"] and got["summary"] == "8 flag(s) in 5 environment(s): 40 new, 0 changed, 0 unchanged, 0 removed upstream.", got["summary"]
    assert pull(d, sid)["counts"] == {"unchanged": 40}                    # nothing twice
    with d.c.session_factory() as db:
        rows = {(f.key, f.environment): f for f in db.scalars(select(DiFeatureFlag).where(DiFeatureFlag.project_id == d.ws))}
    assert {e for _, e in rows} == {"dev", "qa", "uat", "staging", "production"}       # development → dev (the one environment of that kind)
    f = rows[("ddmd-3-otp-sign-in", "production")]
    assert f.item_keys == ["DDMD-3"] and f.rollout == 0.25 and f.on and f.source == "launchdarkly" and "launchdarkly:default" in f.tags
    assert rows[("dark-mode", "production")].item_keys == [] and rows[("dark-mode", "production")].temporary is False

    from app.tools import devops_flags
    monkeypatch.setattr(devops_flags, "DEMO_FLAGS", [x for x in devops_flags.DEMO_FLAGS if x[0] != "ddmd-13-accessibility-mode"])
    got = pull(d, sid)
    assert got["counts"] == {"unchanged": 35, "removed": 5}, got
    with d.c.session_factory() as db:
        gone = list(db.scalars(select(DiFeatureFlag).where(DiFeatureFlag.project_id == d.ws, DiFeatureFlag.key == "ddmd-13-accessibility-mode")))
    assert len(gone) == 5 and all(not g.on and "removed-upstream" in g.tags for g in gone)
    assert pull(d, sid)["counts"] == {"unchanged": 35}
    rep = ins(d, "feature_flags")
    assert tiles(rep)["flags"] == 7 and any("removed-upstream" in n for n in rep["notes"])

    # an environments setting reads and maps only those environments
    sid2 = connector(d, "LD prod", "launchdarkly", project_key="default", environments="live=production")
    got = pull(d, sid2)
    assert got["counts"]["new"] == 7 and "removed" not in got["counts"]
    with d.c.session_factory() as db:
        assert db.scalar(select(DiFeatureFlag).where(DiFeatureFlag.project_id == d.ws, DiFeatureFlag.environment == "live").limit(1)) is not None
    assert post(d, "/connectors", {"name": "x", "kind": "launchdarkly", "settings": {}}, user=PM).status_code == 422


def test_feature_flags_figures(rel):
    d = rel
    _flags_world(d)
    pull(d, connector(d, "LaunchDarkly", "launchdarkly", project_key="default"))
    rep = ins(d, "feature_flags")
    t = tiles(rep)
    assert (t["flags"], t["stale"], t["inconsistent"], t["no_story"], t["recent"]) == (8, 1, 1, 1, 5), t
    m = {r["flag"]: r for r in section(rep, "matrix")}
    cols = {c["label"]: c["key"] for c in next(s for s in rep["sections"] if s["key"] == "matrix")["columns"]}
    assert [c for c in cols if c in ("dev", "qa", "uat", "staging", "production")] == ["dev", "qa", "uat", "staging", "production"]
    assert m["ddmd-3-otp-sign-in"][cols["production"]] == "on 25%" and m["ddmd-9-payment-gateway"][cols["uat"]] == "off"
    st = section(rep, "stale")
    assert [r["flag"] for r in st] == ["ddmd-2-new-profile-page"] and "on at 100% in production for 60 days" in st[0]["why"]
    inc = section(rep, "inconsistent")
    assert [(r["flag"], r["off_in"]) for r in inc] == [("ddmd-11-audit-export", ["staging"])]
    assert {r["flag"] for r in section(rep, "done")} == {"ddmd-2-new-profile-page", "ddmd-3-otp-sign-in", "ddmd-7-document-upload"}
    assert [r["flag"] for r in section(rep, "no_story")] == ["dark-mode"]
    assert {r["flag"] for r in section(rep, "recent")} == {"ddmd-3-otp-sign-in", "ddmd-5-password-reset-v2", "ddmd-7-document-upload",
                                                            "ddmd-9-payment-gateway", "ddmd-11-audit-export"}
    titles = [p["title"] for p in rep["proposals"]]
    assert titles == ["Remove 1 stale feature flag(s)", "Plan the removal of 3 flag(s) whose items are done", "Link 1 feature flag(s) to their stories"]
    assert tiles(ins(d, "feature_flags", days_stale=61))["stale"] == 0
    d.client.put(f"{d.base}/config/flags.stale_days", json={"value": 90})
    assert tiles(ins(d, "feature_flags"))["stale"] == 0 and ins(d, "feature_flags")["scope"]["stale_days"] == 90
    # the dossier sees the flags of the release's stories: DDMD-5's flag is off in production
    dos = ins(d, "release_dossier")
    assert tiles(dos)["dark_launches"] == 1 and {r["flag"] for r in section(dos, "flags")} == {"ddmd-3-otp-sign-in", "ddmd-5-password-reset-v2"}


def test_feature_flags_without_records_say_how_to_connect(rel):
    rep = ins(rel, "feature_flags")
    assert rep["records"] == 0 and "LaunchDarkly connector" in rep["summary"]


# ------------------------------------------------------------------ live LaunchDarkly reads only

def _ld_flag(n: int, **more) -> dict:
    return {"key": f"flag-{n}", "name": f"Flag {n}", "tags": [], "temporary": True, "creationDate": 1765000000000,
            "variations": [{"value": True}, {"value": False}],
            "environments": {"production": {"on": True, "lastModified": 1766000000000, "offVariation": 1, "fallthrough": {"variation": 0}}}, **more}


def test_live_launchdarkly_only_reads_pages_and_works_out_rollout():
    from app.tools import devops_flags
    seen: list = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, dict(request.url.params.multi_items()) | {"env": request.url.params.get_list("env")},
                     request.headers.get("authorization")))
        offset = int(request.url.params.get("offset", 0))
        if offset == 0:
            items = [_ld_flag(n) for n in range(50)]
            items[0] = _ld_flag(0, key="DDMD-3_otp", description="for DDMD-4",
                                environments={"production": {"on": True, "lastModified": 1766000000000, "offVariation": 1,
                                                             "fallthrough": {"rollout": {"variations": [{"variation": 0, "weight": 25000}, {"variation": 1, "weight": 75000}]}}},
                                              "staging": {"on": False, "offVariation": 1, "fallthrough": {"variation": 0}}})
            return httpx.Response(200, json={"items": items, "totalCount": 53, "_links": {"next": {"href": "/api/v2/flags/web?offset=50"}}})
        return httpx.Response(200, json={"items": [_ld_flag(n) for n in range(50, 53)], "totalCount": 53, "_links": {}})

    ld = devops_flags.LaunchDarklyIntegration("api-token", "https://ld.example.org")
    ld.http._transport = httpx.MockTransport(handler)
    out = asyncio.run(ld.flags("web", ["production", "staging"])).data
    assert len(out["flags"]) == 53 and not out["truncated"] and out["total"] == 53
    f = out["flags"][0]
    assert f["environments"]["production"] == {"on": True, "rollout": 0.25, "changed_at": "2025-12-17T19:33:20+00:00"}
    assert f["environments"]["staging"]["rollout"] == 0.0 and f["created_at"].startswith("2025-12-06")
    assert out["flags"][5]["environments"]["production"]["rollout"] == 1.0
    assert [s[2]["offset"] for s in seen] == ["0", "50"] and all(s[2]["summary"] == "0" and s[2]["env"] == ["production", "staging"] for s in seen)
    assert {s[0] for s in seen} == {"GET"} and all(s[1] == "/api/v2/flags/web" and s[3] == "api-token" for s in seen)

    # more than 100 flags: two pages only, and the answer says it was cut
    def many(request: httpx.Request) -> httpx.Response:
        o = int(request.url.params.get("offset", 0))
        return httpx.Response(200, json={"items": [_ld_flag(o + n) for n in range(50)], "totalCount": 150, "_links": {"next": {"href": "x"}}})
    ld.http._transport = httpx.MockTransport(many)
    out = asyncio.run(ld.flags("web")).data
    assert len(out["flags"]) == 100 and out["truncated"]


def test_integration_is_registered_and_never_writes():
    from app.tools import engineering, mock
    assert "launchdarkly" in engineering.load() and "launchdarkly.flags" in mock.FIXTURES
    src = open("app/tools/devops_flags.py").read() + open("app/delivery/intel/devops_release.py").read()
    for verb in (".post(", ".put(", ".patch(", ".delete(", ".send(", ".query(", ".upload("):
        assert verb not in src, verb


def test_untruncated_pull_of_another_project_leaves_flags_alone(rel):
    from app.delivery.intel import devops_release as dr
    d = rel

    class Src:
        id, defaults = "s", {"connector": {"project_key": "a"}}
    flag = {"key": "x-1", "environments": {"production": {"on": True, "rollout": 1}}}
    with d.c.session_factory() as db:
        assert dr._flags_apply(db, d.tenant, d.ws, "t", Src(), {"project_key": "a", "flags": [flag]}, True)["counts"] == {"new": 1}
        Src.defaults = {"connector": {"project_key": "b"}}
        assert dr._flags_apply(db, d.tenant, d.ws, "t", Src(), {"project_key": "b", "flags": []}, True)["counts"] == {}
        assert dr._flags_apply(db, d.tenant, d.ws, "t", Src(), {"project_key": "a", "flags": [], "truncated": True}, True)["counts"] == {}
        db.commit()
        assert db.scalar(select(DiFeatureFlag).where(DiFeatureFlag.project_id == d.ws)).on


# ------------------------------------------------------------------ modules, demo, assistant

def test_modules_must_be_on(rel):
    d = rel
    item(d, "One", "story", release_id=d.rel)
    assert d.client.put(f"{d.base}/config/module.feature_flags.enabled", json={"value": False}).status_code == 200
    assert d.client.get(f"{d.base}/insights/feature_flags").status_code == 409
    assert d.client.get(f"{d.base}/insights/release_dossier").status_code == 200
    assert d.client.put(f"{d.base}/config/module.release_insights.enabled", json={"value": False}).status_code == 200
    assert d.client.get(f"{d.base}/insights/release_dossier").status_code == 409
    assert d.client.get(f"{d.base}/releases/{d.rel}/notes.md").status_code == 409
    listed = {i["key"]: i for i in d.client.get(f"{d.base}/insights").json()["insights"]}
    assert listed["release_dossier"]["group"] == "release" and listed["release_dossier"]["tab"] == "devops" and listed["feature_flags"]["order"] == 50


def test_demo_adds_flags_uat_and_tests_once(rel):
    d = rel
    a = item(d, "Sign in", "story", release_id=d.rel)
    item(d, "Search", "story")
    from app.delivery.intel import devops_release as dr
    with d.c.session_factory() as db:
        got = dr.demo(db, d.tenant, d.ws)
        assert got == {"flags": 40, "uat": 2, "tests": 1}, got          # one test per item of the release (at most 3)
        db.commit()
        assert dr.demo(db, d.tenant, d.ws) == {"flags": 0, "uat": 0, "tests": 0}
        keys = {k for f in db.scalars(select(DiFeatureFlag).where(DiFeatureFlag.project_id == d.ws)) for k in f.item_keys}
    assert a["key"] in keys
    rep = ins(d, "release_dossier")
    assert rep["records"] > 0 and section(rep, "uat") and section(rep, "flags")


@pytest.mark.parametrize("q,key", [
    ("Show the release dossier", "insight.release_dossier"),
    ("Is the release ready to deploy?", "insight.release_dossier"),
    ("What is in this release?", "insight.release_dossier"),
    ("Write the release notes for the release", "insight.release_dossier"),
    ("Which stories are dark launched?", "insight.release_dossier"),
    ("Show the deployment readiness", "insight.release_dossier"),
    ("Which feature flags are stale?", "insight.feature_flags"),
    ("Show the feature flags by environment", "insight.feature_flags"),
    ("Which flags are on in production but off in staging?", "insight.feature_flags"),
    ("What changed in LaunchDarkly this week?", "insight.feature_flags"),
    # existing questions keep their answer
    ("Is this release ready?", "release.readiness"),
    ("Check release readiness.", "release.readiness"),
    ("Which releases are ready for UAT?", "release.plan"),
    ("What is the change impact of this release?", "insight.release_intelligence"),
    ("What would we roll back to if the release fails?", "insight.release_intelligence"),
    ("How risky is this release?", "insight.release_intelligence"),
    ("Share the release notes", "pipeline.document"),
    ("Which defects are blocking release?", "qa.blocking_defects"),
    ("Deploy this release to production.", "release.deploy"),
])
def test_assistant_routes_release_and_flag_questions(q, key):
    assert routes_to(q) == key, (q, routes_to(q))
