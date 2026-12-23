"""The 19-step corrected workflow. Single source of truth for the UI stepper and the engine.

Steps are strictly sequential: each step depends on the previous one. Parallelism happens *inside* a step
(per feature, per repository, per document), never by skipping ahead.
"""
from __future__ import annotations

import re

from pydantic import BaseModel

RELEASES = [f"Q{n}" for n in range(1, 15)]  # offered by default; a workspace can add any quarter Q1 to Q99


def release_list(values) -> list[str]:
    """Normalised, unique quarters in order. Raises ValueError for anything that is not Q1 to Q99."""
    norm = {str(v).strip().upper() for v in values}
    bad = sorted(v for v in norm if not re.fullmatch(r"Q[1-9]\d?", v))
    if bad:
        raise ValueError(f"{', '.join(bad)} is not a quarter; use Q1 to Q99")
    return sorted(norm, key=lambda r: int(r[1:]))


class StageDef(BaseModel):
    no: int
    key: str
    title: str
    kind: str  # stage | gate
    summary: str
    depends_on: list[int]
    implemented: bool = False
    # auto: runs and completes. input: runs, then waits for the user to confirm. gate: waits for a decision.
    mode: str = "auto"
    start_label: str = "Run this step"
    request_changes_to: int | None = None
    reject_to: int | None = None
    # How the step is shown in a run of its kind: its number on screen (1, 2, 3… with no gaps) and the part of the work it belongs to.
    # The engine always uses `no`; only people see these.
    shown_no: str | None = None
    part: str = ""
    stage_count: int | None = None      # how many stages people see in a run of this kind


_RAW = [
    ("workspace", "Start", "stage", "Create the project, choose releases, integrations and model policy; check readiness."),
    ("bulk_import", "Bulk import", "stage", "Paste feature names, Jira keys or links, or pick features from Jira."),
    ("resolve", "Parse and resolve", "stage", "Remove duplicates; fix unmatched or ambiguous entries."),
    ("feature_action", "Action per feature", "stage", "Choose Create, Update or Skip for each feature."),
    ("document_selection", "Document selection", "stage", "Pick all, recommended, or individual documents."),
    ("source_discovery", "Source discovery", "stage", "Find Jira, Confluence, files and branches. Add Swagger and Postman."),
    ("gate_a_sources", "Gate A: source baseline", "gate", "Approve sources and pin commit SHAs."),
    ("extract", "Extract and normalize", "stage", "Extract text, attachments and diagrams; flag OCR issues."),
    ("requirements", "Requirement consolidation", "stage", "Build the requirement inventory, conflicts and open questions."),
    ("gate_b_requirements", "Gate B: requirement baseline", "gate", "Product reviewer signs off requirements."),
    ("analysis", "Code and API analysis", "stage", "Analyze pinned code, generate and validate OpenAPI, reconcile, diagram."),
    ("gate_c_architecture", "Gate C: architecture and API", "gate", "Optional architecture and API review."),
    ("generation", "Generation engine", "stage", "Generate documents A to J in dependency order."),
    ("validation", "Cross-document validation", "stage", "Draw the diagrams, then check that IDs, APIs, services and diagrams agree."),
    ("gate_d_documents", "Gate D: document approval", "gate", "Approve, request changes, or reject."),
    ("preview", "Publication preview", "stage", "Preview in the iGOT docs site structure."),
    ("gate_e_publish", "Gate E: publish via PR", "gate", "Publish through a reviewed pull request."),
    ("complete", "Complete and maintain", "stage", "Completion report, versions and audit trail."),
    ("monitor", "Monitor source changes", "stage", "Detect source changes and mark affected documents stale."),
]

IMPLEMENTED = set(range(1, 20))

# The standard roles. What each may do, and who decides at a gate: app/roles.py
ROLES = ["admin", "documentation_lead", "technical_reviewer", "product_reviewer", "read_only"]

