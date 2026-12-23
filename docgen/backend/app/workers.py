"""Concurrency primitives.

* CPU-bound work (document parsing, OCR post-processing, hashing large repos, diffing) -> process pool.
* IO-bound work (LLM calls, Jira/Confluence/Git HTTP) -> asyncio with a bounded semaphore.
* Per-item isolation: one feature failing never cancels the others (map_isolated).

Functions sent to the process pool must be top-level and picklable.
"""
from __future__ import annotations

import asyncio
import multiprocessing as mp
from collections.abc import Awaitable, Callable, Iterable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
from typing import Any, TypeVar

T = TypeVar("T")
R = TypeVar("R")


@dataclass
class ItemResult:
    item: Any
    ok: bool
    value: Any = None
    error: str | None = None


class WorkerPool:
    def __init__(self, process_workers: int = 4, io_concurrency: int = 8):
        self._process_workers = max(1, process_workers)
        self._io_concurrency = max(1, io_concurrency)
        self._proc: ProcessPoolExecutor | None = None

    def _pool(self) -> ProcessPoolExecutor:
        if self._proc is None:
            self._proc = ProcessPoolExecutor(max_workers=self._process_workers, mp_context=mp.get_context("spawn"))
        return self._proc

    async def run_cpu(self, fn: Callable[..., R], *args: Any, **kwargs: Any) -> R:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._pool(), partial(fn, *args, **kwargs))

    async def gather_io(self, coros: Iterable[Awaitable[T]]) -> list[T | BaseException]:
        sem = asyncio.Semaphore(self._io_concurrency)

        async def bounded(c: Awaitable[T]) -> T:
            async with sem:
                return await c

        return await asyncio.gather(*(bounded(c) for c in coros), return_exceptions=True)

    async def map_isolated(self, items: Iterable[T], fn: Callable[[T], Awaitable[R]]) -> list[ItemResult]:
        items = list(items)
        results = await self.gather_io(fn(i) for i in items)
        out: list[ItemResult] = []
        for item, res in zip(items, results):
            if isinstance(res, BaseException):
                out.append(ItemResult(item=item, ok=False, error=f"{type(res).__name__}: {res}"))
            else:
                out.append(ItemResult(item=item, ok=True, value=res))
        return out

    def shutdown(self) -> None:
        if self._proc is not None:
            self._proc.shutdown(wait=False, cancel_futures=True)
            self._proc = None
