"""QA Intelligence (Xray, Zephyr Scale) and design links (Figma, Miro): connectors that only read, on demonstration data."""
from __future__ import annotations

from sqlalchemy import select

from app.delivery.models import DiSourceLink, DiTestCase, DiTestRun, DiWorkItem
from app.models import Workspace
from tests.test_delivery_foundation import PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_hierarchy import get
from tests.test_delivery_pending import put_config

STORIES = {"DDMD-7": "Sign in with OTP", "DDMD-12": "Upload documents", "DDMD-15": "Document viewer", "DDMD-16": "Payment gateway",
           "DDMD-17": "Payment receipts", "DDMD-20": "Refunds"}


def _stories(d) -> dict[str, str]:
    with d.c.session_factory() as db:
        ws = db.get(Workspace, d.ws)
        for key, title in STORIES.items():
            db.add(DiWorkItem(tenant_id=ws.tenant_id, project_id=ws.id, key=key, title=title, kind="story",
                              custom={"req_id": "REQ-PAY-F-003"} if key == "DDMD-20" else {}))
        db.commit()
        return {i.key: i.id for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == ws.id))}


def test_xray_and_zephyr_record_cases_and_results_once(di):  # noqa: F811
    d = di
    put_config(d, "module.qa.enabled", True)
    ids = _stories(d)
    kinds = {k["kind"]: k for k in get(d, "/connectors")["kinds"]}
    assert kinds["xray"]["mode"] == "mock" and kinds["zephyr"]["needs"] == ["project"]
    post(d, "/connectors", {"name": "Xray", "kind": "xray", "settings": {}}, PM, 422)                       # needs the JQL
    xray = post(d, "/connectors", {"name": "Xray", "kind": "xray", "settings": {"jql": "project = DDMD AND issuetype = Test"}}, PM, 201).json()
    r = post(d, f"/connectors/{xray['id']}/pull", {}, PM, 201).json()
    assert r["mock"] and r["tests"]["new case"] == 5 and "Xray" in r["summary"]
    with d.c.session_factory() as db:
        cases = {c.key: c for c in db.scalars(select(DiTestCase).where(DiTestCase.project_id == d.ws))}
        assert cases["XR-101"].item_id == ids["DDMD-7"] and cases["XR-103"].item_id == ids["DDMD-12"]
        runs = {(db.get(DiTestCase, x.case_id).key, x.result, x.source) for x in db.scalars(select(DiTestRun).where(DiTestRun.project_id == d.ws))}
        assert ("XR-103", "failed", "xray") in runs and ("XR-104", "blocked", "xray") in runs
        assert not any(k == "XR-105" for k, _, _ in runs)                                                      # not executed: no result
    again = post(d, f"/connectors/{xray['id']}/pull", {}, PM, 201).json()
    assert again["tests"].get("unchanged") == 4 and "result" not in again["tests"]                         # nothing twice
    zephyr = post(d, "/connectors", {"name": "Zephyr", "kind": "zephyr", "settings": {"project": "ddmd"}}, PM, 201).json()
    z = post(d, f"/connectors/{zephyr['id']}/pull", {}, PM, 201).json()
    assert z["tests"] == {"result": 4, "not run": 1} and "Zephyr Scale" in z["summary"]        # same titles: the same cases, results of its own


def test_figma_and_miro_link_designs_to_the_stories_they_name(di):  # noqa: F811
    d = di
    ids = _stories(d)
    figma = post(d, "/connectors", {"name": "Screens", "kind": "figma", "settings": {"file": "https://www.figma.com/design/DemoFile0001/Screens"}}, PM, 201).json()
    r = post(d, f"/connectors/{figma['id']}/pull", {}, PM, 201).json()
    assert r["mock"] and r["links"] == {"added": 4, "updated": 0, "removed": 0, "unmatched": 1}            # the style guide names no story
    assert post(d, f"/connectors/{figma['id']}/pull", {}, PM, 201).json()["links"]["added"] == 0
    miro = post(d, "/connectors", {"name": "Workshop", "kind": "miro", "settings": {"board": "uXjVDemo0001="}}, PM, 201).json()
    m = post(d, f"/connectors/{miro['id']}/pull", {}, PM, 201).json()
    assert m["links"]["added"] == 2                                                                       # DDMD-17, and REQ-PAY-F-003 → DDMD-20
    with d.c.session_factory() as db:
        got = {(db.get(DiWorkItem, x.entity_id).key, x.source_system) for x in db.scalars(select(DiSourceLink).where(
            DiSourceLink.project_id == d.ws, DiSourceLink.source_system.in_(("figma", "miro"))))}
    assert got == {("DDMD-7", "figma"), ("DDMD-15", "figma"), ("DDMD-16", "figma"), ("DDMD-17", "miro"), ("DDMD-20", "miro")}
    assert ids["DDMD-7"]


# ------------------------------------------------------------------ Slack, and the automation webhook (n8n, Temporal)

