"""Daily test progress of a sprint: how much of the sprint's testing is done, by feature, what is still pending and what blocks it,
for any day. QA teams used to put this together every morning by hand from their sheets and Jira. Deterministic; no model.

Where the results come from, all into the same records (di_test_runs):
* people, on Quality and testing; JUnit reports from automation;
* a test-results sheet (Excel or CSV) uploaded each day: read_sheet() previews it, apply_rows() records it;
* Jira test issues, through the connector "jira_tests" (app/delivery/connectors.py): its JQL finds the tests, their status gives the
  result (qa.jira_results maps the names). With a schedule (for example every 1440 minutes) it is the daily consolidation, without anyone.
Uploading the same sheet again, or pulling Jira again, adds nothing twice: a result is new only when the case, the day or the result changed.

How a day is worked out (report()):
* Scope: the test cases linked to a work item of the sprint, or to a child of one. Their feature is the epic at the top of the item's
  parent chain, or the item itself when it has none.
* For a day D each case counts with its latest result recorded on or before D, and not before the sprint started: every sprint tests
  its own work. So an earlier day can be shown again exactly as it was.
* Executed = passed + failed. Execution = executed ÷ cases; pass rate = passed ÷ cases. Pending = not run, blocked or failed (a failure
  waits for a fix and a retest). Skipped cases are counted but not pending.
* Expected = the share of the sprint's working days (Monday to Friday) gone by on D. A feature is behind when its execution is more than
  qa.progress_margin below that.
* Blockers: cases whose latest result is blocked, open defects found by the sprint's tests or filed under its items, and blocked items.
"""
from __future__ import annotations

import base64
import re
from collections import Counter
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import config, qa, sheets
from app.delivery.agents.base import Agent, AgentContext, AgentResult, DataQuality, Evidence, Finding, Metric, Proposal, register
from app.delivery.models import DiPeriod, DiTestCase, DiTestRun, DiWorkItem
from app.pipeline.engine import audit

_L = ("platform", "tenant", "business_unit", "project")
config.register(config.Key("qa.progress_margin", "How far behind the expected share a feature may be", "float", 0.15, _L, "QA",
                           minimum=0, maximum=1, help="0.15: a feature whose execution is more than 15 points below the share of the sprint gone by is behind."))
config.register(config.Key("qa.jira_results", "Jira status names and the test result each means", "str",
                           "passed=passed, pass=passed, done=passed, failed=failed, fail=failed, blocked=blocked, skipped=skipped, "
                           "not applicable=skipped, to do=not run, open=not run, in progress=not run", _L, "QA",
                           help="For the connector Jira test cases: name=result, separated by commas. Results: passed, failed, blocked, skipped, not run."))
config.register(config.Key("qa.daily_digest", "Post the day's test progress to Teams after each scheduled pull", "bool", False, _L, "QA",
                           help="Needs notify.teams_webhook. Posted at most once a day per project."))

PENDING = ("not run", "blocked", "failed")
BLOCKING_PRIORITY = ("critical", "blocker", "highest", "high")


def _workdays(a: date, b: date) -> int:
    return sum(1 for i in range((b - a).days + 1) if (a + timedelta(days=i)).weekday() < 5) if b >= a else 0


def active_sprint(db: Session, project_id: str, day: date | None = None) -> DiPeriod | None:
    day = day or date.today()
    rows = list(db.scalars(select(DiPeriod).where(DiPeriod.project_id == project_id, DiPeriod.kind == "sprint").order_by(DiPeriod.starts_on)))
    return (next((p for p in rows if p.starts_on and p.ends_on and p.starts_on <= day <= p.ends_on), None)
            or next((p for p in rows if p.status == "active"), None) or (rows[-1] if rows else None))


def sprint(db: Session, project_id: str, period_id: str | None, day: date | None = None) -> DiPeriod:
    if period_id:
        p = db.get(DiPeriod, period_id)
        if p is None or p.project_id != project_id:
            raise HTTPException(404, "Sprint not found.")
        return p
    p = active_sprint(db, project_id, day)
    if p is None:
        raise HTTPException(409, "The project has no sprint yet. Add one under Plan.")
    return p


