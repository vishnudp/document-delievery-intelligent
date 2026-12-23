"""Environment intelligence per microservice (app/delivery/intel/devops_env.py, app/tools/devops_k8s.py): the connectors Kubernetes and
Argo CD (mock and live, read only, TLS verified), the matrix of service versions, skipped testing, QA/UAT/production in plain words,
stale tests, recorded vs running, semantic version order, the routes, the module switch, permissions, the demo and the assistant."""
from __future__ import annotations

import asyncio
import ssl
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from app.delivery.models import DiDeployment, DiServiceVersion, DiTestCase, DiTestJob, DiTestRun, DiTestSuite, DiUatSignoff
from app.models import AuditEvent, Workspace
from tests.test_delivery_foundation import DEV, LEAD, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_phases import ph  # noqa: F401  (ph is a fixture)

NOW = datetime.now(timezone.utc).replace(microsecond=0)
NAMESPACES = "dev=learning-dev, qa=learning-qa, uat=learning-uat, staging=learning-staging, production=learning-prod"


@pytest.fixture
def env(ph):  # noqa: F811
    d = ph
    for m in ("environments", "service_versions"):
        r = d.client.put(f"{d.base}/config/module.{m}.enabled", json={"value": True})
        assert r.status_code == 200, (m, r.text)
    with d.c.session_factory() as db:
        d.tenant = db.get(Workspace, d.ws).tenant_id
    return d


def ins(d, status=200, **params):
    r = d.client.get(f"{d.base}/insights/service_versions", params=params)
    assert r.status_code == status, r.text
    return r.json()


def tiles(rep) -> dict:
    return {t["key"]: t["value"] for t in rep["tiles"]}


def section(rep, key) -> list[dict]:
    return next(s["rows"] for s in rep["sections"] if s["key"] == key)


def connector(d, name, kind, **settings):
    r = post(d, "/connectors", {"name": name, "kind": kind, "settings": settings}, user=PM)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def pull(d, sid):
    return post(d, f"/connectors/{sid}/pull", {}, user=PM, status=201).json()


def by_hand(d, environment, service, version, user=DEV, status=201):
    return post(d, "/service-versions", {"environment": environment, "service": service, "version": version}, user=user, status=status).json()


def add(d, *rows):
    with d.c.session_factory() as db:
        for r in rows:
            r.tenant_id, r.project_id = d.tenant, d.ws
            db.add(r)
        db.commit()
        return [r.id for r in rows]


def dep(env_, service, version, hours_ago, status="succeeded"):
    return DiDeployment(environment=env_, service=service, version=version, status=status, deployed_at=NOW - timedelta(hours=hours_ago), created_by="ci",
                        build_ref=f"t:{env_}:{service}:{version}:{hours_ago}")


def routes_to(q: str) -> str:
    from app.assistant.capabilities import CAPABILITIES, load
    load()
    return max(CAPABILITIES.values(), key=lambda c: c.score(q.lower().replace("?", ""))).key


# ------------------------------------------------------------------ connectors in mock mode

