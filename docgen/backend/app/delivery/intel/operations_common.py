"""What the operations insights share: their settings, the environments of a project in promotion order, versions, times.

Environments come from the table di_environments when the project has added them, otherwise from the setting qa.environments (the
names deployments use), with a kind and an order of promotion guessed from the name. Nothing here writes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import config
from app.delivery.models import DiEnvironment

_L = ("platform", "tenant", "business_unit", "project")
config.register(config.Key("environments.stale_days", "An environment is stale after this many days without a deployment", "int", 14, _L,
                           "Environments", minimum=1, maximum=365))
config.register(config.Key("environments.drift_days", "A version waiting longer than this to reach the next environment is long drift", "int", 7, _L,
                           "Environments", minimum=1, maximum=365,
                           help="Days since the earlier environment got a version that the next one still does not have."))
config.register(config.Key("monitoring.slo", "Production targets per service", "map", {"availability": 0.995, "p95_ms": 800, "error_rate": 0.01}, _L,
                           "Production monitoring",
                           help="availability: least share of time up (0.995 = 99.5%); p95_ms: most 95th percentile response time in milliseconds; "
                                "error_rate: most share of requests that fail (0.01 = 1%)."))
config.register(config.Key("root_cause.window_hours", "Deployments this many hours before an incident are suspects", "int", 48, _L,
                           "Root cause", minimum=1, maximum=720, help="The closer a deployment is to the start of the incident, the higher it scores."))

KINDS = ("dev", "qa", "uat", "staging", "production", "other")
RANK = {"dev": 10, "qa": 20, "uat": 30, "staging": 40, "production": 50}
OPEN_INCIDENT = ("open", "investigating")
SEVERITIES = ("sev1", "sev2", "sev3", "sev4")


def guess_kind(name: str) -> str:
    n = name.lower()
    if re.search(r"pre-?prod|stag", n):
        return "staging"
    if re.search(r"prod|live", n):
        return "production"
    if re.search(r"uat|accept", n):
        return "uat"
    if re.search(r"qa|test|\bsit\b", n):
        return "qa"
    if re.search(r"dev|local|sandbox", n):
        return "dev"
    return "other"


def guess_position(name: str, index: int = 0) -> int:
    """The order of promotion: dev, QA, UAT, staging, production; any other in the order of the setting, after QA."""
    return RANK.get(guess_kind(name), 25 + index)


@dataclass
class Env:
    name: str
    kind: str
    position: int
    row: DiEnvironment | None = None       # None: only named in the settings, not added yet


def names(db: Session, tenant_id: str, project_id: str) -> list[str]:
    return list(config.value(db, tenant_id, project_id, "qa.environments") or [])


def environments(db: Session, tenant_id: str, project_id: str) -> list[Env]:
    """The project's environments in promotion order: the added ones, else the names of the setting qa.environments."""
    rows = list(db.scalars(select(DiEnvironment).where(DiEnvironment.project_id == project_id)))
    if rows:
        out = [Env(r.name, r.kind, r.position, r) for r in rows]
    else:
        out = [Env(n, guess_kind(n), guess_position(n, i)) for i, n in enumerate(names(db, tenant_id, project_id))]
    return sorted(out, key=lambda e: (e.position, e.name))


def production_names(envs: list[Env]) -> set[str]:
    got = {e.name for e in envs if e.kind == "production"}
    return got or {"production"}


def aware(x: datetime | None) -> datetime | None:
    return None if x is None else x if x.tzinfo else x.replace(tzinfo=timezone.utc)


def iso(x: datetime | None) -> str | None:
    return aware(x).isoformat(timespec="minutes") if x else None


def parse_time(v) -> datetime | None:
    """2026-12-02 09:00:00, 2026-12-02T09:00:00Z or 2026-12-02T09:00:00.123+00:00 → an aware datetime (UTC when no zone)."""
    if not v:
        return None
    if isinstance(v, datetime):
        return aware(v)
    s = str(v).strip().replace("Z", "+00:00")
    try:
        return aware(datetime.fromisoformat(s.replace(" ", "T", 1) if "T" not in s else s))
    except ValueError:
        return None


def version_key(v: str) -> tuple[int, ...] | None:
    """2.4.1, v2.4.1, release-2.4 → (2, 4, 1); None when the version has no number to compare."""
    nums = re.findall(r"\d+", v or "")
    return tuple(int(n) for n in nums[:4]) if nums else None


WORD = re.compile(r"[a-z][a-z0-9]{3,}")
COMMON = {"with", "from", "when", "that", "this", "error", "errors", "failed", "fails", "failure", "issue", "page", "service", "after", "into", "does"}


def words(text: str) -> set[str]:
    return {w for w in WORD.findall((text or "").lower()) if w not in COMMON}
