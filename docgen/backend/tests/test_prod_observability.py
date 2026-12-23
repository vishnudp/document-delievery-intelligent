"""Monitoring and observability (app/delivery/intel/prod_observability.py, app/tools/prod_observability.py): the connectors Datadog,
Prometheus and Grafana (mock and live, read only), recording alerts once and resolving them, metric points as service figures, the alert
webhook (secret, payload shapes, module switch), the insight `observability` with alerts after a deployment, the demo and the assistant."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from app.delivery.models import DiAlert, DiDeployment, DiIncident, DiServiceMeasure
from app.models import AuditEvent, Workspace
from tests.test_delivery_foundation import DEV, LEAD, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_phases import ph  # noqa: F401  (ph is a fixture)

NOW = datetime.now(timezone.utc).replace(microsecond=0)
SECRET = "alert-secret-123"


@pytest.fixture
def obs(ph):  # noqa: F811
    d = ph
    for m in ("monitoring", "observability"):
        r = d.client.put(f"{d.base}/config/module.{m}.enabled", json={"value": True})
        assert r.status_code == 200, (m, r.text)
    with d.c.session_factory() as db:
        d.tenant = db.get(Workspace, d.ws).tenant_id
    return d


def iso(t: datetime) -> str:
    return t.isoformat().replace("+00:00", "Z")


def ins(d, status=200, **params):
    r = d.client.get(f"{d.base}/insights/observability", params=params)
    assert r.status_code == status, r.text
    return r.json()


def tiles(rep) -> dict:
    return {t["key"]: t["value"] for t in rep["tiles"]}


def section(rep, key) -> list[dict]:
    return next(s["rows"] for s in rep["sections"] if s["key"] == key)


def connector(d, name, kind, **settings):
    r = post(d, "/connectors", {"name": name, "kind": kind, "settings": settings}, user=PM)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def pull(d, sid):
    return post(d, f"/connectors/{sid}/pull", {}, user=PM, status=201).json()


def alerts(d, **where) -> list[DiAlert]:
    with d.c.session_factory() as db:
        q = select(DiAlert).where(DiAlert.project_id == d.ws)
        for k, v in where.items():
            q = q.where(getattr(DiAlert, k) == v)
        return list(db.scalars(q.order_by(DiAlert.started_at)))


def add(d, *rows):
    with d.c.session_factory() as db:
        for r in rows:
            r.tenant_id, r.project_id = d.tenant, d.ws
            db.add(r)
        db.commit()
        return [r.id for r in rows]


def hook(d, source, body, token=SECRET, ws=None, header="X-Alert-Token"):
    h = {header: (f"Bearer {token}" if header == "Authorization" else token)} if token else {}
    return d.client.post(f"/api/hooks/alerts/{ws or d.ws}/{source}", json=body, headers=h)


def routes_to(q: str) -> str:
    from app.assistant.capabilities import CAPABILITIES, load
    load()
    return max(CAPABILITIES.values(), key=lambda c: c.score(q.lower().replace("?", ""))).key


# ------------------------------------------------------------------ connectors (mock)

def test_three_connectors_record_alerts_and_measures_once(obs):
    d = obs
    prom = connector(d, "Prometheus", "prometheus", matchers='team="learning"', services="api, payments",
                     metrics='error_rate=sum(rate(http_requests_total{service="{service}",code=~"5.."}[5m])) / sum(rate(http_requests_total{service="{service}"}[5m])), '
                             'p95_ms=1000 * histogram_quantile(0.95, sum by (le) (rate(x_bucket{service="{service}"}[5m])))')
    got = pull(d, prom)
    assert got["mock"] and got["alerts"]["new"] == 3 and got["measures"]["added"] > 0, got
    assert got["summary"].startswith("Prometheus: 3 alert(s); 3 new"), got["summary"]
    again = pull(d, prom)
    assert again["alerts"]["new"] == 0 and again["alerts"]["unchanged"] == 3 and again["measures"]["added"] == 0 and again["measures"]["duplicate"] > 0

    graf = connector(d, "Grafana", "grafana", folder="Learning")
    g = pull(d, graf)
    assert g["alerts"]["new"] == 7 and pull(d, graf)["alerts"]["new"] == 0
    dd = connector(d, "Datadog", "datadog", tags="team:learning", metrics="error_rate=sum:trace.http.request.errors{service:{service}}.as_rate(), "
                                                                         "p95_ms=p95:trace.http.request{service:{service}}")
    x = pull(d, dd)
    assert x["alerts"]["new"] == 2 and x["alerts"]["ignored"] == 1, x        # the OK monitor of web was never seen firing: nothing to record
    assert pull(d, dd)["alerts"]["new"] == 0

    rows = alerts(d)
    assert len(rows) == 12 and len({(r.source, r.external_id) for r in rows}) == 12
    pay = next(r for r in rows if r.source == "prometheus" and r.service == "payments")
    assert (pay.title, pay.severity, pay.status, pay.environment) == ("High error rate", "critical", "firing", "production")
    web = next(r for r in rows if r.source == "prometheus" and r.service == "web")
    assert web.status == "resolved" and web.labels["_resolved_by"] == "tool" and web.ended_at is not None
    noisy = [r for r in rows if r.source == "grafana"]
    assert sum(r.status == "firing" for r in noisy) == 1 and noisy[0].url.startswith("https://grafana.example.org/d/notif-queue")
    ddp = next(r for r in rows if r.source == "datadog" and r.service == "payments")
    assert ddp.severity == "critical" and ddp.url.endswith("/monitors/7001")
    with d.c.session_factory() as db:
        ms = list(db.scalars(select(DiServiceMeasure).where(DiServiceMeasure.project_id == d.ws, DiServiceMeasure.source == "prometheus")))
        assert ms and {m.service for m in ms} == {"api", "payments"} and {m.metric for m in ms} == {"error_rate", "p95_ms"}
        assert len({(m.service, m.metric, m.measured_at) for m in ms}) == len(ms)
        # Datadog reads the same points: service + metric + time is recorded once, whatever the tool
        assert not list(db.scalars(select(DiServiceMeasure).where(DiServiceMeasure.project_id == d.ws, DiServiceMeasure.source == "datadog",
                                                                  DiServiceMeasure.service.in_(("api", "payments")))))


def test_resolved_by_the_tool_or_when_no_longer_reported(obs, monkeypatch):
    from app.tools import mock, prod_observability as po
    d = obs
    prom = connector(d, "Prometheus", "prometheus")
    pull(d, prom)
    full = po.mock_prometheus({})
    pay = full["alerts"][0]
    # the tool says payments is resolved (its end time has passed); api is no longer reported at all
    ended = {**pay, "state": "resolved", "ends_at": iso(NOW - timedelta(minutes=5))}
    monkeypatch.setitem(mock.FIXTURES, "prometheus.alerts", lambda a: {"alerts": [ended], "measures": [], "mock": True})
    got = pull(d, prom)
    assert got["alerts"]["resolved"] == 1 and got["alerts"]["not_reported"] == 1, got
    assert any("no longer reported" in n for n in got["notes"])
    by = {r.service: r for r in alerts(d, source="prometheus")}
    assert by["payments"].status == "resolved" and by["payments"].labels["_resolved_by"] == "tool"
    assert by["api"].status == "resolved" and by["api"].labels["_resolved_by"] == "not reported"
    # the same alert firing later is a new episode; the old one stays resolved
    later = {**pay, "starts_at": iso(NOW - timedelta(minutes=2)), "state": "firing", "ends_at": None}
    monkeypatch.setitem(mock.FIXTURES, "prometheus.alerts", lambda a: {"alerts": [later], "measures": [], "mock": True})
    assert pull(d, prom)["alerts"]["new"] == 1
    assert [r.status for r in alerts(d, source="prometheus", service="payments")] == ["resolved", "firing"]
    # another connector of the same tool never resolves the alerts of the first
    other = connector(d, "Prometheus 2", "prometheus", matchers='team="other"')
    monkeypatch.setitem(mock.FIXTURES, "prometheus.alerts", lambda a: {"alerts": [], "measures": [], "mock": True})
    assert pull(d, other)["alerts"]["not_reported"] == 0
    assert alerts(d, source="prometheus", service="payments")[-1].status == "firing"


def test_connector_settings_are_checked(obs):
    d = obs
    sid = connector(d, "Bad", "datadog", metrics="latency=avg:x{*}")
    r = post(d, f"/connectors/{sid}/pull", {}, user=PM)
    assert r.status_code == 422 and "error_rate" in r.text
    from app.delivery.intel.prod_observability import metric_queries
    q = metric_queries('error_rate=sum(rate(a{service="{service}",code=~"5.."}[5m])) / sum(rate(a{x="1",y="2"}[5m])), p95_ms=max(b)')
    assert [m["metric"] for m in q] == ["error_rate", "p95_ms"] and q[0]["query"].endswith('sum(rate(a{x="1",y="2"}[5m]))')


# ------------------------------------------------------------------ live integrations only read

def _serve(routes: dict, seen: list):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, dict(request.url.params), dict(request.headers)))
        for suffix, body in sorted(routes.items(), key=lambda kv: -len(kv[0])):
            if request.url.path.endswith(suffix):
                return body if isinstance(body, httpx.Response) else httpx.Response(200, json=body)
        return httpx.Response(404, json={})
    return httpx.MockTransport(handler)


def test_live_integrations_only_read():
    from app.tools import prod_observability as po
    seen: list = []
    dd = po.DatadogIntegration("api-key", "app-key", "datadoghq.eu")
    assert dd.http.base_url == "https://api.datadoghq.eu"
    ms = int(NOW.timestamp() * 1000)
    dd.http._transport = _serve({
        "/api/v1/monitor": [{"id": 1, "name": "[pay] errors", "overall_state": "Alert", "priority": 1, "overall_state_modified": iso(NOW),
                             "tags": ["service:payments", "env:prod"], "query": "avg(last_5m):sum:trace.errors{service:payments} > 5"},
                            {"id": 2, "name": "muted one", "overall_state": "Ignored", "tags": []}],
        "/api/v1/query": {"series": [{"scope": "service:payments", "metric": "x", "pointlist": [[ms - 60000, 0.05], [ms, None], [ms, 0.07]]}]}}, seen)
    out = asyncio.run(dd.monitors(tags="team:learning", metrics=[{"metric": "error_rate", "query": "sum:x{service:{service}}"}])).data
    assert [(a["id"], a["state"], a["labels"]["severity"], a["labels"]["service"]) for a in out["alerts"]] == [("monitor-1", "firing", "critical", "payments")]
    assert [m["value"] for m in out["measures"]] == [0.05, 0.07] and all(m["service"] == "payments" for m in out["measures"])
    mon = next(s for s in seen if s[1] == "/api/v1/monitor")
    assert mon[2]["with_downtimes"] == "false" and mon[2]["monitor_tags"] == "team:learning"
    assert next(s for s in seen if s[1] == "/api/v1/query")[2]["query"] == "sum:x{service:payments}"
    assert all(s[3]["dd-api-key"] == "api-key" and s[3]["dd-application-key"] == "app-key" for s in seen)

    pr = po.PrometheusIntegration("https://prom.example.org", "https://am.example.org", "tok")
    t0 = NOW.timestamp()
    tr = _serve({"/api/v2/alerts": [{"labels": {"alertname": "HighErrorRate", "service": "payments", "env": "prod", "severity": "page"},
                                     "annotations": {"summary": "5xx"}, "startsAt": iso(NOW - timedelta(minutes=30)) .replace("Z", ".123456789Z"),
                                     "endsAt": iso(datetime.now(timezone.utc) + timedelta(hours=1)), "fingerprint": "abc", "status": {"state": "active"}, "generatorURL": "https://prom/x"}],
                 "/api/v1/query_range": {"status": "success", "data": {"resultType": "matrix", "result": [
                     {"metric": {"service": "payments"}, "values": [[t0 - 60, "0.02"], [t0, "NaN"], [t0, "0.03"]]}]}},
                 "/api/v1/query": {"status": "success", "data": {"result": [{"metric": {}, "value": [t0, "1"]}]}}}, seen)
    pr.am._transport = pr.prom._transport = tr
    out = asyncio.run(pr.alerts(matchers=['team="learning"'], metrics=[{"metric": "error_rate", "query": 'rate(x{service="{service}"}[5m])'}])).data
    a = out["alerts"][0]
    assert (a["id"], a["state"], a["title"], a["labels"]["severity"]) == ("abc", "firing", "HighErrorRate", "page") and a["starts_at"]
    assert [m["value"] for m in out["measures"]] == [0.02, 0.03]
    q = asyncio.run(pr.query('up{job="api"}')).data
    assert q["result"] and next(s for s in seen if s[1] == "/api/v2/alerts")[2]["filter"] == 'team="learning"'

    gr = po.GrafanaIntegration("https://grafana.example.org", "gtok")
    gr.http._transport = _serve({
        "/api/alertmanager/grafana/api/v2/alerts": httpx.Response(404, json={}),
        "/api/prometheus/grafana/api/v1/alerts": {"data": {"alerts": [{"labels": {"alertname": "Lag", "service": "notifications", "grafana_folder": "Learning"},
                                                                         "annotations": {}, "state": "Alerting", "activeAt": iso(NOW), "value": "1200"},
                                                                        {"labels": {"alertname": "Other", "grafana_folder": "Else"}, "state": "Alerting"}]}}}, seen)
    out = asyncio.run(gr.alerts(folder="Learning")).data
    assert [(a["title"], a["value"]) for a in out["alerts"]] == [("Lag", 1200.0)]
    assert {s[0] for s in seen} == {"GET"}
    assert all(s[3].get("authorization") in (None, "Bearer tok", "Bearer gtok") for s in seen)


def test_integrations_are_registered_and_never_write():
    from app.tools import engineering, mock
    ints = engineering.load()
    assert {"datadog", "prometheus", "grafana"} <= set(ints)
    assert {"datadog.monitors", "datadog.metrics", "prometheus.alerts", "prometheus.query", "grafana.alerts"} <= set(mock.FIXTURES)
    tools = open("app/tools/prod_observability.py").read()
    for verb in (".post(", ".put(", ".patch(", ".delete(", ".send(", ".query(", ".upload(", "verify=False"):
        assert verb not in tools.replace("self.query(", ""), verb
    intel = open("app/delivery/intel/prod_observability.py").read()
    assert "httpx" not in intel and "HttpClient" not in intel and "c.tools.call" not in intel


# ------------------------------------------------------------------ the webhook

def am_payload(status="firing", ends=None, alertname="HighErrorRate", fp="fp-1", grafana=False):
    a = {"status": status, "labels": {"alertname": alertname, "service": "payments", "severity": "critical"},
         "annotations": {"summary": "5xx above 5%"}, "startsAt": iso(NOW - timedelta(minutes=20)),
         "endsAt": iso(ends) if ends else "0001-01-01T00:00:00Z", "fingerprint": fp, "generatorURL": "https://prom.example.org/graph"}
    if grafana:
        a |= {"panelURL": "https://grafana.example.org/d/abc?viewPanel=2", "values": {"B": 0.07}}
    return {"version": "4", "status": status, "receiver": "docgen", "commonLabels": {"env": "prod", "team": "learning"}, "alerts": [a]}


def test_webhook_needs_the_secret(obs, monkeypatch):
    d = obs
    assert hook(d, "prometheus", am_payload()).status_code == 404               # no secret on the server: the hook does not exist
    monkeypatch.setattr(d.c.settings, "alert_webhook_secret", SECRET)
    assert hook(d, "prometheus", am_payload(), token=None).status_code == 401
    assert hook(d, "prometheus", am_payload(), token="wrong").status_code == 401
    assert hook(d, "nagios", am_payload()).status_code == 404
    assert hook(d, "prometheus", am_payload(), ws="no-such-project").status_code == 404
    big = d.client.post(f"/api/hooks/alerts/{d.ws}/generic", content=b"[" + b"1," * 600_000 + b"1]",
                        headers={"X-Alert-Token": SECRET, "Content-Type": "application/json"})
    assert big.status_code == 413
    assert alerts(d) == []


def test_webhook_records_alertmanager_grafana_datadog_and_generic(obs, monkeypatch):
    d = obs
    monkeypatch.setattr(d.c.settings, "alert_webhook_secret", SECRET)
    r = hook(d, "prometheus", am_payload())
    assert r.status_code == 202 and r.json()["new"] == 1, r.text
    assert hook(d, "prometheus", am_payload(), header="Authorization").json()["unchanged"] == 1          # nothing twice
    a = alerts(d, source="prometheus")[0]
    assert (a.service, a.environment, a.severity, a.status, a.labels["team"], a.labels["_via"]) == ("payments", "production", "critical", "firing", "learning", "webhook")
    assert hook(d, "prometheus", am_payload("resolved", NOW - timedelta(minutes=1))).json()["resolved"] == 1
    a = alerts(d, source="prometheus")[0]
    assert a.status == "resolved" and a.labels["_resolved_by"] == "tool"

    g = hook(d, "grafana", am_payload(alertname="Checkout latency", fp="g-1", grafana=True))
    assert g.status_code == 202 and g.json()["new"] == 1
    ga = alerts(d, source="grafana")[0]
    assert ga.url == "https://grafana.example.org/d/abc?viewPanel=2" and ga.value == 0.07

    dd = {"id": "123", "title": "[Triggered] payments errors", "transition": "Triggered", "alert_type": "error", "priority": "P1",
          "tags": "service:payments,env:prod,team:learning", "scope": "service:payments", "date": str(int(NOW.timestamp() * 1000)),
          "link": "https://app.datadoghq.com/monitors/123"}
    assert hook(d, "datadog", dd).json()["new"] == 1
    assert hook(d, "datadog", {**dd, "date": str(int(NOW.timestamp() * 1000) + 60_000), "transition": "Re-Triggered"}).json()["new"] == 0
    assert hook(d, "datadog", {**dd, "transition": "Recovered", "alert_type": "success"}).json()["resolved"] == 1
    da = alerts(d, source="datadog")
    assert len(da) == 1 and da[0].severity == "critical" and da[0].status == "resolved" and da[0].title == "payments errors"

    gen = hook(d, "generic", {"alerts": [{"id": "x-1", "title": "Disk almost full", "service": "web", "environment": "staging", "severity": "warning",
                                          "started_at": iso(NOW - timedelta(hours=1)), "value": 0.93}]})
    assert gen.json()["new"] == 1
    x = alerts(d, source="api")[0]
    assert (x.environment, x.severity, x.value) == ("staging", "warning", 0.93)
    assert hook(d, "generic", "text").status_code == 422
    with d.c.session_factory() as db:
        assert db.scalar(select(AuditEvent).where(AuditEvent.action == "di.alerts.webhook")) is not None


def test_webhook_and_insight_need_the_module(obs, monkeypatch):
    d = obs
    monkeypatch.setattr(d.c.settings, "alert_webhook_secret", SECRET)
    assert d.client.put(f"{d.base}/config/module.observability.enabled", json={"value": False}).status_code == 200
    r = hook(d, "prometheus", am_payload())
    assert r.status_code == 409 and "Delivery test" not in r.text
    ins(d, status=409)
    assert post(d, "/connectors", {"name": "p", "kind": "prometheus", "settings": {}}, user=PM).status_code == 409
    assert alerts(d) == []


# ------------------------------------------------------------------ the insight

def _alert(source, title, service, severity, started_h, status="firing", ended_h=None, ext=None, incident_id=None, env="production"):
    return DiAlert(source=source, external_id=ext or f"{title}-{service}@{started_h}", title=title, service=service, environment=env, severity=severity,
                   status=status, started_at=NOW - timedelta(hours=started_h), ended_at=NOW - timedelta(hours=ended_h) if ended_h is not None else None,
                   incident_id=incident_id, labels={"_via": "connector:x"})


def test_insight_figures_after_deployment_noisy_and_incidents(obs):
    d = obs
    inc = add(d, DiIncident(key="INC-1", title="Payments down", severity="sev1", service="payments", started_at=NOW - timedelta(hours=3)))[0]
    add(d, DiDeployment(environment="production", service="payments", version="3.9.2", status="succeeded", deployed_at=NOW - timedelta(hours=4), created_by="ci"),
        DiDeployment(environment="production", service="api", version="1.4.1", status="succeeded", deployed_at=NOW - timedelta(hours=30), created_by="ci"),
        DiDeployment(environment="staging", service="web", version="2.1.0", status="succeeded", deployed_at=NOW - timedelta(hours=6), created_by="ci"))
    add(d, _alert("prometheus", "High error rate", "payments", "critical", 3.5, incident_id=inc),     # 30 min after the payments deployment
        _alert("datadog", "Checkout errors", "payments", "error", 3.2),                               # after it too, no incident
        _alert("prometheus", "High latency", "api", "warning", 5),                                    # 25 h after api's deployment: no suspect
        _alert("prometheus", "Pod restarting", "web", "error", 5.5, status="resolved", ended_h=5, env="staging"),   # staging: not production
        *[_alert("grafana", "Queue lag", "notifications", "warning", 20 * n + 10, status="resolved", ended_h=20 * n + 9.75) for n in range(6)],
        _alert("grafana", "Old", "web", "warning", 24 * 20, status="resolved", ended_h=24 * 20 - 1))          # outside the window
    rep = ins(d)
    t = tiles(rep)
    assert t["firing"] == 3 and t["alerts"] == 10 and t["services"] == 4 and t["with_incident"] == 1 and t["without_incident"] == 2
    assert t["noisy"] == 1 and t["mean_minutes"] == round((30 + 6 * 15) / 7, 1)
    assert [r["title"] for r in section(rep, "firing")] == ["High error rate", "Checkout errors", "High latency"]
    assert section(rep, "firing")[0]["incident"] == "INC-1"
    after = section(rep, "after_deployment")
    assert [(r["title"], r["version"], r["minutes_after"]) for r in after] == [("High error rate", "3.9.2", 30.0), ("Checkout errors", "3.9.2", 48.0)]
    assert {r["title"] for r in section(rep, "without_incident")} == {"Checkout errors", "Pod restarting"}
    assert [(r["title"], r["times"]) for r in section(rep, "noisy")] == [("Queue lag", 6)]
    svc = {r["service"]: r for r in section(rep, "by_service")}
    assert svc["payments"]["firing"] == 2 and svc["payments"]["incidents"] == 1 and svc["notifications"]["noisy"] == 1
    assert {r["source"] for r in section(rep, "sources")} == {"Prometheus", "Datadog", "Grafana"}
    titles = [p["title"] for p in rep["proposals"]]
    assert "Open an incident for 2 alert(s) without one" in titles and "Look at the payments 3.9.2 deployment to production" in titles
    assert "Tune the noisy alert Queue lag (notifications)" in titles
    assert any(f["severity"] == "problem" and "High error rate" in f["statement"] for f in rep["findings"])
    # settings change the figures
    assert d.client.put(f"{d.base}/config/observability.noisy_count", json={"value": 7}).status_code == 200
    assert d.client.put(f"{d.base}/config/observability.after_deploy_hours", json={"value": 30}).status_code == 200
    t2 = ins(d)
    assert tiles(t2)["noisy"] == 0 and {r["title"] for r in section(t2, "after_deployment")} == {"High error rate", "Checkout errors", "High latency"}
    # filters
    one = ins(d, service="payments")
    assert tiles(one)["alerts"] == 2 and tiles(one)["services"] == 1
    assert tiles(ins(d, environment="staging"))["alerts"] == 1
    md = d.client.get(f"{d.base}/insights/observability/report")
    assert md.status_code == 200 and "Firing now" in md.text
    out = post(d, "/agents/observability/runs", {"params": {"propose": True}}, user=DEV, status=201).json()["output"]
    assert {m["key"]: m["value"] for m in out["metrics"]}["observability.firing"] == 3 and out["decisions"]


def test_nothing_recorded_says_how_to_bring_alerts(obs):
    rep = ins(obs)
    assert rep["records"] == 0 and tiles(rep)["firing"] == 0
    assert any("/api/hooks/alerts/" in n for n in rep["notes"]) and any("ALERT_WEBHOOK_SECRET" in n for n in rep["notes"])


def test_demo_adds_alerts_once_with_one_after_the_payments_deployment(obs):
    d = obs
    from app.delivery.intel import prod_observability
    with d.c.session_factory() as db:
        got = prod_observability.demo(db, d.tenant, d.ws)
        db.commit()
        assert got["alerts"] == 12 and got["measures"] > 0, got
        assert prod_observability.demo(db, d.tenant, d.ws)["added"] == 0
    rep = ins(d)
    t = tiles(rep)
    assert t["firing"] >= 4 and t["noisy"] == 1
    after = section(rep, "after_deployment")
    assert any(r["service"] == "payments" and r["title"] == "High error rate" and r["minutes_after"] == 40.0 for r in after), after
    assert any(n == "Some alerts are demonstration data (mock)." for n in rep["notes"])


# ------------------------------------------------------------------ the assistant

@pytest.mark.parametrize("q,key", [
    ("What is firing right now?", "observability"),
    ("Which alerts became incidents?", "observability"),
    ("Show noisy alerts", "observability"),
    ("What does Datadog report?", "observability"),
    ("Are there Prometheus alerts firing?", "observability"),
    ("Which Grafana monitors are alerting?", "observability"),
    ("What does Alertmanager say?", "observability"),
    # the questions of production monitoring keep their answer
    ("How many production incidents are open?", "production_monitoring"),
    ("Are we meeting our SLOs?", "production_monitoring"),
    ("What is the MTTR of production incidents?", "production_monitoring"),
    ("What are the top errors in production?", "production_monitoring"),
    ("What is the error rate of the services?", "production_monitoring"),
    ("Did response times get worse after the last deployment?", "production_monitoring"),
])
def test_questions_reach_monitoring_and_alerts_without_taking_others(q, key):
    assert routes_to(q) == f"insight.{key}", (q, routes_to(q))
