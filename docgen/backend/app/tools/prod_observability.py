"""Monitoring tools for production and incident intelligence: Datadog, Prometheus (with Alertmanager) and Grafana. Read only.

Integrations and their tools:
* "datadog":
    datadog.monitors (tags, metrics, services, minutes): the monitors (GET /api/v1/monitor?with_downtimes=false, filtered by monitor tags
      such as team:learning), each with its state (Alert, Warn, No Data, OK), priority and tags (service:, env:). When `metrics` is given
      (a list of {metric, query} with a {service} placeholder), each query is also run for each service (GET /api/v1/query over the last
      `minutes`) and the points come back as "measures". Site from settings.datadog_site (empty: datadoghq.com), keys DD-API-KEY and
      DD-APPLICATION-KEY from datadog_api_key and datadog_app_key.
    datadog.metrics (query, from, to): one metric query (GET /api/v1/query), the series with their points.
* "prometheus":
    prometheus.alerts (matchers, metrics, services, minutes): the active alerts of Alertmanager (GET /api/v2/alerts, with filter matchers
      such as team="learning") when settings.alertmanager_url is set, else of Prometheus itself (GET /api/v1/alerts). Labels service, job,
      env, severity are kept. With `metrics`, the PromQL queries ({service} placeholder) are run as range queries over the last `minutes`.
    prometheus.query (query, time, start, end, step): one PromQL query, GET /api/v1/query, or /api/v1/query_range when start is given.
    Addresses settings.prometheus_url and settings.alertmanager_url, bearer token settings.prometheus_token if the servers need one.
* "grafana":
    grafana.alerts (filter, folder): the alerts of Grafana's unified alerting (GET /api/alertmanager/grafana/api/v2/alerts; when that
      is not there, GET /api/prometheus/grafana/api/v1/alerts), with a link to the dashboard panel from the annotations __dashboardUid__ and
      __panelId__. settings.grafana_url and a service account token with the Viewer role (settings.grafana_token).

Every alert comes back in one shape: {id (stable id: fingerprint or monitor id), title, labels, annotations, state (firing | resolved),
starts_at, ends_at, url, value, metric}. An alert whose ends_at has passed counts as resolved.

Rules:
* Only GET requests are made: nothing is created, muted, silenced, acknowledged or resolved in a monitoring tool.
* Calls are bounded: at most 200 monitors (two pages of 100), 500 alerts, 20 metric queries a call, 30 s timeout per request.
* Without credentials each integration answers with fixed demonstration data, marked mock: the services api, web, notifications and
  payments of the DevOps demonstration, with a critical "High error rate" on payments in production that starts 40 minutes after its
  production deployment, a latency warning on api, a resolved alert on web, a noisy alert on notifications that fired 7 times, and
  error_rate and p95_ms series.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.engineering import Engineering, add
from app.tools.http import HttpClient
from app.tools.jira import obj

MAX_MONITORS = 200
MAX_ALERTS = 500
MAX_QUERIES = 20
MAX_POINTS = 12                 # points kept per series and query
TIMEOUT = 30
METRIC_NAMES = ("error_rate", "p95_ms", "availability", "throughput")
SERVICE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,119}$")

TAGS = {"type": "string", "maxLength": 300, "pattern": "^[A-Za-z0-9_.:/\\-, ]*$"}
QUERY = {"type": "string", "minLength": 1, "maxLength": 2000}
MATCHER = {"type": "string", "maxLength": 300}
METRICS = {"type": "array", "maxItems": 8, "items": obj(["metric", "query"], metric={"type": "string", "enum": list(METRIC_NAMES)}, query=QUERY)}
SERVICES = {"type": "array", "maxItems": 10, "items": {"type": "string", "pattern": SERVICE_NAME.pattern}}
MINUTES = {"type": "integer", "minimum": 5, "maximum": 1440}
EPOCH = {"type": "integer", "minimum": 0, "maximum": 10_000_000_000}


def _iso(x: datetime | None) -> str | None:
    return x.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if x else None


def _time(v: Any) -> datetime | None:
    """ISO text, or seconds / milliseconds since 1970 → an aware datetime; None for empty, the zero time of Go ("0001-…") or rubbish."""
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)) or (isinstance(v, str) and re.fullmatch(r"\d{9,13}(\.\d+)?", v.strip())):
        n = float(v)
        return datetime.fromtimestamp(n / 1000 if n > 1e11 else n, timezone.utc)
    s = str(v).strip()
    if s.startswith("0001-"):
        return None
    s = re.sub(r"(\.\d{6})\d+", r"\1", s.replace("Z", "+00:00"))       # Go gives nanoseconds
    try:
        t = datetime.fromisoformat(s)
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def fingerprint(labels: dict) -> str:
    """The same id for the same label set (Prometheus's own alerts have no fingerprint)."""
    return hashlib.sha256(json.dumps(labels, sort_keys=True).encode()).hexdigest()[:16]


def state_of(starts: datetime | None, ends: datetime | None, said: str = "", now: datetime | None = None) -> str:
    """firing, unless the tool says resolved/inactive/normal or the end time has passed."""
    now = now or datetime.now(timezone.utc)
    if said.lower() in ("resolved", "inactive", "normal", "ok"):
        return "resolved"
    if ends is not None and ends <= now and (starts is None or ends > starts):
        return "resolved"
    return "firing"


def am_alert(a: dict, base_url: str = "", now: datetime | None = None) -> dict:
    """One alert of Alertmanager (API v2 or webhook v4) or of Grafana (same shapes, with dashboard and panel links)."""
    labels = {str(k): str(v) for k, v in list((a.get("labels") or {}).items())[:40]}
    ann = {str(k): str(v)[:1000] for k, v in list((a.get("annotations") or {}).items())[:20]}
    starts, ends = _time(a.get("startsAt")), _time(a.get("endsAt"))
    st = a.get("status")
    said = str(st.get("state") if isinstance(st, dict) else st or "")
    url = str(a.get("panelURL") or a.get("dashboardURL") or "")
    if not url and ann.get("__dashboardUid__") and base_url:
        url = f"{base_url}/d/{ann['__dashboardUid__']}" + (f"?viewPanel={ann['__panelId__']}" if ann.get("__panelId__") else "")
    url = url or str(a.get("generatorURL") or "")
    value = None
    vals = a.get("values")
    if isinstance(vals, dict):
        value = next((float(v) for v in vals.values() if isinstance(v, (int, float))), None)
    state = state_of(starts, ends, "" if said in ("active", "suppressed", "unprocessed") else said, now)
    return {"id": str(a.get("fingerprint") or fingerprint(labels)), "title": labels.get("alertname") or ann.get("summary") or "Alert",
            "labels": labels, "annotations": {k: v for k, v in ann.items() if not k.startswith("__")} | (
                {"dashboard_uid": ann["__dashboardUid__"]} if ann.get("__dashboardUid__") else {}),
            "state": state, "starts_at": _iso(starts), "ends_at": _iso(ends) if state == "resolved" else None,
            "url": url[:500], "value": value, "metric": labels.get("__name__", ""), "tool_state": said}


def prom_alert(a: dict) -> dict:
    """One alert of Prometheus's own GET /api/v1/alerts (state firing or pending; pending ones are left out by the caller)."""
    labels = {str(k): str(v) for k, v in list((a.get("labels") or {}).items())[:40]}
    ann = {str(k): str(v)[:1000] for k, v in list((a.get("annotations") or {}).items())[:20]}
    try:
        value = float(a.get("value")) if a.get("value") not in (None, "") else None
    except (TypeError, ValueError):
        value = None
    return {"id": fingerprint(labels), "title": labels.get("alertname") or ann.get("summary") or "Alert", "labels": labels, "annotations": ann,
            "state": "firing", "starts_at": _iso(_time(a.get("activeAt"))), "ends_at": None, "url": "", "value": value, "metric": "",
            "tool_state": str(a.get("state") or "")}


DD_STATE = {"alert": "firing", "warn": "firing", "no data": "firing", "ok": "resolved"}


def tags_of(tags: list) -> dict[str, str]:
    """Datadog tags ["service:payments", "env:prod", "team"] → {service: payments, env: prod, team: ""} (first value of each)."""
    out: dict[str, str] = {}
    for t in tags or []:
        k, _, v = str(t).partition(":")
        out.setdefault(k.strip(), v.strip())
    return out


def dd_monitor(m: dict, site: str) -> dict | None:
    """A Datadog monitor in the shape of an alert: Alert → critical when priority 1, else error; Warn → warning; No Data → info;
    OK → resolved. Muted, skipped and unknown states are left out (None)."""
    st = str(m.get("overall_state") or "").lower()
    if st not in DD_STATE:
        return None
    labels = tags_of(m.get("tags") or [])
    prio = m.get("priority")
    labels["severity"] = ("critical" if prio in (1, "1") else "error") if st == "alert" else "warning" if st == "warn" else "info"
    labels["monitor_type"] = str(m.get("type") or "")
    changed = _time(m.get("overall_state_modified"))
    q = str(m.get("query") or "")
    metric = re.search(r"[a-z_][a-z0-9_.]*\{", q)
    return {"id": f"monitor-{m.get('id')}", "title": str(m.get("name") or f"Monitor {m.get('id')}")[:500], "labels": labels,
            "annotations": {"message": str(m.get("message") or "")[:1000]}, "state": DD_STATE[st],
            "starts_at": _iso(changed) if st != "ok" else None, "ends_at": _iso(changed) if st == "ok" else None,
            "url": f"https://app.{site}/monitors/{m.get('id')}", "value": None, "metric": metric.group(0)[:-1] if metric else "",
            "tool_state": str(m.get("overall_state") or "")}


def expand(metrics: list[dict], services: list[str]) -> list[tuple[str, str, str]]:
    """[(service, metric, query)] for each metric query and service ({service} replaced), at most MAX_QUERIES. A query without {service}
    runs once (service "")."""
    out: list[tuple[str, str, str]] = []
    for m in metrics or []:
        if "{service}" in m["query"]:
            out += [(s, m["metric"], m["query"].replace("{service}", s)) for s in services if SERVICE_NAME.match(s)]
        else:
            out.append(("", m["metric"], m["query"]))
    return out[:MAX_QUERIES]


def services_in(alerts: list[dict]) -> list[str]:
    seen: list[str] = []
    for a in alerts:
        s = a["labels"].get("service") or a["labels"].get("app") or a["labels"].get("job") or ""
        if s and SERVICE_NAME.match(s) and s not in seen:
            seen.append(s)
    return seen[:10]


# ------------------------------------------------------------------ Datadog

class DatadogIntegration(Integration):
    name = "datadog"

    def __init__(self, api_key: str, app_key: str, site: str | None = None):
        self.site = (site or "datadoghq.com").strip().removeprefix("https://").removeprefix("api.").strip("/")
        self.http = HttpClient(f"https://api.{self.site}", headers={"DD-API-KEY": api_key, "DD-APPLICATION-KEY": app_key}, timeout=TIMEOUT)

    async def health(self) -> HealthResult:
        ok = (await self.http.get("/api/v1/validate")).json().get("valid")
        return HealthResult(integration=self.name, ok=bool(ok), mode="live", detail=f"Datadog {self.site} " + ("accepts the keys" if ok else "refuses the API key"))

    async def _series(self, query: str, start: int, end: int) -> list[dict]:
        d = (await self.http.get("/api/v1/query", params={"from": start, "to": end, "query": query})).json()
        out = []
        for s in (d.get("series") or [])[:20]:
            pts = [(_iso(_time(p[0])), p[1]) for p in s.get("pointlist") or [] if isinstance(p, list) and len(p) == 2 and p[1] is not None]
            out.append({"scope": str(s.get("scope") or ""), "metric": str(s.get("metric") or ""), "points": pts[-MAX_POINTS:]})
        return out

    async def metrics(self, query: str, **kw) -> ToolResult:
        end = int(kw.get("to") or datetime.now(timezone.utc).timestamp())
        start = int(kw.get("from") or end - 3600)
        return ToolResult(ok=True, source_ref="DATADOG:query", data={"query": query, "series": await self._series(query, start, end)})

    async def monitors(self, tags: str = "", metrics: list | None = None, services: list | None = None, minutes: int = 60) -> ToolResult:
        rows: list[dict] = []
        for page in range(MAX_MONITORS // 100):
            params: dict[str, Any] = {"with_downtimes": "false", "page": page, "page_size": 100}
            if tags.strip():
                params["monitor_tags"] = tags.strip()
            got = (await self.http.get("/api/v1/monitor", params=params)).json() or []
            rows += got
            if len(got) < 100:
                break
        alerts = [a for a in (dd_monitor(m, self.site) for m in rows[:MAX_MONITORS] if isinstance(m, dict)) if a]
        measures = []
        if metrics:
            end = int(datetime.now(timezone.utc).timestamp())
            for svc, metric, q in expand(metrics, list(services or []) or services_in(alerts)):
                for s in await self._series(q, end - 60 * minutes, end):
                    measures += [{"service": svc or tags_of(s["scope"].split(",")).get("service", ""), "metric": metric, "environment": "",
                                  "at": at, "value": v} for at, v in s["points"]]
        return ToolResult(ok=True, source_ref=f"DATADOG:monitors:{tags or 'all'}", data={"alerts": alerts, "measures": measures, "monitors": len(rows)})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="datadog.monitors", integration=self.name,
                              description="Datadog monitors (state Alert/Warn/No Data/OK, priority, service: and env: tags) as alerts, and optionally metric "
                                          "queries per service as measures. Read only.",
                              input_schema=obj([], tags=TAGS, metrics=METRICS, services=SERVICES, minutes=MINUTES)), self.monitors, cache_ttl=60),
                Tool(ToolSpec(name="datadog.metrics", integration=self.name, description="One Datadog metric query over a time range (seconds). Read only.",
                              input_schema=obj(["query"], **{"query": QUERY, "from": EPOCH, "to": EPOCH})), self.metrics, cache_ttl=60)]


