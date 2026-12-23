"""Incident intelligence (Production and incidents → Incidents): incidents identified from alerts, pulled from PagerDuty, and correlated with the
release, deployment, version, artifact, build, commits, pull requests, microservice and stories behind them; MTTA and MTTR; ServiceNow change
requests. The step between monitoring (prod_observability.py) and root cause (operations.root_cause, prod_defects.py):

    production deployment → monitoring → alert → INCIDENT IDENTIFICATION → CORRELATION → root cause → defect proposal → approval → Jira / ServiceNow

No model is used. Every link carries the rule that made it and a confidence (high, medium or low). The connectors only read: nothing is
acknowledged, resolved, escalated or created in PagerDuty or ServiceNow. Identification and correlation write only the platform's own records.

Connectors (Import → Connectors)
* "pagerduty" (tool pagerduty.incidents, app/tools/prod_incidents.py). Settings, all optional: services (PagerDuty service ids, comma separated),
  environment (default: the project's production environment), service_map ("PagerDuty name=our service, …"), days (default 30).
  Each PagerDuty incident becomes the incident PD-<number> (source pagerduty), once; later pulls update it. Severity: priority P1 → sev1,
  P2 → sev2, P3 → sev3, P4/P5 → sev4; without a priority, urgency high → sev2, low → sev3. Status: triggered → open, acknowledged →
  investigating, resolved → resolved. acknowledged_at is the first acknowledgement; external.pagerduty holds {id, url}.
* "servicenow_changes" (tool servicenow.records, table change_request). Settings: query (optional encoded query), environment, service_map.
  Each change request becomes a di_change_requests row (number, short description, configuration item → service, state, risk, close code →
  outcome, planned start/end, actual start/end = work_start/work_end, version and story keys found in the text), once; later pulls update it.

Incident identification: identify(db, tenant_id, project_id, actor)
    alerts considered = severity critical or error, status firing, environment of kind production, not part of an incident yet
    an alert joins the open incident (open or investigating) of the same service in production whose start is within
        incidents.group_minutes (default 30) of the alert's start (the nearest one), whatever its source
    otherwise it starts a new incident INC-A-<n>: source "alerts", status open, service and start of the alert,
        kind performance when the metric or title is about latency, duration, throughput, CPU or memory, else error,
        severity from the worst alert: critical → sev2, error → sev3
    Runs after every pull of an alert connector (Datadog, Prometheus, Grafana), and by hand: POST …/delivery/incidents/identify. Audited.

Correlation: correlate(db, project_id, incident) → saved in di_incidents.correlation. Links, each with its rule and confidence:
    service       the incident's service
    deployment    the latest deployment of that service to the incident's environment before it started that was running then (succeeded,
                  or rolled back only after the start): exact service name → high; a similar name (payment-service ~ payments) → medium;
                  a deployment of the whole application → medium; any deployment when the incident names no service → low
    version       what Kubernetes or Argo CD reported running (di_service_versions) when it was observed before the start and no deployment
                  came after the observation → high; else the version of that deployment; else a version observed after the start → low
    previous      the last successful deployment of the same service and environment before it (a different version when there is one)
    artifact      di_build_artifacts named by the deployment (its artifact, build, commit or version, as Build intelligence matches them)
    build         the artifact's build, else the build of the deployment's build reference or commit
    commits       head = the deployment's commit (else the artifact's or build's); base = the previous deployment's commit. When both are
                  recorded as commits of one repository: the commits after base up to head by commit time (medium); else head alone (high)
    pull requests merged after the previous deployment (30 days before when there is none) and up to this one that touch the service:
                  named in their services → high; by a similar name or the module of a story they name → medium; naming no service
                  when the deployment is of the whole application → low
    stories       work items named by those commits and pull requests (their confidence), and by the incident itself (high); with
                  their epic or feature (parent chain)
    release       the incident's release (high), else the deployment's release (high), else the release most of the stories are planned for
                  (medium)
    change requests ServiceNow change requests implemented (actual end, else actual start, else planned start) within
                  incidents.change_hours (default 24) before the start, in a production environment: same version or a story in common → high;
                  same service → medium; naming no service → low
    earlier incidents of the same service in the 90 days before, with their confirmed cause
    root cause    the candidates of Root cause intelligence (operations.root_cause, run for this incident): the same ranking, never a second
                  one; "agrees" says whether its top candidate is this deployment, one of these changes or one of these stories.

The insight incident_intelligence (tab operations, area incident):
    MTTA = median (acknowledged − started) in minutes; MTTR = median (resolved − started) in hours, over incidents of the window
    linked to a story = incidents whose correlation has at least one story ÷ incidents of the window
    change failure (ServiceNow) = change requests implemented in the window that were followed within incidents.change_hours by an incident of
    the same service (or any, when the change names no service), or closed unsuccessful ÷ change requests implemented in the window
"""
from __future__ import annotations

import hashlib
import logging
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import event, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.delivery import config, connectors
from app.delivery import insights as I
from app.delivery.agents.base import Evidence, Proposal
from app.delivery.api import project
from app.delivery.api_more import _gate, _see
from app.delivery.intel import operations_common as oc
from app.delivery.intel.devops_builds import deploy_matches, find_build, sha_match, short_name, split_ref
from app.delivery.intel.operations import CauseParams, _norm, _touches, root_cause
from app.delivery.intel.operations_api import _display
from app.delivery.models import (DiAlert, DiBuild, DiBuildArtifact, DiChangeRequest, DiCodeChange, DiDeployment, DiIncident, DiPeriod,
                                 DiServiceVersion, DiWorkItem, utcnow)
from app.pipeline.engine import audit

log = logging.getLogger("docgen.delivery.intel.prod_incidents")

MODULE = "incidents"
C = I.Col
_L = ("platform", "tenant", "business_unit", "project")
GROUP = "Incident intelligence"

config.register(config.Key("incidents.group_minutes", "Alerts of one service this close together are one incident", "int", 30, _L, GROUP,
                           minimum=1, maximum=1440,
                           help="Minutes. A firing critical or error alert in production joins the open incident of the same service that started "
                                "within this many minutes of it; otherwise it starts a new incident (INC-A-<n>)."))
config.register(config.Key("incidents.change_hours", "Change requests this many hours before an incident are linked to it", "int", 24, _L, GROUP,
                           minimum=1, maximum=336,
                           help="A ServiceNow change request implemented in a production environment up to this many hours before an incident "
                                "started is linked to it; one followed by an incident within this time counts as a failed change."))
config.register(config.Key("incidents.ack_minutes", "Acknowledge an incident within this many minutes", "int", 30, _L, GROUP, minimum=1, maximum=1440,
                           help="An open incident not acknowledged after this long is a finding; MTTA above it is shown as a warning."))

BAD_ALERTS = ("critical", "error")
ALERT_SEVERITY = {"critical": "sev2", "error": "sev3"}
SEV_RANK = {"sev1": 1, "sev2": 2, "sev3": 3, "sev4": 4}
PERFORMANCE = re.compile(r"latenc|p9[059]|duration|response.?time|slow|throughput|saturat|\bcpu\b|memory|apdex", re.I)
ALERT_KINDS = ("datadog", "prometheus", "grafana")
INCIDENT_KINDS = ("sentry", "servicenow_incidents")
RANK = {"high": 3, "medium": 2, "low": 1}


# ============================================================================ small helpers

def _is_prod(env: str, prod: set[str]) -> bool:
    return env in prod or oc.guess_kind(env or "") == "production"


def _prod_names(db: Session, tenant_id: str, project_id: str) -> set[str]:
    return oc.production_names(oc.environments(db, tenant_id, project_id))


def _prod_env(db: Session, tenant_id: str, project_id: str, wanted: str = "") -> str:
    """The environment name to record: the one asked for when the project knows it, else the project's production environment."""
    envs = oc.environments(db, tenant_id, project_id)
    names = {e.name for e in envs} | set(oc.names(db, tenant_id, project_id))
    if wanted and wanted in names:
        return wanted
    prod = sorted(e.name for e in envs if e.kind == "production")
    return prod[0] if prod else (wanted or "production")


def svc_match(a: str | None, b: str | None) -> str:
    """How two service names agree: "exact" (same name, case ignored), "similar" (Root cause intelligence's rule: the same after dropping
    -service, -svc, -api, -app, or one inside the other) or ""."""
    a, b = (a or "").strip(), (b or "").strip()
    if not a or not b:
        return ""
    if a.lower() == b.lower():
        return "exact"
    return "similar" if _touches(a, [b]) else ""


def _mapping(text: str) -> dict[str, str]:
    """"Payments API=payments, Web=web" → {"payments api": "payments", "web": "web"}."""
    out = {}
    for part in (text or "").split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip() and v.strip():
                out[k.strip().lower()] = v.strip()
    return out


def _ago(minutes: float | None) -> str:
    if minutes is None:
        return ""
    if minutes < 120:
        return f"{round(minutes)} min"
    if minutes < 48 * 60:
        return f"{round(minutes / 60, 1):g} h"
    return f"{round(minutes / 1440, 1):g} days"


