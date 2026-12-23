"""Models that are added in the app: by the platform, for all or one, and by an organisation with a key of its own."""
import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from app.llm import added
from app.llm.config import ProviderConfig
from app.llm.router import RoutingError, WorkspaceLLMPolicy
from app.models import AddedModel, Tenant
from app.tenancy import container_for_id, settings_of
from tests.test_tenants import two  # noqa: F401  (root: platform, owen: the first organisation, ada: Acme)

P, O = "/api/platform/models", "/api/organisation/models"


@pytest.fixture
def server():
    """A server like vLLM: answers on /v1/chat/completions, and remembers who asked."""
    asked = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            asked.append((self.headers.get("Authorization"), body["model"]))
            ok = body["model"] != "missing"
            out = json.dumps({"choices": [{"message": {"content": "OK"}}], "usage": {}} if ok else {"error": {"message": "no such model"}}).encode()
            self.send_response(200 if ok else 404)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass
    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}/v1", asked
    s.shutdown()


@pytest.fixture
def ollama(two):  # noqa: F811
    """Ollama with one model that writes, one that only embeds, and a library with one more."""
    have = {"qwen3:8b": ["completion", "thinking"], "embed:latest": ["embedding"]}

    def answer(r: httpx.Request):
        name = json.loads(r.content)["model"] if r.content else ""
        if r.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": n, "size": 5, "details": {"family": "nomic-bert" if "embedding" in c else "qwen3", "parameter_size": "8B"}} for n, c in have.items()]})
        if r.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": have[name], "model_info": {"qwen3.context_length": 40960}}) if name in have else httpx.Response(404, json={"error": "not found"})
        if name != "gemma:2b":
            return httpx.Response(200, text='{"status":"pulling manifest"}\n{"error":"pull model manifest: file does not exist"}\n')
        have[name] = ["completion"]
        return httpx.Response(200, text='{"status":"pulling a","digest":"a","total":10,"completed":4}\n{"status":"pulling a","digest":"a","total":10,"completed":10}\n{"status":"success"}\n')
    two.c.router.config.providers["ollama"] = ProviderConfig(type="ollama", base_url="http://ollama.test")
    two.c.router.providers["ollama"] = added.PROVIDER_TYPES["ollama"](two.c.router.config.providers["ollama"])
    two.app.state.ollama_transport = httpx.MockTransport(answer)
    return two


def names(client):
    return {m["alias"]: m for m in client.get("/api/llm/models", params={"allow_online": True}).json()["models"]}


def test_the_platform_adds_a_model_of_its_server(ollama):
    root, ada = ollama.root, ollama.ada
    before = list(names(ada))
    r = root.post(P, json={"kind": "ollama", "model": "qwen3:8b", "alias": "Qwen large"})
    assert r.status_code == 201, r.text
    with ollama.c.session_factory() as db:
        row = db.get(AddedModel, r.json()["id"])
        assert row.context_window == 32768 and row.thinks and row.tenant_id is None
    # it can be released; an organisation has it only then, and the running one that may use all has it at once
    assert "Qwen large" in {m["alias"] for m in root.get("/api/platform").json()["models"]} and "Qwen large" not in names(ada)
    assert "Qwen large" in container(ollama, "default").router.config.models
    assert root.patch(f"/api/platform/organisations/{ollama.acme}", json={"models": [*before, "Qwen large"]}).status_code == 200
    got = names(ada)["Qwen large"]
    assert got["allowed"] and got["locality"] == "local" and got["model"] == "qwen3:8b"
    assert container(ollama, ollama.acme).router.config.models["Qwen large"].think is False
    # last in the automatic order
    assert container(ollama, ollama.acme).router.resolve("long_document", WorkspaceLLMPolicy()).candidates[-1].alias == "Qwen large"
    for body, code in (({"model": "qwen3:8b", "alias": "qwen LARGE"}, 409), ({"model": "gone:1b"}, 422), ({"model": "embed:latest"}, 422), ({"model": "../x y"}, 422), ({"model": "qwen3:8b", "alias": "a/b"}, 422)):
        assert root.post(P, json={"kind": "ollama", **body}).status_code == code, body
    assert root.delete(f"{P}/{r.json()['id']}").status_code == 200 and "Qwen large" not in names(ada)
    with ollama.c.session_factory() as db:
        assert "Qwen large" not in db.get(Tenant, ollama.acme).models
    with pytest.raises(RoutingError):
        container(ollama, ollama.acme).router.resolve("long_document", WorkspaceLLMPolicy(), "Qwen large")


def container(two, tid):  # noqa: F811
    with two.c.session_factory() as db:
        return container_for_id(two.c, db, tid)