# ------------------------------------------------------------------ Prometheus and Alertmanager

class PrometheusIntegration(Integration):
    name = "prometheus"

    def __init__(self, prometheus_url: str | None, alertmanager_url: str | None, token: str | None = None):
        h = {"Authorization": f"Bearer {token}"} if token else {}
        self.prom = HttpClient(prometheus_url.rstrip("/"), headers=h, timeout=TIMEOUT) if prometheus_url else None
        self.am = HttpClient(alertmanager_url.rstrip("/"), headers=h, timeout=TIMEOUT) if alertmanager_url else None

    async def health(self) -> HealthResult:
        parts = []
        if self.am is not None:
            v = (await self.am.get("/api/v2/status")).json()
            parts.append(f"Alertmanager {(v.get('versionInfo') or {}).get('version', '')}".strip())
        if self.prom is not None:
            v = (await self.prom.get("/api/v1/status/buildinfo")).json()
            parts.append(f"Prometheus {(v.get('data') or {}).get('version', '')}".strip())
        return HealthResult(integration=self.name, ok=True, mode="live", detail=", ".join(parts) + " answer")

    async def _range(self, query: str, start: float, end: float, step: int) -> list[dict]:
        if self.prom is None:
            raise ValueError("PROMETHEUS_URL is not set.")
        d = (await self.prom.get("/api/v1/query_range", params={"query": query, "start": start, "end": end, "step": step})).json()
        return [{"labels": r.get("metric") or {}, "points": [(_iso(_time(float(t))), float(v)) for t, v in (r.get("values") or []) if v not in ("NaN", "+Inf", "-Inf")][-MAX_POINTS:]}
                for r in ((d.get("data") or {}).get("result") or [])[:20]]

    async def query(self, query: str, time: int | None = None, start: int | None = None, end: int | None = None, step: int | None = None) -> ToolResult:
        if self.prom is None:
            return ToolResult(ok=False, error="PROMETHEUS_URL is not set.")
        if start is not None:
            end = end or int(datetime.now(timezone.utc).timestamp())
            series = await self._range(query, start, end, step or max(15, (end - start) // MAX_POINTS))
            return ToolResult(ok=True, source_ref="PROMETHEUS:query_range", data={"query": query, "series": series})
        d = (await self.prom.get("/api/v1/query", params={"query": query, **({"time": time} if time else {})})).json()
        res = (d.get("data") or {}).get("result") or []
        return ToolResult(ok=True, source_ref="PROMETHEUS:query", data={"query": query, "result": res[:100]})

    async def alerts(self, matchers: list | None = None, metrics: list | None = None, services: list | None = None, minutes: int = 60) -> ToolResult:
        if self.am is not None:
            params = [("active", "true"), *[("filter", m) for m in (matchers or [])[:10]]]
            raw = (await self.am.get("/api/v2/alerts", params=params)).json() or []
            alerts = [am_alert(a) for a in raw[:MAX_ALERTS] if isinstance(a, dict)]
            origin = "alertmanager"
        elif self.prom is not None:
            raw = ((await self.prom.get("/api/v1/alerts")).json().get("data") or {}).get("alerts") or []
            alerts = [prom_alert(a) for a in raw[:MAX_ALERTS] if isinstance(a, dict) and a.get("state") == "firing"]
            want = [m for m in (matchers or []) if "=" in m]
            for m in want:            # name="value" or name=value: the same filter Alertmanager would apply
                k, _, v = m.partition("=")
                alerts = [a for a in alerts if a["labels"].get(k.strip().rstrip("!~")) == v.strip().strip('"')]
            origin = "prometheus"
        else:
            return ToolResult(ok=False, error="Neither ALERTMANAGER_URL nor PROMETHEUS_URL is set.")
        measures = []
        if metrics and self.prom is not None:
            end = datetime.now(timezone.utc).timestamp()
            for svc, metric, q in expand(metrics, list(services or []) or services_in(alerts)):
                for s in await self._range(q, end - 60 * minutes, end, max(15, 60 * minutes // MAX_POINTS)):
                    measures += [{"service": svc or s["labels"].get("service") or s["labels"].get("job", ""), "metric": metric,
                                  "environment": s["labels"].get("env") or s["labels"].get("environment") or "", "at": t, "value": v}
                                 for t, v in s["points"]]
        return ToolResult(ok=True, source_ref=f"PROMETHEUS:{origin}", data={"alerts": alerts, "measures": measures, "origin": origin})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="prometheus.alerts", integration=self.name,
                              description="Active alerts of Alertmanager (or Prometheus) with their labels (service, job, env, severity), and optionally "
                                          "PromQL range queries per service as measures. Read only.",
                              input_schema=obj([], matchers={"type": "array", "maxItems": 10, "items": MATCHER}, metrics=METRICS, services=SERVICES,
                                               minutes=MINUTES)), self.alerts, cache_ttl=30),
                Tool(ToolSpec(name="prometheus.query", integration=self.name,
                              description="One PromQL query: instant (time) or over a range (start, end, step in seconds). Read only.",
                              input_schema=obj(["query"], query=QUERY, time=EPOCH, start=EPOCH, end=EPOCH,
                                               step={"type": "integer", "minimum": 1, "maximum": 86400})), self.query, cache_ttl=30)]


# ------------------------------------------------------------------ Grafana

class GrafanaIntegration(Integration):
    name = "grafana"

    def __init__(self, base_url: str, token: str):
        self.base = base_url.rstrip("/")
        self.http = HttpClient(self.base, headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT)

    async def health(self) -> HealthResult:
        v = (await self.http.get("/api/health")).json()
        return HealthResult(integration=self.name, ok=v.get("database", "ok") == "ok", mode="live", detail=f"Grafana {v.get('version', '')}".strip())

    async def alerts(self, filter: list | None = None, folder: str = "") -> ToolResult:  # noqa: A002  (the name Grafana uses)
        matchers = [*(filter or [])[:10], *([f'grafana_folder="{folder}"'] if folder else [])]
        try:
            raw = (await self.http.get("/api/alertmanager/grafana/api/v2/alerts", params=[("active", "true"), *[("filter", m) for m in matchers]])).json() or []
            alerts = [am_alert(a, self.base) for a in raw[:MAX_ALERTS] if isinstance(a, dict)]
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 404:
                raise
            d = (await self.http.get("/api/prometheus/grafana/api/v1/alerts")).json()
            alerts = [prom_alert(a) for a in ((d.get("data") or {}).get("alerts") or [])[:MAX_ALERTS]
                      if isinstance(a, dict) and str(a.get("state") or "").lower() in ("firing", "alerting")]
            for m in matchers:
                k, _, v = m.partition("=")
                alerts = [a for a in alerts if a["labels"].get(k.strip().rstrip("!~")) == v.strip().strip('"')]
        return ToolResult(ok=True, source_ref=f"GRAFANA:{folder or 'all'}", data={"alerts": alerts, "measures": []})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="grafana.alerts", integration=self.name,
                              description="Alerts of Grafana unified alerting with their labels and a link to the dashboard panel. Read only.",
                              input_schema=obj([], filter={"type": "array", "maxItems": 10, "items": MATCHER},
                                               folder={"type": "string", "maxLength": 200})), self.alerts, cache_ttl=30)]


