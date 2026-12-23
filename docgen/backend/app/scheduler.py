"""Optional scheduled source-change checks: every project has its own interval (MONITOR_INTERVAL_MINUTES is the default).

When a project's interval has passed, each of its runs whose step 18 is completed is checked with the same code as step
19. Changes found are stored and documents marked stale; nobody is interrupted. Duplicate changes are not recorded twice.
"""
from __future__ import annotations

import asyncio
import logging
import time

from sqlalchemy import select

from app.domain.monitor import run_check
from app.domain.project import container_for
from app.models import PipelineRun, StageRun, Tenant, Workspace

log = logging.getLogger("docgen.scheduler")


def due(container, last: dict[str, float], now: float) -> list[str]:
    """Runs to check now. `last`: when each project was last checked; a project seen for the first time starts waiting."""
    out = []
    with container.session_factory() as db:
        for ws in db.scalars(select(Workspace).join(Tenant, Tenant.id == Workspace.tenant_id).where(Workspace.archived.is_(False), Tenant.status == "active")):
            minutes = container_for(container, ws).settings.monitor_interval_minutes
            if minutes <= 0:
                last.pop(ws.id, None)
            elif now - last.setdefault(ws.id, now) >= minutes * 60:
                last[ws.id] = now
                out += db.scalars(select(StageRun.run_id).join(PipelineRun, PipelineRun.id == StageRun.run_id).where(
                    PipelineRun.workspace_id == ws.id, StageRun.stage_no == 18, StageRun.status == "completed"))
    return out


async def scan_pull_requests(container, runs: list[str]) -> None:
    """Continuous documentation: merged pull requests of the projects just checked become impact analyses and, when documents are
    affected, update proposals that wait for approval (app/docops/changes.py)."""
    from app.docops import changes
    with container.session_factory() as db:
        projects = {ws for ws in db.scalars(select(PipelineRun.workspace_id).where(PipelineRun.id.in_(runs)))} if runs else set()
    for ws in projects:
        try:
            res = await changes.scan(container, ws)
            if res["proposals"]:
                log.info("project %s: %d documentation update proposal(s)", ws, res["proposals"])
        except Exception:
            log.exception("scanning merged pull requests failed for project %s", ws)


async def monitor_loop(container) -> None:
    last: dict[str, float] = {}
    while True:
        try:
            runs = due(container, last, time.monotonic())
        except Exception:
            log.exception("reading the projects to check failed")
            runs = []
        for run_id in runs:
            if container.jobs.is_running(f"{run_id}:19"):
                continue
            try:
                res = await run_check(container, run_id)
                if res.get("relevant"):
                    log.info("run %s: %d relevant source change(s)", run_id, res["relevant"])
            except Exception:  # a failing check must not stop the loop
                log.exception("scheduled check failed for run %s", run_id)
        await scan_pull_requests(container, runs)
        await asyncio.sleep(60)