def test_kubernetes_and_argocd_connectors_record_once_and_build_the_matrix(env):
    d = env
    k8s = connector(d, "Cluster", "kubernetes", namespaces=NAMESPACES)
    got = pull(d, k8s)
    assert got["mock"] and got["summary"] == "19 service version(s) from Kubernetes: 19 new, 0 changed, 0 unchanged.", got["summary"]
    again = pull(d, k8s)
    assert again["counts"]["new"] == 0 and again["counts"]["unchanged"] == 19
    argo = connector(d, "Argo", "argocd", project="learning")
    a = pull(d, argo)
    assert a["mock"] and a["counts"]["new"] == 19 and a["counts"]["deployments"] == 19, a
    a2 = pull(d, argo)
    assert a2["counts"]["deployments"] == 0 and a2["counts"]["unchanged"] == 19            # nothing twice
    with d.c.session_factory() as db:
        deps = list(db.scalars(select(DiDeployment).where(DiDeployment.project_id == d.ws, DiDeployment.source == "argocd")))
        assert len(deps) == 19 and all(x.service and x.commit_sha and x.version for x in deps)
        assert db.scalar(select(DiServiceVersion).where(DiServiceVersion.project_id == d.ws, DiServiceVersion.environment == "staging",
                                                        DiServiceVersion.service == "payments", DiServiceVersion.source == "kubernetes")).replicas_ready == 1

    js = d.client.get(f"{d.base}/service-versions").json()
    assert [e["name"] for e in js["environments"]] == ["dev", "qa", "uat", "staging", "production"]
    assert js["services"] == ["api", "notifications", "payments", "web"]
    cell = {(c["environment"], c["service"]): c for c in js["cells"]}
    assert cell[("qa", "api")]["version"] == "1.5.0" and cell[("qa", "api")]["source"] == "kubernetes" and cell[("qa", "api")]["state"] == "running"
    assert cell[("uat", "web")]["sync"] == "out_of_sync" and ("production", "notifications") not in cell

    rep = ins(d)
    t = tiles(rep)
    assert t["services"] == 4 and t["environments"] == 5 and t["skipped"] == 1 and t["unhealthy"] == 2 and t["missing"] == 1 and t["drift"] == 0
    m = {r["service"]: r for r in section(rep, "matrix")}
    cols = [c["label"] for c in next(s for s in rep["sections"] if s["key"] == "matrix")["columns"]]
    assert cols == ["Service", "dev", "qa", "uat", "staging", "production"]
    assert m["api"]["e1"].startswith("1.5.0 · Kubernetes") and m["notifications"]["e4"] is None
    assert "degraded 1/3" in m["payments"]["e3"] and "out of sync" in m["web"]["e2"]
    # UAT ahead of QA: tested in UAT a version QA never had
    skipped = [r for r in section(rep, "mismatches") if r["verdict"] == "skipped testing"]
    assert [(r["service"], r["environment"], r["version"], r["earlier"], r["earlier_version"], r["basis"]) for r in skipped] == \
        [("web", "uat", "2.1.0", "qa", "2.0.3", "semantic version")]
    problems = [f["statement"] for f in rep["findings"] if f["severity"] == "problem"]
    assert any("uat runs web 2.1.0, which qa never had (qa runs 2.0.3)" in s for s in problems), problems
    # in plain words
    plain = {r["service"]: r["statement"] for r in section(rep, "plain")}
    assert plain["api"] == "api: QA is testing 1.5.0 while UAT has 1.4.2 and production has 1.4.1."
    assert plain["web"] == "web: QA is testing 2.0.3 while UAT has 2.1.0 and production has 2.0.3."
    assert plain["notifications"] == "notifications: QA is testing 0.9.0 while UAT has 0.8.5 and production has nothing."
    health = {(r["environment"], r["service"]): r for r in section(rep, "health")}
    assert health[("staging", "payments")]["health"] == "degraded" and health[("staging", "payments")]["replicas"] == "1/3"
    assert health[("uat", "web")]["sync"] == "out of sync"
    assert section(rep, "missing") == [{"environment": "production", "service": "notifications", "state": "never seen", "elsewhere": ["dev 0.9.0", "qa 0.9.0", "uat 0.8.5", "staging 0.8.5"]}]
    titles = [p["title"] for p in rep["proposals"]]
    assert "Deploy web 2.1.0 to qa before uat tests it" in titles and any(x.startswith("Look at 2 unhealthy") for x in titles)
    # one service only
    one = ins(d, service="web")
    assert [r["service"] for r in section(one, "matrix")] == ["web"] and tiles(one)["skipped"] == 1
    md = d.client.get(f"{d.base}/insights/service_versions/report")
    assert md.status_code == 200 and "QA is testing" in md.text


def test_a_workload_that_disappears_is_no_longer_running(env, monkeypatch):
    d = env
    from app.tools import devops_k8s
    k8s = connector(d, "Cluster", "kubernetes", namespaces="qa=learning-qa")
    pull(d, k8s)
    monkeypatch.setitem(devops_k8s.MOCK_VERSIONS, "qa", {"api": "1.5.0", "web": "2.0.4", "payments": "3.10.0"})
    got = pull(d, k8s)
    assert got["counts"] == {"new": 0, "changed": 1, "unchanged": 2, "duplicate": 0, "gone": 1}, got
    with d.c.session_factory() as db:
        assert db.scalar(select(AuditEvent.id).where(AuditEvent.action == "di.service_version.changed"))
    js = d.client.get(f"{d.base}/service-versions").json()
    cell = {(c["environment"], c["service"]): c for c in js["cells"]}
    assert cell[("qa", "notifications")]["state"] == "gone" and cell[("qa", "web")]["version"] == "2.0.4"


def test_connector_settings_are_needed_and_unknown_namespaces_are_said(env):
    d = env
    assert post(d, "/connectors", {"name": "k", "kind": "kubernetes", "settings": {}}, user=PM).status_code == 422
    got = pull(d, connector(d, "Cluster", "kubernetes", namespaces="nowhere=learning-x, qa=learning-qa"))
    assert got["counts"]["new"] == 4 and any("nowhere=learning-x" in n for n in got["notes"])


