"""Features that use uploaded files instead of Jira and Confluence: one, some or all."""
from fastapi.testclient import TestClient

from app.main import create_app
from tests.flow import start
from tests.test_stage1_api import wait_for
from tests.test_stage2_api import ready_run

TEXT = b"Learners must be able to register for an event. Organisers must be able to close the registration."


def feats(client, run):
    return {f["input_label"]: f for f in client.get(f"/api/runs/{run}/features").json()["features"]}


def sources(client, run):
    return {f["feature"]["label"]: f for f in client.get(f"/api/runs/{run}/sources").json()["features"]}


def upload(client, run, f, name="Scope.txt", text=TEXT):
    return client.post(f"/api/runs/{run}/features/{f['id']}/source-files", params={"name": name}, content=text)


def calls(c, monkeypatch):
    """What is asked of Jira and Confluence."""
    seen, real = [], c.tools.call

    async def call(name, args, *a, **k):
        seen.append((name, str(args)))
        return await real(name, args, *a, **k)
    monkeypatch.setattr(c.tools, "call", call)
    return seen


def to_step3(client, text="Event Hub\nMOCK-103\nAI Assessment Tools", **more):
    run = ready_run(client)
    assert client.post(f"/api/runs/{run}/imports", json={"name": "d", "text": text, **more}).status_code == 202
    wait_for(client, run, 2)
    return run


def to_step6(client, run):
    assert client.post(f"/api/runs/{run}/stages/3/confirm").status_code == 200
    for n in (4, 5):
        start(client, run, n)
        assert client.post(f"/api/runs/{run}/stages/{n}/confirm").status_code == 200
    return start(client, run, 6)


def test_one_feature_by_files_the_others_by_jira(make_container, monkeypatch):
    c = make_container()
    with TestClient(create_app(c)) as client:
        run = to_step3(client)
        batch = client.get(f"/api/runs/{run}").json()["stages"][1]["output"]["batch_id"]
        e = next(x for x in client.get(f"/api/imports/{batch}").json()["entries"] if x["name"] == "Event Hub")
        assert client.patch(f"/api/imports/{batch}/entries", json={"entry_ids": [e["id"]], "files_only": True}).status_code == 200
        assert client.get(f"/api/imports/{batch}").json()["entries"][0]["included"]      # only what was sent changes
        start(client, run, 3)
        f = feats(client, run)
        hub = f["Event Hub"]
        assert hub["files_only"] and hub["resolution"] == "manual" and not hub["jira_key"] and f["MOCK-103"]["jira_key"] == "MOCK-103"
        up = upload(client, run, hub)
        assert up.status_code == 201, up.text
        assert upload(client, run, f["MOCK-103"], "Extra.txt").status_code == 201        # both together work too

        start(client, run, 3)       # the choice and the files stay
        hub = feats(client, run)["Event Hub"]
        assert hub["files_only"] and [x["title"] for x in hub["files"]] == ["Scope.txt"]
        assert to_step6(client, run)["status"] == "awaiting_review"
        s = sources(client, run)
        assert [x["title"] for x in s["Event Hub"]["sources"]] == ["Scope.txt"]
        assert any(x["category"] == "jira_issue" for x in s["AI Tutor (MOCK-103)"]["sources"])
        need = {x["key"]: x for x in s["Event Hub"]["expectations"]}
        assert need["requirements_doc"]["status"] == "met" and "user_stories" not in need

        # back to Jira in step 6: the issue is found again, and discovery reads it
        fid = s["Event Hub"]["feature"]["id"]
        r = client.put(f"/api/runs/{run}/features/files-only", json={"feature_ids": [fid], "files_only": False}).json()
        assert r == {"changed": 1, "undecided": [], "discover_again": True}
        start(client, run, 6)
        now = sources(client, run)["Event Hub (MOCK-101)"]
        assert {"jira_issue", "attachment"} <= {x["category"] for x in now["sources"]}
        # and to files again: what was found is gone, the file stays
        client.put(f"/api/runs/{run}/features/files-only", json={"feature_ids": [fid], "files_only": True})
        assert [x["title"] for x in sources(client, run)["Event Hub"]["sources"]] == ["Scope.txt"]


