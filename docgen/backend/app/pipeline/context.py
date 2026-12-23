from __future__ import annotations

import logging
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from sqlalchemy.exc import OperationalError

from app import correlation
from app.llm.router import WorkspaceLLMPolicy
from app.models import Feature, LLMCall
from app.pipeline.progress import ProgressReporter
from app.prompts.runner import CallRecord

if TYPE_CHECKING:
    from app.container import Container


# What the model is being asked for, for the record of each request. Every task has its own, so features at the same time do not mix.
_ABOUT: ContextVar[dict] = ContextVar("about", default={})


@contextmanager
def about(feature_id: str, doc_code: str | None = None, doc_key: str | None = None, section: str | None = None):
    """Requests made inside are recorded as work for this feature, document and section."""
    token = _ABOUT.set({"feature_id": feature_id, "doc_code": doc_code, "doc_key": doc_key, "section": section and section[:200]})
    try:
        yield
    finally:
        _ABOUT.reset(token)


class StageFailed(RuntimeError):
    """Expected, user-fixable failure. `output` is still stored so the UI can show what was checked."""

    def __init__(self, message: str, output: dict | None = None):
        super().__init__(message)
        self.output = output


@dataclass
class StageOutcome:
    output: dict[str, Any]
    warnings: list[str]
    awaiting: bool = False  # True: wait for the user to confirm or decide


@dataclass
class StageContext:
    run_id: str
    stage_no: int
    workspace: dict[str, Any]
    container: "Container"
    model_override: str | None = None
    inputs: dict[str, Any] = field(default_factory=dict)
    attempt: int = 1
    reporter: ProgressReporter | None = None

    def __post_init__(self) -> None:
        if self.reporter is None:
            self.reporter = ProgressReporter(self.container.session_factory, self.run_id, self.stage_no,
                                             self.attempt)

    @property
    def policy(self) -> WorkspaceLLMPolicy:
        return WorkspaceLLMPolicy(**(self.workspace.get("llm_policy") or {}))

    # ---- progress
    def progress(self, message: str, pct: float | None = None, level: str = "info", **data: Any) -> None:
        self.reporter.emit(message, pct=pct, level=level, data=data)

    def item(self, item_id: str, label: str, state: str, detail: str = "", pct: float | None = None,
             feature: tuple[str, str] | None = None) -> None:
        """Per-item status (queued | working | done | warning | failed) for the UI's item board.
        `feature` (id, label): the feature an item belongs to; the board shows one row per feature with its items inside."""
        level = {"done": "success", "failed": "error", "warning": "warning"}.get(state, "info")
        msg = f"{label}: {detail or {'queued': 'waiting', 'working': 'working'}.get(state, state)}"
        self.reporter.emit(msg, pct=pct, level=level,
                           data={"item": {"id": item_id, "label": label, "state": state, "detail": detail,
                                          **({"group": {"id": feature[0], "label": feature[1]}} if feature else {})}})

    def tick(self, key: str, message: str, pct: float | None = None, every_s: float = 1.0) -> None:
        self.reporter.tick(key, message, pct=pct, every_s=every_s)

    def token_meter(self, label: str, pct: float | None = None):
        """Callback for streamed LLM output: shows a live token count for `label`."""
        def on_tokens(n: int) -> None:
            self.tick(f"tokens:{label}", f"{label}: model is writing, {n} token{'s' if n != 1 else ''} so far", pct=pct)
        return on_tokens

    # ---- LLM call log (also surfaced as progress)
    def log_call(self, rec: CallRecord) -> None:
        what, u = _ABOUT.get(), rec.used
        try:
            self._save_call(rec, what, u)
        except OperationalError as e:      # the database stayed locked: the answer is good, only its record is missing
            logging.getLogger("docgen.calls").warning("call record of %s in step %s not saved: %s", rec.prompt_id, self.stage_no, e.orig)
        self._report_call(rec)

    def _save_call(self, rec: CallRecord, what, u) -> None:
        with self.container.session_factory() as db:
            f = db.get(Feature, what["feature_id"]) if what else None
            db.add(LLMCall(tenant_id=self.container.tenant_id, run_id=self.run_id, stage_no=self.stage_no, prompt_id=rec.prompt_id,
                           prompt_version=rec.prompt_version, model_alias=rec.model_alias, provider=rec.provider,
                           cache_hit=rec.cache_hit, latency_ms=rec.latency_ms, guard_ok=rec.guard_ok,
                           guard_report=rec.guard_report, model_id=rec.model_id, input_tokens=u.input, output_tokens=u.output,
                           repeated_tokens=u.repeated, cached_tokens=u.cached, tokens_from=u.source, attempt=rec.attempt, parts=u.parts,
                           correlation_id=correlation.get(), part="docs",
                           master_id=f.master_id if f else None, **what))
            db.commit()

    def _report_call(self, rec: CallRecord) -> None:
        if rec.cache_hit:
            self.progress(f"{rec.model_alias}: reused a validated answer from the cache", level="info")
        elif rec.guard_ok:
            self.progress(f"{rec.model_alias}: reply validated in {rec.latency_ms / 1000:.1f} s", level="success")
        else:
            n = len(rec.guard_report.get("errors", []))
            self.progress(f"{rec.model_alias}: reply rejected by the validator ({n} problem{'s' if n != 1 else ''}); "
                          "asking for a corrected reply", level="warning",
                          errors=rec.guard_report.get("errors", [])[:5])
