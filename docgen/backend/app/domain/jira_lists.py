"""Reading lists of Jira issues: page by page, with only the fields a list needs."""
from __future__ import annotations

import re

MAX_PER_RELEASE = 1000
MAX_FOUND = 300        # issues a title search lists, for Epics and for other tickets
PROJECT_CLAUSE = re.compile(r"""\bproject\s*(?:=|\bin\b)\s*(?:\([^)]*\)|"[^"]*"|'[^']*'|[\w-]+)""", re.I)
LIST_FIELDS = "summary,status,issuetype,parent,fixVersions,updated"   # descriptions are not needed for a list
_ADHOC = re.compile(r"\bad\W{0,3}hoc\b", re.I)


async def read(c, jql: str, limit: int, refresh: bool = False) -> dict:
    """All pages of a search, up to the limit."""
    issues: dict[str, dict] = {}
    token, mock = None, False
    while True:
        args = {"jql": jql, "max_results": 100, "fields": LIST_FIELDS, **({"page_token": token} if token else {})}
        res = await c.tools.call("jira.search", args, allowed={"jira.search"}, refresh=refresh)
        mock = mock or res.mock
        data = (res.data or {}) if res.ok else {}
        issues |= {i["key"]: i for i in data.get("issues", [])}
        token = data.get("next_page")
        if not res.ok or not token or len(issues) >= limit:
            return {"issues": list(issues.values()), "error": None if res.ok else res.error, "mock": mock,
                    "truncated": bool(token)}


def release_jql(settings, release: str) -> str:
    """The features of one quarter."""
    return (f"({settings.jira_feature_jql}) AND {settings.jira_release_jql.replace('{release}', release)} "
            "ORDER BY summary ASC")


def is_adhoc(issue: dict) -> bool:
    """An ad-hoc request says so in its own title or sits under an "Ad-Hoc Requests" initiative."""
    f = issue.get("fields", {})
    parent = ((f.get("parent") or {}).get("fields") or {}).get("summary")
    return any(_ADHOC.search(t or "") for t in (f.get("summary"), parent))


def issue_row(issue: dict) -> dict:
    f = issue.get("fields", {})
    return {"key": issue.get("key"), "summary": f.get("summary"),
            "type": (f.get("issuetype") or {}).get("name"), "status": (f.get("status") or {}).get("name"),
            "fix_versions": [v.get("name") for v in f.get("fixVersions") or []], "updated": f.get("updated")}


_GROUPS = {"new": "todo", "indeterminate": "doing", "done": "done"}
_HOTFIX = re.compile(r"\bhot\W{0,2}fix(es)?\b", re.I)


def ticket_row(issue: dict) -> dict:
    cat = ((issue.get("fields", {}).get("status") or {}).get("statusCategory") or {}).get("key")
    return {**issue_row(issue), "status_group": _GROUPS.get(cat, "other"), "kind": kind_of(issue)}


def kind_of(issue: dict) -> str:
    """Jira has no hotfix type: a hotfix is named so in its title or in the release it shipped with."""
    f = issue.get("fields", {})
    versions = [v.get("name") or "" for v in f.get("fixVersions") or []]
    if _HOTFIX.search(f.get("summary") or "") or any(_HOTFIX.search(v) or re.search(r"\bHF\b", v) for v in versions):
        return "hotfix"
    name = ((f.get("issuetype") or {}).get("name") or "").lower()
    return name if name in ("story", "task", "improvement") else "other"


def safe_words(text: str) -> str:
    """Words for a title search, without the characters that mean something in a Jira text query."""
    words = re.sub(r'[+\-&|!(){}\[\]^~*?:\\/"\']', " ", text).split()
    return " ".join(w.lower() if w in ("AND", "OR", "NOT") else w for w in words)[:100].strip()


async def search_issues(c, text: str, refresh: bool = False) -> dict:
    """Everything that could belong to a feature: Epics whose title has the words, with all of their tickets, and the
    other tickets whose title has them. Tickets are of the types the project lists (JIRA_CHILD_JQL)."""
    s, words = c.settings, safe_words(text)
    project = re.search(PROJECT_CLAUSE, s.jira_feature_jql)
    scope = f"{project.group(0)} AND " if project else ""
    not_sub = "issuetype not in subTaskIssueTypes()"
    epics, loose = await c.workers.gather_io([
        read(c, f'({s.jira_feature_jql}) AND summary ~ "{words}" ORDER BY created DESC', MAX_FOUND, refresh),
        read(c, f'{scope}summary ~ "{words}" AND ({s.jira_child_jql}) AND {not_sub} ORDER BY created DESC', MAX_FOUND, refresh)])
    epics, loose = (r if isinstance(r, dict) else {"issues": [], "error": str(r), "mock": False, "truncated": False}
                    for r in (epics, loose))
    keys = [i["key"] for i in epics["issues"]]
    kids = await c.workers.gather_io(
        read(c, f"parent in ({', '.join(keys[n:n + 50])}) AND ({s.jira_child_jql}) AND {not_sub} ORDER BY created ASC", 5000, refresh)
        for n in range(0, len(keys), 50))
    by_parent: dict[str, list[dict]] = {}
    parts = [epics, loose]
    for r in kids:
        r = r if isinstance(r, dict) else {"issues": [], "error": str(r), "mock": False, "truncated": False}
        parts.append(r)
        for i in r["issues"]:
            by_parent.setdefault((i["fields"].get("parent") or {}).get("key"), []).append(ticket_row(i))
    listed = set(keys) | {k["key"] for rows in by_parent.values() for k in rows}
    tickets = []
    for i in loose["issues"]:
        parent = i["fields"].get("parent") or {}
        if i["key"] not in listed and (i["fields"].get("issuetype") or {}).get("name") != "Epic":
            tickets.append({**ticket_row(i), "parent_key": parent.get("key"),
                            "parent_summary": (parent.get("fields") or {}).get("summary")})
    return {"words": words, "epics": [{**ticket_row(i), "children": by_parent.get(i["key"], [])} for i in epics["issues"]],
            "tickets": tickets, "mock": any(p["mock"] for p in parts), "truncated": any(p["truncated"] for p in parts),
            "error": next((p["error"] for p in parts if p["error"]), None)}
