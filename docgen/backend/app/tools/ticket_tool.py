"""A ticketing tool other than Jira, for example NetOps or ServiceNow: one web address that creates a ticket from JSON.

The server's administrator describes it in backend/.env (TICKET_TOOL_*): address, sign-in, which field gets the title and which the text,
and where the answer has the number of the new ticket. The only tool here writes, so it needs `allow_write`, which app/api/gap_actions.py
passes after a person pressed the button."""
from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote

import httpx

from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.http import HttpClient
from app.tools.jira import obj, refused

NAME = "ticket_tool"


def filled(template: Any, values: dict[str, str]) -> Any:
    """{title} and {description} replaced inside the values of the JSON. It is done after parsing, so a text cannot change its structure."""
    if isinstance(template, str):
        return re.sub(r"\{(title|description)\}", lambda m: values[m.group(1)], template)
    if isinstance(template, dict):
        return {k: filled(v, values) for k, v in template.items()}
    return [filled(v, values) for v in template] if isinstance(template, list) else template


def at(data: Any, path: str) -> str | None:
    """'result.number' of an answer."""
    for k in path.split("."):
        data = data.get(k) if isinstance(data, dict) else data[int(k)] if isinstance(data, list) and k.isdigit() and int(k) < len(data) else None
    return str(data) if isinstance(data, (str, int)) and not isinstance(data, bool) and str(data).strip() else None


class TicketToolIntegration(Integration):
    name = NAME

    def __init__(self, title: str, url: str, header: str = "Authorization", token: str | None = None, body: str = "", key_at: str = "id", link: str = "url",
                 transport: httpx.AsyncBaseTransport | None = None):
        self.title, self.url, self.key_at, self.link = title, url, key_at, link
        self.body = json.loads(body or '{"title": "{title}", "description": "{description}"}')
        if not isinstance(self.body, dict) or "{title}" not in json.dumps(self.body):
            raise ValueError('TICKET_TOOL_BODY must be a JSON object with "{title}" in it')
        self.http = HttpClient(url, headers={header: token} if token else None, transport=transport)

    async def health(self) -> HealthResult:
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"{self.title} is set up. Whether it accepts tickets is only known after the first one")

    async def create(self, title: str, description: str) -> ToolResult:
        try:
            r = await self.http.send("POST", "", filled(self.body, {"title": title, "description": description}), follow=False)
        except (httpx.HTTPStatusError, httpx.TransportError) as e:
            return refused(e, self.title)
        try:
            data = r.json()
        except ValueError:
            data = {}
        key = at(data, self.key_at)
        if not key:
            return ToolResult(ok=False, data={"unknown": True}, error=f"{self.title} answered, but without a ticket number in “{self.key_at}” (TICKET_TOOL_KEY).")
        link = self.link.replace("{key}", quote(key, safe="")) if "{key}" in self.link else at(data, self.link) or ""
        return ToolResult(ok=True, data={"key": key[:120], "url": link if re.match(r"https?://", link) else None}, source_ref=f"TICKET:{key}")

    def tools(self) -> list[Tool]:
        text = {"type": "string", "minLength": 1}
        return [Tool(ToolSpec(name=f"{NAME}.create", integration=self.name, description=f"Create a ticket in {self.title}.", read_only=False,
                              input_schema=obj(["title", "description"], title=text, description=text)), self.create)]