class Scope:
    """The test cases of a sprint, their items and features, and every result of those cases. Read once, then asked per day."""

    def __init__(self, db: Session, project_id: str, period: DiPeriod):
        self.period = period
        items = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.archived.is_(False))))
        self.items = {i.id: i for i in items}
        kids: dict[str, list[str]] = {}
        for i in items:
            if i.parent_id:
                kids.setdefault(i.parent_id, []).append(i.id)
        roots = [i.id for i in items if i.period_id == period.id and i.status != "cancelled"]
        seen, stack = set(), list(roots)
        while stack:
            x = stack.pop()
            if x not in seen:
                seen.add(x)
                stack += kids.get(x, [])
        self.in_sprint = seen
        self.cases = [c for c in db.scalars(select(DiTestCase).where(DiTestCase.project_id == project_id, DiTestCase.archived.is_(False)).order_by(DiTestCase.key))
                      if c.item_id in seen]
        ids = [c.id for c in self.cases]
        self.runs = list(db.scalars(select(DiTestRun).where(DiTestRun.case_id.in_(ids)).order_by(DiTestRun.executed_on, DiTestRun.created_at))) if ids else []
        self.bugs = [i for i in items if i.kind == "bug" and i.status not in ("done", "cancelled")
                     and (i.id in seen or (i.parent_id in seen) or i.id in {r.defect_id for r in self.runs if r.defect_id})]

    def feature(self, item_id: str | None) -> DiWorkItem | None:
        i = self.items.get(item_id or "")
        hops = 0
        while i is not None and i.kind != "epic" and i.parent_id in self.items and hops < 10:
            i, hops = self.items[i.parent_id], hops + 1
        return i

    def latest(self, day: date) -> dict[str, DiTestRun]:
        start = self.period.starts_on
        out: dict[str, DiTestRun] = {}
        for r in self.runs:
            if r.executed_on <= day and (start is None or r.executed_on >= start):
                out[r.case_id] = r
        return out


def _state(r: DiTestRun | None) -> str:
    return r.result if r is not None else "not run"


def _counts(states: list[str]) -> dict:
    n = Counter(states)
    total = len(states)
    executed = n["passed"] + n["failed"]
    return {"cases": total, "passed": n["passed"], "failed": n["failed"], "blocked": n["blocked"], "skipped": n["skipped"], "not_run": n["not run"],
            "executed": executed, "pending": n["not run"] + n["blocked"] + n["failed"],
            "execution": round(executed / total, 3) if total else None, "pass_rate": round(n["passed"] / total, 3) if total else None}


def expected_share(period: DiPeriod, day: date) -> float | None:
    if not (period.starts_on and period.ends_on):
        return None
    total = _workdays(period.starts_on, period.ends_on)
    return round(min(1.0, _workdays(period.starts_on, min(day, period.ends_on)) / total), 3) if total else None