def _minutes(a: datetime | None, b: datetime | None) -> float | None:
    if a is None or b is None:
        return None
    return round((oc.aware(b) - oc.aware(a)).total_seconds() / 60, 1)


def _module_on(db: Session, tenant_id: str, project_id: str) -> bool:
    try:
        return bool(config.value(db, tenant_id, project_id, f"module.{MODULE}.enabled"))
    except Exception:       # noqa: BLE001  a setting that cannot be read: do nothing automatically
        return False


def _find_incident(db: Session, project_id: str, ref: str) -> DiIncident:
    """An incident by id or by key (INC-A-3, PD-101)."""
    i = db.get(DiIncident, ref)
    if i is None or i.project_id != project_id:
        i = db.scalar(select(DiIncident).where(DiIncident.project_id == project_id, DiIncident.key == ref.strip()))
    if i is None:
        raise HTTPException(404, "Incident not found.")
    return i


# ============================================================================ connectors: PagerDuty and ServiceNow change requests

PD_STATUS = {"triggered": "open", "acknowledged": "investigating", "resolved": "resolved"}


def pd_severity(priority: str, urgency: str) -> str:
    m = re.match(r"^\s*p(\d)", (priority or "").lower())
    if m:
        return f"sev{min(max(int(m.group(1)), 1), 4)}"
    return "sev2" if (urgency or "").lower() == "high" else "sev3"


def pagerduty_rows(data: dict, env: str, mapping: dict[str, str]) -> list[dict]:
    """PagerDuty incidents (the tool's shape) → the fields of di_incidents."""
    out = []
    for x in data.get("incidents") or []:
        if not isinstance(x, dict) or not x.get("number"):
            continue
        status = PD_STATUS.get(str(x.get("status") or ""), "open")
        started = oc.parse_time(x.get("created_at")) or utcnow()
        ack = oc.parse_time(x.get("acknowledged_at"))
        resolved = oc.parse_time(x.get("resolved_at")) if status == "resolved" else None
        if status == "resolved" and resolved is None:
            resolved = started
        svc = str(x.get("service") or "")
        out.append({"key": f"PD-{x['number']}", "title": (str(x.get("title") or "") or f"PagerDuty incident {x['number']}")[:500], "kind": "incident",
                    "severity": pd_severity(str(x.get("priority") or ""), str(x.get("urgency") or "")), "status": status, "environment": env,
                    "service": mapping.get(svc.lower(), svc)[:200], "started_at": started,
                    "acknowledged_at": ack if ack is None or ack >= started else started, "resolved_at": resolved,
                    "url": str(x.get("html_url") or "")[:500],
                    "external": {"pagerduty": {"id": str(x.get("id") or ""), "url": str(x.get("html_url") or "")[:500]}}})
    return out


def _same(a, b) -> bool:
    if isinstance(a, datetime) or isinstance(b, datetime):
        return oc.aware(a) == oc.aware(b)
    return a == b


def upsert_incidents(db: Session, tenant_id: str, project_id: str, actor: str, source: str, rows: list[dict]) -> tuple[dict, list[DiIncident]]:
    """Adds or updates incidents by key (never twice). external is merged, so ids added by others (Jira, ServiceNow) stay; the cause, the
    bug and the correlation are never touched here. Returns the counts and the incidents that are new or changed."""
    keys = [r["key"] for r in rows]
    have = {i.key: i for i in db.scalars(select(DiIncident).where(DiIncident.project_id == project_id, DiIncident.key.in_(keys)))} if keys else {}
    added = updated = 0
    touched: list[DiIncident] = []
    for r in rows:
        r = dict(r)
        ext = r.pop("external", None) or {}
        i = have.get(r["key"])
        if i is None:
            i = DiIncident(tenant_id=tenant_id, project_id=project_id, created_by=actor, source=source, external=ext, **r)
            db.add(i)
            have[r["key"]] = i
            added += 1
            touched.append(i)
            continue
        changed = False
        for k, v in r.items():
            if not _same(getattr(i, k), v):
                setattr(i, k, v)
                changed = True
        merged = {**(i.external or {}), **ext}
        if merged != (i.external or {}):
            i.external = merged
            changed = True
        if changed:
            updated += 1
            touched.append(i)
    db.flush()
    return {"added": added, "updated": updated, "unchanged": len(rows) - added - updated}, touched


def _pd_args(cfg: dict) -> dict:
    try:
        days = max(1, min(int(cfg.get("days") or 30), 180))
    except ValueError:
        days = 30
    out: dict = {"since": (utcnow() - timedelta(days=days)).isoformat(timespec="seconds")}
    ids = [s.strip() for s in (cfg.get("services") or "").split(",") if s.strip()]
    if ids:
        out["service_ids"] = ids[:20]
    return out


def apply_pagerduty(db: Session, tenant_id: str, project_id: str, actor: str, source, data: dict, mock: bool) -> dict:
    cfg = (source.defaults or {}).get("connector") or {} if source is not None else {}
    env = _prod_env(db, tenant_id, project_id, cfg.get("environment", ""))
    rows = pagerduty_rows(data, env, _mapping(cfg.get("service_map", "")))
    got, touched = upsert_incidents(db, tenant_id, project_id, actor, "pagerduty", rows)
    done = 0
    for i in touched[:50]:
        try:
            correlate(db, project_id, i)
            done += 1
        except Exception:       # noqa: BLE001  correlation must not lose the pull
            log.exception("correlation of %s failed", i.key)
    return {"incidents": got, "correlated": done,
            "summary": f"PagerDuty: {len(rows)} incident(s); {got['added']} new, {got['updated']} updated; {done} correlated."}


CHANGE_OUTCOME = {"successful": "successful", "successful with issues": "successful_with_issues", "unsuccessful": "unsuccessful"}
VERSION = re.compile(r"\bv?(\d+\.\d+(?:\.\d+)?)\b")


def _word(v) -> str:
    """'3 - Moderate' → 'moderate'; 'Closed' → 'closed'."""
    return re.sub(r"^\s*-?\d+\s*-\s*", "", _display(v)).strip().lower()


def change_rows(data: dict, env: str, mapping: dict[str, str]) -> list[dict]:
    """ServiceNow change_request records (display values) → the fields of di_change_requests."""
    out = []
    for x in data.get("records") or data.get("result") or []:
        if not isinstance(x, dict):
            continue
        number = _display(x.get("number")).strip()
        if not number:
            continue
        title = _display(x.get("short_description")) or number
        svc = (_display(x.get("cmdb_ci")) or _display(x.get("business_service"))).strip()
        v = VERSION.search(title)
        state = _word(x.get("state")).replace("canceled", "cancelled")
        out.append({"number": number[:60], "title": title[:500], "service": mapping.get(svc.lower(), svc)[:200], "environment": env,
                    "state": state[:30], "risk": _word(x.get("risk"))[:20], "outcome": CHANGE_OUTCOME.get(_word(x.get("close_code")), "")[:30],
                    "version": (v.group(1) if v else "")[:80], "item_keys": I.item_keys(title, _display(x.get("description"))),
                    "planned_start": oc.parse_time(_display(x.get("start_date"))), "planned_end": oc.parse_time(_display(x.get("end_date"))),
                    "actual_start": oc.parse_time(_display(x.get("work_start"))), "actual_end": oc.parse_time(_display(x.get("work_end"))),
                    "url": _display(x.get("url"))[:500] if str(_display(x.get("url"))).startswith("http") else ""})
    return out


def upsert_changes(db: Session, tenant_id: str, project_id: str, rows: list[dict], source: str = "servicenow") -> dict:
    nums = [r["number"] for r in rows]
    have = {c.number: c for c in db.scalars(select(DiChangeRequest).where(DiChangeRequest.project_id == project_id, DiChangeRequest.source == source,
                                                                         DiChangeRequest.number.in_(nums)))} if nums else {}
    added = updated = 0
    for r in rows:
        c = have.get(r["number"])
        if c is None:
            c = DiChangeRequest(tenant_id=tenant_id, project_id=project_id, source=source, **r)
            db.add(c)
            have[r["number"]] = c
            added += 1
            continue
        changed = False
        for k, v in r.items():
            if not _same(getattr(c, k), v):
                setattr(c, k, v)
                changed = True
        updated += changed
    db.flush()
    return {"added": added, "updated": updated, "unchanged": len(rows) - added - updated}


def apply_changes(db: Session, tenant_id: str, project_id: str, actor: str, source, data: dict, mock: bool) -> dict:
    cfg = (source.defaults or {}).get("connector") or {} if source is not None else {}
    rows = change_rows(data, _prod_env(db, tenant_id, project_id, cfg.get("environment", "")), _mapping(cfg.get("service_map", "")))
    got = upsert_changes(db, tenant_id, project_id, rows)
    return {"change_requests": got, "summary": f"ServiceNow: {len(rows)} change request(s); {got['added']} new, {got['updated']} updated."}


