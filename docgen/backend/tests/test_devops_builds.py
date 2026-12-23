"""Build intelligence (app/delivery/intel/devops_builds.py, app/tools/devops_registry.py): the connector Container registry, artifacts
recorded by hand, by upload and from CI runs, the insight's chain build → commit → pull request → story and artifact → deployment,
module and permission checks, live registry reads (GET only) and the assistant's routing."""
from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select

from app.delivery.models import DiBuild, DiBuildArtifact, DiDeployment
from app.models import Workspace
from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_hierarchy import get, period
from tests.test_delivery_phases import QA, ph  # noqa: F401  (ph is a fixture)
from tests.test_intel_code import insight, item, routes_to, section, tiles

NOW = datetime.now(timezone.utc).replace(microsecond=0)
VIEWER = "client.owner"          # product reviewer: may look, may not record


@pytest.fixture
def bi(ph):  # noqa: F811
    d = ph
    for m in ("code", "cicd_insights", "builds"):
        r = d.client.put(f"{d.base}/config/module.{m}.enabled", json={"value": True})
        assert r.status_code == 200, (m, r.text)
    return d


def connector(d, name, kind, **settings):
    r = post(d, "/connectors", {"name": name, "kind": kind, "settings": settings}, user=PM)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def pull(d, sid):
    return post(d, f"/connectors/{sid}/pull", {}, user=PM, status=201).json()


def build(d, sha, branch="main", days=6, pipeline="api-image", status="succeeded"):
    body = {"pipeline": pipeline, "status": status, "branch": branch, "commit_sha": sha, "repo": "example/learning-portal",
            "started_at": (NOW - timedelta(days=days, minutes=12)).isoformat(), "duration_s": 600}
    return post(d, "/builds", body, user=QA, status=201).json()


def artifacts(d, **q):
    return get(d, "/builds/artifacts?" + "&".join(f"{k}={v}" for k, v in q.items()))["artifacts"]


def tenant(d) -> str:
    with d.c.session_factory() as db:
        return db.get(Workspace, d.ws).tenant_id


def deploy(d, environment, days, **fields):
    with d.c.session_factory() as db:
        x = DiDeployment(tenant_id=tenant(d), project_id=d.ws, environment=environment, deployed_at=NOW - timedelta(days=days), source="test",
                         status=fields.pop("status", "succeeded"), **fields)
        db.add(x)
        db.commit()
        return x.id


def stories(d):
    sprint = period(d, kind="sprint", name="S50", starts_on="2026-12-07", ends_on="2026-12-20")
    for n in range(1, 16):
        item(d, f"Story {n}", "story", key=f"DDMD-{n}", period_id=sprint)


# ------------------------------------------------------------------ the connector, in mock mode

def test_registry_connector_records_images_once_and_links_them_to_builds(bi):
    from app.tools.devops_registry import full_sha
    d = bi
    stories(d)
    pull(d, connector(d, "GitHub", "github_code", repo="example/learning-portal"))
    b = build(d, full_sha("d4e0b77"), branch="feature/DDMD-5-progress-api", days=6)

    sid = connector(d, "Registry", "docker_registry", repository="learning/api")
    got = pull(d, sid)
    assert got["mock"] and got["summary"].startswith("3 image(s) of learning/api read: 3 new, 0 changed, 0 unchanged; 1 linked to a build"), got["summary"]
    again = pull(d, sid)
    assert again["counts"]["new"] == 0 and again["counts"]["unchanged"] == 3            # nothing twice
    web = pull(d, connector(d, "Web images", "docker_registry", repository="learning/web", service="portal-web"))
    assert web["counts"]["new"] == 4 and "without a commit label" in web["summary"] and web["notes"]

    rows = artifacts(d, service="api")
    assert len(rows) == 3 and {a["version"] for a in rows} == {"1.4.0", "1.4.1", "1.5.0"} and rows[0]["version"] == "1.5.0"
    one = artifacts(d, commit="d4e0b77")
    assert len(one) == 1 and one[0]["build"]["id"] == b["id"] and one[0]["digest"].startswith("sha256:") and one[0]["source"] == "docker_registry"
    assert one[0]["name"] == "registry.example.invalid/learning/api" and one[0]["repo"] == "example/learning-portal"
    assert {a["service"] for a in artifacts(d)} == {"api", "portal-web"}
    with d.c.session_factory() as db:
        assert db.query(DiBuildArtifact).filter(DiBuildArtifact.project_id == d.ws).count() == 7

    # the build of 1.4.0's commit comes later: the next pull links it, and still nothing twice
    late = build(d, full_sha("a1c9e02")[:12], days=25)
    third = pull(d, sid)
    assert third["counts"] == {"new": 0, "changed": 1, "unchanged": 2, "error": 0}, third
    assert artifacts(d, commit="a1c9e02")[0]["build"]["id"] == late["id"]


