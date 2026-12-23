"""Two-way sync (advanced level): changes made in the hub are written back to Jira or Azure DevOps, only after a person approved them.

* What changed: for each item that came from Jira or Azure DevOps, its fields now are compared with what the last pull brought
  (the newest source link). Only the fields of the setting sync.write_back_fields count: title, status, estimate, remaining, points.
* Proposing (action sync.write_back, always approved by a person) lists every change, from → to, per item. Nothing is written yet.
* After the approval the decide route sends the changes (app/delivery/api.py): Jira through jira.update_issue (status by its
  transition), Azure DevOps through azdo.update_item. Each item gets the result in custom["write_back"]; a source link is added with
  the values written, so the same change is not offered again. A failed item can be sent again (retry) without a new approval.
* An item changed after the proposal is left out (its revision is checked), so what is written is always what was approved.

Off until switched on (setting sync.write_back): reading stays the default.
"""
from __future__ import annotations

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import config, governance
from app.delivery.models import DiSource, DiSourceLink, DiWorkItem, utcnow
from app.pipeline.engine import audit

_L = ("platform", "tenant", "business_unit", "project")
config.register(config.Key("sync.write_back", "Write approved changes back to Jira and Azure DevOps", "bool", False, _L, "Sync",
                           help="Off: the hub only reads. On: changes made in the hub can be proposed for writing back; each needs an approval."))
config.register(config.Key("sync.write_back_fields", "Fields written back", "list", ["title", "status", "estimate_hours", "remaining_hours", "story_points"], _L,
                           "Sync", help="Of title, status, estimate_hours, remaining_hours, story_points."))
config.register(config.Key("sync.jira_points_field", "Jira field of story points", "str", "customfield_10016", _L, "Sync",
                           help="The id of the story points field in your Jira (Jira settings, Issues, Custom fields)."))

FIELDS = ("title", "status", "estimate_hours", "remaining_hours", "story_points")
SYSTEMS = ("jira", "azure_devops")
JIRA_STATUS = {"todo": "To Do", "in_progress": "In Progress", "in_review": "In Review", "qa": "QA", "uat": "UAT", "done": "Done",
               "blocked": "Blocked", "cancelled": "Cancelled"}
AZDO_STATUS = {"todo": "New", "in_progress": "Active", "in_review": "Resolved", "qa": "Resolved", "uat": "Resolved", "done": "Closed",
               "blocked": "Active", "cancelled": "Removed"}


def _source(db: Session, item: DiWorkItem) -> DiSource | None:
    if not (item.source_system or "").startswith("sheet:"):
        return None
    s = db.get(DiSource, item.source_system.split(":", 1)[1])
    return s if s is not None and s.kind in SYSTEMS and s.project_id == item.project_id else None


def _same(a, b) -> bool:
    if isinstance(a, (int, float)) or isinstance(b, (int, float)):
        try:
            return a is not None and b is not None and abs(float(a) - float(b)) < 1e-6 or (a in (None, "") and b in (None, ""))
        except (TypeError, ValueError):
            return False
    return (a or "") == (b or "")


def changes_of(db: Session, item: DiWorkItem, fields: list[str]) -> dict:
    link = db.scalar(select(DiSourceLink).where(DiSourceLink.entity == "work_item", DiSourceLink.entity_id == item.id)
                     .order_by(DiSourceLink.synced_at.desc()).limit(1))
    last = (link.normalised if link else {}) or {}
    out = {}
    for f in fields:
        if f in FIELDS and not _same(getattr(item, f), last.get(f)):        # Jira and Azure DevOps map all of them; empty in the pull: not in last
            out[f] = {"from": last.get(f), "to": getattr(item, f)}
    return out


def pending(db: Session, tenant_id: str, project_id: str) -> list[dict]:
    fields = config.value(db, tenant_id, project_id, "sync.write_back_fields")
    out = []
    for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.archived.is_(False),
                                                 DiWorkItem.source_system.like("sheet:%")).order_by(DiWorkItem.key)):
        s = _source(db, i)
        if s is None:
            continue
        ch = changes_of(db, i, fields)
        if ch:
            out.append({"item_id": i.id, "key": i.key, "title": i.title, "system": s.kind, "source": s.name, "source_key": i.source_id,
                        "revision": i.revision, "changes": ch, "last_write": (i.custom or {}).get("write_back")})
    return out


class WriteBack(BaseModel):
    items: list[dict] = Field(min_length=1, max_length=200)


class ProposeIn(BaseModel):
    item_ids: list[str] = Field(min_length=1, max_length=200)


def propose(db: Session, tenant_id: str, project_id: str, actor: str, body: ProposeIn):
    if not config.value(db, tenant_id, project_id, "sync.write_back"):
        raise HTTPException(409, "Writing back is off for this project (setting sync.write_back). The hub only reads.")
    want = set(body.item_ids)
    rows = [r for r in pending(db, tenant_id, project_id) if r["item_id"] in want]
    if not rows:
        raise HTTPException(422, "None of these items has a change to write back.")
    systems = sorted({r["system"] for r in rows})
    return governance.propose(db, tenant_id, project_id, "sync.write_back",
                              {"items": [{k: r[k] for k in ("item_id", "key", "system", "source_key", "revision", "changes")} for r in rows]}, actor=actor,
                              title=f"Write {len(rows)} item change(s) back to {' and '.join(s.replace('_', ' ').title() for s in systems)}",
                              summary="Each change is written to the source system after approval. Items changed after this proposal are left out.",
                              evidence=[{"ref": f"work_item:{r['item_id']}", "text": f"{r['key']} ({r['source_key']}): " + "; ".join(
                                  f"{f} {v['from']} → {v['to']}" for f, v in r["changes"].items())} for r in rows[:30]], risk="high")