# ------------------------------------------------------------------ comparisons, tests, drift

def test_semantic_version_order_and_date_fallback():
    from app.delivery.intel.devops_env import compare
    assert compare("1.10.0", "1.9.2", {}) == (1, "semantic version")
    assert compare("v2.0", "2.0.1", {}) == (-1, "semantic version")
    first = {"build-b": NOW, "build-a": NOW - timedelta(days=2)}
    assert compare("build-b", "build-a", first) == (1, "first deployment date")
    assert compare("abc1234", "def5678", {}) == (None, "order unknown")


def test_semver_order_by_hand_and_skipped_testing(env):
    d = env
    by_hand(d, "qa", "payments", "1.9.2")
    by_hand(d, "uat", "payments", "1.10.0")
    by_hand(d, "qa", "search", "1.10.0")
    by_hand(d, "uat", "search", "1.9.2")
    rep = ins(d)
    rows = {(r["service"], r["environment"]): r for r in section(rep, "mismatches")}
    assert rows[("payments", "uat")]["verdict"] == "skipped testing" and rows[("payments", "uat")]["basis"] == "semantic version"
    assert rows[("search", "uat")]["verdict"].startswith("behind qa")
    assert tiles(rep)["skipped"] == 1
    # recording again replaces the record by hand
    by_hand(d, "qa", "payments", "1.10.0")
    rep = ins(d)
    assert tiles(rep)["skipped"] == 0
    assert by_hand(d, "nowhere", "payments", "1.0", status=422)


def test_stale_tests_recorded_vs_running_and_approved_release(env):
    d = env
    pull(d, connector(d, "Cluster", "kubernetes", namespaces=NAMESPACES))
    with d.c.session_factory() as db:
        suite = DiTestSuite(tenant_id=d.tenant, project_id=d.ws, name="api regression", tool="github_actions", target="o/api:reg.yml", environment="qa")
        db.add(suite)
        db.flush()
        db.add(DiTestJob(tenant_id=d.tenant, project_id=d.ws, suite_id=suite.id, status="passed", environment="qa", version="1.4.9",
                         requested_at=NOW - timedelta(days=2), finished_at=NOW - timedelta(days=2)))
        case = DiTestCase(tenant_id=d.tenant, project_id=d.ws, key="TC-1", title="Pay", created_by="t")
        db.add(case)
        db.flush()
        db.add(DiTestRun(tenant_id=d.tenant, project_id=d.ws, case_id=case.id, environment="uat", result="passed", executed_on=(NOW - timedelta(days=5)).date()))
        db.commit()
    add(d, dep("uat", "web", "2.1.0", 24), dep("uat", "api", "1.4.3", 3))     # web 2.1.0 arrived after the UAT run; api recorded 1.4.3 runs 1.4.2
    rep = ins(d)
    tests = {(r["environment"], r["service"]): r for r in section(rep, "tests")}
    assert tests[("qa", "api")]["tested"] == "1.4.9" and tests[("qa", "api")]["running"] == "1.5.0" and "suite names the service" in tests[("qa", "api")]["basis"]
    assert tests[("uat", "web")]["basis"].startswith("test run date") and ("uat", "api") not in tests     # 1.4.2 has no deployment: its arrival is unknown
    assert any(p["title"] == "Re-run qa tests: they ran against 1.4.9, qa now runs 1.5.0" for p in rep["proposals"]), [p["title"] for p in rep["proposals"]]
    drift = {(r["environment"], r["service"]): r for r in section(rep, "drift")}
    assert drift[("uat", "api")]["recorded"] == "1.4.3" and drift[("uat", "api")]["running"] == "1.4.2" and ("uat", "web") not in drift
    assert tiles(rep)["drift"] == 1
    # an approved release: production should match staging
    add(d, DiUatSignoff(release_id=d.rel, stakeholder="sponsor", status="approved", decided_by="sponsor", decided_at=NOW - timedelta(hours=2)))
    rep = ins(d)
    assert any("production runs api 1.4.1 while staging has 1.4.2, and release R1 was approved" in f["statement"] for f in rep["findings"])
    assert any(p["title"] == "Bring production up to staging for release R1" for p in rep["proposals"])