def test_connector_needs_a_repository_and_is_listed(bi):
    d = bi
    assert post(d, "/connectors", {"name": "r", "kind": "docker_registry", "settings": {}}, user=PM).status_code == 422
    kinds = d.client.get(f"{d.base}/connectors").json()["kinds"]
    assert "docker_registry" in str(kinds)


# ------------------------------------------------------------------ the insight: build → commit → PR → story; artifact → deployment

def test_insight_maps_builds_to_stories_and_artifacts_to_deployments(bi):
    from app.tools.devops_registry import full_sha
    d = bi
    stories(d)
    pull(d, connector(d, "GitHub", "github_code", repo="example/learning-portal"))
    b5 = build(d, full_sha("d4e0b77"), branch="feature/DDMD-5-progress-api", days=6)
    build(d, full_sha("b27f1d4"), days=13)
    build(d, "", pipeline="nightly", days=2)                                       # no commit: untraceable
    build(d, "9999999abcdef", days=3, pipeline="hotfix")                           # a commit no code record knows
    pull(d, connector(d, "Registry", "docker_registry", repository="learning/api"))

    dep_now = deploy(d, "production", 2, service="api", artifact="learning/api:1.5.0")                    # name without the registry host
    deploy(d, "staging", 4, service="api", version="1.4.1")                                               # by service and version
    deploy(d, "production", 5, service="api", artifact="registry.example.invalid/learning/api:1.4.1")     # earlier production
    rogue = deploy(d, "production", 1, service="search", artifact="registry.example.invalid/learning/search:7.0.0")  # no build anywhere

    r = insight(d, "build_intelligence", days=30)
    t = tiles(r)
    assert t["builds"] == 4 and t["with_commit"] == 0.75 and t["to_story"] == 0.667, t
    assert t["artifacts"] == 3 and t["artifacts_with_build"] == 0.667 and t["never_deployed"] == 1 and t["unknown_provenance"] == 1, t
    hist = {x["commit"]: x for x in section(r, "history")}
    h5 = hist[full_sha("d4e0b77")[:12]]
    assert h5["stories"] == ["DDMD-5"] and h5["prs"] == ["learning-portal #102"] and h5["artifacts"] == ["registry.example.invalid/learning/api:1.5.0"]
    assert "commit" in h5["basis"] and "branch" in h5["basis"] and h5["minutes"] == 10.0
    h2 = hist[full_sha("b27f1d4")[:12]]
    assert h2["stories"] == ["DDMD-2"] and h2["prs"] == ["learning-portal #104"] and h2["basis"] == "commit, stories of the commit"
    assert hist["9999999abcde"]["stories"] == [] and hist["9999999abcde"]["basis"] == "no record of this commit"
    assert [x["pipeline"] for x in section(r, "untraceable")] == ["nightly"]

    arts = {x["version"]: x for x in section(r, "artifacts")}
    assert arts["1.5.0"]["deployed_now"] == ["production"] and arts["1.5.0"]["stories"] == ["DDMD-5"] and arts["1.5.0"]["build"] == "api-image (succeeded)"
    assert arts["1.4.1"]["deployed_now"] == ["staging"] and arts["1.4.1"]["deployments"] == 2
    assert arts["1.4.0"]["deployments"] == 0 and arts["1.4.0"]["build"] == "" and arts["1.4.0"]["stories"] == ["DDMD-2"]   # from its commit record
    latest = {x["service"]: x for x in section(r, "latest")}
    assert latest["api"]["version"] == "1.5.0" and latest["api"]["production"] == "1.5.0" and latest["api"]["behind"] is False
    assert [x["version"] for x in section(r, "never_deployed")] == ["1.4.0"]
    unk = section(r, "unknown_provenance")
    assert len(unk) == 1 and unk[0]["service"] == "search" and unk[0]["why"] == "no recorded artifact or build matches it"
    assert any(f["severity"] == "problem" and "no known build" in f["statement"] and f["ref"] == f"deployment:{rogue}" for f in r["findings"])
    svc = {x["service"]: x for x in section(r, "services")}
    assert svc["api"]["builds"] == 2 and svc["api"]["with_artifact"] == 2 and svc["api"]["latest"] == "1.5.0"
    assert dep_now and b5

    only = insight(d, "build_intelligence", service="api")
    assert tiles(only)["builds"] == 2 and tiles(only)["unknown_provenance"] == 0
    md = d.client.get(f"{d.base}/insights/build_intelligence/report")
    assert md.status_code == 200 and "Build history" in md.text and "Deployments of unknown provenance" in md.text

    # the agent proposes the advice
    from app.delivery import insights
    ins = insights.INSIGHTS["build_intelligence"]
    with d.c.session_factory() as db:
        rep = insights.run(ins, insights.Ctx(db, d.c.settings, tenant(d), d.ws, "test"), {})
        res = insights.to_result(ins, rep, propose=True)
    titles = {p.title for p in res.proposals}
    assert "A production deployment has an artifact with no known build" in titles and "Record the commit of every build" in titles


