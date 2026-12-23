"""What the pipeline insights share: their settings and a few small helpers (app/delivery/intel/pipeline.py)."""
from __future__ import annotations

import base64
import json
from datetime import date, datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import config

_L = ("platform", "tenant", "business_unit", "project")
GROUP = "Engineering"

config.register(config.Key("cicd.production_environments", "Environments that count as production (DORA figures)", "list",
                           ["production", "prod", "prd", "live"], _L, GROUP,
                           help="Deployments to these environments count for deployment frequency, lead time, change failure rate and time to restore."))
config.register(config.Key("cicd.default_branches", "Main branches (a broken build there stops everyone)", "list", ["main", "master", "develop", "trunk"], _L, GROUP))
config.register(config.Key("security.sla_days", "Days to fix a security finding, by severity", "map", {"critical": 7, "high": 30, "medium": 90, "low": 180}, _L, GROUP,
                           help="Counted from the day the finding was found. An open finding older than this is overdue."))
config.register(config.Key("security.gate", "Security gate: the most findings allowed", "map", {"open_critical": 0, "overdue_high": 0}, _L, GROUP,
                           help="Names: open_<severity> (open findings of that severity) and overdue_<severity> (open and past the days to fix), "
                                "each with the most allowed. The default: no open critical finding and no overdue high one."))

SEVERITIES = ("critical", "high", "medium", "low")
SEV_ORDER = {s: i for i, s in enumerate(SEVERITIES)}


class _Settings:
    """Module checks from hooks, which have no container: the installation switch is assumed on (it is checked on every request)."""
    delivery_intelligence = True


def module_on(db: Session, tenant_id: str, project_id: str, key: str) -> bool:
    from app.delivery import modules
    return modules.state(db, _Settings(), tenant_id, project_id, key).on


def aware(x: datetime | None) -> datetime | None:
    return None if x is None else x if x.tzinfo else x.replace(tzinfo=timezone.utc)


def parse_time(v) -> datetime | None:
    """An ISO time (2026-12-01T10:00:00Z), a date, or milliseconds since 1970 (Jenkins)."""
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return aware(v)
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day, tzinfo=timezone.utc)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return datetime.fromtimestamp(v / 1000 if v > 10**11 else v, tz=timezone.utc)
    try:
        return aware(datetime.fromisoformat(str(v).strip().replace("Z", "+00:00")))
    except ValueError:
        return None


def severity(v) -> str:
    t = str(v or "").strip().lower()
    return {"critical": "critical", "high": "high", "important": "high", "error": "high", "medium": "medium", "moderate": "medium",
            "warning": "medium", "low": "low", "info": "low", "informational": "low", "note": "low", "negligible": "low", "unknown": "low",
            "none": "low"}.get(t, "medium" if t else "low")


def read_json(content_base64: str):
    try:
        raw = base64.b64decode(content_base64, validate=True)
    except ValueError as e:
        raise HTTPException(422, "The file could not be read.") from e
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise HTTPException(422, f"This is not a JSON file: {e}") from e


def production(db: Session, tenant_id: str, project_id: str) -> set[str]:
    """Names of the production environments: the setting, and environments of kind production (Environment management)."""
    from app.delivery.models import DiEnvironment
    names = {x.lower() for x in config.value(db, tenant_id, project_id, "cicd.production_environments") or []}
    names |= {n.lower() for n in db.scalars(select(DiEnvironment.name).where(DiEnvironment.project_id == project_id, DiEnvironment.kind == "production"))}
    return names


def percentile(xs: list[float], p: float) -> float | None:
    """Nearest-rank percentile."""
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    import math
    return round(xs[max(0, math.ceil(p * len(xs)) - 1)], 2)
