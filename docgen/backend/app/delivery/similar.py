"""An estimate suggested from similar finished items (advanced level). Deterministic: no model.

The title, description, module and kind of the new item are compared with those of finished items by word weight (TF-IDF, cosine);
an item of the same kind counts a little more. From the closest items (at most 5, similarity at least 0.15) the suggestion is the
median of what they really took (recorded effort; their estimate when no effort was recorded), and the T-shirt size whose hours are
nearest to it. Each similar item is shown with its figures, so a person can judge; nothing is changed until they save an estimate.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from statistics import median

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import hierarchy
from app.delivery.models import DiWorkItem
from app.delivery.sizes import sizer
from app.models import Workspace

STOP = set("a an and are as at be by for from has have in into is it its of on or that the this to was were will with when which who why how "
           "what all any can not no new add make use using should must need user users able so we our".split())
MIN_SCORE, TOP = 0.15, 5


class SuggestIn(BaseModel):
    title: str = Field(min_length=3, max_length=500)
    description: str = Field(default="", max_length=20_000)
    kind: str = Field(default="story", max_length=30)
    module: str = Field(default="", max_length=120)
    item_id: str | None = None                       # leave this item out (it is the one being estimated)
    scope: str = Field(default="project", pattern="^(project|organisation)$")


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 2 and w not in STOP and not w.isdigit()]


def _text(title: str, description: str, module: str) -> list[str]:
    return words(title) * 2 + words(description[:1500]) + words(module) * 2        # the title says the most


def _vector(tokens: list[str], idf: dict[str, float]) -> dict[str, float]:
    tf = Counter(tokens)
    v = {w: (1 + math.log(c)) * idf.get(w, 0) for w, c in tf.items()}
    norm = math.sqrt(sum(x * x for x in v.values())) or 1
    return {w: x / norm for w, x in v.items()}


def _cos(a: dict[str, float], b: dict[str, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b.get(w, 0) for w, x in a.items())


def _finished(db: Session, tenant_id: str, project_id: str) -> list[tuple[DiWorkItem, dict, str]]:
    plan = hierarchy.plan(db, tenant_id, project_id)
    nodes = {n["id"]: n for n in hierarchy.walk(plan)}
    items = db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.status == "done", DiWorkItem.archived.is_(False)))
    return [(i, nodes[i.id], project_id) for i in items if i.id in nodes and ((nodes[i.id]["spent_h"] or 0) > 0 or nodes[i.id]["estimate_h"])]


def suggest(db: Session, tenant_id: str, project_id: str, body: SuggestIn, may_see=lambda project_id: True) -> dict:
    """`may_see(project_id)` says whether the asking person may see another project: only those are compared, so no title of a
    project they cannot open is shown."""
    projects = [project_id]
    if body.scope == "organisation":
        others = db.scalars(select(Workspace.id).where(Workspace.tenant_id == tenant_id, Workspace.id != project_id).order_by(Workspace.name))
        projects += [w for w in others if may_see(w)][:50]
    pool = [x for p in projects for x in _finished(db, tenant_id, p) if x[0].id != body.item_id]
    names = {w.id: w.name for w in db.scalars(select(Workspace).where(Workspace.id.in_(projects)))}
    query = _text(body.title, body.description, body.module)
    if not query:
        raise HTTPException(422, "Give a title with a few meaningful words.")
    docs = [_text(i.title, i.description or "", i.module or "") for i, _, _ in pool]
    df = Counter(w for d in docs for w in set(d))
    n = len(docs) + 1
    idf = {w: math.log(n / (1 + c)) + 1 for w, c in df.items()}
    q = _vector(query, idf)
    scored = []
    for (i, node, pid), d in zip(pool, docs):
        s = _cos(q, _vector(d, idf)) + (0.05 if i.kind == body.kind else 0)
        if s >= MIN_SCORE:
            scored.append((round(min(s, 1.0), 3), i, node, pid))
    scored.sort(key=lambda x: (-x[0], x[1].key))
    best = scored[:TOP]
    similar = []
    for s, i, node, pid in best:
        took = node["spent_h"] if (node["spent_h"] or 0) > 0 else None
        similar.append({"key": i.key, "title": i.title, "kind": i.kind, "project": names.get(pid, ""), "similarity": s, "size": i.tshirt_size or None,
                        "estimate_h": node["estimate_h"], "spent_h": took, "basis": "effort" if took else "estimate",
                        "variance": round(took / node["estimate_h"] - 1, 2) if took and node["estimate_h"] else None})
    values = [x["spent_h"] if x["spent_h"] else x["estimate_h"] for x in similar if (x["spent_h"] or x["estimate_h"])]
    hours = round(median(values), 1) if values else None
    table_name, table = sizer(db, tenant_id, project_id).table(body.kind, None)
    size = min(table, key=lambda k: abs(float(table[k]) - hours)) if hours is not None and table else None
    strong = [x for x in similar if x["similarity"] >= 0.35]
    confidence = "insufficient" if not similar else "high" if len(strong) >= 4 else "medium" if len(similar) >= 2 else "low"
    return {"hours": hours, "size": size, "size_table": table_name, "similar": similar, "compared_with": len(pool), "confidence": confidence,
            "confidence_reason": f"{len(similar)} similar finished item(s) of {len(pool)} compared; {len(strong)} very similar (0.35 or more).",
            "formula": "median of the effort of the most similar finished items (their estimate when no effort was recorded); size: nearest in the sizing table",
            "limitations": ["Similarity is by words only, so items described differently are missed.",
                            "Effort of an item includes the effort of its parts."]}
