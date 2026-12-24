"""QA Intelligence from test management tools: Xray (Jira) and Zephyr Scale (tools in app/tools/qa_management.py). Read only.

Two connectors, "xray" (setting jql) and "zephyr" (setting project), bring test cases and the result of their latest run. They are recorded
exactly like a JUnit upload or the Jira test connector (app/delivery/test_progress.apply_rows): a case is found by its key or title, added
under the story it names when it is new, and a result is added only when it changed. So Quality and testing, the daily test progress, the
Home card "Tests and bugs", the defects raised from failures and the traceability hub all read them without anything new.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.delivery import connectors, test_progress

SOURCE = {"xray": "xray", "zephyr": "zephyr"}


def apply_tests(db: Session, tenant_id: str, project_id: str, actor: str, source, data: dict, mock: bool) -> dict:
    cfg = (source.defaults or {}).get("connector") or {} if source is not None else {}
    kind = source.kind if source is not None else "xray"
    rows = [{**r, "row": n} for n, r in enumerate(data.get("tests") or [], start=1)]
    out = test_progress.apply_rows(db, tenant_id, project_id, actor, rows, SOURCE.get(kind, kind), cfg.get("environment") or "qa",
                                   cfg.get("release_id") or None, test_progress.jira_mapping(db, tenant_id, project_id))
    errors = [x for x in out["rows"] if x["status"] == "error"]
    name = "Xray" if kind == "xray" else "Zephyr Scale"
    notes = [f"{len(rows)} test case(s) from {name}."] + \
            ([f"{len(errors)} could not be recorded, for example {errors[0]['case'] or errors[0]['title']}: {errors[0]['problem']}"] if errors else [])
    return {"tests": out["counts"], "rows": out["rows"][:200], "notes": notes,
            "summary": f"{name}: {len(rows)} test case(s); " + ", ".join(f"{v} {k}" for k, v in sorted(out["counts"].items())) + "."}


HINT = ("Test cases and the result of their latest run are recorded in Quality and testing, like a JUnit upload: a new case is added "
        "under the story it names, a result only when it changed. Read only: nothing is changed in {tool}.")

connectors.register_kind(connectors.Kind(
    kind="xray", title="Xray (test management in Jira)", tool="xray.tests", needs=("jql",), brings="test results",
    args=lambda cfg: {"jql": cfg["jql"], "limit": 500}, count=lambda d: len(d.get("tests") or []), apply=apply_tests, integration="xray",
    hint=HINT.format(tool="Xray"),
    fields={"jql": "Which Test issues, for example project = DDMD AND issuetype = Test",
            "environment": "Environment of the results (default: qa)", "release_id": "Optional: the release the results belong to"}))
connectors.register_kind(connectors.Kind(
    kind="zephyr", title="Zephyr Scale (test management)", tool="zephyr.tests", needs=("project",), brings="test results",
    args=lambda cfg: {"project": cfg["project"].strip().upper(), "limit": 500}, count=lambda d: len(d.get("tests") or []), apply=apply_tests,
    integration="zephyr", hint=HINT.format(tool="Zephyr Scale"),
    fields={"project": "The Jira project key of the test cases, for example DDMD",
            "environment": "Environment of the results (default: qa)", "release_id": "Optional: the release the results belong to"}))