# ------------------------------------------------------------------ demonstration data
# Times are counted back from the hour the server started, so that every pull of one server gives the same alerts (nothing twice).
# The DevOps demonstration (app/delivery/intel/devops_env.py) deploys payments to production 2 days and 8 hours before that hour.

MOCK_NOW = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
PAYMENTS_DEPLOYED_AGO = timedelta(days=2, hours=8)
MOCK_SERVICES = ("api", "web", "notifications", "payments")


def _am(name: str, service: str, severity: str, starts: datetime, ends: datetime | None, summary: str, extra: dict | None = None,
        env: str = "production") -> dict:
    labels = {"alertname": name, "service": service, "env": env, "severity": severity, "team": "learning", **(extra or {})}
    return {"labels": labels, "annotations": {"summary": summary}, "startsAt": _iso(starts),
            "endsAt": _iso(ends) if ends else _iso(MOCK_NOW + timedelta(days=3650)), "fingerprint": fingerprint(labels)[:12],
            "generatorURL": f"https://prometheus.example.org/graph?g0.expr=alert%3D{name.replace(' ', '%20')}", "status": {"state": "active"}}


def mock_prometheus(a: dict, payments_deployed: datetime | None = None) -> dict:
    """A critical "High error rate" on payments 40 minutes after its production deployment; a latency warning on api; a resolved alert on
    web (its end time has passed)."""
    dep = payments_deployed or (MOCK_NOW - PAYMENTS_DEPLOYED_AGO)
    raw = [_am("High error rate", "payments", "critical", dep + timedelta(minutes=40), None, "5xx responses of payments above 5% for 10 minutes"),
           _am("High latency", "api", "warning", MOCK_NOW - timedelta(hours=5), None, "p95 response time of api above 800 ms"),
           _am("Pod restarting", "web", "error", MOCK_NOW - timedelta(days=1, hours=3), MOCK_NOW - timedelta(days=1, hours=2, minutes=20),
               "web restarted 4 times in 15 minutes")]
    alerts = [am_alert(x) for x in raw]
    measures = []
    if a.get("metrics"):
        measures = _mock_measures(a, dep)
    return {"alerts": alerts, "measures": measures, "origin": "alertmanager", "mock": True}


