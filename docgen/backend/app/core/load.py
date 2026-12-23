"""Keeping the assistant answering under load: a circuit breaker and a bounded queue around the local model, the token count of
each answer, and the steps of an answer for streaming.

* Breaker: after `failures` failed or timed-out model calls in a row, the model is not asked for `open_s` seconds; answers come
  from the records alone (they always can: the model only phrases or picks a tool). One trial call is let through after that.
* Bounded queue: at most `limit` model calls at once in this process, and at most `queue` waiting. A question that would wait
  beyond that is answered without the model instead of waiting minutes.
* Usage: the tokens a model used for an answer are added up per answer (AsMessage.tokens_in / tokens_out).
* Steps: what the engine is doing, sent to a streaming client as it happens.
"""
from __future__ import annotations

import asyncio
import contextvars
import time
from collections.abc import Callable
from contextlib import asynccontextmanager


class Busy(Exception):
    """The model is not asked: the breaker is open or the queue is full."""


class Breaker:
    def __init__(self, failures: int = 3, open_s: float = 60):
        self.failures, self.open_s = failures, open_s
        self.count, self.opened_at, self.trips = 0, 0.0, 0

    @property
    def state(self) -> str:
        if self.count < self.failures:
            return "closed"
        return "open" if time.monotonic() - self.opened_at < self.open_s else "half_open"

    def allow(self) -> bool:
        return self.state != "open"

    def ok(self) -> None:
        self.count = 0

    def failed(self) -> None:
        self.count += 1
        if self.count >= self.failures:
            if self.count == self.failures:
                self.trips += 1
            self.opened_at = time.monotonic()


class Bounded:
    def __init__(self, limit: int = 2, queue: int = 8):
        self.limit, self.queue = limit, queue
        self._sem: asyncio.Semaphore | None = None
        self._loop = None
        self.running = self.waiting = 0
        self.refused = 0

    @asynccontextmanager
    async def slot(self):
        if self.waiting >= self.queue and self.running >= self.limit:
            self.refused += 1
            raise Busy("the queue for the model is full")
        loop = asyncio.get_running_loop()
        if self._sem is None or self._loop is not loop:      # a semaphore belongs to one event loop (tests start several)
            self._sem, self._loop, self.running, self.waiting = asyncio.Semaphore(self.limit), loop, 0, 0
        self.waiting += 1
        try:
            await self._sem.acquire()
        finally:
            self.waiting -= 1
        self.running += 1
        try:
            yield
        finally:
            self.running -= 1
            self._sem.release()


BREAKER = Breaker()
QUEUE = Bounded()


@asynccontextmanager
async def model_call():
    """Around one call to the local model: refuses fast when open or full, and records the outcome."""
    if not BREAKER.allow():
        raise Busy("the model failed several times just now")
    async with QUEUE.slot():
        try:
            yield
        except Exception:
            BREAKER.failed()
            raise
        BREAKER.ok()


def state() -> dict:
    return {"breaker": BREAKER.state, "failures_in_a_row": BREAKER.count, "trips": BREAKER.trips, "running": QUEUE.running, "waiting": QUEUE.waiting,
            "limit": QUEUE.limit, "queue": QUEUE.queue, "answered_without_model_because_busy": QUEUE.refused}


# ------------------------------------------------------------------ tokens of one answer, steps of one answer

USAGE: contextvars.ContextVar[list | None] = contextvars.ContextVar("assistant_usage", default=None)
STEPS: contextvars.ContextVar[Callable[[str, dict], None] | None] = contextvars.ContextVar("assistant_steps", default=None)


def used(resp) -> None:
    acc = USAGE.get()
    if acc is None:
        return
    from app.llm.usage import counted
    i, o, _ = counted(getattr(resp, "usage", None) or {})
    acc.append((getattr(resp, "model", ""), int(i or 0), int(o or 0)))


def step(name: str, **info) -> None:
    f = STEPS.get()
    if f is not None:
        try:
            f(name, info)
        except Exception:      # a client that went away must not stop the answer
            pass


async def pause() -> None:
    """Lets a streaming client get the step before the next slow part."""
    if STEPS.get() is not None:
        await asyncio.sleep(0)
