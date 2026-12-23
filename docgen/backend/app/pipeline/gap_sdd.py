"""The "Implementation" column of the SDD: what the GAP analysis found for each requirement.

The SDD was approved, perhaps published, before the analysis ran. It is therefore not changed in place: the results go into
a new version, a draft that a person approves in step 15 as usual. Further results update that draft. Only the traceability
part is replaced; the rest of the text, the diagrams and a person's own wording stay as they are."""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from app.domain import docbuild, gap
from app.domain.evidence import Item
from app.models import DocumentVersion
from app.pipeline.gap_check import State, baselines
from app.pipeline.handlers.stage13_generate import latest, save_version
from app.pipeline.handlers.stage14_validate import check_feature

SDD = "H"
BY = "GAP analysis"
NOTE = "The Implementation column compares each requirement with the code of"
_TABLE = re.compile(r"(?:^" + re.escape(NOTE) + r"[^\n]*\n\n)?^\| *Requirement *\| *Statement *\|[^\n]*\n(?:\|[^\n]*(?:\n|\Z))+", re.M)


def note(st: State) -> str:
    n = gap.counts(st.items)
    asked = sum(1 for i in st.items if i["method"] == "model")
    how = f"A model compared {asked} of {len(st.items)} requirements with the code" if asked else "Only words were compared, without a model"
    rest = f"; for {n['by_words']} no code with the same words was found" if n["by_words"] else ""
    left = f"; {n['unchecked']} are not checked yet" if n["unchecked"] else ""
    return f"{NOTE} {st.code_from_text()}. {how}{rest}{left}. Check a result in the code before you rely on it."


def for_stage13(st: State) -> tuple[list[dict], str, list[Item]]:
    """Results, the note above them and the cited code, for an SDD that step 13 writes again. The code is in its own pool, so
    it does not become evidence for other sections."""
    cited = {c for i in st.items for c in i["citations"]}
    return st.items, note(st), [Item(i.id, "GAP", i.title, i.text, i.label, meta=i.meta) for i in st.code.items.values() if i.id in cited]


def _in_edited_text(md: str, blocks: list[dict]) -> str:
    """Put the table into a text that a person edited. Its footnotes are theirs, so the table has none."""
    plain = docbuild.render("x", {"sections": [{"title": "t", "blocks": [{**b, "row_citations": None} for b in blocks]}]}).split("## t\n\n", 1)[1]
    if _TABLE.search(md):
        return _TABLE.sub(lambda _: plain, md, count=1)
    part = f"## Requirement traceability\n\n{plain}\n"
    cut = re.search(r"^---\n\n\[\^\d+\]:", md, re.M)
    return md[:cut.start()] + part + md[cut.start():] if cut else md.rstrip() + "\n\n" + part


def update_sdd(db: Session, run_id: str, fid: str) -> DocumentVersion | None:
    """The feature's SDD with the current results; None when it has no SDD or nothing changed."""
    h = latest(db, run_id, fid, SDD)
    src, req = baselines(db, run_id)
    fs = next((f for f in src.snapshot["features"] if f["feature_id"] == fid), None) if src and req else None
    if h is None or fs is None:
        return None
    st = State(db, run_id, fs, src, req)
    if not st.items:
        return None
    blocks = docbuild.h_traceability(st.ev, st.items, note(st))
    content = dict(h.content)
    sections = [{**s, "blocks": blocks} if s["key"] == "traceability" else s for s in content.get("sections", [])]
    if not any(s["key"] == "traceability" for s in sections):
        sections.append({"key": "traceability", "title": "Requirement traceability", "blocks": blocks, "llm": False})
    content["sections"] = sections
    content["citation_labels"] = {**content.get("citation_labels", {}),
                                  **{c: st.ev.items[c].label for c in docbuild.citations_of({"sections": [{"blocks": blocks}]}) if c in st.ev.items}}
    files = {d["key"]: f"diagrams/{d['svg']}" for d in h.diagrams if d.get("svg")}
    md = _in_edited_text(h.markdown, blocks) if h.origin == "human" else docbuild.render(h.title, content, files)
    if md == h.markdown:
        return None
    if h.created_by == BY and h.status == "draft":
        v = h
        v.content = content
    else:
        accepted = h.status if h.status in ("approved", "published") else None
        v = save_version(db, run_id, fid, SDD, h.title, content, h.models, h.inputs_fingerprint, origin="human" if h.origin == "human" else "system", actor=BY)
        v.diagrams = h.diagrams
        if accepted:
            h.status = accepted      # it stays the approved version, also in the docs site, until a person approves the new one
    v.markdown, v.citations, v.unknowns = md, docbuild.citations_of(content), docbuild.unknown_count(content)
    db.flush()
    rf = next(f for f in req.snapshot["features"] if f["feature_id"] == fid)
    v.issues = check_feature(db, run_id, fid, rf).get(SDD, [])
    return v
