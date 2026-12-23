"""From approved requirements to the Delivery backlog, and how well the two are traced.

Summary (read only): the latest requirements runs of a project with their documents (BRD, PRD, FRS ...), Gate B and requirement counts, and
the coverage of the latest requirements run whose Gate B is approved: which accepted requirements have a work item in Delivery (custom
req_id, or a source link of source_system "requirements") and which open stories are traced to no requirement.

"Accepted" means: in the requirement baseline approved at Gate B and not rejected by the reviewer. Rule-based; no model is used.

Backlog proposal (action requirements.to_backlog): one epic per feature (reused when Delivery has an epic with the feature's Jira key in
custom.feature_jira_key, or the same title), one story per accepted requirement of the chosen types (default functional). A requirement that
already has a work item is skipped, so proposing again only adds what is new. Nothing is created before a person with "Approve delivery
decisions" (delivery_approve) approves it, and not the person who proposed it (governance.self_approval). On approval the items are created
with work.create_item, linked with DiSourceLink (source_system "requirements", source_record_id = req_id) and audited. When the approved
requirements of the run changed after the proposal (another Gate B approval), the decision fails as stale and nothing is created.
"""
from __future__ import annotations

import re
from collections import Counter

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import governance, work
from app.delivery.models import DiSourceLink, DiWorkItem
from app.domain.baselines import approved
from app.models import DocumentVersion, Feature, PipelineRun, Requirement, Workspace
from app.pipeline import engine
from app.pipeline.engine import audit
from app.pipeline.stages import step_label

ACTION = "requirements.to_backlog"
SOURCE = "requirements"
TYPES = ("business", "functional", "non_functional", "constraint")
DONE = ("done", "cancelled")


# ============================================================================ reading

def _label(db: Session, run: PipelineRun) -> str:
    names = [n or "" for n in db.scalars(select(Feature.name).where(Feature.run_id == run.id, Feature.action.in_(("create", "update")))
                                         .order_by(Feature.position))]
    if not names:
        return "Requirements run (no features yet)"
    return f"Requirements: {names[0]}" + (f" and {len(names) - 1} more" if len(names) > 1 else "")


def gate_b(db: Session, run_id: str):
    """The approved requirement baseline of the run, when step 10 is finished; else None."""
    b = approved(db, run_id, "requirement")
    return b if b is not None and engine.get_stage(db, run_id, 10).status == "completed" else None


def accepted(snapshot: dict) -> list[dict]:
    """The requirements of an approved baseline, each with its feature: rejected ones are not in it."""
    out = []
    for f in snapshot.get("features", []):
        for r in f.get("requirements", []):
            if r.get("status") != "rejected":
                out.append({**r, "feature_id": f["feature_id"], "feature": f.get("label") or ""})
    return out


def traced(db: Session, project_id: str) -> dict[str, DiWorkItem]:
    """req_id → its work item in Delivery (custom req_id, else a source link of the requirements)."""
    items = {i.id: i for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.archived.is_(False)))}
    out: dict[str, DiWorkItem] = {}
    for i in items.values():
        rid = (i.custom or {}).get("req_id")
        if isinstance(rid, str) and rid.strip():
            out.setdefault(rid.strip(), i)
    for link in db.scalars(select(DiSourceLink).where(DiSourceLink.project_id == project_id, DiSourceLink.entity == "work_item",
                                                      DiSourceLink.source_system == SOURCE)):
        if link.source_record_id and link.entity_id in items:
            out.setdefault(link.source_record_id, items[link.entity_id])
    return out


def _stage_now(run: PipelineRun) -> dict | None:
    st = next((s for s in sorted(run.stages, key=lambda s: s.stage_no) if s.status != "completed"), None)
    if st is None:
        return None
    shown, title = step_label(run.kind or "documentation", st.stage_no)
    return {"stage_no": st.stage_no, "shown_no": shown, "title": title, "status": st.status}


