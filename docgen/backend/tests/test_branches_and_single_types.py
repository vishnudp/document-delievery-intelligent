"""Branches set per repository, and document types added for one feature."""
import asyncio

from fastapi.testclient import TestClient

from app.main import create_app
from app.pipeline.handlers.stage06_sources import RepoCache
from app.tools.base import ToolResult
from tests.flow import start
from tests.test_stage1_api import wait_for
from tests.test_stage2_api import ready_run

SECTIONS = [{"title": "Summary", "guidance": "What changed and why."}]


def _to_step5(client):
    run_id = ready_run(client)
    client.post(f"/api/runs/{run_id}/imports", json={"name": "d", "text": "Event Hub\nAI Tutor"})
    wait_for(client, run_id, 2)
    for n in (3, 4):
        start(client, run_id, n)
        assert client.post(f"/api/runs/{run_id}/stages/{n}/confirm").status_code == 200
    start(client, run_id, 5)
    return run_id, client.get(f"/api/runs/{run_id}").json()["workspace_id"]


def test_document_type_for_one_feature(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, _ = _to_step5(client)

        def docs():
            return [f["documents"] for f in client.get(f"/api/runs/{run_id}/features").json()["features"]]

        def put(mode, ids, **kw):
            assert client.put(f"/api/runs/{run_id}/features/documents", json={"feature_ids": ids, "mode": mode, **kw}).status_code == 200

        ids = [f["id"] for f in client.get(f"/api/runs/{run_id}/features").json()["features"]]
        put("all", ids)
        url = f"/api/runs/{run_id}/document-types"
        assert client.post(url, json={"title": "Release notes", "sections": SECTIONS, "feature_id": "nope"}).status_code == 404
        r = client.post(url, json={"title": "Release notes", "sections": SECTIONS, "feature_id": ids[0]})
        assert r.status_code == 201 and r.json()["optional"] is True
        code = r.json()["code"]
        assert code in docs()[0] and code not in docs()[1]
        # "All", "Recommended" and running the step again keep it to that feature
        for mode in ("all", "recommended"):
            put(mode, ids)
            start(client, run_id, 5)
            assert code in docs()[0] and code not in docs()[1], mode
        # another feature can use it by choice, and keeps it
        put("custom", [ids[1]], documents=["A", code])
        put("all", ids)
        assert code in docs()[1]
        # a second type for the same feature
        second = client.post(url, json={"title": "Support guide", "sections": SECTIONS, "feature_id": ids[0]}).json()["code"]
        assert {code, second} <= set(docs()[0]) and second not in docs()[1]


def test_branch_per_repository(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, ws = _to_step5(client)
        client.post(f"/api/workspaces/{ws}/repositories", json={"full_name": "mock-org/event-service", "kind": "backend"})
        repo = client.get(f"/api/workspaces/{ws}/repositories").json()[0]
        assert "release/q12" in client.get(f"/api/workspaces/{ws}/repositories/{repo['id']}/branches").json()["branches"]
        url = f"/api/runs/{run_id}/repositories/{repo['id']}/branch"
        bad = client.put(url, json={"branch": "nope"})
        assert bad.status_code == 422 and "GitHub is not connected" in bad.json()["detail"]
        # set before discovery: discovery uses it
        assert client.put(url, json={"branch": "main"}).json()["branch"] == "main"
        assert client.post(f"/api/runs/{run_id}/stages/5/confirm").status_code == 200
        start(client, run_id, 6)

        def rows():
            return [f["repositories"][0] for f in client.get(f"/api/runs/{run_id}/sources").json()["features"]]

        def state():
            return [(r["selected_branch"], r["selection_method"], r["needs_choice"]) for r in rows()]

        assert state() == [("main", "repository", False)] * 2
        # one feature has its own branch; the repository's branch does not replace it
        own = f"/api/runs/{run_id}/feature-repos/{rows()[0]['id']}"
        assert client.put(own, json={"branch": "experiment/spike-cache"}).status_code == 200
        r = client.put(url, json={"branch": "release/q12"}).json()
        assert (r["applied"], r["kept"]) == (1, 1)
        want = [("experiment/spike-cache", "manual", False), ("release/q12", "repository", False)]
        assert state() == want
        start(client, run_id, 6)
        assert state() == want
        # picking the repository's branch makes the feature follow the repository again; None is automatic
        client.put(own, json={"branch": "release/q12"})
        assert client.put(url, json={"branch": None}).json()["applied"] == 2
        assert rows()[1]["selected_branch"] == "develop" and rows()[1]["selection_method"] == "automatic"
        client.post(f"/api/runs/{run_id}/stages/6/confirm")
        if client.get(f"/api/runs/{run_id}").json()["stages"][5]["status"] == "completed":
            assert client.put(url, json={"branch": "main"}).status_code == 409


def test_chosen_branches_are_read_in_a_repository_with_many():
    names = [f"a/topic-{i:03}" for i in range(250)] + ["develop", "release/4.8.9", "x/KB-12-thing", "z-custom"]

    class Tools:
        async def call(self, name, args):
            if name == "git.get_repo":
                return ToolResult(ok=True, data={"default_branch": "develop"})
            if name == "git.list_branches":
                page = names[(args["page"] - 1) * 100: args["page"] * 100]
                return ToolResult(ok=True, data=[{"name": n, "commit": {"sha": "s-" + n}} for n in page])
            if name == "git.branch_heads":
                return ToolResult(ok=False, error="unknown tool")      # falls back to reading the branches one by one
            return ToolResult(ok=args["ref"] != "gone", data={"sha": "c-" + args["ref"], "date": "2026-01-01"} if args["ref"] != "gone" else None)

    data = asyncio.run(RepoCache(Tools(), {"o/r": {"z-custom", "gone"}}, ["kb-12"])._load("o/r"))
    got = [b["name"] for b in data["branches"]]
    assert {"z-custom", "develop", "release/4.8.9", "x/KB-12-thing"} <= set(got) and "gone" not in got
