"""Design links: Figma frames and Miro board items linked to the stories and requirements they name (tools in app/tools/design.py).

Two connectors, "figma" (setting file: the key in the file's address) and "miro" (setting board: the board id), read the design items.
An item that names a work item key (DDMD-12) or a requirement id (REQ-PAY-F-003) in its name or text becomes a link of that work item:
a DiSourceLink with source_system "figma" or "miro", the item's id, name and address. A requirement id is followed to the story made from
it (custom req_id). Pulling again updates the links and removes those whose item no longer names the key. Nothing else changes: no work
item is created or edited, and nothing is written to Figma or Miro.

The links are shown in the work item's view (GET /items/{id}/designs) and in the traceability hub.
"""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import connectors
from app.delivery.models import DiSourceLink, DiWorkItem, utcnow

KEY = re.compile(r"\b([A-Z][A-Z0-9_]{1,19}-\d{1,7})\b")
REQ = re.compile(r"\b(REQ-[A-Z0-9]+(?:-[A-Z0-9]+)*-\d{1,5})\b")
SYSTEMS = ("figma", "miro")


def links_of(db: Session, project_id: str, item_id: str) -> list[dict]:
    rows = db.scalars(select(DiSourceLink).where(DiSourceLink.project_id == project_id, DiSourceLink.entity == "work_item",
                                                 DiSourceLink.entity_id == item_id, DiSourceLink.source_system.in_(SYSTEMS)))
    return [{"tool": r.source_system, "id": r.source_record_id, **(r.original or {})} for r in rows]


def apply_design(db: Session, tenant_id: str, project_id: str, actor: str, source, data: dict, mock: bool) -> dict:
    tool = source.kind if source is not None else "figma"
    items = {i.key.upper(): i for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.archived.is_(False)))}
    by_req = {str((i.custom or {}).get("req_id") or "").upper(): i for i in items.values() if (i.custom or {}).get("req_id")}
    f = data.get("file") or {}
    wanted: dict[tuple[str, str], dict] = {}
    unmatched = 0
    for x in data.get("items") or []:
        text = f"{x.get('name', '')} {x.get('text', '')}"
        hits = [items[k] for k in KEY.findall(text) if k in items] + [by_req[r] for r in REQ.findall(text) if r in by_req]
        if not hits:
            unmatched += 1
        for it in hits:
            wanted[(it.id, str(x.get("id")))] = {"name": str(x.get("name") or "")[:300], "url": str(x.get("url") or "")[:500],
                                                 "updated": x.get("updated") or "", "file": str(f.get("name") or "")[:200], "file_url": str(f.get("url") or "")[:500]}
    have = {(r.entity_id, r.source_record_id): r for r in db.scalars(select(DiSourceLink).where(
        DiSourceLink.project_id == project_id, DiSourceLink.source_system == tool, DiSourceLink.source_file == str(f.get("id") or "")))}
    added = updated = 0
    for (item_id, rid), info in wanted.items():
        r = have.pop((item_id, rid), None)
        if r is None:
            db.add(DiSourceLink(tenant_id=tenant_id, project_id=project_id, entity="work_item", entity_id=item_id, source_system=tool,
                                source_record_id=rid, source_file=str(f.get("id") or "")[:300], original=info, normalised={}))
            added += 1
        elif r.original != info:
            r.original, r.synced_at = info, utcnow()
            updated += 1
    for r in have.values():          # the item no longer names the key, or is gone
        db.delete(r)
    db.flush()
    name = "Figma" if tool == "figma" else "Miro"
    return {"links": {"added": added, "updated": updated, "removed": len(have), "unmatched": unmatched},
            "summary": f"{name}: {len(wanted)} link(s) to stories ({added} new, {updated} changed, {len(have)} removed); "
                       f"{unmatched} item(s) name no story or requirement."}


HINT = ("Each {what} that names a story key (DDMD-12) or a requirement id (REQ-PAY-F-003) is linked to that story, shown with the item "
        "and in the traceability hub. Pulling again updates the links. Read only: nothing is changed in {tool} or in the work items.")

connectors.register_kind(connectors.Kind(
    kind="figma", title="Figma (design frames)", tool="figma.frames", needs=("file",), brings="design links",
    args=lambda cfg: {"file": re.sub(r".*/(?:file|design)/([A-Za-z0-9]+).*", r"\1", cfg["file"].strip())},
    count=lambda d: len(d.get("items") or []), apply=apply_design, integration="figma", hint=HINT.format(what="frame", tool="Figma"),
    fields={"file": "The Figma file's address or its key, for example https://www.figma.com/design/AbC123…/Screens"}))
connectors.register_kind(connectors.Kind(
    kind="miro", title="Miro (board items)", tool="miro.items", needs=("board",), brings="design links",
    args=lambda cfg: {"board": re.sub(r".*/board/([A-Za-z0-9_=\-]+).*", r"\1", cfg["board"].strip())},
    count=lambda d: len(d.get("items") or []), apply=apply_design, integration="miro", hint=HINT.format(what="board item", tool="Miro"),
    fields={"board": "The Miro board's address or its id, for example https://miro.com/app/board/uXjV…=/"}))
