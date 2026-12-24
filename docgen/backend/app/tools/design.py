"""Design tools: Figma files and Miro boards, for the design links of stories and requirements (app/delivery/intel/design.py). Read only.

Both answer with design items in one shape:

    {"file": {"id", "name", "url"}, "items": [{"id", "name", "text", "url", "updated"}]}

* figma.frames (file): the pages and top-level frames of a Figma file (GET /v1/files/{key}?depth=2, header X-Figma-Token); each frame links
  to itself (node-id). updated: the file's last change.
* miro.items (board): the items of a Miro board with text (sticky notes, cards, shapes, frames, texts; GET /v2/boards/{id}/items, Bearer
  token), at most 500, each linked with moveToWidget.

Live with FIGMA_TOKEN or MIRO_TOKEN on the server; otherwise fixed demonstration data, marked mock. Nothing is changed in either tool.
"""
from __future__ import annotations

import html
import re

from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.engineering import Engineering, add
from app.tools.http import HttpClient
from app.tools.jira import obj

FILE = {"type": "string", "pattern": "^[A-Za-z0-9]{10,64}$"}
BOARD = {"type": "string", "pattern": "^[A-Za-z0-9_=\\-]{6,64}$"}
MAX_ITEMS = 500


def _plain(t: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t or ""))).strip()[:1000]


def figma_items(key: str, data: dict) -> dict:
    doc, out = data.get("document") or {}, []
    for page in doc.get("children") or []:
        for f in page.get("children") or []:
            if f.get("type") in ("FRAME", "COMPONENT", "COMPONENT_SET", "SECTION"):
                out.append({"id": str(f.get("id") or ""), "name": str(f.get("name") or "")[:300], "text": str(page.get("name") or ""),
                            "url": f"https://www.figma.com/file/{key}?node-id={str(f.get('id') or '').replace(':', '-')}",
                            "updated": str(data.get("lastModified") or "")[:19]})
    return {"file": {"id": key, "name": str(data.get("name") or key), "url": f"https://www.figma.com/file/{key}"}, "items": out[:MAX_ITEMS]}


def miro_items(board: str, rows: list[dict], name: str = "") -> dict:
    out = []
    for x in rows:
        d = x.get("data") or {}
        text = _plain(str(d.get("content") or d.get("title") or d.get("description") or ""))
        if text:
            out.append({"id": str(x.get("id") or ""), "name": text[:300], "text": str(x.get("type") or ""),
                        "url": f"https://miro.com/app/board/{board}/?moveToWidget={x.get('id')}", "updated": str(x.get("modifiedAt") or "")[:19]})
    return {"file": {"id": board, "name": name or board, "url": f"https://miro.com/app/board/{board}/"}, "items": out[:MAX_ITEMS]}


class FigmaIntegration(Integration):
    name = "figma"

    def __init__(self, token: str):
        self.http = HttpClient("https://api.figma.com", headers={"X-Figma-Token": token})

    async def health(self) -> HealthResult:
        me = (await self.http.get("/v1/me")).json()
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"Figma answers ({me.get('handle', 'account')})")

    async def frames(self, file: str) -> ToolResult:
        data = (await self.http.get(f"/v1/files/{file}", params={"depth": 2})).json() or {}
        return ToolResult(ok=True, source_ref=f"FIGMA:{file}", data=figma_items(file, data))

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="figma.frames", integration=self.name, description="The pages and top-level frames of a Figma file.",
                              input_schema=obj(["file"], file=FILE)), self.frames, cache_ttl=300)]


class MiroIntegration(Integration):
    name = "miro"

    def __init__(self, token: str):
        self.http = HttpClient("https://api.miro.com", headers={"Authorization": f"Bearer {token}"})

    async def health(self) -> HealthResult:
        await self.http.get("/v2/boards", params={"limit": 1})
        return HealthResult(integration=self.name, ok=True, mode="live", detail="Miro answers")

    async def items(self, board: str) -> ToolResult:
        info = (await self.http.get(f"/v2/boards/{board}")).json() or {}
        rows, cursor = [], None
        while len(rows) < MAX_ITEMS:
            page = (await self.http.get(f"/v2/boards/{board}/items", params={"limit": 50, **({"cursor": cursor} if cursor else {})})).json() or {}
            rows += page.get("data") or []
            cursor = page.get("cursor")
            if not cursor or not page.get("data"):
                break
        return ToolResult(ok=True, source_ref=f"MIRO:{board}", data=miro_items(board, rows, str(info.get("name") or "")))

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="miro.items", integration=self.name, description="The items with text of a Miro board.",
                              input_schema=obj(["board"], board=BOARD)), self.items, cache_ttl=300)]


# ------------------------------------------------------------------ demonstration data

def _figma(a: dict) -> dict:
    key = a.get("file") or "DemoFile0001"
    frames = [("1:2", "DDMD-7 Sign in with OTP", "Sign-in"), ("1:9", "DDMD-7 OTP error states", "Sign-in"),
              ("2:4", "DDMD-15 Document viewer", "Documents"), ("3:1", "DDMD-16 Checkout and payment", "Payments"),
              ("3:7", "Style guide", "Foundations")]
    data = {"name": "Learning portal: screens", "lastModified": "2026-12-20T10:15:00Z",
            "document": {"children": [{"name": page, "children": [{"id": i, "name": n, "type": "FRAME"} for i, n, p in frames if p == page]}
                                      for page in dict.fromkeys(p for _, _, p in frames)]}}
    return {**figma_items(key, data), "mock": True}


def _miro(a: dict) -> dict:
    board = a.get("board") or "uXjVDemo0001="
    rows = [{"id": "3458764500000001", "type": "sticky_note", "data": {"content": "<p>REQ-PAY-F-003 refunds within 7 days</p>"}, "modifiedAt": "2026-12-19T08:00:00Z"},
            {"id": "3458764500000002", "type": "card", "data": {"title": "DDMD-17 Payment receipts: journey"}, "modifiedAt": "2026-12-19T08:05:00Z"},
            {"id": "3458764500000003", "type": "sticky_note", "data": {"content": "Open question: who approves refunds?"}, "modifiedAt": "2026-12-19T08:10:00Z"}]
    return {**miro_items(board, rows, "Payments discovery workshop"), "mock": True}


add(Engineering("figma", lambda s: FigmaIntegration(s.figma_token) if getattr(s, "figma_token", None) else None,
                lambda: FigmaIntegration("x").tools(), {"figma.frames": _figma}))
add(Engineering("miro", lambda s: MiroIntegration(s.miro_token) if getattr(s, "miro_token", None) else None,
                lambda: MiroIntegration("x").tools(), {"miro.items": _miro}))
