"""Monitoring: request counters, readiness, and the Prometheus text format (advanced level, P3).

* Requests are counted by method and status class, with their duration, in the correlation middleware (app/correlation.py).
* /api/health stays the cheap liveness check. /api/health/ready says whether this process can serve: the database answers and its
  schema is at the newest migration (503 otherwise), with the state of the model breaker, the queue, the jobs and the embeddings.
  It shows counts and yes/no only: nothing about organisations, projects or people.
* /metrics gives the same in the Prometheus text format. It is off unless METRICS_TOKEN is set, and then needs
  "Authorization: Bearer <METRICS_TOKEN>".
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict

_lock = threading.Lock()
_requests: dict[tuple[str, str], int] = defaultdict(int)
_seconds: dict[tuple[str, str], float] = defaultdict(float)
BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0)
_hist: dict[float, int] = defaultdict(int)
_count = 0
_sum = 0.0
STARTED = time.time()


def record(method: str, status: int, seconds: float) -> None:
    global _count, _sum
    key = (method.upper(), f"{status // 100}xx")
    with _lock:
        _requests[key] += 1
        _seconds[key] += seconds
        _count += 1
        _sum += seconds
        for b in BUCKETS:
            if seconds <= b:
                _hist[b] += 1


def at_head(engine) -> tuple[bool, str | None, str | None]:
    """(schema at the newest migration, revision of the database, newest revision)."""
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory

    from app.migrate import alembic_config
    head = ScriptDirectory.from_config(alembic_config(engine)).get_current_head()
    with engine.connect() as conn:
        current = MigrationContext.configure(conn).get_current_revision()
    return current == head, current, head


def readiness(c) -> tuple[bool, dict]:
    from sqlalchemy import text

    from app.assistant import embed
    from app.core import load
    checks: dict = {}
    try:
        with c.session_factory() as db:
            db.execute(text("SELECT 1"))
        checks["database"] = True
    except Exception:      # noqa: BLE001  the message may hold the address of the database: not shown
        checks["database"] = False
    try:
        ok, current, head = at_head(c.session_factory.kw["bind"]) if checks["database"] else (False, None, None)
        checks["migrations"] = {"at_head": ok, "database": current, "newest": head}
    except Exception:      # noqa: BLE001
        checks["migrations"] = {"at_head": False}
    m = load.state()
    checks["model"] = {"breaker": m["breaker"], "running": m["running"], "waiting": m["waiting"]}
    checks["jobs_running"] = sum(1 for t in c.jobs._tasks.values() if not t.done()) if hasattr(c.jobs, "_tasks") else None
    checks["embeddings"] = embed.embedder(c.settings).available
    checks["loops"] = bool(getattr(c.settings, "run_loops", True))
    checks["uptime_s"] = int(time.time() - STARTED)
    return bool(checks["database"] and checks["migrations"].get("at_head")), checks


def prometheus(c) -> str:
    ready, checks = readiness(c)
    lines = ["# HELP docgen_up 1 when this process can serve (database answers, schema at the newest migration).", "# TYPE docgen_up gauge",
             f"docgen_up {int(ready)}",
             "# HELP docgen_requests_total HTTP requests by method and status class.", "# TYPE docgen_requests_total counter"]
    with _lock:
        for (method, cls), n in sorted(_requests.items()):
            lines.append(f'docgen_requests_total{{method="{method}",status="{cls}"}} {n}')
        lines += ["# HELP docgen_request_seconds Duration of HTTP requests.", "# TYPE docgen_request_seconds histogram"]
        for b in BUCKETS:
            lines.append(f'docgen_request_seconds_bucket{{le="{b}"}} {_hist[b]}')
        lines += [f'docgen_request_seconds_bucket{{le="+Inf"}} {_count}', f"docgen_request_seconds_sum {_sum:.3f}", f"docgen_request_seconds_count {_count}"]
    model = checks["model"]
    lines += ["# HELP docgen_model_calls_running Local model calls running now.", "# TYPE docgen_model_calls_running gauge",
              f"docgen_model_calls_running {model['running']}",
              "# HELP docgen_model_calls_waiting Local model calls waiting in the queue.", "# TYPE docgen_model_calls_waiting gauge",
              f"docgen_model_calls_waiting {model['waiting']}",
              "# HELP docgen_model_breaker_open 1 while the model breaker is open (answers come from the records alone).", "# TYPE docgen_model_breaker_open gauge",
              f"docgen_model_breaker_open {int(model['breaker'] == 'open')}",
              "# HELP docgen_embeddings_available 1 when the embedding model answers.", "# TYPE docgen_embeddings_available gauge",
              f"docgen_embeddings_available {int(bool(checks['embeddings']))}",
              "# HELP docgen_uptime_seconds Seconds since this process started.", "# TYPE docgen_uptime_seconds gauge",
              f"docgen_uptime_seconds {checks['uptime_s']}"]
    if checks["jobs_running"] is not None:
        lines += ["# HELP docgen_jobs_running Background jobs (pipeline steps, publishing) running in this process.", "# TYPE docgen_jobs_running gauge",
                  f"docgen_jobs_running {checks['jobs_running']}"]
    return "\n".join(lines) + "\n"