connectors.register_kind(connectors.Kind(
    kind="pagerduty", title="PagerDuty (incidents)", tool="pagerduty.incidents", needs=(), brings="incidents", args=_pd_args,
    count=lambda d: len(d.get("incidents") or []), apply=apply_pagerduty, integration="pagerduty",
    hint="Incidents of the last days become PD-<number> incidents with acknowledge and resolve times (MTTA, MTTR), updated on every pull "
         "and correlated with the deployment, commits, pull requests and stories behind them. Read only.",
    fields={"services": "Optional PagerDuty service ids, comma separated, for example PPAY001, PAPI001",
            "environment": "Environment of the incidents (default: production)",
            "service_map": "Optional: PagerDuty service name=our service, for example Payments API=payments",
            "days": "Days back to read (default 30, at most 180)"}))
connectors.register_kind(connectors.Kind(
    kind="servicenow_changes", title="ServiceNow change requests", tool="servicenow.records", needs=(), brings="change requests",
    args=lambda cfg: {"table": "change_request", "query": cfg.get("query") or "", "limit": 200},
    count=lambda d: len(d.get("records") or d.get("result") or []), apply=apply_changes, integration="servicenow",
    hint="Change requests (number, configuration item, state, risk, close code, planned and actual times) are recorded, updated on every pull, "
         "and linked to incidents that follow them. Read only.",
    fields={"query": "Optional encoded query, for example cmdb_ci.nameLIKEpayments^active=true",
            "environment": "Environment of the changes (default: production)",
            "service_map": "Optional: configuration item=our service, for example Payments Service=payments"}))


# ============================================================================ incident identification

def _alert_kind(a: DiAlert) -> str:
    return "performance" if PERFORMANCE.search(f"{a.metric} {a.title}") else "error"


def _next_alert_key(db: Session, project_id: str) -> int:
    keys = db.scalars(select(DiIncident.key).where(DiIncident.project_id == project_id, DiIncident.key.like("INC-A-%")))
    return max((int(k[6:]) for k in keys if k[6:].isdigit()), default=0) + 1


