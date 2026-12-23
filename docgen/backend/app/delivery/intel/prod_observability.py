"""Monitoring and observability: the alerts and metrics of Datadog, Prometheus (Alertmanager) and Grafana, and which alerts became incidents.

Where the records come from (all read only: nothing is created, muted, silenced, acknowledged or resolved in a monitoring tool):

* Connectors (Import → Connectors), pulled by hand or on a schedule, through the tools of app/tools/prod_observability.py:
    datadog     monitors in state Alert / Warn / No Data / OK; setting `tags` filters the monitors (e.g. team:learning); optional `metrics`
                "error_rate=<query>, p95_ms=<query>" with a {service} placeholder, run for each service of setting `services` (else the
                services of the monitors); `minutes` of metrics to read (60).
    prometheus  active alerts of Alertmanager (else of Prometheus); optional `matchers` (team="learning", comma separated); optional
                `metrics` PromQL with {service}; `services`; `minutes`.
    grafana     alerts of Grafana unified alerting; optional `folder` and `labels` (matchers).
  Every kind takes `environments`: "label value=environment", e.g. "prod=production, learning-prod=production".
* The webhook POST /api/hooks/alerts/{project id}/{prometheus | grafana | datadog | generic} (router `hooks`, included by app/main.py):
  the tool pushes alerts as they fire and resolve. See `alert_hook` for the payloads and the header to send.

How an alert is recorded (record_alerts), the same for connectors and the webhook:
* One row of di_alerts per firing episode: external_id = <the tool's stable id>@<start time>; the stable id is the Alertmanager or
  Grafana fingerprint, or monitor-<id> for Datadog. A report of an alert that is already firing updates that row, so a pull or a webhook
  call repeated changes nothing and nothing is recorded twice; a later firing of the same alert after it resolved is a new episode.
* Resolved, when (labels._resolved_by says which):
    "tool"          the tool says so: status resolved, Datadog state OK, Datadog transition Recovered, or an end time that has passed;
    "not reported"  a connector pull no longer reports an alert that the same connector saw firing (only that connector's alerts; the
                    webhook never resolves by absence, because a call carries only the alerts that changed).
* environment: the label env, environment, deployment_environment or namespace → the connector's setting `environments` → an environment
  of the project with that name or kind (prod → production) → else the value as it is; no label: the project's production environment.
* service: label service, app, app_kubernetes_io_name, job or container; severity: critical | error | warning | info from the label
  severity or priority (page/P1/sev1 → critical, high/P2/sev2 → error, warning/P3 → warning, info/low/P4/P5 → info; else warning).
* Metric points become di_service_measures (source = the tool), the figures production_monitoring compares with monitoring.slo; a point
  of the same service, metric and time is recorded once. error_rate and availability must be shares from 0 to 1, else they are skipped.

The insight `observability` (Monitoring and alerts) counts from these rows; see `compute`.
"""
from __future__ import annotations

import hmac
import json
import re
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_container
from app.container import Container
from app.delivery import config, connectors, modules
from app.delivery import insights as I
from app.delivery.agents.base import Evidence, Proposal
from app.delivery.intel import operations_common as oc
from app.delivery.intel.devops_env import pairs, resolve
from app.delivery.models import DiAlert, DiDeployment, DiIncident, DiServiceMeasure, utcnow
from app.models import Workspace
from app.pipeline.engine import audit
from app.tools.prod_observability import METRIC_NAMES, _time, am_alert, tags_of

C = I.Col
_L = ("platform", "tenant", "business_unit", "project")
config.register(config.Key("observability.noisy_count", "An alert that fires this many times in the window is noisy", "int", 5, _L,
                           "Monitoring and alerts", minimum=2, maximum=1000,
                           help="Counted per alert (tool, title, service and environment) over the days of the report."))
config.register(config.Key("observability.after_deploy_hours", "An alert this many hours after a production deployment of its service makes the "
                           "deployment a suspect", "int", 2, _L, "Monitoring and alerts", minimum=1, maximum=72))

SOURCES = ("datadog", "prometheus", "grafana", "sentry", "pagerduty", "api")
SEVERITIES = ("critical", "error", "warning", "info")
SEVERITY_WORDS = {"critical": ("critical", "crit", "page", "p1", "sev1", "fatal", "disaster", "emergency"),
                  "error": ("error", "err", "high", "major", "p2", "sev2"),
                  "warning": ("warning", "warn", "medium", "minor", "average", "p3", "sev3"),
                  "info": ("info", "informational", "low", "none", "notice", "p4", "p5", "sev4", "sev5")}
SERVICE_LABELS = ("service", "app", "app_kubernetes_io_name", "app.kubernetes.io/name", "job", "container")
ENV_LABELS = ("env", "environment", "deployment_environment", "namespace")
TITLE = {"datadog": "Datadog", "prometheus": "Prometheus", "grafana": "Grafana", "sentry": "Sentry", "pagerduty": "PagerDuty", "api": "Other tool (API)"}


# ------------------------------------------------------------------ reading labels

def severity_of(labels: dict) -> str:
    v = str(labels.get("severity") or labels.get("priority") or "").strip().lower()
    return next((k for k, words in SEVERITY_WORDS.items() if v in words), "warning")


def service_of(labels: dict) -> str:
    return next((str(labels[k])[:200] for k in SERVICE_LABELS if labels.get(k)), "")


class Places:
    """Turns the environment label of an alert into an environment of the project (see the module's text)."""

    def __init__(self, db: Session, tenant_id: str, project_id: str, cfg: dict | None = None):
        self.envs = oc.environments(db, tenant_id, project_id)
        self.prod = next((e.name for e in self.envs if e.kind == "production"), "production")
        self.fixed = {k.lower(): v for k, v in pairs((cfg or {}).get("environments", "")) if k and v}

    def __call__(self, value: str) -> str:
        v = (value or "").strip()
        if not v:
            return self.prod
        fixed = self.fixed.get(v.lower())
        return (resolve(fixed, self.envs) or fixed if fixed else resolve(v, self.envs) or v)[:40]

    def of(self, labels: dict) -> str:
        return self(next((str(labels[k]) for k in ENV_LABELS if labels.get(k)), ""))