def report(db: Session, tenant_id: str, project_id: str, period: DiPeriod, day: date, scope: Scope | None = None) -> dict:
    s = scope or Scope(db, project_id, period)
    now, before = s.latest(day), s.latest(day - timedelta(days=1))
    margin = float(config.value(db, tenant_id, project_id, "qa.progress_margin"))
    exp = expected_share(period, day)
    totals = _counts([_state(now.get(c.id)) for c in s.cases])
    prev = _counts([_state(before.get(c.id)) for c in s.cases])
    by_feature: dict[str, list[DiTestCase]] = {}
    for c in s.cases:
        f = s.feature(c.item_id)
        by_feature.setdefault(f.id if f else "", []).append(c)
    open_bugs = {b.id: b for b in s.bugs}
    features = []
    for fid, cases in by_feature.items():
        f = s.items.get(fid)
        n = _counts([_state(now.get(c.id)) for c in cases])
        under = {c.item_id for c in cases} | {fid}
        bugs = [b for b in open_bugs.values() if b.parent_id in under or b.id in {now[c.id].defect_id for c in cases if c.id in now}]
        status = ("blocked" if n["blocked"] or any(b.priority in BLOCKING_PRIORITY for b in bugs) else "done" if n["passed"] + n["skipped"] == n["cases"]
                  else "behind" if exp is not None and (n["execution"] or 0) < exp - margin else "on track")
        features.append({"id": fid or None, "key": f.key if f else "", "title": f.title if f else "Not linked to a feature", "kind": f.kind if f else "",
                         **n, "open_defects": len(bugs), "status": status})
    features.sort(key=lambda x: (["blocked", "behind", "on track", "done"].index(x["status"]), x["execution"] or 0, x["key"]))
    pending, blockers = [], []
    for c in s.cases:
        r = now.get(c.id)
        st = _state(r)
        item = s.items.get(c.item_id or "")
        f = s.feature(c.item_id)
        if st in PENDING:
            pending.append({"case": c.key, "title": c.title, "priority": c.priority, "state": st, "item": item.key if item else "", "feature": f.key if f else "",
                            "last_on": r.executed_on.isoformat() if r else None, "by": r.executed_by if r else "", "note": (r.note if r else "")[:300]})
        if st == "blocked":
            blockers.append({"kind": "blocked test", "key": c.key, "title": c.title, "detail": (r.note or "No reason given")[:300], "priority": c.priority,
                             "since": r.executed_on.isoformat()})
    for b in open_bugs.values():
        blockers.append({"kind": "open defect", "key": b.key, "title": b.title, "detail": f"{b.priority or 'no priority'}, {b.status}", "priority": b.priority or "",
                         "since": b.created_at.date().isoformat() if b.created_at else None})
    for i in (s.items[x] for x in s.in_sprint):
        if i.status == "blocked":
            blockers.append({"kind": "blocked item", "key": i.key, "title": i.title, "detail": "Work item is blocked", "priority": i.priority or "", "since": None})
    rank = {"blocked test": 0, "open defect": 1, "blocked item": 2}
    blockers.sort(key=lambda x: (x["priority"] not in BLOCKING_PRIORITY, rank[x["kind"]], x["key"]))
    pending.sort(key=lambda x: (["blocked", "failed", "not run"].index(x["state"]), ["critical", "high", "medium", "low"].index(x["priority"]) if x["priority"] in ("critical", "high", "medium", "low") else 4, x["case"]))
    today = [r for r in s.runs if r.executed_on == day]
    last = max((r.executed_on for r in s.runs if r.executed_on <= day), default=None)
    return {
        "period": {"id": period.id, "name": period.name, "starts_on": period.starts_on.isoformat() if period.starts_on else None,
                   "ends_on": period.ends_on.isoformat() if period.ends_on else None, "status": period.status},
        "day": day.isoformat(), "expected": exp, "margin": margin, "totals": totals,
        "change": {"execution": round((totals["execution"] or 0) - (prev["execution"] or 0), 3) if totals["cases"] else None,
                   "pass_rate": round((totals["pass_rate"] or 0) - (prev["pass_rate"] or 0), 3) if totals["cases"] else None,
                   "executed": totals["executed"] - prev["executed"]},
        "on_the_day": {"results": len(today), **{k: sum(1 for r in today if r.result == k) for k in qa.RESULTS},
                       "sources": dict(Counter(r.source for r in today)), "people": sorted({r.executed_by for r in today})},
        "features": features, "pending": pending, "blockers": blockers,
        "data": {"items_in_sprint": len(s.in_sprint), "cases": len(s.cases), "last_result_on": last.isoformat() if last else None,
                 "stale": bool(last and (day - last).days > 2 and day <= (period.ends_on or day)),
                 "items_without_cases": sum(1 for x in s.in_sprint if s.items[x].kind in ("story", "task", "requirement") and x not in {c.item_id for c in s.cases})},
    }


def series(db: Session, project_id: str, period: DiPeriod, until: date | None = None) -> list[dict]:
    """Execution and pass rate on each day of the sprint up to `until` (today), for the trend."""
    s = Scope(db, project_id, period)
    end = min(until or date.today(), period.ends_on or date.today())
    start = period.starts_on or (min((r.executed_on for r in s.runs), default=end))
    out, d = [], start
    while d <= end and len(out) < 200:
        n = _counts([_state(s.latest(d).get(c.id)) for c in s.cases])
        out.append({"day": d.isoformat(), "execution": n["execution"], "pass_rate": n["pass_rate"], "executed": n["executed"], "blocked": n["blocked"],
                    "expected": expected_share(period, d)})
        d += timedelta(days=1)
    return out


