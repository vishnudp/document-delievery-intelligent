"""Spreadsheets (XLSX, CSV) as a continuous source of work items.

The flow, as the master prompt asks: upload → map columns (saved with the source, so the next upload reuses it) → validate
every row and field → preview what would be new, changed, unchanged, duplicate, wrong or missing → download the errors →
propose applying (action import.apply) → a person approves → applied with provenance (file, sheet, row, original values).
Nothing is written to the hub before the approval. Rows that are no longer in the file are never deleted: the source's
policy keeps them, marks them, or archives them, and archiving happens only through the approved decision.

Rules worth knowing:
* An empty cell leaves the field as it is; it does not clear it.
* Only mapped fields are compared and written.
* A row whose item was changed in the hub after the preview is not applied: it is reported as a conflict.
"""
from __future__ import annotations

import base64
import hashlib
import re
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import config, estimates, governance, hierarchy, sheets
from app.delivery import work as w
from app.delivery.models import DiPeriod, DiSource, DiSourceLink, DiStagedRecord, DiSyncRun, DiWorkItem, DiWorklog, utcnow
from app.models import Workspace
from app.pipeline.engine import audit

# field, title, type, header names that usually mean it
FIELDS: list[tuple[str, str, str, tuple[str, ...]]] = [
    ("key", "ID (key)", "text", ("id", "key", "issue key", "issue id", "item id", "ticket", "ticket id", "reference", "ref", "s no", "sr no")),
    ("title", "Title", "text", ("title", "summary", "name", "task", "story", "description short", "work item", "item")),
    ("kind", "Kind", "kind", ("kind", "type", "issue type", "item type", "work item type")),
    ("status", "Status", "status", ("status", "state", "stage")),
    ("parent", "Parent ID", "text", ("parent", "parent id", "parent key", "epic", "epic link", "epic key", "story id")),
    ("sprint", "Sprint or phase", "period", ("sprint", "iteration", "phase", "sprint name")),
    ("quarter", "Quarter", "period", ("quarter", "pi", "program increment")),
    ("release", "Release", "period", ("release", "fix version", "version", "fix versions")),
    ("assignee", "Assignee", "text", ("assignee", "owner", "assigned to", "developer", "resource")),
    ("priority", "Priority", "text", ("priority",)),
    ("module", "Module", "text", ("module", "component", "components", "area")),
    ("tshirt_size", "T-shirt size", "size", ("size", "t-shirt size", "tshirt size", "t shirt size", "tshirt")),
    ("story_points", "Story points", "number", ("story points", "points", "sp", "story point estimate")),
    ("estimate_hours", "Estimate (hours)", "number", ("estimate", "estimate hours", "estimated hours", "original estimate", "effort estimate", "hours", "estimate (h)")),
    ("remaining_hours", "Remaining (hours)", "number", ("remaining", "remaining hours", "remaining estimate")),
    ("starts_on", "Start date", "date", ("start", "start date", "starts on", "planned start")),
    ("due_on", "Due date", "date", ("due", "due date", "end date", "target date", "planned end")),
    ("description", "Description", "text", ("description", "details", "notes")),
]
FIELD = {f[0]: f for f in FIELDS}
ITEM_FIELDS = ("title", "kind", "status", "assignee", "priority", "module", "tshirt_size", "story_points", "estimate_hours", "remaining_hours",
               "starts_on", "due_on", "description")
STATUS = {
    "todo": ("to do", "todo", "open", "new", "backlog", "not started", "planned", "selected for development", "ready"),
    "in_progress": ("in progress", "inprogress", "doing", "wip", "development", "in development", "started", "active", "dev"),
    "in_review": ("in review", "code review", "review", "peer review"),
    "qa": ("qa", "testing", "in qa", "in testing", "test", "ready for qa", "ready for testing"),
    "uat": ("uat", "in uat", "acceptance"),
    "done": ("done", "closed", "resolved", "complete", "completed", "finished", "delivered", "released"),
    "blocked": ("blocked", "on hold", "impeded", "waiting"),
    "cancelled": ("cancelled", "canceled", "won't do", "wont do", "rejected", "dropped", "duplicate", "obsolete"),
}
KIND = {"story": ("user story", "stories"), "subtask": ("sub-task", "sub task", "sub tasks", "subtasks"), "bug": ("defect", "issue", "bugs"),
        "epic": ("feature", "initiative", "epics"), "task": ("tasks", "activity"), "requirement": ("req", "requirements"), "spike": ("research",),
        "support": ("incident", "service request")}
SIZE = {"XS": ("extra small", "x-small", "xs"), "S": ("small", "s"), "M": ("medium", "m", "med"), "L": ("large", "l"),
        "XL": ("extra large", "x-large", "xl"), "XXL": ("xx-large", "xxl", "huge")}
