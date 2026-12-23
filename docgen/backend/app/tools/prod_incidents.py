"""Incidents of PagerDuty, for incident intelligence (app/delivery/intel/prod_incidents.py). Read only.

Integration "pagerduty", tool pagerduty.incidents (since, until, service_ids): the incidents of the PagerDuty account created in a window,
with what the connector needs to work out MTTA and MTTR:

    id, number, title, status (triggered | acknowledged | resolved), urgency (high | low), priority (P1…P5 or ""), service (name and id),
    created_at, acknowledged_at (the first acknowledgement), resolved_at, html_url

The first acknowledgement and the resolve time come from the incident itself when PagerDuty gives them (acknowledgements, resolved_at,
last_status_change_at of a resolved incident); otherwise from the incident's log entries (the first acknowledge_log_entry and the
resolve_log_entry), read for at most 30 incidents a call.

Rules:
* Only GET requests are made: nothing is acknowledged, resolved, escalated, snoozed, merged or created in PagerDuty.
* Calls are bounded: at most 100 incidents (one page of 100) and log entries of at most 30 incidents a call.
* Live with the server setting PAGERDUTY_TOKEN (a read-only REST API key; header "Authorization: Token token=…"), at
  https://api.pagerduty.com (PAGERDUTY_BASE_URL for the EU service region). Without a token: fixed demonstration data, marked mock.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.engineering import Engineering, add
from app.tools.http import HttpClient
from app.tools.jira import obj

BASE_URL = "https://api.pagerduty.com"
MAX_INCIDENTS = 100
MAX_LOGS = 30
TIME = {"type": "string", "maxLength": 40, "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}([T ][0-9:.]+)?(Z|[+-][0-9:]+)?$"}
SERVICE_ID = {"type": "string", "pattern": "^[A-Z0-9]{1,20}$"}


def _first_ack(x: dict) -> str | None:
    acks = [a.get("at") for a in x.get("acknowledgements") or [] if isinstance(a, dict) and a.get("at")]
    return min(acks) if acks else None


def incident_view(x: dict) -> dict:
    """One PagerDuty incident in the shape the connector records (the fields it reads, whatever else PagerDuty sends)."""
    svc = x.get("service") if isinstance(x.get("service"), dict) else {}
    pr = x.get("priority") if isinstance(x.get("priority"), dict) else {}
    status = str(x.get("status") or "triggered")
    resolved = x.get("resolved_at") or (x.get("last_status_change_at") if status == "resolved" else None)
    return {"id": str(x.get("id") or ""), "number": x.get("incident_number"), "title": str(x.get("title") or x.get("summary") or "")[:500],
            "status": status, "urgency": str(x.get("urgency") or ""), "priority": str(pr.get("summary") or pr.get("name") or ""),
            "service": str(svc.get("summary") or svc.get("name") or ""), "service_id": str(svc.get("id") or ""),
            "created_at": x.get("created_at"), "acknowledged_at": _first_ack(x), "resolved_at": resolved, "html_url": str(x.get("html_url") or "")}


def times_from_logs(entries: list[dict]) -> tuple[str | None, str | None]:
    """(first acknowledgement, resolve time) from an incident's log entries."""
    ack = sorted(str(e.get("created_at")) for e in entries if isinstance(e, dict) and e.get("type") == "acknowledge_log_entry" and e.get("created_at"))
    res = sorted(str(e.get("created_at")) for e in entries if isinstance(e, dict) and e.get("type") == "resolve_log_entry" and e.get("created_at"))
    return (ack[0] if ack else None), (res[-1] if res else None)


