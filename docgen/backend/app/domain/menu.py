"""The menu of a project's docs site: the order of its features, and which feature stands under which.

Both are kept with the feature master, so they hold for every run. A feature that nobody arranged comes after the arranged
ones, by name. The parent only decides where a feature is shown; documents and runs do not know it.
"""
from __future__ import annotations

from typing import Callable, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MasterFeature

MAX_LEVELS = 3


class MenuError(ValueError):
    pass


def _rank(m: MasterFeature) -> tuple:
    return (m.position is None, m.position or 0, m.name.casefold())


def ordered(masters: Iterable[MasterFeature]) -> list[MasterFeature]:
    """As in the menu: every feature is followed by the ones under it."""
    masters = list(masters)
    kids: dict[str | None, list[MasterFeature]] = {}
    known = {m.id for m in masters}
    for m in sorted(masters, key=_rank):
        kids.setdefault(m.parent_id if m.parent_id in known else None, []).append(m)
    out: list[MasterFeature] = []

    def walk(pid: str | None) -> None:
        for m in kids.get(pid, []):
            out.append(m)
            walk(m.id)
    walk(None)
    return out


def check(parents: dict[str, str | None]) -> None:
    """`parents`: feature id -> parent id, for every feature of the project."""
    for fid in parents:
        seen, at = [fid], parents[fid]
        while at is not None:
            if at in seen:
                raise MenuError("A feature cannot stand under itself or under a feature that is below it.")
            if at not in parents:
                raise MenuError("The feature to put it under is not in this project.")
            seen.append(at)
            at = parents[at]
        if len(seen) > MAX_LEVELS:
            raise MenuError(f"The menu can have {MAX_LEVELS} levels.")


def arrange(db: Session, ws_id: str, items: list[tuple[str, str | None]]) -> None:
    """Set order and parents. Features that are not named keep their parent and come last."""
    masters = {m.id: m for m in db.scalars(select(MasterFeature).where(MasterFeature.workspace_id == ws_id))}
    given = dict(items)
    if len(given) != len(items) or set(given) - set(masters):
        raise MenuError("The list of features has changed. Reload the page.")
    check({i: given.get(i, m.parent_id) for i, m in masters.items()})
    for n, (i, parent) in enumerate(items, 1):
        masters[i].parent_id, masters[i].position = parent, n
    for i in set(masters) - set(given):
        masters[i].position = None


def set_parent(db: Session, m: MasterFeature, parent_id: str | None) -> None:
    parents = dict(db.execute(select(MasterFeature.id, MasterFeature.parent_id).where(MasterFeature.workspace_id == m.workspace_id)).all())
    check({**parents, m.id: parent_id})
    if m.parent_id != parent_id:
        m.parent_id, m.position = parent_id, None      # at the end of its new place


def lift(db: Session, m: MasterFeature) -> None:
    """Before a feature is removed: the ones under it take its place."""
    for k in db.scalars(select(MasterFeature).where(MasterFeature.parent_id == m.id)):
        k.parent_id = m.parent_id
    db.flush()


def tree(masters: list[MasterFeature], has: Callable[[MasterFeature], bool]) -> list[tuple[int, MasterFeature]]:
    """(level, feature) of those that `has` accepts and of everything above them, in menu order."""
    by = {m.id: m for m in masters}
    above = lambda m: [m, *above(by[m.parent_id])] if m.parent_id in by else [m]  # noqa: E731
    keep = {x.id for m in masters if has(m) for x in above(m)}
    return [(len(above(m)) - 1, m) for m in ordered(masters) if m.id in keep]