def run_view(db: Session, run: PipelineRun) -> dict:
    b = gate_b(db, run.id)
    reqs = list(db.scalars(select(Requirement).where(Requirement.run_id == run.id)))
    ok = accepted(b.snapshot) if b is not None else [{"type": r.type} for r in reqs if r.status == "accepted"]
    docs = [v for v in db.scalars(select(DocumentVersion).where(DocumentVersion.run_id == run.id, DocumentVersion.is_latest.is_(True))
                                  .order_by(DocumentVersion.code))]
    return {"id": run.id, "name": _label(db, run), "label": _label(db, run), "kind": run.kind, "status": run.status, "created_at": run.created_at.isoformat(),
            "current_stage": _stage_now(run), "gate_b_approved": b is not None, "gate_b_baseline_id": b.id if b else None,
            "documents": [{"id": v.id, "code": v.code, "title": v.title, "status": v.status, "approved": v.status in ("approved", "published"),
                           "version": v.version, "feature_id": v.feature_id, "run_id": v.run_id} for v in docs],
            "requirements": {"total": len(reqs), "accepted": len(ok), "rejected": sum(1 for r in reqs if r.status == "rejected"),
                             "by_type": dict(Counter(r["type"] for r in ok))}}


def summary(db: Session, project_id: str, limit: int = 10) -> dict:
    runs = list(db.scalars(select(PipelineRun).where(PipelineRun.workspace_id == project_id, PipelineRun.kind == engine.REQUIREMENTS)
                           .order_by(PipelineRun.created_at.desc()).limit(limit)))
    views = [run_view(db, r) for r in runs]
    base_run = next((r for r in runs if gate_b(db, r.id) is not None), None)
    have = traced(db, project_id)
    coverage: dict = {"run_id": None, "requirements": 0, "with_story": 0, "without_story": [], "stories_without_requirement": [],
                      "formula": "with story = accepted requirements of the latest requirements run approved at Gate B that a work item in Delivery "
                                 "names (custom req_id, or a source link of the requirements)"}
    if base_run is not None:
        reqs = accepted(gate_b(db, base_run.id).snapshot)
        coverage.update(run_id=base_run.id, requirements=len(reqs), with_story=sum(1 for r in reqs if r["req_id"] in have),
                        without_story=[{"req_id": r["req_id"], "statement": r["statement"], "type": r["type"], "feature": r["feature"]}
                                       for r in reqs if r["req_id"] not in have])
    linked = {i.id for i in have.values()}
    open_stories = db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.kind == "story",
                                                       DiWorkItem.archived.is_(False), DiWorkItem.status.not_in(DONE)).order_by(DiWorkItem.key))
    coverage["stories_without_requirement"] = [{"id": i.id, "key": i.key, "title": i.title, "status": i.status}
                                               for i in open_stories if i.id not in linked][:50]
    return {"runs": views, "coverage": coverage}


# ============================================================================ the proposal

class BacklogIn(BaseModel):
    feature_ids: list[str] | None = Field(default=None, max_length=500)
    include_types: list[str] = Field(default_factory=lambda: ["functional"], min_length=1, max_length=4)
    note: str = Field(default="", max_length=4000)


class EpicP(BaseModel):
    feature_id: str = Field(max_length=36)
    title: str = Field(min_length=1, max_length=500)
    feature_jira_key: str = Field(default="", max_length=60)
    existing_id: str | None = Field(default=None, max_length=36)
    existing_key: str | None = Field(default=None, max_length=60)


class StoryP(BaseModel):
    req_id: str = Field(min_length=1, max_length=60)
    feature_id: str = Field(max_length=36)
    title: str = Field(min_length=1, max_length=500)
    description: str = Field(default="", max_length=20_000)
    acceptance_criteria: list[str] = Field(default_factory=list, max_length=100)
    requirement_type: str = Field(default="functional", max_length=60)
    citations: list[str] = Field(default_factory=list, max_length=100)


class BacklogPayload(BaseModel):
    run_id: str = Field(max_length=36)
    baseline_id: str = Field(max_length=36)
    baseline_fingerprint: str = Field(max_length=64)
    epics: list[EpicP] = Field(default_factory=list, max_length=500)
    stories: list[StoryP] = Field(default_factory=list, max_length=2000)
    note: str = Field(default="", max_length=4000)


def short_title(statement: str, limit: int = 120) -> str:
    """The first sentence of a requirement, at most `limit` characters, cut at a word."""
    s = re.sub(r"\s+", " ", statement or "").strip()
    first = re.split(r"(?<=[.!?])\s", s, maxsplit=1)[0].rstrip(".")
    if len(first) <= limit:
        return first or "Requirement"
    return first[:limit].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def _criteria(r: dict) -> list[str]:
    return [str(a.get("statement") if isinstance(a, dict) else a).strip() for a in r.get("acceptance_criteria") or []
            if str(a.get("statement") if isinstance(a, dict) else a).strip()]