_EXTRA: dict[int, dict] = {
    2: {"mode": "input"},
    3: {"mode": "input", "start_label": "Look up features in Jira"},
    4: {"mode": "input", "start_label": "Check existing documentation"},
    5: {"mode": "input", "start_label": "Prepare document choices"},
    6: {"mode": "input", "start_label": "Discover sources"},
    7: {"mode": "gate", "start_label": "Prepare the source baseline for review", "request_changes_to": 6, "reject_to": 3},
    8: {"start_label": "Extract and normalize sources"},
    9: {"start_label": "Consolidate requirements"},
    10: {"mode": "gate", "start_label": "Prepare the requirement baseline for review", "request_changes_to": 9, "reject_to": 8},
    11: {"start_label": "Analyse code and APIs"},
    12: {"mode": "gate", "start_label": "Prepare the analysis for review", "request_changes_to": 6, "reject_to": 3},
    13: {"start_label": "Generate documents"},
    14: {"start_label": "Validate the documents"},
    15: {"mode": "gate", "start_label": "Prepare the documents for review", "request_changes_to": 13, "reject_to": 11},
    16: {"start_label": "Build the publication preview"},
    17: {"mode": "gate", "start_label": "Prepare the pull request", "request_changes_to": 15, "reject_to": 13},
    18: {"start_label": "Write the completion report"},
    19: {"mode": "input", "start_label": "Check sources for changes"},
}

STAGES: list[StageDef] = [
    StageDef(no=i, key=k, title=t, kind=kind, summary=s, depends_on=[i - 1] if i > 1 else [],
             implemented=i in IMPLEMENTED, **_EXTRA.get(i, {}))
    for i, (k, t, kind, s) in enumerate(_RAW, start=1)
]
STAGE_BY_NO = {s.no: s for s in STAGES}


# Requirement Intelligence: the same engine for BRD, PRD and FRS. Steps 11 and 12 (code) are passed over by the engine
# (app/pipeline/engine.py SKIPPED). The others keep their numbers inside, and are shown as the stages a product team works in: a stage of
# one step is "3", a stage of several is "2a", "2b"… under the stage's name (`part`). A new kind of run needs only a table like this one.
# Each row: (stage name, [(engine step, {title, summary, start_label, ...}), ...]).
_REQUIREMENT_STAGES: list[tuple[str, list[tuple[int, dict]]]] = [
    ("Start", [(1, {"title": "Start", "summary": "Create the project, choose the model policy and check that Jira, Confluence and the model answer."})]),
    ("Choose the scope", [
        (2, {"title": "Choose the product areas", "summary": "Paste the names of the features or epics, Jira keys or links, or pick them from Jira."}),
        (3, {"title": "Confirm the product areas", "summary": "Join duplicates, and say which Jira issue is meant when a name fits several.",
             "start_label": "Look up the product areas in Jira"}),
        (4, {"title": "New or updated requirements", "summary": "For each product area: write new requirement documents, update the existing ones, "
                                                                "or leave it out."})]),
    ("Choose the documents", [(5, {"title": "Choose the documents", "summary": "BRD, PRD and FRS; the overview and key links are optional."})]),
    ("Gather the inputs", [(6, {"title": "Gather the inputs", "summary": "Meeting notes, files, Confluence pages and Jira issues. No code is needed.",
                                "start_label": "Find the inputs"})]),
    ("Approve the inputs", [(7, {"title": "Approve the inputs", "summary": "The product owner approves the inputs. Their versions are then fixed, "
                                 "so everybody knows what the requirements come from.", "start_label": "Prepare the inputs for approval"})]),
    ("Read the inputs", [(8, {"title": "Read the inputs", "summary": "Read every input, also scanned pages, and divide it into numbered parts "
                              "that can be quoted.", "start_label": "Read the inputs"})]),
    ("Consolidate the requirements", [(9, {"title": "Consolidate the requirements", "summary": "List the requirements with their sources, and show "
                                           "contradictions and open questions.", "start_label": "Consolidate the requirements"})]),
    ("Approve the requirements", [(10, {"title": "Approve the requirements", "summary": "The product owner accepts, changes or rejects each "
                                        "requirement and settles each contradiction: the requirement baseline. It can then become the Delivery backlog.",
                                        "start_label": "Prepare the requirements for approval"})]),
    ("Write and check", [
        (13, {"title": "Write the BRD, PRD and FRS", "summary": "Write the documents from the approved requirements, each statement citing its "
                                                                 "requirement.", "start_label": "Write the documents"}),
        (14, {"title": "Check the documents", "summary": "Draw the diagrams, then check that requirement IDs and citations agree.",
              "start_label": "Check the documents"})]),
    ("Sign off the documents", [(15, {"title": "Sign off the documents", "reject_to": 13, "summary": "Stakeholders approve each document, ask for "
                                      "changes or reject it.", "start_label": "Prepare the documents for sign-off"})]),
    ("Hand over", [
        (16, {"title": "Preview for readers (optional)", "summary": "See the signed documents as readers will see them on the docs site. Not "
                                                                     "needed to hand over: Finish without publishing passes it.", "start_label": "Build the preview"}),
        (17, {"title": "Publish (optional)", "summary": "Publish the signed documents through a reviewed pull request, so everybody reads the "
                                                         "same version.", "start_label": "Prepare the pull request"}),
        (18, {"title": "Hand over to Delivery", "summary": "Completion report and versions. Propose the Delivery backlog from the approved "
                                                           "requirements, and share or download the signed documents.", "start_label": "Write the completion report"}),
        (19, {"title": "Watch for changes", "summary": "Notice when meetings, files or pages change, and mark the documents that need an update.",
              "start_label": "Check the inputs for changes"})]),
]


