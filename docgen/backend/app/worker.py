"""The background worker: the loops that run on a schedule, without a web server (advanced level, P3).

    RUN_LOOPS=false uvicorn app.main:app ...     # as many web processes as needed
    python -m app.worker                         # exactly one of these

It checks the projects that are due, pulls the delivery connectors on their schedule and sends traces to Langfuse, with the
same settings and database as the web processes. Jobs it starts (a scheduled pipeline step) run in this process. It migrates the
database like a web process, so either may start first. Stop it with Ctrl+C or SIGTERM: running loops are cancelled.
"""
from __future__ import annotations

import asyncio
import logging
import signal

from app.config import settings
from app.container import build_container

log = logging.getLogger("docgen.worker")


async def main() -> None:
    from app.main import schedules      # also sets up logging with request ids
    c = build_container(settings)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    tasks = [asyncio.create_task(x) for x in schedules(c)]
    log.info("worker running %d schedule(s)", len(tasks))
    await stop.wait()
    for t in tasks:
        t.cancel()
    await c.jobs.stop()
    log.info("worker stopped")


if __name__ == "__main__":
    asyncio.run(main())
