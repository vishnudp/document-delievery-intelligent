from __future__ import annotations

import base64

import httpx

from app.domain.links import document_links, long_text
from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.http import HttpClient

ISSUE_FIELDS = "summary,status,issuetype,parent,issuelinks,fixVersions,labels,updated,description,attachment"
KEY = {"type": "string", "pattern": "^[A-Z][A-Z0-9]+-\\d+$"}


def obj(required: list[str], **props) -> dict:
    return {"type": "object", "additionalProperties": False, "required": required, "properties": props}


PROJECT = {"type": "string", "pattern": "^[A-Z][A-Z0-9_]{1,19}$"}


def refused(e: httpx.HTTPStatusError | httpx.TransportError, who: str) -> ToolResult:
    """What a system said when it did not create something. `unknown`: it gave no clear answer, so the ticket may exist."""
    if isinstance(e, httpx.TransportError):
        never = isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout))
        return ToolResult(ok=False, data={"unknown": not never}, error=f"{who} could not be reached." if never else f"{who} did not answer in time.")
    r = e.response
    if r.status_code >= 500:
        return ToolResult(ok=False, data={"unknown": True}, error=f"{who} answered with an error of its own ({r.status_code}).")
    try:
        body = r.json()
        said = [*body.get("errorMessages", []), *(f"{k}: {v}" for k, v in (body.get("errors") or {}).items())]
    except (ValueError, AttributeError, TypeError):
        said = []
    why = {401: "The sign-in was refused.", 403: "The account may not do this.", 404: "The address or project was not found."}.get(r.status_code, f"Status {r.status_code}.")
    return ToolResult(ok=False, data={"unknown": False}, error=f"{who} refused it. {' '.join(map(str, said)) or why}"[:1000])


