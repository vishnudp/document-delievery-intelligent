"""Jira as a source of work items (phase 2), through the project's Jira connection of the documentation pipeline.

A Jira source keeps a JQL query. Pulling runs the query (read only), turns each issue into a row with fixed column names, and
stages it exactly like an uploaded spreadsheet: preview, differences, errors, then apply only after approval (import.apply).
So Jira and spreadsheets share one set of rules: matching by key, empty values never clear a field, fields the hub owns
(sync.hub_owned_fields) are never overwritten, changes in the hub after the preview become conflicts.
"""
from __future__ import annotations

import hashlib
import json

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import imports
from app.delivery.models import DiSource, DiSyncRun
from app.delivery.sheets import Table

COLUMNS = ["Key", "Summary", "Issue Type", "Status", "Parent", "Sprint", "Story Points", "Original Estimate (h)", "Remaining (h)", "Assignee",
           "Priority", "Fix Version", "Component", "Start date", "Due date", "Description"]
MAPPING = {"key": "Key", "title": "Summary", "kind": "Issue Type", "status": "Status", "parent": "Parent", "sprint": "Sprint", "story_points": "Story Points",
           "estimate_hours": "Original Estimate (h)", "remaining_hours": "Remaining (h)", "assignee": "Assignee", "priority": "Priority",
           "release": "Fix Version", "module": "Component", "starts_on": "Start date", "due_on": "Due date", "description": "Description"}
POINTS = ("story_points", "customfield_10016", "customfield_10026", "customfield_10028", "customfield_10002")
SPRINT = ("sprint", "customfield_10020", "customfield_10010", "customfield_10007")


class JiraSourceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    jql: str = Field(min_length=3, max_length=2000)
    missing_policy: str = "keep"


def _text(adf) -> str:
    """Plain text of a Jira description (Atlassian Document Format or a string)."""
    if adf is None:
        return ""
    if isinstance(adf, str):
        return adf
    out = []

    def walk(n):
        if isinstance(n, dict):
            if n.get("type") == "text":
                out.append(n.get("text", ""))
            for c in n.get("content", []) or []:
                walk(c)
            if n.get("type") in ("paragraph", "heading", "listItem"):
                out.append("\n")
        elif isinstance(n, list):
            for c in n:
                walk(c)
    walk(adf)
    return "".join(out).strip()


def _hours(seconds) -> str:
    return "" if seconds in (None, "") else f"{round(float(seconds) / 3600, 2):g}"


def row(issue: dict) -> dict:
    f = issue.get("fields") or {}
    sprint = next((f[k] for k in SPRINT if f.get(k)), None)
    if isinstance(sprint, list):
        active = [s for s in sprint if isinstance(s, dict) and s.get("state") in ("active", "future")] or sprint
        sprint = active[-1]
    sprint_name = sprint.get("name", "") if isinstance(sprint, dict) else str(sprint or "")
    points = next((f[k] for k in POINTS if f.get(k) not in (None, "")), "")
    name = lambda x: (x or {}).get("name", "") if isinstance(x, dict) else ""  # noqa: E731
    return {"Key": issue.get("key", ""), "Summary": f.get("summary") or "", "Issue Type": name(f.get("issuetype")), "Status": name(f.get("status")),
            "Parent": ((f.get("parent") or {}).get("key") or f.get("customfield_10014") or ""), "Sprint": sprint_name,
            "Story Points": "" if points == "" else f"{float(points):g}", "Original Estimate (h)": _hours(f.get("timeoriginalestimate")),
            "Remaining (h)": _hours(f.get("timeestimate")), "Assignee": (f.get("assignee") or {}).get("displayName", "") if f.get("assignee") else "",
            "Priority": name(f.get("priority")).lower(), "Fix Version": name((f.get("fixVersions") or [None])[0]),
            "Component": name((f.get("components") or [None])[0]), "Start date": (f.get("startdate") or f.get("customfield_10015") or "")[:10],
            "Due date": (f.get("duedate") or "")[:10], "Description": _text(f.get("description"))[:50_000]}


def save_source(db: Session, tenant_id: str, project_id: str, actor: str, body: JiraSourceIn, s: DiSource | None = None) -> DiSource:
    s = imports.save_source(db, tenant_id, project_id, actor, imports.SourceIn(name=body.name, mapping=MAPPING if s is None else s.mapping,
                            key_column="Key", defaults={"jql": body.jql} if s is None else {**s.defaults, "jql": body.jql},
                            missing_policy=body.missing_policy), s)
    s.kind = "jira"
    return s


async def pull(db: Session, c, tenant_id: str, project_id: str, actor: str, s: DiSource, limit: int = 1000) -> DiSyncRun:
    if s.kind != "jira":
        raise HTTPException(422, "This source is not a Jira source.")
    jql = (s.defaults or {}).get("jql")
    if not jql:
        raise HTTPException(422, "The source has no JQL query.")
    issues, token = [], None
    while len(issues) < limit:
        args = {"jql": jql, "max_results": 100, **({"page_token": token} if token else {})}
        r = await c.tools.call("jira.search", args, allowed={"jira.search"}, refresh=True)
        if not r.ok:
            raise HTTPException(502, f"Jira did not answer: {r.error}")
        data = r.data or {}
        issues += data.get("issues") or []
        token = data.get("nextPageToken")
        if not token or not data.get("issues"):
            break
    rows = [row(i) for i in issues[:limit]]
    notes = [f"{len(rows)} issue(s) from Jira for: {jql}"] + (["Jira is in demonstration mode (mock data)."] if getattr(r, "mock", False) else [])
    table = Table(columns=COLUMNS, rows=rows, sheets=["Jira"], sheet="Jira", notes=notes)
    run = imports.stage(db, tenant_id, project_id, actor, s, f"Jira: {s.name}", table, hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest())
    return imports.preview(db, run, s)


def sources(db: Session, project_id: str) -> list[DiSource]:
    return list(db.scalars(select(DiSource).where(DiSource.project_id == project_id, DiSource.kind == "jira")))