def mock_grafana(a: dict) -> dict:
    """A noisy "Queue consumer lag" on notifications: fired 7 times in the last 6 days, the last one still firing; dashboard links."""
    out = []
    for n in range(7):
        start = MOCK_NOW - timedelta(days=6) + timedelta(hours=20 * n)
        end = None if n == 6 else start + timedelta(minutes=12)
        x = _am("Queue consumer lag", "notifications", "warning", start, end, "Consumer lag of the notifications queue above 1000 messages",
                {"grafana_folder": "Learning"})
        x["annotations"] |= {"__dashboardUid__": "notif-queue", "__panelId__": "4"}
        x["fingerprint"] = "graf-notif-lag"
        out.append(am_alert(x, "https://grafana.example.org"))
    return {"alerts": out, "measures": [], "mock": True}


def _mock_measures(a: dict, dep: datetime) -> list[dict]:
    """Every 5 minutes over the last hour, and hourly over the 3 days before: payments' error rate rises from 0.4% to 6% and its p95 from
    320 to 900 ms after its deployment; api's p95 is about 950 ms; the others are healthy."""
    services = [s for s in (a.get("services") or MOCK_SERVICES) if s in MOCK_SERVICES] or list(MOCK_SERVICES)
    wanted = {m["metric"] for m in a.get("metrics") or []} or {"error_rate", "p95_ms"}
    times = [MOCK_NOW - timedelta(hours=h) for h in range(72, 0, -1)] + [MOCK_NOW - timedelta(minutes=5 * k) for k in range(11, -1, -1)]
    out = []
    for s in services:
        for t in times:
            after = s == "payments" and t >= dep
            vals = {"error_rate": 0.06 if after else 0.004 if s == "payments" else 0.002,
                    "p95_ms": 900 if after else 950 if s == "api" else 320 if s == "payments" else 280,
                    "availability": 0.97 if after else 0.9995, "throughput": 1200.0}
            for m in wanted & set(vals):
                out.append({"service": s, "metric": m, "environment": "production", "at": _iso(t), "value": vals[m]})
    return out