def test_nothing_recorded_says_where_data_comes_from(bi):
    r = insight(bi, "build_intelligence")
    assert r["records"] == 0 and "Container registry" in r["summary"]


# ------------------------------------------------------------------ recording by hand, by upload and from CI runs

def test_upload_previews_then_records_once_and_one_by_hand(bi):
    d = bi
    b = build(d, "abc1234def5678", days=1, pipeline="worker")
    rows = [{"image": "registry.example.org/learning/worker:1.0.0", "labels": {"org.opencontainers.image.revision": "abc1234def5678",
                                                                               "org.opencontainers.image.source": "https://github.com/example/worker.git"}},
            {"name": "learning-cli", "version": "2.0.1", "type": "package", "commit": "fff0000aaa", "created": NOW.isoformat()},
            {"name": "no-version"}]
    pre = post(d, "/builds/artifacts/upload", {"artifacts": rows}, user=DEV).json()
    assert pre["applied"] is False and pre["counts"] == {"new": 2, "changed": 0, "unchanged": 0, "error": 1}, pre
    first = pre["rows"][0]
    assert first["name"] == "registry.example.org/learning/worker" and first["version"] == "1.0.0" and first["build"] == "worker" and first["service"] == "worker"
    assert pre["rows"][2]["status"] == "error" and "version" in pre["rows"][2]["problem"]
    assert artifacts(d) == []                                                       # a preview records nothing
    done = post(d, "/builds/artifacts/upload", {"artifacts": rows, "apply": True}, user=DEV).json()
    assert done["counts"]["new"] == 2
    again = post(d, "/builds/artifacts/upload", {"artifacts": rows, "apply": True}, user=DEV).json()
    assert again["counts"] == {"new": 0, "changed": 0, "unchanged": 2, "error": 1}
    w = artifacts(d, service="worker")[0]
    assert w["build"]["id"] == b["id"] and w["repo"] == "example/worker" and w["commit_sha"] == "abc1234def5678"

    one = post(d, "/builds/artifacts", {"name": "registry.example.org/learning/worker", "version": "1.0.1", "digest": "sha256:" + "a" * 64,
                                        "build": b["url"] or b["id"]}, user=DEV, status=201).json()
    assert one["state"] == "new" and one["build"]["id"] == b["id"] and one["commit_sha"] == "abc1234def5678"
    same = post(d, "/builds/artifacts", {"name": "learning/worker", "version": "1.0.1", "digest": "sha256:" + "a" * 64, "source": "other"},
                user=DEV, status=201).json()
    assert same["id"] == one["id"]                                                  # same image and digest: the same artifact
    assert post(d, "/builds/artifacts", {"name": "x"}, user=DEV).status_code == 422


