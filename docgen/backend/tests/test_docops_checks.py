"""The rule-based checks of continuous documentation: architecture drift, API contract and technical debt.

Unit tests of the comparison rules on small hand-made facts, then one run through the mock world: a published run, a
simulated change on the develop branch, and each check called directly."""
import asyncio
import copy
import json
import time
from datetime import date

from fastapi.testclient import TestClient

from app.docops import contract, core, debt, drift
from app.docops.core import Facts, FeatureFacts
from app.docops.rules import manifest_deps
from app.main import create_app
from app.models import Analysis, DocumentVersion, PipelineRun
from tests.flow import published_run

ROUTES = "mock-org/event-service"
PORTAL = "mock-org/igot-portal"


def _doc(code, citations=(), sections=None):
    return DocumentVersion(code=code, title=f"Hub: {code}", citations=list(citations),
                           content={"sections": sections or [{"key": "s1", "title": "Endpoints",
                                                              "blocks": [{"type": "p", "text": "x", "citations": list(citations)}]}]})


def _facts(**analysis) -> Facts:
    a = Analysis(
        repos=[{"repo": ROUTES, "kind": "backend", "sha": "a" * 40, "branch": "develop"},
               {"repo": PORTAL, "kind": "frontend", "sha": "b" * 40, "branch": "develop"}],
        files=[{"repo": ROUTES, "path": "src/routes/events.js", "sections": [{"id": "K1#1"}]},
               {"repo": ROUTES, "path": "src/models/event.js", "sections": [{"id": "K2#1"}]},
               {"repo": PORTAL, "path": "src/pages/Hub.jsx", "sections": [{"id": "K3#1"}]}],
        endpoints=[{"method": "GET", "path": "/api/events", "repo": ROUTES, "file": "src/routes/events.js", "line": 3},
                   {"method": "DELETE", "path": "/api/events/{id}", "repo": ROUTES, "file": "src/routes/events.js", "line": 9}],
        client_calls=[{"method": "GET", "path": "/api/events", "repo": PORTAL, "file": "src/pages/Hub.jsx", "line": 2}],
        data_models=[{"name": "Event", "store": "MongoDB", "repo": ROUTES, "file": "src/models/event.js", "line": 1}],
        openapi={"openapi": "3.0.3", "info": {"title": "Hub"}, "paths": {
            "/api/events": {"get": {"parameters": [{"name": "dept", "in": "query", "required": False, "schema": {"type": "string"}}],
                                    "responses": {"200": {"description": "ok"}}}},
            "/api/events/{id}": {"delete": {"deprecated": True, "parameters": [{"name": "id", "in": "path", "required": True}],
                                            "responses": {"204": {"description": "gone"}}}},
            "/api/events/publish": {"post": {"requestBody": {"content": {"application/json": {"schema": {
                "type": "object", "required": ["title"], "properties": {"title": {"type": "string"}}}}}},
                "responses": {"201": {"description": "made"}, "400": {"description": "bad"}}}}}},
    )
    for k, v in analysis.items():
        setattr(a, k, v)
    ff = FeatureFacts(id="f1", label="Event Hub (MOCK-101)", name="Event Hub", jira_key="MOCK-101",
                      repositories=[{"repo": ROUTES, "branch": "develop", "sha": "a" * 40},
                                    {"repo": PORTAL, "branch": "develop", "sha": "b" * 40}],
                      analysis=a, requirements=[{"req_id": "MOCK-101-FR-001", "citations": ["D1#1"]}],
                      documents=[_doc("D", ["API:GET /api/events", "API:DELETE /api/events/{id}", "K1#1"]),
                                 _doc("E"), _doc("F", sections=[{"key": "k", "title": "Known limitations", "blocks": []}]),
                                 _doc("G", ["MODEL:Event", "K1#1"]), _doc("H")])
    return Facts(run=PipelineRun(id="r1", workspace_id="w1"), features=[ff])


def _state(changed, head_texts, pin_texts=None):
    return {"repo": ROUTES, "branch": "develop", "pinned": "a" * 40, "head": "c" * 40, "changed": changed,
            "head_texts": head_texts, "pin_texts": pin_texts or {}}


# ------------------------------------------------------------------ drift rules

