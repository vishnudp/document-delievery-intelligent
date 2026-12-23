"""ServiceNow, written to: a production defect becomes a ServiceNow problem (or incident) after a person approved it
(app/delivery/intel/prod_defects.py). The read side of ServiceNow (servicenow.records) stays in delivery_connectors.py.

Integration "servicenow_write", one WRITE tool:
* servicenow.create (table, fields): POST {base}/api/now/table/{table} with basic authentication (settings.servicenow_base_url,
  servicenow_user, servicenow_password: the same account as the read connector; it needs the role to create in that table).
  table is "problem" or "incident"; nothing else can be written.
  Answer: {table, number, sys_id, url}; url = {base}/nav_to.do?uri={table}.do?sys_id={sys_id}.

Rules
* The tool is not read only, so the tool registry refuses it unless the caller passes allow_write=True; the only caller does so after
  the decision incident.defect was approved in the Decision register.
* Fields are bounded: only the names in FIELDS, strings of at most 4,000 characters (description 20,000), impact and urgency 1–3.
* Without credentials (or with USE_MOCK_INTEGRATIONS=true) the registry uses a labelled mock: it answers with a made-up number
  (PRB0090001…, INC0090001…) and mock=true, and nothing leaves the server. The caller records the write as a demonstration.
"""
from __future__ import annotations

import itertools

import httpx

from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.engineering import Engineering, add
from app.tools.http import HttpClient
from app.tools.jira import obj, refused

TABLES = ("problem", "incident")
TEXT = {"type": "string", "maxLength": 4000}
LEVEL = {"type": "string", "enum": ["1", "2", "3"]}
FIELDS = {"short_description": {"type": "string", "minLength": 3, "maxLength": 160}, "description": {"type": "string", "maxLength": 20_000},
          "impact": LEVEL, "urgency": LEVEL, "category": {"type": "string", "maxLength": 80}, "cmdb_ci": {"type": "string", "maxLength": 200},
          "correlation_id": {"type": "string", "maxLength": 100}, "correlation_display": {"type": "string", "maxLength": 100},
          "work_notes": TEXT, "assignment_group": {"type": "string", "maxLength": 200}}
SCHEMA = obj(["table", "fields"], table={"enum": list(TABLES)},
             fields={"type": "object", "additionalProperties": False, "required": ["short_description"], "properties": FIELDS})


class ServiceNowWriteIntegration(Integration):
    name = "servicenow_write"

    def __init__(self, base_url: str, user: str, password: str):
        self.base_url = base_url.rstrip("/")
        self.http = HttpClient(self.base_url, auth=(user, password))

    async def health(self) -> HealthResult:
        await self.http.get("/api/now/table/sys_user", params={"sysparm_limit": 1})
        return HealthResult(integration=self.name, ok=True, mode="live", detail="ServiceNow table API answers (writes only after an approval)")

    async def create(self, table: str, fields: dict) -> ToolResult:
        if table not in TABLES:
            return ToolResult(ok=False, error=f"Only {', '.join(TABLES)} can be created.")
        try:
            r = await self.http.send("POST", f"/api/now/table/{table}", fields)
        except (httpx.HTTPStatusError, httpx.TransportError) as e:
            return refused(e, "ServiceNow")
        res = (r.json() or {}).get("result") or {}
        sys_id, number = str(res.get("sys_id") or ""), str(res.get("number") or "")
        return ToolResult(ok=True, source_ref=f"SNOW:{table}/{number or sys_id}",
                          data={"table": table, "number": number, "sys_id": sys_id,
                                "url": f"{self.base_url}/nav_to.do?uri={table}.do?sys_id={sys_id}" if sys_id else None})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="servicenow.create", integration=self.name, read_only=False,
                              description="Create a ServiceNow problem or incident (a production defect). Writes: only after an approval.",
                              input_schema=SCHEMA), self.create, cache_ttl=0)]


_N = itertools.count(1)


def _mock(a: dict) -> dict:
    table = a.get("table") or "problem"
    n = next(_N)
    number = f"{'PRB' if table == 'problem' else 'INC'}{90000 + n:07d}"
    return {"table": table, "number": number, "sys_id": f"mock-{table}-{n}", "url": None, "mock": True}


add(Engineering("servicenow_write",
                lambda s: ServiceNowWriteIntegration(s.servicenow_base_url, s.servicenow_user, s.servicenow_password)
                if getattr(s, "servicenow_base_url", None) and getattr(s, "servicenow_user", None) and getattr(s, "servicenow_password", None) else None,
                lambda: ServiceNowWriteIntegration("https://example.invalid", "x", "x").tools(), {"servicenow.create": _mock}))
