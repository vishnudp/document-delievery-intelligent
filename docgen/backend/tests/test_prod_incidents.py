"""Incident intelligence (app/delivery/intel/prod_incidents.py, app/tools/prod_incidents.py): the PagerDuty and ServiceNow change request
connectors (mock and live, read only), incident identification from alerts, the correlation chain deployment → commit → pull request → story →
release with its rules, agreement with Root cause intelligence, MTTA and MTTR, permissions, the module switch, the demo and the assistant."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from app.delivery.models import (DiAlert, DiBuild, DiBuildArtifact, DiChangeRequest, DiCodeChange, DiDeployment, DiIncident, DiServiceVersion,
                                 DiWorkItem)
from app.models import AuditEvent, Workspace
from tests.test_delivery_foundation import DEV, LEAD, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_phases import ph  # noqa: F401  (ph is a fixture)
from tests.test_intel_operations import add, ins, routes_to, section, tiles

NOW = datetime.now(timezone.utc).replace(microsecond=0)


@pytest.fixture
def pi(ph):  # noqa: F811
    d = ph
    for m in ("environments", "monitoring", "root_cause", "incidents"):
        r = d.client.put(f"{d.base}/config/module.{m}.enabled", json={"value": True})
        assert r.status_code == 200, (m, r.text)
    with d.c.session_factory() as db:
        d.tenant = db.get(Workspace, d.ws).tenant_id
    return d


def connector(d, name, kind, **settings):
    r = post(d, "/connectors", {"name": name, "kind": kind, "settings": settings}, user=PM)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def pull(d, sid):
    return post(d, f"/connectors/{sid}/pull", {}, user=PM, status=201).json()


def incident(d, key):
    with d.c.session_factory() as db:
        i = db.scalar(select(DiIncident).where(DiIncident.project_id == d.ws, DiIncident.key == key))
        db.expunge(i)
        return i


def alert(ext, service, severity, minutes_ago, status="firing", environment="production", metric="", title=None):
    return DiAlert(source="prometheus", external_id=ext, title=title or f"{service} {severity}", service=service, environment=environment, severity=severity,
                   status=status, metric=metric, started_at=NOW - timedelta(minutes=minutes_ago))


# ------------------------------------------------------------------ connectors in mock mode

def test_pagerduty_and_servicenow_changes_pull_once(pi):
    d = pi
    kinds = {k["kind"]: k for k in d.client.get(f"{d.base}/connectors").json()["kinds"]}
    assert kinds["pagerduty"]["mode"] == "mock" and kinds["pagerduty"]["brings"] == "incidents" and "service_map" in kinds["pagerduty"]["fields"]
    assert kinds["servicenow_changes"]["brings"] == "change requests"
    pd = connector(d, "PagerDuty", "pagerduty")
    got = pull(d, pd)
    assert got["mock"] and got["incidents"] == {"added": 5, "updated": 0, "unchanged": 0}, got
    again = pull(d, pd)
    assert again["incidents"]["added"] == 0 and again["incidents"]["unchanged"] == 5, again          # nothing twice
    p1, p2, p4 = incident(d, "PD-101"), incident(d, "PD-102"), incident(d, "PD-104")
    assert (p1.severity, p1.status, p1.service, p1.source, p1.environment) == ("sev1", "resolved", "payments", "pagerduty", "production")
    assert round((p1.acknowledged_at - p1.started_at).total_seconds() / 60) == 4 and round((p1.resolved_at - p1.started_at).total_seconds() / 60) == 95
    assert p1.external["pagerduty"]["id"] == "Q101DEMO" and p1.external["pagerduty"]["url"].startswith("https://")
    assert (p2.severity, p2.status) == ("sev2", "investigating") and p2.resolved_at is None          # urgency high, no priority
    assert (p4.severity, p4.status, p4.acknowledged_at) == ("sev2", "open", None)
    assert p1.correlation and p1.correlation["incident"] == "PD-101"                                # correlated when pulled
    # a service filter and a service map
    pd2 = connector(d, "PagerDuty payments", "pagerduty", services="PPAY001", service_map="payments=payment-service")
    got = pull(d, pd2)
    assert got["incidents"]["updated"] == 2 and incident(d, "PD-104").service == "payment-service"

    sn = connector(d, "SN changes", "servicenow_changes")
    got = pull(d, sn)
    assert got["change_requests"] == {"added": 1, "updated": 0, "unchanged": 0}, got
    assert pull(d, sn)["change_requests"]["added"] == 0
    rows = d.client.get(f"{d.base}/change-requests").json()["change_requests"]
    assert [(r["number"], r["state"], r["version"], r["environment"]) for r in rows] == [("CHG0010001", "scheduled", "2.4", "production")]


def test_change_rows_read_servicenow_fields():
    from app.delivery.intel.prod_incidents import change_rows, pagerduty_rows, pd_severity
    rows = change_rows({"records": [{"number": "CHG1", "short_description": "Deploy payments v2.4.1 for DDMD-17", "cmdb_ci": {"display_value": "Payments Svc"},
                                     "state": "-3 - Review", "risk": "3 - Moderate", "close_code": "Successful with issues",
                                     "start_date": "2026-12-20 09:00:00", "end_date": "2026-12-20 10:00:00",
                                     "work_start": "2026-12-20 09:05:00", "work_end": "2026-12-20 09:40:00"}]},
                       "production", {"payments svc": "payments"})
    r = rows[0]
    assert (r["service"], r["state"], r["risk"], r["outcome"], r["version"], r["item_keys"]) == \
        ("payments", "review", "moderate", "successful_with_issues", "2.4.1", ["DDMD-17"])
    assert r["actual_end"] == datetime(2026, 12, 20, 9, 40, tzinfo=timezone.utc) and r["planned_start"].hour == 9
    assert [pd_severity(p, u) for p, u in (("P1", "high"), ("P5", "low"), ("", "high"), ("", "low"))] == ["sev1", "sev4", "sev2", "sev3"]
    assert pagerduty_rows({"incidents": [{"title": "no number"}]}, "production", {}) == []


# ------------------------------------------------------------------ live PagerDuty: GET only

def test_live_pagerduty_reads_only_and_takes_times_from_log_entries():
    from app.tools import prod_incidents as tool
    seen: list = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers.get("authorization"), str(request.url.query)))
        if request.url.path == "/incidents":
            return httpx.Response(200, json={"incidents": [
                {"id": "P1X", "incident_number": 7, "title": "Checkout down", "status": "resolved", "urgency": "high", "priority": {"summary": "P1"},
                 "service": {"id": "PSVC", "summary": "Payments"}, "created_at": "2026-12-20T10:00:00Z", "html_url": "https://x.pagerduty.com/incidents/P1X"},
                {"id": "P2X", "incident_number": 8, "title": "Slow API", "status": "acknowledged", "urgency": "low", "priority": None,
                 "service": {"id": "PAPI", "summary": "api"}, "created_at": "2026-12-21T10:00:00Z",
                 "acknowledgements": [{"at": "2026-12-21T10:09:00Z"}, {"at": "2026-12-21T10:07:00Z"}]}], "more": False})
        if request.url.path == "/incidents/P1X/log_entries":
            return httpx.Response(200, json={"log_entries": [{"type": "trigger_log_entry", "created_at": "2026-12-20T10:00:00Z"},
                                                             {"type": "acknowledge_log_entry", "created_at": "2026-12-20T10:03:00Z"},
                                                             {"type": "acknowledge_log_entry", "created_at": "2026-12-20T10:20:00Z"},
                                                             {"type": "resolve_log_entry", "created_at": "2026-12-20T11:00:00Z"}]})
        return httpx.Response(404, json={})

    pd = tool.PagerDutyIntegration("tok")
    pd.http._transport = httpx.MockTransport(handler)
    out = asyncio.run(pd.incidents(service_ids=["PSVC", "PAPI"])).data
    a, b = out["incidents"]
    assert (a["number"], a["priority"], a["service"], a["acknowledged_at"], a["resolved_at"]) == (7, "P1", "Payments", "2026-12-20T10:03:00Z", "2026-12-20T11:00:00Z")
    assert (b["acknowledged_at"], b["resolved_at"]) == ("2026-12-21T10:07:00Z", None) and out["log_reads"] == 1       # no log read needed for b
    assert {m for m, *_ in seen} == {"GET"} and all(h == "Token token=tok" for _, _, h, _ in seen)
    assert "service_ids%5B%5D=PSVC" in seen[0][3] and "statuses%5B%5D=resolved" in seen[0][3] and "limit=100" in seen[0][3]
    code = open("app/tools/prod_incidents.py").read()
    for verb in (".post(", ".put(", ".patch(", ".delete("):
        assert verb not in code, verb
    intel = open("app/delivery/intel/prod_incidents.py").read()
    assert "httpx" not in intel and "HttpClient" not in intel and "c.tools.call" not in intel


# ------------------------------------------------------------------ identification

def test_alerts_become_incidents_by_service_and_window(pi):
    d = pi
    add(d, DiIncident(key="PD-9", title="Web errors", service="web", severity="sev3", status="open", environment="production", source="pagerduty",
                      started_at=NOW - timedelta(minutes=125), created_by="t"))
    add(d, alert("a1", "payments", "critical", 120, metric="http.5xx_rate"),
        alert("a2", "payments", "error", 110, metric="p95_ms"),
        alert("a3", "payments", "error", 30, metric="p95_ms", title="payments latency high"),    # 90 min later: a new incident
        alert("a4", "payments", "warning", 115),                                                    # warnings are left out
        alert("a5", "payments", "critical", 100, status="resolved"),                                # resolved ones too
        alert("a6", "payments", "critical", 100, environment="staging"),                            # not production
        alert("a7", "web", "error", 118))                                                           # joins the open PagerDuty incident
    assert post(d, "/incidents/identify", {}, user=LEAD).status_code == 403
    got = post(d, "/incidents/identify", {}, user=DEV, status=200).json()
    assert got["created"] == ["INC-A-1", "INC-A-2"] and got["linked"] == 2 and got["alerts"] == 4, got
    i1, i2 = incident(d, "INC-A-1"), incident(d, "INC-A-2")
    assert (i1.source, i1.status, i1.service, i1.severity, i1.kind, i1.occurrences) == ("alerts", "open", "payments", "sev2", "error", 2)
    assert (i2.severity, i2.kind) == ("sev3", "performance") and i1.correlation is not None
    with d.c.session_factory() as db:
        by = {a.external_id: a.incident_id for a in db.scalars(select(DiAlert).where(DiAlert.project_id == d.ws))}
        assert by["a1"] == by["a2"] == i1.id and by["a3"] == i2.id and by["a7"] == incident(d, "PD-9").id
        assert by["a4"] is None and by["a5"] is None and by["a6"] is None
        ev = db.scalar(select(AuditEvent).where(AuditEvent.workspace_id == d.ws, AuditEvent.action == "di.incident.identified"))
        assert ev.detail["created"] == ["INC-A-1", "INC-A-2"]
    again = post(d, "/incidents/identify", {}, user=DEV, status=200).json()
    assert again["created"] == [] and again["alerts"] == 0                                           # nothing twice
    # a new alert close to INC-A-2 joins it and makes it worse
    add(d, alert("a8", "payments", "critical", 20))
    assert post(d, "/incidents/identify", {}, user=DEV, status=200).json() == {"created": [], "linked": 1, "alerts": 1, "correlated": 0}
    assert incident(d, "INC-A-2").severity == "sev2" and incident(d, "INC-A-2").occurrences == 2
    rep = ins(d, "incident_intelligence")
    assert tiles(rep)["from_alerts"] == 2 and {r["incident"] for r in section(rep, "alerts")} == {"INC-A-1", "INC-A-2", "PD-9"}


def test_pulling_an_alert_connector_identifies_incidents(pi):
    d = pi
    assert d.client.put(f"{d.base}/config/module.observability.enabled", json={"value": True}).status_code == 200
    sid = connector(d, "Alertmanager", "prometheus")
    pull(d, sid)
    with d.c.session_factory() as db:
        left = [a for a in db.scalars(select(DiAlert).where(DiAlert.project_id == d.ws, DiAlert.status == "firing", DiAlert.severity.in_(("critical", "error"))))
                if a.environment in ("production", "")]
        made = list(db.scalars(select(DiIncident).where(DiIncident.project_id == d.ws, DiIncident.source == "alerts")))
    assert left and all(a.incident_id for a in left if a.environment == "production"), [(a.title, a.environment, a.incident_id) for a in left]
    assert made and all(i.key.startswith("INC-A-") and i.correlation for i in made)


# ------------------------------------------------------------------ correlation

def _chain(d):
    """payments 2.4.0 six days ago, 2.4.1 two hours ago (built from c3, image and build recorded), commits c1..c3, PRs #50 (payments, DDMD story),
    #51 (another service), a story under an epic in release R1, a change request 30 min before 2.4.1 ended, and the incident 40 min after it."""
    with d.c.session_factory() as db:
        epic = DiWorkItem(tenant_id=d.tenant, project_id=d.ws, key="PAY-1", kind="epic", title="Payments reliability", release_id=d.rel)
        db.add(epic)
        db.flush()
        story = DiWorkItem(tenant_id=d.tenant, project_id=d.ws, key="PAY-2", kind="story", title="Retry confirmation", parent_id=epic.id, release_id=d.rel,
                           module="payments")
        db.add(story)
        db.commit()
    t_dep = NOW - timedelta(hours=2)
    sha = {n: (f"{n}" * 40)[:40] for n in ("a", "b", "c", "e")}
    b = DiBuild(pipeline="payments-image", repo="ex/pay", branch="main", commit_sha=sha["c"], status="succeeded", started_at=t_dep - timedelta(hours=1),
                source="t", source_id="b1")
    bid = add(d, b)[0]
    add(d, DiBuildArtifact(build_id=bid, name="reg.example.org/pay/payments", version="2.4.1", service="payments", commit_sha=sha["c"], source="t", source_id="a1",
                           built_at=t_dep - timedelta(minutes=50)),
        DiDeployment(environment="production", service="payments", version="2.4.0", status="succeeded", deployed_at=NOW - timedelta(days=6), commit_sha=sha["a"],
                     created_by="ci"),
        DiDeployment(environment="production", service="payments", version="2.4.1", status="succeeded", deployed_at=t_dep, commit_sha=sha["c"][:10],
                     artifact="reg.example.org/pay/payments:2.4.1", created_by="ci"),
        DiDeployment(environment="production", service="web", version="9.9.9", status="succeeded", deployed_at=NOW - timedelta(days=10), created_by="ci"),
        DiCodeChange(kind="commit", repo="ex/pay", ref=sha["a"], title="2.4.0", opened_at=NOW - timedelta(days=6, hours=2)),
        DiCodeChange(kind="commit", repo="ex/pay", ref=sha["b"], title="Retry PAY-2", item_keys=["PAY-2"], opened_at=t_dep - timedelta(hours=6)),
        DiCodeChange(kind="commit", repo="ex/pay", ref=sha["c"], title="Bump 2.4.1", opened_at=t_dep - timedelta(hours=3)),
        DiCodeChange(kind="commit", repo="ex/pay", ref=sha["e"], title="later", opened_at=t_dep + timedelta(minutes=5)),
        DiCodeChange(kind="pull_request", repo="ex/pay", ref="50", title="Retry PAY-2", item_keys=["PAY-2"], services=["payments"], status="merged",
                     opened_at=t_dep - timedelta(days=1), merged_at=t_dep - timedelta(hours=6)),
        DiCodeChange(kind="pull_request", repo="ex/pay", ref="51", title="Web only", services=["web"], status="merged",
                     opened_at=t_dep - timedelta(days=1), merged_at=t_dep - timedelta(hours=5)),
        DiChangeRequest(number="CHG9", title="Deploy payments 2.4.1", service="payments", environment="production", state="closed", outcome="successful",
                        version="2.4.1", actual_start=t_dep - timedelta(minutes=10), actual_end=t_dep + timedelta(minutes=5)),
        DiChangeRequest(number="CHG8", title="Old change", service="payments", environment="production", actual_end=NOW - timedelta(days=4)),
        DiIncident(key="INC-OLD", title="Payments slow", service="payments", severity="sev3", status="resolved", environment="production",
                   started_at=NOW - timedelta(days=20), resolved_at=NOW - timedelta(days=20) + timedelta(hours=2), created_by="t"),
        DiIncident(key="INC-77", title="Payment confirmation fails", service="payments", severity="sev2", status="open", environment="production",
                   started_at=t_dep + timedelta(minutes=40), created_by="t"))
    return t_dep, sha