def test_stale_observations_fall_back_to_the_latest_deployment(env):
    d = env
    pull(d, connector(d, "Cluster", "kubernetes", namespaces="qa=learning-qa"))
    with d.c.session_factory() as db:
        for o in db.scalars(select(DiServiceVersion).where(DiServiceVersion.project_id == d.ws)):
            o.observed_at = NOW - timedelta(hours=30)
        db.commit()
    add(d, dep("qa", "api", "1.5.2", 1))
    rep = ins(d)
    m = {r["service"]: r for r in section(rep, "matrix")}
    assert m["api"]["e1"].startswith("1.5.2 · deployment") and "stale" in m["web"]["e1"]
    assert tiles(rep)["stale_observations"] == 4 and tiles(rep)["drift"] == 0


# ------------------------------------------------------------------ live integrations read only, TLS verified

def _serve(routes: dict[str, object], seen: list):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers.get("authorization")))
        for suffix, body in sorted(routes.items(), key=lambda kv: -len(kv[0])):
            if request.url.path.endswith(suffix):
                return httpx.Response(200, json=body)
        return httpx.Response(404, json={})
    return httpx.MockTransport(handler)


def test_live_integrations_only_read_and_keep_tls_verification(monkeypatch):
    import certifi

    from app.tools import devops_k8s, http as http_mod
    seen: list = []
    k = devops_k8s.KubernetesIntegration("https://k8s.example.org:6443", "tok", certifi.where())
    assert k.http.verify.verify_mode == ssl.CERT_REQUIRED and k.http.verify.check_hostname
    made = []
    real = http_mod.httpx.AsyncClient

    def spy(**kw):
        made.append(kw.get("verify"))
        return real(**kw)
    monkeypatch.setattr(http_mod.httpx, "AsyncClient", spy)
    k.http._transport = _serve({
        "/namespaces/learning-qa/deployments": {"items": [
            {"metadata": {"name": "api-deploy", "namespace": "learning-qa", "labels": {"app.kubernetes.io/name": "api"}},
             "spec": {"replicas": 3, "template": {"spec": {"containers": [{"image": "reg.example.org/l/api:1.5.0"}, {"image": "envoy:1.2"}]}}},
             "status": {"readyReplicas": 1, "updatedReplicas": 3, "conditions": [{"type": "Available", "status": "False"}]}},
            {"metadata": {"name": "web", "namespace": "learning-qa", "labels": {"app": "web", "app.kubernetes.io/version": "2.0.3"}},
             "spec": {"replicas": 2, "template": {"spec": {"containers": [{"image": "reg/web:abc"}]}}}, "status": {"readyReplicas": 2}}]},
        "/namespaces/learning-qa/statefulsets": {"items": [
            {"metadata": {"name": "queue", "namespace": "learning-qa"}, "spec": {"replicas": 1, "template": {"spec": {"containers": [{"image": "q:3.1"}]}}},
             "status": {"readyReplicas": 0, "updatedReplicas": 0}}]}}, seen)
    out = asyncio.run(k.workloads(namespaces=["learning-qa"])).data
    w = {x["service"]: x for x in out["workloads"]}
    assert w["api"]["version"] == "1.5.0" and w["api"]["health"] == "degraded" and (w["api"]["ready"], w["api"]["desired"]) == (1, 3)
    assert w["web"]["version"] == "2.0.3" and w["web"]["health"] == "healthy" and w["queue"]["health"] == "progressing" and w["queue"]["kind"] == "StatefulSet"
    assert made and all(isinstance(v, ssl.SSLContext) and v.verify_mode == ssl.CERT_REQUIRED for v in made)

    # verification cannot be switched off
    k.http._client(verify=False)
    assert made[-1] is k.http.verify

    a = devops_k8s.ArgoCdIntegration("https://argocd.example.org", "tok")
    assert a.http.verify.verify_mode == ssl.CERT_REQUIRED
    a.http._transport = _serve({"/api/v1/applications": {"items": [
        {"metadata": {"name": "web-uat"}, "spec": {"project": "learning", "destination": {"namespace": "learning-uat", "server": "https://kubernetes.default.svc"}},
         "status": {"sync": {"status": "OutOfSync", "revision": "abc123"}, "health": {"status": "Healthy"},
                    "summary": {"images": ["reg/web:2.1.0"]},
                    "history": [{"id": i, "revision": f"r{i}", "deployedAt": f"2026-12-{10 + i:02d}T10:00:00Z"} for i in range(1, 9)]}}]}}, seen)
    out = asyncio.run(a.applications(project="learning")).data
    app_ = out["applications"][0]
    assert app_["sync"] == "out_of_sync" and app_["health"] == "healthy" and app_["images"] == ["reg/web:2.1.0"] and app_["namespace"] == "learning-uat"
    assert len(app_["history"]) == 5 and app_["history"][0]["revision"] == "r8"
    assert {m for m, _, _ in seen} == {"GET"} and all(h == "Bearer tok" for _, _, h in seen)