# ------------------------------------------------------------------ recording alerts and measures

def _ext(base: str, started: datetime) -> str:
    return f"{base[:270]}@{oc.aware(started):%Y%m%dT%H%M%SZ}"


def _base(external_id: str) -> str:
    return external_id.rsplit("@", 1)[0]


def record_alerts(db: Session, tenant_id: str, project_id: str, actor: str, source: str, alerts: list[dict], via: str, places: Places,
                  covered: bool, mock: bool = False) -> dict:
    """Upserts alerts in the shape of app/tools/prod_observability.py ({id, title, labels, annotations, state, starts_at, ends_at, url,
    value, metric}); see the module's text for the rules. covered: this is a complete answer of a connector (`via`), so its firing alerts
    that are not in it are resolved ("not reported"). Returns the counts: new, updated, unchanged, resolved (by the tool),
    not_reported, reopened, ignored (a resolved report of an alert never seen firing), duplicate."""
    now = I.now()
    norm = []
    for a in alerts:
        base = str(a.get("id") or "").strip()
        if not base:
            continue
        start = _time(a.get("starts_at"))
        norm.append((base, start, a))
    exts = [_ext(b, s) for b, s, _ in norm if s is not None]
    rows = list(db.scalars(select(DiAlert).where(DiAlert.project_id == project_id, DiAlert.source == source,
                                                 or_(DiAlert.status == "firing", DiAlert.external_id.in_(exts or [""])))))
    by_ext = {r.external_id: r for r in rows}
    firing = {_base(r.external_id): r for r in sorted(rows, key=lambda r: oc.aware(r.started_at)) if r.status == "firing"}
    counts = Counter({k: 0 for k in ("new", "updated", "unchanged", "resolved", "not_reported", "reopened", "ignored", "duplicate")})
    seen: set[str] = set()
    for base, start, a in norm:
        state = "resolved" if a.get("state") == "resolved" else "firing"
        ext = _ext(base, start) if start else None
        r = by_ext.get(ext) if ext else None
        r = r or firing.get(base)
        if r is not None and r.id in seen:
            counts["duplicate"] += 1
            continue
        tool_labels = {str(k)[:100]: str(v)[:300] for k, v in list((a.get("labels") or {}).items())[:40] if not str(k).startswith("_")}
        summary = str((a.get("annotations") or {}).get("summary") or (a.get("annotations") or {}).get("description") or "")[:500]
        fields = {"title": str(a.get("title") or "Alert")[:500], "service": service_of(tool_labels), "environment": places.of(tool_labels),
                  "severity": severity_of(tool_labels), "metric": str(a.get("metric") or "")[:200],
                  "value": float(a["value"]) if isinstance(a.get("value"), (int, float)) else None, "url": str(a.get("url") or "")[:500]}
        ends = _time(a.get("ends_at"))
        if r is None:
            if state == "resolved" and start is None:
                counts["ignored"] += 1
                continue
            start = start or now
            r = DiAlert(id=str(uuid.uuid4()), tenant_id=tenant_id, project_id=project_id, source=source, external_id=_ext(base, start), started_at=start, status=state,
                        ended_at=(ends or now) if state == "resolved" else None,
                        labels={**tool_labels, "_via": via, "_summary": summary, "_tool_state": str(a.get("tool_state") or ""), "_mock": mock,
                                **({"_resolved_by": "tool"} if state == "resolved" else {})}, **fields)
            db.add(r)
            by_ext[r.external_id] = r
            if state == "firing":
                firing[base] = r
            counts["new"] += 1
            seen.add(r.id)
            continue
        seen.add(r.id)
        before = (r.status, r.title, r.severity, r.service, r.environment, r.url, r.value)
        for k, v in fields.items():
            if state == "resolved" and (k == "severity" or (not v and v != 0)):
                continue                  # a resolution keeps what the alert fired with (Datadog says OK/success, not the severity)
            setattr(r, k, v)
        lab = {**tool_labels, "_via": via if r.status == "firing" or state == "firing" else (r.labels or {}).get("_via", via),
               "_summary": summary or (r.labels or {}).get("_summary", ""), "_tool_state": str(a.get("tool_state") or ""), "_mock": mock}
        if state == "resolved" and r.status == "firing":
            r.status, r.ended_at = "resolved", ends or now
            lab["_resolved_by"] = "tool"
            firing.pop(base, None)
            counts["resolved"] += 1
        elif state == "firing" and r.status == "resolved":
            r.status, r.ended_at = "firing", None          # the same episode (same start) is firing again: the earlier resolution was wrong
            firing[base] = r
            counts["reopened"] += 1
        elif (r.status, r.title, r.severity, r.service, r.environment, r.url, r.value) != before:
            counts["updated"] += 1
        else:
            counts["unchanged"] += 1
        if r.status == "resolved" and "_resolved_by" not in lab:
            lab["_resolved_by"] = (r.labels or {}).get("_resolved_by", "tool")
        r.labels = lab
    if covered:
        for base, r in list(firing.items()):
            if r.id not in seen and (r.labels or {}).get("_via") == via:
                r.status, r.ended_at = "resolved", now
                r.labels = {**(r.labels or {}), "_resolved_by": "not reported"}
                counts["not_reported"] += 1
    db.flush()
    audit(db, "di.alerts.recorded", tenant_id=tenant_id, workspace_id=project_id, actor=actor, source=source, via=via, mock=mock, **dict(counts))
    return dict(counts)