def _epic_for(db: Session, project_id: str, title: str, jira_key: str) -> DiWorkItem | None:
    epics = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.kind == "epic", DiWorkItem.archived.is_(False))
                            .order_by(DiWorkItem.created_at)))
    if jira_key:
        hit = next((e for e in epics if ((e.custom or {}).get("feature_jira_key") or "").upper() == jira_key.upper()), None)
        if hit is not None:
            return hit
    t = title.strip().lower()
    return next((e for e in epics if e.title.strip().lower() == t), None)


def build(db: Session, project_id: str, run: PipelineRun, body: BacklogIn) -> dict:
    """The payload and its preview. 409 when Gate B of the run is not approved."""
    b = gate_b(db, run.id)
    if b is None:
        raise HTTPException(409, "Gate B (requirement baseline) of this run is not approved yet. Approve the requirements first.")
    bad = sorted(set(body.include_types) - set(TYPES))
    if bad:
        raise HTTPException(422, f"include_types are of {', '.join(TYPES)}; not {', '.join(bad)}.")
    want = set(body.feature_ids) if body.feature_ids else None
    have = traced(db, project_id)
    epics, stories, skipped = [], [], []
    for f in b.snapshot.get("features", []):
        if want is not None and f["feature_id"] not in want:
            continue
        feat = db.get(Feature, f["feature_id"])
        title = (feat.name if feat and feat.name else f.get("label") or "Feature")[:500]
        key = (feat.jira_key if feat else None) or ""
        mine = [r for r in f.get("requirements", []) if r.get("status") != "rejected" and r["type"] in body.include_types]
        new = []
        for r in mine:
            if r["req_id"] in have:
                i = have[r["req_id"]]
                skipped.append({"req_id": r["req_id"], "reason": f"Has a work item already: {i.key}", "item_key": i.key})
            else:
                new.append(r)
        if not new:
            continue
        e = _epic_for(db, project_id, title, key)
        epics.append(EpicP(feature_id=f["feature_id"], title=title, feature_jira_key=key, existing_id=e.id if e else None,
                           existing_key=e.key if e else None).model_dump())
        for r in new:
            ac = _criteria(r)
            desc = r["statement"] + (("\n\nSources: " + ", ".join(r.get("citations") or [])) if r.get("citations") else "") + f"\n\nRequirement: {r['req_id']}"
            if ac:
                desc += "\n\nAcceptance criteria:\n" + "\n".join(f"- {a}" for a in ac)
            stories.append(StoryP(req_id=r["req_id"], feature_id=f["feature_id"], title=short_title(r["statement"]), description=desc[:20_000],
                                  acceptance_criteria=ac[:100], requirement_type=r["type"], citations=(r.get("citations") or [])[:100]).model_dump())
    payload = BacklogPayload(run_id=run.id, baseline_id=b.id, baseline_fingerprint=b.fingerprint, epics=epics, stories=stories,
                             note=body.note).model_dump()
    return {"payload": payload, "preview": {"epics": epics, "stories": stories, "skipped": skipped}}


def propose(db: Session, ws: Workspace, run: PipelineRun, actor: str, body: BacklogIn):
    built = build(db, ws.id, run, body)
    p, prev = built["payload"], built["preview"]
    if not p["stories"]:
        raise HTTPException(409, "Nothing to propose: every accepted requirement of the chosen types already has a work item in Delivery"
                                 if prev["skipped"] else "There are no accepted requirements of the chosen types.")
    reused = sum(1 for e in p["epics"] if e["existing_id"])
    d = governance.propose(db, ws.tenant_id, ws.id, ACTION, p, actor=actor,
                           title=f"Backlog from approved requirements: {len(p['stories'])} stor{'ies' if len(p['stories']) != 1 else 'y'}, "
                                 f"{len(p['epics'])} epic(s)",
                           summary=(f"{len(p['epics']) - reused} new epic(s), {reused} reused; {len(prev['skipped'])} requirement(s) skipped because they "
                                    "have a work item already. Each story carries its requirement ID and acceptance criteria."
                                    + (f" {body.note.strip()}" if body.note.strip() else "")),
                           evidence=[{"ref": f"requirement:{s['req_id']}", "text": s["title"]} for s in p["stories"][:20]],
                           impact={"epics_new": len(p["epics"]) - reused, "epics_reused": reused, "stories": len(p["stories"]), "skipped": len(prev["skipped"])})
    audit(db, "di.requirements.backlog_proposed", tenant_id=ws.tenant_id, workspace_id=ws.id, run_id=run.id, actor=actor, decision=d.id,
          stories=len(p["stories"]), epics=len(p["epics"]), skipped=len(prev["skipped"]))
    return d, prev


