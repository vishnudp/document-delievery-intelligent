"""Step 3: several Jira issues ticked for one feature, and what later steps make of them."""
import json

from fastapi.testclient import TestClient

from app.domain.jira_lists import safe_words
from app.main import create_app
from tests.flow import approve, start, to_gate_b


def test_search_words_are_safe():
    assert safe_words('Q7 | Events "Hub" (MDO) AND x:y') == "Q7 Events Hub MDO and x y"


def test_one_feature_from_several_issues(make_container):
    with TestClient(create_app(make_container())) as client:
        def feature(run_id, text="Event Hub"):
            return next(f for f in client.get(f"/api/runs/{run_id}/features").json()["features"] if f["input_label"] == text)

        def choose(run_id):
            hub, tutor = feature(run_id), feature(run_id, "AI Tutor")
            url = f"/api/runs/{run_id}/features/{hub['id']}"
            found = client.get(f"{url}/issues", params={"q": "event hub"}).json()
            assert {e["key"] for e in found["epics"]} == {"MOCK-101", "MOCK-107"} and not found["error"]
            assert all(e["children"] for e in found["epics"]) and found["tickets"] == []
            assert client.get(f"{url}/issues", params={"q": "|"}).status_code == 422
            kid = found["epics"][0]["children"][0]["key"]
            use = lambda **b: client.post(f"{url}/resolve", json={"action": "issues", **b})
            assert use(keys=[]).status_code == 422
            assert "AI Tutor" in use(keys=["MOCK-101", tutor["jira_key"]]).json()["detail"]   # documented already
            assert use(keys=["MOCK-101", "MOCK-107"], name="AI Tutor").status_code == 200     # the other one has a Jira key
            one = use(keys=["MOCK-107"]).json()
            assert (one["jira_key"], one["jira_issues"], one["name"]) == ("MOCK-107", [], "Event Hub Analytics")
            both = use(keys=["MOCK-101", "mock-107"], name="Event Hub").json()
            assert both["jira_key"] is None and [i["key"] for i in both["jira_issues"]] == ["MOCK-101", "MOCK-107"]
            assert (both["name"], both["label"], both["resolution"]) == ("Event Hub", "Event Hub", "resolved") and kid

        run_id, ws_id = to_gate_b(client, decide=choose)
        src = next(f for f in client.get(f"/api/runs/{run_id}/sources").json()["features"] if f["feature"]["label"] == "Event Hub")
        by_key = {s["external_id"]: s for s in src["sources"] if s["category"] == "jira_issue"}
        assert {by_key[k]["doc_type"] for k in ("MOCK-101", "MOCK-107")} == {"epic"}
        assert {s["relation"] for s in by_key.values()} >= {"Child of MOCK-101", "Child of MOCK-107"}
        assert next(e for e in src["expectations"] if e["key"] == "jira_issue")["detail"] == "2 of 2 included."

        assert start(client, run_id, 11)["status"] == "completed"
        start(client, run_id, 12)
        approve(client, run_id, 12)
        assert start(client, run_id, 13)["status"] == "completed"
        docs = client.get(f"/api/runs/{run_id}/documents").json()["documents"]
        a = next(d for d in docs if d["code"] == "A" and d["title"].startswith("Event Hub"))
        text = json.dumps(client.get(f"/api/runs/{run_id}/documents/{a['id']}").json())
        assert "MOCK-101" in text and "MOCK-107" in text

        # the choice is remembered: for step 3 of the same or another run, and for a run from the feature list
        m = next(m for m in client.get(f"/api/library/features?workspace_id={ws_id}").json()["features"] if m["name"] == "Event Hub")
        assert [i["key"] for i in m["jira_issues"]] == ["MOCK-101", "MOCK-107"]
        new = client.post("/api/library/runs", json={"workspace_id": ws_id, "feature_ids": [m["id"]]}).json()["run_id"]
        assert [i["key"] for i in feature(new)["jira_issues"]] == ["MOCK-101", "MOCK-107"] and feature(new)["master_id"] == m["id"]
        client.post(f"/api/runs/{run_id}/stages/3/reopen")
        start(client, run_id, 3)
        again = feature(run_id)
        assert again["resolution"] == "resolved" and len(again["jira_issues"]) == 2 and "before" in again["notes"][0]
        url = f"/api/runs/{run_id}/features/{again['id']}/resolve"
        assert client.post(url, json={"action": "manual", "name": "Event Hub"}).json()["jira_issues"] == []


def test_confluence_download_addresses():
    import re
    from app.tools.confluence import DOWNLOAD
    assert re.search(DOWNLOAD, "/download/attachments/91011/criteria.docx")
    assert re.search(DOWNLOAD, "/rest/api/content/123/child/attachment/att456/download")
    assert not re.search(DOWNLOAD, "/rest/api/content/123") and not re.search(DOWNLOAD, "/rest/api/user/current")
