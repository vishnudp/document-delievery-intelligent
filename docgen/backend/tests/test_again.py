"""Writing documents again, changing the choice of documents later, and one model per document type."""
import time

from fastapi.testclient import TestClient

from app.llm.config import LLMConfig, ModelConfig
from app.llm.router import LLMRouter, WorkspaceLLMPolicy
from app.main import create_app
from tests.conftest import FakeProvider
from tests.flow import approve, start, to_gate_b


def settle(client, run_id, until=15, status="awaiting_review"):
    for _ in range(600):
        st = {s["stage_no"]: s for s in client.get(f"/api/runs/{run_id}").json()["stages"]}
        if st[until]["status"] == status and not any(s["status"] == "running" for s in st.values()):
            return st
        assert not any(s["status"] == "failed" for s in st.values()), [(s["error"], (s["output"] or {}).get("errors"), (s["output"] or {}).get("features")) for s in st.values() if s["status"] == "failed"]
        time.sleep(0.05)
    raise AssertionError({n: s["status"] for n, s in st.items()})


def to_review(client):
    run_id, ws = to_gate_b(client, "Event Hub")
    start(client, run_id, 11); start(client, run_id, 12); approve(client, run_id, 12)
    start(client, run_id, 13); start(client, run_id, 14)
    assert start(client, run_id, 15)["status"] == "awaiting_review"
    return run_id, ws


def library(client, ws):
    return client.get("/api/library/documents", params={"workspace_id": ws}).json()["documents"]


