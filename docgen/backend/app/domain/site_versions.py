"""Which version of a document the docs site shows.

The normal rule is "chosen": a document shows the version that a person chose, and nothing before that. Writing or approving a
newer version changes nothing. A project or a single feature can follow the newest version instead. For one document, the closest
choice counts: document, then feature, then project.

    Workspace.site_versions      {"mode": "chosen" | "latest" | "approved"}
    MasterFeature.site_versions  {"mode": one of these | "hidden", "documents": {document key: version id | "hidden"},
                                  "readers": {document key: version id}}

Readers and the public site never get a draft. While the chosen version is a draft, they keep the approved version that was chosen
before it ("readers"). Under the two automatic rules they get the newest approved version instead.
"""
from __future__ import annotations

from typing import Any, Iterable

APPROVED = ("approved", "published")
HIDDEN = "hidden"
CHOSEN = "chosen"
MODES = (CHOSEN, "latest", "approved")


def project_mode(ws) -> str:
    mode = (ws.site_versions or {}).get("mode")
    return mode if mode in MODES else CHOSEN


def pick(versions: Iterable[Any], project: str, own: dict | None, key: str, approved: bool):
    """The version to show, or None. `versions`: of one document, newest first, each with `id` and `status`."""
    own, versions = own or {}, list(versions)
    choice, mode = (own.get("documents") or {}).get(key), own.get("mode") or project
    if choice == HIDDEN or (mode == HIDDEN and not choice):
        return None
    rows = [v for v in versions if not approved or v.status in APPROVED]
    if fixed := next((v for v in rows if v.id == choice), None):
        return fixed
    if mode in (CHOSEN, HIDDEN):
        before = (own.get("readers") or {}).get(key)
        return next((v for v in rows if v.id == before), None)
    if approved or mode == "approved":
        rows = [v for v in rows if v.status in APPROVED]
    return rows[0] if rows else None


def pin(own: dict | None, project: str, versions: dict[str, list]) -> dict:
    """The choices that keep everything as it is shown now, for a feature that followed an automatic rule until now."""
    own = own or {}
    documents, readers = dict(own.get("documents") or {}), dict(own.get("readers") or {})
    for key, rows in versions.items():
        team, seen = pick(rows, project, own, key, False), pick(rows, project, own, key, True)
        if team:
            documents[key] = team.id
            if seen and seen.id != team.id:
                readers[key] = seen.id
    return {"mode": own.get("mode") if own.get("mode") == HIDDEN else None, "documents": documents, "readers": readers}


def choose(own: dict | None, project: str, mode: str | None, documents: dict[str, str], versions: dict[str, list]) -> dict:
    """What to store for a feature. `versions`: document key -> its versions, newest first."""
    kept = {}
    for key, choice in documents.items():
        rows = versions.get(key, [])
        if any(v.id == choice and v.status not in APPROVED for v in rows) and (seen := pick(rows, project, own, key, True)):
            kept[key] = seen.id
    return {"mode": mode, "documents": documents, "readers": kept}