def test_correlation_chain_with_rules_and_root_cause_agreement(pi):
    d = pi
    t_dep, sha = _chain(d)
    c = post(d, "/incidents/INC-77/correlate", {}, user=DEV, status=200).json()
    assert c["deployment"]["version"] == "2.4.1" and c["deployment"]["confidence"] == "high" and c["deployment"]["minutes_before"] == 40
    assert "latest deployment of payments to production" in c["deployment"]["rule"]
    assert c["version"]["value"] == "2.4.1" and c["version"]["source"] == "deployment"
    assert c["previous_deployment"]["version"] == "2.4.0"
    assert c["artifact"]["ref"] == "reg.example.org/pay/payments:2.4.1" and c["artifact"]["rule"] == "the deployment names this image or package"
    assert c["build"]["pipeline"] == "payments-image" and c["commit"] == sha["c"][:10]
    assert [x["ref"] for x in c["commits"]] == [sha["b"][:12], sha["c"][:12]]                       # after 2.4.0's commit, up to 2.4.1's, not later
    assert c["commits"][0]["confidence"] == "medium" and "by commit time" in c["commits"][0]["rule"] and c["commits"][1]["confidence"] == "high"
    assert [(p["ref"], p["confidence"]) for p in c["pull_requests"]] == [("50", "high")]               # #51 touches web only
    s = c["stories"][0]
    assert (s["key"], s["epic"], s["confidence"]) == ("PAY-2", "PAY-1 Payments reliability", "high") and "50" in s["rule"]
    assert c["release"]["name"] == "R1" and c["release"]["confidence"] == "medium" and "planned release" in c["release"]["rule"]
    assert [(x["number"], x["confidence"]) for x in c["change_requests"]] == [("CHG9", "high")]
    assert [x["key"] for x in c["earlier_incidents"]] == ["INC-OLD"]
    assert "payments 2.4.1" in c["summary"] and "PAY-2" in c["summary"] and "R1" in c["summary"]
    # Root cause intelligence ranks the same incident: its top candidate is part of the correlation
    rc = ins(d, "root_cause", incident_key="INC-77")
    top = next(r for r in section(rc, "candidates") if r["rank"] == 1)
    assert c["root_cause"]["candidates"][0]["ref"] == top["ref"] and c["root_cause"]["candidates"][0]["score"] == top["score"]
    assert c["root_cause"]["agrees"] is True
    # saved, readable by key or id, audited
    i = incident(d, "INC-77")
    got = d.client.get(f"{d.base}/incidents/{i.id}/correlation").json()
    assert got["saved"] and got["deployment"]["id"] == c["deployment"]["id"]
    with d.c.session_factory() as db:
        assert db.scalar(select(AuditEvent.id).where(AuditEvent.workspace_id == d.ws, AuditEvent.action == "di.incident.correlated"))
    assert post(d, "/incidents/NOPE/correlate", {}, user=DEV).status_code == 404


