"""Correlation ids: one id per request, carried into the logs, the audit, the assistant's messages and tool calls, and the model calls.

A client may send X-Request-ID (letters, digits, dot, dash, underscore; at most 64): it is kept, so a request can be followed
from the browser or a gateway. Otherwise a new id is made. The response always says it in X-Request-ID. Jobs started during a
request (asyncio tasks) inherit it, so a pipeline step or a publication logs the id of the request that started it.
"""
from __future__ import annotations

import logging
import re
import time
import uuid
from contextvars import ContextVar

current: ContextVar[str | None] = ContextVar("request_id", default=None)
HEADER = b"x-request-id"
_OK = re.compile(r"[A-Za-z0-9._-]{1,64}")


def get() -> str | None:
    return current.get()


class Middleware:
    """Plain ASGI, so streamed answers (server-sent events) are not buffered."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        given = next((v.decode("latin-1") for k, v in scope.get("headers", []) if k == HEADER), "")
        rid = given if _OK.fullmatch(given) else uuid.uuid4().hex[:16]
        token = current.set(rid)
        started, status = time.monotonic(), [500]

        async def send_with_id(message):
            if message["type"] == "http.response.start":
                status[0] = message.get("status", 500)
                message.setdefault("headers", [])
                message["headers"] = [*[(k, v) for k, v in message["headers"] if k.lower() != HEADER], (HEADER, rid.encode())]
            await send(message)
        try:
            await self.app(scope, receive, send_with_id)
        finally:
            current.reset(token)
            from app.core import monitor
            monitor.record(scope.get("method", "GET"), status[0], time.monotonic() - started)


class LogFilter(logging.Filter):
    """Adds record.request_id ("-" outside a request) for the log format."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = current.get() or "-"
        return True


def install_logging() -> None:
    for h in logging.getLogger().handlers:
        if not any(isinstance(f, LogFilter) for f in h.filters):
            h.addFilter(LogFilter())
            if h.formatter is not None and "request_id" not in (h.formatter._fmt or ""):
                h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s [%(request_id)s]: %(message)s"))