def _flatten(stages: list[tuple[str, list[tuple[int, dict]]]]) -> tuple[list[int], dict[int, dict]]:
    """The engine steps in order, and for each its text, the number people see ("3", "2a") and its stage (`part`) when it has several."""
    steps, text = [], {}
    for k, (name, rows) in enumerate(stages, start=1):
        for j, (no, t) in enumerate(rows):
            steps.append(no)
            text[no] = {**t, "shown_no": str(k) if len(rows) == 1 else f"{k}{'abcdefgh'[j]}", "part": name if len(rows) > 1 else "",
                        "stage_count": len(stages)}
    return steps, text


REQUIREMENTS_STEPS, _REQUIREMENTS_TEXT = _flatten(_REQUIREMENT_STAGES)
KINDS = {"requirements": (REQUIREMENTS_STEPS, _REQUIREMENTS_TEXT)}


def stages_of(kind: str) -> list[dict]:
    """The steps of a run of this kind, each with its own number inside (`no`) and the number people see (`shown_no`).
    documentation: all 19 as they are."""
    if kind not in KINDS:
        return [{**s.model_dump(), "shown_no": str(s.no), "stage_count": len(STAGES)} for s in STAGES]
    steps, text = KINDS[kind]
    out = []
    for n in steps:
        d = STAGE_BY_NO[n].model_dump()
        d.update(text.get(n, {}))
        if d["request_changes_to"] is not None and d["request_changes_to"] not in steps:
            d["request_changes_to"] = next(x for x in steps if x > d["request_changes_to"])
        if d["reject_to"] is not None and d["reject_to"] not in steps:
            d["reject_to"] = next(x for x in steps if x > d["reject_to"])
        prev = [x for x in steps if x < n]
        d["depends_on"] = [prev[-1]] if prev else []
        out.append(d)
    return out


def step_label(kind: str, no: int) -> tuple[str, str]:
    """(the number people see, the title) of step `no` in a run of this kind."""
    d = next((x for x in stages_of(kind) if x["no"] == no), None)
    return (d["shown_no"], d["title"]) if d else (str(no), STAGE_BY_NO[no].title)
