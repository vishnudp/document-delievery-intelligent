"""The one way to Jira, Confluence and GitHub.

A real system limits how often it is asked. It then answers 429 (GitHub also 403) and says how long to wait. `_do` waits that long and
asks again, up to MAX_WAIT; a longer wait is told to the person instead (`RateLimited`). A server that is briefly away (502, 503, 504,
no connection) is asked again too, but only for reading: after a write that got no answer nobody knows whether it was done.
"""
from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

TRIES = 4
MAX_WAIT = 60.0         # seconds for one wait
AWAY = (502, 503, 504)


class RateLimited(Exception):
    """The system asks to come back later. Its text has no status number: callers take 401, 403 and 404 in a text for an answer about access."""


def wait_of(r: httpx.Response, now: float | None = None) -> float | None:
    """Seconds the system asks to wait, when this answer is about a limit. None: it is about something else."""
    h, now = r.headers, time.time() if now is None else now
    after = h.get("retry-after")
    used_up = h.get("x-ratelimit-remaining") == "0"
    if r.status_code != 429 and not (r.status_code == 403 and (after or used_up or "secondary rate limit" in r.text.lower())):
        return None
    if after:
        try:
            return max(0.0, float(after))
        except ValueError:
            try:
                return max(0.0, parsedate_to_datetime(after).timestamp() - now)
            except (TypeError, ValueError):
                pass
    if reset := h.get("x-ratelimit-reset"):
        try:        # GitHub: seconds since 1970. Atlassian: a date
            at = float(reset) if reset.isdigit() else datetime.fromisoformat(reset.replace("Z", "+00:00")).timestamp()
            return max(0.0, at - now)
        except ValueError:
            pass
    return 60.0 if r.status_code == 403 else -1.0      # -1: no time is given


class HttpClient:
    """Thin authenticated client shared by live integrations. Credentials never leave this object."""

    def __init__(self, base_url: str, auth: httpx.Auth | tuple[str, str] | None = None,
                 headers: dict[str, str] | None = None, timeout: float = 30, transport: httpx.AsyncBaseTransport | None = None):
        self.base_url = base_url.rstrip("/")
        self._auth = auth
        self._headers = {"Accept": "application/json", **(headers or {})}
        self._timeout = timeout
        self._transport = transport      # tests put a made-up server here
        self.check: Callable[[str], Awaitable[None]] | None = None      # asked before every request, redirects included; raises when the address is not allowed

    def _client(self, **more) -> httpx.AsyncClient:
        return httpx.AsyncClient(**{"timeout": self._timeout, "auth": self._auth, "headers": self._headers, "follow_redirects": True,
                                    "transport": self._transport, "event_hooks": {"request": [self._checked]}, **more})

    async def _checked(self, request: httpx.Request) -> None:
        if self.check:
            await self.check(str(request.url))

    async def _do(self, ask: Callable[[], Awaitable[httpx.Response]], reading: bool) -> httpx.Response:
        for n in range(1, TRIES + 1):
            pause = min(2 ** (n - 1), 8) + random.random()      # not everybody at the same moment
            try:
                r = await ask()
            except httpx.TransportError:
                if not reading or n == TRIES:
                    raise
                await asyncio.sleep(pause)
                continue
            wait = wait_of(r)
            if wait is not None:
                wait = pause if wait < 0 else wait
                if n == TRIES or wait > MAX_WAIT:
                    until = datetime.fromtimestamp(time.time() + wait, timezone.utc)
                    raise RateLimited(f"{httpx.URL(self.base_url).host} limits how often it may be asked, and the limit is reached. Try again after {until:%H:%M} UTC.")
                await asyncio.sleep(wait + random.random() * 0.5)
                continue
            if r.status_code in AWAY and reading and n < TRIES:
                await asyncio.sleep(pause)
                continue
            r.raise_for_status()
            return r
        raise AssertionError("unreachable")

    async def get(self, path: str, params: dict | None = None) -> httpx.Response:
        async with self._client() as c:
            return await self._do(lambda: c.get(f"{self.base_url}{path}", params=params), reading=True)

    async def get_bytes(self, path: str, max_bytes: int = 20 * 1024 * 1024) -> tuple[bytes, str]:
        """Download a binary, refusing anything larger than max_bytes. Returns (content, content type)."""
        buf = bytearray()
        async with self._client() as c:
            async def ask() -> httpx.Response:
                buf.clear()
                async with c.stream("GET", f"{self.base_url}{path}") as r:
                    if r.is_error:
                        await r.aread()
                        return r
                    async for chunk in r.aiter_bytes():
                        buf.extend(chunk)
                        if len(buf) > max_bytes:
                            raise ValueError(f"file is larger than {max_bytes // (1024 * 1024)} MB")
                    return r
            r = await self._do(ask, reading=True)
        return bytes(buf), r.headers.get("content-type", "application/octet-stream")

    async def query(self, path: str, json: dict) -> httpx.Response:
        """A read request that is sent as POST (GraphQL)."""
        async with self._client() as c:
            return await self._do(lambda: c.post(f"{self.base_url}{path}", json=json), reading=True)

    async def upload(self, path: str, name: str, content: bytes, mime: str, method: str = "PUT", data: dict | None = None) -> httpx.Response:
        """Attach a file. In Confluence (PUT) it replaces the one with this name. A write request like `send`."""
        async with self._client(headers={**self._headers, "X-Atlassian-Token": "no-check" if method == "POST" else "nocheck"}, follow_redirects=False) as c:
            return await self._do(lambda: c.request(method, f"{self.base_url}{path}", files={"file": (name, content, mime)}, data={"minorEdit": "true"} if data is None else data), reading=False)

    async def send(self, method: str, path: str, json: dict | list | None = None, follow: bool = True, content_type: str | None = None) -> httpx.Response:
        """Write request (POST/PATCH/PUT). Only write tools call this, and only after an approval gate.
        content_type: for bodies such as JSON Patch (application/json-patch+json, Azure DevOps)."""
        import json as jsonlib
        async with self._client(follow_redirects=follow) as c:
            if content_type:
                return await self._do(lambda: c.request(method, f"{self.base_url}{path}", content=jsonlib.dumps(json).encode(),
                                                        headers={"Content-Type": content_type}), reading=False)
            return await self._do(lambda: c.request(method, f"{self.base_url}{path}", json=json), reading=False)