def _execute(ctx: governance.Context, payload: dict) -> dict:
    """Checks every item and queues it; the writing itself is asynchronous (send_queued), right after the approval."""
    queued, skipped = [], []
    for x in payload["items"]:
        i = ctx.db.get(DiWorkItem, x.get("item_id"))
        if i is None or i.project_id != ctx.project_id:
            skipped.append({"key": x.get("key"), "why": "gone"})
            continue
        if i.revision != x.get("revision"):
            skipped.append({"key": i.key, "why": "changed after the proposal"})
            continue
        i.custom = {**(i.custom or {}), "write_back": {"state": "queued", "decision": ctx.decision_id, "at": utcnow().isoformat(), "changes": x["changes"]}}
        queued.append(i.key)
    if not queued:
        raise governance.Stale("Every item changed or is gone since the proposal. Propose again.")
    return {"queued": queued, "skipped": skipped}


governance.register(governance.Action("sync.write_back", "Write changes back to Jira or Azure DevOps", "ticketing", "delivery_approve", WriteBack, _execute,
                                      risk="high", always_approval=True, allow_auto=False))


def _jira_args(db: Session, i: DiWorkItem, changes: dict) -> dict:
    fields: dict = {}
    if "title" in changes:
        fields["summary"] = i.title
    tt = {}
    if "estimate_hours" in changes and i.estimate_hours is not None:
        tt["originalEstimate"] = f"{i.estimate_hours:g}h"
    if "remaining_hours" in changes and i.remaining_hours is not None:
        tt["remainingEstimate"] = f"{i.remaining_hours:g}h"
    if tt:
        fields["timetracking"] = tt
    if "story_points" in changes:
        fields[config.value(db, i.tenant_id, i.project_id, "sync.jira_points_field")] = i.story_points
    args = {"key": i.source_id, "fields": fields}
    if "status" in changes:
        args["status"] = JIRA_STATUS.get(i.status, i.status_raw or i.status)
    return args


def _azdo_args(s: DiSource, i: DiWorkItem, changes: dict) -> dict:
    project = ((s.defaults or {}).get("connector") or {}).get("project")
    if not project:
        raise ValueError("the Azure DevOps connector has no project")
    num = int(str(i.source_id or "").split("-")[-1])
    f = {}
    if "title" in changes:
        f["System.Title"] = i.title
    if "status" in changes:
        f["System.State"] = AZDO_STATUS.get(i.status, i.status_raw or "Active")
    if "estimate_hours" in changes and i.estimate_hours is not None:
        f["Microsoft.VSTS.Scheduling.OriginalEstimate"] = i.estimate_hours
    if "remaining_hours" in changes and i.remaining_hours is not None:
        f["Microsoft.VSTS.Scheduling.RemainingWork"] = i.remaining_hours
    if "story_points" in changes and i.story_points is not None:
        f["Microsoft.VSTS.Scheduling.StoryPoints"] = i.story_points
    return {"project": project, "id": num, "fields": f}


async def send_queued(db: Session, c, tenant_id: str, project_id: str, decision_id: str | None = None) -> dict:
    """Write every queued item (of one decision, or every queued and failed one on a retry). Never raises for one item."""
    written, failed = [], []
    for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.source_system.like("sheet:%"))):
        wb = (i.custom or {}).get("write_back") or {}
        if wb.get("state") not in ("queued", "failed") or (decision_id and wb.get("decision") != decision_id):
            continue
        s = _source(db, i)
        try:
            if s is None:
                raise ValueError("the source of this item is gone")
            tool, args = ("jira.update_issue", _jira_args(db, i, wb["changes"])) if s.kind == "jira" else ("azdo.update_item", _azdo_args(s, i, wb["changes"]))
            r = await c.tools.call(tool, args, allowed={tool}, allow_write=True)
            if not r.ok:
                raise ValueError(r.error or "refused")
            wb = {**wb, "state": "written", "written_at": utcnow().isoformat(), "mock": bool(r.mock)}
            link = db.scalar(select(DiSourceLink).where(DiSourceLink.entity == "work_item", DiSourceLink.entity_id == i.id)
                             .order_by(DiSourceLink.synced_at.desc()).limit(1))
            values = {**((link.normalised if link else {}) or {}), **{f: getattr(i, f) for f in wb["changes"]}}
            db.add(DiSourceLink(tenant_id=i.tenant_id, project_id=i.project_id, entity="work_item", entity_id=i.id, source_system=i.source_system,
                                source_record_id=i.source_id, source_file="write-back", original={}, normalised=values, synced_at=utcnow()))
            written.append(i.key)
        except Exception as e:  # noqa: BLE001  one failing item must not stop the others
            wb = {**wb, "state": "failed", "error": str(getattr(e, "detail", e))[:300], "failed_at": utcnow().isoformat()}
            failed.append({"key": i.key, "error": wb["error"]})
        i.custom = {**(i.custom or {}), "write_back": wb}
    db.flush()
    if written or failed:
        audit(db, "di.sync.written_back", tenant_id=tenant_id, workspace_id=project_id, actor="register", decision=decision_id, written=written, failed=failed)
    return {"written": written, "failed": failed}