def _pct(x: float | None) -> str:
    return "–" if x is None else f"{round(x * 100)}%"


def summary(r: dict) -> str:
    t = r["totals"]
    if not t["cases"]:
        return f"{r['period']['name']} has no test cases linked to its work items yet."
    ch = r["change"]["execution"]
    return (f"{r['period']['name']}, {r['day']}: {t['executed']} of {t['cases']} test cases executed ({_pct(t['execution'])}"
            + (f", {'+' if ch >= 0 else ''}{round(ch * 100)} points on the day before" if ch else "") + f"), {t['passed']} passed ({_pct(t['pass_rate'])}). "
            f"Pending: {t['pending']} ({t['not_run']} not run, {t['blocked']} blocked, {t['failed']} failed)."
            + (f" Expected by now: {_pct(r['expected'])}." if r["expected"] is not None else "")
            + (f" Blockers: {len(r['blockers'])}." if r["blockers"] else " No blockers."))


def markdown(r: dict, project: str) -> str:
    t = r["totals"]
    lines = [f"# Daily test progress: {project}, {r['period']['name']}", "", f"Day: {r['day']}  ", f"Sprint: {r['period']['starts_on'] or '?'} to {r['period']['ends_on'] or '?'}", "",
             summary(r), "", "| | Cases | Passed | Failed | Blocked | Not run | Skipped | Executed | Pass rate | Status |", "|---|---|---|---|---|---|---|---|---|---|"]
    lines.append(f"| **All** | {t['cases']} | {t['passed']} | {t['failed']} | {t['blocked']} | {t['not_run']} | {t['skipped']} | {_pct(t['execution'])} | {_pct(t['pass_rate'])} | |")
    for f in r["features"]:
        lines.append(f"| {f['key']} {f['title']} | {f['cases']} | {f['passed']} | {f['failed']} | {f['blocked']} | {f['not_run']} | {f['skipped']} | "
                     f"{_pct(f['execution'])} | {_pct(f['pass_rate'])} | {f['status']} |")
    if r["blockers"]:
        lines += ["", "## Blockers", ""] + [f"- **{b['key']}** ({b['kind']}): {b['title']}. {b['detail']}" for b in r["blockers"]]
    if r["pending"]:
        lines += ["", "## Pending", "", "| Case | Title | Story | State | Last result | Note |", "|---|---|---|---|---|---|"]
        lines += [f"| {p['case']} | {p['title']} | {p['item']} | {p['state']} | {p['last_on'] or '–'} | {p['note'].replace('|', '/')} |" for p in r["pending"]]
    lines += ["", "Each case counts with its latest result on or before the day, recorded since the sprint started. Executed = passed + failed."]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ results from a sheet or from Jira

COLUMNS = ["Test case ID", "Title", "Story", "Result", "Executed on", "Executed by", "Environment", "Defect", "Note"]
HEADERS = {
    "case": ("test case id", "test id", "tc id", "case id", "test case key", "case key", "key", "id", "tc no", "test case no"),
    "title": ("title", "test case", "test case name", "test case title", "summary", "name", "scenario", "test scenario"),
    "story": ("story", "story key", "story id", "user story", "requirement", "requirement id", "jira", "jira id", "linked story", "feature", "feature key", "work item"),
    "result": ("result", "status", "execution status", "test result", "outcome", "test status"),
    "date": ("executed on", "execution date", "date", "run date", "tested on", "test date"),
    "by": ("executed by", "tester", "tested by", "qa", "assignee", "owner"),
    "environment": ("environment", "env"),
    "defect": ("defect", "bug", "defect id", "bug id", "defect key"),
    "note": ("note", "notes", "comment", "comments", "remarks", "actual result"),
}
RESULT_WORDS = {"passed": ("pass", "passed", "ok", "success", "successful", "done"), "failed": ("fail", "failed", "failure", "error"),
                "blocked": ("blocked", "block", "on hold"), "skipped": ("skip", "skipped", "na", "n/a", "not applicable", "deferred", "descoped"),
                "not run": ("not run", "no run", "not executed", "pending", "to do", "todo", "open", "in progress", "")}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9/ ]", "", (s or "").lower().replace("_", " ")).strip()


