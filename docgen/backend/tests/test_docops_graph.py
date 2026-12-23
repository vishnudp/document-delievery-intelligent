"""Knowledge graph, traceability matrix and Markdown packs of continuous documentation, on a published mock run with a few
Delivery Intelligence rows (a story, a test case linked to it, a merged pull request, deployments, an environment, incidents)."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.delivery.models import (DiCodeChange, DiDeployment, DiEnvironment, DiIncident, DiTestCase, DiWorkItem)
from app.docops import graph as kg
from app.docops import packs
from app.docops.core import base_run, load, tenant_of
from app.main import create_app
from tests.flow import published_run


def _edge(g, a, b, kind):
    return any(e["from"] == a and e["to"] == b and e["kind"] == kind for e in g["edges"])


def test_graph_traceability_and_packs(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, ws_id = published_run(client)
        c = client.app.state.container
        with c.session_factory() as db:
            # ---- without Delivery rows: no failure, no test or pull request nodes
            facts = load(db, base_run(db, ws_id))
            g0 = kg.build(db, facts)
            assert "test" not in g0["counts"] and "pull_request" not in g0["counts"]
            assert "No merged pull requests recorded." in packs.release_notes(db, facts)
            ops0 = packs.operations(db, facts)
            assert "No environments recorded." in ops0 and "No open incidents recorded." in ops0

            tenant = tenant_of(db, ws_id)
            now = datetime.now(timezone.utc)
            item = DiWorkItem(tenant_id=tenant, project_id=ws_id, key="MOCK-101", kind="story", title="Event Hub")
            db.add(item)
            db.flush()
            db.add_all([
                DiTestCase(tenant_id=tenant, project_id=ws_id, key="TC-1", title="Lists events of the department", item_id=item.id,
                           kind="automated", automation_ref="tests/events.spec.ts > lists events"),
                DiCodeChange(tenant_id=tenant, project_id=ws_id, kind="pull_request", repo="mock-org/event-service", ref="42",
                             title="Archive events", author="dev1", status="merged", item_keys=["MOCK-101"],
                             merged_at=now + timedelta(minutes=1)),
                DiCodeChange(tenant_id=tenant, project_id=ws_id, kind="pull_request", repo="other-org/unrelated", ref="7",
                             title="Unrelated", status="merged", item_keys=["OTHER-1"], merged_at=now),
                DiEnvironment(tenant_id=tenant, project_id=ws_id, name="production", kind="production",
                              url="https://events.example.org", owner="ops-team", status="available"),
                DiDeployment(tenant_id=tenant, project_id=ws_id, environment="production", version="1.4.0", status="succeeded",
                             deployed_at=now - timedelta(days=2)),
                DiDeployment(tenant_id=tenant, project_id=ws_id, environment="production", version="1.5.0", status="rolled_back",
                             deployed_at=now + timedelta(minutes=2)),
                DiIncident(tenant_id=tenant, project_id=ws_id, key="INC-1", title="Events list times out", kind="performance",
                           status="resolved", service="event-service", resolved_at=now,
                           cause={"kind": "database", "title": "MongoDB index missing"}),
                DiIncident(tenant_id=tenant, project_id=ws_id, key="INC-2", title="Publish fails", kind="error",
                           status="open", service="event-service"),
            ])
            db.commit()

            facts = load(db, base_run(db, ws_id))
            g = kg.build(db, facts)
            assert g["run_id"] == run_id
            hub = next(f for f in facts.features if f.jira_key == "MOCK-101")
            ids = {n["id"]: n for n in g["nodes"]}
            fnode = f"feature:{hub.id}"
            assert ids["repo:mock-org/event-service"]["type"] == "service"
            assert ids["repo:mock-org/event-service"]["label"] == "event-service"
            assert ids["repo:mock-org/igot-portal"]["meta"]["kind"] == "frontend"
            assert _edge(g, "req:MOCK-101-FR-001", fnode, "specifies")
            assert _edge(g, "story:MOCK-1011", fnode, "part_of") and _edge(g, "story:MOCK-101", fnode, "part_of")
            assert _edge(g, "req:MOCK-101-FR-001", "story:MOCK-101", "from")
            assert _edge(g, "api:GET /api/events", "repo:mock-org/event-service", "implemented_in")
            calls = next(e for e in g["edges"] if e["kind"] == "calls")
            assert (calls["from"], calls["to"]) == ("repo:mock-org/igot-portal", "repo:mock-org/event-service")
            assert calls["label"] == "2 calls"
            assert _edge(g, "repo:mock-org/event-service", "datastore:MongoDB", "stores")
            assert _edge(g, "model:mock-org/event-service:Event", "repo:mock-org/event-service", "in")
            assert _edge(g, "req:MOCK-101-FR-001", "api:GET /api/events", "realised_by")
            assert _edge(g, f"doc:{hub.id}:D", fnode, "documents")
            assert _edge(g, f"doc:{hub.id}:D", "api:GET /api/events", "cites")
            assert _edge(g, f"doc:{hub.id}:G", "model:mock-org/event-service:Event", "cites")
            assert _edge(g, f"doc:{hub.id}:C", "req:MOCK-101-FR-001", "cites")
            assert _edge(g, "test:TC-1", "story:MOCK-101", "verifies")
            assert _edge(g, "pr:mock-org/event-service#42", "repo:mock-org/event-service", "changes")
            assert _edge(g, "pr:mock-org/event-service#42", "story:MOCK-101", "implements")
            assert "pr:other-org/unrelated#7" not in ids
            assert ids[f"doc:{hub.id}:C"]["meta"]["code"] == "C" and ids[f"doc:{hub.id}:C"]["label"] == "Event Hub: SRS"
            assert g["counts"]["requirement"] >= 5 and g["counts"]["document"] >= 16

            # ---- neighbourhood
            n = kg.neighbourhood(g, "req:MOCK-101-FR-001", depth=1)
            nid = {x["id"] for x in n["nodes"]}
            assert {"req:MOCK-101-FR-001", fnode, "story:MOCK-101", "api:GET /api/events"} <= nid
            assert "test:TC-1" not in nid and "datastore:MongoDB" not in nid
            n2 = kg.neighbourhood(g, "req:MOCK-101-FR-001", depth=2, types=["test", "service"])
            assert {x["type"] for x in n2["nodes"]} == {"requirement", "test", "service"}
            assert "test:TC-1" in {x["id"] for x in n2["nodes"]}
            assert kg.neighbourhood(g, "req:NOPE")["nodes"] == []

            # ---- traceability
            t = kg.traceability(g)
            assert [c["key"] for c in t["columns"]][:2] == ["requirement", "statement"]
            rows = {r["requirement"]: r for r in t["rows"]}
            fr1 = rows["MOCK-101-FR-001"]
            assert "MOCK-101" in fr1["stories"] and "GET /api/events" in fr1["apis"]
            assert fr1["repositories"] == ["event-service"] and fr1["tests"] and "C" in fr1["documents"]
            assert "no test" not in fr1["flags"] and "no API" not in fr1["flags"]
            tutor = [r for r in t["rows"] if r["requirement"].startswith("MOCK-103")]
            assert tutor and all("no API" in r["flags"] and "no test" in r["flags"] for r in tutor)
            md = kg.traceability_markdown(t)
            assert md.startswith("# Traceability matrix") and "| MOCK-101-FR-001 |" in md and "no test" in md

            # ---- packs
            assert set(packs.PACKS) == {"traceability", "release-notes", "operations"}
            for key, (title, fn) in packs.PACKS.items():
                assert fn(db, facts).startswith("# "), key
            rn = packs.release_notes(db, facts)
            assert "### MOCK-101" in rn and "mock-org/event-service#42 Archive events" in rn
            assert "1.5.0 rolled back" in rn and "1.4.0" in rn
            assert "git revert" in rn and "Branch: docs/run-" in rn
            ops = packs.operations(db, facts)
            assert "https://events.example.org" in ops and "ops-team" in ops
            assert "### event-service (backend)" in ops and "`GET /api/events`" in ops and "MongoDB" in ops
            assert "INC-2" in ops and "MongoDB index missing" in ops
            assert "MongoDB is reachable from event-service" in ops and "performance (1)" in ops