def test_slack_and_signed_automation_events_after_commit(di, monkeypatch):  # noqa: F811
    import hashlib
    import hmac
    import json

    from app.config import settings
    from app.core import register
    from app.delivery import notify
    d = di
    sent: list[tuple[str, bytes, dict]] = []
    monkeypatch.setattr(notify, "_post", lambda url, body, headers, what: sent.append((url, body, headers)))
    monkeypatch.setattr(settings, "automation_webhook_secret", "s3cret")
    base = f"/api/projects/{d.ws}/delivery/config"
    assert d.client.put(f"{base}/notify.slack_webhook", json={"value": "https://hooks.slack.com/services/T/B/x"}).status_code == 200
    assert d.client.put(f"{base}/automation.webhook_url", json={"value": "https://n8n.example.com/webhook/docgen"}).status_code == 200
    with d.c.session_factory() as db:
        ws = db.get(Workspace, d.ws)
        dec = register.propose(db, ws.tenant_id, ws.id, "workflow.continue", {}, actor="pia", title="Go on with the sprint review")
        slack = [s for s in sent if "slack" in s[0]]
        assert slack and b"Decision #1 waits" in slack[0][1]                                   # the chat notice goes at once
        assert not [s for s in sent if "n8n" in s[0]]                                          # the event waits for the commit
        db.commit()
        events = [s for s in sent if "n8n" in s[0]]
        assert len(events) == 1 and events[0][2]["X-Docgen-Event"] == "decision.proposed"
        body = events[0][1]
        assert events[0][2]["X-Docgen-Signature"] == "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
        assert json.loads(body)["decision"]["number"] == dec.number
        register.decide(db, dec, "lena", "reject", reason="Not now")
        db.rollback()                                                                          # rolled back: never announced
        assert len([s for s in sent if "n8n" in s[0]]) == 1
    monkeypatch.setattr(settings, "automation_webhook_secret", None)
    with d.c.session_factory() as db:
        ws = db.get(Workspace, d.ws)
        register.propose(db, ws.tenant_id, ws.id, "workflow.continue", {}, actor="pia", title="Again")
        db.commit()
    assert len([s for s in sent if "n8n" in s[0]]) == 1                                        # without the secret nothing is sent


# ------------------------------------------------------------------ the traceability hub

def test_trace_hub_follows_a_story_from_requirement_to_production(di):  # noqa: F811
    from datetime import date, datetime, timezone

    from app.delivery.models import DiBuild, DiCodeChange, DiDeployment, DiIncident
    d = di
    ids = _stories(d)
    figma = post(d, "/connectors", {"name": "Screens", "kind": "figma", "settings": {"file": "DemoFile0001"}}, PM, 201).json()
    post(d, f"/connectors/{figma['id']}/pull", {}, PM, 201)
    now = datetime(2026, 12, 20, tzinfo=timezone.utc)
    with d.c.session_factory() as db:
        ws = db.get(Workspace, d.ws)
        t = dict(tenant_id=ws.tenant_id, project_id=ws.id)
        db.get(DiWorkItem, ids["DDMD-7"]).custom = {"req_id": "REQ-AUTH-F-001"}
        db.get(DiWorkItem, ids["DDMD-7"]).status = "done"
        db.add(DiCodeChange(**t, kind="pull_request", repo="org/app", ref="42", title="DDMD-7 OTP sign-in", status="merged", item_keys=["DDMD-7"], opened_at=now))
        db.add(DiCodeChange(**t, kind="commit", repo="org/app", ref="abc123", title="DDMD-7 add OTP", status="pushed", item_keys=["DDMD-7"], opened_at=now))
        db.add(DiBuild(**t, pipeline="ci", repo="org/app", branch="main", commit_sha="abc123", status="succeeded", started_at=now, source_id="b1"))
        db.add(DiDeployment(**t, environment="production", version="1.4.0", status="succeeded", build_ref="ci#1", source="cicd",
                            deployed_at=now, created_by="x", commit_sha="abc123"))
        case = DiTestCase(**t, key="TC-1", title="OTP works", item_id=ids["DDMD-7"])
        db.add(case)
        db.flush()
        db.add(DiTestRun(**t, case_id=case.id, result="passed", executed_on=date(2026, 12, 19)))
        db.add(DiIncident(**t, key="INC-1", title="OTP SMS late", severity="sev3", status="open", environment="production", service="auth",
                          version="1.4.0", started_at=now, item_keys=["DDMD-7"], created_by="x"))
        db.commit()
    r = d.client.get(f"{d.base}/trace", headers={"X-User": PM}).json()
    row = next(x for x in r["rows"] if x["key"] == "DDMD-7")
    assert row["reached"] == "production" and row["requirement"]["id"] == "REQ-AUTH-F-001" and len(row["designs"]) == 2
    assert row["code"] == {**row["code"], "pull_requests": 1, "merged": 1, "commits": 1} and row["builds"]["succeeded"] == 1
    assert row["tests"] == {"cases": 1, "passed": 1} and row["deployments"][0]["environment"] == "production"
    assert row["gaps"] == ["open incident"] and row["incidents"][0]["key"] == "INC-1"
    other = next(x for x in r["rows"] if x["key"] == "DDMD-17")
    assert other["reached"] is None and "no requirement" in other["gaps"] and "no test case" in other["gaps"]
    assert r["summary"]["with_production"] == 1 and r["summary"]["items"] == len(STORIES)
    # the Assistant answers from the same hub
    h = {"X-User": PM}
    cid = d.client.post("/api/assistant/conversations", json={}, headers=h).json()["id"]
    a = d.client.post(f"/api/assistant/conversations/{cid}/messages", json={"text": "Trace DDMD-7 from requirement to production", "page": {"project_id": d.ws}},
                      headers=h).json()
    assert a["intent"] == "delivery.traceability" and "DDMD-7 reaches production" in a["text"] and "open incident" in a["text"], (a["intent"], a["text"])