MISSING = ("keep", "mark_missing", "archive")

config.register(config.Key("sync.hub_owned_fields", "Fields the hub owns: imports never change them on existing items", "list", [],
                           ("platform", "tenant", "business_unit", "project"), "Import",
                           help="For example estimate_hours, tshirt_size, sprint: planned in the hub, so a sheet or Jira does not overwrite them."))
config.register(config.Key("import.max_rows", "Most rows in one upload", "int", 5000, ("platform", "tenant", "business_unit", "project"), "Import",
                           minimum=1, maximum=5000, help="Uploads with more rows are refused; split the file."))


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def suggest(columns: list[str]) -> dict[str, str]:
    """A first mapping from the header names. Deterministic; a person checks it before anything is used."""
    out: dict[str, str] = {}
    used: set[str] = set()
    for f, _, _, names in FIELDS:
        wanted = {_norm(n) for n in names} | {_norm(f), _norm(FIELD[f][1])}
        for c in columns:
            if c not in used and _norm(c) in wanted:
                out[f] = c
                used.add(c)
                break
    return out


# ------------------------------------------------------------------ sources

class SourceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    mapping: dict[str, str] = Field(default_factory=dict)
    key_column: str = Field(default="", max_length=200)
    defaults: dict[str, str] = Field(default_factory=dict)
    missing_policy: str = "keep"
    active: bool = True


def source(db: Session, project_id: str, source_id: str) -> DiSource:
    s = db.get(DiSource, source_id)
    if s is None or s.project_id != project_id:
        raise HTTPException(404, "Source not found.")
    return s


def _check_source(body: SourceIn) -> None:
    if body.missing_policy not in MISSING:
        raise HTTPException(422, f"What happens to missing rows is one of {', '.join(MISSING)}.")
    unknown = set(body.mapping) - set(FIELD)
    if unknown:
        raise HTTPException(422, f"Unknown field(s): {', '.join(sorted(unknown))}.")
    if body.mapping and "title" not in body.mapping:
        raise HTTPException(422, "Map a column to Title: every work item needs one.")
    if set(body.defaults) - {"kind", "status", "jql"}:
        raise HTTPException(422, "Defaults can be given for kind and status.")


def save_source(db: Session, tenant_id: str, project_id: str, actor: str, body: SourceIn, s: DiSource | None = None) -> DiSource:
    _check_source(body)
    clash = db.scalar(select(DiSource.id).where(DiSource.project_id == project_id, DiSource.name == body.name.strip()))
    if clash and (s is None or clash != s.id):
        raise HTTPException(409, f"There is a source called {body.name} already.")
    if s is None:
        s = DiSource(tenant_id=tenant_id, project_id=project_id, created_by=actor)
        db.add(s)
    s.name, s.mapping, s.key_column, s.defaults, s.missing_policy, s.active = (body.name.strip(), {k: v for k, v in body.mapping.items() if v},
                                                                              body.key_column, body.defaults, body.missing_policy, body.active)
    s.updated_by = actor
    db.flush()
    audit(db, "di.source.saved", tenant_id=tenant_id, workspace_id=project_id, actor=actor, source=s.id, name=s.name, mapping=s.mapping)
    return s


def delete_source(db: Session, s: DiSource, actor: str) -> None:
    """The source and its runs go; the items it brought stay in the hub, with their provenance."""
    if db.scalar(select(DiSyncRun.id).where(DiSyncRun.source_id == s.id, DiSyncRun.status == "proposed")):
        raise HTTPException(409, "An upload of this source waits for a decision. Decide or withdraw it first.")
    audit(db, "di.source.deleted", tenant_id=s.tenant_id, workspace_id=s.project_id, actor=actor, source=s.id, name=s.name)
    db.delete(s)


def source_view(s: DiSource) -> dict:
    return {"id": s.id, "name": s.name, "kind": s.kind, "mapping": s.mapping, "key_column": s.key_column, "defaults": s.defaults,
            "missing_policy": s.missing_policy, "active": s.active, "created_by": s.created_by, "updated_by": s.updated_by,
            "updated_at": s.updated_at.isoformat() if s.updated_at else None}


# ------------------------------------------------------------------ upload

class UploadIn(BaseModel):
    source_id: str | None = None
    source_name: str = Field(default="", max_length=120)
    file_name: str = Field(min_length=1, max_length=300)
    content_base64: str = Field(min_length=1, max_length=15_000_000)
    sheet: str | None = None


