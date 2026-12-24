"""Routes of phases 3 to 6, on the same routers as app/delivery/api.py (imported at its end).

Every write checks the permission and that the module is on; everything that changes delivery figures or commits the project
goes through the Decision and Approval Register.
"""
from __future__ import annotations

from datetime import date

from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db, get_tenant_id, organisation_admin
from app.container import Container
from app.delivery import (capacity, estimation_report, finance, governance, imports, jira_source, maturity, meetings, portfolio, qa, reports, sizing, work,
                          writeback)
from app.delivery import test_progress as test_progress_mod
from app.delivery.api import _on, _ws, organisation, project
from app.delivery.models import (DiBaseline, DiDeployment, DiMaturityAssessment, DiMeeting, DiPeriod, DiPerson, DiQualityMeasure, DiRate, DiReport,
                                 DiTestCase, DiTestRun, DiUatSignoff, DiWorkItem)
from app.pipeline.engine import audit
from app.roles import can, require


from app.delivery.similar import SuggestIn as SuggestBody


def _gate(db: Session, c: Container, ws_id: str, actor: str, perm: str, what: str, module: str):
    require(db, ws_id, actor, perm, what)
    ws = _ws(db, ws_id)
    _on(db, c, ws, "delivery")
    if module != "delivery":
        _on(db, c, ws, module)
    return ws


def _see(db: Session, c: Container, ws_id: str, module: str):
    ws = _ws(db, ws_id)
    _on(db, c, ws, module)
    return ws


# ============================================================================ sizing versions, baselines, trends