def test_ci_runs_with_artifacts_are_recorded_against_their_build(bi):
    d = bi
    from app.delivery import connectors
    from app.delivery.intel import devops_builds
    assert connectors.AFTER_PULL.index(devops_builds.record_run_artifacts) > connectors.AFTER_PULL.index(devops_builds.pipeline_cicd.record_runs)
    src = SimpleNamespace(id="s1", kind="cicd", name="CI", defaults={"connector": {"repo": "o/r"}})
    data = {"runs": [{"id": 77, "url": "https://ci.example.org/runs/77", "name": "build", "conclusion": "success", "sha": "1234567890ab",
                      "at": NOW.isoformat(), "duration": 300, "artifacts": [{"name": "ghcr.io/o/app", "tag": "3.1.0", "digest": "sha256:" + "b" * 64},
                                                                          {"name": "app.zip", "version": "3.1.0", "type": "binary"}]},
                     {"id": 78, "url": "https://ci.example.org/runs/78", "name": "build", "conclusion": "failure", "sha": "aaaaaaa"}]}
    with d.c.session_factory() as db:
        for hook in connectors.AFTER_PULL:
            hook(db, tenant(d), d.ws, "test", src, data, True)
        for hook in connectors.AFTER_PULL:                                          # a second pull adds nothing
            hook(db, tenant(d), d.ws, "test", src, data, True)
        db.commit()
        arts = list(db.scalars(select(DiBuildArtifact).where(DiBuildArtifact.project_id == d.ws)))
        run = db.scalar(select(DiBuild).where(DiBuild.project_id == d.ws, DiBuild.source_id == "https://ci.example.org/runs/77"))
    assert len(arts) == 2 and {a.build_id for a in arts} == {run.id} and {a.source for a in arts} == {"github_actions"}
    assert {a.kind for a in arts} == {"image", "binary"} and all(a.commit_sha == "1234567890ab" for a in arts)


# ------------------------------------------------------------------ modules, permissions

def test_module_off_and_a_viewer_cannot_write(bi):
    d = bi
    body = {"name": "learning/api", "version": "1.0.0"}
    assert post(d, "/builds/artifacts", body, user=VIEWER).status_code == 403
    assert post(d, "/builds/artifacts/upload", {"artifacts": [body]}, user=VIEWER).status_code == 403
    assert d.client.get(f"{d.base}/builds/artifacts", headers={"X-User": VIEWER}).status_code == 200
    assert d.client.put(f"{d.base}/config/module.builds.enabled", json={"value": False}).status_code == 200
    assert d.client.get(f"{d.base}/insights/build_intelligence").status_code == 409
    assert post(d, "/builds/artifacts", body, user=DEV).status_code == 409
    assert d.client.get(f"{d.base}/builds/artifacts").status_code == 409
    listed = {i["key"]: i for i in get(d, "/insights")["insights"]}
    assert listed["build_intelligence"]["on"] is False and listed["build_intelligence"]["group"] == "build" and listed["build_intelligence"]["tab"] == "devops"
    assert d.client.get(f"{d.base}/insights/cicd_intelligence").status_code == 200   # CI/CD intelligence is its own module


# ------------------------------------------------------------------ live registry: GET only