def upload(db: Session, tenant_id: str, project_id: str, actor: str, body: UploadIn) -> DiSyncRun:
    try:
        data = base64.b64decode(body.content_base64, validate=True)
    except ValueError as e:
        raise HTTPException(422, "The file could not be read.") from e
    table = sheets.read(body.file_name, data, body.sheet)
    limit = config.value(db, tenant_id, project_id, "import.max_rows")
    if len(table.rows) > limit:
        raise HTTPException(413, f"The sheet has {len(table.rows)} rows; at most {limit} are allowed (setting import.max_rows).")
    if body.source_id:
        s = source(db, project_id, body.source_id)
    else:
        name = body.source_name.strip() or re.sub(r"\.(xlsx|xlsm|csv|txt)$", "", body.file_name, flags=re.I)[:120]
        s = db.scalar(select(DiSource).where(DiSource.project_id == project_id, DiSource.name == name))
        if s is None:
            m = suggest(table.columns)
            s = DiSource(tenant_id=tenant_id, project_id=project_id, name=name, mapping=m, key_column=m.get("key", ""), created_by=actor, updated_by=actor)
            db.add(s)
            db.flush()
    return stage(db, tenant_id, project_id, actor, s, body.file_name, table, hashlib.sha256(data).hexdigest())


def stage(db: Session, tenant_id: str, project_id: str, actor: str, s: DiSource, file_name: str, table, file_hash: str) -> DiSyncRun:
    """Keep the rows of a table (from a file or from Jira) as a new run of the source; older runs not yet proposed are replaced."""
    for old in db.scalars(select(DiSyncRun).where(DiSyncRun.source_id == s.id, DiSyncRun.status.in_(("uploaded", "previewed")))):
        old.status = "superseded"
    run = DiSyncRun(tenant_id=tenant_id, project_id=project_id, source_id=s.id, file_name=file_name, sheet=table.sheet, sheets=table.sheets,
                    file_hash=file_hash, columns=table.columns, notes=table.notes, created_by=actor)
    db.add(run)
    db.flush()
    for n, r in enumerate(table.rows, start=2):
        if any(v for v in r.values()):
            db.add(DiStagedRecord(tenant_id=tenant_id, project_id=project_id, run_id=run.id, row=n, original=r))
    db.flush()
    audit(db, "di.import.uploaded", tenant_id=tenant_id, workspace_id=project_id, actor=actor, source=s.id, run=run.id, file=file_name,
          rows=len(table.rows), sha256=run.file_hash)
    return run


# ------------------------------------------------------------------ validation and differences

def _date(v: str) -> date | None:
    v = v.strip()
    if re.fullmatch(r"\d{4,5}(\.\d+)?", v) and 20000 <= float(v) <= 80000:         # an Excel day number
        return date(1899, 12, 30) + timedelta(days=int(float(v)))
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d-%b-%Y", "%d %b %Y", "%d-%b-%y", "%b %d, %Y", "%d %B %Y"):
        try:
            return datetime.strptime(v, fmt).date()
        except ValueError:
            continue
    raise ValueError("not a date; use YYYY-MM-DD or DD/MM/YYYY")


def _number(v: str) -> float:
    t = re.sub(r"(?i)\s*(h|hrs?|hours?|pts?|points?)$", "", v.strip()).replace(",", "")
    n = float(t)
    if n < 0:
        raise ValueError("cannot be negative")
    return n


def _pick(v: str, table: dict[str, tuple[str, ...]], allowed: list[str]) -> str:
    low = _norm(v)
    for k in allowed:
        if _norm(k) == low:
            return k
    for k, syn in table.items():
        if low in {_norm(x) for x in syn} and k in allowed:
            return k
    raise ValueError(f"{v!r} is not one of {', '.join(allowed)}")