@project.get("/sizing/versions")
def sizing_versions(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Lists the saved versions of the project's sizing table (hours per T-shirt size), newest first.
    Records a new version first when the settings differ from the last one. Returns {versions: [...]}."""
    ws = _see(db, c, ws_id, "estimation")
    out = sizing.versions(db, ws.tenant_id, ws.id, actor)
    db.commit()
    return {"versions": out}


class RestoreIn(BaseModel):
    version: int = Field(ge=1)
    reason: str = Field(default="", max_length=2000)


@project.post("/sizing/restore", status_code=201)
def sizing_restore(ws_id: str, body: RestoreIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Proposes going back to an earlier sizing table version in the Decisions register; nothing changes until a person approves it.
    Body: version (the version number) and reason (optional). Returns the proposed decision."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "propose a sizing table", "estimation")
    d = governance.propose(db, ws.tenant_id, ws.id, "sizing.restore", {"version": body.version}, actor=actor,
                           title=f"Go back to sizing table version {body.version}", summary=body.reason)
    db.commit()
    return governance.view(d)


@project.get("/baselines")
def baselines(ws_id: str, period_id: str | None = None, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists the frozen baselines of the project, newest first. Query period_id limits the list to one period.
    Each baseline has its totals, the sizing version used, the decision that froze it and its items. Returns {baselines: [...]}."""
    ws = _see(db, c, ws_id, "estimation")
    q = select(DiBaseline).where(DiBaseline.project_id == ws.id)
    if period_id:
        q = q.where(DiBaseline.period_id == period_id)
    return {"baselines": [sizing.baseline_view(b) for b in db.scalars(q.order_by(DiBaseline.created_at.desc()))]}


@project.post("/baselines", status_code=201)
def freeze_baseline(ws_id: str, body: sizing.Freeze, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Proposes freezing the baseline of a period (its items and their estimates now become what was committed).
    Body: period_id and name (optional). Goes to the Decisions register; nothing is frozen until a person approves it. Returns the decision."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "propose a baseline", "estimation")
    p = work.period(db, ws.id, body.period_id)
    d = governance.propose(db, ws.tenant_id, ws.id, "baseline.freeze", body.model_dump(), actor=actor, title=f"Freeze the baseline of {p.name}",
                           summary="The items of the period and their estimates now are kept as what was committed.", period_id=p.id)
    db.commit()
    return governance.view(d)


@project.get("/baselines/{baseline_id}/compare")
def baseline_compare(ws_id: str, baseline_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Compares a frozen baseline with the period as it is now ("Plan" screen).
    Returns the baseline, the totals now, items added, removed and re-estimated, items delivered and the say/do ratio."""
    ws = _see(db, c, ws_id, "estimation")
    b = db.get(DiBaseline, baseline_id)
    if b is None or b.project_id != ws.id:
        raise HTTPException(404, "Baseline not found.")
    return sizing.compare(db, ws.tenant_id, ws.id, b)


@project.get("/dashboard")
def project_dashboard(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """The project dashboard: headline tiles such as scope done by estimate, decisions waiting,
    open critical and high bugs, and deployments that succeeded in the last 30 days.
    Read only. Returns {tiles: [...]} and the other panels of the Dashboard screen."""
    from app.delivery.dashboard import dashboard
    ws = _see(db, c, ws_id, "delivery")
    return dashboard(db, ws.tenant_id, ws.id)


@project.get("/periods/{period_id}/burndown")
def sprint_burndown(ws_id: str, period_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """The burndown of one sprint: remaining hours per working day against the ideal line.
    The period must be a sprint with start and end dates (HTTP 422 otherwise). Returns the period, its dates, status and the daily series."""
    from app.delivery import burndown
    ws = _see(db, c, ws_id, "delivery")
    return burndown.sprint(db, ws.tenant_id, ws.id, work.period(db, ws.id, period_id))


@project.get("/trends")
def trends(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Estimation trends quarter by quarter: effort against estimate, say/do and related ratios, with the formulas used.
    Read only. Returns {quarters: [...], formulas: {...}}."""
    ws = _see(db, c, ws_id, "estimation")
    return reports.trends(db, ws.tenant_id, ws.id)


@project.get("/estimation/sheet")
def estimation_sheet(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Every work item with its estimate figures, ready to be edited in place on the Estimation screen.
    Also returns the hours per T-shirt size, the quarters and the allowed revision reasons. Read only."""
    ws = _see(db, c, ws_id, "estimation")
    return estimation_report.sheet(db, ws.tenant_id, ws.id)


@project.post("/estimation/suggest")
def estimation_suggest(ws_id: str, body: SuggestBody, request: Request, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """An estimate suggested from similar finished items. Reads only (a POST for the text of the item); the person saves an
    estimate if they agree. Other projects are compared only when the person may see them."""
    from app.delivery import similar
    ws = _see(db, c, ws_id, "estimation")
    may_see = request.state.projects[1]          # the projects of this organisation the person may see (set by the sign-in guard)
    return similar.suggest(db, ws.tenant_id, ws.id, body, may_see=lambda pid: pid in may_see)


@project.get("/estimation/history")
def estimation_history(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Estimates quarter by quarter: the first estimate, the estimate now, and each re-estimate with its reason.
    Read only. Returns {quarters: [...], formulas: {...}}."""
    ws = _see(db, c, ws_id, "estimation")
    return estimation_report.history(db, ws.tenant_id, ws.id)


@project.get("/estimation/deviation")
def estimation_deviation(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Effort spent against estimate, by quarter, by size and by item, with the tolerance used to flag deviations.
    Read only. Returns tolerance, overall, quarters, sizes, items and formulas."""
    ws = _see(db, c, ws_id, "estimation")
    return estimation_report.deviation(db, ws.tenant_id, ws.id)


@project.get("/estimation/deviation.csv")
def estimation_deviation_csv(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """The same deviation figures as /estimation/deviation, as a CSV file download (estimate-deviation.csv). Read only."""
    ws = _see(db, c, ws_id, "estimation")
    body = estimation_report.deviation_csv(estimation_report.deviation(db, ws.tenant_id, ws.id))
    return Response("\ufeff" + body, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="estimate-deviation.csv"'})


# ============================================================================ people and capacity

@project.get("/people")
def people(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists the team members of the project with role, hours per day, allocation, skills, team and location. Returns {people: [...]}."""
    ws = _see(db, c, ws_id, "delivery")
    return {"people": [capacity.person_view(p) for p in db.scalars(select(DiPerson).where(DiPerson.project_id == ws.id).order_by(DiPerson.person))]}


@project.post("/people", status_code=201)
def add_person(ws_id: str, body: capacity.PersonIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Adds a team member. Changes it at once (no approval).
    Body: person (user id), display_name, role, hours_per_day, allocation (0 to 1), skills, team, location, active. Returns the person."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "change the team", "delivery")
    p = capacity.save(db, ws.tenant_id, ws.id, actor, body)
    db.commit()
    return capacity.person_view(p)


@project.put("/people/{person_id}")
def change_person(ws_id: str, person_id: str, body: capacity.PersonIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                  actor: str = Depends(get_actor)):
    """Changes a team member's details at once. Body as for adding a person. Returns the person."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "change the team", "delivery")
    p = capacity.save(db, ws.tenant_id, ws.id, actor, body, capacity.person(db, ws.id, person_id))
    db.commit()
    return capacity.person_view(p)


@project.delete("/people/{person_id}")
def delete_person(ws_id: str, person_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Removes a team member. A person with recorded effort is made inactive instead, so figures per person keep their meaning.
    Returns {ok: true}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "change the team", "delivery")
    capacity.delete(db, capacity.person(db, ws.id, person_id), actor)
    db.commit()
    return {"ok": True}


@project.put("/people/{person_id}/away")
def set_away(ws_id: str, person_id: str, body: capacity.AwayIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
             actor: str = Depends(get_actor)):
    """Records how many days a person is away in one period, for capacity. Changes it at once.
    Body: period_id, days_off and note (optional). Returns {ok: true}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "record days off", "delivery")
    capacity.set_away(db, capacity.person(db, ws.id, person_id), body)
    db.commit()
    return {"ok": True}


class HolidayText(BaseModel):
    text: str = Field(min_length=1, max_length=200_000)


@project.get("/leave")
def leave_list(ws_id: str, year: int | None = None, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists recorded leave of the team. Query year limits it to one year. Returns {leave: [...]} with person, dates, days and kind."""
    ws = _see(db, c, ws_id, "delivery")
    return {"leave": capacity.leave_list(db, ws.id, year)}


@project.post("/leave", status_code=201)
def add_leave(ws_id: str, body: capacity.LeaveIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Records leave for a team member. Changes it at once.
    Body: person_id, starts_on, ends_on, days (optional), kind and note. Returns the leave."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "record leave", "delivery")
    lv = capacity.add_leave(db, ws.tenant_id, ws.id, actor, body)
    db.commit()
    return capacity.leave_view(lv, {lv.person_id: capacity.person(db, ws.id, lv.person_id).person})


@project.post("/leave/import")
def import_leave(ws_id: str, body: HolidayText, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Imports leave from CSV text. Body: text with columns person, from (YYYY-MM-DD), to, days (optional) and kind (optional).
    The person is the id or display name of a team member. Adds rows at once. Returns {added, errors}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "record leave", "delivery")
    out = capacity.import_leave(db, ws.tenant_id, ws.id, actor, body.text)
    db.commit()
    return out


@project.delete("/leave/{leave_id}")
def delete_leave(ws_id: str, leave_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Removes a leave entry. Leave that came from the HR system cannot be removed here (HTTP 409). Returns {ok: true}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "record leave", "delivery")
    capacity.delete_leave(db, ws.id, leave_id, actor)
    db.commit()
    return {"ok": True}


@project.get("/holidays")
def project_holidays(ws_id: str, year: int | None = None, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists the holidays that apply to the project: its own and the organisation's. Query year limits it to one year.
    Returns {holidays: [...]}."""
    ws = _see(db, c, ws_id, "delivery")
    return {"holidays": [capacity.holiday_view(h) for h in capacity.holidays(db, ws.tenant_id, ws.id, year)]}


@project.post("/holidays", status_code=201)
def add_project_holiday(ws_id: str, body: capacity.HolidayIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Adds a holiday to the project's calendar at once. Body: on_date, name and location (empty means everybody).
    Returns the holiday."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "change the holiday calendar", "delivery")
    h = capacity.add_holiday(db, ws.tenant_id, ws.id, actor, body)
    db.commit()
    return capacity.holiday_view(h)


@project.post("/holidays/import")
def import_project_holidays(ws_id: str, body: HolidayText, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Imports project holidays from CSV text. Body: text with columns date (YYYY-MM-DD), name and location.
    A date already there is skipped. Returns {added, skipped, errors}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "change the holiday calendar", "delivery")
    out = capacity.import_holidays(db, ws.tenant_id, ws.id, actor, body.text)
    db.commit()
    return out


@project.delete("/holidays/{holiday_id}")
def delete_project_holiday(ws_id: str, holiday_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Removes a holiday from the project's calendar. Organisation holidays are removed under Organisation, Delivery.
    Returns {ok: true}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "change the holiday calendar", "delivery")
    capacity.delete_holiday(db, ws.tenant_id, ws.id, holiday_id, actor)
    db.commit()
    return {"ok": True}


@project.get("/periods/{period_id}/capacity")
def period_capacity(ws_id: str, period_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Capacity of one period: working days, focus factor, hours per person after leave and holidays, and the total computed.
    Also returns the capacity set by hand and hours of people assigned to other projects. Read only."""
    ws = _see(db, c, ws_id, "delivery")
    return capacity.period_capacity(db, ws.tenant_id, ws.id, work.period(db, ws.id, period_id))


# ============================================================================ QA, UAT, quality, deployments, releases

def _releases(db: Session, ws_id: str) -> list[dict]:
    return [{"id": p.id, "name": p.name, "status": p.status, "ends_on": p.ends_on.isoformat() if p.ends_on else None}
            for p in db.scalars(select(DiPeriod).where(DiPeriod.project_id == ws_id, DiPeriod.kind == "release").order_by(DiPeriod.starts_on))]


@project.get("/qa")
def qa_overview(ws_id: str, archived: bool = False, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """The "Quality and testing" test overview. Query archived=true lists archived test cases instead.
    Returns test cases with their last result, open defects, releases, story coverage (traceability) and result counts."""
    ws = _see(db, c, ws_id, "qa")
    keys = dict(db.execute(select(DiWorkItem.id, DiWorkItem.key).where(DiWorkItem.project_id == ws.id)).all())
    last: dict[str, DiTestRun] = {}
    for r in db.scalars(select(DiTestRun).where(DiTestRun.project_id == ws.id).order_by(DiTestRun.executed_on, DiTestRun.created_at)):
        last[r.case_id] = r
    cases = db.scalars(select(DiTestCase).where(DiTestCase.project_id == ws.id, DiTestCase.archived.is_(archived)).order_by(DiTestCase.key))
    out = [qa.case_view(x, last.get(x.id), keys.get(x.item_id)) for x in cases]
    defects = [{"id": i.id, "key": i.key, "title": i.title, "status": i.status, "priority": i.priority, "release_id": i.release_id}
               for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == ws.id, DiWorkItem.kind == "bug", DiWorkItem.archived.is_(False)))]
    stories = [i for i in db.scalars(select(DiWorkItem.id).where(DiWorkItem.project_id == ws.id, DiWorkItem.kind.in_(("story", "requirement")),
                                                                 DiWorkItem.archived.is_(False)))]
    covered = {x["item_id"] for x in out if x["item_id"]}
    return {"cases": out, "defects": defects, "releases": _releases(db, ws.id),
            "traceability": {"stories": len(stories), "covered": sum(1 for s in stories if s in covered)},
            "results": {k: sum(1 for x in out if x["last"] and x["last"]["result"] == k) for k in qa.RESULTS},
            "environments": None}


@project.post("/qa/cases", status_code=201)
def add_case(ws_id: str, body: qa.CaseIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Adds a test case at once. Body: title, key (optional), item_id (the story it tests), kind (manual or automated),
    priority, steps, expected and automation_ref. Returns the test case."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "write test cases", "qa")
    x = qa.save_case(db, ws.tenant_id, ws.id, actor, body)
    db.commit()
    return qa.case_view(x)


@project.put("/qa/cases/{case_id}")
def change_case(ws_id: str, case_id: str, body: qa.CaseIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Changes a test case at once. Body as for adding a test case; archived=true archives it. Returns the test case."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "change test cases", "qa")
    x = qa.save_case(db, ws.tenant_id, ws.id, actor, body, qa.case(db, ws.id, case_id))
    db.commit()
    return qa.case_view(x)


@project.delete("/qa/cases/{case_id}")
def delete_case(ws_id: str, case_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Deletes a test case. Returns {ok: true}."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "delete test cases", "qa")
    qa.delete_case(db, qa.case(db, ws.id, case_id), actor)
    db.commit()
    return {"ok": True}


@project.get("/qa/cases/{case_id}/runs")
def case_runs(ws_id: str, case_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists the recorded runs (results) of one test case, newest first. Returns {runs: [...]}."""
    ws = _see(db, c, ws_id, "qa")
    x = qa.case(db, ws.id, case_id)
    return {"runs": [qa.run_view(r) for r in db.scalars(select(DiTestRun).where(DiTestRun.case_id == x.id).order_by(DiTestRun.executed_on.desc(), DiTestRun.created_at.desc()))]}


@project.post("/qa/cases/{case_id}/runs", status_code=201)
def add_run(ws_id: str, case_id: str, body: qa.RunIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Records a test result at once. Body: result (passed, failed, blocked or skipped), release_id, environment, executed_on and note.
    With result failed and raise_defect=true a bug item is also created at defect_priority. Returns the run."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "record test results", "qa")
    r = qa.record(db, qa.case(db, ws.id, case_id), actor, body)
    db.commit()
    return qa.run_view(r)


@project.delete("/qa/runs/{run_id}")
def delete_run(ws_id: str, run_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Removes a test result recorded by hand. Only the person who recorded it, or a delivery manager, may do so;
    results of a released release are kept (HTTP 409). Returns {ok: true}."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "remove test results", "qa")
    r = db.get(DiTestRun, run_id)
    if r is None or r.project_id != ws.id:
        raise HTTPException(404, "Result not found.")
    if r.source != "manual" or (r.executed_by != actor and "delivery_configure" not in can(db, ws_id, actor)):
        raise HTTPException(403, "Only the person who recorded a result by hand, or a delivery manager, can remove it.")
    if r.release_id and (rel := db.get(DiPeriod, r.release_id)) and rel.status == "closed":
        raise HTTPException(409, f"{rel.name} is released: its results are kept.")
    audit(db, "di.test.removed", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, run=r.id)
    db.delete(r)
    db.commit()
    return {"ok": True}


@project.post("/qa/reports", status_code=201)
def test_report(ws_id: str, body: qa.ReportIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Imports an automated test report (JUnit XML). Body: file_name, content_base64, tool (junit, playwright, selenium, cypress,
    newman or pytest), release_id and environment. Tests match cases by automation reference; unknown tests become new cases.
    Nothing is run. Returns the number of tests, new cases and counts per result."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "upload test reports", "automation_testing")
    out = qa.import_report(db, ws.tenant_id, ws.id, actor, body)
    db.commit()
    return out


# ------------------------------------------------------------------ daily test progress (app/delivery/test_progress.py)

def _day(day: date | None) -> date:
    d = day or date.today()
    if d > date.today():
        raise HTTPException(422, "Choose today or an earlier day.")
    return d


@project.get("/qa/progress")
def test_progress(ws_id: str, period_id: str | None = None, day: date | None = None, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Daily test progress of a sprint on a day, on Quality and testing and the project overview. Query: period_id (the sprint; empty: the sprint
    running on the day) and day (YYYY-MM-DD; empty: today). Each test case counts with its latest result on or before the day. Read only.
    Returns period, day, totals (cases, passed, failed, blocked, not_run, executed, execution, pass_rate), change against the day before,
    expected (share of the sprint gone by), features (per epic, with status blocked, behind, on track or done), pending, blockers and summary."""
    ws = _see(db, c, ws_id, "qa")
    d = _day(day)
    p = test_progress_mod.sprint(db, ws.id, period_id, d)
    r = test_progress_mod.report(db, ws.tenant_id, ws.id, p, d)
    sprints = db.scalars(select(DiPeriod).where(DiPeriod.project_id == ws.id, DiPeriod.kind == "sprint").order_by(DiPeriod.starts_on))
    return {**r, "summary": test_progress_mod.summary(r), "sprints": [{"id": x.id, "name": x.name, "starts_on": x.starts_on, "ends_on": x.ends_on, "status": x.status} for x in sprints]}


@project.get("/qa/progress/series")
def test_progress_series(ws_id: str, period_id: str | None = None, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Execution, pass rate, blocked cases and the expected share on each day of a sprint up to today, for the trend chart. Query: period_id
    (empty: the running sprint). Read only. Returns {days: [{day, execution, pass_rate, executed, blocked, expected}]}."""
    ws = _see(db, c, ws_id, "qa")
    return {"days": test_progress_mod.series(db, ws.id, test_progress_mod.sprint(db, ws.id, period_id))}


@project.get("/qa/progress/report")
def test_progress_report(ws_id: str, period_id: str | None = None, day: date | None = None, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """The daily test progress as a Markdown file to send or attach: totals, each feature, blockers and the pending cases. Query as for
    /qa/progress. Read only."""
    ws = _see(db, c, ws_id, "qa")
    d = _day(day)
    p = test_progress_mod.sprint(db, ws.id, period_id, d)
    body = test_progress_mod.markdown(test_progress_mod.report(db, ws.tenant_id, ws.id, p, d), ws.name)
    return Response(body, media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="test-progress-{p.name}-{d}.md"'})


@project.get("/qa/results/template")
def test_results_template(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """A CSV template of the test-results sheet: Test case ID, Title, Story, Result, Executed on, Executed by, Environment, Defect and Note."""
    _see(db, c, ws_id, "qa")
    return Response("\ufeff" + test_progress_mod.template(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="test-results.csv"'})


@project.post("/qa/results/sheet")
def test_results_sheet(ws_id: str, body: test_progress_mod.SheetIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Reads the QA team's daily test-results sheet (Excel or CSV). Body: file_name, content_base64, sheet, environment, release_id and apply.
    With apply=false it only previews each row (new case, result, linked, unchanged, not run or error). With apply=true the results are
    recorded at once, as results recorded by hand are; unknown cases are added under the story in the row. Uploading the same sheet again
    adds nothing twice. Returns {rows, counts, applied, columns}."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "record test results", "qa")
    rows, found, notes = test_progress_mod.read_sheet(body)
    out = test_progress_mod.apply_rows(db, ws.tenant_id, ws.id, actor, rows, "sheet", body.environment, body.release_id, write=body.apply)
    if body.apply:
        db.commit()
    else:
        db.rollback()
    return {**out, "columns": found, "notes": notes}


@project.get("/releases/{release_id}/readiness")
def readiness(ws_id: str, release_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Release readiness on the "DevOps and release" screen: each gate with whether it passed, and whether all passed.
    Also returns the counts, UAT sign-offs, deployments and quality figures of the release. Read only."""
    ws = _see(db, c, ws_id, "release")
    rel = work.period(db, ws.id, release_id)
    if rel.kind != "release":
        raise HTTPException(422, "Choose a release.")
    out = qa.gates(db, ws.tenant_id, ws.id, rel)
    out["uat"] = [qa.signoff_view(s) for s in db.scalars(select(DiUatSignoff).where(DiUatSignoff.release_id == rel.id).order_by(DiUatSignoff.stakeholder))]
    out["deployments"] = [qa.deployment_view(d) for d in db.scalars(select(DiDeployment).where(DiDeployment.release_id == rel.id).order_by(DiDeployment.deployed_at.desc()))]
    out["quality"] = [qa.measure_view(m) for m in db.scalars(select(DiQualityMeasure).where(DiQualityMeasure.release_id == rel.id).order_by(DiQualityMeasure.measured_at.desc()))]
    return out


@project.post("/releases/{release_id}/uat", status_code=201)
def add_uat(ws_id: str, release_id: str, body: qa.SignoffIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Names a UAT stakeholder for a release; their sign-off starts as pending. Body: stakeholder (user id). Returns the sign-off."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "name UAT stakeholders", "uat")
    rel = work.period(db, ws.id, release_id)
    if rel.kind != "release":
        raise HTTPException(422, "Choose a release.")
    s = qa.add_stakeholder(db, rel, actor, body)
    db.commit()
    return qa.signoff_view(s)


def _signoff(db: Session, ws_id: str, sid: str) -> DiUatSignoff:
    s = db.get(DiUatSignoff, sid)
    if s is None or s.project_id != ws_id:
        raise HTTPException(404, "Sign-off not found.")
    return s


@project.put("/uat/{signoff_id}")
def sign_uat(ws_id: str, signoff_id: str, body: qa.VerdictIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Records a UAT verdict. Body: status (approved, rejected or pending) and note (required when rejected).
    Only the named stakeholder may sign, or a person who approves releases recording it for them. Returns the sign-off."""
    require(db, ws_id, actor, "see", "sign off UAT")         # a member of the project; qa.sign checks it is their own sign-off
    ws = _see(db, c, ws_id, "uat")
    s = qa.sign(db, _signoff(db, ws.id, signoff_id), actor, body, "release_approve" in can(db, ws_id, actor))
    db.commit()
    return qa.signoff_view(s)


@project.delete("/uat/{signoff_id}")
def delete_uat(ws_id: str, signoff_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Removes a UAT stakeholder whose sign-off is still pending. A given verdict is kept (HTTP 409). Returns {ok: true}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "remove UAT stakeholders", "uat")
    s = _signoff(db, ws.id, signoff_id)
    if s.status != "pending":
        raise HTTPException(409, f"{s.stakeholder} has {s.status} already; the sign-off is kept.")
    db.delete(s)
    db.commit()
    return {"ok": True}


@project.get("/quality")
def quality(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Code quality figures and deployments of the project, newest first, with the allowed metric names and the releases.
    Returns {measures, deployments, metrics, releases}."""
    ws = _see(db, c, ws_id, "release")
    return {"measures": [qa.measure_view(m) for m in db.scalars(select(DiQualityMeasure).where(DiQualityMeasure.project_id == ws.id)
                                                              .order_by(DiQualityMeasure.measured_at.desc()).limit(500))],
            "deployments": [qa.deployment_view(d) for d in db.scalars(select(DiDeployment).where(DiDeployment.project_id == ws.id)
                                                                     .order_by(DiDeployment.deployed_at.desc()).limit(200))],
            "metrics": list(qa.METRICS), "releases": _releases(db, ws.id)}


@project.post("/quality", status_code=201)
def add_quality(ws_id: str, body: qa.MeasureIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Records one code quality figure at once. Body: metric (coverage, bugs, vulnerabilities, code_smells,
    duplicated_lines_density, security_hotspots or quality_gate), value and release_id (optional). Returns the figure."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "record quality figures", "release")
    m = qa.add_measure(db, ws.tenant_id, ws.id, actor, body)
    db.commit()
    return qa.measure_view(m)


@project.post("/quality/sonar", status_code=201)
def add_sonar(ws_id: str, body: qa.SonarIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Imports figures from a saved SonarQube answer (api/measures/component, with the quality gate status if present).
    Body: content_base64 (the JSON file) and release_id (optional). Returns {measures: [...]}."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "upload SonarQube figures", "sonarqube")
    out = qa.import_sonar(db, ws.tenant_id, ws.id, actor, body)
    db.commit()
    return out


@project.delete("/quality/{measure_id}")
def delete_quality(ws_id: str, measure_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Removes one code quality figure. Returns {ok: true}."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "remove quality figures", "release")
    m = db.get(DiQualityMeasure, measure_id)
    if m is None or m.project_id != ws.id:
        raise HTTPException(404, "Figure not found.")
    db.delete(m)
    db.commit()
    return {"ok": True}


@project.post("/deployments", status_code=201)
def add_deployment(ws_id: str, body: qa.DeploymentIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Records a deployment at once. Body: environment, version, status (succeeded, failed or rolled_back), build_ref and release_id.
    Returns the deployment."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "record deployments", "cicd")
    d = qa.add_deployment(db, ws.tenant_id, ws.id, actor, body)
    db.commit()
    return qa.deployment_view(d)


@project.delete("/deployments/{deployment_id}")
def delete_deployment(ws_id: str, deployment_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Removes a recorded deployment (delivery managers only). Returns {ok: true}."""
    ws = _gate(db, c, ws_id, actor, "delivery_configure", "remove deployments", "cicd")
    d = db.get(DiDeployment, deployment_id)
    if d is None or d.project_id != ws.id:
        raise HTTPException(404, "Deployment not found.")
    db.delete(d)
    db.commit()
    return {"ok": True}


# ============================================================================ meetings

@project.get("/meetings")
def meeting_list(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists the meetings of the project, newest first, with counts of the actions, decisions and risks found in each.
    Returns {meetings: [...]}."""
    ws = _see(db, c, ws_id, "meetings")
    return {"meetings": [meetings.view(m) for m in db.scalars(select(DiMeeting).where(DiMeeting.project_id == ws.id).order_by(DiMeeting.held_on.desc()))]}


@project.post("/meetings", status_code=201)
def add_meeting(ws_id: str, body: meetings.MeetingIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Records a meeting on the "Meetings" screen. Body: title, kind, held_on, period_id, attendees, notes and transcript_vtt
    (a Teams/Zoom transcript, added to the notes). Rules pick out actions, decisions and risks; nothing else is created.
    Returns the meeting with its notes and what was found."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "record meetings", "meetings")
    m = meetings.save(db, ws.tenant_id, ws.id, actor, body)
    db.commit()
    return meetings.view(m, full=True)


@project.get("/meetings/{meeting_id}")
def get_meeting(ws_id: str, meeting_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """One meeting with its notes and the actions, decisions and risks found in it."""
    ws = _see(db, c, ws_id, "meetings")
    return meetings.view(meetings.meeting(db, ws.id, meeting_id), full=True)


@project.put("/meetings/{meeting_id}")
def change_meeting(ws_id: str, meeting_id: str, body: meetings.MeetingIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                   actor: str = Depends(get_actor)):
    """Changes a meeting and reads its notes again for actions, decisions and risks. Body as for adding a meeting. Returns the meeting."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "change meetings", "meetings")
    m = meetings.save(db, ws.tenant_id, ws.id, actor, body, meetings.meeting(db, ws.id, meeting_id))
    db.commit()
    return meetings.view(m, full=True)


@project.delete("/meetings/{meeting_id}")
def delete_meeting(ws_id: str, meeting_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Deletes a meeting; the deletion is recorded in the audit. Returns {ok: true}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "delete meetings", "meetings")
    m = meetings.meeting(db, ws.id, meeting_id)
    audit(db, "di.meeting.deleted", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, meeting=m.id, title=m.title)
    db.delete(m)
    db.commit()
    return {"ok": True}


class ActionsIn(BaseModel):
    lines: list[int] | None = None
    suggested: list[int] | None = None        # lines of suggestions by the local model


@project.post("/meetings/{meeting_id}/suggest")
async def suggest_meeting_actions(ws_id: str, meeting_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container),
                                  actor: str = Depends(get_actor)):
    """A local model reads the notes and suggests what the rules missed. Nothing is created: suggestions are proposed like the others."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "read meetings with a model", "meetings")
    from app import tenancy
    m = meetings.meeting(db, ws.id, meeting_id)
    got = await meetings.suggest(db, tenancy.container_of_project(c, ws), m, actor)
    db.commit()
    return {"suggested": got, "meeting": meetings.view(m, full=True)}


@project.post("/meetings/{meeting_id}/propose", status_code=201)
def propose_meeting_actions(ws_id: str, meeting_id: str, body: ActionsIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                            actor: str = Depends(get_actor)):
    """Proposes action items from a meeting as work items in the Decisions register; nothing is created until a person approves it.
    Body: lines (line numbers of rule-found actions; null for all) and suggested (lines of model suggestions). Returns the decision."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "propose action items", "meetings")
    d = meetings.propose_actions(db, meetings.meeting(db, ws.id, meeting_id), actor, body.lines, body.suggested)
    db.commit()
    return governance.view(d)


# ============================================================================ reports

@project.get("/reports")
def report_list(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists the delivery reports of the project, newest first, with kind, period, status (draft or approved) and publication state."""
    ws = _see(db, c, ws_id, "documents")
    return {"reports": [reports.view(r) for r in db.scalars(select(DiReport).where(DiReport.project_id == ws.id).order_by(DiReport.created_at.desc()))]}


@project.post("/reports", status_code=201)
def write_report(ws_id: str, body: reports.ReportIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Writes a draft report from the project's figures. Body: kind (quarter, sprint, release or project) and period_id
    (needed for all but project). Returns the report with its markdown and data."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "write reports", "documents")
    p = work.period(db, ws.id, body.period_id) if body.period_id else None
    title, md, data = reports.write(db, ws.tenant_id, ws.id, ws.name, body.kind, p)
    r = DiReport(tenant_id=ws.tenant_id, project_id=ws.id, kind=body.kind, period_id=p.id if p else None, title=title, markdown=md, data=data, created_by=actor)
    db.add(r)
    db.flush()
    audit(db, "di.report.written", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, report=r.id, kind=r.kind)
    db.commit()
    return reports.view(r, full=True)


@project.get("/reports/{report_id}")
def get_report(ws_id: str, report_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """One report with its markdown and the figures it was written from."""
    ws = _see(db, c, ws_id, "documents")
    return reports.view(reports.report(db, ws.id, report_id), full=True)


@project.get("/reports/{report_id}/markdown")
def report_markdown(ws_id: str, report_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Downloads a report as a Markdown file."""
    ws = _see(db, c, ws_id, "documents")
    r = reports.report(db, ws.id, report_id)
    return Response(r.markdown, media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{r.title[:80]}.md"'})


@project.post("/reports/{report_id}/rewrite")
def rewrite_report(ws_id: str, report_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Writes a draft report again from the figures now. An approved report is kept as approved (HTTP 409). Returns the report."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "write reports", "documents")
    r = reports.report(db, ws.id, report_id)
    if r.status != "draft":
        raise HTTPException(409, "An approved report is kept as it was approved. Write a new one.")
    r.title, r.markdown, r.data = reports.write(db, ws.tenant_id, ws.id, ws.name, r.kind, db.get(DiPeriod, r.period_id) if r.period_id else None)
    db.commit()
    return reports.view(r, full=True)


@project.post("/reports/{report_id}/summary")
async def summarise_report(ws_id: str, report_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Asks the local model for a summary in words of a report. The summary is checked: one that uses a figure not in the
    report is refused (HTTP 422). Returns {summary, model, report}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "write reports", "documents")
    from app import tenancy
    r = reports.report(db, ws.id, report_id)
    got = await reports.summarise(db, tenancy.container_of_project(c, ws), r, actor)
    db.commit()
    return {**got, "report": reports.view(r, full=True)}


@project.delete("/reports/{report_id}")
def delete_report(ws_id: str, report_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Deletes a draft report. An approved report is kept (HTTP 409). Returns {ok: true}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "delete reports", "documents")
    r = reports.report(db, ws.id, report_id)
    if r.status != "draft":
        raise HTTPException(409, "An approved report is kept.")
    db.delete(r)
    db.commit()
    return {"ok": True}


@project.post("/reports/{report_id}/propose", status_code=201)
def propose_report(ws_id: str, report_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Proposes a draft report for approval in the Decisions register; it stays a draft until a person approves it.
    The approval is tied to the report's exact text. Returns the decision."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "propose a report", "documents")
    r = reports.report(db, ws.id, report_id)
    if r.status != "draft":
        raise HTTPException(409, "The report is approved already.")
    d = governance.propose(db, ws.tenant_id, ws.id, "report.approve", {"report_id": r.id, "fingerprint": governance.fingerprint(r.markdown)}, actor=actor,
                           title=f"Approve the report {r.title}", summary="Read the report before approving it.", period_id=r.period_id)
    r.decision_id = d.id
    db.commit()
    return governance.view(d)


@project.post("/reports/{report_id}/publish", status_code=201)
def propose_publish(ws_id: str, report_id: str, body: reports.PublishIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                    actor: str = Depends(get_actor)):
    """Proposes publishing an approved report to Confluence in the Decisions register; nothing is written until a person approves it.
    Body: space_key and parent_id (optional; the settings are used when empty). Returns the decision."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "publish a report", "documents")
    d = reports.propose_publish(db, ws.tenant_id, ws.id, actor, reports.report(db, ws.id, report_id), body)
    db.commit()
    return governance.view(d)


@project.post("/reports/{report_id}/publish/retry")
async def retry_publish(ws_id: str, report_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Writes the page again when Confluence did not answer the first time. The approval of the publication still holds."""
    ws = _gate(db, c, ws_id, actor, "delivery_approve", "publish a report", "documents")
    from app import tenancy
    r = reports.report(db, ws.id, report_id)
    p = await reports.publish_queued(db, tenancy.container_of_project(c, ws), r)
    db.commit()
    return {"published": p, "report": reports.view(r)}


# ============================================================================ maturity

@project.get("/maturity")
def maturity_get(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """The delivery maturity model (dimensions, levels 1 to 5, questions with evidence from the project) and past assessments.
    Returns {model, assessments}."""
    ws = _see(db, c, ws_id, "delivery")
    hist = db.scalars(select(DiMaturityAssessment).where(DiMaturityAssessment.project_id == ws.id).order_by(DiMaturityAssessment.created_at.desc()))
    return {"model": maturity.model(db, ws.tenant_id, ws.id), "assessments": [maturity.view(a) for a in hist]}


@project.post("/maturity", status_code=201)
def maturity_add(ws_id: str, body: maturity.AssessmentIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Saves a maturity assessment at once. Body: answers (question id to level 1 to 5; every question must be answered) and note.
    Returns the assessment with its score per dimension and overall."""
    ws = _gate(db, c, ws_id, actor, "delivery_configure", "assess maturity", "delivery")
    a = maturity.save(db, ws.tenant_id, ws.id, actor, body)
    db.commit()
    return maturity.view(a)


# ============================================================================ finance

@project.get("/finance")
def project_finance(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Cost and budget of the project for people with finance access: hours, cost, revenue, margin and the rates that apply.
    Read only."""
    require(db, ws_id, actor, "finance_view", "see cost and budget")
    ws = _see(db, c, ws_id, "financial")
    return {**finance.project_finance(db, ws.tenant_id, ws.id), "rates": [finance.rate_view(r) for r in finance.rates(db, ws.tenant_id, ws.id)]}


def _rate(db: Session, tid: str, rid: str, project_id: str | None) -> DiRate:
    r = db.get(DiRate, rid)
    if r is None or r.tenant_id != tid or r.project_id != project_id:
        raise HTTPException(404, "Rate not found.")
    return r


@project.post("/rates", status_code=201)
def add_project_rate(ws_id: str, body: finance.RateIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Adds a rate for the project at once. Body: role or person, rate (cost per hour), bill_rate (optional), currency and valid_from.
    Returns the rate."""
    ws = _gate(db, c, ws_id, actor, "finance_manage", "set rates", "financial")
    r = finance.save_rate(db, ws.tenant_id, ws.id, actor, body)
    db.commit()
    return finance.rate_view(r)


@project.put("/rates/{rate_id}")
def change_project_rate(ws_id: str, rate_id: str, body: finance.RateIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                        actor: str = Depends(get_actor)):
    """Changes a project rate at once. Body as for adding a rate. Returns the rate."""
    ws = _gate(db, c, ws_id, actor, "finance_manage", "set rates", "financial")
    r = finance.save_rate(db, ws.tenant_id, ws.id, actor, body, _rate(db, ws.tenant_id, rate_id, ws.id))
    db.commit()
    return finance.rate_view(r)


@project.delete("/rates/{rate_id}")
def delete_project_rate(ws_id: str, rate_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Removes a project rate. Returns {ok: true}."""
    ws = _gate(db, c, ws_id, actor, "finance_manage", "set rates", "financial")
    db.delete(_rate(db, ws.tenant_id, rate_id, ws.id))
    db.commit()
    return {"ok": True}


@organisation.get("/rates")
def org_rates(db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Lists the organisation-wide rates (organisation admins only). Returns {rates: [...]}."""
    return {"rates": [finance.rate_view(r) for r in finance.rates(db, tid, None)]}


@organisation.post("/rates", status_code=201)
def add_org_rate(body: finance.RateIn, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Adds an organisation-wide rate at once (organisation admins only). Body: role or person, rate, bill_rate, currency and valid_from.
    Returns the rate."""
    r = finance.save_rate(db, tid, None, actor, body)
    db.commit()
    return finance.rate_view(r)


@organisation.put("/rates/{rate_id}")
def change_org_rate(rate_id: str, body: finance.RateIn, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Changes an organisation-wide rate at once (organisation admins only). Returns the rate."""
    r = finance.save_rate(db, tid, None, actor, body, _rate(db, tid, rate_id, None))
    db.commit()
    return finance.rate_view(r)


@organisation.delete("/rates/{rate_id}")
def delete_org_rate(rate_id: str, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Removes an organisation-wide rate (organisation admins only). Returns {ok: true}."""
    db.delete(_rate(db, tid, rate_id, None))
    db.commit()
    return {"ok": True}


# ============================================================================ portfolio and integrations

@organisation.get("/holidays")
def org_holidays(year: int | None = None, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(get_actor)):
    """Lists the organisation's holidays, which apply to every project. Query year limits it to one year. Returns {holidays: [...]}."""
    return {"holidays": [capacity.holiday_view(h) for h in capacity.holidays(db, tid, None, year)]}


@organisation.post("/holidays", status_code=201)
def add_org_holiday(body: capacity.HolidayIn, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Adds an organisation holiday at once (organisation admins only). Body: on_date, name and location. Returns the holiday."""
    h = capacity.add_holiday(db, tid, None, actor, body)
    db.commit()
    return capacity.holiday_view(h)


@organisation.post("/holidays/import")
def import_org_holidays(body: HolidayText, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Imports organisation holidays from CSV text (organisation admins only). Body: text with columns date, name and location.
    A date already there is skipped. Returns {added, skipped, errors}."""
    out = capacity.import_holidays(db, tid, None, actor, body.text)
    db.commit()
    return out


@organisation.delete("/holidays/{holiday_id}")
def delete_org_holiday(holiday_id: str, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), actor: str = Depends(organisation_admin)):
    """Removes an organisation holiday (organisation admins only). Returns {ok: true}."""
    capacity.delete_holiday(db, tid, None, holiday_id, actor)
    db.commit()
    return {"ok": True}


@organisation.get("/portfolio")
def org_portfolio(request: Request, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), c: Container = Depends(get_container)):
    """The portfolio of projects the person may see, with their delivery figures, grouped by business unit, client and vendor.
    Returns {projects, by_business_unit, by_client, by_vendor}."""
    return portfolio.portfolio(db, c.settings, tid, request.state.user, bool(request.state.tenant_admin))


@organisation.get("/home")
def org_home(request: Request, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), c: Container = Depends(get_container)):
    """The figures of the home page across the projects the person may see: requirement and documentation runs by state, the running
    quarter and sprint, effort, deployments of the last 30 days, blockers and items at risk (as a share of open items), forecast health
    and decisions waiting. Read only, fixed rules, no model. Returns {as_of, totals, environments, projects, formulas}."""
    from app.delivery import home
    return home.home(db, c.settings, tid, request.state.user, bool(request.state.tenant_admin))


@organisation.get("/home/waiting")
def org_waiting(request: Request, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), c: Container = Depends(get_container)):
    """Waiting for me: the approvals across the three parts that this person may give, the oldest first: run steps waiting for review,
    open Delivery decisions (not their own proposals) and documentation update proposals. Read only. Returns {count, by_part, items}."""
    from app.delivery import inbox
    return inbox.waiting(db, c.settings, tid, request.state.user, bool(request.state.tenant_admin))


@organisation.get("/home/mywork")
def org_my_work(request: Request, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), c: Container = Depends(get_container)):
    """My work: the open work items assigned to this person across their projects (blocked, running sprint and overdue first), and `lead`:
    what Home shows first for them, "approvals" or "work". Read only. Returns {count, items, lead}."""
    from app.delivery import inbox
    return inbox.my_work(db, c.settings, tid, request.state.user, bool(request.state.tenant_admin))


@organisation.get("/home/start")
def org_start(db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), c: Container = Depends(get_container)):
    """First steps: connect Jira, add people, create a project, run requirements and documentation, plan a sprint; each with `done` and the
    `href` of its page, ticked from what is recorded. Read only. Returns {done, total, steps}."""
    from app.delivery import start
    return start.first_steps(db, c.settings, tid)


@project.get("/trace")
def trace_hub(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """The traceability hub: for every story and bug, its requirement, designs, code, builds, tests, deployments and incidents, how far it
    got (`reached`, one of `steps`) and what is missing (`gaps`); with a summary and the approved requirements no story names. Read only."""
    _see(db, c, ws_id, "delivery")
    from app.delivery import trace_hub as th
    return th.hub(db, ws_id)


@project.get("/sync/changes")
def sync_changes(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Items changed in the hub since the last pull from Jira or Azure DevOps (two-way sync, advanced level)."""
    from app.delivery import config
    ws = _see(db, c, ws_id, "ticketing")
    return {"enabled": config.value(db, ws.tenant_id, ws.id, "sync.write_back"), "items": writeback.pending(db, ws.tenant_id, ws.id)}


@project.post("/sync/write-back", status_code=201)
def propose_write_back(ws_id: str, body: writeback.ProposeIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                       actor: str = Depends(get_actor)):
    """Proposes writing hub changes of some items back to Jira or Azure DevOps in the Decisions register; nothing is sent until
    a person approves it. Body: item_ids. Returns the decision."""
    ws = _gate(db, c, ws_id, actor, "delivery_import", "propose writing back", "ticketing")
    d = writeback.propose(db, ws.tenant_id, ws.id, actor, body)
    db.commit()
    return governance.view(d)


@project.post("/sync/write-back/retry")
async def retry_write_back(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Sends the items that failed again. Their approval still holds; nothing new is added."""
    ws = _gate(db, c, ws_id, actor, "delivery_approve", "write back", "ticketing")
    from app import tenancy
    out = await writeback.send_queued(db, tenancy.container_of_project(c, ws), ws.tenant_id, ws.id)
    db.commit()
    return out


@organisation.get("/maturity")
def org_maturity(request: Request, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), c: Container = Depends(get_container)):
    """Maturity of the projects side by side (advanced level). Only projects the person may see in the portfolio."""
    return maturity.compare(db, c.settings, tid, request.state.user, bool(request.state.tenant_admin))


@organisation.get("/integrations")
def org_integrations(db: Session = Depends(get_db), tid: str = Depends(get_tenant_id), c: Container = Depends(get_container)):
    """The integrations catalogue for the organisation: what each brings, its module and whether it is allowed.
    Returns {integrations: [...]}."""
    return {"integrations": portfolio.marketplace(db, c.settings, tid, None)}


@project.get("/integrations")
def project_integrations(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """The integrations catalogue for this project, with whether each one's module is on and why not.
    Returns {integrations: [...]}."""
    ws = _ws(db, ws_id)
    return {"integrations": portfolio.marketplace(db, c.settings, ws.tenant_id, ws.id)}


# ============================================================================ Jira source, templates, effort import

@project.post("/imports/jira-sources", status_code=201)
def add_jira_source(ws_id: str, body: jira_source.JiraSourceIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                    actor: str = Depends(get_actor)):
    """Adds a Jira source to the project. Body: name, jql (the Jira query) and missing_policy (what to do with items no longer
    returned; default keep). Returns the source."""
    ws = _gate(db, c, ws_id, actor, "delivery_import", "add a Jira source", "ticketing")
    s = jira_source.save_source(db, ws.tenant_id, ws.id, actor, body)
    db.commit()
    return imports.source_view(s)


@project.put("/imports/jira-sources/{source_id}")
def change_jira_source(ws_id: str, source_id: str, body: jira_source.JiraSourceIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                       actor: str = Depends(get_actor)):
    """Changes a Jira source. Body as for adding one. Returns the source."""
    ws = _gate(db, c, ws_id, actor, "delivery_import", "change a Jira source", "ticketing")
    s = jira_source.save_source(db, ws.tenant_id, ws.id, actor, body, imports.source(db, ws.id, source_id))
    db.commit()
    return imports.source_view(s)


@project.post("/imports/sources/{source_id}/pull", status_code=201)
async def pull_jira(ws_id: str, source_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Pulls items from Jira with the source's JQL and stages them as an import run with a preview. Nothing changes in the hub:
    the run is proposed and approved under Imports. Jira must be connected (HTTP 409 otherwise). Returns {run, source}."""
    ws = _gate(db, c, ws_id, actor, "delivery_import", "pull from Jira", "ticketing")
    s = imports.source(db, ws.id, source_id)
    allowed = set(c.tools.names()) if hasattr(c.tools, "names") else None
    if allowed is not None and "jira.search" not in allowed:
        raise HTTPException(409, "Jira is not connected. Connect it under Integrations first.")
    run = await jira_source.pull(db, c, ws.tenant_id, ws.id, actor, s)
    db.commit()
    from app.delivery.api import _rows
    return {"run": imports.run_view(run, s, _rows(db, run)), "source": imports.source_view(s)}


@project.get("/imports/template")
def import_template(ws_id: str, kind: str = "items"):
    """Downloads an empty CSV template with one example row. Query kind: items (work items) or effort (effort rows)."""
    if kind not in ("items", "effort"):
        raise HTTPException(422, "Template is items or effort.")
    return Response(imports.template(kind), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{kind} template.csv"'})


@project.post("/imports/effort")
def effort_preview(ws_id: str, body: imports.EffortUpload, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Previews an effort spreadsheet without saving anything. Body: file_name and content_base64 (CSV or Excel).
    Returns each row marked new, duplicate or error, the counts, and the rows ready to propose."""
    ws = _gate(db, c, ws_id, actor, "delivery_import", "upload effort", "spreadsheets")
    return imports.effort_preview(db, ws.tenant_id, ws.id, body)


@project.post("/imports/effort/propose", status_code=201)
def effort_propose(ws_id: str, body: imports.ApplyEffort, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Proposes recording effort rows in the Decisions register; nothing is recorded until a person approves it.
    Body: file_name and rows (from the preview). Returns the decision."""
    ws = _gate(db, c, ws_id, actor, "delivery_import", "propose effort", "spreadsheets")
    hours = sum(float(r.get("hours") or 0) for r in body.rows)
    d = governance.propose(db, ws.tenant_id, ws.id, "import.effort", body.model_dump(), actor=actor,
                           title=f"Record {len(body.rows)} effort row(s), {hours:g} h, from {body.file_name}")
    db.commit()
    return governance.view(d)


@project.get("/imports/conflicts")
def import_conflicts(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Rows of applied uploads and pulls that were not applied because the item changed in the hub."""
    ws = _see(db, c, ws_id, "spreadsheets")
    from app.delivery.models import DiSource, DiSyncRun
    names = {s.id: s.name for s in db.scalars(select(DiSource).where(DiSource.project_id == ws.id))}
    out = []
    for r in db.scalars(select(DiSyncRun).where(DiSyncRun.project_id == ws.id, DiSyncRun.status == "applied").order_by(DiSyncRun.applied_at.desc()).limit(100)):
        for x in (r.result or {}).get("conflicts", []):
            out.append({**x, "run_id": r.id, "source": names.get(r.source_id), "file": r.file_name, "at": r.applied_at.isoformat() if r.applied_at else None})
    return {"conflicts": out}


# ============================================================================ connectors: SonarQube, CI/CD, GitHub Issues, Azure DevOps, ServiceNow

from app.delivery import connectors  # noqa: E402

_MODULE = {"sonarqube": "sonarqube", "cicd": "cicd", "jenkins": "cicd", "gitlab": "cicd", "hr_leave": "forecasting", "jira_tests": "qa",
           # phase 7 connectors (app/delivery/intel/)
           "github_code": "code", "dependabot": "security", "sentry": "monitoring", "servicenow_incidents": "monitoring",
           # Engineering Intelligence (app/delivery/intel/eng_*.py)
           "gitlab_code": "code", "bitbucket_code": "code", "sonarqube_prs": "code_review", "browserstack": "test_automation",
           # DevOps and release (app/delivery/intel/devops_*.py)
           "docker_registry": "builds", "kubernetes": "service_versions", "argocd": "service_versions", "launchdarkly": "feature_flags",
           # Production and incidents (app/delivery/intel/prod_*.py)
           "datadog": "observability", "prometheus": "observability", "grafana": "observability", "pagerduty": "incidents",
           "servicenow_changes": "incidents",
           # QA Intelligence and design links (app/delivery/intel/qa_management.py, design.py)
           "xray": "qa", "zephyr": "qa", "figma": "delivery", "miro": "delivery"}


class ScheduleIn(BaseModel):
    schedule_minutes: int = Field(ge=0, le=10_080)


@project.get("/connectors")
def list_connectors(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists the project's connectors (SonarQube, CI/CD, GitHub Issues, Azure DevOps, ServiceNow, HR leave and others)
    and the kinds that can be added, with what each needs, brings and whether it runs live or mock. Returns {connectors, kinds}."""
    ws = _see(db, c, ws_id, "delivery")
    tools = {n: (i.mock, getattr(i, "reason", "")) for n, i in c.tools.integrations().items()}
    extra = connectors.EXTRA
    kinds = [{"kind": k, "title": t, "needs": list(need), "brings": brings,
              "mode": "mock" if tools.get(extra[k].integration or k if k in extra else k, (True,))[0] else "live",
              "fields": extra[k].fields if k in extra else {}, "hint": extra[k].hint if k in extra else ""}
             for k, (t, _, need, brings) in connectors.KINDS.items()]
    return {"connectors": [connectors.view(s) for s in connectors.listing(db, ws.id)], "kinds": kinds}


@project.post("/connectors", status_code=201)
def add_connector(ws_id: str, body: connectors.ConnectorIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                  actor: str = Depends(get_actor)):
    """Adds a connector. Body: name, kind, settings (for example repo or project), schedule_minutes (0 for by hand only),
    missing_policy and active. Returns the connector."""
    ws = _gate(db, c, ws_id, actor, "delivery_import", "add a connector", _MODULE.get(body.kind, "ticketing"))
    s = connectors.save(db, ws.tenant_id, ws.id, actor, body)
    db.commit()
    return connectors.view(s)


@project.put("/connectors/{source_id}")
def change_connector(ws_id: str, source_id: str, body: connectors.ConnectorIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                     actor: str = Depends(get_actor)):
    """Changes a connector. Body as for adding one. Returns the connector."""
    ws = _gate(db, c, ws_id, actor, "delivery_import", "change a connector", _MODULE.get(body.kind, "ticketing"))
    s = connectors.save(db, ws.tenant_id, ws.id, actor, body, imports.source(db, ws.id, source_id))
    db.commit()
    return connectors.view(s)


@project.put("/connectors/{source_id}/schedule")
def schedule_connector(ws_id: str, source_id: str, body: ScheduleIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                       actor: str = Depends(get_actor)):
    """Sets how often a connector is pulled. Body: schedule_minutes (0 for by hand only, else at least 15). Returns the connector."""
    ws = _gate(db, c, ws_id, actor, "delivery_import", "schedule a connector", "delivery")
    s = connectors.schedule(db, imports.source(db, ws.id, source_id), body.schedule_minutes, actor)
    db.commit()
    return connectors.view(s)


@project.delete("/connectors/{source_id}", status_code=204)
def delete_connector(ws_id: str, source_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Deletes a connector and its runs; items it brought stay in the hub. Refused while one of its runs waits for a decision
    (HTTP 409). Returns 204 with no body."""
    ws = _gate(db, c, ws_id, actor, "delivery_import", "delete a connector", "delivery")
    s = imports.source(db, ws.id, source_id)
    if s.kind not in connectors.KINDS:
        raise HTTPException(422, "This source is not a connector.")
    imports.delete_source(db, s, actor)
    db.commit()
    return Response(status_code=204)


@project.post("/connectors/{source_id}/test")
async def test_connector(ws_id: str, source_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Test a connector (advanced level, P1): reachable with the credentials of the server or the organisation, and one read with its
    settings. Nothing is saved; the test is recorded in the audit."""
    s0 = imports.source(db, ws_id, source_id)
    ws = _gate(db, c, ws_id, actor, "delivery_import", "test a connector", _MODULE.get(s0.kind, "ticketing"))
    from app import tenancy
    got = await connectors.test(tenancy.container_of_project(c, ws), s0)
    audit(db, "di.connector.tested", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, source=s0.id, mode=got["mode"], ok=got["read_ok"])
    db.commit()
    return got


@project.post("/connectors/{source_id}/pull", status_code=201)
async def pull_connector(ws_id: str, source_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Pulls once from a connector. Quality figures, deployments and leave are recorded at once; work items are staged as a run
    to be proposed and approved. Returns what was brought, whether it was mock, notes, the run if any, and the source."""
    s0 = imports.source(db, ws_id, source_id)
    ws = _gate(db, c, ws_id, actor, "delivery_import", "pull from a connector", _MODULE.get(s0.kind, "ticketing"))
    from app import tenancy
    got = await connectors.pull(db, tenancy.container_of_project(c, ws), ws.tenant_id, ws.id, actor, s0)
    db.commit()
    out = {k: v for k, v in got.items() if k != "run"}
    if "run" in got:
        from app.delivery.api import _rows
        out["run"] = imports.run_view(got["run"], s0, _rows(db, got["run"]))
    return {**out, "source": connectors.view(s0)}