def identify(db: Session, tenant_id: str, project_id: str, actor: str) -> dict:
    """Groups firing critical/error production alerts that belong to no incident into incidents (the rules are in the module's text).
    Writes only the platform's records; audited. Returns {created: [keys], linked: n, alerts: n, correlated: n}. Flushes; the caller commits."""
    window = timedelta(minutes=int(config.value(db, tenant_id, project_id, "incidents.group_minutes") or 30))
    prod = _prod_names(db, tenant_id, project_id)
    alerts = [a for a in db.scalars(select(DiAlert).where(DiAlert.project_id == project_id, DiAlert.status == "firing", DiAlert.incident_id.is_(None),
                                                          DiAlert.severity.in_(BAD_ALERTS)).order_by(DiAlert.started_at, DiAlert.id))
              if _is_prod(a.environment, prod)]
    if not alerts:
        return {"created": [], "linked": 0, "alerts": 0, "correlated": 0}
    open_inc = [i for i in db.scalars(select(DiIncident).where(DiIncident.project_id == project_id, DiIncident.status.in_(oc.OPEN_INCIDENT)))
                if _is_prod(i.environment, prod)]
    created: list[DiIncident] = []
    linked = 0
    n = _next_alert_key(db, project_id)
    counts: Counter = Counter()
    for a in alerts:
        t = oc.aware(a.started_at)
        near = [i for i in open_inc if _norm(i.service) == _norm(a.service) and abs(oc.aware(i.started_at) - t) <= window]
        target = min(near, key=lambda i: abs(oc.aware(i.started_at) - t)) if near else None
        if target is None:
            env = a.environment if a.environment in prod else sorted(prod)[0]
            target = DiIncident(tenant_id=tenant_id, project_id=project_id, key=f"INC-A-{n}", kind=_alert_kind(a),
                                title=f"{a.service + ': ' if a.service else ''}{a.title}"[:500], severity=ALERT_SEVERITY[a.severity], status="open",
                                environment=env, service=a.service or "", started_at=t, occurrences=0, source="alerts", created_by=actor, url=a.url or "",
                                description=f"Identified from {a.source} alerts by rule: firing critical or error alerts of one service in production "
                                            f"within {int(window.total_seconds() // 60)} minutes are one incident.")
            db.add(target)
            db.flush()
            n += 1
            created.append(target)
            open_inc.append(target)
        else:
            linked += 1
        a.incident_id = target.id
        counts[target.id] += 1
        if target.source == "alerts":
            target.occurrences = (target.occurrences or 0) + 1
            worse = ALERT_SEVERITY[a.severity]
            if SEV_RANK[worse] < SEV_RANK.get(target.severity, 4):
                target.severity = worse
    db.flush()
    done = 0
    for i in created + [i for i in open_inc if i.id in counts and i not in created and not i.correlation]:
        try:
            correlate(db, project_id, i)
            done += 1
        except Exception:       # noqa: BLE001
            log.exception("correlation of %s failed", i.key)
    audit(db, "di.incident.identified", tenant_id=tenant_id, workspace_id=project_id, actor=actor, created=[i.key for i in created],
          linked=linked, alerts=len(alerts), window_minutes=int(window.total_seconds() // 60))
    return {"created": [i.key for i in created], "linked": linked, "alerts": len(alerts), "correlated": done}


def _after_pull(db: Session, tenant_id: str, project_id: str, actor: str, s, data: dict, mock: bool) -> None:
    """connectors.AFTER_PULL runs before the connector records what it pulled, so the work is put off to just before the pull is committed:
    after an alert connector, identify incidents from the new alerts; after an incident connector (Sentry, ServiceNow incidents),
    correlate the open incidents that have no correlation yet (at most 20)."""
    kind = getattr(s, "kind", "")
    ext = connectors.EXTRA.get(kind)
    alerts = kind in ALERT_KINDS or (ext is not None and ext.brings == "alerts")
    if not (alerts or kind in INCIDENT_KINDS) or not _module_on(db, tenant_id, project_id):
        return

    def run(session: Session) -> None:
        try:
            if alerts:
                identify(session, tenant_id, project_id, actor)
            else:
                rows = session.scalars(select(DiIncident).where(DiIncident.project_id == project_id, DiIncident.status.in_(oc.OPEN_INCIDENT),
                                                                DiIncident.correlation.is_(None)).limit(20))
                for i in list(rows):
                    correlate(session, project_id, i)
        except Exception:       # noqa: BLE001  never lose the pull because of this
            log.exception("incident identification after a pull failed")

    event.listen(db, "before_commit", run, once=True)


if _after_pull not in connectors.AFTER_PULL:
    connectors.AFTER_PULL.append(_after_pull)


# ============================================================================ correlation

def _ran_at(d: DiDeployment, t: datetime, rollbacks: dict[str, datetime]) -> bool:
    """Was this deployment running at t: it succeeded, or it was rolled back only after t."""
    if d.status == "succeeded":
        return True
    return d.status == "rolled_back" and (d.id not in rollbacks or rollbacks[d.id] > t)


def _dep_view(d: DiDeployment, t: datetime, rule: str, confidence: str) -> dict:
    return {"id": d.id, "service": d.service or "", "version": d.version, "environment": d.environment, "status": d.status,
            "deployed_at": oc.iso(d.deployed_at), "minutes_before": _minutes(d.deployed_at, t), "commit": d.commit_sha or "", "artifact": d.artifact or "",
            "release_id": d.release_id, "url": d.url or "", "rule": rule, "confidence": confidence}


def _epic(w: DiWorkItem, items: dict[str, DiWorkItem], db: Session) -> DiWorkItem | None:
    seen = 0
    cur = w
    while cur.parent_id and seen < 5:
        p = items.get(cur.parent_id) or db.get(DiWorkItem, cur.parent_id)
        if p is None:
            return None
        items[p.id] = p
        if p.kind in ("epic", "feature", "initiative"):
            return p
        cur, seen = p, seen + 1
    return None


def _worst(*cs: str) -> str:
    cs = tuple(c for c in cs if c)
    return min(cs, key=lambda c: RANK.get(c, 0)) if cs else ""


def _best(*cs: str) -> str:
    cs = tuple(c for c in cs if c)
    return max(cs, key=lambda c: RANK.get(c, 0)) if cs else ""


def correlate(db: Session, project_id: str, inc: DiIncident, save: bool = True) -> dict:
    """Links an incident to the release, deployment, version, artifact, build, commits, pull requests, stories, change requests and earlier
    incidents behind it, each with its rule and confidence (the rules are in the module's text), and adds the candidates of Root cause
    intelligence for the same incident. Saved in incident.correlation when save is true. Reads only the platform's records."""
    tid = inc.tenant_id
    t = oc.aware(inc.started_at)
    service = (inc.service or "").strip()
    env = inc.environment
    db.flush()
    out: dict = {"incident": inc.key, "at": utcnow().isoformat(timespec="seconds"), "started_at": oc.iso(t), "environment": env,
                 "service": {"name": service, "rule": "the incident's service" if service else "the incident names no service",
                             "confidence": "high" if service else "low"}}

    # --- deployments of the environment, what ran at the start
    deps = list(db.scalars(select(DiDeployment).where(DiDeployment.project_id == project_id, DiDeployment.environment == env)
                           .order_by(DiDeployment.deployed_at, DiDeployment.id)))
    rollbacks = {d.rollback_of: oc.aware(d.deployed_at) for d in deps if d.rollback_of}
    before = [d for d in deps if oc.aware(d.deployed_at) <= t]
    pools: list[tuple[list[DiDeployment], str, str]] = []
    if service:
        pools = [([d for d in before if svc_match(d.service, service) == "exact"], "exact", "high"),
                 ([d for d in before if svc_match(d.service, service) == "similar"], "similar", "medium"),
                 ([d for d in before if not (d.service or "").strip()], "application", "medium")]
    else:
        pools = [([d for d in before if not (d.service or "").strip()], "application", "low"), (before, "any", "low")]
    D, how, dconf = None, "", ""
    pool: list[DiDeployment] = []
    for ds, h, cf in pools:
        running = [d for d in ds if _ran_at(d, t, rollbacks)]
        if running:
            D, how, dconf, pool = running[-1], h, cf, ds
            break
    what = {"exact": f"of {service}", "similar": f"of a service with a similar name to {service}", "application": "of the whole application",
            "any": "of any service"}.get(how, "")

    # --- the version running: Kubernetes / Argo CD, else the deployment
    svs = [v for v in db.scalars(select(DiServiceVersion).where(DiServiceVersion.project_id == project_id, DiServiceVersion.environment == env))
           if service and svc_match(v.service, service)]
    svs.sort(key=lambda v: (svc_match(v.service, service) == "exact", oc.aware(v.observed_at)))
    sv = svs[-1] if svs else None
    version = None
    if sv and oc.aware(sv.observed_at) <= t and (D is None or oc.aware(D.deployed_at) <= oc.aware(sv.observed_at)):
        version = {"value": sv.version, "source": sv.source, "rule": f"reported running by {sv.source} at {oc.iso(sv.observed_at)}, before the incident "
                   "started, with no deployment after it", "confidence": "high"}
        if D is not None and D.version != sv.version:
            same = [d for d in pool if d.version == sv.version and _ran_at(d, t, rollbacks)]
            if same:
                D = same[-1]
    elif D is not None:
        version = {"value": D.version, "source": "deployment", "rule": f"the latest deployment {what} to {env} that was running when the incident started",
                   "confidence": dconf}
    elif sv is not None:
        version = {"value": sv.version, "source": sv.source, "rule": f"reported running by {sv.source} at {oc.iso(sv.observed_at)}, after the incident "
                   "started: it may have changed since", "confidence": "low"}
    if version and inc.version:
        version["named_by_incident"] = inc.version
        version["agrees_with_incident"] = inc.version == version["value"]
    out["version"] = version
    out["deployment"] = _dep_view(D, t, f"the latest deployment {what} to {env} before the incident started that was running then"
                                  + (" (succeeded, or rolled back only later)" if D.status == "rolled_back" else ""), dconf) if D else None
    P = None
    if D is not None:
        earlier = [d for d in pool if oc.aware(d.deployed_at) < oc.aware(D.deployed_at) and d.status == "succeeded" and d.id != D.id]
        P = next((d for d in reversed(earlier) if d.version != D.version), earlier[-1] if earlier else None)
    out["previous_deployment"] = _dep_view(P, t, "the last successful deployment of the same service and environment before it", dconf) if P else None

    # --- artifact and build
    art, build, arule = None, None, ""
    if D is not None:
        q = select(DiBuildArtifact).where(DiBuildArtifact.project_id == project_id).order_by(DiBuildArtifact.built_at.desc()).limit(1000)
        for a in db.scalars(q):
            b = db.get(DiBuild, a.build_id) if a.build_id else None
            m = deploy_matches(D, a, b)
            if m:
                art, build, arule = a, b, m
                break
    if art is None and sv is not None and sv.image and version and version.get("source") == sv.source:
        n, tag, dg = split_ref(sv.image)
        art = db.scalar(select(DiBuildArtifact).where(DiBuildArtifact.project_id == project_id, DiBuildArtifact.version == tag).limit(50)) if tag else None
        if art is not None and short_name(art.name) != short_name(n):
            art = None
        arule = "image" if art is not None else ""
        build = db.get(DiBuild, art.build_id) if art is not None and art.build_id else None
    rules = {"artifact": "the deployment names this image or package", "build": "the deployment's build produced it",
             "commit": "built from the deployment's commit", "version": "same service and version as the deployment",
             "image": "the image Kubernetes / Argo CD reported running"}
    out["artifact"] = {"id": art.id, "ref": f"{art.name}:{art.version}" if art.version else art.name, "digest": art.digest, "commit": art.commit_sha,
                       "rule": rules.get(arule, arule), "confidence": "medium" if arule == "version" else "high"} if art is not None else None
    brule = "the artifact's build" if build is not None else ""
    head = (D.commit_sha if D is not None and D.commit_sha else "") or (art.commit_sha if art is not None else "") or ""
    if build is None and D is not None:
        build = find_build(db, project_id, ref=D.build_ref or "", commit=head, at=oc.aware(D.deployed_at))
        brule = "the deployment's build reference or commit" if build is not None else ""
    head = head or (build.commit_sha if build is not None else "") or (sv.revision if sv is not None and version and version.get("source") == sv.source else "")
    out["build"] = {"id": build.id, "pipeline": build.pipeline, "status": build.status, "commit": build.commit_sha, "url": build.url, "rule": brule,
                    "confidence": "high"} if build is not None else None
    out["commit"] = head or None

    # --- commits and pull requests in the deployment
    commits_out: list[dict] = []
    prs_out: list[dict] = []
    base = (P.commit_sha or "") if P is not None else ""
    lo = oc.aware(P.deployed_at) if P is not None else (oc.aware(D.deployed_at) - timedelta(days=30) if D is not None else None)
    hi = oc.aware(D.deployed_at) if D is not None else None
    changes: list[DiCodeChange] = []
    if D is not None and lo is not None:
        changes = list(db.scalars(select(DiCodeChange).where(DiCodeChange.project_id == project_id, DiCodeChange.kind.in_(("commit", "pull_request")),
                                                             or_(DiCodeChange.opened_at >= lo - timedelta(days=90), DiCodeChange.merged_at >= lo))))
    commits = [c for c in changes if c.kind == "commit"]
    head_c = next((c for c in commits if sha_match(c.ref, head)), None) if head else None
    base_c = next((c for c in commits if sha_match(c.ref, base)), None) if base else None
    if head_c is not None and base_c is not None and head_c.repo == base_c.repo and oc.aware(base_c.opened_at) < oc.aware(head_c.opened_at):
        rng = sorted((c for c in commits if c.repo == head_c.repo and oc.aware(base_c.opened_at) < oc.aware(c.opened_at) <= oc.aware(head_c.opened_at)),
                     key=lambda c: oc.aware(c.opened_at))
        for c in rng[-50:]:
            commits_out.append({"id": c.id, "ref": c.ref[:12], "title": c.title, "item_keys": list(c.item_keys or []), "url": c.url,
                                "rule": f"committed after {base[:12]} (the previous deployment) up to {head[:12]} (this deployment), by commit time",
                                "confidence": "high" if c.id == head_c.id else "medium"})
    elif head_c is not None:
        commits_out.append({"id": head_c.id, "ref": head_c.ref[:12], "title": head_c.title, "item_keys": list(head_c.item_keys or []), "url": head_c.url,
                            "rule": "the commit the deployment was built from", "confidence": "high"})
    elif head:
        commits_out.append({"id": None, "ref": head[:12], "title": "", "item_keys": [], "url": "",
                            "rule": "named by the deployment, artifact or build; not recorded as a code change", "confidence": "high"})
    head_keys = set(head_c.item_keys or []) if head_c is not None else set()
    named = {k for x in changes for k in (x.item_keys or [])}
    items = {w.key: w for w in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.key.in_(named | set(inc.item_keys or []))))} \
        if named or inc.item_keys else {}
    if D is not None and lo is not None and hi is not None:
        dsvc = (D.service or "").strip()
        for ch in sorted((c for c in changes if c.kind == "pull_request" and c.merged_at and lo < oc.aware(c.merged_at) <= hi), key=lambda c: oc.aware(c.merged_at)):
            mods = [w.module for k in (ch.item_keys or []) if (w := items.get(k)) and w.module]
            target = service or dsvc
            exact = any(svc_match(s, target) == "exact" for s in ch.services or []) if target else False
            similar = target and (_touches(target, list(ch.services or []) + mods))
            same_story = bool(head_keys & set(ch.item_keys or []))
            if exact or same_story:
                conf, why = "high", ("names " + target + " among the services it touches" if exact else "names the same story as the deployed commit")
            elif similar:
                conf, why = "medium", f"touches a service or module like {target}"
            elif not ch.services and not dsvc:
                conf, why = "low", "names no service; the deployment is of the whole application"
            else:
                continue
            prs_out.append({"id": ch.id, "ref": ch.ref, "title": ch.title, "url": ch.url, "item_keys": list(ch.item_keys or []), "merged_at": oc.iso(ch.merged_at),
                            "rule": f"merged after {'the previous deployment' if P is not None else '30 days before'} and before this deployment; {why}",
                            "confidence": conf})
    out["commits"], out["pull_requests"] = commits_out, prs_out[:50]

    # --- stories, epics, release
    conf_of: dict[str, str] = {}
    via: dict[str, list[str]] = defaultdict(list)
    for x in commits_out + prs_out:
        for k in x["item_keys"]:
            conf_of[k] = _best(conf_of.get(k, ""), x["confidence"])
            via[k].append(x["ref"] if x in prs_out else x["ref"][:7])
    for k in inc.item_keys or []:
        conf_of[k] = "high"
        via[k].insert(0, "the incident")
    byid: dict[str, DiWorkItem] = {}
    stories = []
    for k, cf in conf_of.items():
        w = items.get(k)
        if w is None:
            continue
        e = _epic(w, byid, db)
        stories.append({"id": w.id, "key": w.key, "title": w.title, "kind": w.kind, "status": w.status, "module": w.module, "release_id": w.release_id,
                        "epic": f"{e.key} {e.title}" if e else None, "rule": "named by " + ", ".join(dict.fromkeys(via[k])), "confidence": cf})
    out["stories"] = stories
    rels = dict(db.execute(select(DiPeriod.id, DiPeriod.name).where(DiPeriod.project_id == project_id, DiPeriod.kind == "release")).all())
    release = None
    if inc.release_id and inc.release_id in rels:
        release = {"id": inc.release_id, "name": rels[inc.release_id], "rule": "named by the incident", "confidence": "high"}
    elif D is not None and D.release_id in rels:
        release = {"id": D.release_id, "name": rels[D.release_id], "rule": "the release of the deployment", "confidence": "high"}
    else:
        cnt = Counter(s["release_id"] for s in stories if s["release_id"] in rels)
        if cnt:
            rid, n = cnt.most_common(1)[0]
            release = {"id": rid, "name": rels[rid], "rule": f"planned release of {n} of the {len(stories)} stories it carried", "confidence": "medium"}
    out["release"] = release

    # --- change requests just before
    hours = int(config.value(db, tid, project_id, "incidents.change_hours") or 24)
    prod = _prod_names(db, tid, project_id)
    crs = []
    story_keys = {s["key"] for s in stories}
    for cr in db.scalars(select(DiChangeRequest).where(DiChangeRequest.project_id == project_id)):
        at = oc.aware(cr.actual_end or cr.actual_start or cr.planned_start)
        if at is None or not (t - timedelta(hours=hours) <= at <= t):
            continue
        if not (cr.environment == env or (_is_prod(cr.environment, prod) and _is_prod(env, prod))):
            continue
        m = svc_match(cr.service, service) if service else ""
        if cr.service and service and not m:
            continue
        if (version and cr.version and cr.version == version.get("value")) or (story_keys & set(cr.item_keys or [])):
            cf, why = "high", "same version or a story in common"
        elif m:
            cf, why = "medium", "same service"
        else:
            cf, why = "low", "names no service"
        crs.append({"id": cr.id, "number": cr.number, "title": cr.title, "service": cr.service, "state": cr.state, "outcome": cr.outcome, "risk": cr.risk,
                    "at": oc.iso(at), "minutes_before": _minutes(at, t), "url": cr.url,
                    "rule": f"implemented {_ago(_minutes(at, t))} before the incident (within {hours} h); {why}", "confidence": cf})
    out["change_requests"] = sorted(crs, key=lambda x: x["minutes_before"] or 0)

    # --- earlier incidents of the service
    earlier = []
    if service:
        for o in db.scalars(select(DiIncident).where(DiIncident.project_id == project_id, DiIncident.id != inc.id, DiIncident.started_at < t,
                                                     DiIncident.started_at >= t - timedelta(days=90)).order_by(DiIncident.started_at.desc()).limit(500)):
            if _norm(o.service) == _norm(service):
                earlier.append({"id": o.id, "key": o.key, "title": o.title, "started_at": oc.iso(o.started_at), "severity": o.severity,
                                "cause": (o.cause or {}).get("title"), "same_version": bool(version and o.version and o.version == version.get("value")),
                                "rule": "same service, in the 90 days before", "confidence": "high"})
                if len(earlier) >= 5:
                    break
    out["earlier_incidents"] = earlier

    # --- Root cause intelligence's own ranking, for the same incident
    out["root_cause"] = _root_cause(db, tid, project_id, inc, out)
    out["summary"] = summary(out)
    out["confidence"] = _worst(*(x["confidence"] for x in (out["deployment"], out["version"]) if x)) or "low"
    if save:
        inc.correlation = out
        db.flush()
    return out


