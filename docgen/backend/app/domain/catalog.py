"""Document types available to a workspace: the ten built-in ones plus the types its users added; in a requirements run, BRD, PRD and FRS.

A custom type is data (title, sections with guidance, whether it needs code). It goes through the same
generation, guard, review and publication steps as a built-in document; all its sections are model-written from
cited evidence. A type added for a single feature is "optional": other features can use it, but it is never
selected for them automatically. A removed type is archived: it can no longer be selected, but documents already generated keep
their title and their code is never given to another type.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.docsite import slug
from app.domain.docspecs import FILE_NAMES, ORDER, SPECS
from app.domain.documents import DOC_TYPES, REQUIREMENT_DOCS, REQUIREMENT_EXTRAS
from app.models import CustomDocumentType, PipelineRun

_LETTERS = "KLMNOPQRSTUVWXYZ"
CUSTOM_CODES = [*_LETTERS, *(f"{a}{n}" for a in _LETTERS for n in range(1, 10))]   # A-J are built in


GAP = "J"   # an optional check at the end since app/domain/gap.py; runs from before can still hold it as a document
MANUAL_UI = "IP"      # added by a person from the screens of the portal (app/pipeline/ui_manual.py); no step writes it


class Catalog:
    """`kind` of run: documentation (A to J and the added types; never BRD, PRD, FRS) or requirements (BRD, PRD, FRS, and the overview
    and key links)."""

    def __init__(self, custom: list[CustomDocumentType] = (), kind: str = "documentation"):
        self.kind = kind
        self.by_code = {d["code"]: {**d, "custom": False, "optional": False} for d in DOC_TYPES}
        self.order = list(ORDER)
        self.specs = dict(SPECS)
        self.file_names = dict(FILE_NAMES)
        archived = set()
        for t in custom:
            self.by_code[t.code] = {"code": t.code, "key": slug(t.title), "title": t.title, "requires": [],
                                    "needs_code": t.needs_code, "file_words": [], "custom": True,
                                    "optional": t.optional}
            self.order.append(t.code)   # after the built-in documents, so it can draw on all of them
            self.file_names[t.code] = t.file_name
            pools = ["REQ", "CODE", "API", "MODEL", "SNIP", "DOC"] if t.needs_code else ["REQ", "SNIP", "DOC"]
            self.specs[t.code] = [{"key": f"s{i}", "title": s["title"], "guidance": s["guidance"], "pools": pools,
                                   "audience": t.audience, "llm": True, "needs": []}
                                  for i, s in enumerate(t.sections, 1)]
            if not t.active:
                archived.add(t.code)
        if kind == "requirements":      # Requirement Intelligence: before development, so nothing that is written from code
            self.codes = [c for c in [*REQUIREMENT_EXTRAS, *REQUIREMENT_DOCS] if c in self.by_code]
            self.shown = [*self.codes]
            return
        self.codes = [c for c in self.by_code if c not in archived and c not in (GAP, MANUAL_UI, *REQUIREMENT_DOCS)]   # what can be selected now
        self.shown = [*self.codes[:self.codes.index("I") + 1], MANUAL_UI, *self.codes[self.codes.index("I") + 1:],
                      *REQUIREMENT_DOCS]    # what the project can have documents of: the requirement documents of its requirements runs too

    @property
    def types(self) -> list[dict]:
        return [self.by_code[c] for c in self.codes]

    def doc_key(self, code: str) -> str:
        """Names a document type in every workspace. Codes of added types mean different things in each."""
        t = self.by_code[code]
        return f"x-{t['key']}" if t["custom"] else t["key"]

    def standard(self, chosen: list[str] | None = None) -> list[str]:
        """What "All" means for a feature: every shared type, plus the single-feature types it already has. In a requirements run: BRD, PRD
        and FRS, plus the overview and key links when the feature has them already."""
        if self.kind == "requirements":
            return [c for c in self.codes if c in REQUIREMENT_DOCS or c in (chosen or [])]
        return [c for c in self.codes if not self.by_code[c]["optional"] or c in (chosen or [])]

    def title(self, code: str) -> str:
        return self.by_code[code]["title"]

    def heading(self, code: str) -> str:
        """The title on the document itself, where that says more than the short name in lists and menus."""
        return self.by_code[code].get("heading") or self.by_code[code]["title"]

    def document_title(self, feature: str, code: str) -> str:
        return f"{feature} – {self.heading(code)}" if self.by_code[code].get("heading") else f"{feature}: {self.heading(code)}"

    def ordered(self, codes: list[str]) -> list[str]:
        """Generation order; archived types that a run still contains are included."""
        return [c for c in self.order if c in codes]

    def needs_code(self, codes: list[str] | None) -> bool:
        return any(self.by_code[c]["needs_code"] for c in codes or [])


BUILTIN = Catalog()


def for_workspace(db: Session, workspace_id: str, kind: str = "documentation") -> Catalog:
    return Catalog(list(db.scalars(select(CustomDocumentType).where(CustomDocumentType.workspace_id == workspace_id)
                                   .order_by(CustomDocumentType.created_at, CustomDocumentType.id))), kind)


def for_run(db: Session, run_id: str) -> Catalog:
    run = db.get(PipelineRun, run_id)
    return for_workspace(db, run.workspace_id, run.kind or "documentation") if run else BUILTIN
