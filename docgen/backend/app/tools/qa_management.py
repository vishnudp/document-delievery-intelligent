"""Test management tools for QA Intelligence (app/delivery/intel/qa_management.py): Xray (Jira) and Zephyr Scale. Read only.

Both tools answer in the same shape, the rows that test results are recorded from (app/delivery/test_progress.apply_rows):

    {"tests": [{"case": "LP-T12", "title": "...", "story": "DDMD-12" or "", "result": "Passed", "date": "2026-12-20", "by": "..."}], ...}

* xray.tests (jql, limit): the Test issues of a JQL query with the status of their latest run. Xray Cloud: an API key (client id and
  secret) is exchanged for a token (POST /api/v2/authenticate), then one GraphQL read (POST /api/v2/graphql, getTests with testRuns).
  The story is the issue the test is linked to with a "tests" link, else a story key in its summary.
* zephyr.tests (project, limit): the test cases of a Jira project in Zephyr Scale (GET /testcases) and their latest executions
  (GET /testexecutions), the result named by its status (GET /statuses). The story is a story key in the test case's name.

Rules: only reads (GraphQL queries are sent as POST, never a mutation); at most 500 tests a call. Live when XRAY_CLIENT_ID and
XRAY_CLIENT_SECRET, or ZEPHYR_TOKEN, are set on the server; otherwise fixed demonstration data, marked mock.
"""
from __future__ import annotations

import re
from typing import Any

from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.engineering import Engineering, add
from app.tools.http import HttpClient
from app.tools.jira import obj

KEY = re.compile(r"\b([A-Z][A-Z0-9_]{1,19}-\d{1,7})\b")
LIMIT = {"type": "integer", "minimum": 1, "maximum": 500}
JQL = {"type": "string", "minLength": 1, "maxLength": 2000}
PROJECT = {"type": "string", "pattern": "^[A-Z][A-Z0-9_]{1,19}$"}
XRAY_URL = "https://xray.cloud.getxray.app"
ZEPHYR_URL = "https://api.zephyrscale.smartbear.com/v2"


def story_in(text: str, own: str = "") -> str:
    """The first work item key in a text that is not the test's own key."""
    return next((k for k in KEY.findall(text or "") if k != own), "")


# ------------------------------------------------------------------ Xray

XRAY_QUERY = """query($jql: String, $limit: Int!) {
  getTests(jql: $jql, limit: $limit) {
    total
    results {
      issueId
      jira(fields: ["key", "summary", "issuelinks"])
      testRuns(limit: 1) { results { status { name } finishedOn startedOn executedById } }
    }
  }
}"""


def xray_rows(data: dict) -> list[dict]:
    """getTests results as rows: the latest run's status and day; the story from a 'tests' link, else from the summary."""
    out = []
    for t in ((data.get("getTests") or {}).get("results") or []):
        j = t.get("jira") or {}
        key, title = str(j.get("key") or ""), str(j.get("summary") or "")
        story = ""
        for link in j.get("issuelinks") or []:
            kind = link.get("type") or {}
            for side, word in (("outwardIssue", kind.get("outward", "")), ("inwardIssue", kind.get("inward", ""))):
                if link.get(side) and re.search(r"\btest", word or "", re.I) and not re.search(r"\bis tested by\b", word or "", re.I):
                    story = story or str(link[side].get("key") or "")
        runs = ((t.get("testRuns") or {}).get("results") or [])
        last = runs[0] if runs else {}
        out.append({"case": key, "title": title, "story": story or story_in(title, key),
                    "result": str((last.get("status") or {}).get("name") or "not run"),
                    "date": str(last.get("finishedOn") or last.get("startedOn") or "")[:10], "by": str(last.get("executedById") or "")})
    return out


class XrayIntegration(Integration):
    name = "xray"

    def __init__(self, client_id: str, client_secret: str, base_url: str | None = None):
        self.base = (base_url or XRAY_URL).rstrip("/")
        self.client_id, self.client_secret = client_id, client_secret

    async def _client(self) -> HttpClient:
        auth = HttpClient(self.base)
        token = (await auth.query("/api/v2/authenticate", {"client_id": self.client_id, "client_secret": self.client_secret})).json()
        return HttpClient(self.base, headers={"Authorization": f"Bearer {token}"})

    async def health(self) -> HealthResult:
        await self._client()
        return HealthResult(integration=self.name, ok=True, mode="live", detail="Xray Cloud accepts the API key")

    async def tests(self, jql: str, limit: int = 200) -> ToolResult:
        http = await self._client()
        d = (await http.query("/api/v2/graphql", {"query": XRAY_QUERY, "variables": {"jql": jql, "limit": min(limit, 100)}})).json() or {}
        if d.get("errors"):
            return ToolResult(ok=False, error="; ".join(str(e.get("message")) for e in d["errors"])[:500])
        data = d.get("data") or {}
        return ToolResult(ok=True, source_ref=f"XRAY:{jql[:80]}", data={"tests": xray_rows(data)[:limit], "total": (data.get("getTests") or {}).get("total")})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="xray.tests", integration=self.name, description="Xray Test issues of a JQL query with the status of their latest run.",
                              input_schema=obj(["jql"], jql=JQL, limit=LIMIT)), self.tests, cache_ttl=60)]


