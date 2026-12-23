"""A small client for the Playwright MCP server (the folder playwright/): it starts the server as its own process and calls its tools.

One process is one browser with one sign-in. Nothing here decides what to open; that is app/domain/ui_check.py."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from app.config import Settings

log = logging.getLogger("docgen.playwright")
BROWSERS = ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser", "microsoft-edge")
VERSION = "2025-06-18"
CALL_S = 45


class BrowserError(RuntimeError):
    """What went wrong, for a person."""


@dataclass
class Answer:
    text: str
    images: list[bytes] = field(default_factory=list)
    failed: bool = False


def cli_of(s: Settings) -> Path:
    return Path(s.playwright_dir) / "node_modules" / "@playwright" / "mcp" / "cli.js"


def browser_of(s: Settings) -> str | None:
    return s.playwright_browser or next(filter(None, map(shutil.which, BROWSERS)), None)


def why_not(s: Settings) -> str | None:
    """None when the server can be started."""
    if not shutil.which("node"):
        return "Node.js is not installed on the server."
    if not cli_of(s).exists():
        return "Playwright MCP is not installed on the server. Run npm ci in the folder playwright."
    if not browser_of(s):
        return "No Chrome or Chromium was found on the server."
    return None


class Browser:
    """async with Browser(settings, state) as b: await b.call("browser_navigate", url=...)"""

    def __init__(self, s: Settings, state: Path | None = None, window: bool = False):
        self.s, self.state, self.window, self.n = s, state, window, 0
        self.p: asyncio.subprocess.Process | None = None

    async def __aenter__(self) -> "Browser":
        if why := why_not(self.s):
            raise BrowserError(why)
        self.dir = tempfile.TemporaryDirectory(prefix="docgen-playwright-", ignore_cleanup_errors=True)
        args = [str(cli_of(self.s)), *([] if self.window else ["--headless"]), "--isolated", "--browser", "chrome", "--executable-path", browser_of(self.s), "--output-dir", self.dir.name,
                "--viewport-size", "1280x800", "--block-service-workers", "--codegen", "none"]
        if self.s.playwright_no_sandbox:
            args.append("--no-sandbox")
        if self.state:
            args += ["--storage-state", str(self.state)]
        try:
            self.p = await asyncio.create_subprocess_exec("node", *args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                          stderr=asyncio.subprocess.DEVNULL, limit=64 * 1024 * 1024, cwd=self.dir.name)
            await self._ask("initialize", {"protocolVersion": VERSION, "capabilities": {}, "clientInfo": {"name": "docgen", "version": "1"}})
            await self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except BaseException:
            await self._close()
            raise
        return self

    async def __aexit__(self, *a) -> None:
        await self._close()

    async def _close(self) -> None:
        if self.p and self.p.returncode is None:
            self.p.stdin.close()       # the server closes its browser and ends
            try:
                await asyncio.wait_for(self.p.wait(), 8)
            except asyncio.TimeoutError:
                self.p.kill()
                await self.p.wait()
        self.dir.cleanup()

    async def _send(self, msg: dict) -> None:
        try:
            self.p.stdin.write((json.dumps(msg) + "\n").encode())
            await self.p.stdin.drain()
        except (BrokenPipeError, ConnectionResetError) as e:
            raise BrowserError("The browser ended unexpectedly.") from e

    async def _ask(self, method: str, params: dict, seconds: float = CALL_S) -> dict:
        self.n += 1
        n = self.n
        await self._send({"jsonrpc": "2.0", "id": n, "method": method, "params": params})

        async def answer() -> dict:
            while line := await self.p.stdout.readline():
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("id") == n and "method" not in r:
                    return r
            raise BrowserError("The browser ended unexpectedly.")
        try:
            r = await asyncio.wait_for(answer(), seconds)
        except asyncio.TimeoutError as e:
            raise BrowserError(f"The browser did not answer within {seconds:.0f} seconds.") from e
        if "error" in r:
            raise BrowserError(str(r["error"].get("message", r["error"]))[:300])
        return r["result"]

    async def call(self, tool: str, **args) -> Answer:
        r = await self._ask("tools/call", {"name": tool, "arguments": args})
        parts = r.get("content") or []
        return Answer("\n".join(c["text"] for c in parts if c.get("type") == "text"),
                      [base64.b64decode(c["data"]) for c in parts if c.get("type") == "image"], bool(r.get("isError")))


def error_text(text: str) -> str:
    """The useful line of an error answer."""
    lines = [re.sub(r"\x1b\[[0-9;]*m", "", x).strip() for x in text.splitlines()]
    return next((x.removeprefix("Error: ") for x in lines if x and not x.startswith("#")), "unknown error")[:240]