def _serve(routes, seen: list):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.host, request.url.path, request.headers.get("authorization", "")))
        for (host, path), answer in routes.items():
            if request.url.host == host and request.url.path == path:
                return answer(request)
        return httpx.Response(404, json={})
    return httpx.MockTransport(handler)


def _json(body, headers=None):
    return lambda request: httpx.Response(200, json=body, headers=headers or {})


def test_live_registry_uses_the_token_flow_and_only_reads():
    from app.tools import devops_registry as reg
    seen: list = []
    challenge = 'Bearer realm="https://auth.example.org/token",service="registry.example.org",scope="repository:learning/api:pull"'

    def guarded(body, headers=None):
        def answer(request):
            if request.headers.get("authorization") != "Bearer T0K":
                return httpx.Response(401, json={"errors": []}, headers={"www-authenticate": challenge})
            return httpx.Response(200, json=body, headers=headers or {})
        return answer

    def token(request):
        assert request.headers["authorization"] == "Basic " + base64.b64encode(b"robot:secret").decode()
        assert request.url.params["scope"] == "repository:learning/api:pull" and request.url.params["service"] == "registry.example.org"
        return httpx.Response(200, json={"token": "T0K"})

    h = "registry.example.org"
    labels = {"org.opencontainers.image.revision": "d4e0b77aa", "org.opencontainers.image.source": "https://github.com/example/learning-portal",
              "org.opencontainers.image.version": "1.1.0"}
    routes = {
        ("auth.example.org", "/token"): token,
        (h, "/v2/learning/api/tags/list"): guarded({"name": "learning/api", "tags": ["1.0.0", "1.10.0", "1.9.0", "latest"]}),
        (h, "/v2/learning/api/manifests/1.10.0"): guarded({"mediaType": "application/vnd.oci.image.index.v1+json", "manifests": [
            {"digest": "sha256:arm", "platform": {"os": "linux", "architecture": "arm64"}},
            {"digest": "sha256:amd", "platform": {"os": "linux", "architecture": "amd64"}}]}, {"docker-content-digest": "sha256:index"}),
        (h, "/v2/learning/api/manifests/sha256:amd"): guarded({"config": {"digest": "sha256:cfg1", "size": 100}, "layers": [{"size": 1000}, {"size": 500}]}),
        (h, "/v2/learning/api/blobs/sha256:cfg1"): guarded({"created": "2026-12-20T10:00:00Z", "config": {"Labels": labels}}),
        **{(h, f"/v2/learning/api/manifests/{t}"): guarded({"config": {"digest": "sha256:cfg0", "size": 10}, "layers": [{"size": 90}]},
                                                           {"docker-content-digest": f"sha256:{t}"}) for t in ("1.0.0", "1.9.0", "latest")},
        (h, "/v2/learning/api/blobs/sha256:cfg0"): guarded({"created": "2026-11-01T10:00:00Z", "config": {"Labels": None}}),
    }
    r = reg.DockerRegistryIntegration("https://registry.example.org", "robot", "secret", transport=_serve(routes, seen))
    out = asyncio.run(r.tags("learning/api")).data
    top = out["tags"][0]
    assert out["registry"] == "registry.example.org" and len(out["tags"]) == 4
    assert top == {"tag": "1.10.0", "digest": "sha256:index", "created": "2026-12-20T10:00:00Z", "size_bytes": 1600, "revision": "d4e0b77aa",
                   "source": "https://github.com/example/learning-portal", "version": "1.1.0"}, top
    assert out["tags"][1]["revision"] == "" and out["tags"][1]["size_bytes"] == 100
    assert sum(1 for s in seen if s[1] == "auth.example.org") == 1                  # one token for the scope

    hub_seen: list = []
    hub = reg.DockerRegistryIntegration("", "", "", transport=_serve({
        ("hub.docker.com", "/v2/repositories/library/nginx/tags"): _json({"results": [
            {"name": "1.27", "digest": "sha256:n127", "last_updated": "2026-12-01T00:00:00Z", "full_size": 70_000_000}]}),
        ("registry-1.docker.io", "/v2/library/nginx/manifests/1.27"): _json({"config": {"digest": "sha256:c", "size": 5}, "layers": []},
                                                                            {"docker-content-digest": "sha256:n127"}),
        ("registry-1.docker.io", "/v2/library/nginx/blobs/sha256:c"): _json({"created": "2026-12-01T00:00:00Z", "config": {"Labels": {}}})}, hub_seen))
    got = asyncio.run(hub.tags("nginx", limit=5)).data
    assert got["registry"] == "docker.io" and got["tags"][0]["digest"] == "sha256:n127" and got["tags"][0]["size_bytes"] == 70_000_000
    assert seen and hub_seen and {s[0] for s in seen + hub_seen} == {"GET"}          # nothing is written anywhere