def record_measures(db: Session, tenant_id: str, project_id: str, source: str, measures: list[dict], places: Places) -> dict:
    """Metric points {service, metric, environment, at, value} → di_service_measures (source = the tool). A point of the same service,
    metric and time as one recorded already is left out ("duplicate"); a point without service, time or a known metric, or a share
    (error_rate, availability) outside 0–1, is skipped. Returns {added, duplicate, skipped}."""
    rows, skipped = [], 0
    for m in measures:
        at, metric, svc = _time(m.get("at")), str(m.get("metric") or ""), str(m.get("service") or "").strip()[:200]
        try:
            v = float(m.get("value"))
        except (TypeError, ValueError):
            v = None
        if at is None or not svc or metric not in METRIC_NAMES or v is None or v < 0 or (metric in ("error_rate", "availability") and v > 1):
            skipped += 1
            continue
        rows.append((svc, metric, places(str(m.get("environment") or "")), at.replace(microsecond=0), v))
    if not rows:
        return {"added": 0, "duplicate": 0, "skipped": skipped}
    first = min(r[3] for r in rows)
    have = {(s, m, oc.aware(t).replace(microsecond=0)) for s, m, t in db.execute(
        select(DiServiceMeasure.service, DiServiceMeasure.metric, DiServiceMeasure.measured_at)
        .where(DiServiceMeasure.project_id == project_id, DiServiceMeasure.measured_at >= first - timedelta(seconds=1)))}
    added = dup = 0
    for svc, metric, env, at, v in rows:
        if (svc, metric, at) in have:
            dup += 1
            continue
        have.add((svc, metric, at))
        db.add(DiServiceMeasure(tenant_id=tenant_id, project_id=project_id, service=svc, environment=env, metric=metric, value=v, measured_at=at,
                                source=source))
        added += 1
    db.flush()
    return {"added": added, "duplicate": dup, "skipped": skipped}


# ------------------------------------------------------------------ connectors

METRIC_SPLIT = re.compile(r",\s*(?=(?:%s)\s*=)" % "|".join(METRIC_NAMES))
MATCHER_SPLIT = re.compile(r",\s*(?=[A-Za-z_][A-Za-z0-9_]*\s*(?:=~|!~|!=|=))")


def metric_queries(text: str) -> list[dict]:
    """'error_rate=sum(rate(x{service="{service}",code=~"5.."}[5m])) / sum(…), p95_ms=…' → [{metric, query}]. Commas inside a query are
    kept: a new part starts only at ", <metric name>="."""
    out = []
    for part in METRIC_SPLIT.split((text or "").strip()):
        name, _, q = part.partition("=")
        name, q = name.strip(), q.strip()
        if not part.strip():
            continue
        if name not in METRIC_NAMES or not q:
            raise HTTPException(422, f"Write metrics as name=query, comma separated; a name is one of {', '.join(METRIC_NAMES)}.")
        out.append({"metric": name, "query": q[:2000]})
    return out[:8]


def _list(text: str) -> list[str]:
    return [x.strip() for x in (text or "").split(",") if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.\-]{0,119}", x.strip())][:10]


def _minutes(cfg: dict) -> int:
    try:
        return max(5, min(int(cfg.get("minutes") or 60), 1440))
    except ValueError:
        return 60


def _metric_args(cfg: dict) -> dict:
    m = metric_queries(cfg.get("metrics", ""))
    return {"metrics": m, "services": _list(cfg.get("services", "")), "minutes": _minutes(cfg)} if m else {}


def _apply(kind: str):
    def apply(db: Session, tenant_id: str, project_id: str, actor: str, source, data: dict, mock: bool) -> dict:
        cfg = (source.defaults or {}).get("connector") or {}
        places = Places(db, tenant_id, project_id, cfg)
        got = record_alerts(db, tenant_id, project_id, actor, kind, data.get("alerts") or [], f"connector:{source.id}", places, True, mock)
        ms = record_measures(db, tenant_id, project_id, kind, data.get("measures") or [], places)
        n = len(data.get("alerts") or [])
        notes = []
        if got["not_reported"]:
            notes.append(f"{got['not_reported']} alert(s) that this connector saw firing are no longer reported, and were marked resolved.")
        if ms["skipped"]:
            notes.append(f"{ms['skipped']} metric point(s) were left out: no service or time, or a share (error_rate, availability) outside 0–1.")
        summary = (f"{TITLE[kind]}: {n} alert(s); {got['new']} new, {got['updated']} updated, {got['resolved'] + got['not_reported']} resolved, "
                   f"{got['unchanged']} unchanged" + (f"; {ms['added']} metric point(s) added ({ms['duplicate']} already there)" if ms["added"] or ms["duplicate"] else "") + ".")
        return {"summary": summary, "alerts": got, "measures": ms, "notes": notes}
    return apply


_ENV_FIELD = "label value=environment, comma separated, when the env label does not say it, e.g. prod=production, learning-prod=production (optional)"

connectors.register_kind(connectors.Kind(
    kind="datadog", title="Datadog", tool="datadog.monitors", needs=(), brings="alerts", integration="datadog",
    args=lambda cfg: {**({"tags": cfg["tags"]} if cfg.get("tags") else {}), **_metric_args(cfg)},
    count=lambda d: len(d.get("alerts") or []), apply=_apply("datadog"),
    hint="Datadog monitors in Alert, Warn or No Data become alerts (OK resolves them), with service: and env: tags; optional metric queries per "
         "service become service figures. Uses the server's DATADOG_API_KEY and DATADOG_APP_KEY; read only: nothing is muted or resolved.",
    fields={"tags": "monitor tags to read, e.g. team:learning (optional)",
            "metrics": "name=query, e.g. error_rate=sum:trace.http.request.errors{service:{service}}.as_rate() / sum:trace.http.request.hits{service:{service}}.as_rate(), "
                       "p95_ms=p95:trace.http.request{service:{service}} * 1000 (optional)",
            "services": "services for the metric queries, comma separated; empty: the services of the monitors (optional)",
            "minutes": "minutes of metrics to read on each pull, 5 to 1440 (default 60)", "environments": _ENV_FIELD}))

connectors.register_kind(connectors.Kind(
    kind="prometheus", title="Prometheus / Alertmanager", tool="prometheus.alerts", needs=(), brings="alerts", integration="prometheus",
    args=lambda cfg: {**({"matchers": [m.strip() for m in MATCHER_SPLIT.split(cfg["matchers"]) if m.strip()][:10]} if cfg.get("matchers") else {}),
                      **_metric_args(cfg)},
    count=lambda d: len(d.get("alerts") or []), apply=_apply("prometheus"),
    hint="Active alerts of Alertmanager (else of Prometheus) with their labels service, job, env and severity; optional PromQL per service "
         "becomes service figures. Uses the server's PROMETHEUS_URL, ALERTMANAGER_URL and PROMETHEUS_TOKEN; read only: nothing is silenced.",
    fields={"matchers": 'Alertmanager matchers, comma separated, e.g. team="learning" (optional)',
            "metrics": 'name=PromQL, e.g. error_rate=sum(rate(http_requests_total{service="{service}",code=~"5.."}[5m])) / sum(rate(http_requests_total{service="{service}"}[5m])), '
                       'p95_ms=1000 * histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{service="{service}"}[5m]))) (optional)',
            "services": "services for the queries, comma separated; empty: the services of the alerts (optional)",
            "minutes": "minutes of metrics to read on each pull, 5 to 1440 (default 60)", "environments": _ENV_FIELD}))