def test_drift_new_and_removed_endpoint():
    facts = _facts()
    model = drift.approved_model(facts)
    text = "const router = require('express').Router();\nrouter.get('/api/events', list);\nrouter.patch('/api/events/:id/archive', a);\n"
    st = _state([{"path": "src/routes/events.js", "status": "modified"}], {"src/routes/events.js": text})
    heads = {ROUTES: drift.head_code(st)}
    out = {f["id"]: f for f in drift.drift_findings(facts, model, ROUTES, st, heads, [])}
    new = out["drift:new-endpoint:PATCH /api/events/{id}/archive"]
    assert new["severity"] == "high" and new["feature_id"] == "f1" and "src/routes/events.js:3" in new["detail"]
    assert {d["code"] for d in new["documents"]} == {"D", "G"}
    assert "Endpoints" in new["documents"][0]["sections"]      # the section citing the file's code section
    gone = out["drift:removed-endpoint:DELETE /api/events/{id}"]
    assert gone["severity"] == "high" and {d["code"] for d in gone["documents"]} == {"D", "G", "F"}
    assert "drift:new-endpoint:GET /api/events" not in out


def test_drift_calls_models_hosts_and_dependencies():
    facts = _facts()
    model = drift.approved_model(facts)
    assert (PORTAL, ROUTES) in model["edges"]
    portal = ("import { api } from './client';\napi.get('/api/events');\napi.post('/api/events/publish', e);\n"
              "fetch('https://billing.example.net/v1/charge');\nfetch('http://user-service:8080/users');\n")
    st = {**_state([{"path": "src/pages/Hub.jsx", "status": "modified"}, {"path": "package.json", "status": "modified"}],
                   {"src/pages/Hub.jsx": portal, "package.json": json.dumps({"dependencies": {"react": "18", "moment": "^2"}})},
                   {"src/pages/Hub.jsx": "api.get('/api/events');\n", "package.json": json.dumps({"dependencies": {"react": "18"}})}),
          "repo": PORTAL}
    heads = {PORTAL: drift.head_code(st), ROUTES: {"src/routes/events.js": {"gone": False, "calls": [], "models": [], "endpoints": [
        {"method": "POST", "path": "/api/events/publish", "line": 4}]}}}
    out = {f["id"]: f for f in drift.drift_findings(facts, model, PORTAL, st, heads, [ROUTES, PORTAL, "mock-org/user-service"])}
    low = out[f"drift:new-call:{PORTAL}:POST /api/events/publish"]       # over the approved portal -> event-service connection
    assert low["severity"] == "low" and {d["code"] for d in low["documents"]} == {"E"}
    ext = out[f"drift:new-call:{PORTAL}:billing.example.net"]
    assert ext["severity"] == "medium" and {d["code"] for d in ext["documents"]} == {"E", "F"}
    repo = out["drift:new-repository:mock-org/user-service"]
    assert repo["severity"] == "high" and "src/pages/Hub.jsx:5" in repo["detail"]
    dep = out[f"drift:new-dependency:{PORTAL}:moment"]
    assert dep["severity"] == "low" and {d["code"] for d in dep["documents"]} == {"F", "H"}
    assert f"drift:new-dependency:{PORTAL}:react" not in out

    models = ("const mongoose = require('mongoose');\nconst S = new mongoose.Schema({\n  a: String,\n});\n"
              "module.exports = mongoose.model('Archive', S);\n")
    st = _state([{"path": "src/models/event.js", "status": "modified"}, {"path": "src/db/pg.sql", "status": "added"}],
                {"src/models/event.js": models, "src/db/pg.sql": "CREATE TABLE audit (id int);\n"})
    out = {f["id"]: f for f in drift.drift_findings(facts, model, ROUTES, st, {ROUTES: drift.head_code(st)}, [])}
    assert {"drift:new-model:mock-org/event-service:Archive", "drift:removed-model:mock-org/event-service:Event",
            "drift:new-store:mock-org/event-service:SQL database"} <= set(out)
    assert {d["code"] for d in out["drift:removed-model:mock-org/event-service:Event"]["documents"]} == {"G", "H"}


def test_drift_unreadable_file_is_not_a_removal():
    facts = _facts()
    st = _state([{"path": "src/routes/events.js", "status": "modified"}], {"src/routes/events.js": None})
    assert drift.drift_findings(facts, drift.approved_model(facts), ROUTES, st, {ROUTES: drift.head_code(st)}, []) == []


# ------------------------------------------------------------------ contract rules

