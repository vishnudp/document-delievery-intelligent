"""The ten document types (A to J), the user manual made with Playwright (IP), the requirement documents BRD, PRD and FRS (BR, PR, FR) of
Requirement Intelligence, their dependencies, and how existing files are recognised."""
from __future__ import annotations

DOC_TYPES: list[dict] = [
    {"code": "A", "key": "overview", "title": "Overview summary", "heading": "Evolution and Consumption Overview Summary", "requires": [], "needs_code": False,
     "file_words": ["overview", "summary", "readme", "index"]},
    {"code": "B", "key": "key_links", "title": "Key links", "requires": [], "needs_code": False,
     "file_words": ["key-links", "links", "references", "traceability"]},
    {"code": "C", "key": "srs", "title": "SRS", "requires": [], "needs_code": False,
     "file_words": ["srs", "requirements", "specification"]},
    {"code": "D", "key": "api", "title": "API documentation", "requires": ["C"], "needs_code": True,
     "file_words": ["api", "swagger", "openapi", "endpoints"]},
    {"code": "E", "key": "context", "title": "Context diagrams", "requires": ["C"], "needs_code": True,
     "file_words": ["context", "diagram"]},
    {"code": "F", "key": "hld", "title": "HLD", "requires": ["C"], "needs_code": True,
     "file_words": ["hld", "high-level", "architecture"]},
    {"code": "G", "key": "lld", "title": "LLD", "requires": ["F", "D"], "needs_code": True,
     "file_words": ["lld", "low-level"]},
    {"code": "H", "key": "sdd", "title": "SDD", "requires": ["C", "F", "G"], "needs_code": True,
     "file_words": ["sdd", "software-design", "design-document"]},
    {"code": "I", "key": "user_manual", "title": "User manual", "requires": ["C"], "needs_code": False,
     "file_words": ["user-manual", "manual", "use-cases", "guide"]},
    {"code": "J", "key": "gap", "title": "GAP analysis", "requires": ["C"], "needs_code": True,
     "file_words": ["gap"]},
    {"code": "IP", "key": "user_manual_playwright", "title": "User Manual/Gap Analysis with Playwright", "requires": [], "needs_code": False,
     "file_words": ["user-manual-with-playwright"]},
    # Requirement Intelligence: written in a requirements run (PipelineRun.kind), before development, from Jira, Confluence and files only
    {"code": "BR", "key": "brd", "title": "BRD", "heading": "Business requirements document", "requires": [], "needs_code": False,
     "file_words": ["brd"], "stage": "requirements"},
    {"code": "PR", "key": "prd", "title": "PRD", "heading": "Product requirements document", "requires": [], "needs_code": False,
     "file_words": ["prd"], "stage": "requirements"},
    {"code": "FR", "key": "frs", "title": "FRS", "heading": "Functional requirements specification", "requires": [], "needs_code": False,
     "file_words": ["frs"], "stage": "requirements"},
]
# The requirement documents (BRD, PRD, FRS) belong to requirements runs; the rest (SRS, HLD, LLD, GAP analysis ...) to documentation runs.
REQUIREMENT_DOCS = [d["code"] for d in DOC_TYPES if d.get("stage") == "requirements"]
REQUIREMENT_EXTRAS = ["A", "B"]      # may also be chosen in a requirements run, not recommended there
BY_CODE = {d["code"]: d for d in DOC_TYPES}
CODES = [d["code"] for d in DOC_TYPES]


def classify_filename(name: str) -> str | None:
    n = name.lower().rsplit(".", 1)[0].replace("_", "-").replace(" ", "-")
    for d in sorted(DOC_TYPES, key=lambda d: -max(len(w) for w in d["file_words"])):
        if any(n == w or n.startswith(w + "-") or n.endswith("-" + w) or w in n.split("-") for w in d["file_words"]):
            return d["code"]
    return None


def missing_dependencies(selected: list[str], existing: set[str], by_code: dict[str, dict] = BY_CODE) -> dict[str, list[str]]:
    """For each selected code, the required codes that are neither selected nor already existing."""
    sel = set(selected)
    out: dict[str, list[str]] = {}
    for code in selected:
        miss = [r for r in by_code[code]["requires"] if r not in sel and r not in existing]
        if miss:
            out[code] = miss
    return out
