"""Production errors for the operations insights: Sentry (sentry.io or a Sentry server of the organisation).

Integration "incidents", tool sentry.issues: the error groups of a Sentry project over the last 14 days, read only. Live when the server
settings SENTRY_TOKEN and SENTRY_ORG exist (SENTRY_BASE_URL, default https://sentry.io); otherwise a labelled mock with fixed demonstration
data. The connector "sentry" (app/delivery/intel/operations_api.py) turns them into incidents of kind error.
ServiceNow incidents need no tool of their own: they use servicenow.records (app/tools/delivery_connectors.py) with the table incident.
"""
from __future__ import annotations

from datetime import datetime, timezone

from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.engineering import Engineering, add
from app.tools.http import HttpClient
from app.tools.jira import obj

SLUG = {"type": "string", "pattern": "^[A-Za-z0-9_.-]{1,100}$"}
LIMIT = {"type": "integer", "minimum": 1, "maximum": 100}


def issue_view(x: dict) -> dict:
    """The fields the connector reads, whatever else Sentry sends."""
    keep = ("id", "shortId", "title", "culprit", "level", "status", "count", "userCount", "firstSeen", "lastSeen", "permalink", "project", "firstRelease", "tags")
    return {k: x.get(k) for k in keep if k in x}


class SentryIntegration(Integration):
    name = "incidents"

    def __init__(self, base_url: str, token: str, org: str):
        self.org = org
        self.http = HttpClient(base_url, headers={"Authorization": f"Bearer {token}"})

    async def health(self) -> HealthResult:
        await self.http.get(f"/api/0/organizations/{self.org}/")
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"Sentry organisation {self.org} answers")

    async def issues(self, project: str, limit: int = 100) -> ToolResult:
        r = await self.http.get(f"/api/0/projects/{self.org}/{project}/issues/", params={"statsPeriod": "14d", "limit": limit})
        rows = [issue_view(x) for x in (r.json() or [])][:limit]
        return ToolResult(ok=True, source_ref=f"SENTRY:{project}", data={"project": project, "issues": rows})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="sentry.issues", integration=self.name,
                              description="Error groups of a Sentry project over the last 14 days: title, service, level, events, users, first and last seen.",
                              input_schema=obj(["project"], project=SLUG, limit=LIMIT)), self.issues, cache_ttl=60)]


def _live(s):
    if s.sentry_token and s.sentry_org:
        return SentryIntegration(s.sentry_base_url or "https://sentry.io", s.sentry_token, s.sentry_org)
    return None


def _at(day: int, hour: int, minute: int = 0) -> str:
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


# (id, title, culprit, service, level, status, events, users, first seen, last seen, first release)
ROWS = [
    ("4101", "TokenExpiredError: refresh token rejected", "auth/session.py in refresh", "auth-service", "error", "unresolved", 1840, 412, _at(9, 11, 20), _at(20, 18), "2.4.0"),
    ("4102", "TimeoutError: payment gateway did not answer in 10 s", "payments/gateway.py in charge", "payment-service", "error", "unresolved", 312, 97, _at(4, 9, 5), _at(19, 16), "2.3.2"),
    ("4103", "KeyError: 'completed_on' in learner report", "reports/learner.py in build_rows", "report-service", "error", "unresolved", 655, 140, _at(9, 12, 2), _at(20, 9), "2.4.0"),
    ("4104", "Slow query: course catalogue search over 3 s", "catalogue/search.py in search", "catalogue-service", "warning", "unresolved", 2210, 803, _at(2, 8, 30), _at(20, 21), "2.3.1"),
    ("4105", "ValueError: certificate date is empty", "certificates/render.py in render", "certificate-service", "error", "resolved", 88, 31, _at(1, 14), _at(6, 10), "2.3.0"),
    ("4106", "ConnectionResetError: mail relay closed the connection", "notify/mail.py in send", "notification-service", "warning", "ignored", 45, 0, _at(12, 7, 40), _at(13, 8), "2.4.0"),
]


def _issues(a: dict) -> dict:
    """Demonstration error groups. Two of them start shortly after the deployment of 2.4.0 to production on 9 December 2026."""
    org = "demo-org"
    rows = [{"id": i, "shortId": f"{svc.upper().replace('-', '')[:10]}-{i[-2:]}", "title": t, "culprit": cul, "level": lvl, "status": st,
             "count": str(n), "userCount": u, "firstSeen": first, "lastSeen": last, "permalink": f"https://sentry.example.invalid/organizations/{org}/issues/{i}/",
             "project": {"slug": a["project"]}, "tags": [{"key": "service", "value": svc}], "firstRelease": {"version": rel}}
            for i, t, cul, svc, lvl, st, n, u, first, last, rel in ROWS]
    return {"project": a["project"], "issues": rows[: a.get("limit", 100)], "mock": True}


def _specs() -> list:
    return SentryIntegration("https://example.invalid", "x", "x").tools()


add(Engineering(name="incidents", live=_live, specs=_specs, fixtures={"sentry.issues": _issues}))