class JiraIntegration(Integration):
    """Jira Cloud REST v3. The two tools that write (create_issue, attach_file) are used by app/api/gap_actions.py only."""

    name = "jira"

    def __init__(self, base_url: str, email: str, token: str):
        self.base_url = base_url.rstrip("/")
        self.http = HttpClient(self.base_url, auth=(email, token))
        self._extra: list[dict] | None = None

    async def health(self) -> HealthResult:
        r = await self.http.get("/rest/api/3/myself")
        who = r.json().get("displayName", "authenticated user")
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"connected as {who}",
                            checked_scopes=["read:jira-work"])

    async def extra_fields(self) -> list[dict]:
        """The site's own link fields (for example "Business Requirements Document") and long text fields."""
        if self._extra is None:
            try:
                rows = (await self.http.get("/rest/api/3/field")).json()
            except Exception:
                return []   # the issue is still useful without them; tried again on the next call
            self._extra = [{"id": f["id"], "name": f["name"], "kind": kind} for f in rows
                           for kind in ("url", "textarea")
                           if ((f.get("schema") or {}).get("custom") or "").endswith(f":{kind}")]
        return self._extra

    @staticmethod
    def _with_documents(issue: dict, extra: list[dict]) -> dict:
        """Adds document_links and long_text, and drops the raw fields they were made from."""
        issue["document_links"], issue["long_text"] = document_links(issue, extra), long_text(issue, extra)
        for k in ["comment", *(x["id"] for x in extra)]:
            issue.get("fields", {}).pop(k, None)
        return issue

    async def get_issue(self, key: str) -> ToolResult:
        extra = await self.extra_fields()
        fields = ",".join([ISSUE_FIELDS, "comment", *(x["id"] for x in extra)])
        r = await self.http.get(f"/rest/api/3/issue/{key}", params={"fields": fields})
        return ToolResult(ok=True, data=self._with_documents(r.json(), extra), source_ref=f"JIRA:{key}")

    async def search(self, jql: str, max_results: int = 50, page_token: str | None = None,
                     fields: str = ISSUE_FIELDS, documents: bool = False) -> ToolResult:
        extra = await self.extra_fields() if documents else []
        if documents:
            fields = ",".join([fields, "comment", *(x["id"] for x in extra)])
        params = {"jql": jql, "maxResults": max_results, "fields": fields}
        if page_token:
            params["nextPageToken"] = page_token
        r = await self.http.get("/rest/api/3/search/jql", params=params)
        data = r.json()
        if documents:
            data["issues"] = [self._with_documents(i, extra) for i in data.get("issues", [])]
        # under a neutral name: secret redaction blanks every value whose key contains "token"
        data["next_page"] = data.pop("nextPageToken", None)
        return ToolResult(ok=True, data=data, source_ref=f"JIRA-JQL:{jql}")

    async def get_remote_links(self, key: str) -> ToolResult:
        r = await self.http.get(f"/rest/api/3/issue/{key}/remotelink")
        return ToolResult(ok=True, data={"links": r.json()}, source_ref=f"JIRA:{key}/remotelink")

    async def download_attachment(self, attachment_id: str) -> ToolResult:
        content, mime = await self.http.get_bytes(f"/rest/api/3/attachment/content/{attachment_id}")
        return ToolResult(ok=True, source_ref=f"JIRA-ATTACHMENT:{attachment_id}",
                          data={"mime": mime, "size": len(content), "base64": base64.b64encode(content).decode()})

    async def _pages(self, path: str, *names: str) -> list[dict]:
        rows: list[dict] = []
        for _ in range(10):
            d = (await self.http.get(path, params={"startAt": len(rows), "maxResults": 100})).json()
            new = next((d[n] for n in names if d.get(n)), [])
            rows += new
            if not new or len(rows) >= d.get("total", 0):
                break
        return rows

    async def ticket_types(self, project: str) -> ToolResult:
        """The issue types of a project, and whether this account may create issues in it."""
        p = (await self.http.get(f"/rest/api/3/project/{project}")).json()
        may = (await self.http.get("/rest/api/3/mypermissions", params={"projectKey": project, "permissions": "CREATE_ISSUES"})).json()
        types = await self._pages(f"/rest/api/3/issue/createmeta/{project}/issuetypes", "issueTypes", "createMetaIssueType")
        return ToolResult(ok=True, source_ref=f"JIRA-PROJECT:{project}", data={
            "key": p["key"], "name": p.get("name"), "may_create": bool(may.get("permissions", {}).get("CREATE_ISSUES", {}).get("havePermission")),
            "types": [{"id": t["id"], "name": t["name"]} for t in types if not t.get("subtask")]})

    async def ticket_fields(self, project: str, type_id: str) -> ToolResult:
        """What Jira wants to know when an issue of this type is created."""
        rows = await self._pages(f"/rest/api/3/issue/createmeta/{project}/issuetypes/{type_id}", "fields", "results")
        return ToolResult(ok=True, data={"fields": [{k: f.get(k) for k in ("fieldId", "name", "required", "hasDefaultValue", "schema", "allowedValues")} for f in rows]},
                          source_ref=f"JIRA-PROJECT:{project}/{type_id}")

    async def create_issue(self, fields: dict) -> ToolResult:
        try:
            r = await self.http.send("POST", "/rest/api/3/issue", {"fields": fields})
        except (httpx.HTTPStatusError, httpx.TransportError) as e:
            return refused(e, "Jira")
        key = r.json()["key"]
        return ToolResult(ok=True, data={"key": key, "url": f"{self.base_url}/browse/{key}"}, source_ref=f"JIRA:{key}")

    async def update_issue(self, key: str, fields: dict, status: str | None = None) -> ToolResult:
        """Change fields of an issue and, when a status is given, move it there by the transition that leads to it."""
        try:
            if fields:
                await self.http.send("PUT", f"/rest/api/3/issue/{key}", {"fields": fields})
            moved = None
            if status:
                ts = (await self.http.get(f"/rest/api/3/issue/{key}/transitions")).json().get("transitions") or []
                t = next((t for t in ts if str((t.get("to") or {}).get("name", "")).lower() == status.lower() or str(t.get("name", "")).lower() == status.lower()), None)
                if t is None:
                    return ToolResult(ok=False, error=f"Jira has no transition of {key} to {status}.", source_ref=f"JIRA:{key}")
                await self.http.send("POST", f"/rest/api/3/issue/{key}/transitions", {"transition": {"id": t["id"]}})
                moved = status
        except (httpx.HTTPStatusError, httpx.TransportError) as e:
            return refused(e, "Jira")
        return ToolResult(ok=True, data={"key": key, "fields": sorted(fields), "status": moved, "url": f"{self.base_url}/browse/{key}"}, source_ref=f"JIRA:{key}")

    async def attach_file(self, key: str, name: str, mime: str, base64_content: str) -> ToolResult:
        await self.http.upload(f"/rest/api/3/issue/{key}/attachments", name, base64.b64decode(base64_content), mime, method="POST", data={})
        return ToolResult(ok=True, data={"name": name}, source_ref=f"JIRA:{key}/attachments")

    def tools(self) -> list[Tool]:
        text = {"type": "string"}
        write = lambda name, what, schema, fn: Tool(ToolSpec(name=f"jira.{name}", integration=self.name, description=what, input_schema=schema, read_only=False), fn)  # noqa: E731
        return [
            Tool(ToolSpec(name="jira.get_issue", integration=self.name,
                          description="Fetch one Jira issue by key, including links, parent, fix versions, attachments.",
                          input_schema=obj(["key"], key=KEY)), self.get_issue),
            Tool(ToolSpec(name="jira.search", integration=self.name, description="Search Jira issues with JQL. Read-only.",
                          input_schema=obj(["jql"], jql={"type": "string", "minLength": 3},
                                           max_results={"type": "integer", "minimum": 1, "maximum": 100},
                                           page_token={"type": "string"}, fields={"type": "string"}, documents={"type": "boolean"})), self.search),
            Tool(ToolSpec(name="jira.get_remote_links", integration=self.name,
                          description="Links from a Jira issue to other systems, such as Confluence pages.",
                          input_schema=obj(["key"], key=KEY)), self.get_remote_links),
            Tool(ToolSpec(name="jira.download_attachment", integration=self.name,
                          description="Download a Jira attachment (max 20 MB) as base64.",
                          input_schema=obj(["attachment_id"], attachment_id={"type": "string", "pattern": "^\\d+$"})),
                 self.download_attachment, cache_ttl=0),
            Tool(ToolSpec(name="jira.ticket_types", integration=self.name, description="Issue types of a project and whether this account may create issues.",
                          input_schema=obj(["project"], project=PROJECT)), self.ticket_types, cache_ttl=0),
            Tool(ToolSpec(name="jira.ticket_fields", integration=self.name, description="Fields of an issue type when an issue is created.",
                          input_schema=obj(["project", "type_id"], project=PROJECT, type_id={"type": "string", "pattern": "^\\d+$"})), self.ticket_fields, cache_ttl=0),
            write("create_issue", "Create a Jira issue.", obj(["fields"], fields={"type": "object", "required": ["project", "issuetype", "summary"]}), self.create_issue),
            write("update_issue", "Change fields of a Jira issue and move its status (two-way sync, after approval).",
                  obj(["key"], key=KEY, fields={"type": "object"}, status={"type": "string", "maxLength": 80}), self.update_issue),
            write("attach_file", "Attach a file to a Jira issue.", obj(["key", "name", "mime", "base64_content"], key=KEY, name=text, mime=text, base64_content=text), self.attach_file),
        ]