def test_all_features_at_once(make_container, monkeypatch):
    c = make_container()
    with TestClient(create_app(c)) as client:
        run = to_step3(client, files_only=True)
        seen = calls(c, monkeypatch)
        start(client, run, 3)
        f = feats(client, run)
        assert all(x["files_only"] and x["resolution"] == "manual" for x in f.values()) and len(f) == 3
        for x in f.values():
            assert upload(client, run, x, f"{x['name']}.txt").status_code == 201
        assert to_step6(client, run)["status"] == "awaiting_review"
        assert not [n for n, _ in seen if n.startswith(("jira.", "confluence."))]
        assert all([y["category"] for y in x["sources"]] == ["attachment"] for x in sources(client, run).values())

        # in step 3 all go back to Jira, then one to files
        assert client.post(f"/api/runs/{run}/stages/3/reopen").status_code in (200, 202)
        start(client, run, 3)
        r = client.put(f"/api/runs/{run}/features/files-only", json={"files_only": False}).json()
        f = feats(client, run)
        assert r["changed"] == 3 and {x["jira_key"] for x in f.values()} == {"MOCK-101", "MOCK-102", "MOCK-103"}
        assert all(len(x["files"]) == 1 for x in f.values())
        client.put(f"/api/runs/{run}/features/files-only", json={"feature_ids": [f["Event Hub"]["id"]], "files_only": True})
        f = feats(client, run)
        assert f["Event Hub"]["files_only"] and not f["MOCK-103"]["files_only"]
        x = f["Event Hub"]
        assert client.delete(f"/api/runs/{run}/features/{x['id']}/source-files/{x['files'][0]['id']}").status_code == 200
        assert feats(client, run)["Event Hub"]["files"] == []


def test_a_later_run_remembers_it(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        run = to_step3(client, "Event Hub\nMOCK-103")
        start(client, run, 3)
        f = feats(client, run)["MOCK-103"]
        before = f["master_id"]
        client.put(f"/api/runs/{run}/features/files-only", json={"feature_ids": [f["id"]], "files_only": True})
        f = feats(client, run)["MOCK-103"]
        assert f["master_id"] == before and f["name"] == "AI Tutor"      # the same feature, so its versions go on counting
        upload(client, run, f)
        to_step6(client, run)
        assert client.put(f"/api/runs/{run}/features/files-only", json={"files_only": True}).status_code == 200
        assert client.put(f"/api/runs/{run}/features/files-only", json={"files_only": False, "feature_ids": ["x"]}).status_code == 404
        ws = client.get(f"/api/runs/{run}").json()["workspace_id"]
        new = client.post("/api/library/runs", json={"workspace_id": ws, "feature_ids": [before]})
        assert new.status_code == 201, new.text
        run2 = new.json()["run_id"]
        wait_for(client, run2, 5)
        f = feats(client, run2)["AI Tutor"]
        assert f["files_only"] and f["master_id"] == before and [x["title"] for x in f["files"]] == ["Scope.txt"]

        # a list that names it, by its key or by its title
        for text in ("MOCK-103\nAccess Control", "AI Tutor\nAccess Control"):
            assert client.post(f"/api/runs/{run2}/stages/2/reopen").status_code in (200, 202)
            client.post(f"/api/runs/{run2}/imports", json={"name": "again", "text": text})
            wait_for(client, run2, 2)
            start(client, run2, 3)
            f = feats(client, run2)
            mine = f.get("MOCK-103") or f["AI Tutor"]
            assert mine["files_only"] and mine["master_id"] == before and [x["title"] for x in mine["files"]] == ["Scope.txt"]
            assert not f["Access Control"]["files_only"]