# ------------------------------------------------------------------ Zephyr Scale

def zephyr_rows(cases: list[dict], executions: list[dict], statuses: dict[str, str]) -> list[dict]:
    """Test cases with their latest execution (by end date): status name, day; the story from a key in the case's name."""
    latest: dict[str, dict] = {}
    for e in executions:
        ref = str(((e.get("testCase") or {}).get("key")) or ((e.get("testCase") or {}).get("id")) or "")
        if ref and (ref not in latest or str(e.get("actualEndDate") or "") > str(latest[ref].get("actualEndDate") or "")):
            latest[ref] = e
    out = []
    for c in cases:
        key, name = str(c.get("key") or ""), str(c.get("name") or "")
        e = latest.get(key) or latest.get(str(c.get("id") or "")) or {}
        status = statuses.get(str((e.get("testExecutionStatus") or {}).get("id") or ""), "") if e else ""
        out.append({"case": key, "title": name, "story": story_in(name, key), "result": status or "not run",
                    "date": str(e.get("actualEndDate") or "")[:10], "by": str(e.get("executedById") or "")})
    return out


class ZephyrIntegration(Integration):
    name = "zephyr"

    def __init__(self, token: str, base_url: str | None = None):
        self.http = HttpClient((base_url or ZEPHYR_URL).rstrip("/"), headers={"Authorization": f"Bearer {token}"})

    async def health(self) -> HealthResult:
        await self.http.get("/healthcheck")
        return HealthResult(integration=self.name, ok=True, mode="live", detail="Zephyr Scale API answers")

    async def tests(self, project: str, limit: int = 200) -> ToolResult:
        n = min(limit, 500)
        cases = (await self.http.get("/testcases", params={"projectKey": project, "maxResults": n})).json().get("values") or []
        runs = (await self.http.get("/testexecutions", params={"projectKey": project, "maxResults": 1000})).json().get("values") or []
        sts = (await self.http.get("/statuses", params={"projectKey": project, "statusType": "TEST_EXECUTION", "maxResults": 100})).json().get("values") or []
        return ToolResult(ok=True, source_ref=f"ZEPHYR:{project}",
                          data={"tests": zephyr_rows(cases, runs, {str(s.get("id")): str(s.get("name") or "") for s in sts})[:n]})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="zephyr.tests", integration=self.name, description="Zephyr Scale test cases of a project with their latest execution.",
                              input_schema=obj(["project"], project=PROJECT, limit=LIMIT)), self.tests, cache_ttl=60)]


# ------------------------------------------------------------------ demonstration data

MOCK = [  # key, title, story, result, day
    ("DDMD-T101", "Sign in with a one-time password", "DDMD-7", "Passed", "2026-12-18"),
    ("DDMD-T102", "Sign in fails with a wrong password three times", "DDMD-7", "Passed", "2026-12-18"),
    ("DDMD-T103", "Upload a PDF of 20 MB", "DDMD-12", "Failed", "2026-12-19"),
    ("DDMD-T104", "Pay with a saved card", "DDMD-16", "Blocked", "2026-12-19"),
    ("DDMD-T105", "Download the payment receipt", "DDMD-17", "Not executed", ""),
]


def _mock(tool: str):
    def answer(a: dict) -> dict:
        rows = [{"case": k.replace("DDMD-T", "XR-" if tool == "xray" else "ZS-"), "title": t, "story": s, "result": r, "date": d, "by": "demo.qa"}
                for k, t, s, r, d in MOCK]
        return {"tests": rows[: a.get("limit", 200)], "mock": True}
    return answer


add(Engineering("xray", lambda s: XrayIntegration(s.xray_client_id, s.xray_client_secret, s.xray_base_url)
                if getattr(s, "xray_client_id", None) and getattr(s, "xray_client_secret", None) else None,
                lambda: XrayIntegration("x", "x").tools(), {"xray.tests": _mock("xray")}))
add(Engineering("zephyr", lambda s: ZephyrIntegration(s.zephyr_token, s.zephyr_base_url) if getattr(s, "zephyr_token", None) else None,
                lambda: ZephyrIntegration("x").tools(), {"zephyr.tests": _mock("zephyr")}))

__all__: list[Any] = ["XrayIntegration", "ZephyrIntegration", "xray_rows", "zephyr_rows"]
