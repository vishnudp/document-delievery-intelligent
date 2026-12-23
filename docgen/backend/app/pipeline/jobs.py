"""In-process background job runner with idempotent submission.

Swap for Celery/RQ/Arq when you run several API replicas; the engine already persists every transition,
so the job runner only needs to call execute_stage().
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack

from app.models import DEFAULT_TENANT
from app.pipeline.turns import Turns

log = logging.getLogger("docgen.jobs")


class JobManager:
    def __init__(self, at_once: int = 0) -> None:
        self._all = Turns(at_once) if at_once > 0 else None      # organisations take turns
        self._own: dict[str, tuple[int, Turns]] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self.turns: dict[bool, Turns] = {}     # for GAP analysis, by "the model runs on this computer"
        self.turns_lock = asyncio.Lock()

    def is_running(self, key: str) -> bool:
        t = self._tasks.get(key)
        return t is not None and not t.done()

    def busy(self, run_ids: list[str]) -> bool:
        """Any work going on for these runs (keys start with the run id)."""
        return any(key.split(":")[0] in run_ids and not t.done() for key, t in self._tasks.items())

    def of(self, tenant: str, limit: int | None) -> TenantJobs:
        return TenantJobs(self, tenant, limit)

    def submit(self, key: str, factory: Callable[[], Awaitable[None]], tenant: str = DEFAULT_TENANT, limit: int | None = None) -> bool:
        if self.is_running(key):
            return False
        task = asyncio.create_task(self._in_turn(factory, tenant, limit), name=key)
        task.add_done_callback(lambda t: self._done(key, t))
        self._tasks[key] = task
        return True

    async def _in_turn(self, factory: Callable[[], Awaitable[None]], tenant: str, limit: int | None) -> None:
        """First the limit of the organisation, then that of the installation, so nobody holds a place while waiting for another."""
        if limit and self._own.get(tenant, (0, None))[0] != limit:
            self._own[tenant] = (limit, Turns(limit))
        async with AsyncExitStack() as held:
            if limit:
                await held.enter_async_context(self._own[tenant][1].take(tenant))
            if self._all:
                await held.enter_async_context(self._all.take(tenant))
            await factory()

    async def cancel(self, key: str) -> bool:
        if not self.is_running(key):
            return False
        t = self._tasks[key]
        t.cancel()
        await asyncio.wait([t], timeout=5)
        return True

    def _done(self, key: str, task: asyncio.Task) -> None:
        if not task.cancelled() and task.exception():
            log.error("job %s crashed: %s", key, task.exception())

    async def stop(self, grace: float = 3) -> None:
        """Server stop or reload: let short work end, then cancel the rest. A step can otherwise hold the server up for
        hours. The next start marks it as interrupted, and it can be run again."""
        pending = [t for t in self._tasks.values() if not t.done()]
        if not pending:
            return
        _, late = await asyncio.wait(pending, timeout=grace)
        for t in late:
            log.warning("job %s is cancelled because the server stops", t.get_name())
            t.cancel()
        if late:
            await asyncio.wait(late, timeout=grace)


class TenantJobs:
    """The same runner, as one organisation sees it: what it starts counts for its own limit."""

    def __init__(self, jobs: JobManager, tenant: str, limit: int | None) -> None:
        self._jobs, self._tenant, self._limit = jobs, tenant, limit

    def submit(self, key: str, factory: Callable[[], Awaitable[None]]) -> bool:
        return self._jobs.submit(key, factory, self._tenant, self._limit)

    def __getattr__(self, name: str):
        return getattr(self._jobs, name)
