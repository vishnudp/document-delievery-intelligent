"""Which sizing table applies to an item: its team's, else its kind's, else the project's.

The project's table (setting estimation.tshirt_hours) is the default. A kind of work can have its own table (setting
estimation.tshirt_hours_by_kind, e.g. bugs are smaller than stories of the same size), and so can a team (setting
estimation.tshirt_hours_by_team; a person's team is set in Team). A table may name only some sizes: a size it does not name
comes from the next table. The team of an item is the team of its assignee.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import config
from app.delivery.models import DiPerson

config.register(config.Key("estimation.tshirt_hours_by_kind", "Hours per T-shirt size for a kind of work", "tables", {},
                           ("platform", "tenant", "business_unit", "project"), "Estimation",
                           help="Only where a kind differs from the project's table, e.g. bug: XS=2, S=4, M=8; spike: S=4, M=8. "
                                "Sizes not named come from the project's table."))
config.register(config.Key("estimation.tshirt_hours_by_team", "Hours per T-shirt size for a team", "tables", {},
                           ("platform", "tenant", "business_unit", "project"), "Estimation",
                           help="Only where a team differs, e.g. Payments: M=20, L=48. The team of an item is the team of its assignee "
                                "(Team tab). A team's table comes before a kind's table."))


@dataclass
class Sizer:
    default: dict[str, float]
    by_kind: dict[str, dict[str, float]] = field(default_factory=dict)
    by_team: dict[str, dict[str, float]] = field(default_factory=dict)
    team_of: dict[str, str] = field(default_factory=dict)       # person -> team

    def table(self, kind: str | None, assignee: str | None) -> tuple[str, dict[str, float]]:
        """(name of the table, the table with the sizes it does not name filled in from the ones below it)."""
        team = self.team_of.get(assignee or "", "")
        out, name = dict(self.default), "project"
        if kind and (k := self.by_kind.get(kind)):
            out.update(k)
            name = f"kind {kind}"
        if team and (t := self.by_team.get(team)):
            out.update(t)
            name = f"team {team}"
        return name, out

    def hours(self, size: str | None, kind: str | None = None, assignee: str | None = None) -> tuple[float | None, str]:
        """(hours of the size, which table they came from: "team X", "kind Y" or "project")."""
        if not size:
            return None, ""
        _, t = self.table(kind, assignee)
        return (t[size], self._origin(size, kind, assignee)) if size in t else (None, "")

    def _origin(self, size: str, kind: str | None, assignee: str | None) -> str:
        team = self.team_of.get(assignee or "", "")
        if team and size in self.by_team.get(team, {}):
            return f"team {team}"
        if kind and size in self.by_kind.get(kind, {}):
            return f"kind {kind}"
        return "project"


def sizer(db: Session, tenant_id: str, project_id: str) -> Sizer:
    return Sizer(default=config.value(db, tenant_id, project_id, "estimation.tshirt_hours") or {},
                 by_kind=config.value(db, tenant_id, project_id, "estimation.tshirt_hours_by_kind") or {},
                 by_team=config.value(db, tenant_id, project_id, "estimation.tshirt_hours_by_team") or {},
                 team_of={p.person: p.team for p in db.scalars(select(DiPerson).where(DiPerson.project_id == project_id)) if p.team})
