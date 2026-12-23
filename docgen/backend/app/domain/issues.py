"""The Jira issues of a feature: one (`jira_key`) or several documented together (`jira_issues`)."""
from __future__ import annotations

from app.domain.features import issue_fields


def jira_url(settings, key: str) -> str | None:
    return f"{settings.jira_base_url.rstrip('/')}/browse/{key}" if settings.jira_base_url else None


def jira_keys(f) -> list[str]:
    """Every issue of a feature. Works for a run's feature, a feature of the list, and a dict of either."""
    get = f.get if isinstance(f, dict) else lambda k: getattr(f, k)
    return [i["key"] for i in get("jira_issues") or []] or ([get("jira_key")] if get("jira_key") else [])


async def read_issues(c, keys: list[str], name: str | None) -> tuple[dict, list[str]]:
    """Feature fields for these issues, and what could not be read. One issue gives the feature its Jira title; several
    become one feature under `name`. A ticket whose Epic is also chosen is left out: the Epic brings its tickets."""
    keys = list(dict.fromkeys(keys))
    found = await c.workers.gather_io(c.tools.call("jira.get_issue", {"key": k}, allowed={"jira.get_issue"}) for k in keys)
    problems = [f"{k} could not be read from Jira: {r if isinstance(r, BaseException) else r.error}"
                for k, r in zip(keys, found) if isinstance(r, BaseException) or not r.ok]
    ok = [(k, issue_fields(r.data), r.mock) for k, r in zip(keys, found) if not isinstance(r, BaseException) and r.ok]
    ok = [x for x in ok if x[1]["parent_key"] not in keys]
    if not ok:
        return {}, problems
    url = lambda k, mock: None if mock else jira_url(c.settings, k)
    if len(ok) == 1:
        key, fields, mock = ok[0]
        return {**fields, "jira_key": key, "jira_issues": [], "mock": mock, "url": url(key, mock)}, problems
    return {"name": name, "jira_key": None, "issue_type": None, "jira_status": None, "parent_key": None, "url": None,
            "fix_versions": list(dict.fromkeys(v for _, f, _ in ok for v in f["fix_versions"])),
            "jira_updated": max((f["jira_updated"] or "" for _, f, _ in ok)) or None, "mock": any(m for *_, m in ok),
            "jira_issues": [{"key": k, "summary": f["name"], "type": f["issue_type"], "status": f["jira_status"], "url": url(k, m)}
                            for k, f, m in ok]}, problems