def test_integrations_are_registered_and_their_code_never_writes():
    from app.tools import engineering, mock
    ints = engineering.load()
    assert {"kubernetes", "argocd"} <= set(ints)
    assert {"k8s.workloads", "argocd.applications"} <= set(mock.FIXTURES)
    tools = open("app/tools/devops_k8s.py").read()
    for verb in (".post(", ".put(", ".patch(", ".delete(", ".send(", ".query(", ".upload(", "verify=False", "CERT_NONE"):
        assert verb not in tools, verb
    intel = open("app/delivery/intel/devops_env.py").read()
    assert "httpx" not in intel and "HttpClient" not in intel and "c.tools.call" not in intel       # only the read-only tools reach the systems


def test_image_tags_and_service_of_argo_apps():
    from app.delivery.intel.devops_env import argo_service
    from app.tools.devops_k8s import image_tag
    assert image_tag("registry:5000/learning/api:1.5.0") == "1.5.0" and image_tag("api@sha256:abc") == "" and image_tag("api:latest") == "" and image_tag("api") == ""
    assert argo_service({"name": "learning-api-prod", "namespace": "learning-prod"}, "production") == "api"
    assert argo_service({"name": "web-uat", "namespace": "learning-uat", "labels": {}}, "uat") == "web"


# ------------------------------------------------------------------ module, permissions, demo, assistant

def test_module_off_and_permissions(env):
    d = env
    by_hand(d, "qa", "api", "1.0.0", user=LEAD, status=403)
    by_hand(d, "qa", "api", "1.0.0", user=DEV)
    assert d.client.put(f"{d.base}/config/module.service_versions.enabled", json={"value": False}).status_code == 200
    assert d.client.get(f"{d.base}/insights/service_versions").status_code == 409
    assert d.client.get(f"{d.base}/service-versions").status_code == 409
    by_hand(d, "qa", "api", "1.0.1", user=DEV, status=409)
    assert post(d, "/connectors", {"name": "k", "kind": "kubernetes", "settings": {"namespaces": NAMESPACES}}, user=PM).status_code == 409


def test_with_nothing_recorded_says_how_to_bring_versions(env):
    rep = ins(env)
    assert rep["records"] == 0 and section(rep, "matrix") == [] and any("Kubernetes and Argo CD have reported nothing" in n for n in rep["notes"])


def test_demo_adds_service_versions_once(env):
    d = env
    from app.delivery.intel import devops_env
    with d.c.session_factory() as db:
        got = devops_env.demo(db, d.tenant, d.ws)
        db.commit()
        assert got["kubernetes"] == 19 and got["argocd"] == 19 and got["test_jobs"] == 1 and got["deployments"] > 19, got
        assert devops_env.demo(db, d.tenant, d.ws)["added"] == 0
    rep = ins(d)
    t = tiles(rep)
    assert t["skipped"] == 1 and t["stale_tests"] >= 1 and t["drift"] == 1 and t["unhealthy"] == 2 and t["missing"] == 1
    assert any(p["title"] == "Re-run qa tests: they ran against 1.4.9, qa now runs 1.5.0" for p in rep["proposals"])
    out = post(d, "/agents/service_versions/runs", {"params": {"propose": True}}, user=DEV, status=201).json()["output"]
    assert {m["key"]: m["value"] for m in out["metrics"]}["service_versions.skipped"] == 1 and out["decisions"]


@pytest.mark.parametrize("q,key", [
    ("Is QA testing the same version as UAT?", "service_versions"),
    ("Which version of api is running in qa?", "service_versions"),
    ("Show the service versions per environment", "service_versions"),
    ("Which Argo CD applications are out of sync?", "service_versions"),
    ("What does kubernetes report?", "service_versions"),
    ("Show the versions of each microservice", "service_versions"),
    ("Did the tests run against the wrong version?", "service_versions"),
    # the questions of environment management keep their answer
    ("What is the status of the environments?", "environment_management"),
    ("Which version is running in staging?", "environment_management"),
    ("Who holds the UAT environment?", "environment_management"),
    ("Is there version drift between environments?", "environment_management"),
    ("Which environments are down or stale?", "environment_management"),
])
def test_questions_reach_service_versions_without_taking_others(q, key):
    assert routes_to(q) == f"insight.{key}", (q, routes_to(q))