def _link(db: Session, ctx: governance.Context, item: DiWorkItem, record: str, original: dict) -> None:
    db.add(DiSourceLink(tenant_id=ctx.tenant_id, project_id=ctx.project_id, entity="work_item", entity_id=item.id, source_system=SOURCE,
                        source_record_id=record[:200], original=original, normalised={"key": item.key}))


def _execute(ctx: governance.Context, payload: dict) -> dict:
    db = ctx.db
    run = db.get(PipelineRun, payload["run_id"])
    if run is None or run.workspace_id != ctx.project_id:
        raise governance.Stale("The requirements run is gone.")
    b = gate_b(db, run.id)
    if b is None or b.id != payload["baseline_id"] or b.fingerprint != payload["baseline_fingerprint"]:
        raise governance.Stale("The approved requirements of the run changed after the proposal (Gate B was decided again). Propose the backlog again.")
    ws = db.get(Workspace, ctx.project_id)
    have = traced(db, ctx.project_id)
    epic_of: dict[str, DiWorkItem] = {}
    made_epics, made, skipped = [], [], []
    for e in payload["epics"]:
        item = db.get(DiWorkItem, e["existing_id"]) if e.get("existing_id") else None
        if item is None or item.project_id != ctx.project_id or item.archived:
            item = _epic_for(db, ctx.project_id, e["title"], e.get("feature_jira_key") or "")
        if item is None and any(s["feature_id"] == e["feature_id"] and s["req_id"] not in have for s in payload["stories"]):
            item = work.create_item(db, ctx.tenant_id, ctx.project_id, ws.name if ws else "", ctx.actor, work.ItemIn(
                title=e["title"], kind="epic", description=f"Feature of the requirements run, approved at Gate B (decision {ctx.decision_id}).",
                custom={"feature_jira_key": e.get("feature_jira_key") or "", "feature_id": e["feature_id"], "requirements_run_id": run.id}))
            _link(db, ctx, item, f"feature:{e.get('feature_jira_key') or e['feature_id']}", {"title": e["title"]})
            made_epics.append(item.key)
        if item is not None:
            epic_of[e["feature_id"]] = item
    for s in payload["stories"]:
        if s["req_id"] in have:
            skipped.append({"req_id": s["req_id"], "reason": f"Has a work item already: {have[s['req_id']].key}"})
            continue
        epic = epic_of.get(s["feature_id"])
        item = work.create_item(db, ctx.tenant_id, ctx.project_id, ws.name if ws else "", ctx.actor, work.ItemIn(
            title=s["title"], kind="story", description=s.get("description") or "", parent_id=epic.id if epic else None,
            requirement_type=s.get("requirement_type") or "",
            custom={"req_id": s["req_id"], "acceptance_criteria": s.get("acceptance_criteria") or [], "requirements_run_id": run.id,
                    "citations": s.get("citations") or [], "requirements_decision": ctx.decision_id}))
        _link(db, ctx, item, s["req_id"], {"req_id": s["req_id"], "statement": s.get("description", "").split("\n\n")[0], "run_id": run.id})
        have[s["req_id"]] = item
        made.append(item.key)
    db.flush()
    audit(db, "di.requirements.backlog_created", tenant_id=ctx.tenant_id, workspace_id=ctx.project_id, run_id=run.id, actor=ctx.actor,
          decision=ctx.decision_id, epics=made_epics, stories=made, skipped=[x["req_id"] for x in skipped])
    return {"epics_created": made_epics, "stories_created": made, "skipped": skipped,
            "note": "The stories are in Delivery, each with its requirement ID (custom req_id) and acceptance criteria."}


governance.register(governance.Action(ACTION, "Turn approved requirements into epics and stories", "delivery", "delivery_approve", BacklogPayload,
                                      _execute, risk="medium", always_approval=True))