def test_contract_differences():
    facts = _facts()
    approved = contract.merge([(facts.features[0].analysis.openapi, ["f1"])])
    deployed = copy.deepcopy(facts.features[0].analysis.openapi)
    deployed["servers"] = [{"url": "https://api.example.org"}]
    paths = deployed["paths"]
    del paths["/api/events/{id}"]
    paths["/api/events/{eventId}/archive"] = {"patch": {"responses": {"200": {"description": "ok"}}}}
    paths["/api/events"]["get"]["parameters"] = [{"name": "tenant", "in": "header", "required": True}]
    body = paths["/api/events/publish"]["post"]["requestBody"]["content"]["application/json"]["schema"]
    body["required"], body["properties"]["dept"] = ["title", "dept"], {"type": "string"}
    paths["/api/events/publish"]["post"]["responses"] = {"201": {"description": "made"}, "409": {"description": "twice"}}
    out = {f["id"]: f for f in contract.contract_findings(facts, approved, contract.operations(deployed))}
    assert out["contract:not-deployed:DELETE /api/events/{id}"]["severity"] == "high"
    assert out["contract:undocumented:PATCH /api/events/{eventId}/archive"]["severity"] == "medium"
    assert out["contract:added-parameter:GET /api/events:header:tenant"]["severity"] == "high"
    assert out["contract:removed-parameter:GET /api/events:query:dept"]["severity"] == "medium"
    assert out["contract:changed-body:POST /api/events/publish:dept"]["severity"] == "high"
    resp = out["contract:changed-responses:POST /api/events/publish"]
    assert resp["severity"] == "medium" and "400" in resp["title"] and "409" in resp["title"]
    assert all(f["feature_id"] == "f1" for f in out.values())
    assert {d["code"] for d in out["contract:not-deployed:DELETE /api/events/{id}"]["documents"]} == {"D", "G"}
    assert contract.contract_findings(facts, approved, approved) == []
    assert "## Operations" in contract.markdown({"status": "findings", "target": "x", "summary": "s", "findings": list(out.values())})


# ------------------------------------------------------------------ debt rules

def test_debt_rules():
    facts = _facts()
    ops = contract.merge([(facts.features[0].analysis.openapi, ["f1"])])
    dep = debt.deprecated_api_findings(facts, ops, {ROUTES: {"src/routes/events.js": "\n" * 7 + "// @deprecated\nrouter.delete()\n"}})
    assert [f["id"] for f in dep] == ["debt:deprecated-api:DELETE /api/events/{id}"]
    assert "approved specification" in dep[0]["detail"] and "events.js:8" in dep[0]["detail"]
    assert {d["code"] for d in dep[0]["documents"]} == {"F", "H"}
    assert dep[0]["documents"][0]["reason"] == debt.REASON
    assert "Known limitations" in next(d for d in dep[0]["documents"] if d["code"] == "F")["sections"]

    manifests = {ROUTES: {"package.json": manifest_deps("package.json", json.dumps(
        {"dependencies": {"express": "^4", "request": "^2.88", "lodash": "*"}, "devDependencies": {"tslint": "latest"}}))},
        PORTAL: {"requirements.txt": manifest_deps("requirements.txt", "nose==1.3\nflask>=2\n# pycrypto\n")}}
    libs = {f["id"]: f for f in debt.library_findings(facts, manifests, [
        {"tool": "npm-audit", "severity": "critical", "identifier": "GHSA-1", "title": "Prototype pollution", "package": "lodash",
         "version": "4.17.0", "fixed_in": "4.17.21", "component": "event-service"}])}
    assert set(libs) == {f"debt:library:{ROUTES}:request", f"debt:library:{ROUTES}:tslint", f"debt:unpinned:{ROUTES}:lodash",
                         f"debt:library:{PORTAL}:nose", "debt:vulnerable:lodash:GHSA-1"}
    assert libs["debt:vulnerable:lodash:GHSA-1"]["severity"] == "high" and libs["debt:vulnerable:lodash:GHSA-1"]["feature_id"] == "f1"
    assert all(f["evidence"]["group"] == "library" for f in libs.values())

    a = facts.features[0].analysis
    a.client_calls = [*a.client_calls, {"method": "POST", "path": "/api/tutor/sessions", "repo": PORTAL, "file": "src/pages/Hub.jsx", "line": 4}]
    a.data_models = [*a.data_models, {"name": "Event", "store": "MongoDB", "repo": PORTAL, "file": "server/event.js", "line": 2}]
    a.endpoints = [*a.endpoints, {"method": "POST", "path": "/api/events/publish", "repo": ROUTES, "file": "src/routes/events.js", "line": 4}]
    big = "x\n" * 801 + "// TODO a\n// FIXME b\n// HACK c\n// TODO d\n// TODO e\n"
    arch = {f["id"]: f for f in debt.architecture_findings(facts, {ROUTES: {"src/routes/events.js": big}})}
    assert {"debt:unimplemented-call:POST /api/tutor/sessions", "debt:uncited-endpoint:POST /api/events/publish",
            "debt:shared-store:MongoDB:Event", f"debt:large-file:{ROUTES}:src/routes/events.js",
            f"debt:markers:{ROUTES}:src/routes/events.js"} == set(arch)
    assert arch["debt:shared-store:MongoDB:Event"]["severity"] == "medium"
    md = debt.markdown({"status": "findings", "target": "t", "summary": "s", "findings": [*dep, *libs.values(), *arch.values()]})
    assert md.startswith("# Technical debt register") and "## Deprecated APIs" in md and "## Libraries" in md \
        and "## Architectural weaknesses" in md and "Suggested action" in md and "## Documents to update" in md