def preview(db: Session, run: DiSyncRun, s: DiSource) -> DiSyncRun:
    if run.status not in ("uploaded", "previewed"):
        raise HTTPException(409, f"This upload is {run.status}; upload the file again to preview it.")
    m = dict(s.mapping)
    if "title" not in m:
        raise HTTPException(422, "Map a column to Title first.")
    missing_cols = [c for c in m.values() if c not in run.columns]
    if missing_cols:
        raise HTTPException(422, f"The file has no column(s) {', '.join(missing_cols)}. Change the mapping.")
    key_col = s.key_column or m.get("key", "")
    tid, pid = run.tenant_id, run.project_id
    kinds = config.value(db, tid, pid, "work.kinds")
    statuses = config.value(db, tid, pid, "work.statuses")
    sizes = config.value(db, tid, pid, "work.tshirt_sizes")
    owned = set(config.value(db, tid, pid, "sync.hub_owned_fields"))
    periods = list(db.scalars(select(DiPeriod).where(DiPeriod.project_id == pid)))
    by_name = {(p.kind if p.kind in ("quarter", "release") else "sprint", p.name.lower()): p for p in periods}
    system = f"sheet:{s.id}"
    mine = {i.source_id: i for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == pid, DiWorkItem.source_system == system))}
    by_key = {i.key.lower(): i for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == pid))}
    rows = list(db.scalars(select(DiStagedRecord).where(DiStagedRecord.run_id == run.id, DiStagedRecord.row > 0).order_by(DiStagedRecord.row)))
    file_keys: dict[str, DiStagedRecord] = {}
    # first pass: normalise each row on its own
    for r in rows:
        errors, warnings, out = [], [], {}
        for f, col in m.items():
            raw = (r.original.get(col) or "").strip()
            if not raw:
                continue
            kind = FIELD[f][2]
            try:
                if kind == "number":
                    out[f] = _number(raw)
                elif kind == "date":
                    out[f] = _date(raw).isoformat()
                elif kind == "status":
                    out[f] = _pick(raw, STATUS, statuses)
                    out["status_raw"] = raw
                elif kind == "kind":
                    out[f] = _pick(raw, KIND, kinds)
                elif kind == "size":
                    out[f] = _pick(raw, SIZE, sizes)
                elif kind == "period":
                    pk = "sprint" if f == "sprint" else f
                    p = by_name.get((pk, raw.lower()))
                    if p is None and s.kind == "jira":
                        warnings.append({"field": FIELD[f][1], "message": f"{raw!r} is not a {f} of this project; left out. Add it on the Work tab to use it"})
                        continue
                    if p is None:
                        raise ValueError(f"there is no {'sprint or phase' if f == 'sprint' else f} called {raw!r} in this project; add it on the Work tab")
                    if p.status == "closed":
                        warnings.append({"field": f, "message": f"{p.name} is closed; the item is recorded in it as it is in the file."})
                    out[f + "_id"] = p.id
                else:
                    out[f] = raw[:500] if f == "title" else raw[:50_000] if f == "description" else raw[:120]
            except (ValueError, TypeError) as e:
                errors.append({"field": FIELD[f][1], "message": str(e) if str(e) else "cannot be read"})
        for f in ("kind", "status"):
            if f not in out and s.defaults.get(f):
                out[f] = s.defaults[f]
        if not out.get("title"):
            errors.append({"field": "Title", "message": "is empty"})
        key = (r.original.get(key_col) or "").strip() if key_col else ""
        if not key:
            key = f"row-{r.row}"
            warnings.append({"field": "ID", "message": "no ID: the row is matched by its position, so moving rows in the sheet makes new items. Map an ID column."} if key_col
                            else {"field": "ID", "message": "no ID column is mapped: every upload adds the rows again as new items."})
        r.record_key, r.normalised, r.errors, r.warnings, r.changes, r.item_id, r.item_revision = key, out, errors, warnings, {}, None, None
        if key in file_keys:
            r.outcome = "duplicate"
            r.errors = [*errors, {"field": "ID", "message": f"the ID {key} is also in row {file_keys[key].row}; only that row is used"}]
            continue
        file_keys[key] = r
    # second pass: parents, the hierarchy, and the differences with the hub
    for r in rows:
        if r.outcome == "duplicate":
            continue
        out = r.normalised
        kind = out.get("kind") or (mine[r.record_key].kind if r.record_key in mine else "story")
        if pk := out.get("parent"):
            parent_row = file_keys.get(pk)
            parent_kind = (parent_row.normalised.get("kind") if parent_row else None) or (mine.get(pk) or by_key.get(pk.lower()) or type("x", (), {"kind": None})).kind
            if parent_row is None and pk not in mine and pk.lower() not in by_key:
                r.errors.append({"field": "Parent ID", "message": f"{pk} is neither in this file nor in the project"})
            elif (allowed := hierarchy.ITEM_PARENTS.get(kind)) is not None and parent_kind and parent_kind not in allowed:
                r.errors.append({"field": "Parent ID", "message": f"a {kind} can belong to a {' or '.join(allowed) or 'nothing'}, not to a {parent_kind}"})
        if kind in hierarchy.SPANS_SPRINTS and out.get("sprint_id"):
            r.errors.append({"field": "Sprint or phase", "message": "an epic spans sprints; give it a quarter instead"})
        if kind in hierarchy.FOLLOWS_PARENT and out.get("parent") and out.get("sprint_id"):
            r.warnings.append({"field": "Sprint or phase", "message": "a task is in the sprint of its parent; this cell is not used"})
            out.pop("sprint_id")
        if r.errors:
            r.outcome = "error"
            continue
        item = mine.get(r.record_key)
        if item is None:
            if (other := by_key.get(r.record_key.lower())) is not None and r.record_key and not r.record_key.startswith("row-"):
                r.warnings.append({"field": "ID", "message": f"{other.key} is already used by an item from {other.source_system}; the new item gets its own key"})
            r.outcome = "new"
            continue
        r.item_id, r.item_revision = item.id, item.revision
        kept = [f for f in owned if f in out or f + "_id" in out]
        for f in kept:
            out.pop(f, None)
            out.pop(f + "_id", None)
        if kept:
            r.warnings.append({"field": ", ".join(kept), "message": "owned by the hub (setting sync.hub_owned_fields): the value in the source is not used"})
        changes = {}
        for f in ITEM_FIELDS:
            if f in out:
                now = getattr(item, f)
                now = now.isoformat() if isinstance(now, date) else now
                if now != out[f] and not (isinstance(now, (int, float)) and isinstance(out[f], (int, float)) and float(now) == float(out[f])):
                    changes[f] = [now, out[f]]
        for f in ("sprint", "quarter", "release"):
            col = "period_id" if f == "sprint" else f + "_id"
            if f + "_id" in out and getattr(item, col) != out[f + "_id"]:
                changes[f] = [_pname(periods, getattr(item, col)), _pname(periods, out[f + "_id"])]
        if "parent" in out:
            target = mine.get(out["parent"]) or by_key.get(out["parent"].lower())
            if target is None or item.parent_id != target.id:
                changes["parent"] = [_key(db, item.parent_id), out["parent"]]
        r.changes, r.outcome = changes, "changed" if changes else "unchanged"
    # rows that were imported before and are not in this file
    gone = [i for k, i in mine.items() if k not in file_keys and not i.archived]
    db.execute(DiStagedRecord.__table__.delete().where(DiStagedRecord.run_id == run.id, DiStagedRecord.outcome == "missing"))
    for i in gone:
        db.add(DiStagedRecord(tenant_id=tid, project_id=pid, run_id=run.id, row=0, record_key=i.source_id or "", outcome="missing", item_id=i.id,
                              item_revision=i.revision, normalised={"title": i.title}))
    db.flush()
    counts = {k: 0 for k in ("new", "changed", "unchanged", "duplicate", "error", "missing")}
    for r in db.scalars(select(DiStagedRecord.outcome).where(DiStagedRecord.run_id == run.id)):
        counts[r] = counts.get(r, 0) + 1
    counts["warnings"] = sum(1 for r in rows if r.warnings)
    run.counts, run.mapping_used, run.status = counts, {"mapping": m, "key_column": key_col, "defaults": s.defaults, "missing_policy": s.missing_policy}, "previewed"
    run.fingerprint = _fingerprint(db, run)
    return run


