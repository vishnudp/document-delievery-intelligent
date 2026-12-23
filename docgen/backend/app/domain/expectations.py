"""Expected-sources report (step 6). Missing sources are shown, never silently ignored.

Each expectation says whether it is mandatory, whether it is met, what to do, and whether generation can
continue. A mandatory gap can be acknowledged with a reason (recorded), except branch choices, which must be made.
"""
from __future__ import annotations

from app.domain.catalog import BUILTIN, Catalog

REQ_DOC_TYPES = {"prd", "brd", "frs", "srs"}


def expectations(feature, sources: list, repos: list, postman: list, acks: dict[str, str],
                 cat: Catalog = BUILTIN, topic: bool = False) -> list[dict]:
    live = [s for s in sources if s.included and s.status == "available"]
    needs_code = cat.needs_code(feature.documents)
    out = []

    def add(key, label, mandatory, met, detail, action, ackable=True):
        status = "met" if met else ("acknowledged" if key in acks else "missing")
        out.append({"key": key, "label": label, "mandatory": mandatory, "status": status, "detail": detail,
                    "action": None if met else action, "ack_reason": acks.get(key), "ackable": ackable,
                    "can_continue": met or not mandatory or (ackable and key in acks)})

    if keys := [i["key"] for i in feature.jira_issues or []]:
        have = {s.external_id for s in live if s.category == "jira_issue"}
        gone = [k for k in keys if k not in have]
        add("jira_issue", "Feature's Jira issues", True, len(gone) < len(keys),
            f"{len(keys) - len(gone)} of {len(keys)} included." + (f" Excluded or not readable: {', '.join(gone)}." if gone else ""),
            "Check Jira access, or include the issues again.")
    elif feature.jira_key:
        found = any(s.category == "jira_issue" and s.external_id == feature.jira_key for s in live)
        add("jira_issue", "Feature's Jira issue", True, found,
            f"{feature.jira_key} is included." if found else f"{feature.jira_key} could not be read or is excluded.",
            "Check Jira access, or include the issue again.")
    if not feature.files_only:
        stories = [s for s in live if s.category == "jira_issue" and s.doc_type in ("story", "linked")]
        add("user_stories", "User stories and linked issues", False, bool(stories),
            f"{len(stories)} included." if stories else "None found.", "Optional. Add issue links if stories exist.")
    reqs = [s for s in live if s.doc_type in REQ_DOC_TYPES or s.doc_type == "meeting"]     # meeting notes with requirement lines count too
    unread = [s for s in sources if s.doc_type in REQ_DOC_TYPES and s.status != "available"]
    docs = [s for s in live if s.category != "jira_issue"]
    if feature.files_only:      # the person chose the files, so any kind of document will do
        add("requirements_doc", "Uploaded document", True, bool(docs), f"{len(docs)} included." if docs else "No file was uploaded for this feature yet.",
            "Upload files below. Or continue without one and say why.")
    elif topic:   # a platform topic is described by design and operations documents, not by a PRD
        add("requirements_doc", "Source document", True, bool(docs),
            f"{len(docs)} included." if docs else "No page or file describes this topic yet.",
            "Add Confluence links or upload files below. Or continue without one and say why.")
    else:
        add("requirements_doc", "Requirements document (PRD, BRD, FRS or SRS)", True, bool(reqs),
            ", ".join(sorted({"meeting notes" if s.doc_type == "meeting" else s.doc_type.upper() for s in reqs})) + " included." if reqs else
            (f"{', '.join(sorted({s.doc_type.upper() for s in unread}))} linked in Jira but not readable here: "
             + "; ".join(s.title for s in unread[:3]) + "." if unread else
             "No PRD, BRD, FRS or SRS was found in Jira or its linked pages."),
            "Add links or upload files below. If a listed page is one of these, set its type. Or continue without one "
            "and say why.")
    if needs_code:
        inc = [r for r in repos if r.included]
        add("repositories", "Code repositories", True, bool(inc),
            f"{len(inc)} repository(ies) mapped." if inc else "No repository is mapped to this feature.",
            "Add the feature's repositories in the repository list, or say why the code is not available.")
        undecided = [r for r in inc if r.needs_choice or not r.selected_sha]
        if inc:
            add("branches", "Branch and commit for each repository", True, not undecided,
                "Every repository is pinned to a commit." if not undecided else
                f"Choose the branch for {len(undecided)} repository(ies).",
                "Choose a branch for each repository marked 'Choose'.", ackable=False)
    if "D" in (feature.documents or []):
        inc_p = [p for p in postman if p.included]
        add("postman", "Swagger file or Postman collection", False, bool(inc_p),
            f"{len(inc_p)} included: {', '.join(p.name for p in inc_p)}." if inc_p else
            "None added. API documentation will be built from code and specifications only, and will say so.",
            "Optional. Add a Swagger or Postman link, or upload the file.")
    return out


def blocking(exps: list[dict]) -> list[dict]:
    return [e for e in exps if not e["can_continue"]]