def result_of(text: str, mapping: dict[str, str] | None = None) -> str | None:
    w = _norm(text)
    if mapping and w in mapping:
        return mapping[w]
    return next((k for k, ws in RESULT_WORDS.items() if w in ws), None)


def jira_mapping(db: Session, tenant_id: str, project_id: str) -> dict[str, str]:
    out = {}
    for part in str(config.value(db, tenant_id, project_id, "qa.jira_results") or "").split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            if v.strip() in (*qa.RESULTS, "not run"):
                out[_norm(k)] = v.strip()
    return out


def _date(v: str) -> date | None:
    v = (v or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(v[:10] if fmt == "%Y-%m-%d" else v, fmt).date()
        except ValueError:
            continue
    if re.fullmatch(r"\d{5}(\.0+)?", v):       # an Excel day number
        return date(1899, 12, 30) + timedelta(days=int(float(v)))
    return None


class SheetIn(BaseModel):
    file_name: str = Field(min_length=1, max_length=300)
    content_base64: str = Field(min_length=1, max_length=14_000_000)
    sheet: str | None = None
    environment: str = Field(default="qa", max_length=40)
    release_id: str | None = None
    apply: bool = False


def read_sheet(body: SheetIn) -> tuple[list[dict], dict[str, str], list[str]]:
    """The rows of a test-results sheet in fixed names (case, title, story, result, date, by, environment, defect, note), the columns found."""
    try:
        raw = base64.b64decode(body.content_base64, validate=True)
    except ValueError as e:
        raise HTTPException(422, "The file could not be read.") from e
    table = sheets.read(body.file_name, raw, body.sheet)
    found: dict[str, str] = {}
    for col in table.columns:
        n = _norm(col)
        for k, names in HEADERS.items():
            if k not in found and n in names:
                found[k] = col
                break
    if "result" not in found or not ({"case", "title"} & set(found)):
        raise HTTPException(422, "The sheet needs a Result column and a Test case ID or Title column. Download the template for the names it knows.")
    rows = [{k: str(r.get(col, "") or "").strip() for k, col in found.items()} | {"row": n} for n, r in enumerate(table.rows, start=2)]
    return rows, found, table.notes


def apply_rows(db: Session, tenant_id: str, project_id: str, actor: str, rows: list[dict], source: str, environment: str = "qa",
               release_id: str | None = None, mapping: dict[str, str] | None = None, write: bool = True) -> dict:
    """Preview (write=False) or record test results given as rows. A case is found by its key, else by its title; an unknown one is added
    under the story named in the row. A result is new only when the case has no result of that kind on that day from this source."""
    items = {i.key.upper(): i for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id))}
    cases = list(db.scalars(select(DiTestCase).where(DiTestCase.project_id == project_id)))
    by_key = {c.key.upper(): c for c in cases}
    by_title = {c.title.strip().lower(): c for c in cases}
    have = {(r.case_id, r.executed_on, r.result, r.source) for r in db.scalars(select(DiTestRun).where(DiTestRun.project_id == project_id, DiTestRun.source == source))}
    envs = config.value(db, tenant_id, project_id, "qa.environments")
    out = []
    counts = Counter()
    for r in rows[:5000]:
        key, title = (r.get("case") or "").strip(), (r.get("title") or "").strip()
        res = result_of(r.get("result", ""), mapping)
        day = _date(r.get("date", "")) or date.today()
        story = items.get((r.get("story") or "").strip().upper()) if r.get("story") else None
        case = by_key.get(key.upper()) if key else None
        case = case or (by_title.get(title.lower()) if title else None)
        line = {"row": r.get("row"), "case": key or (case.key if case else ""), "title": title or (case.title if case else ""), "story": story.key if story else (r.get("story") or ""),
                "result": res, "executed_on": day.isoformat(), "by": r.get("by") or "", "status": "", "problem": ""}
        if res is None:
            line.update(status="error", problem=f"Result '{r.get('result')}' is not known: use passed, failed, blocked, skipped or not run.")
        elif day > date.today():
            line.update(status="error", problem="The date is in the future.")
        elif case is None and len(title) < 3:
            line.update(status="error", problem="An unknown case needs a title.")
        elif r.get("story") and story is None:
            line.update(status="error", problem=f"No work item {r.get('story')} in this project.")
        elif case is not None and res != "not run" and (case.id, day, res, source) in have:
            line["status"] = "unchanged"
        else:
            line["status"] = ("new case" if case is None else "linked" if story and case.item_id != story.id else "result") if res != "not run" or case is None else "not run"
        counts[line["status"]] += 1
        out.append(line)
        if not write or line["status"] in ("error", "unchanged") or (line["status"] == "not run" and case is not None):
            continue
        if case is None:
            case = qa.save_case(db, tenant_id, project_id, actor, qa.CaseIn(title=title[:500], key=key[:60], item_id=story.id if story else None))
            by_key[case.key.upper()] = case
            by_title[case.title.lower()] = case
        elif story and case.item_id != story.id:
            case.item_id = story.id
        if res != "not run":
            env = next((e for e in envs if e.lower() == (r.get("environment") or environment).lower()), environment)
            run = qa.record(db, case, actor, qa.RunIn(result=res, environment=env, executed_on=day, release_id=release_id, note=(r.get("note") or "")[:4000]), source=source)
            if r.get("by"):
                run.executed_by = r["by"][:120]
            if r.get("defect") and (bug := items.get(r["defect"].strip().upper())) and bug.kind == "bug":
                run.defect_id = bug.id
            have.add((case.id, day, res, source))
    if write:
        audit(db, "di.test.consolidated", tenant_id=tenant_id, workspace_id=project_id, actor=actor, source=source, **{k.replace(" ", "_"): v for k, v in counts.items()})
    return {"rows": out, "counts": dict(counts), "applied": write}