def _pname(periods: list[DiPeriod], pid: str | None) -> str | None:
    return next((p.name for p in periods if p.id == pid), None)


def _key(db: Session, item_id: str | None) -> str | None:
    i = db.get(DiWorkItem, item_id) if item_id else None
    return i.key if i else None


def _fingerprint(db: Session, run: DiSyncRun) -> str:
    rows = db.execute(select(DiStagedRecord.row, DiStagedRecord.record_key, DiStagedRecord.outcome, DiStagedRecord.normalised, DiStagedRecord.item_revision)
                      .where(DiStagedRecord.run_id == run.id).order_by(DiStagedRecord.row, DiStagedRecord.record_key)).all()
    return governance.fingerprint({"run": run.id, "mapping": run.mapping_used, "rows": [list(r) for r in rows]})


def run_view(run: DiSyncRun, s: DiSource | None = None, rows: list[DiStagedRecord] | None = None) -> dict:
    out = {"id": run.id, "source_id": run.source_id, "source": s.name if s else None, "file_name": run.file_name, "sheet": run.sheet, "sheets": run.sheets,
           "columns": run.columns, "notes": run.notes, "status": run.status, "counts": run.counts, "mapping_used": run.mapping_used,
           "decision_id": run.decision_id, "result": run.result, "created_by": run.created_by, "created_at": run.created_at.isoformat(),
           "applied_at": run.applied_at.isoformat() if run.applied_at else None}
    if rows is not None:
        out["rows"] = [{"row": r.row, "key": r.record_key, "outcome": r.outcome, "original": r.original, "normalised": r.normalised,
                        "errors": r.errors, "warnings": r.warnings, "changes": r.changes, "item_id": r.item_id} for r in rows]
    return out


def error_report(db: Session, run: DiSyncRun) -> str:
    rows = list(db.scalars(select(DiStagedRecord).where(DiStagedRecord.run_id == run.id, DiStagedRecord.row > 0).order_by(DiStagedRecord.row)))
    out = [["Row", "ID", "Outcome", "Field", "Problem", *run.columns]]
    for r in rows:
        for kind, msgs in (("error", r.errors), ("warning", r.warnings)):
            for msg in msgs:
                out.append([r.row, r.record_key, f"{r.outcome} ({kind})", msg["field"], msg["message"], *[r.original.get(c, "") for c in run.columns]])
    return sheets.write_csv(out)