def test_version_from_kubernetes_and_rolled_back_deployment(pi):
    d = pi
    t = NOW - timedelta(hours=1)
    bad = DiDeployment(environment="production", service="api", version="1.5.0", status="rolled_back", deployed_at=t - timedelta(hours=3), created_by="ci")
    bid = add(d, DiDeployment(environment="production", service="api", version="1.4.9", status="succeeded", deployed_at=t - timedelta(days=3), created_by="ci"),
              bad)[1]
    add(d, DiDeployment(environment="production", service="api", version="1.4.9", status="succeeded", deployed_at=t + timedelta(minutes=30), rollback_of=bid,
                        created_by="ci"),
        DiDeployment(environment="production", service="api-service", version="7.0", status="failed", deployed_at=t - timedelta(minutes=5), created_by="ci"),
        DiIncident(key="INC-5", title="API errors", service="api", severity="sev2", status="open", environment="production", started_at=t, created_by="t"))
    c = post(d, "/incidents/INC-5/correlate", {}, user=DEV, status=200).json()
    assert c["deployment"]["version"] == "1.5.0" and "rolled back only later" in c["deployment"]["rule"]       # it ran until the rollback
    # Kubernetes reported 1.5.0 before the start: the version comes from it
    add(d, DiServiceVersion(environment="production", service="api", version="1.5.0", source="kubernetes", observed_at=t - timedelta(minutes=20)))
    c = post(d, "/incidents/INC-5/correlate", {}, user=DEV, status=200).json()
    assert c["version"]["source"] == "kubernetes" and c["version"]["confidence"] == "high" and c["deployment"]["version"] == "1.5.0"
    # a similar name only (payment-service ~ payments) is medium
    add(d, DiDeployment(environment="production", service="payment-service", version="3.1", status="succeeded", deployed_at=t - timedelta(hours=2), created_by="ci"),
        DiIncident(key="INC-6", title="Pay", service="payments", severity="sev3", status="open", environment="production", started_at=t, created_by="t"))
    c = post(d, "/incidents/INC-6/correlate", {}, user=DEV, status=200).json()
    assert c["deployment"]["version"] == "3.1" and c["deployment"]["confidence"] == "medium" and c["confidence"] == "medium"