def _root_cause(db: Session, tenant_id: str, project_id: str, inc: DiIncident, corr: dict) -> dict:
    try:
        rep = root_cause(I.Ctx(db, None, tenant_id, project_id, "correlation"), CauseParams(incident_key=inc.key, days=365))
    except HTTPException:
        return {"candidates": [], "agrees": None, "note": "Root cause intelligence could not read the incident."}
    rows = next((s.rows for s in rep.sections if s.key == "candidates"), [])
    cands = [{"rank": r["rank"], "kind": r["cause_kind"], "ref": r["ref"], "what": r["what"], "score": r["score"], "why": r["why"]}
             for r in rows if r["incident"].lower() == inc.key.lower()][:5]
    if not cands:
        return {"candidates": [], "agrees": None, "note": "Root cause intelligence has no candidate for this incident."}
    top = cands[0]
    mine = {"deployment": {corr["deployment"]["id"]} if corr.get("deployment") else set(),
            "code_change": {x["id"] for x in corr["commits"] + corr["pull_requests"] if x.get("id")},
            "work_item": {s["id"] for s in corr["stories"]}}
    agrees = top["ref"] in mine.get(top["kind"], set())
    note = (f"Its top candidate, {top['what']}, is part of this correlation." if agrees else
            f"Its top candidate is {top['what']} (score {top['score']}), which this correlation does not hold: the correlation shows what ran and "
            "what it carried; the ranking weighs every deployment to the environment in the window.")
    return {"candidates": cands, "agrees": agrees, "note": note}


def summary(c: dict) -> str:
    parts = []
    svc = (c.get("service") or {}).get("name") or ""
    v = (c.get("version") or {}).get("value")
    d = c.get("deployment")
    if svc or v:
        parts.append(" ".join(x for x in (svc, v) if x))
    if d:
        parts.append(f"deployed {_ago(d['minutes_before'])} before")
    prs = [p["ref"] for p in c.get("pull_requests") or []]
    if prs:
        parts.append("PR " + ", ".join(prs[:5]))
    st = [s["key"] for s in c.get("stories") or []]
    if st:
        parts.append(", ".join(st[:5]))
    if c.get("release"):
        parts.append(c["release"]["name"])
    if c.get("change_requests"):
        parts.append(c["change_requests"][0]["number"])
    return " · ".join(parts) or "Nothing recorded lines up with it."


# ============================================================================ routes