def jira_rows(issues: list[dict]) -> list[dict]:
    """Jira test issues as rows: the story is the issue a 'tests' link points to, else the parent; the day is when it was last updated."""
    out = []
    for i in issues:
        f = i.get("fields") or {}
        story = ""
        for link in f.get("issuelinks") or []:
            t = link.get("type") or {}
            for side, word in (("outwardIssue", t.get("outward", "")), ("inwardIssue", t.get("inward", ""))):
                if link.get(side) and re.search(r"\btest", word or "", re.I) and not re.search(r"\bis tested by\b", word or "", re.I):
                    story = story or link[side].get("key", "")
        story = story or (f.get("parent") or {}).get("key", "")
        out.append({"case": i.get("key", ""), "title": f.get("summary") or "", "story": story, "result": ((f.get("status") or {}).get("name") or ""),
                    "date": (f.get("updated") or "")[:10], "by": ((f.get("assignee") or {}).get("displayName") or "") if f.get("assignee") else ""})
    return out


def template() -> str:
    return ",".join(COLUMNS) + "\nTC-101,Sign in with a valid password,DDMD-12,Passed,2026-12-18,Asha,qa,,\nTC-102,Sign in with a wrong password,DDMD-12,Blocked,2026-12-18,Asha,qa,,Login service down on QA\n"


# ------------------------------------------------------------------ the agent

class Params(BaseModel):
    period_id: str | None = None      # the sprint; empty: the sprint running on the day
    day: date | None = None           # empty: today
    propose: bool = False             # put advice in the register when the sprint's testing is behind or blocked