# ------------------------------------------------------------------ the insight

def test_insight_mtta_mttr_correlation_and_changes(pi):
    d = pi
    t_dep, _ = _chain(d)

    def inc(key, sev, service, h_ago, ack_min=None, res_h=None, status="resolved"):
        s = NOW - timedelta(hours=h_ago)
        return DiIncident(key=key, title=key, service=service, severity=sev, status=status, environment="production", started_at=s, created_by="t",
                          acknowledged_at=s + timedelta(minutes=ack_min) if ack_min is not None else None,
                          resolved_at=s + timedelta(hours=res_h) if res_h is not None else None)
    add(d, inc("I-1", "sev1", "api", 50, 10, 2), inc("I-2", "sev2", "api", 40, 20, 4), inc("I-3", "sev2", "web", 30, 60, 6),
        inc("I-4", "sev3", "web", 20, None, None, status="open"))
    rep = ins(d, "incident_intelligence")
    t = tiles(rep)
    # window: INC-OLD (20 days), INC-77 and I-1..I-4; acknowledged: I-1, I-2, I-3 → median 20 min; resolved: INC-OLD 2 h, I-1 2, I-2 4, I-3 6 → 3 h
    assert t["incidents"] == 6 and t["open"] == 2 and t["mtta"] == 20 and t["mttr"] == 3, t
    assert t["linked"] == round(1 / 6, 3)                                                            # only INC-77 reaches a story
    assert t["change_failure"] == 0.5                                                                # CHG9 followed by INC-77; CHG8 not
    times = {(r["by"], r["name"]): r for r in section(rep, "times")}
    assert times[("severity", "sev2")]["mtta"] == 40 and times[("severity", "sev2")]["mttr"] == 5 and times[("service", "web")]["acknowledged"] == 1
    op = {r["key"]: r for r in section(rep, "open")}
    assert op["INC-77"]["version"] == "2.4.1" and op["INC-77"]["stories"] == ["PAY-2"] and op["INC-77"]["release"] == "R1"
    assert op["I-4"]["acknowledged"] == "not yet"
    corr = {r["key"]: r for r in section(rep, "correlation")}
    assert corr["INC-77"]["root_cause"] == "agrees" and "PR 50" in corr["INC-77"]["changes"] and corr["INC-77"]["saved"] == "no"
    assert {r["release"]: r["incidents"] for r in section(rep, "releases")}["R1"] == 1
    ch = {r["number"]: r for r in section(rep, "changes")}
    assert ch["CHG9"]["incidents"] == ["INC-77"] and ch["CHG9"]["failed"] == "yes" and ch["CHG8"]["failed"] == "no"
    st = [f["statement"] for f in rep["findings"]]
    assert any(s.startswith("INC-77 began 40 min after payments 2.4.1 was deployed to production; it carries PAY-2") for s in st), st
    assert any(s.startswith("I-4 (sev3, web) has not been acknowledged") for s in st)
    assert any(p["title"] == "Confirm the root cause of INC-77" for p in rep["proposals"])
    with d.c.session_factory() as db:                                                                # reading the report saves nothing
        assert db.scalar(select(DiIncident.correlation).where(DiIncident.project_id == d.ws, DiIncident.key == "INC-77")) is None
    sev = ins(d, "incident_intelligence", severity="sev2", service="api")
    assert tiles(sev)["incidents"] == 1
    md = d.client.get(f"{d.base}/insights/incident_intelligence/report")
    assert md.status_code == 200 and "MTTA and MTTR by severity and by service" in md.text


