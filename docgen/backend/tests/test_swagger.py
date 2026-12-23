import json

import httpx
import pytest

from app.domain import docbuild, extract, openapi, swagger
from tests.flow import *  # noqa: F401,F403

V3 = {"openapi": "3.1.0", "info": {"title": "Learning API", "version": "2"}, "servers": [{"url": "https://api.example.org/learn"}],
      "paths": {"/events/{eventId}": {"parameters": [{"name": "eventId", "in": "path", "required": True, "schema": {"type": "string", "format": "uuid"}}],
                                      "get": {"summary": "Read an event", "tags": ["Events"], "parameters": [{"name": "lang", "in": "query", "schema": {"type": ["string", "null"]}}],
                                              "responses": {"200": {"description": "The event", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Event"}}}}}}},
                "/events": {"post": {"summary": "Add an event", "tags": ["Events"], "requestBody": {"$ref": "#/components/requestBodies/New"}, "responses": {"201": {"description": "Added"}}}},
                "/wallet": {"get": {"summary": "Read a balance", "tags": ["Wallet"], "responses": {"200": {"description": "ok"}}}}},
      "components": {"requestBodies": {"New": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/Event"}, "example": {"name": "x", "token": "s3cret"}}}}},
                     "schemas": {"Event": {"type": "object", "required": ["name"], "properties": {"name": {"type": "string"}, "parent": {"$ref": "#/components/schemas/Event"}, "apiKey": {"type": "string", "example": "abc123"}}}}}}
V2 = {"swagger": "2.0", "info": {"title": "Old", "version": "1"}, "basePath": "/v1", "consumes": ["application/json"], "paths": {
    "/pets": {"post": {"parameters": [{"in": "body", "name": "b", "schema": {"$ref": "#/definitions/Pet"}}, {"in": "header", "name": "X-Api-Key", "type": "string", "default": "zzz"}],
                       "responses": {"200": {"description": "ok", "schema": {"type": "array", "items": {"$ref": "#/definitions/Pet"}}}}}}},
    "definitions": {"Pet": {"type": "object", "properties": {"id": {"type": "integer"}}}}}


def ep(method, path):
    return {"method": method, "path": path, "repo": "o/r", "file": "a.js", "line": 3, "statuses": ["200"], "handler": "h", "framework": "express"}


@pytest.mark.parametrize("spec", [V3, V2])
def test_spec_from_swagger_alone_is_valid_and_says_so(spec):
    out, rec = openapi.build("X", [], swagger.requests_of(spec), "v")
    assert openapi.validate(out) == [] and "Not checked against code" in out["info"]["description"]
    assert all(o["x-source"] == "swagger" for p in out["paths"].values() for o in p.values())
    assert {x["source"] for x in rec["only_in_postman"]} == {"Swagger"}


def test_code_decides_and_swagger_adds_details():
    ops = swagger.requests_of(V3)
    for path in ("/events/{id}", "/learn/events/{id}"):      # with and without the base path
        spec, rec = openapi.build("Events", [ep("GET", path)], ops, "v")
        assert openapi.validate(spec) == [] and list(spec["paths"]) == [path]
        op = spec["paths"][path]["get"]
        assert op["summary"] == "Read an event" and op["x-source"] == "code and swagger"
        assert op["parameters"][0] == {"name": "id", "in": "path", "required": True, "schema": {"type": "string", "format": "uuid"}}
        assert op["parameters"][1]["schema"] == {"type": "string", "nullable": True}
        assert op["responses"]["200"]["content"]["application/json"]["schema"]["properties"]["name"] == {"type": "string"}
        assert sorted(x["path"] for x in rec["only_in_postman"]) == ["/learn/events", "/learn/wallet"] and rec["against"] == "Swagger"
    mine = swagger.about(ops, ["event"])
    _, rec = openapi.build("Events", [ep("GET", "/events/{id}")], [{**o, "listed": o in mine} for o in ops], "v")
    assert [x["path"] for x in rec["only_in_postman"]] == ["/learn/events"] and rec["others"] == 1


def test_secrets_are_removed_but_fields_stay():
    clean, n = swagger.redact(V3)
    text = json.dumps(clean)
    assert n == 2 and "s3cret" not in text and "abc123" not in text and "apiKey" in text
    clean, n = swagger.redact(V2)
    assert n == 1 and "zzz" not in json.dumps(clean)
    assert "eyJhbGci" not in json.dumps(swagger.redact({"d": "use Bearer eyJhbGciOi.abc.def"})[0])


def test_files():
    d = swagger.parse("openapi: 3.0.0\ninfo: {title: T, version: 2024-01-02}\npaths:\n  /a:\n    get:\n      responses:\n        200: {description: ok}\n")
    assert swagger.summarize(d)["name"] == "T 2024-01-02" and swagger.requests_of(d)[0]["responses"] == ["200"]
    with pytest.raises(ValueError, match="anchors"):
        swagger.parse("a: &x [1]\nb: *x\n")
    with pytest.raises(ValueError):
        swagger.summarize({"hello": 1})
    secs = extract.extract_postman([swagger.outline(V3, swagger.requests_of(V3), []), *swagger.requests_of(V3)])["sections"]
    assert "3 operations" in secs[0]["text"] and "Request body (application/json): fields name" in "".join(s["text"] for s in secs)


def test_document_without_code_is_written_from_swagger():
    spec, rec = openapi.build("X", [], swagger.requests_of(V3), "v")
    a = type("A", (), {"endpoints": [], "reconciliation": rec, "openapi": spec, "repos": [], "openapi_valid": True, "openapi_errors": []})()
    out = docbuild.d_sections(a)
    assert "not checked against code" in out["overview"][0]["text"] and len(out["endpoints"][0]["rows"]) == 3


def site(pages):
    def answer(req):
        v = pages.get(str(req.url))
        if v is None:
            return httpx.Response(404)
        return v if isinstance(v, httpx.Response) else httpx.Response(200, text=v if isinstance(v, str) else json.dumps(v))
    return httpx.MockTransport(answer)


@pytest.fixture
def public(monkeypatch):
    async def ok(url, private):
        if "10.0.0" in url:
            raise ValueError("private network")
    monkeypatch.setattr(swagger, "check_address", ok)


H = "https://api.test"


@pytest.mark.parametrize("pages,link", [
    ({f"{H}/openapi.json": V3}, f"{H}/openapi.json"),
    ({f"{H}/x/swagger-ui/index.html": '<html><script src="./swagger-initializer.js"></script>', f"{H}/x/swagger-ui/swagger-initializer.js": 'url: "https://petstore.swagger.io/v2/swagger.json", "configUrl" : "/x/v3/api-docs/swagger-config"',
      f"{H}/x/v3/api-docs/swagger-config": {"url": "/x/v3/api-docs"}, f"{H}/x/v3/api-docs": V3}, f"{H}/x/swagger-ui/index.html#/Events"),
    ({f"{H}/docs/": '<script src="swagger-ui-init.js">', f"{H}/docs/swagger-ui-init.js": 'var options = {"swaggerDoc": ' + json.dumps(V3) + ', "x": 1}'}, f"{H}/docs/"),
    ({f"{H}/docs": "<script>SwaggerUIBundle({ url: '/openapi.json', })", f"{H}/openapi.json": V3}, f"{H}/docs"),
    ({f"{H}/app/swagger": "<html>nothing here", f"{H}/app/v3/api-docs": V3}, f"{H}/app/swagger"),
])
@pytest.mark.asyncio
async def test_links(public, pages, link):
    assert swagger.is_spec(await swagger.read(link, transport=site(pages)))


@pytest.mark.parametrize("pages,says", [
    ({f"{H}/d": httpx.Response(401)}, "sign-in"), ({f"{H}/d": "<html>hi"}, "No Swagger"),
    ({f"{H}/d": httpx.Response(302, headers={"location": "http://10.0.0.5/x"})}, "private network"),
    ({f"{H}/d": 'urls: [{"url": "/a", "name": "Users"}, {"url": "/b", "name": "Courses"}]<'}, "Users"),
])
@pytest.mark.asyncio
async def test_links_without_a_file(public, pages, says):
    with pytest.raises(ValueError, match=says):
        await swagger.read(f"{H}/d", transport=site(pages))


@pytest.mark.parametrize("url", ["http://127.0.0.1:8000/openapi.json", "http://169.254.169.254/latest", "http://[::1]/x", "http://[::ffff:127.0.0.1]/x", "file:///etc/passwd", "https://u:p@example.org/x"])
@pytest.mark.asyncio
async def test_own_network_is_not_opened(url):
    with pytest.raises(ValueError):
        await swagger.read(url, transport=site({url: V3}))


@pytest.mark.asyncio
async def test_named_private_host_is_opened():
    assert await swagger.read("http://127.0.0.1:9/o.json", "127.0.0.1", site({"http://127.0.0.1:9/o.json": V3}))


def test_from_the_project_settings_to_the_documents(settings, make_container, monkeypatch):
    """A link in the project settings is read in step 6, with and without code for a feature."""
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.models import Analysis, DocumentVersion, Feature, SourceDocument

    spec = {"openapi": "3.0.0", "info": {"title": "Platform API", "version": "7"}, "paths": {
        "/api/events/publish": {"post": {"summary": "Publish an event", "responses": {"200": {"description": "Published"}}}},
        "/api/tutor/hint": {"get": {"summary": "Ask the tutor for a hint", "responses": {"200": {"description": "The hint"}}}},
        "/api/wallet": {"get": {"summary": "Balance", "responses": {"200": {"description": "ok"}}}}}}
    working = {"now": True}

    async def read(url, private=None, transport=None):
        if not working["now"]:
            raise ValueError("The link could not be opened.")
        return spec
    monkeypatch.setattr(swagger, "read", read)
    c = make_container()
    with TestClient(create_app(c)) as client:
        from tests.test_stage1_api import BODY
        real = client.post

        def post(url, **kw):         # the project is made inside to_gate_b: give it the link right away
            r = real(url, **kw)
            if url == "/api/workspaces":
                ws = r.json()["id"]
                assert client.put(f"/api/projects/{ws}/settings", json={"swagger_urls": ["ftp://x"]}).status_code == 422
                assert client.put(f"/api/projects/{ws}/settings", json={"swagger_urls": ["https://api.test/docs"]}).json()["own"]["swagger_urls"] == ["https://api.test/docs"]
                assert real(f"/api/projects/{ws}/settings/check-swagger", json={"url": "https://api.test/docs"}).json() == {"name": "Platform API 7", "operations": 3}
            if url.endswith("/stages/6/confirm"):
                run = url.split("/")[3]
                shared = client.get(f"/api/runs/{run}/sources").json()["shared_postman"]
                assert [(p["name"], p["format"], p["origin"]) for p in shared] == [("Platform API 7", "swagger", "project")]
            return r
        client.post = post
        assert BODY
        run_id, _ = to_gate_b(client)  # noqa: F405
        assert start(client, run_id, 11)["status"] in ("completed", "awaiting_review")  # noqa: F405
        with c.session_factory() as db:
            rows = {db.get(Feature, a.feature_id).name: a for a in db.query(Analysis).all()}
            hub = next(a for n, a in rows.items() if "Event" in n)
            assert hub.openapi["paths"]["/api/events/publish"]["post"]["x-source"] == "code and swagger"
            assert hub.reconciliation["against"] == "Swagger or Postman" and hub.reconciliation["others"] == 2
            read_as = [d for d in db.query(SourceDocument).filter(SourceDocument.extractor == "swagger")]
            assert read_as and all("/api/wallet" not in json.dumps(d.sections) for d in read_as)
            tutor = next(a for n, a in rows.items() if "Tutor" in n)
            if not tutor.endpoints:
                assert list(tutor.openapi["paths"]) == ["/api/tutor/hint"]
            print("tutor endpoints in code:", len(tutor.endpoints))
        assert start(client, run_id, 12)["status"] == "awaiting_review"  # noqa: F405
        approve(client, run_id, 12)  # noqa: F405
        assert start(client, run_id, 13)["status"] in ("completed", "awaiting_review")  # noqa: F405
        st = start(client, run_id, 14)  # noqa: F405
        with c.session_factory() as db:
            docs = [v for v in db.query(DocumentVersion).filter(DocumentVersion.code == "D")]
            assert docs and any("Swagger" in v.markdown for v in docs)
            assert not [i for v in docs for i in v.issues if i["severity"] == "error"], st
        # the server is away when the sources are read again: the copy stays and the step says so
        working["now"] = False
        assert real(f"/api/runs/{run_id}/stages/6/reopen").status_code == 200
        st = start(client, run_id, 6)  # noqa: F405
        assert any("could not be opened" in w for w in st["warnings"])
        assert len(client.get(f"/api/runs/{run_id}/sources").json()["shared_postman"]) == 1
        yaml_file = "openapi: 3.0.0\ninfo: {title: Mine, version: 1}\npaths:\n  /z:\n    get: {responses: {200: {description: ok}}}\n"
        r = real(f"/api/runs/{run_id}/postman", json={"text": yaml_file})
        assert r.status_code == 201 and r.json()["format"] == "swagger" and r.json()["request_count"] == 1
        assert "neither" in real(f"/api/runs/{run_id}/postman", json={"text": "{\"a\": 1}"}).json()["detail"]
