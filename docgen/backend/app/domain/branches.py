"""'Latest relevant branch' selection for a repository and feature (step 6).

Never assumes main or master. The choice and its reason are recorded, and when two branches could
reasonably be the answer the user must choose.
"""
from __future__ import annotations

import re
from datetime import datetime

PAGE = 100
MAX_PAGES = 10
MAX_DATED = 60   # branches whose last commit date is read (one request each)

# also release-1.2 and cbrelease-4.8.42, but not cbrelease-4.8.42-KB-16056, which is work on top of a release
INTEGRATION = re.compile(r"^(main|master|develop|development|dev|release/.+|releases/.+|staging|[a-z]*release[-_]?v?\d+([._]\d+)*)$", re.I)
MERGED_DAYS = 90     # a feature branch this much older than the newest release is probably merged
IGNORED = re.compile(r"^(experiment|experiments|spike|tmp|temp|wip|sandbox|dependabot|renovate)/", re.I)


def feature_terms(name: str | None, *keys: str | None) -> list[str]:
    terms = [k.lower() for k in keys if k]
    if name:
        terms.append(re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-"))
    return [t for t in terms if len(t) >= 3]


async def list_branches(tools, repo: str) -> tuple[list[dict], bool, str | None]:
    """Every branch of a repository (up to MAX_PAGES pages): (rows, mock, error)."""
    rows: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        r = await tools.call("git.list_branches", {"repo": repo, "per_page": PAGE, "page": page})
        if not r.ok or not isinstance(r.data, list):
            return rows, r.mock, r.error or "The branches could not be read."
        rows += r.data
        if len(r.data) < PAGE:
            break
    return rows, r.mock, None


def newest_first(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda b: b.get("date") or "", reverse=True)


async def branch_dates(tools, repo: str) -> tuple[list[dict] | None, bool, str | None]:
    """Every branch with its latest commit and date, newest first; None when the server cannot say that in one go."""
    r = await tools.call("git.branch_heads", {"repo": repo})
    if not r.ok or not isinstance(r.data, list):
        return None, r.mock, r.error
    return newest_first(r.data), r.mock, None


def rank(names: list[str], terms: list[str]) -> list[str]:
    """Most useful first: branches that mention a feature, then integration branches, then the rest. Within each
    group the highest name comes first (4.8.42 before 4.8.9), so the newest of many release branches is read."""
    def version(n: str) -> list:
        return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", n)]
    order = {"feature": 0, "integration": 1, "other": 2, "ignored": 3}
    return sorted(sorted(names, key=version, reverse=True), key=lambda n: order[classify(n, terms)])


def classify(branch: str, terms: list[str]) -> str:
    b = branch.lower()
    if IGNORED.match(branch):
        return "ignored"
    if any(t in b for t in terms):
        return "feature"
    if INTEGRATION.match(branch):
        return "integration"
    return "other"


def _days(older: str | None, newer: str | None) -> int:
    try:
        return (datetime.fromisoformat((newer or "")[:10]) - datetime.fromisoformat((older or "")[:10])).days
    except ValueError:
        return 0


def choose(branches: list[dict], default_branch: str | None, terms: list[str], policy: str | None = None,
           repo_branch: str | None = None) -> dict:
    """branches: [{name, sha, date}]. Returns selection with candidates, rationale and needs_choice."""
    rows = sorted([{**b, "category": classify(b["name"], terms)} for b in branches],
                  key=lambda b: b.get("date") or "", reverse=True)
    cands = [b for b in rows if b["category"] in ("feature", "integration")][:6]
    if cands:      # the newest work of the repository can be on a branch whose name says nothing
        cands = newest_first([*cands, *[b for b in rows if b["category"] == "other" and b.get("date")][:4]])
    ignored = [b["name"] for b in rows if b["category"] == "ignored"]
    if repo_branch:   # set by a user for this repository: never replaced by a guess
        pick = next((b for b in rows if b["name"] == repo_branch), None)
        return {"candidates": cands or rows[:6], "selected": pick, "needs_choice": pick is None, "ignored": [],
                "rationale": f"Set for this repository, at its most recent commit ({pick.get('date')})." if pick else
                f"The branch set for this repository, '{repo_branch}', was not found. Choose another one."}
    pick, needs, why = None, False, ""
    if policy:
        pick = next((b for b in rows if b["name"] == policy), None)
        if pick:
            why = f"The project setting says to analyse '{policy}'."
    if not pick:
        feat = [b for b in rows if b["category"] == "feature"]
        integ = [b for b in rows if b["category"] == "integration"]
        if feat:
            pick = feat[0]
            why = f"'{pick['name']}' mentions this feature and has its most recent commit ({pick.get('date')})."
            newer = [b for b in integ if (b.get("date") or "") > (pick.get("date") or "")]
            if newer and (old := _days(pick.get("date"), newer[0].get("date"))) > MERGED_DAYS:
                needs = True
                why = (f"'{newer[0]['name']}' has the most recent commit ({newer[0].get('date')}). '{pick['name']}' mentions this feature, but is "
                       f"{old} days older, so its work is probably merged. Confirm the right one.")
                pick = newer[0]
            elif newer:
                needs = True
                why += (f" '{newer[0]['name']}' has a newer commit ({newer[0].get('date')}) and may already contain "
                        "this work merged. Choose which one to analyse.")
            elif len(feat) > 1:
                needs = True
                why += f" {len(feat)} branches mention this feature; confirm the right one."
        elif integ:
            pick = integ[0]
            why = (f"No branch mentions this feature. '{pick['name']}' has the most recent commit among the integration "
                   f"branches ({pick.get('date')}).")
            if default_branch and pick["name"] != default_branch:
                why += f" The default branch is '{default_branch}'; it was not assumed to be the deployed code."
        elif rows:
            needs = True
            why = "No feature or integration branch was found. Choose the branch to analyse."
        else:
            needs = True
            why = "No branches could be read."
    if pick and pick["category"] == "ignored":
        needs = True
    newest = next((b for b in rows if b["category"] != "ignored" and b.get("date")), None)
    if pick and newest and pick.get("date") and newest["date"] > pick["date"] and newest["name"] not in why:
        why += f" The newest commit of this repository is in '{newest['name']}' ({newest['date']})."
    return {"candidates": cands or rows[:6], "selected": pick, "needs_choice": needs, "rationale": why,
            "ignored": ignored}