def test_empty_project_says_where_data_comes_from(pi):
    rep = ins(pi, "incident_intelligence")
    assert rep["records"] == 0 and any("PagerDuty" in n for n in rep["notes"]) and tiles(rep)["mtta"] is None


# ------------------------------------------------------------------ module, permissions, demo, assistant

def test_module_off_and_permissions(pi):
    d = pi
    add(d, DiIncident(key="INC-1", title="x", service="api", status="open", environment="production", created_by="t"))
    assert post(d, "/incidents/INC-1/correlate", {}, user=LEAD).status_code == 403
    assert d.client.get(f"{d.base}/incidents/INC-1/correlation", headers={"X-User": LEAD}).status_code == 200
    assert d.client.get(f"{d.base}/incidents/INC-1/correlation").json()["saved"] is False
    assert d.client.put(f"{d.base}/config/module.incidents.enabled", json={"value": False}).status_code == 200
    assert d.client.get(f"{d.base}/insights/incident_intelligence").status_code == 409
    assert post(d, "/incidents/identify", {}, user=DEV).status_code == 409
    assert post(d, "/incidents/INC-1/correlate", {}, user=DEV).status_code == 409
    assert d.client.get(f"{d.base}/incidents/INC-1/correlation").status_code == 409
    assert post(d, "/connectors", {"name": "pd", "kind": "pagerduty", "settings": {}}, user=PM).status_code == 409