connectors.register_kind(connectors.Kind(
    kind="grafana", title="Grafana alerts", tool="grafana.alerts", needs=(), brings="alerts", integration="grafana",
    args=lambda cfg: {**({"folder": cfg["folder"][:200]} if cfg.get("folder") else {}),
                      **({"filter": [m.strip() for m in MATCHER_SPLIT.split(cfg["labels"]) if m.strip()][:10]} if cfg.get("labels") else {})},
    count=lambda d: len(d.get("alerts") or []), apply=_apply("grafana"),
    hint="Alerts of Grafana unified alerting with a link to their dashboard panel. Uses the server's GRAFANA_URL and a Viewer service account "
         "token (GRAFANA_TOKEN); read only: nothing is silenced.",
    fields={"folder": "only the alert rules of this Grafana folder (optional)", "labels": 'label matchers, e.g. team="learning" (optional)',
            "environments": _ENV_FIELD}))


# ------------------------------------------------------------------ the webhook

hooks = APIRouter(prefix="/api/hooks", tags=["production and incidents"])
HOOK_SOURCES = {"prometheus": "prometheus", "grafana": "grafana", "datadog": "datadog", "generic": "api"}
MAX_BODY = 1_000_000
MAX_HOOK_ALERTS = 500


def datadog_alert(d: dict) -> dict:
    """The JSON of a Datadog webhook (see alert_hook) as an alert: transition Recovered → resolved; Warn → warning; No Data → info;
    else error, or critical when the priority is P1."""
    tr = str(d.get("transition") or "").lower()
    labels = tags_of([t for t in str(d.get("tags") or "").split(",") if t.strip()]) | tags_of([t for t in str(d.get("scope") or "").split(",") if ":" in t])
    labels.pop("", None)
    p = str(d.get("priority") or "").upper()
    kind = str(d.get("alert_type") or "").lower()
    labels["severity"] = ("warning" if "warn" in tr or kind == "warning" else "info" if "no data" in tr or kind in ("info", "success")
                          else "critical" if p == "P1" else "error")
    at = _time(d.get("date")) or _time(d.get("last_updated"))
    resolved = tr.startswith("recovered") or kind == "success"
    title = re.sub(r"^\[(triggered|re-triggered|recovered|warn|re-warn|no data|re-no data)[^\]]*\]\s*", "", str(d.get("title") or ""), flags=re.I)
    return {"id": f"monitor-{d.get('id')}" if d.get("id") not in (None, "") else "", "title": title or "Datadog monitor",
            "labels": labels, "annotations": {"summary": str(d.get("body") or "")[:500]}, "state": "resolved" if resolved else "firing",
            "starts_at": None if resolved else (at.isoformat() if at else None), "ends_at": at.isoformat() if resolved and at else None,
            "url": str(d.get("link") or ""), "metric": str(d.get("metric") or ""), "value": None, "tool_state": str(d.get("transition") or "")}


def generic_alert(d: dict) -> dict:
    labels = {str(k): str(v) for k, v in list((d.get("labels") or {}).items())[:40]} if isinstance(d.get("labels"), dict) else {}
    for k in ("service", "environment", "severity"):
        if d.get(k):
            labels[k] = str(d[k])
    try:
        value = float(d["value"]) if d.get("value") not in (None, "") else None
    except (TypeError, ValueError):
        value = None
    st = str(d.get("status") or "firing").lower()
    return {"id": str(d.get("id") or ""), "title": str(d.get("title") or "Alert"), "labels": labels, "annotations": {"summary": str(d.get("description") or "")},
            "state": "resolved" if st in ("resolved", "ok", "closed") else "firing", "starts_at": d.get("started_at"), "ends_at": d.get("ended_at"),
            "url": str(d.get("url") or ""), "metric": str(d.get("metric") or ""), "value": value, "tool_state": st}


def hook_alerts(source: str, body) -> list[dict]:
    """The alerts of one webhook call, in the shape record_alerts takes."""
    if source in ("prometheus", "grafana"):
        if not isinstance(body, dict) or not isinstance(body.get("alerts"), list):
            raise HTTPException(422, "Expected the Alertmanager / Grafana webhook payload: an object with a list `alerts`.")
        common = body.get("commonLabels") if isinstance(body.get("commonLabels"), dict) else {}
        raw = body["alerts"]
        if len(raw) > MAX_HOOK_ALERTS:
            raise HTTPException(422, f"At most {MAX_HOOK_ALERTS} alerts a call.")
        return [am_alert({**a, "labels": {**common, **(a.get("labels") or {})}}) for a in raw if isinstance(a, dict)]
    items = body if isinstance(body, list) else body.get("alerts") if isinstance(body, dict) and isinstance(body.get("alerts"), list) else [body]
    if len(items) > MAX_HOOK_ALERTS:
        raise HTTPException(422, f"At most {MAX_HOOK_ALERTS} alerts a call.")
    return [(datadog_alert if source == "datadog" else generic_alert)(x) for x in items if isinstance(x, dict)]


def token_ok(secret: str, request: Request) -> bool:
    given = request.headers.get("x-alert-token") or ""
    auth = request.headers.get("authorization") or ""
    if not given and auth.lower().startswith("bearer "):
        given = auth[7:].strip()
    return bool(given) and hmac.compare_digest(given.encode(), secret.encode())


