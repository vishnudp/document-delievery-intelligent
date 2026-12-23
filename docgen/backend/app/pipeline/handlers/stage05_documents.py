"""Step 5: Document selection.

Create features get every document type by default. Update features get recommendations with a reason each:
a document that does not exist yet, or one last changed before the feature's Jira issue was last updated.
These are early signals only; the full change-impact report (requirements, code and API changes) comes in
step 11. The user can choose all, the recommended set, or individual documents per feature.
"""
from __future__ import annotations

from app.domain import catalog, master
from app.domain.documents import BY_CODE, REQUIREMENT_DOCS, missing_dependencies
from app.domain.features import features, label, preset_for
from app.models import Feature
from app.pipeline.context import StageContext, StageFailed, StageOutcome


def recommend(f: Feature, codes: list[str]) -> list[dict]:
    docs = (f.existing_docs or {}).get("documents", {})
    out = []
    if "page" in docs and len(docs) == 1:
        for code in codes:
            out.append({"code": code, "recommended": True,
                        "reason": "The existing documentation is a single page, so it is not known which documents "
                                  "it covers. Review each one."})
        return out
    for code in codes:
        d = docs.get(code)
        if d is None:
            out.append({"code": code, "recommended": True, "reason": "Not in the current documentation."})
        elif f.jira_updated and d.get("last_updated") and f.jira_updated[:10] > d["last_updated"][:10]:
            out.append({"code": code, "recommended": True,
                        "reason": f"The Jira issue changed on {f.jira_updated[:10]}, after this document was last "
                                  f"changed on {d['last_updated'][:10]}."})
        else:
            when = f" (last changed {d['last_updated'][:10]})" if d.get("last_updated") else ""
            out.append({"code": code, "recommended": False,
                        "reason": f"Exists{when}; no newer Jira change found. Code and API changes are checked in "
                                  "step 11."})
    return out


TOPIC_DOCS = {"A", "B", "C", "E", "F"}   # what a platform topic usually needs; the rest describe one feature


def recommendations(f: Feature, cat: catalog.Catalog, topic: bool = False) -> list[dict]:
    if cat.kind == "requirements":      # Requirement Intelligence: BRD, PRD and FRS; the overview and key links may be added
        return [{"code": cd, "recommended": True, "reason": "Requirement document, written before development from the approved requirements."}
                if cd in REQUIREMENT_DOCS else
                {"code": cd, "recommended": False, "reason": "Optional in a requirements run."} for cd in cat.codes]
    codes = cat.standard()
    recs = recommend(f, codes) if f.action == "update" else [
        {"code": cd, "recommended": True, "reason": "New documentation set."}
        if not topic or cd in TOPIC_DOCS or cat.by_code[cd]["custom"] else
        {"code": cd, "recommended": False, "reason": "Usually written for a product feature."} for cd in codes]
    return recs + [{"code": cd, "recommended": False, "reason": "Added for single features."}
                   for cd in cat.codes if cat.by_code[cd]["optional"]]


def recommended_codes(f: Feature, cat: catalog.Catalog) -> list[str]:
    """The recommended documents, plus the single-feature types this feature already has."""
    return [r["code"] for r in f.recommendations
            if r["recommended"] or (cat.by_code[r["code"]]["optional"] and r["code"] in (f.documents or []))]


def existing_codes(f: Feature) -> set[str]:
    return {c for c in (f.existing_docs or {}).get("documents", {}) if c in BY_CODE} if f.action == "update" else set()


def prepare(f: Feature, cat: catalog.Catalog, topic: bool, preset: dict | None = None) -> None:
    """Recommendations and, unless the user already chose, the default selection."""
    f.recommendations = recommendations(f, cat, topic)
    for r in f.recommendations if f.action == "update" else []:
        reason = ((preset or {}).get("reasons") or {}).get(r["code"])
        if reason:
            r.update(recommended=True, reason=reason)
    default = "recommended" if (f.action == "update" or topic) and cat.kind != "requirements" else "all"
    mode = f.doc_mode or default
    if not f.documents or mode == default:
        f.doc_mode = default
        f.documents = cat.standard(f.documents) if default == "all" else recommended_codes(f, cat)


async def run(ctx: StageContext) -> StageOutcome:
    c = ctx.container
    with c.session_factory() as db:
        fs = [f for f in features(db, ctx.run_id) if f.resolution in ("resolved", "manual") and f.action != "skip"]
        if not fs:
            raise StageFailed("Every feature is set to Skip. Choose Create or Update for at least one in step 4.")
        cat = catalog.for_run(db, ctx.run_id)
        ctx.progress(f"Preparing document choices for {len(fs)} feature(s)", pct=10)
        # read before any change, so nothing flushes mid-loop (that would lock out the progress log)
        presets = {f.id: preset_for(db, f) for f in fs}
        topics = {f.id: master.is_topic(db, f) for f in fs}
        for i, f in enumerate(fs, 1):
            prepare(f, cat, topics[f.id], presets[f.id])
            ctx.item(f.id, label(f), "done", f"{len(f.documents)} document(s) selected ({f.action})",
                     pct=10 + 85 * i / len(fs))
        db.commit()
        problems = {f.id: missing_dependencies(f.documents, existing_codes(f), cat.by_code) for f in fs}
    warnings = []
    n_dep = sum(1 for p in problems.values() if p)
    if n_dep:
        warnings.append(f"{n_dep} feature(s) have documents that depend on documents that are neither selected nor "
                        "existing. Add them or remove the dependent documents.")
    return StageOutcome(output={"features": len(fs), "documents": sum(len(f.documents) for f in fs)},
                        warnings=warnings, awaiting=True)