def mock_datadog(a: dict, payments_deployed: datetime | None = None) -> dict:
    dep = payments_deployed or (MOCK_NOW - PAYMENTS_DEPLOYED_AGO)
    monitors = [
        {"id": 7001, "name": "[payments] Checkout error rate above 5%", "overall_state": "Alert", "priority": 1,
         "overall_state_modified": _iso(dep + timedelta(minutes=45)), "tags": ["service:payments", "env:production", "team:learning"],
         "query": "avg(last_10m):sum:trace.http.request.errors{service:payments}.as_count() > 5", "type": "query alert"},
        {"id": 7002, "name": "[api] p95 latency above 800 ms", "overall_state": "Warn", "priority": 3,
         "overall_state_modified": _iso(MOCK_NOW - timedelta(hours=4)), "tags": ["service:api", "env:production", "team:learning"],
         "query": "avg(last_15m):p95:trace.http.request{service:api} > 0.8", "type": "query alert"},
        {"id": 7003, "name": "[web] 5xx responses", "overall_state": "OK", "priority": 2,
         "overall_state_modified": _iso(MOCK_NOW - timedelta(days=1, hours=2)), "tags": ["service:web", "env:production", "team:learning"],
         "query": "sum(last_5m):sum:trace.http.request.errors{service:web}.as_count() > 50", "type": "query alert"},
    ]
    alerts = [x for x in (dd_monitor(m, "datadoghq.com") for m in monitors) if x]
    return {"alerts": alerts, "measures": _mock_measures(a, dep) if a.get("metrics") else [], "monitors": len(monitors), "mock": True}