@hooks.post("/alerts/{ws_id}/{source}", status_code=202)
async def alert_hook(ws_id: str, source: str, request: Request, c: Container = Depends(get_container)):
    """A monitoring tool pushes its alerts here as they fire and resolve. source: prometheus (Alertmanager webhook, version 4), grafana
    (Grafana unified alerting contact point "Webhook"), datadog (Webhooks integration with the payload below) or generic.

    Send the secret of the server setting ALERT_WEBHOOK_SECRET in the header `X-Alert-Token: <secret>` (or `Authorization: Bearer <secret>`).
    No secret set on the server: 404. A wrong or missing token: 401. Unknown project: 404; Monitoring and alerts switched off: 409.
    Body: JSON, at most 1 MB and 500 alerts.

    * prometheus, grafana: the tool's own payload ({version, status, commonLabels, alerts: [{status, labels, annotations, startsAt, endsAt,
      fingerprint, generatorURL, panelURL?, dashboardURL?, values?}]}). Alertmanager: `http_config: {authorization: {credentials: <secret>}}`
      and `send_resolved: true`.
    * datadog: in Integrations → Webhooks, the payload
        {"id": "$ALERT_ID", "title": "$ALERT_TITLE", "transition": "$ALERT_TRANSITION", "alert_type": "$ALERT_TYPE",
         "priority": "$ALERT_PRIORITY", "tags": "$TAGS", "scope": "$ALERT_SCOPE", "date": "$DATE", "link": "$LINK", "metric": "$ALERT_METRIC"}
      and a custom header X-Alert-Token; mention @webhook-<name> in the monitors. Recovered resolves the monitor's firing alert.
    * generic: one alert, a list, or {alerts: [...]}, each {id, title, service, environment, severity (critical|error|warning|info),
      status (firing|resolved), started_at, ended_at, metric, value, url, labels}.

    Alerts are recorded as the connectors record them (never twice); nothing is sent back to the tool. Returns {received, new, updated,
    resolved, …}."""
    secret = c.settings.alert_webhook_secret
    if not secret:
        raise HTTPException(404, "The alert webhook is not set up (ALERT_WEBHOOK_SECRET).")
    if source not in HOOK_SOURCES:
        raise HTTPException(404, f"Unknown tool: send to …/{'|'.join(HOOK_SOURCES)}.")
    if not token_ok(secret, request):
        raise HTTPException(401, "The alert token does not match.")
    try:
        declared = int(request.headers.get("content-length") or 0)
    except ValueError:
        declared = 0
    if declared > MAX_BODY:
        raise HTTPException(413, "At most 1 MB a call.")
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > MAX_BODY:
            raise HTTPException(413, "At most 1 MB a call.")
    try:
        body = json.loads(bytes(raw) or b"null")
    except ValueError:
        raise HTTPException(422, "Not JSON.")
    if not isinstance(body, (dict, list)):
        raise HTTPException(422, "Expected a JSON object or list.")
    alerts = hook_alerts(source, body)
    with c.session_factory() as db:
        ws = db.get(Workspace, ws_id)
        if ws is None:
            raise HTTPException(404, "Not found.")
        for m in ("delivery", "observability"):
            if not modules.state(db, c.settings, ws.tenant_id, ws.id, m).on:
                raise HTTPException(409, "Monitoring and alerts is not switched on for this project.")
        kind = HOOK_SOURCES[source]
        got = record_alerts(db, ws.tenant_id, ws.id, f"webhook:{source}", kind, alerts, "webhook", Places(db, ws.tenant_id, ws.id), False)
        audit(db, "di.alerts.webhook", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=f"webhook:{source}", source=kind, received=len(alerts),
              bytes=len(raw))
        db.commit()
    return {"received": len(alerts), **got}


# ------------------------------------------------------------------ the insight

class Params(BaseModel):
    days: int = Field(default=7, ge=1, le=90)
    service: str = Field(default="", max_length=200)
    environment: str = Field(default="", max_length=40)


def _minutes_between(a: datetime | None, b: datetime | None) -> float | None:
    return None if a is None or b is None else round((oc.aware(b) - oc.aware(a)).total_seconds() / 60, 1)