@project.post("/incidents/identify")
def identify_route(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Identifies incidents from alerts now: firing critical or error alerts in production that belong to no incident are grouped by service
    within incidents.group_minutes into new incidents (INC-A-<n>), or join the open incident of the same service that started within that
    time. Each new incident is correlated. Writes only the platform's records; audited. Returns {created, linked, alerts, correlated}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "identify incidents", MODULE)
    out = identify(db, ws.tenant_id, ws.id, actor)
    db.commit()
    return out


@project.post("/incidents/{inc_id}/correlate")
def correlate_route(ws_id: str, inc_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Correlates an incident (id or key) again with its release, deployment, version, artifact, build, commits, pull requests, stories, change
    requests and earlier incidents, and saves it. Audited. Returns the correlation."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "correlate incidents", MODULE)
    i = _find_incident(db, ws.id, inc_id)
    out = correlate(db, ws.id, i)
    audit(db, "di.incident.correlated", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, incident=i.key,
          deployment=(out.get("deployment") or {}).get("id"), stories=[s["key"] for s in out["stories"]][:20])
    db.commit()
    return out


@project.get("/incidents/{inc_id}/correlation")
def correlation_route(ws_id: str, inc_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """The saved correlation of an incident (id or key); when it has none, one worked out now and not saved ("saved": false)."""
    ws = _see(db, c, ws_id, MODULE)
    i = _find_incident(db, ws.id, inc_id)
    if i.correlation:
        return {**i.correlation, "saved": True}
    return {**correlate(db, ws.id, i, save=False), "saved": False}


@project.get("/change-requests")
def list_change_requests(ws_id: str, service: str = "", limit: int = 200, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Change requests pulled from ServiceNow, newest first. Filters: service, limit (at most 1000). Returns {change_requests: [...]}."""
    ws = _see(db, c, ws_id, MODULE)
    q = select(DiChangeRequest).where(DiChangeRequest.project_id == ws.id)
    if service:
        q = q.where(DiChangeRequest.service == service)
    rows = db.scalars(q.order_by(DiChangeRequest.updated_at.desc()).limit(max(1, min(limit, 1000))))
    return {"change_requests": [{"id": r.id, "number": r.number, "title": r.title, "service": r.service, "environment": r.environment, "state": r.state,
                                 "risk": r.risk, "outcome": r.outcome, "version": r.version, "item_keys": r.item_keys or [],
                                 "planned_start": oc.iso(r.planned_start), "planned_end": oc.iso(r.planned_end), "actual_start": oc.iso(r.actual_start),
                                 "actual_end": oc.iso(r.actual_end), "url": r.url, "source": r.source} for r in rows]}


# ============================================================================ the insight

class Params(BaseModel):
    days: int = Field(default=30, ge=1, le=365)
    service: str = Field(default="", max_length=200)
    severity: str = Field(default="", pattern="^(|sev1|sev2|sev3|sev4)$")


def _med(xs: list[float | None]) -> float | None:
    return I.median([x for x in xs if x is not None])


def compute(ctx: I.Ctx, p: Params) -> I.Report:
    db, pid, tid = ctx.db, ctx.project_id, ctx.tenant_id
    now = I.now()
    since = now - timedelta(days=p.days)
    prod = _prod_names(db, tid, pid)
    hours = int(config.value(db, tid, pid, "incidents.change_hours") or 24)
    ack_target = int(config.value(db, tid, pid, "incidents.ack_minutes") or 30)
    allinc = [i for i in db.scalars(select(DiIncident).where(DiIncident.project_id == pid, or_(DiIncident.started_at >= since,
                                                                                               DiIncident.status.in_(oc.OPEN_INCIDENT)))
                                    .order_by(DiIncident.started_at.desc()).limit(2000)) if _is_prod(i.environment, prod)]
    services = sorted({i.service for i in allinc if i.service})
    inc = [i for i in allinc if (not p.service or _norm(i.service) == _norm(p.service)) and (not p.severity or i.severity == p.severity)]
    window = [i for i in inc if oc.aware(i.started_at) >= since]
    opened = [i for i in inc if i.status in oc.OPEN_INCIDENT]
    from_alerts = [i for i in window if i.source == "alerts"]

    computed = 0
    corr: dict[str, dict] = {}
    for i in sorted(inc, key=lambda x: (x.status not in oc.OPEN_INCIDENT, -oc.aware(x.started_at).timestamp())):
        if i.correlation:
            corr[i.id] = i.correlation
        elif computed < 50:
            corr[i.id] = correlate(db, pid, i, save=False)
            computed += 1

    ack = {i.id: _minutes(i.started_at, i.acknowledged_at) for i in window if i.acknowledged_at}
    res = {i.id: I.hours_between(i.started_at, i.resolved_at) for i in window if i.resolved_at}
    mtta, mttr = _med(list(ack.values())), _med(list(res.values()))
    linked = [i for i in window if (corr.get(i.id) or {}).get("stories")]

    # change requests of the window
    crs = []
    for cr in db.scalars(select(DiChangeRequest).where(DiChangeRequest.project_id == pid)):
        at = oc.aware(cr.actual_end or cr.actual_start or cr.planned_start)
        if at is None or at < since or at > now or not _is_prod(cr.environment, prod):
            continue
        if p.service and not svc_match(cr.service, p.service):
            continue
        after = [i for i in allinc if at <= oc.aware(i.started_at) <= at + timedelta(hours=hours)
                 and (not cr.service or not i.service or svc_match(cr.service, i.service))]
        failed = bool(after) or cr.outcome == "unsuccessful"
        crs.append({"number": cr.number, "title": cr.title, "service": cr.service or None, "at": oc.iso(at), "state": cr.state or None,
                    "risk": cr.risk or None, "outcome": (cr.outcome or "").replace("_", " ") or None, "incidents": [i.key for i in after][:10],
                    "failed": "yes" if failed else "no", "url": cr.url or None})
    change_fail = I.ratio(sum(1 for c in crs if c["failed"] == "yes"), len(crs)) if crs else None

    rows_open, rows_corr, findings, proposals = [], [], [], []
    for i in sorted(opened, key=lambda x: (SEV_RANK.get(x.severity, 4), oc.aware(x.started_at))):
        c = corr.get(i.id) or {}
        d = c.get("deployment") or {}
        rows_open.append({"key": i.key, "title": i.title, "service": i.service or None, "severity": i.severity, "status": i.status, "source": i.source,
                          "started_at": oc.iso(i.started_at), "acknowledged": _ago(_minutes(i.started_at, i.acknowledged_at)) if i.acknowledged_at else "not yet",
                          "version": (c.get("version") or {}).get("value"),
                          "deployment": f"{d.get('service') or 'app'} {d.get('version') or ''}, {_ago(d.get('minutes_before'))} before".strip() if d else None,
                          "prs": [x["ref"] for x in c.get("pull_requests") or []][:8], "stories": [s["key"] for s in c.get("stories") or []][:8],
                          "release": (c.get("release") or {}).get("name"), "id": i.id})
        age = _minutes(i.started_at, now)
        if not i.acknowledged_at and age is not None and age > ack_target:
            findings.append(I.Note(statement=f"{i.key} ({i.severity}, {i.service or 'no service'}) has not been acknowledged after {_ago(age)}.",
                                   severity="problem" if i.severity in ("sev1", "sev2") else "warning", ref=f"incident:{i.id}", ref_text=i.key))
        if d and d.get("minutes_before") is not None and d["minutes_before"] <= 48 * 60:
            st = [s["key"] for s in c.get("stories") or []]
            findings.append(I.Note(statement=f"{i.key} began {_ago(d['minutes_before'])} after {d.get('service') or 'the application'} {d.get('version') or ''} "
                                             f"was deployed to {d.get('environment')}" + (f"; it carries {', '.join(st[:4])}." if st else "."),
                                   severity="warning", ref=f"deployment:{d['id']}", ref_text=i.key))
        rc = (c.get("root_cause") or {}).get("candidates") or []
        if not i.cause and rc and len(proposals) < 5:
            top = rc[0]
            ev = [Evidence(ref=f"incident:{i.id}", text=i.key)]
            if d:
                ev.append(Evidence(ref=f"deployment:{d['id']}", text=f"{d.get('service') or ''} {d.get('version') or ''}".strip()))
            ev += [Evidence(ref=f"work_item:{s['id']}", text=s["key"]) for s in (c.get("stories") or [])[:3]]
            proposals.append(Proposal(action="advice", title=f"Confirm the root cause of {i.key}", risk="low",
                                      summary=f"{i.title}. Correlation: {c.get('summary')}. Root cause intelligence ranks first: {top['what']} (score {top['score']}). "
                                              "Check it and confirm the cause on Root cause intelligence; a defect proposal can follow.",
                                      payload={"incident_id": i.id, "incident": i.key, "kind": top["kind"], "ref": top["ref"], "score": top["score"]},
                                      evidence=ev))

    for i in sorted(inc, key=lambda x: oc.aware(x.started_at), reverse=True)[:200]:
        c = corr.get(i.id)
        if not c:
            continue
        d, v, a, b = c.get("deployment") or {}, c.get("version") or {}, c.get("artifact") or {}, c.get("build") or {}
        r = c.get("release") or {}
        rules = []
        for name, x in (("release", r), ("version", v), ("deployment", d), ("artifact", a), ("build", b)):
            if x:
                rules.append(f"{name}: {x.get('rule')} ({x.get('confidence')})")
        if c.get("pull_requests"):
            rules.append(f"pull requests: {c['pull_requests'][0]['rule']} ({_best(*(x['confidence'] for x in c['pull_requests']))})")
        if c.get("change_requests"):
            rules.append(f"change: {c['change_requests'][0]['rule']}")
        rc = c.get("root_cause") or {}
        rows_corr.append({"key": i.key, "service": i.service or None, "release": r.get("name"),
                          "deployment": f"{d.get('version') or v.get('value') or ''} ({(d.get('deployed_at') or '')[:16].replace('T', ' ')})"
                                        if d else (v.get("value") or None),
                          "artifact": a.get("ref") or (b.get("pipeline") if b else None),
                          "changes": [x["ref"][:12] for x in c.get("commits") or []][:5] + [f"PR {x['ref']}" for x in c.get("pull_requests") or []][:8],
                          "stories": [s["key"] for s in c.get("stories") or []][:8],
                          "confidence": c.get("confidence"), "root_cause": None if rc.get("agrees") is None else "agrees" if rc["agrees"] else "differs",
                          "rules": "; ".join(rules) or None, "saved": "yes" if i.correlation else "no"})

    # MTTA / MTTR by severity and by service
    times = []
    for label, keyf in (("severity", lambda i: i.severity), ("service", lambda i: i.service or "(no service)")):
        groups: dict[str, list[DiIncident]] = defaultdict(list)
        for i in window:
            groups[keyf(i)].append(i)
        for g, xs in sorted(groups.items()):
            times.append({"by": label, "name": g, "incidents": len(xs), "acknowledged": sum(1 for x in xs if x.id in ack),
                          "mtta": _med([ack.get(x.id) for x in xs]), "resolved": sum(1 for x in xs if x.id in res), "mttr": _med([res.get(x.id) for x in xs])})

    per_release: dict[str, list[DiIncident]] = defaultdict(list)
    for i in window:
        r = (corr.get(i.id) or {}).get("release")
        per_release[r["name"] if r else "(no release found)"].append(i)
    rel_rows = [{"release": k, "incidents": len(xs), "bad": sum(1 for x in xs if x.severity in ("sev1", "sev2")),
                 "open": sum(1 for x in xs if x.status in oc.OPEN_INCIDENT), "services": sorted({x.service for x in xs if x.service}),
                 "keys": [x.key for x in xs][:10]} for k, xs in sorted(per_release.items(), key=lambda kv: (kv[0].startswith("("), -len(kv[1])))]

    ids = [i.id for i in inc]
    keys = {i.id: i.key for i in inc}
    alert_rows = [{"incident": keys.get(a.incident_id), "title": a.title, "source": a.source, "service": a.service or None, "severity": a.severity,
                   "metric": a.metric or None, "status": a.status, "started_at": oc.iso(a.started_at)}
                  for a in db.scalars(select(DiAlert).where(DiAlert.project_id == pid, DiAlert.incident_id.in_(ids)).order_by(DiAlert.started_at).limit(500))] \
        if ids else []
    waiting = db.scalar(select(DiAlert.id).where(DiAlert.project_id == pid, DiAlert.status == "firing", DiAlert.incident_id.is_(None),
                                                 DiAlert.severity.in_(BAD_ALERTS)).limit(1))

    notes = ["Identification: firing critical or error alerts in production of one service within incidents.group_minutes are one incident "
             "(INC-A-<n>); an alert joins an open incident of the same service that started within that time. Severity: critical → sev2, error → sev3.",
             "Correlation: the latest deployment of the incident's service to its environment that was running at the start; the version Kubernetes or "
             "Argo CD reported before the start when there is one; the commits between the previous deployment's commit and this one; pull requests "
             "merged between the two deployments that touch the service; the stories they name; the release of the incident, else of the deployment, "
             "else of most stories. Each link says its rule and confidence.",
             f"MTTA = median minutes from start to the first acknowledgement; MTTR = median hours from start to resolved; incidents of the last {p.days} days "
             "in production. PagerDuty gives the acknowledgement time; others only when it was recorded."]
    if computed:
        notes.append(f"{computed} correlation(s) were worked out now and not saved; “Correlate again” or POST …/incidents/{{id}}/correlate saves one.")
    if waiting:
        notes.append("Some firing critical or error alerts belong to no incident yet: “Identify incidents from alerts now” groups them.")
    if not any(i.source == "pagerduty" for i in allinc):
        notes.append("No PagerDuty incidents: add the connector PagerDuty (Import → Connectors) to bring acknowledge and resolve times.")
    if not crs:
        notes.append("No ServiceNow change requests in the window: add the connector ServiceNow change requests to see changes followed by incidents.")
    t_mtta = "warn" if mtta is not None and mtta > ack_target else "good" if mtta is not None else ""
    rep = I.Report(
        summary=(f"{len(window)} production incident(s) in {p.days} days, {len(opened)} open; MTTA {_ago(mtta) or '–'}, MTTR "
                 f"{'–' if mttr is None else f'{mttr:g} h'}; {len(linked)} linked to a story." if inc else f"No production incidents in the last {p.days} days."),
        records=len(inc) + len(crs), scope={"days": p.days, "service": p.service or None, "severity": p.severity or None, "change_hours": hours},
        options={"service": [{"value": s, "label": s} for s in services], "severity": [{"value": s, "label": s} for s in oc.SEVERITIES]},
        tiles=[I.Tile(key="incidents", label="Incidents", value=len(window), formula=f"production incidents that started in the last {p.days} days"),
               I.Tile(key="open", label="Open now", value=len(opened), tone="bad" if any(i.severity in ("sev1", "sev2") for i in opened) else "",
                      formula="incidents open or being investigated"),
               I.Tile(key="from_alerts", label="Identified from alerts", value=len(from_alerts), formula="incidents of the window made from alerts (source alerts)"),
               I.Tile(key="mtta", label="MTTA", value=mtta, format="minutes", tone=t_mtta, inputs={"acknowledged": len(ack), "target": ack_target},
                      formula="median minutes from the start to the first acknowledgement"),
               I.Tile(key="mttr", label="MTTR", value=mttr, format="hours", inputs={"resolved": len(res)},
                      formula="median hours from the start to resolved, of the incidents of the window that are resolved"),
               I.Tile(key="linked", label="Linked to a story", value=I.ratio(len(linked), len(window)), format="pct", inputs={"linked": len(linked)},
                      formula="incidents whose correlation reaches at least one story ÷ incidents of the window"),
               I.Tile(key="change_failure", label="Changes followed by an incident", value=change_fail, format="pct", inputs={"changes": len(crs)},
                      formula=f"ServiceNow change requests implemented in the window followed within {hours} h by an incident of the same service, or "
                              "closed unsuccessful ÷ change requests implemented in the window")],
        sections=[I.Section(key="open", title="Open incidents and what they correlate with",
                            columns=[C(key="key", label="Incident"), C(key="title", label="Title"), C(key="service", label="Service"),
                                     C(key="severity", label="Severity", format="status"), C(key="status", label="Status", format="status"),
                                     C(key="source", label="From"), C(key="started_at", label="Started", format="datetime"), C(key="acknowledged", label="Acknowledged after"),
                                     C(key="version", label="Version"), C(key="deployment", label="Deployment"), C(key="prs", label="Pull requests", format="list"),
                                     C(key="stories", label="Stories", format="list"), C(key="release", label="Release")],
                            rows=rows_open, empty="No open production incidents.", ask=r"open|now|acknowledg"),
                  I.Section(key="correlation", title="Correlation: incident → release → deployment → commits and pull requests → stories",
                            description="Each link with the rule that made it and its confidence. Root cause: whether Root cause intelligence's top candidate is in it.",
                            columns=[C(key="key", label="Incident"), C(key="service", label="Service"), C(key="release", label="Release"),
                                     C(key="deployment", label="Deployment / version"), C(key="artifact", label="Artifact / build"),
                                     C(key="changes", label="Commits and PRs", format="list"), C(key="stories", label="Stories", format="list"),
                                     C(key="confidence", label="Confidence", format="status"), C(key="root_cause", label="Root cause", format="status"),
                                     C(key="rules", label="Rules"), C(key="saved", label="Saved")],
                            rows=rows_corr, empty="No incidents to correlate.",
                            ask=r"correlat|link|release|deploy|commit|pull request|\bprs?\b|stor(y|ies)|version|artifact|build"),
                  I.Section(key="times", title="MTTA and MTTR by severity and by service",
                            columns=[C(key="by", label="By"), C(key="name", label="Severity or service"), C(key="incidents", label="Incidents", format="num"),
                                     C(key="acknowledged", label="Acknowledged", format="num"), C(key="mtta", label="MTTA", format="minutes"),
                                     C(key="resolved", label="Resolved", format="num"), C(key="mttr", label="MTTR", format="hours")],
                            rows=times, empty="No incidents in the window.", ask=r"mtta|mttr|time to (acknowledge|resolve|recover)|acknowledg"),
                  I.Section(key="releases", title="Incidents per release", description="The release found by the correlation of each incident.",
                            columns=[C(key="release", label="Release"), C(key="incidents", label="Incidents", format="num"), C(key="bad", label="sev1/sev2", format="num"),
                                     C(key="open", label="Open", format="num"), C(key="services", label="Services", format="list"), C(key="keys", label="Incidents", format="list")],
                            rows=rel_rows, empty="No incidents in the window.", ask=r"per release|which release|releases?"),
                  I.Section(key="changes", title="Incidents after change requests",
                            description=f"ServiceNow change requests implemented in the window and the incidents of the same service within {hours} h after.",
                            columns=[C(key="number", label="Change"), C(key="title", label="Title"), C(key="service", label="Service"),
                                     C(key="at", label="Implemented", format="datetime"), C(key="state", label="State", format="status"), C(key="risk", label="Risk"),
                                     C(key="outcome", label="Outcome"), C(key="incidents", label="Incidents after", format="list"),
                                     C(key="failed", label="Failed change", format="status"), C(key="url", label="Link", format="link")],
                            rows=crs, empty="No change requests in the window.", ask=r"change request|servicenow|\bchg"),
                  I.Section(key="alerts", title="Alerts grouped into each incident",
                            columns=[C(key="incident", label="Incident"), C(key="title", label="Alert"), C(key="source", label="Source"),
                                     C(key="service", label="Service"), C(key="severity", label="Severity", format="status"), C(key="metric", label="Metric"),
                                     C(key="status", label="Status", format="status"), C(key="started_at", label="Started", format="datetime")],
                            rows=alert_rows, empty="No alerts belong to these incidents.", ask=r"alerts?")],
        findings=findings, notes=notes, proposals=proposals)
    return rep


INSIGHT = I.register(I.Insight(
    key="incident_intelligence", title="Incident intelligence", module=MODULE, tab="operations", group="incident", order=25, Params=Params, compute=compute,
    description="Incidents identified from alerts and pulled from PagerDuty and ServiceNow, correlated with release, deployment, version, commit, "
                "pull request, microservice and story; MTTA, MTTR and change requests followed by incidents",
    how=["Identifies incidents from firing critical or error production alerts: one per service within incidents.group_minutes, or the alert joins "
         "an open incident of the same service (after every alert pull, or by hand).",
         "Pulls PagerDuty incidents (with acknowledge and resolve times) and ServiceNow change requests; nothing is written to either.",
         "Correlates each incident: the deployment of its service that was running at the start, the version (Kubernetes / Argo CD), artifact and "
         "build, the commits and pull requests since the previous deployment, their stories with epic and release, change requests just before, "
         "earlier incidents of the service; each link with its rule and confidence, next to Root cause intelligence's candidates.",
         "MTTA (median minutes to acknowledge) and MTTR (median hours to resolve) by severity and service; incidents per release; changes followed "
         "by an incident.",
         "Advises confirming the root cause of open incidents on Root cause intelligence."],
    runs=["By hand on Production and incidents → Incident intelligence", "From the assistant", "As an agent in an incident workflow or on a schedule",
          "Through the MCP tool delivery_incident_intelligence"],
    proposes="Advice: confirm the root cause of an open incident (pointing to Root cause intelligence's top candidate).",
    phrases=(r"\bincident intelligence\b", r"\b(correlat\w*|link\w*) (the |this |that |an |each |every |our )?(open |production )?incidents?\b",
             r"\bincidents? correlat\w*\b",
             r"\bwhich (release|deploy\w*|commit|pr|pull request|story|stories|version) (brought|is behind|led to|carried) (the |this |that )?(incident|[a-z][a-z0-9]*(-a)?-\d+\b)",
             r"\bpagerduty\b", r"\bmtta\b", r"\b(mean |median )?time to acknowledge\b", r"\bincidents? (from|identified from|grouped from|made from) alerts\b",
             r"\bincidents?\b.*\b(identified|grouped|made|created|opened) (from|out of) (the )?alerts\b",
             r"\bidentify incidents\b", r"\bchange requests?\b", r"\bincidents? after (a |the )?changes?\b"),
    examples=("Show incident intelligence", "Correlate the open incidents with releases and stories", "Which release brought the incident?",
              "What is our MTTA?", "Show the PagerDuty incidents", "Which incidents were identified from alerts?", "Which change requests were followed by an incident?"),
    suggestions=("What is our MTTA?", "Correlate the open incidents"),
    weight=1.35))


# ============================================================================ demonstration data

DEMO_CHANGE = "CHG0030001"


def _sha(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()


def demo(db: Session, tenant_id: str, project_id: str, actor: str = "demo") -> dict:
    """The PagerDuty demonstration incidents (app/tools/prod_incidents.py), and a deployment of payments 2.4.1 to production three hours ago
    (after 2.4.0 six days ago) with its build, image, commits and a pull request naming a story of the project, the ServiceNow change request
    that implemented it, and two payments alerts that fired 40 minutes after it. Then identifies incidents from the alerts (INC-A-<n>) and
    correlates them and the PagerDuty incidents. Does nothing when the change request is there already. Flushes; the caller commits."""
    from app.tools.prod_incidents import _mock_incidents
    if db.scalar(select(DiChangeRequest.id).where(DiChangeRequest.project_id == project_id, DiChangeRequest.number == DEMO_CHANGE).limit(1)):
        return {"added": False, "note": "The incident intelligence demonstration is there already."}
    prod = _prod_env(db, tenant_id, project_id)
    now = I.now().replace(second=0, microsecond=0)
    t_dep, t_prev = now - timedelta(hours=3), now - timedelta(days=6)
    story = db.scalar(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.archived.is_(False), DiWorkItem.kind == "story")
                      .order_by(DiWorkItem.created_at, DiWorkItem.key).limit(1))
    keys = [story.key] if story else []
    rel = (story.release_id if story and story.release_id else
           db.scalar(select(DiPeriod.id).where(DiPeriod.project_id == project_id, DiPeriod.kind == "release").order_by(DiPeriod.starts_on.desc()).limit(1)))
    repo = "example/payments"
    sha_prev, sha_mid, sha_new = _sha("payments:2.4.0"), _sha("payments:2.4.1-retry"), _sha("payments:2.4.1")
    k = f" ({keys[0]})" if keys else ""
    for sha, title, at in ((sha_prev, "Release payments 2.4.0", t_prev - timedelta(hours=2)),
                           (sha_mid, f"Retry payment confirmation on gateway timeout{k}", t_dep - timedelta(hours=8)),
                           (sha_new, f"Bump payments to 2.4.1{k}", t_dep - timedelta(hours=5))):
        if not db.scalar(select(DiCodeChange.id).where(DiCodeChange.project_id == project_id, DiCodeChange.kind == "commit", DiCodeChange.repo == repo,
                                                      DiCodeChange.ref == sha)):
            db.add(DiCodeChange(tenant_id=tenant_id, project_id=project_id, kind="commit", repo=repo, ref=sha, title=title, author="asha", branch="main",
                                status="pushed", item_keys=keys if sha != sha_prev else [], services=["payments"], opened_at=at, source="demo",
                                url=f"https://github.example.invalid/{repo}/commit/{sha}"))
    if not db.scalar(select(DiCodeChange.id).where(DiCodeChange.project_id == project_id, DiCodeChange.kind == "pull_request", DiCodeChange.repo == repo,
                                                  DiCodeChange.ref == "412")):
        db.add(DiCodeChange(tenant_id=tenant_id, project_id=project_id, kind="pull_request", repo=repo, ref="412",
                            title=f"Retry payment confirmation on gateway timeout{k}", author="asha", branch="feature/payments-retry", base_branch="main",
                            status="merged", item_keys=keys, services=["payments"], approvals=1, additions=140, deletions=22, files_changed=6, checks="passed",
                            opened_at=t_dep - timedelta(hours=30), merged_at=t_dep - timedelta(hours=5), source="demo",
                            url=f"https://github.example.invalid/{repo}/pull/412"))
    build = DiBuild(tenant_id=tenant_id, project_id=project_id, pipeline="payments-image", repo=repo, branch="main", commit_sha=sha_new, status="succeeded",
                    trigger="push", started_at=t_dep - timedelta(hours=4, minutes=50), finished_at=t_dep - timedelta(hours=4, minutes=38), duration_s=720,
                    url="https://ci.example.invalid/payments-image/2.4.1", source="demo", source_id="demo-incidents-payments-2.4.1")
    db.add(build)
    db.flush()
    db.add(DiBuildArtifact(tenant_id=tenant_id, project_id=project_id, build_id=build.id, kind="image", name="registry.example.org/learning/payments",
                           version="2.4.1", digest="sha256:" + _sha("payments-image-2.4.1") + _sha("x")[:24], service="payments", repo=repo, commit_sha=sha_new,
                           source="demo", source_id="demo-incidents-payments-2.4.1", built_at=t_dep - timedelta(hours=4, minutes=38)))
    for version, at, sha in (("2.4.0", t_prev, sha_prev), ("2.4.1", t_dep, sha_new)):
        db.add(DiDeployment(tenant_id=tenant_id, project_id=project_id, environment=prod, service="payments", version=version, status="succeeded",
                            deployed_at=at, commit_sha=sha, artifact=f"registry.example.org/learning/payments:{version}", release_id=rel if version == "2.4.1" else None,
                            build_ref=f"demo-incidents:payments:{version}", source="demo", created_by="ci-bot", duration_s=300))
    db.add(DiChangeRequest(tenant_id=tenant_id, project_id=project_id, source="servicenow", number=DEMO_CHANGE, title="Deploy payments 2.4.1 to production",
                           service="payments", environment=prod, state="closed", risk="moderate", outcome="successful", version="2.4.1", item_keys=keys,
                           planned_start=t_dep - timedelta(minutes=30), planned_end=t_dep + timedelta(minutes=30), actual_start=t_dep - timedelta(minutes=10),
                           actual_end=t_dep + timedelta(minutes=5), url="https://servicenow.example.invalid/change_request/CHG0030001"))
    for ext, title, sev, metric, after in (("demo-incidents-payments-5xx", "HTTP 5xx rate above 5% on /confirm", "critical", "http.5xx_rate", 40),
                                           ("demo-incidents-payments-p95", "p95 latency above 1.5 s on /confirm", "error", "p95_ms", 46)):
        if not db.scalar(select(DiAlert.id).where(DiAlert.project_id == project_id, DiAlert.source == "demo", DiAlert.external_id == ext)):
            db.add(DiAlert(tenant_id=tenant_id, project_id=project_id, source="demo", external_id=ext, title=title, service="payments", environment=prod,
                           severity=sev, status="firing", metric=metric, started_at=t_dep + timedelta(minutes=after)))
    db.flush()
    got, _ = upsert_incidents(db, tenant_id, project_id, actor, "pagerduty", pagerduty_rows(_mock_incidents({}), prod, {}))
    found = identify(db, tenant_id, project_id, actor)
    pd = list(db.scalars(select(DiIncident).where(DiIncident.project_id == project_id, DiIncident.source == "pagerduty")))
    for i in pd:
        correlate(db, project_id, i)
    audit(db, "di.incident.demo", tenant_id=tenant_id, workspace_id=project_id, actor=actor, pagerduty=got["added"], identified=found["created"])
    db.flush()
    return {"added": True, "pagerduty": got["added"], "identified": found["created"], "linked": found["linked"], "change_requests": 1,
            "correlated": found["correlated"] + len(pd)}