def _mock_query(a: dict) -> dict:
    svc = next((s for s in MOCK_SERVICES if s in a.get("query", "")), "api")
    pts = [m for m in _mock_measures({"services": [svc], "metrics": [{"metric": "error_rate", "query": ""}]}, MOCK_NOW - PAYMENTS_DEPLOYED_AGO)][-MAX_POINTS:]
    return {"query": a.get("query"), "series": [{"scope": f"service:{svc}", "metric": "error_rate", "points": [[p["at"], p["value"]] for p in pts]}], "mock": True}


add(Engineering("datadog", lambda s: DatadogIntegration(s.datadog_api_key, s.datadog_app_key, getattr(s, "datadog_site", None))
                if getattr(s, "datadog_api_key", None) and getattr(s, "datadog_app_key", None) else None,
                lambda: DatadogIntegration("x", "x").tools(), {"datadog.monitors": mock_datadog, "datadog.metrics": _mock_query}))
add(Engineering("prometheus", lambda s: PrometheusIntegration(getattr(s, "prometheus_url", None), getattr(s, "alertmanager_url", None),
                                                              getattr(s, "prometheus_token", None))
                if getattr(s, "prometheus_url", None) or getattr(s, "alertmanager_url", None) else None,
                lambda: PrometheusIntegration("https://prometheus.example.org", "https://alertmanager.example.org").tools(),
                {"prometheus.alerts": mock_prometheus, "prometheus.query": _mock_query}))
add(Engineering("grafana", lambda s: GrafanaIntegration(s.grafana_url, s.grafana_token)
                if getattr(s, "grafana_url", None) and getattr(s, "grafana_token", None) else None,
                lambda: GrafanaIntegration("https://grafana.example.org", "x").tools(), {"grafana.alerts": mock_grafana}))