def compute(ctx: I.Ctx, p: Params) -> I.Report:
    """Counts from di_alerts (and di_deployments, di_incidents) for the last `days`, optionally one service and one environment:

    firing now            alerts with status firing (whenever they started), by severity
    alerts in the window  alerts that started in the window
    services alerting     distinct services among the alerts in the window and those firing now
    became incidents      alerts in the window or firing now with incident_id set, against those without
    noisy alerts          alerts (tool, title, service, environment) that fired ≥ observability.noisy_count times in the window
    mean time firing      mean of (ended_at − started_at) in minutes over the alerts in the window that have resolved
    after a deployment    an alert in a production environment that started within observability.after_deploy_hours after a successful
                          deployment of the same service to the same environment (the latest such deployment is the suspect)
    without an incident   critical and error alerts (window or firing) with no incident: candidates for incident identification
    sources               per tool: alerts in the window, firing now, how they came (connector, webhook, demonstration), last seen
    """
    db, pid = ctx.db, ctx.project_id
    now = I.now()
    since = now - timedelta(days=p.days)
    noisy_n = int(config.value(db, ctx.tenant_id, pid, "observability.noisy_count") or 5)
    hours = int(config.value(db, ctx.tenant_id, pid, "observability.after_deploy_hours") or 2)
    q = select(DiAlert).where(DiAlert.project_id == pid, or_(DiAlert.started_at >= since, DiAlert.status == "firing"))
    allr = list(db.scalars(q.order_by(DiAlert.started_at)))
    svc, env = p.service.strip().lower(), p.environment.strip().lower()
    rows = [a for a in allr if (not svc or a.service.lower() == svc) and (not env or a.environment.lower() == env)]
    window = [a for a in rows if oc.aware(a.started_at) >= since]
    firing = [a for a in rows if a.status == "firing"]
    both = {a.id: a for a in window + firing}.values()
    keys = dict(db.execute(select(DiIncident.id, DiIncident.key).where(DiIncident.id.in_([a.incident_id for a in both if a.incident_id] or [""]))).all())
    sev_firing = Counter(a.severity for a in firing)
    services = sorted({a.service for a in both if a.service})
    with_inc = [a for a in both if a.incident_id]
    without = sorted((a for a in both if not a.incident_id and a.severity in ("critical", "error")),
                     key=lambda a: (SEVERITIES.index(a.severity), a.status != "firing", -oc.aware(a.started_at).timestamp()))
    durations = [m for a in window if a.ended_at and (m := _minutes_between(a.started_at, a.ended_at)) is not None and m >= 0]
    mean_minutes = round(sum(durations) / len(durations), 1) if durations else None

    rules: dict[tuple, list[DiAlert]] = defaultdict(list)
    for a in window:
        rules[(a.source, a.title, a.service, a.environment)].append(a)
    noisy = sorted(((k, v) for k, v in rules.items() if len(v) >= noisy_n), key=lambda kv: -len(kv[1]))

    # alerts after a production deployment of the same service
    envs = oc.environments(db, ctx.tenant_id, pid)
    prod = oc.production_names(envs)
    deps = list(db.scalars(select(DiDeployment).where(DiDeployment.project_id == pid, DiDeployment.environment.in_(prod), DiDeployment.status == "succeeded",
                                                      DiDeployment.service.is_not(None), DiDeployment.deployed_at >= since - timedelta(hours=hours))
                          .order_by(DiDeployment.deployed_at)))
    after = []
    for a in sorted(both, key=lambda a: oc.aware(a.started_at)):
        if not a.service or a.environment not in prod:
            continue
        t = oc.aware(a.started_at)
        cand = [d for d in deps if (d.service or "").lower() == a.service.lower() and d.environment == a.environment
                and oc.aware(d.deployed_at) <= t <= oc.aware(d.deployed_at) + timedelta(hours=hours)]
        if cand:
            d = cand[-1]
            after.append((a, d))

    def link(a: DiAlert) -> dict:
        return {"title": a.title, "service": a.service, "environment": a.environment, "severity": a.severity, "status": a.status, "source": TITLE.get(a.source, a.source),
                "started_at": oc.iso(a.started_at), "incident": keys.get(a.incident_id) if a.incident_id else None, "url": a.url or None}

    firing_rows = [{**link(a), "for_hours": I.hours_between(a.started_at, now), "summary": (a.labels or {}).get("_summary") or ""}
                   for a in sorted(firing, key=lambda a: (SEVERITIES.index(a.severity) if a.severity in SEVERITIES else 9, oc.aware(a.started_at)))]
    by_svc = []
    for s in sorted({a.service for a in both}, key=lambda s: (s == "", s)):
        mine = [a for a in both if a.service == s]
        win = [a for a in mine if oc.aware(a.started_at) >= since]
        by_svc.append({"service": s or "(no service)", "alerts": len(win), "firing": sum(a.status == "firing" for a in mine),
                       "serious": sum(a.severity in ("critical", "error") for a in mine), "incidents": sum(bool(a.incident_id) for a in mine),
                       "noisy": sum(1 for k, _ in noisy if k[2] == s), "last": oc.iso(max(oc.aware(a.started_at) for a in mine))})
    by_svc.sort(key=lambda r: (-r["firing"], -r["serious"], -r["alerts"], r["service"]))
    after_rows = [{**link(a), "version": d.version or None, "deployed_at": oc.iso(d.deployed_at),
                   "minutes_after": _minutes_between(d.deployed_at, a.started_at)} for a, d in after]
    without_rows = [link(a) for a in without]
    noisy_rows = [{"title": k[1], "service": k[2], "environment": k[3], "source": TITLE.get(k[0], k[0]), "times": len(v),
                   "firing": any(a.status == "firing" for a in v),
                   "mean_minutes": round(sum(d) / len(d), 1) if (d := [m for a in v if a.ended_at and (m := _minutes_between(a.started_at, a.ended_at)) is not None]) else None,
                   "last": oc.iso(max(oc.aware(a.started_at) for a in v))} for k, v in noisy]
    src_rows = []
    for s in sorted({a.source for a in both}):
        mine = [a for a in both if a.source == s]
        via = Counter(((a.labels or {}).get("_via") or "").split(":")[0] or "unknown" for a in mine)
        src_rows.append({"source": TITLE.get(s, s), "alerts": sum(oc.aware(a.started_at) >= since for a in mine), "firing": sum(a.status == "firing" for a in mine),
                         "via": [f"{k} ({n})" for k, n in via.most_common()], "last_seen": oc.iso(max(oc.aware(a.updated_at or a.started_at) for a in mine)),
                         "mock": any((a.labels or {}).get("_mock") for a in mine)})

    findings: list[I.Note] = []
    for a in firing:
        if a.severity == "critical":
            findings.append(I.Note(statement=f"{a.title} ({a.service or 'no service'}, {a.environment}) is firing since {oc.aware(a.started_at):%Y-%m-%d %H:%M}"
                                             + (f", part of {keys.get(a.incident_id)}." if a.incident_id else ", and no incident is open for it."),
                                   severity="problem", ref=f"alert:{a.id}", ref_text=a.title))
    for a, d in after:
        findings.append(I.Note(statement=f"{a.title} on {a.service} started {_minutes_between(d.deployed_at, a.started_at):g} min after {a.service} "
                                         f"{d.version or ''} was deployed to {d.environment}: the deployment is a suspect.".replace("  ", " "),
                               severity="warning", ref=f"deployment:{d.id}", ref_text=f"{d.service} {d.version}".strip()))
    if without:
        findings.append(I.Note(statement=f"{len(without)} critical or error alert(s) have no incident: "
                                         + ", ".join(f"{a.title} ({a.service or 'no service'})" for a in without[:5]) + ".", severity="warning"))
    for k, v in noisy:
        findings.append(I.Note(statement=f"{k[1]} on {k[2] or 'no service'} fired {len(v)} times in {p.days} days: noisy.", severity="info"))

    proposals: list[Proposal] = []
    if without:
        proposals.append(Proposal(action="advice", title=f"Open an incident for {len(without)} alert(s) without one", risk="low",
                                  summary="Critical and error alerts with no incident: " + "; ".join(f"{a.title} on {a.service or 'no service'} ({a.severity}, {a.status})"
                                                                                                      for a in without[:6])
                                          + ". Open an incident (or link the alert to one), so that it is correlated, owned and counted in MTTR.",
                                  payload={"alerts": [{"id": a.id, "title": a.title, "service": a.service, "severity": a.severity} for a in without[:20]]},
                                  evidence=[Evidence(ref=f"alert:{a.id}", text=a.title) for a in without[:8]]))
    for d_id, grp in _group_by_dep(after).items():
        d = grp[0][1]
        proposals.append(Proposal(action="advice", title=f"Look at the {d.service} {d.version or ''} deployment to {d.environment}".replace("  ", " "), risk="medium",
                                  summary=f"{len(grp)} alert(s) started within {hours} h after it: " + ", ".join(a.title for a, _ in grp[:5])
                                          + ". Check its changes (Root cause), and consider rolling back if the alerts continue.",
                                  payload={"deployment_id": d.id, "alerts": [a.id for a, _ in grp]},
                                  evidence=[Evidence(ref=f"deployment:{d.id}", text=f"{d.service} {d.version}")]))
    for (k, v), nr in list(zip(noisy, noisy_rows))[:3]:
        proposals.append(Proposal(action="advice", title=f"Tune the noisy alert {k[1]} ({k[2] or 'no service'})", risk="low",
                                  summary=f"It fired {len(v)} times in {p.days} days in {TITLE.get(k[0], k[0])}"
                                          + (f", for {nr['mean_minutes']:g} min on average" if nr["mean_minutes"] is not None else "")
                                          + ". Raise its threshold or duration, or fix the cause, so that alerts keep their meaning. Nothing is changed in the tool.",
                                  payload={"source": k[0], "title": k[1], "service": k[2], "environment": k[3], "times": len(v)},
                                  evidence=[Evidence(ref=f"alert:{a.id}", text=a.title) for a in v[-3:]]))

    notes = []
    if not allr:
        notes.append("No alerts yet: add a Datadog, Prometheus or Grafana connector (Import → Connectors), or let the tool push them to "
                     "/api/hooks/alerts/<project id>/<prometheus|grafana|datadog|generic>.")
    if not getattr(ctx.settings, "alert_webhook_secret", None):
        notes.append("The alert webhook is off: set ALERT_WEBHOOK_SECRET on the server to let tools push alerts.")
    if any(r["mock"] for r in src_rows):
        notes.append("Some alerts are demonstration data (mock).")
    records = len(list(both))
    sev_hint = ", ".join(f"{k}: {sev_firing[k]}" for k in SEVERITIES if sev_firing[k]) or "none"
    summary = (f"{len(firing)} alert(s) firing now ({sev_hint}); {len(window)} in the last {p.days} days on {len(services)} service(s); "
               f"{len(with_inc)} became incidents, {len(without)} critical/error without one; {len(noisy)} noisy; {len(after)} after a deployment.")
    return I.Report(
        summary=summary if records else "No alerts are recorded yet.", records=records,
        scope={"days": p.days, "service": p.service or None, "environment": p.environment or None},
        options={"service": [{"value": s, "label": s} for s in sorted({a.service for a in allr if a.service})],
                 "environment": [{"value": e, "label": e} for e in sorted({a.environment for a in allr})]},
        tiles=[I.Tile(key="firing", label="Firing now", value=len(firing), hint=sev_hint, tone="bad" if sev_firing["critical"] else "warn" if firing else "good",
                      formula="alerts with status firing, whenever they started", inputs=dict(sev_firing)),
               I.Tile(key="alerts", label=f"Alerts, {p.days} days", value=len(window), formula="alerts that started in the window"),
               I.Tile(key="services", label="Services alerting", value=len(services), hint=", ".join(services[:4]),
                      formula="distinct services of the alerts in the window and those firing now"),
               I.Tile(key="with_incident", label="Became incidents", value=len(with_inc), hint=f"of {records}",
                      formula="alerts in the window or firing now that are linked to an incident"),
               I.Tile(key="without_incident", label="Critical/error without incident", value=len(without), tone="warn" if without else "good",
                      formula="critical and error alerts in the window or firing now with no incident: candidates for incident identification"),
               I.Tile(key="noisy", label="Noisy alerts", value=len(noisy), tone="warn" if noisy else "",
                      formula=f"alerts (tool, title, service, environment) that fired at least {noisy_n} times in the window (observability.noisy_count)"),
               I.Tile(key="mean_minutes", label="Mean time firing", value=mean_minutes, format="minutes", hint=f"{len(durations)} resolved",
                      formula="mean of (ended − started) of the alerts in the window that have resolved")],
        sections=[I.Section(key="firing", title="Firing now",
                            columns=[C(key="title", label="Alert"), C(key="severity", label="Severity", format="status"), C(key="service", label="Service"),
                                     C(key="environment", label="Environment"), C(key="source", label="Tool"), C(key="started_at", label="Since", format="datetime"),
                                     C(key="for_hours", label="Firing for", format="hours"), C(key="incident", label="Incident"), C(key="url", label="Link", format="link")],
                            rows=firing_rows, empty="Nothing is firing.", ask=r"firing|alerting|right now|\bnow\b|open"),
                  I.Section(key="by_service", title="Alerts by service",
                            columns=[C(key="service", label="Service"), C(key="alerts", label="In the window", format="num"), C(key="firing", label="Firing", format="num"),
                                     C(key="serious", label="Critical/error", format="num"), C(key="incidents", label="With incident", format="num"),
                                     C(key="noisy", label="Noisy alerts", format="num"), C(key="last", label="Last started", format="datetime")],
                            rows=by_svc, empty="No alerts in the window.", ask=r"service|per service|by service|which services"),
                  I.Section(key="after_deployment", title="Alerts after a deployment",
                            description=f"Production alerts that started within {hours} h after a deployment of the same service (observability.after_deploy_hours).",
                            columns=[C(key="title", label="Alert"), C(key="service", label="Service"), C(key="severity", label="Severity", format="status"),
                                     C(key="version", label="Deployed version"), C(key="deployed_at", label="Deployed", format="datetime"),
                                     C(key="started_at", label="Alert started", format="datetime"), C(key="minutes_after", label="After", format="minutes"),
                                     C(key="status", label="Status", format="status")],
                            rows=after_rows, empty="No alert started soon after a production deployment of its service.", ask=r"deploy|release|after"),
                  I.Section(key="without_incident", title="Critical and error alerts without an incident",
                            description="Candidates for incident identification.",
                            columns=[C(key="title", label="Alert"), C(key="severity", label="Severity", format="status"), C(key="status", label="Status", format="status"),
                                     C(key="service", label="Service"), C(key="environment", label="Environment"), C(key="source", label="Tool"),
                                     C(key="started_at", label="Started", format="datetime"), C(key="url", label="Link", format="link")],
                            rows=without_rows, empty="Every critical and error alert belongs to an incident.", ask=r"incident"),
                  I.Section(key="noisy", title="Noisy alerts",
                            columns=[C(key="title", label="Alert"), C(key="service", label="Service"), C(key="environment", label="Environment"),
                                     C(key="source", label="Tool"), C(key="times", label="Fired", format="num"), C(key="mean_minutes", label="Mean time firing", format="minutes"),
                                     C(key="firing", label="Firing now"), C(key="last", label="Last", format="datetime")],
                            rows=noisy_rows, empty=f"No alert fired {noisy_n} times or more.", ask=r"nois|flap|tune|too many"),
                  I.Section(key="sources", title="Sources",
                            columns=[C(key="source", label="Tool"), C(key="alerts", label="In the window", format="num"), C(key="firing", label="Firing", format="num"),
                                     C(key="via", label="Came by", format="list"), C(key="last_seen", label="Last seen", format="datetime")],
                            rows=src_rows, empty="No tool has sent alerts.", ask=r"source|datadog|prometheus|grafana|alertmanager|tool|webhook|where")],
        findings=findings, notes=notes, proposals=proposals)