# ------------------------------------------------------------------ apply, only through the register

class ApplyImport(BaseModel):
    run_id: str
    fingerprint: str
    file_name: str = ""
    counts: dict = Field(default_factory=dict)


def propose(db: Session, run: DiSyncRun, actor: str):
    if run.status != "previewed":
        raise HTTPException(409, "Preview the upload first." if run.status == "uploaded" else f"This upload is {run.status}.")
    if _fingerprint(db, run) != run.fingerprint:
        raise HTTPException(409, "The preview is out of date. Preview again.")
    c = run.counts
    if not (c.get("new") or c.get("changed") or (c.get("missing") and run.mapping_used.get("missing_policy") != "keep")):
        raise HTTPException(422, "Nothing to apply: every row is unchanged or has errors.")
    d = governance.propose(db, run.tenant_id, run.project_id, "import.apply",
                           {"run_id": run.id, "fingerprint": run.fingerprint, "file_name": run.file_name, "counts": c}, actor=actor,
                           title=f"Apply {run.file_name}: {c.get('new', 0)} new, {c.get('changed', 0)} changed"
                                 + (f", {c['missing']} missing ({run.mapping_used.get('missing_policy')})" if c.get("missing") else ""),
                           summary=(f"{c.get('error', 0)} row(s) with errors and {c.get('duplicate', 0)} duplicate(s) are left out. " if c.get("error") or c.get("duplicate") else "")
                                   + "Open Import to see every row and its changes.",
                           evidence=[{"ref": f"sync_run:{run.id}", "text": f"{run.file_name}, sheet {run.sheet}"}])
    run.decision_id = d.id
    run.status = "proposed" if d.status in governance.OPEN else run.status
    return d


def _execute(ctx: governance.Context, payload: dict) -> dict:
    db = ctx.db
    run = db.get(DiSyncRun, payload["run_id"])
    if run is None or run.project_id != ctx.project_id:
        raise governance.Stale("The upload is gone.")
    if run.status not in ("proposed", "previewed"):
        raise governance.Stale(f"The upload is {run.status}.")
    if _fingerprint(db, run) != payload["fingerprint"]:
        raise governance.Stale("The upload was previewed again after the proposal. Propose the new preview.")
    s = db.get(DiSource, run.source_id)
    system = f"sheet:{s.id}"
    rows = list(db.scalars(select(DiStagedRecord).where(DiStagedRecord.run_id == run.id).order_by(DiStagedRecord.row)))
    work = [r for r in rows if r.outcome in ("new", "changed")]
    project_name = db.get(Workspace, ctx.project_id).name
    created = updated = 0
    failed: list[dict] = []
    conflicts: list[dict] = []
    ids: dict[str, str] = {i.source_id: i.id for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == ctx.project_id, DiWorkItem.source_system == system))}
    keys = {i.key.lower(): i.id for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == ctx.project_id))}
    pending = list(work)
    for _ in range(len(work) + 1):           # parents before children
        later = []
        for r in pending:
            pk = r.normalised.get("parent")
            if pk and pk not in ids and pk.lower() not in keys and any(x.record_key == pk for x in pending if x is not r):
                later.append(r)
                continue
            try:
                with db.begin_nested():
                    item = _apply_row(db, ctx, project_name, system, run, r, ids, keys)
                if item is None:
                    conflicts.append({"row": r.row, "key": r.record_key, "message": "changed in the hub after the preview; not applied"})
                elif r.outcome == "new":
                    created += 1
                else:
                    updated += 1
            except HTTPException as e:
                failed.append({"row": r.row, "key": r.record_key, "message": str(e.detail)})
        if not later or len(later) == len(pending):
            for r in later:
                failed.append({"row": r.row, "key": r.record_key, "message": "its parent could not be created"})
            break
        pending = later
    policy = run.mapping_used.get("missing_policy", "keep")
    handled = 0
    for r in rows:
        if r.outcome != "missing" or policy == "keep":
            continue
        i = db.get(DiWorkItem, r.item_id)
        if i is None or i.revision != r.item_revision:
            conflicts.append({"row": 0, "key": r.record_key, "message": "missing from the file, but changed in the hub after the preview; left as it is"})
            continue
        if policy == "archive":
            i.archived = True
        else:
            i.custom = {**(i.custom or {}), "missing_from_source": {"source": s.name, "run": run.id, "since": utcnow().date().isoformat()}}
        i.revision += 1
        handled += 1
    run.status, run.applied_at = "applied", utcnow()
    run.result = {"created": created, "updated": updated, "missing": handled, "missing_policy": policy, "conflicts": conflicts, "failed": failed}
    audit(db, "di.import.applied", tenant_id=ctx.tenant_id, workspace_id=ctx.project_id, actor=ctx.actor, run=run.id, decision=ctx.decision_id,
          created=created, updated=updated, missing=handled, conflicts=len(conflicts), failed=len(failed))
    return {"created": created, "updated": updated, "missing": handled, "missing_policy": policy, "conflicts": len(conflicts), "failed": len(failed),
            "file": run.file_name}