class PagerDutyIntegration(Integration):
    name = "pagerduty"

    def __init__(self, token: str, base_url: str = BASE_URL):
        self.http = HttpClient(base_url.rstrip("/"), headers={"Authorization": f"Token token={token}",
                                                             "Accept": "application/vnd.pagerduty+json;version=2"})

    async def health(self) -> HealthResult:
        await self.http.get("/abilities")
        return HealthResult(integration=self.name, ok=True, mode="live", detail="PagerDuty REST API answers")

    async def incidents(self, since: str | None = None, until: str | None = None, service_ids: list[str] | None = None) -> ToolResult:
        now = datetime.now(timezone.utc)
        params: list[tuple[str, Any]] = [("since", since or (now - timedelta(days=30)).isoformat(timespec="seconds")),
                                         ("until", until or now.isoformat(timespec="seconds")), ("limit", MAX_INCIDENTS),
                                         ("time_zone", "UTC"), ("sort_by", "created_at:desc")]
        for st in ("triggered", "acknowledged", "resolved"):
            params.append(("statuses[]", st))
        for sid in (service_ids or [])[:20]:
            params.append(("service_ids[]", sid))
        data = (await self.http.get("/incidents", params=params)).json() or {}
        rows = [incident_view(x) for x in (data.get("incidents") or [])[:MAX_INCIDENTS] if isinstance(x, dict)]
        logs = 0
        for r in rows:
            missing_ack = r["acknowledged_at"] is None and r["status"] in ("acknowledged", "resolved")
            missing_res = r["resolved_at"] is None and r["status"] == "resolved"
            if not (missing_ack or missing_res) or logs >= MAX_LOGS or not r["id"]:
                continue
            logs += 1
            entries = (await self.http.get(f"/incidents/{r['id']}/log_entries", params={"limit": 100, "time_zone": "UTC"})).json() or {}
            ack, res = times_from_logs(entries.get("log_entries") or [])
            r["acknowledged_at"] = r["acknowledged_at"] or ack
            r["resolved_at"] = r["resolved_at"] or res
        return ToolResult(ok=True, source_ref="PAGERDUTY:incidents", data={"incidents": rows, "log_reads": logs, "more": bool(data.get("more"))})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="pagerduty.incidents", integration=self.name,
                              description="PagerDuty incidents of a window: title, status, urgency, priority, service, created, first acknowledged and "
                                          "resolved times, link. Read only.",
                              input_schema=obj([], since=TIME, until=TIME, service_ids={"type": "array", "items": SERVICE_ID, "maxItems": 20})),
                     self.incidents, cache_ttl=60)]


def _live(s):
    token = getattr(s, "pagerduty_token", None)
    return PagerDutyIntegration(token, getattr(s, "pagerduty_base_url", None) or BASE_URL) if token else None


# ------------------------------------------------------------------ demonstration data
# Incidents on the services of the DevOps demonstration (api, web, notifications, payments; app/tools/devops_k8s.py), dated from the start
# of the current day (UTC) so that a window of 30 days always holds them and two pulls on one day give the same answer.

# (number, title, service, status, urgency, priority, created: hours before today 00:00, acknowledged after (min), resolved after (min))
MOCK = [
    (101, "Payment confirmation returns 502 after checkout", "payments", "resolved", "high", "P1", 46, 4, 95),
    (102, "API p95 latency above 2 s on /courses", "api", "acknowledged", "high", "", 5, 12, None),
    (103, "Web front end error rate above 5%", "web", "resolved", "low", "P3", 120, 35, 240),
    (104, "Refund webhook queue backing up", "payments", "triggered", "high", "P2", 2, None, None),
    (105, "Notification e-mails delayed by 20 minutes", "notifications", "resolved", "low", "", 200, 50, 180),
]
SERVICE_IDS = {"payments": "PPAY001", "api": "PAPI001", "web": "PWEB001", "notifications": "PNOT001"}


def mock_anchor() -> datetime:
    return datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


def _z(t: datetime) -> str:
    return t.isoformat().replace("+00:00", "Z")


def _mock_incidents(a: dict) -> dict:
    t0 = mock_anchor()
    wanted = set(a.get("service_ids") or [])
    rows = []
    for n, title, svc, status, urgency, prio, before_h, ack_m, res_m in MOCK:
        if wanted and SERVICE_IDS[svc] not in wanted:
            continue
        created = t0 - timedelta(hours=before_h)
        rows.append({"id": f"Q{n}DEMO", "number": n, "title": title, "status": status, "urgency": urgency, "priority": prio, "service": svc,
                     "service_id": SERVICE_IDS[svc], "created_at": _z(created),
                     "acknowledged_at": _z(created + timedelta(minutes=ack_m)) if ack_m is not None else None,
                     "resolved_at": _z(created + timedelta(minutes=res_m)) if res_m is not None else None,
                     "html_url": f"https://demo.pagerduty.example.invalid/incidents/Q{n}DEMO"})
    return {"incidents": rows, "log_reads": 0, "more": False, "mock": True}


add(Engineering("pagerduty", _live, lambda: PagerDutyIntegration("x").tools(), {"pagerduty.incidents": _mock_incidents}))