def _group_by_dep(after: list[tuple[DiAlert, DiDeployment]]) -> dict[str, list]:
    out: dict[str, list] = defaultdict(list)
    for a, d in after:
        out[d.id].append((a, d))
    return out


I.register(I.Insight(
    key="observability", title="Monitoring and alerts", module="observability", tab="operations", group="monitor", order=15,
    description="Alerts of Datadog, Prometheus and Grafana: what is firing, which services alert, which alerts became incidents, alerts right "
                "after a deployment, and noisy alerts.",
    Params=Params, compute=compute,
    how=["Reads the alerts recorded from the Datadog, Prometheus (Alertmanager) and Grafana connectors and from the alert webhook: one "
         "record per firing, never twice; resolved when the tool says so or when its connector no longer reports it.",
         "Counts what fires now by severity, the alerts of the window, the services alerting, and which alerts are linked to an incident.",
         "Flags critical and error alerts without an incident as candidates for incident identification.",
         "Marks a production deployment of the same service up to observability.after_deploy_hours before an alert as a suspect.",
         "Finds noisy alerts: the same alert firing observability.noisy_count times or more in the window; and the mean time an alert fires."],
    runs=["By hand on Production and incidents → Monitoring and alerts.", "From the assistant: \"what is firing?\", \"show noisy alerts\".",
          "After a connector pull or a webhook call, in workflows and through MCP (delivery_observability)."],
    proposes="Advice: open an incident for critical alerts without one; look at a deployment that alerts followed; tune noisy alerts. "
             "Nothing is changed in the monitoring tools.",
    phrases=(r"\balerts?( firing)?\b", r"\bdatadog\b", r"\bprometheus\b", r"\bgrafana\b", r"\balertmanager\b", r"\bmonitors?\b",
             r"\bnoisy alerts?\b", r"\bwhat is (firing|alerting)\b", r"\b(which|what) alerts?\b.*\b(became|become|turned into|without)\b.*\bincidents?\b"),
    examples=("What is firing right now?", "Which alerts became incidents?", "Show noisy alerts", "Which alerts started after the last deployment?",
              "What does Datadog report?", "Which services are alerting?"),
    suggestions=("What is firing right now?", "Show noisy alerts"), weight=1.3))