def test_demo_adds_records_once(pi):
    d = pi
    post(d, "/items", {"title": "Retry payment confirmation", "kind": "story"}, user=DEV, status=201)
    from app.delivery.intel import prod_incidents
    with d.c.session_factory() as db:
        got = prod_incidents.demo(db, d.tenant, d.ws)
        db.commit()
        assert got["added"] and got["pagerduty"] == 5 and got["identified"] == ["INC-A-1"], got
        assert prod_incidents.demo(db, d.tenant, d.ws)["added"] is False
    i = incident(d, "INC-A-1")
    c = i.correlation
    assert c["deployment"]["version"] == "2.4.1" and c["deployment"]["minutes_before"] == 40 and [p["ref"] for p in c["pull_requests"]] == ["412"]
    assert c["stories"] and c["change_requests"][0]["number"] == "CHG0030001" and c["artifact"] and c["build"] and c["root_cause"]["agrees"] is True
    rep = ins(d, "incident_intelligence")
    assert tiles(rep)["from_alerts"] == 1 and any(s["statement"].startswith("INC-A-1 began 40 min after payments 2.4.1") for s in rep["findings"])


@pytest.mark.parametrize("q,key", [
    ("Show incident intelligence", "incident_intelligence"),
    ("Correlate the open incidents with releases and stories", "incident_intelligence"),
    ("Which release brought the incident?", "incident_intelligence"),
    ("Which deployment is behind INC-12?", "incident_intelligence"),
    ("Which deployment is behind INC-A-1?", "incident_intelligence"),
    ("What is our MTTA?", "incident_intelligence"),
    ("What is the mean time to acknowledge?", "incident_intelligence"),
    ("Show the PagerDuty incidents", "incident_intelligence"),
    ("Which incidents were identified from alerts?", "incident_intelligence"),
    ("Which change requests were followed by an incident?", "incident_intelligence"),
    # the questions of the other operations insights keep their answer
    ("What caused the incident in production?", "root_cause"),
    ("Which deployment caused the outage?", "root_cause"),
    ("What is the root cause of INC-3?", "root_cause"),
    ("Show recurring incidents by service", "root_cause"),
    ("How many production incidents are open?", "production_monitoring"),
    ("What is the MTTR of production incidents?", "production_monitoring"),
    ("Are we meeting our SLOs?", "production_monitoring"),
    ("What is our change failure rate?", "cicd_intelligence"),
    ("What is the time to restore service?", "cicd_intelligence"),
])
def test_questions_reach_incident_intelligence_without_taking_others(q, key):
    assert routes_to(q) == f"insight.{key}", (q, routes_to(q))
