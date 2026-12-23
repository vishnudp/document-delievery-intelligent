"""Progress reporting for running steps.

Handlers call `ctx.progress(...)`. Each call appends a StageEvent (the activity log) and updates
StageRun.progress (the current bar). The UI receives both over Server-Sent Events, so a long Ollama call
shows "local-general is writing, 140 tokens so far" instead of a silent spinner.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from sqlalchemy.exc import OperationalError

from app.models import StageEvent, StageRun, utcnow

logger = logging.getLogger("docgen.progress")


@dataclass
class ProgressReporter:
    session_factory: object
    run_id: str
    stage_no: int
    attempt: int
    _last_tick: dict[str, float] = field(default_factory=dict)

    def emit(self, message: str, *, pct: float | None = None, level: str = "info",
             data: dict | None = None, log: bool = True) -> None:
        pct = None if pct is None else max(0.0, min(100.0, round(pct, 1)))
        try:
            self._write(message, pct, level, data, log)
        except OperationalError as e:
            # The database stayed busy (SQLite: "database is locked") longer than its timeout. A progress line is not worth
            # failing the step for, which once cost hours of writing: leave this line out and go on.
            logger.warning("progress of step %s in run %s not saved (%s): %s", self.stage_no, self.run_id, e.orig, message[:200])

    def _write(self, message: str, pct: float | None, level: str, data: dict | None, log: bool) -> None:
        with self.session_factory() as db:
            st = db.query(StageRun).filter_by(run_id=self.run_id, stage_no=self.stage_no).one()
            prev = st.progress or {}
            st.progress = {"pct": pct if pct is not None else prev.get("pct"), "message": message,
                           "level": level, "at": utcnow().isoformat()}
            if log:
                db.add(StageEvent(run_id=self.run_id, stage_no=self.stage_no, attempt=self.attempt,
                                  level=level, message=message, pct=pct, data=data or {}))
            db.commit()

    def tick(self, key: str, message: str, *, every_s: float = 1.0, pct: float | None = None) -> None:
        """Throttled, unlogged update for high-frequency signals such as streamed tokens."""
        now = time.monotonic()
        if now - self._last_tick.get(key, 0.0) < every_s:
            return
        self._last_tick[key] = now
        self.emit(message, pct=pct, log=False)