def test_write_again_from_the_list_and_from_the_pipeline(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, ws = to_review(client)
        client.put(f"/api/projects/{ws}/site/versions", json={"mode": "latest"})      # follow the newest version
        assert client.post(f"/api/runs/{run_id}/gates/15/decision", json={"decision": "approve", "documents": [d["id"] for d in library(client, ws)], "accept_problems": True}).status_code == 200
        srs = next(d for d in library(client, ws) if d["code"] == "C")
        r = client.post("/api/library/documents/regenerate", json={"ids": [srs["id"]], "feedback": "Say more about roles."})
        assert r.status_code == 202, r.text
        assert r.json() == {"started": [{"run_id": run_id, "documents": 1}], "skipped": []}
        settle(client, run_id)
        docs = [d for d in library(client, ws) if d["code"] == "C"]
        # the approved version stays readable until somebody approves the new one
        assert [(d["version"], d["latest"], d["status"]) for d in docs] == [(2, True, "draft"), (1, False, "approved")]
        assert {d["version"] for d in library(client, ws) if d["code"] != "C"} == {1}
        site = client.get(f"/api/projects/{ws}/site", params={"approved": True}).json()
        assert next(d for d in site["features"][0]["documents"] if d["code"] == "C")["version"] == 1

        fid = client.get(f"/api/runs/{run_id}/features").json()["features"][0]["id"]
        assert client.post(f"/api/runs/{run_id}/regenerate", json={"items": [{"feature_id": fid, "code": "A"}], "model": "nope"}).status_code == 422
        assert client.post(f"/api/runs/{run_id}/regenerate", json={"items": [{"feature_id": fid, "code": "A"}], "model": "local-good"}).status_code == 202
        settle(client, run_id)
        assert max(d["version"] for d in library(client, ws) if d["code"] == "A") == 2
        # only people who may change the project
        assert client.post("/api/library/documents/regenerate", json={"ids": [srs["id"]]}, headers={"X-User": "bob"}).status_code == 403


def test_documents_can_be_chosen_after_step_5(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, ws = to_review(client)
        f = client.get(f"/api/runs/{run_id}/features").json()["features"][0]
        put = lambda docs: client.put(f"/api/runs/{run_id}/features/documents", json={"feature_ids": [f["id"]], "mode": "custom", "documents": docs})  # noqa: E731
        fewer = [c for c in f["documents"] if c != "I"]
        assert put(fewer).status_code == 200
        st = {s["stage_no"]: s["status"] for s in client.get(f"/api/runs/{run_id}").json()["stages"]}
        assert st[5] == st[7] == st[12] == "completed" and st[13] == "ready" and st[15] == "stale"     # nothing before has to be approved again
        assert "I" not in [d["code"] for d in client.get(f"/api/runs/{run_id}/documents").json()["documents"]]
        assert "I" in [d["code"] for d in library(client, ws)]                                          # kept
        assert client.post(f"/api/runs/{run_id}/regenerate", json={"items": []}).status_code == 202
        settle(client, run_id)
        assert {d["version"] for d in library(client, ws)} == {1}                                       # nothing was written again
        assert put(f["documents"]).status_code == 200
        assert "I" in [d["code"] for d in client.get(f"/api/runs/{run_id}/documents").json()["documents"]]


def test_a_step_opened_by_mistake_is_put_back(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, _ = to_review(client)
        statuses = lambda: {s["stage_no"]: s["status"] for s in client.get(f"/api/runs/{run_id}").json()["stages"]}  # noqa: E731
        before = statuses()
        for no, opens in ((6, "awaiting_review"), (10, "ready"), (2, "ready")):
            r = client.post(f"/api/runs/{run_id}/stages/{no}/reopen").json()
            assert r["status"] == opens and client.get(f"/api/runs/{run_id}").json()["reopened"] == no
            assert client.post(f"/api/runs/{run_id}/undo-reopen").json() == {"stage_no": no}
            assert statuses() == before
        client.post(f"/api/runs/{run_id}/stages/4/reopen")
        fid = client.get(f"/api/runs/{run_id}/features").json()["features"][0]["id"]
        client.patch(f"/api/runs/{run_id}/features/actions", json={"feature_ids": [fid], "action": "create"})
        assert client.post(f"/api/runs/{run_id}/undo-reopen").status_code == 409


def router():
    cfg = LLMConfig.model_validate({
        "providers": {"l": {"type": "fake"}, "r": {"type": "fake"}},
        "models": {"rovo": {"provider": "r", "model": "auto", "locality": "online", "whole_document": True},
                   "big": {"provider": "l", "model": "b", "locality": "local"}, "small": {"provider": "l", "model": "s", "locality": "local"}},
        "routes": {"default": ["big"], "long_document": ["rovo", "big"], "requirements": ["rovo", "big"], "probe": ["big"]},
        "policy": {"max_retries_per_model": 2}})
    return LLMRouter(cfg, {k: FakeProvider(cfg.providers[k], lambda a, q: "{}") for k in ("l", "r")})


def test_the_most_exact_choice_of_model_counts():
    r = router()
    first = lambda route, online=True, **o: [m.alias for m in r.resolve(route, WorkspaceLLMPolicy(allow_online=online, route_overrides={k.replace("_c_", ":"): v for k, v in o.items()})).candidates]  # noqa: E731
    assert first("document:srs") == ["rovo", "big"] and first("document:srs", online=False) == ["big"]
    assert first("document:srs", long_document="big") == ["big"]                      # an own model: nothing goes online instead
    assert first("document:srs", long_document="big", document_c_srs="rovo") == ["rovo", "big"]
    assert first("document:lld", long_document="big", document_c_srs="rovo") == ["big"]
    assert first("requirements", **{"*": "small"}) == ["small", "big"]
    assert first("probe", **{"*": "small"}) == ["big"]                                # not a task of the project


async def test_a_paid_model_that_is_down_is_left_alone_for_a_while():
    from app.llm.providers.base import LLMRequest
    r = router()
    r.providers["r"].responder = lambda a, q: "__ERROR__"
    for _ in range(3):
        _, m = await r.complete(LLMRequest(system="", messages=[]), "requirements", WorkspaceLLMPolicy(allow_online=True))
        assert m.alias == "big"
    assert len(r.providers["r"].calls) == 1


def test_one_model_for_one_document_type(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        run_id, ws = to_review(client)
        w = client.get(f"/api/workspaces/{ws}").json()
        body = {k: w[k] for k in ("name", "platform", "description", "releases", "docs_site_url", "enabled_integrations")}
        body["llm_policy"] = {"allow_online": True, "data_classification": "internal", "route_overrides": {"document:user_manual": "online-x"}}
        assert client.put(f"/api/workspaces/{ws}", json=body).status_code == 200
        mid = next(d["master_id"] for d in library(client, ws))
        plan = {d["code"]: d["default_model"] for d in client.get(f"/api/library/features/{mid}/write").json()["documents"]}
        assert plan["I"] == "online-x" and plan["A"] == "local-good"
        assert client.post(f"/api/library/features/{mid}/write", json={"codes": ["I", "A"]}).status_code == 202
        settle(client, run_id)
        got = {d["code"]: d["latest"]["models"] for d in client.get(f"/api/library/features/{mid}/write").json()["documents"]}
        assert got["I"] == ["online-x"] and got["A"] == ["local-good"]


def test_a_model_is_called_only_when_something_changed(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        run_id, ws = to_review(client)
        fid = client.get(f"/api/runs/{run_id}/features").json()["features"][0]["id"]
        calls = c.router.providers["fake_local"].calls
        newest = lambda code: next(d for d in library(client, ws) if d["code"] == code and d["latest"])  # noqa: E731
        text = lambda d: client.get(f"/api/runs/{run_id}/documents/{d['id']}").json()["markdown"]  # noqa: E731
        ask = lambda *codes, **more: client.post(f"/api/runs/{run_id}/regenerate/preview", json={"items": [{"feature_id": fid, "code": x} for x in codes], **more})  # noqa: E731
        again = lambda *codes, **more: (client.post(f"/api/runs/{run_id}/regenerate", json={"items": [{"feature_id": fid, "code": x} for x in codes], **more}), settle(client, run_id))  # noqa: E731

        # nothing changed: said before, then a new version with the same text and without a model, even with an empty cache
        n, versions = len(calls), len(library(client, ws))
        plan = {d["code"]: d for d in ask("C", "F", "B").json()["documents"]}
        assert [plan[x]["changes"] for x in "CFB"] == [[], [], []] and plan["C"]["by_model"] and not plan["B"]["by_model"]
        assert len(calls) == n and len(library(client, ws)) == versions       # asking writes nothing
        c.cache.delete_prefix("llm")
        before = {x: text(newest(x)) for x in "CF"}
        again("C", "F")
        assert len(calls) == n and all(newest(x)["version"] == 2 and text(newest(x)) == before[x] for x in "CF")
        assert client.post("/api/library/documents/regenerate/preview", json={"ids": [newest("C")["id"]]}).json()["documents"][0]["changes"] == []

        # a person's edit is not a setting: the text that the app wrote comes back
        client.put(f"/api/runs/{run_id}/documents/{newest('C')['id']}/markdown", json={"markdown": before["C"] + "\n## Mine\n\nMy own words.\n"})
        settle(client, run_id)
        p = ask("C").json()["documents"][0]
        assert p["edited"] and p["changes"] == [] and (p["version"], p["written"]) == (3, 2)
        again("C")
        assert len(calls) == n and "My own words" not in text(newest("C"))

        # another prompt: the reason is named, and the model is asked
        mid = newest("C")["master_id"]
        client.put(f"/api/library/features/{mid}/prompts/srs", json={"extra": "Use short sentences."})
        p = {d["code"]: d for d in ask("C", "F", "I").json()["documents"]}
        assert p["C"]["changes"] == ["The master prompt has changed."] and p["F"]["changes"] == ["SRS is written again too."]
        again("C")
        assert len(calls) > n
        assert ask("C").json()["documents"][0]["changes"] == []
        # words about what should change, and another model, are changes too
        n = len(calls)
        again("C", feedback="Say more about roles.")
        assert len(calls) > n
        assert "local-guesser" in ask("C", model="local-guesser").json()["documents"][0]["changes"][0]
        # step 13 as a whole keeps what is unchanged
        whole = ask(whole=True).json()["documents"]
        # the SRS has a new version with the same words, so nothing that builds on it needs a model
        assert len(whole) > 5 and next(d for d in whole if d["code"] == "E")["changes"] == [] and next(d for d in whole if d["code"] == "B")["kept"]
        assert client.post(f"/api/runs/{run_id}/regenerate/preview", json={"items": []}, headers={"X-User": "bob"}).status_code == 403


def test_documents_from_the_code_of_chosen_repositories(make_container):
    """Optional: a document of a feature can use only some of the analysed repositories, such as the frontend."""
    c = make_container()
    with TestClient(create_app(c)) as client:
        run_id, ws = to_review(client)
        fid = client.get(f"/api/runs/{run_id}/features").json()["features"][0]["id"]
        calls = c.router.providers["fake_local"].calls
        newest = lambda code: next(d for d in library(client, ws) if d["code"] == code and d["latest"])  # noqa: E731
        text = lambda code: client.get(f"/api/runs/{run_id}/documents/{newest(code)['id']}").json()["markdown"]  # noqa: E731
        ask = lambda *codes, **more: client.post(f"/api/runs/{run_id}/regenerate/preview", json={"items": [{"feature_id": fid, "code": x} for x in codes], **more})  # noqa: E731
        again = lambda *codes, **more: (client.post(f"/api/runs/{run_id}/regenerate", json={"items": [{"feature_id": fid, "code": x} for x in codes], **more}), settle(client, run_id))  # noqa: E731

        plan = {d["code"]: d for d in ask("F", "C", "D").json()["documents"]}
        repos = plan["F"]["repositories"]
        assert len({r["kind"] for r in repos}) > 1 and all(r["used"] for r in repos)
        assert plan["C"]["repositories"] == []       # the SRS is not written from code
        front = [r["repo"] for r in repos if r["kind"] == "frontend"]
        others = [r["repo"] for r in repos if r["repo"] not in front]
        assert front and others

        # all of them by name is the same as no choice
        assert ask("F", repositories=front + others).json()["documents"][0]["changes"] == []
        p = ask("F", repositories=front).json()["documents"][0]
        assert len(p["changes"]) == 1 and front[0].split("/")[-1] in p["changes"][0]
        n, before = len(calls), {x: text(x) for x in "DF"}
        assert any(o.split("/")[-1] in before["D"] for o in others)
        again("D", "F", repositories=front)
        assert len(calls) > n
        assert f"Of the code, only {', '.join(front)} was used, as chosen." in text("F")
        assert "No endpoints were found" in text("D") or "taken from the Swagger file" in text("D")      # endpoints are in the backend
        state = {d["code"]: d["issues"] for d in client.get(f"/api/runs/{run_id}/documents").json()["documents"]}
        assert not [i for x in state.values() for i in x if i["severity"] == "error"]
        assert "different repositories" in next(i["message"] for i in state["G"] if i["check"] == "consistency")
        sent = [str(x) for x in calls[n:]]
        assert sent and not any(o in x for o in others for x in sent)      # the model never saw the code of the others

        # the choice is kept until somebody changes it, and is no change by itself
        p = ask("F").json()["documents"][0]
        assert p["changes"] == [] and [r["repo"] for r in p["repositories"] if r["used"]] == front
        n = len(calls)
        again("F")
        assert len(calls) == n and "as chosen" in text("F")
        again("D", "F", repositories=front + others)
        assert "as chosen" not in text("F") and all(text(x).split("## ")[1] == before[x].split("## ")[1] for x in "DF")

        # at least one that was read
        assert client.post(f"/api/runs/{run_id}/regenerate", json={"items": [{"feature_id": fid, "code": "F"}], "repositories": []}).status_code == 409
        assert ask("F", repositories=["someone/else"]).status_code == 409
        # the same from the list and from the feature's page
        d = newest("F")
        assert client.post("/api/library/documents/regenerate/preview", json={"ids": [d["id"]], "repositories": front}).json()["documents"][0]["changes"]
        assert client.post(f"/api/library/features/{d['master_id']}/write", json={"codes": ["F"], "repositories": front}).status_code == 202
        settle(client, run_id)
        assert "as chosen" in text("F")