def test_registry_integration_is_registered_mocked_and_never_writes():
    from app.config import Settings
    from app.tools import devops_registry, engineering, mock
    ints = engineering.load()
    assert "docker_registry" in ints and "registry.tags" in mock.FIXTURES
    assert ints["docker_registry"].live(SimpleNamespace(docker_registry_url=None, docker_registry_username=None, docker_registry_password=None)) is None
    assert ints["docker_registry"].live(SimpleNamespace(docker_registry_url="https://ghcr.io", docker_registry_username=None,
                                                        docker_registry_password="tok")) is not None
    assert "docker_registry_url" in Settings.model_fields
    src = open(devops_registry.__file__).read()
    for verb in (".post(", ".put(", ".patch(", ".delete(", ".send(", ".query(", ".upload("):
        assert verb not in src, verb


# ------------------------------------------------------------------ demonstration data

def test_demo_adds_artifacts_once_and_the_chain_shows(bi):
    d = bi
    a = item(d, "Sign in", "story", period_id=d.s1, assignee=DEV)
    from app.delivery.intel import code as code_mod
    from app.delivery.intel import devops_builds, pipeline
    with d.c.session_factory() as db:
        t = tenant(d)
        code_mod.demo(db, t, d.ws)
        pipeline.demo(db, t, d.ws)
        first = devops_builds.demo(db, t, d.ws)
        db.commit()
        second = devops_builds.demo(db, t, d.ws)
        db.commit()
    assert first["artifacts"] == 13 and first["builds"] >= 6, first
    assert second["artifacts"] == 0 and second["builds"] == 0
    r = insight(d, "build_intelligence")
    assert tiles(r)["artifacts"] == 13 and any(x["stories"] for x in section(r, "history")) and len(section(r, "latest")) == 4
    assert a["key"] in {k for x in section(r, "artifacts") for k in x["stories"]} or any(x["stories"] for x in section(r, "artifacts"))
    assert any(x["service"] == "portal" and x["build"].startswith("build-and-test") for x in section(r, "artifacts"))


# ------------------------------------------------------------------ the assistant

@pytest.mark.parametrize("q,key", [
    ("show the build artifacts", "insight.build_intelligence"),
    ("which docker images were built this week", "insight.build_intelligence"),
    ("which stories are in the build", "insight.build_intelligence"),
    ("which commits are in this image", "insight.build_intelligence"),
    ("build to commit mapping", "insight.build_intelligence"),
    ("what is the build provenance of production", "insight.build_intelligence"),
    ("artifacts of the api service", "insight.build_intelligence"),
    # the questions of CI/CD intelligence keep their answer
    ("which pipelines are failing right now", "insight.cicd_intelligence"),
    ("what is our build success rate this month", "insight.cicd_intelligence"),
    ("show the dora metrics", "insight.cicd_intelligence"),
    ("which builds are flaky", "insight.cicd_intelligence"),
    ("what is our change failure rate", "insight.cicd_intelligence"),
])
def test_assistant_routes_build_questions(q, key):
    assert routes_to(q) == key, (q, routes_to(q))