# ------------------------------------------------------------------ demonstration data

def demo(db: Session, tenant_id: str, project_id: str, actor: str = "demo") -> dict:
    """Adds the demonstration alerts and metrics of app/tools/prod_observability.py: from Prometheus a critical "High error rate" on
    payments in production 40 minutes after its latest production deployment (one is added at the mock time when there is none), a
    latency warning on api and a resolved alert on web; from Grafana a noisy "Queue consumer lag" on notifications (7 firings); from Datadog
    three monitors; and error_rate and p95_ms of the four services (source demo). Does nothing when the project has alerts of Datadog,
    Prometheus or Grafana already. Flushes; the caller commits."""
    from app.tools import prod_observability as po
    if db.scalar(select(DiAlert.id).where(DiAlert.project_id == project_id, DiAlert.source.in_(("datadog", "prometheus", "grafana"))).limit(1)):
        return {"added": 0, "note": "The monitoring demonstration is there already."}
    places = Places(db, tenant_id, project_id)
    dep = db.scalars(select(DiDeployment).where(DiDeployment.project_id == project_id, DiDeployment.environment == places.prod,
                                                DiDeployment.service == "payments", DiDeployment.status == "succeeded")
                     .order_by(DiDeployment.deployed_at.desc()).limit(1)).first()
    deployed = oc.aware(dep.deployed_at) if dep is not None else None
    if deployed is None or deployed < I.now() - timedelta(days=6):
        deployed = po.MOCK_NOW - po.PAYMENTS_DEPLOYED_AGO
        db.add(DiDeployment(tenant_id=tenant_id, project_id=project_id, environment=places.prod, service="payments", version="3.9.2", status="succeeded",
                            build_ref=f"demo:{places.prod}:payments:3.9.2:observability", source="demo", deployed_at=deployed, created_by=actor))
    n = 0
    for source, data in (("prometheus", po.mock_prometheus({}, deployed)), ("grafana", po.mock_grafana({})), ("datadog", po.mock_datadog({}, deployed))):
        got = record_alerts(db, tenant_id, project_id, actor, source, data["alerts"], "demo", places, False, True)
        n += got["new"]
    ms = record_measures(db, tenant_id, project_id, "demo", po._mock_measures({"metrics": [{"metric": "error_rate", "query": ""}, {"metric": "p95_ms", "query": ""}]},
                                                                             deployed), places)
    db.flush()
    return {"added": n, "alerts": n, "measures": ms["added"]}