def _apply_row(db: Session, ctx, project_name: str, system: str, run: DiSyncRun, r: DiStagedRecord, ids: dict, keys: dict) -> DiWorkItem | None:
    out = r.normalised
    data: dict = {f: out[f] for f in ITEM_FIELDS if f in out}
    for f in ("starts_on", "due_on"):
        if f in data:
            data[f] = date.fromisoformat(data[f])
    if "sprint_id" in out:
        data["period_id"] = out["sprint_id"]
    for f in ("quarter_id", "release_id"):
        if f in out:
            data[f] = out[f]
    if pk := out.get("parent"):
        data["parent_id"] = ids.get(pk) or keys.get(pk.lower())
    if r.outcome == "changed":
        item = db.get(DiWorkItem, r.item_id)
        if item is None or item.revision != r.item_revision:
            return None
        before = {k: getattr(item, k) for k in ("tshirt_size", "story_points", "estimate_hours")}
        hierarchy.place_item(db, ctx.project_id, data, item)
        for k, v in data.items():
            setattr(item, k, v)
        if data.get("status") == "done" and not item.done_on:
            item.done_on = date.today()
        item.revision += 1
        hierarchy.follow(db, item)
        if any(before[k] != getattr(item, k) for k in before):
            estimates.record(db, item, ctx.actor, reason="source_update", note=f"from {run.file_name}", source="import")
    else:
        data.setdefault("kind", "story")
        data.setdefault("status", "todo")
        hierarchy.place_item(db, ctx.project_id, data)
        key = r.record_key if r.record_key and not r.record_key.startswith("row-") and r.record_key.lower() not in keys and len(r.record_key) <= 60 \
            else w._next_key(db, ctx.tenant_id, ctx.project_id, project_name)
        item = DiWorkItem(tenant_id=ctx.tenant_id, project_id=ctx.project_id, key=key, created_by=ctx.actor, source_system=system,
                          source_id=r.record_key, **data)
        if item.status == "done":
            item.done_on = date.today()
        if item.period_id and (p := db.get(DiPeriod, item.period_id)) and p.status == "active":
            item.unplanned = True
        db.add(item)
        db.flush()
        ids[r.record_key] = item.id
        keys[item.key.lower()] = item.id
        if item.tshirt_size or item.story_points is not None or item.estimate_hours is not None:
            estimates.record(db, item, ctx.actor, note=f"from {run.file_name}", source="import")
    db.add(DiSourceLink(tenant_id=ctx.tenant_id, project_id=ctx.project_id, entity="work_item", entity_id=item.id, source_system=system,
                        source_record_id=r.record_key, source_file=run.file_name, sheet=run.sheet, row=r.row, original=r.original,
                        normalised=out, validation="warning" if r.warnings else "ok", messages=r.warnings, sync_run_id=run.id))
    return item


def after_decision(db: Session, d) -> None:
    """Keep the run's status in step with its decision."""
    if d.action != "import.apply":
        return
    run = db.get(DiSyncRun, (d.payload or {}).get("run_id"))
    if run is None:
        return
    if d.status in ("rejected", "withdrawn"):
        run.status = "rejected"
    elif d.status == "failed":
        run.status, run.result = "failed", d.result or {}


governance.register(governance.Action("import.apply", "Apply an uploaded spreadsheet to the hub", "spreadsheets", "delivery_import", ApplyImport,
                                      _execute, risk="medium", allow_auto=True))


# ------------------------------------------------------------------ templates and effort from a sheet

def template(kind: str) -> str:
    """An empty sheet with the column names the mapping recognises, and one example row."""
    if kind == "effort":
        return sheets.write_csv([list(EFFORT_COLUMNS), ["PRJ-12", "asha", date.today().isoformat(), "6", "development", "API work"]])
    cols = [t for f, t, _, _ in FIELDS]
    example = {"key": "PRJ-1", "title": "Sign in with OTP", "kind": "story", "status": "To Do", "parent": "PRJ-0", "sprint": "Sprint 1",
               "tshirt_size": "M", "story_points": "5", "estimate_hours": "16", "assignee": "asha", "priority": "high"}
    return sheets.write_csv([cols, [example.get(f, "") for f, _, _, _ in FIELDS]])


