from __future__ import annotations

import base64

from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.http import HttpClient
from app.tools.jira import obj

PAGE_ID = {"type": "string", "pattern": "^\\d+$"}
# both addresses Confluence gives for an attachment, nothing else
DOWNLOAD = r"^/(download/|rest/api/content/\d+/child/attachment/(att)?\d+/download(\?|$))"


class ConfluenceIntegration(Integration):
    """Confluence Cloud. Pages and attachments via v2 API, search via CQL. The three tools that write are used by app/domain/confluence_pages.py only."""

    name = "confluence"

    def __init__(self, base_url: str, email: str, token: str):
        self.http = HttpClient(base_url.rstrip("/") + "/wiki", auth=(email, token))
        self.site = HttpClient(base_url.rstrip("/"), auth=(email, token))

    async def health(self) -> HealthResult:
        r = await self.http.get("/rest/api/user/current")
        who = r.json().get("displayName", "authenticated user")
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"connected as {who}",
                            checked_scopes=["read:confluence-content.all"])

    async def get_page(self, page_id: str) -> ToolResult:
        r = await self.http.get(f"/api/v2/pages/{page_id}", params={"body-format": "storage"})
        return ToolResult(ok=True, data=r.json(), source_ref=f"CONF:{page_id}")

    async def resolve_link(self, path: str) -> ToolResult:
        """Where a /l/cp/... share link of this site leads."""
        r = await self.site.get(path)
        return ToolResult(ok=True, data={"url": str(r.url)}, source_ref=f"CONF-LINK:{path}")

    async def search(self, cql: str, limit: int = 25) -> ToolResult:
        r = await self.http.get("/rest/api/search", params={"cql": cql, "limit": limit})
        return ToolResult(ok=True, data=r.json(), source_ref=f"CONF-CQL:{cql}")

    async def list_attachments(self, page_id: str) -> ToolResult:
        r = await self.http.get(f"/api/v2/pages/{page_id}/attachments", params={"limit": 100})
        return ToolResult(ok=True, data=r.json(), source_ref=f"CONF:{page_id}/attachments")

    async def download_attachment(self, download_path: str) -> ToolResult:
        content, mime = await self.http.get_bytes(download_path)
        return ToolResult(ok=True, source_ref=f"CONF-ATTACHMENT:{download_path}",
                          data={"mime": mime, "size": len(content), "base64": base64.b64encode(content).decode()})

    async def list_spaces(self, key: str = "") -> ToolResult:
        r = await self.http.get("/api/v2/spaces", params={"keys": key} if key else {"limit": 250, "status": "current", "type": "global"})
        return ToolResult(ok=True, data=r.json(), source_ref="CONF-SPACES")

    async def space_operations(self, space_id: str) -> ToolResult:
        """What the account of the token may do in a space."""
        r = await self.http.get(f"/api/v2/spaces/{space_id}/operations")
        return ToolResult(ok=True, data=r.json(), source_ref=f"CONF-SPACE:{space_id}")

    async def find_page(self, space_id: str, title: str) -> ToolResult:
        r = await self.http.get("/api/v2/pages", params={"space-id": space_id, "title": title})
        return ToolResult(ok=True, data=r.json(), source_ref=f"CONF-SPACE:{space_id}")

    async def create_page(self, space_id: str, title: str, body: str, parent_id: str = "") -> ToolResult:
        r = await self.http.send("POST", "/api/v2/pages", {"spaceId": space_id, "status": "current", "title": title, **({"parentId": parent_id} if parent_id else {}),
                                                           "body": {"representation": "storage", "value": body}})
        return ToolResult(ok=True, data=r.json(), source_ref="CONF:new")

    async def update_page(self, page_id: str, title: str, body: str, version: int, message: str = "") -> ToolResult:
        """`version`: the number the page gets, one more than now. Confluence refuses it when somebody was faster."""
        r = await self.http.send("PUT", f"/api/v2/pages/{page_id}", {"id": page_id, "status": "current", "title": title, "body": {"representation": "storage", "value": body},
                                                                     "version": {"number": version, "message": message}})
        return ToolResult(ok=True, data=r.json(), source_ref=f"CONF:{page_id}")

    async def attach_file(self, page_id: str, name: str, mime: str, base64_content: str) -> ToolResult:
        await self.http.upload(f"/rest/api/content/{page_id}/child/attachment", name, base64.b64decode(base64_content), mime)
        return ToolResult(ok=True, data={"name": name}, source_ref=f"CONF:{page_id}/attachments")

    def tools(self) -> list[Tool]:
        text = {"type": "string"}
        write = lambda name, what, schema, fn: Tool(ToolSpec(name=f"confluence.{name}", integration=self.name, description=what, input_schema=schema, read_only=False), fn)  # noqa: E731
        return [
            Tool(ToolSpec(name="confluence.list_spaces", integration=self.name, description="List Confluence spaces, or find one by its key.",
                          input_schema=obj([], key=text)), self.list_spaces, cache_ttl=0),
            Tool(ToolSpec(name="confluence.space_operations", integration=self.name, description="What this account may do in a space.",
                          input_schema=obj(["space_id"], space_id=PAGE_ID)), self.space_operations, cache_ttl=0),
            Tool(ToolSpec(name="confluence.find_page", integration=self.name, description="Find a page of a space by its exact title.",
                          input_schema=obj(["space_id", "title"], space_id=PAGE_ID, title=text)), self.find_page, cache_ttl=0),
            write("create_page", "Create a Confluence page.", obj(["space_id", "title", "body"], space_id=PAGE_ID, title=text, body=text, parent_id=text), self.create_page),
            write("update_page", "Replace the text of a Confluence page.",
                  obj(["page_id", "title", "body", "version"], page_id=PAGE_ID, title=text, body=text, version={"type": "integer"}, message=text), self.update_page),
            write("attach_file", "Attach a file to a Confluence page.",
                  obj(["page_id", "name", "mime", "base64_content"], page_id=PAGE_ID, name=text, mime=text, base64_content=text), self.attach_file),
            Tool(ToolSpec(name="confluence.get_page", integration=self.name,
                          description="Fetch a Confluence page body and version by page id.",
                          input_schema=obj(["page_id"], page_id=PAGE_ID)), self.get_page),
            Tool(ToolSpec(name="confluence.resolve_link", integration=self.name,
                          description="Find the page a Confluence share link leads to.",
                          input_schema=obj(["path"], path={"type": "string", "pattern": "^/l/cp/[A-Za-z0-9_-]+$"})),
                 self.resolve_link),
            Tool(ToolSpec(name="confluence.search", integration=self.name,
                          description="Search Confluence with CQL (e.g. PRD/BRD/FRS pages by title or label).",
                          input_schema=obj(["cql"], cql={"type": "string", "minLength": 3},
                                           limit={"type": "integer", "minimum": 1, "maximum": 100})), self.search),
            Tool(ToolSpec(name="confluence.list_attachments", integration=self.name,
                          description="List attachments of a Confluence page.",
                          input_schema=obj(["page_id"], page_id=PAGE_ID)), self.list_attachments),
            Tool(ToolSpec(name="confluence.download_attachment", integration=self.name,
                          description="Download a Confluence attachment (max 20 MB) by its download link.",
                          input_schema=obj(["download_path"], download_path={"type": "string", "pattern": DOWNLOAD})),
                 self.download_attachment, cache_ttl=0),
        ]
