"""The structure of a delivery project, as most teams run it (Scrum, SAFe-like quarters, or phases):

Time:  Quarter ─┬─ Sprint            (a sprint lies in one quarter)
                ├─ Release           (a release lies in a quarter, or stands alone)
                └─ Phase ── Milestone (waterfall and hybrid projects)

Work:  Epic ── Story | Requirement | Spike | Bug | Support ── Task ── Sub-task
       An epic spans sprints: it belongs to a quarter (and maybe a release), never to one sprint.
       A story is committed to a sprint. Its tasks and sub-tasks are in the same sprint.

Estimation, from rough to exact:
  1. Quarter planning: each epic gets a T-shirt size. The sizing table (setting estimation.tshirt_hours) turns it into hours.
  2. Refinement: stories get story points and/or hours (or a T-shirt size, which the table turns into hours).
  3. Sprint planning: tasks get hours. What a sprint commits is compared with its capacity.
  4. Work: effort is recorded against items, by category (development, QA, ...).
  5. Roll-up: a parent's estimate is the sum of its children's when they are estimated; otherwise its own.
     An epic shows its size in hours next to what its stories add up to, so a wrong size is seen early.
  6. Variance: recorded effort against the estimate, per item, epic, sprint and quarter. Calibrating the sizing table
     from these figures at quarter closure is phase 3, and always needs an approval.
Every figure here is computed, never guessed; a missing estimate is shown as missing.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import config
from app.delivery.sizes import sizer
from app.delivery.models import DiPeriod, DiWorkItem, DiWorklog

# which kinds may contain which. A kind missing here (an organisation's own kind) may sit anywhere.
PERIOD_PARENTS: dict[str, tuple[str, ...]] = {
    "quarter": (),
    "release": ("quarter",),
    "sprint": ("quarter",),
    "phase": ("quarter", "release"),
    "milestone": ("quarter", "release", "phase"),
}
ITEM_PARENTS: dict[str, tuple[str, ...]] = {
    "epic": (),
    "story": ("epic",),
    "requirement": ("epic",),
    "spike": ("epic",),
    "support": ("epic",),
    "bug": ("epic", "story", "requirement"),
    "task": ("story", "requirement", "bug", "spike", "support"),
    "subtask": ("task", "story", "bug"),
}
FOLLOWS_PARENT = ("task", "subtask")      # in the sprint of their parent
SPANS_SPRINTS = ("epic",)                 # never in one sprint
CLOSED = ("done", "cancelled")

config.register(config.Key(
    "estimation.tshirt_hours", "Hours per T-shirt size", "map", {"XS": 4, "S": 8, "M": 16, "L": 40, "XL": 80, "XXL": 160},
    ("platform", "tenant", "business_unit", "project", "period"), "Estimation",
    help="The sizing table: how many hours of work each size stands for. Used where an item has a size but no hours, and to compare "
         "an epic's size with what its stories add up to. Changed by calibration at quarter closure (phase 3)."))
config.register(config.Key(
    "estimation.size_tolerance", "Allowed difference between a size and its parts", "float", 0.25, ("platform", "tenant", "business_unit", "project"),
    "Estimation", minimum=0, maximum=5,
    help="0.25: an epic's stories may add up to 25% more or less than its size before it is marked."))

RULES = {"period_parents": PERIOD_PARENTS, "item_parents": ITEM_PARENTS, "follows_parent": FOLLOWS_PARENT, "spans_sprints": SPANS_SPRINTS}


def _name(kinds: tuple[str, ...]) -> str:
    return " or ".join(kinds) if kinds else "nothing (it is the top level)"


def check_period_parent(kind: str, parent: DiPeriod | None, starts: date | None = None, ends: date | None = None) -> None:
    allowed = PERIOD_PARENTS.get(kind)
    if allowed is None:
        return
    if parent is None:
        return
    if parent.kind not in allowed:
        raise HTTPException(422, f"A {kind} can lie in a {_name(allowed)}, not in a {parent.kind}.")
    if starts and parent.starts_on and starts < parent.starts_on or ends and parent.ends_on and ends > parent.ends_on:
        raise HTTPException(422, f"The dates must lie within {parent.name} ({parent.starts_on or '…'} to {parent.ends_on or '…'}).")


def place_item(db: Session, project_id: str, data: dict, current: DiWorkItem | None = None) -> None:
    """Checks the parent and the periods of an item, and fills in what follows from them. `data` is what is being set."""
    get = lambda f: data[f] if f in data else getattr(current, f, None)  # noqa: E731
    kind, parent_id = get("kind"), get("parent_id")
    parent = db.get(DiWorkItem, parent_id) if parent_id else None
    if parent_id and (parent is None or parent.project_id != project_id):
        raise HTTPException(404, "The parent item is not in this project.")
    allowed = ITEM_PARENTS.get(kind)
    if parent is not None and allowed is not None:
        if parent.kind not in allowed:
            raise HTTPException(422, f"A {kind} can belong to a {_name(allowed)}, not to a {parent.kind} ({parent.key}).")
        if current is not None and _below(db, project_id, current.id, parent.id):
            raise HTTPException(422, f"{parent.key} is inside {current.key}: that would make a circle.")
    if kind in SPANS_SPRINTS and get("period_id"):
        raise HTTPException(422, "An epic spans sprints: put it in a quarter, and its stories in sprints.")
    if kind in FOLLOWS_PARENT and parent is not None:
        for f in ("period_id", "quarter_id", "release_id"):
            if f not in data or data[f] is None:
                data[f] = getattr(parent, f)
            elif data[f] != getattr(parent, f) and getattr(parent, f) is not None:
                raise HTTPException(422, f"A {kind} is planned with its {parent.kind} {parent.key}. Move {parent.key} instead.")
    elif parent is not None:
        for f in ("quarter_id", "release_id"):          # children of an epic are in its quarter and release unless said otherwise
            if get(f) is None and getattr(parent, f):
                data[f] = getattr(parent, f)
    sprint_id = get("period_id")
    if sprint_id:
        sprint = db.get(DiPeriod, sprint_id)
        if sprint is None or sprint.project_id != project_id:
            raise HTTPException(404, "That sprint or phase is not in this project.")
        if sprint.kind in ("quarter", "release"):
            raise HTTPException(422, f"{sprint.name} is a {sprint.kind}: choose it as the quarter or release, and a sprint or phase here.")
        quarter = _up(db, sprint, "quarter")
        if quarter is not None:
            if get("quarter_id") is None:
                data["quarter_id"] = quarter.id
            elif get("quarter_id") != quarter.id:
                raise HTTPException(422, f"{sprint.name} lies in {quarter.name}; the quarter of the item must be {quarter.name}.")
    for f, k in (("quarter_id", "quarter"), ("release_id", "release")):
        if (pid := get(f)) is not None:
            p = db.get(DiPeriod, pid)
            if p is None or p.project_id != project_id or p.kind != k:
                raise HTTPException(422, f"Choose a {k} as the {k}.")


def _up(db: Session, p: DiPeriod, kind: str) -> DiPeriod | None:
    seen = set()
    while p is not None and p.id not in seen:
        if p.kind == kind:
            return p
        seen.add(p.id)
        p = db.get(DiPeriod, p.parent_id) if p.parent_id else None
    return None


def _below(db: Session, project_id: str, top: str, candidate: str) -> bool:
    """Whether `candidate` is `top` or lies somewhere below it."""
    children = defaultdict(list)
    for cid, pid in db.execute(select(DiWorkItem.id, DiWorkItem.parent_id).where(DiWorkItem.project_id == project_id)):
        children[pid].append(cid)
    todo, seen = [top], set()
    while todo:
        x = todo.pop()
        if x == candidate:
            return True
        if x not in seen:
            seen.add(x)
            todo += children.get(x, [])
    return False


def follow(db: Session, i: DiWorkItem) -> list[DiWorkItem]:
    """Open tasks and sub-tasks go where their parent goes. Returns those that moved."""
    moved, todo = [], [i]
    while todo:
        p = todo.pop()
        for c in db.scalars(select(DiWorkItem).where(DiWorkItem.parent_id == p.id, DiWorkItem.kind.in_(FOLLOWS_PARENT),
                                                     DiWorkItem.status.not_in(CLOSED))):        # finished work stays where it was done
            if (c.period_id, c.quarter_id, c.release_id) != (p.period_id, p.quarter_id, p.release_id):
                c.period_id, c.quarter_id, c.release_id = p.period_id, p.quarter_id, p.release_id
                c.revision += 1
                moved.append(c)
            todo.append(c)
    return moved


# ------------------------------------------------------------------ the plan with its figures

def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 1)


def plan(db: Session, tenant_id: str, project_id: str) -> dict:
    sizes: dict = config.value(db, tenant_id, project_id, "estimation.tshirt_hours") or {}
    sz = sizer(db, tenant_id, project_id)
    tolerance: float = config.value(db, tenant_id, project_id, "estimation.size_tolerance")
    qa_cats = set(config.value(db, tenant_id, project_id, "estimation.qa_categories") or [])
    periods = list(db.scalars(select(DiPeriod).where(DiPeriod.project_id == project_id).order_by(DiPeriod.starts_on.is_(None), DiPeriod.starts_on, DiPeriod.created_at)))
    items = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.archived.is_(False)).order_by(DiWorkItem.created_at)))
    spent: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])        # development-side, QA
    for item_id, cat, h in db.execute(select(DiWorklog.item_id, DiWorklog.category, DiWorklog.hours).where(DiWorklog.project_id == project_id)):
        spent[item_id][1 if cat in qa_cats else 0] += h
    by_id = {i.id: i for i in items}
    kids: dict[str | None, list[DiWorkItem]] = defaultdict(list)
    for i in items:
        kids[i.parent_id if i.parent_id in by_id else None].append(i)
    pname = {p.id: p.name for p in periods}

    nodes: dict[str, dict] = {}

    def build(i: DiWorkItem) -> dict:
        children = [build(c) for c in kids.get(i.id, [])]
        size_h, size_table = sz.hours(i.tshirt_size, i.kind, i.assignee)
        own_h, basis = (i.estimate_hours, "hours") if i.estimate_hours is not None else (size_h, "size") if size_h is not None else (None, None)
        est_children = [c["estimate_h"] for c in children if c["estimate_h"] is not None and c["status"] != "cancelled"]
        children_h = sum(est_children) if est_children else None
        estimate_h, basis = (children_h, "parts") if children_h is not None else (own_h, basis)
        dev, qa = spent.get(i.id, [0.0, 0.0])
        dev_all = dev + sum(c["spent_dev_h"] for c in children)
        qa_all = qa + sum(c["spent_qa_h"] for c in children)
        points = i.story_points if i.story_points is not None else (sum(c["points"] for c in children if c["points"] is not None) or None)
        done = i.status == "done"
        remaining = 0.0 if i.status in CLOSED else (i.remaining_hours if i.remaining_hours is not None else
                                                     max(estimate_h - dev_all - qa_all, 0.0) if estimate_h is not None else None)
        flags = []
        if estimate_h is None and i.status != "cancelled":
            flags.append("no_estimate")
        reference = size_h if size_h is not None else own_h if basis == "parts" and i.estimate_hours is not None else None
        if reference and children_h is not None and abs(children_h - reference) > tolerance * reference:
            flags.append("parts_over" if children_h > reference else "parts_under")
        if done and estimate_h and (dev_all + qa_all) > estimate_h * (1 + tolerance):
            flags.append("overrun")
        n = {"id": i.id, "key": i.key, "title": i.title, "kind": i.kind, "status": i.status, "assignee": i.assignee,
             "parent_id": i.parent_id if i.parent_id in by_id else None, "period_id": i.period_id, "quarter_id": i.quarter_id, "release_id": i.release_id,
             "sprint": pname.get(i.period_id), "size": i.tshirt_size or None, "size_h": _r(size_h), "size_table": size_table or None, "own_h": _r(own_h), "children_h": _r(children_h),
             "estimate_h": _r(estimate_h), "basis": basis, "points": points, "spent_dev_h": _r(dev_all), "spent_qa_h": _r(qa_all),
             "spent_h": _r(dev_all + qa_all), "remaining_h": _r(remaining),
             "variance_h": _r(dev_all + qa_all - estimate_h) if done and estimate_h is not None else None,
             "unplanned": bool(i.unplanned), "children_done": sum(1 for c in children if c["status"] == "done"), "children_total": len(children),
             "flags": flags, "children": children}
        nodes[i.id] = n
        return n

    roots = [build(i) for i in kids.get(None, [])]
    for i in items:                         # items in a parent cycle (should not exist) still get a node
        if i.id not in nodes:
            roots.append(build(i))

    def in_period(pid: str) -> list[dict]:
        """The items planned in one sprint or phase, as trees: an item whose parent is in the same period sits below it."""
        inside = [n for n in nodes.values() if n["period_id"] == pid]
        ids = {n["id"] for n in inside}
        return [{**n, "children": _only(n["children"], ids)} for n in inside if n["parent_id"] not in ids]

    def totals(rows: list[dict], capacity: float | None) -> dict:
        est = [r["estimate_h"] for r in rows if r["estimate_h"] is not None and r["status"] != "cancelled"]
        committed = sum(est) if est else 0.0
        spent_h = sum(r["spent_h"] or 0 for r in rows)
        return {"items": len(rows), "done": sum(1 for r in rows if r["status"] == "done"), "unestimated": sum(1 for r in rows if r["estimate_h"] is None),
                "committed_h": _r(committed), "points": _r(sum(r["points"] or 0 for r in rows)), "spent_h": _r(spent_h),
                "spent_dev_h": _r(sum(r["spent_dev_h"] or 0 for r in rows)), "spent_qa_h": _r(sum(r["spent_qa_h"] or 0 for r in rows)),
                "remaining_h": _r(sum(r["remaining_h"] or 0 for r in rows)), "capacity_h": capacity,
                "load": round(committed / capacity, 3) if capacity else None}

    def pview(p: DiPeriod) -> dict:
        return {"id": p.id, "kind": p.kind, "name": p.name, "status": p.status, "parent_id": p.parent_id,
                "starts_on": p.starts_on.isoformat() if p.starts_on else None, "ends_on": p.ends_on.isoformat() if p.ends_on else None,
                "capacity_hours": p.capacity_hours}

    sprints_of: dict[str | None, list[DiPeriod]] = defaultdict(list)
    for p in periods:
        if p.kind in ("sprint", "phase", "milestone"):
            sprints_of[(_up(db, p, "quarter").id if _up(db, p, "quarter") else None)].append(p)

    def quarter_block(q: DiPeriod | None) -> dict:
        qid = q.id if q else None
        sprints = []
        for s in sprints_of.get(qid, []):
            rows = in_period(s.id)
            sprints.append({"period": pview(s), "totals": totals(rows, s.capacity_hours), "items": rows})
        epics = [nodes[i.id] for i in items if i.kind in SPANS_SPRINTS and i.quarter_id == qid]
        unplanned = [n for n in nodes.values() if n["quarter_id"] == qid and n["period_id"] is None and n["kind"] not in SPANS_SPRINTS
                     and (n["parent_id"] is None or nodes[n["parent_id"]]["period_id"] is None and nodes[n["parent_id"]]["kind"] in SPANS_SPRINTS)
                     and n["status"] not in CLOSED]
        releases = [pview(p) for p in periods if p.kind == "release" and (p.parent_id == qid)]
        cap = sum(s["period"]["capacity_hours"] or 0 for s in sprints) or None
        return {"period": pview(q) if q else None, "sprints": sprints, "releases": releases,
                "epics": [{"id": e["id"], "key": e["key"], "title": e["title"], "size": e["size"], "size_h": e["size_h"], "estimate_h": e["estimate_h"],
                           "spent_h": e["spent_h"], "flags": e["flags"], "status": e["status"]} for e in epics],
                "epic_size_h": _r(sum(e["size_h"] or 0 for e in epics)) if epics else None,
                "committed_h": _r(sum(s["totals"]["committed_h"] or 0 for s in sprints)), "capacity_h": cap,
                "not_in_a_sprint": [_flat(n) for n in unplanned]}

    quarters = [quarter_block(q) for q in periods if q.kind == "quarter"]
    loose = quarter_block(None)
    return {"rules": RULES, "sizes": sizes, "tolerance": tolerance, "qa_categories": sorted(qa_cats),
            "quarters": quarters, "outside_quarters": loose,
            "epics": [n for n in roots if n["kind"] in SPANS_SPRINTS],
            "without_epic": [n for n in roots if n["kind"] not in SPANS_SPRINTS]}


def _only(children: list[dict], ids: set[str]) -> list[dict]:
    return [{**c, "children": _only(c["children"], ids)} for c in children if c["id"] in ids]


def _flat(n: dict) -> dict:
    return {k: v for k, v in n.items() if k != "children"}


def walk(p: dict):
    """Every item node of a plan, once."""
    todo = [*p["epics"], *p["without_epic"]]
    while todo:
        n = todo.pop()
        yield n
        todo += n["children"]


def rows_of(p: dict, field: str, pid: str) -> list[dict]:
    """The items committed to one period: the top of each tree in it. An item whose parent is in the same period is counted
    with its parent, and epics, which span sprints, are left out (their stories count)."""
    nodes = {n["id"]: n for n in walk(p)}
    out = []
    for n in nodes.values():
        if n[field] != pid or n["kind"] in SPANS_SPRINTS:
            continue
        parent = nodes.get(n["parent_id"]) if n["parent_id"] else None
        if parent is not None and parent[field] == pid and parent["kind"] not in SPANS_SPRINTS:
            continue
        out.append(n)
    return out