EFFORT_COLUMNS = ("Item key", "Person", "Date", "Hours", "Category", "Note")


class EffortUpload(BaseModel):
    file_name: str = Field(min_length=1, max_length=300)
    content_base64: str = Field(min_length=1, max_length=15_000_000)


class ApplyEffort(BaseModel):
    file_name: str
    rows: list[dict] = Field(min_length=1, max_length=5000)


def effort_preview(db: Session, tenant_id: str, project_id: str, body: EffortUpload) -> dict:
    try:
        data = base64.b64decode(body.content_base64, validate=True)
    except ValueError as e:
        raise HTTPException(422, "The file could not be read.") from e
    t = sheets.read(body.file_name, data)
    col = {_norm(c): c for c in t.columns}
    need = {k: col.get(_norm(k)) or col.get(_norm(k.split()[-1])) for k in EFFORT_COLUMNS}
    missing = [k for k in ("Item key", "Date", "Hours") if not need[k]]
    if missing:
        raise HTTPException(422, f"The sheet needs the column(s) {', '.join(missing)}. Download the template.")
    cats = config.value(db, tenant_id, project_id, "estimation.effort_categories")
    items = {i.key.lower(): i for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id))}
    closed = {p.id for p in db.scalars(select(DiPeriod).where(DiPeriod.project_id == project_id, DiPeriod.status == "closed"))}
    seen = {(w_.item_id, w_.person, w_.on_date, round(w_.hours, 2)) for w_ in db.scalars(select(DiWorklog).where(DiWorklog.project_id == project_id))}
    rows, good = [], []
    for n, r in enumerate(t.rows, start=2):
        g = lambda k: (r.get(need[k]) or "").strip() if need[k] else ""  # noqa: E731
        errs = []
        it = items.get(g("Item key").lower())
        if it is None:
            errs.append(f"no work item {g('Item key')!r}")
        try:
            on = _date(g("Date"))
            if on > date.today():
                errs.append("the day is in the future")
        except (ValueError, TypeError):
            on, _ = None, errs.append(f"date {g('Date')!r} cannot be read")
        try:
            h = _number(g("Hours"))
            if not 0 < h <= 24:
                errs.append("hours must be above 0 and at most 24")
        except (ValueError, TypeError):
            h, _ = None, errs.append(f"hours {g('Hours')!r} cannot be read")
        cat = g("Category") or "development"
        if cat not in cats:
            errs.append(f"category {cat!r} is not one of {', '.join(cats)}")
        if it is not None and it.period_id in closed:
            errs.append(f"{it.key} is in a closed sprint")
        person = g("Person")
        dup = it is not None and on is not None and h is not None and (it.id, person, on, round(h, 2)) in seen
        out = {"row": n, "key": it.key if it else g("Item key"), "item_id": it.id if it else None, "person": person, "on_date": on.isoformat() if on else None,
               "hours": h, "category": cat, "note": g("Note")[:2000], "errors": errs, "outcome": "error" if errs else "duplicate" if dup else "new"}
        rows.append(out)
        if out["outcome"] == "new":
            good.append({k: out[k] for k in ("row", "item_id", "person", "on_date", "hours", "category", "note")})
    return {"file_name": body.file_name, "rows": rows, "counts": {k: sum(1 for r in rows if r["outcome"] == k) for k in ("new", "duplicate", "error")},
            "apply": good}


def _apply_effort(ctx: governance.Context, payload: dict) -> dict:
    n = 0
    for r in payload["rows"]:
        i = ctx.db.get(DiWorkItem, r["item_id"])
        if i is None or i.project_id != ctx.project_id:
            continue
        ctx.db.add(DiWorklog(tenant_id=ctx.tenant_id, project_id=ctx.project_id, item_id=i.id, person=r["person"] or ctx.actor, category=r["category"],
                             hours=float(r["hours"]), on_date=date.fromisoformat(r["on_date"]), note=r.get("note", ""), source_system="sheet",
                             source_id=f"{payload['file_name']}#{r['row']}"[:120], created_by=ctx.actor))
        n += 1
    audit(ctx.db, "di.import.effort", tenant_id=ctx.tenant_id, workspace_id=ctx.project_id, actor=ctx.actor, file=payload["file_name"], rows=n)
    return {"recorded": n, "file": payload["file_name"]}


governance.register(governance.Action("import.effort", "Record effort from a spreadsheet", "spreadsheets", "delivery_import", ApplyEffort, _apply_effort,
                                      risk="medium", allow_auto=True))