def test_downloading_a_model(ollama):
    root = ollama.root

    def ended(name):
        for _ in range(100):
            d = next(x for x in root.get(P).json()["downloads"] if x["name"] == name)
            if not d["running"]:
                return d
            time.sleep(0.05)
    assert [m["name"] for m in root.get(P).json()["installed"]] == ["qwen3:8b"]
    assert root.post(f"{P}/downloads", json={"name": "gemma:2b"}).status_code == 202
    d = ended("gemma:2b")
    assert d["finished"] and d["done"] == d["total"] == 10 and "gemma:2b" in {m["name"] for m in root.get(P).json()["installed"]}
    root.post(f"{P}/downloads", json={"name": "nothing:1b"})
    assert "does not exist" in ended("nothing:1b")["error"]
    assert root.post(f"{P}/downloads/stop", json={"name": "nothing:1b"}).status_code == 200 and len(root.get(P).json()["downloads"]) == 1
    assert ollama.ada.get(P).status_code == 403 and ollama.ada.post(f"{P}/downloads", json={"name": "gemma:2b"}).status_code == 403


def test_a_server_of_our_own_for_one_organisation(two, server):  # noqa: F811
    address, asked = server
    body = {"kind": "own", "model": "llama-70b", "address": address, "token": "top-secret-key", "tenant_id": two.acme}
    r = two.root.post(P, json=body)
    assert r.status_code == 201, r.text
    assert asked == [("Bearer top-secret-key", "llama-70b")] and r.json()["has_key"] and "top-secret-key" not in r.text
    with two.c.session_factory() as db:
        assert "top-secret-key" not in db.get(AddedModel, r.json()["id"]).secret
    # only there, without being released first; it is local, so a project that allows no online model may use it
    assert "llama-70b" in names(two.ada) and "llama-70b" not in container(two, "default").router.config.models
    c = container(two, two.acme)
    assert [m.alias for m in c.router.resolve("long_document", WorkspaceLLMPolicy(), "llama-70b").candidates] == ["llama-70b"]
    from app.llm.providers import LLMRequest
    answer, used = asyncio.run(c.router.complete(LLMRequest(system="s", messages=[{"role": "user", "content": "u"}]), "default", WorkspaceLLMPolicy(), "llama-70b"))
    assert answer.text == "OK" and used.alias == "llama-70b" and asked[-1][0] == "Bearer top-secret-key"
    assert "top-secret-key" not in repr(c.router.config)
    # what does not answer is not saved, and an address on the internet is not "our own"
    no = two.root.post(P, json={**body, "model": "missing"})
    assert no.status_code == 422 and "no such model" in no.json()["detail"]
    far = two.root.post(P, json={**body, "alias": "far", "address": "https://8.8.8.8/v1"})
    assert far.status_code == 422 and "internet" in far.json()["detail"]
    # the organisation sees that it is there, and cannot take it away
    mine = two.ada.get(O).json()["added"]
    assert [m["alias"] for m in mine] == ["llama-70b"] and two.ada.delete(f"{O}/{mine[0]['id']}").status_code == 403
    # another key on the server: the model says so instead of being asked without one
    two.c.settings.secrets_key_file += ".other"
    with two.c.session_factory() as db:
        db.get(Tenant, two.acme).revision += 1
        db.commit()
    assert "cannot be read" in names(two.ada)["llama-70b"]["blocked_reason"]


def test_an_organisation_adds_a_service_with_its_own_key(two, monkeypatch):  # noqa: F811
    asked = []

    async def answer(provider, m):
        asked.append((provider.cfg.api_key, provider.cfg.base_url, provider.cfg.public_only))
    monkeypatch.setattr(added, "try_out", answer)
    body = {"kind": "openai", "model": "gpt-x", "address": "https://8.8.8.8/v1/", "token": "acme-key"}
    r = two.ada.post(O, json=body)
    assert r.status_code == 201, r.text
    assert asked == [("acme-key", "https://8.8.8.8/v1", True)]
    m = names(two.ada)["gpt-x"]
    assert m["locality"] == "online" and m["allowed"]
    # a project still has to allow online models
    assert "does not allow" in {x["alias"]: x for x in two.ada.get("/api/llm/models").json()["models"]}["gpt-x"]["blocked_reason"]
    # nobody else has it, and the platform does not get its key or the right to remove it
    assert "gpt-x" not in container(two, "default").router.config.models and "gpt-x" not in json.dumps(two.root.get(P).json())
    assert two.root.delete(f"{P}/{r.json()['id']}").status_code == 404
    assert two.root.post(P, json={"kind": "anthropic", "model": "gpt-x", "token": "k"}).status_code == 409
    for change, code in (({"kind": "ollama"}, 403), ({"kind": "own"}, 403), ({"alias": "a1", "address": "https://127.0.0.1/v1"}, 422), ({"alias": "a1", "address": "http://8.8.8.8/v1"}, 422), ({"alias": "a1", "token": ""}, 422)):
        assert two.ada.post(O, json={**body, **change}).status_code == code, change
    # the request itself checks the address again
    c = container(two, two.acme)
    provider = c.router.providers[f"model:{r.json()['id']}"]
    provider.cfg.base_url = "https://127.0.0.1/v1"
    with pytest.raises(added.ProviderError, match="private network"):
        asyncio.run(provider.ready())
    assert settings_of(two.c.settings, two.c.session_factory().get(Tenant, two.acme)).public_hosts_only
    assert two.ada.delete(f"{O}/{r.json()['id']}").status_code == 200 and "gpt-x" not in names(two.ada)