class TestProgress(Agent):
    key = "test_progress"
    title = "Daily test progress"
    module = "qa"
    description = "How much of the sprint's testing is done on a day, by feature: executed, passed, pending and what blocks it"
    Params = Params

    async def run(self, ctx: AgentContext, params: Params) -> AgentResult:
        day = params.day or date.today()
        p = sprint(ctx.db, ctx.project_id, params.period_id, day)
        r = report(ctx.db, ctx.tenant_id, ctx.project_id, p, day)
        t = r["totals"]
        res = AgentResult(summary=summary(r), data_as_of=r["data"]["last_result_on"],
                          assumptions=["Each case counts with its latest result on or before the day, recorded since the sprint started.",
                                       "Executed = passed + failed; blocked and not run are pending, and so is a failure until it is retested."])
        res.metrics = [
            Metric(key="qa.cases", title="Test cases in the sprint", value=t["cases"], unit="cases", inputs={"items_in_sprint": r["data"]["items_in_sprint"]}),
            Metric(key="qa.execution", title="Executed", value=t["execution"], unit="share", formula="(passed + failed) / cases", inputs={"passed": t["passed"], "failed": t["failed"], "cases": t["cases"]}),
            Metric(key="qa.pass_rate", title="Passed", value=t["pass_rate"], unit="share", formula="passed / cases", inputs={"passed": t["passed"], "cases": t["cases"]}),
            Metric(key="qa.pending", title="Pending", value=t["pending"], unit="cases", formula="not run + blocked + failed", inputs={k: t[k] for k in ("not_run", "blocked", "failed")}),
            Metric(key="qa.blocked", title="Blocked", value=t["blocked"], unit="cases"),
            Metric(key="qa.expected", title="Expected by now", value=r["expected"], unit="share", formula="working days gone by / working days of the sprint",
                   inputs={"starts_on": r["period"]["starts_on"], "ends_on": r["period"]["ends_on"], "day": r["day"]}),
        ]
        for f in r["features"]:
            if f["status"] in ("blocked", "behind"):
                res.findings.append(Finding(statement=f"{f['key'] or 'Unlinked cases'} {f['title']}: {f['status']}, {_pct(f['execution'])} executed, {f['blocked']} blocked, "
                                            f"{f['open_defects']} open defect(s).", severity="problem" if f["status"] == "blocked" else "warning",
                                            evidence=[Evidence(ref=f"work_item:{f['id']}", text=f["title"])] if f["id"] else []))
        for b in r["blockers"][:10]:
            res.findings.append(Finding(statement=f"{b['kind'].capitalize()} {b['key']}: {b['title']} ({b['detail']}).", severity="warning"))
        if r["data"]["stale"]:
            res.findings.append(Finding(statement=f"No result has been recorded since {r['data']['last_result_on']}: the figures may be out of date.", severity="warning"))
        n = t["cases"]
        res.data_quality = DataQuality(records=n, sample_size=n, completeness=round(1 - r["data"]["items_without_cases"] / max(1, r["data"]["items_in_sprint"]), 3),
                                       grade="good" if n >= 10 and not r["data"]["stale"] else "fair" if n else "unknown",
                                       notes=[f"{r['data']['items_without_cases']} item(s) of the sprint have no test case."] if r["data"]["items_without_cases"] else [])
        res.confidence = "high" if n >= 10 and not r["data"]["stale"] else "medium" if n else "insufficient"
        res.confidence_reason = "Worked out from the recorded results." if n else "The sprint has no test cases linked to its work items."
        behind = [f for f in r["features"] if f["status"] in ("blocked", "behind")]
        if params.propose and n and behind:
            res.proposals.append(Proposal(action="advice", title=f"Testing of {p.name} needs attention: {len(behind)} feature(s) behind or blocked",
                                          summary=summary(r), payload={"period_id": p.id, "day": r["day"]}, risk="low",
                                          evidence=[Evidence(ref=f"work_item:{f['id']}", text=f["title"]) for f in behind if f["id"]][:10]))
        return res


register(TestProgress())


# ------------------------------------------------------------------ the daily notice

def digest(db: Session, tenant_id: str, project_id: str, project_name: str) -> str | None:
    """The day's progress as one Teams message, once a day, when qa.daily_digest is on and a webhook is set. Returns what was sent."""
    import threading

    import httpx

    from app.delivery.models import DiSource
    if not config.value(db, tenant_id, project_id, "qa.daily_digest"):
        return None
    url = config.value(db, tenant_id, project_id, "notify.teams_webhook")
    p = active_sprint(db, project_id)
    if not url or not str(url).startswith("https://") or p is None:
        return None
    marker = db.scalar(select(DiSource).where(DiSource.project_id == project_id, DiSource.kind == "jira_tests"))
    today = date.today().isoformat()
    if marker is not None:
        if (marker.defaults or {}).get("digest_on") == today:
            return None
        marker.defaults = {**(marker.defaults or {}), "digest_on": today}
    text = f"{project_name}: {summary(report(db, tenant_id, project_id, p, date.today()))} Open Delivery → Quality and testing for the details."
    threading.Thread(target=lambda: httpx.post(url, json={"text": text}, timeout=10), daemon=True).start()
    return text