def test_manifest_parsers():
    assert manifest_deps("pom.xml", "<project><dependencies><dependency><groupId>log4j</groupId><artifactId>log4j</artifactId>"
                                    "<version>1.2.17</version></dependency></dependencies></project>")["log4j:log4j"]["version"] == "1.2.17"
    assert set(manifest_deps("requirements.txt", "requests[socks]==2.31\n-r other.txt\nnose\n")) == {"requests", "nose"}
    assert set(manifest_deps("go.mod", "module x\nrequire (\n  github.com/gin-gonic/gin v1.9.1\n)\n")) == {"github.com/gin-gonic/gin"}
    assert set(manifest_deps("build.gradle", "dependencies {\n  implementation 'org.springframework:spring-web:6.1.0'\n}\n")) == \
        {"org.springframework:spring-web"}
    assert manifest_deps("package.json", "not json") == {}


# ------------------------------------------------------------------ the three checks on the mock world

def test_checks_on_published_run(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, ws_id = published_run(client)
        c = client.app.state.container

        def run(mod, **params):
            with c.session_factory() as db:
                facts = core.load(db, core.base_run(db, ws_id))
                res = asyncio.run(mod.check(c, db, facts, **params))
            assert set(res) >= {"status", "target", "summary", "stats", "findings"}, res
            assert isinstance(mod.markdown(res), str)
            return res

        # drift: nothing moved yet
        res = run(drift)
        assert res["status"] == "ok" and "still the approved commit" in res["summary"], res

        # contract: the approved specification served unchanged, then a deployed one that differs
        with c.session_factory() as db:
            facts = core.load(db, core.base_run(db, ws_id))
            hub = next(f for f in facts.features if "Event Hub" in f.label)
            spec = copy.deepcopy(hub.analysis.openapi)
        res = run(contract, spec=json.dumps(spec))
        assert res["status"] == "ok" and res["target"] == "uploaded specification", res
        del spec["paths"]["/api/events/{id}"]["delete"]
        spec["paths"]["/api/events/{id}/archive"] = {"patch": {"responses": {"200": {"description": "ok"}}}}
        res = run(contract, spec=json.dumps(spec))
        ids = {f["id"]: f for f in res["findings"]}
        gone = ids["contract:not-deployed:DELETE /api/events/{id}"]
        assert gone["feature_id"] == hub.id and {d["code"] for d in gone["documents"]} == {"D", "G"}
        assert "contract:undocumented:PATCH /api/events/{id}/archive" in ids
        assert run(contract, spec="{not: [valid")["status"] == "failed"
        assert run(contract, environment="nowhere")["status"] == "failed"
        from app.delivery.models import DiEnvironment, DiSecurityFinding
        with c.session_factory() as db:
            tenant = core.tenant_of(db, ws_id)
            db.add(DiEnvironment(tenant_id=tenant, project_id=ws_id, name="qa", kind="qa", url="http://127.0.0.1:9/"))
            db.add(DiSecurityFinding(tenant_id=tenant, project_id=ws_id, tool="npm-audit", category="dependency", severity="high",
                                     identifier="GHSA-9", title="Regular expression denial of service", package="mongoose",
                                     version="8.4.0", fixed_in="8.4.1", component="event-service", found_on=date.today()))
            db.commit()
        res = run(contract, environment="QA")
        assert res["status"] == "failed" and res["target"] == "QA" and res["summary"], res

        # debt: the AI Tutor call nothing implements, the open dependency finding
        res = run(debt)
        ids = {f["id"]: f for f in res["findings"]}
        assert "debt:unimplemented-call:POST /api/tutor/sessions" in ids, ids.keys()
        vuln = ids["debt:vulnerable:mongoose:GHSA-9"]
        assert vuln["severity"] == "high" and {d["code"] for d in vuln["documents"]} == {"F", "H"}
        assert res["stats"]["manifests"] >= 2
        assert debt.markdown(res).startswith("# Technical debt register")

        # drift after the develop branch moved: the new archive endpoint
        client.post("/api/dev/mock/simulate-change")
        time.sleep(2.2)  # mock tool cache expiry
        res = run(drift)
        assert res["status"] == "findings", res
        ids = {f["id"]: f for f in res["findings"]}
        new = ids["drift:new-endpoint:PATCH /api/events/{id}/archive"]
        assert new["severity"] == "high" and new["feature_id"] == hub.id and "src/routes/events.js:" in new["detail"]
        assert {d["code"] for d in new["documents"]} == {"D", "G"}
        assert not any(f["id"].startswith("drift:removed") for f in res["findings"])
        md = drift.markdown(res)
        assert "PATCH /api/events/{id}/archive" in md and "## Documents to update" in md
