"""People of a project and the capacity of its sprints.

Capacity of a person in a period = working days (Monday to Friday) less the public holidays of their location, less days off,
times hours per day, times the share of their time on the project, times the focus factor (setting capacity.focus_factor:
meetings, support and the like take the rest). Holidays come from calendars kept per location for the whole organisation or for
one project; a holiday without a location applies to everybody.
The computed capacity is shown next to the capacity set on the period; a person decides whether to use it.

Leave (advanced level): dated leave of a person is typed in, uploaded as CSV, or pulled from an HR system (connector hr_leave). Its
working days inside a sprint, less holidays, count as days off there, added to the days off typed for the sprint. When the HR system
gives fewer days than the working days of the leave (half days), the days are spread over them.
"""
from __future__ import annotations

import csv
import io
from datetime import date, timedelta

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import config
from app.delivery.models import DiAvailability, DiHoliday, DiLeave, DiPeriod, DiPerson, DiWorkItem, DiWorklog
from app.pipeline.engine import audit

config.register(config.Key("capacity.focus_factor", "Share of working time that goes to planned work", "float", 0.8,
                           ("platform", "tenant", "business_unit", "project"), "Capacity", minimum=0.1, maximum=1,
                           help="0.8: a fifth of the time goes to meetings, support and the like."))


class PersonIn(BaseModel):
    person: str = Field(min_length=1, max_length=120)
    display_name: str = Field(default="", max_length=160)
    role: str = Field(default="", max_length=60)
    hours_per_day: float = Field(default=8, gt=0, le=24)
    allocation: float = Field(default=1, ge=0, le=1)
    skills: list[str] = Field(default_factory=list, max_length=30)
    active: bool = True
    team: str = Field(default="", max_length=60)
    location: str = Field(default="", max_length=60)


def person(db: Session, project_id: str, pid: str) -> DiPerson:
    p = db.get(DiPerson, pid)
    if p is None or p.project_id != project_id:
        raise HTTPException(404, "Person not found.")
    return p


def save(db: Session, tenant_id: str, project_id: str, actor: str, body: PersonIn, p: DiPerson | None = None) -> DiPerson:
    clash = db.scalar(select(DiPerson.id).where(DiPerson.project_id == project_id, DiPerson.person == body.person.strip()))
    if clash and (p is None or clash != p.id):
        raise HTTPException(409, f"{body.person} is in the team already.")
    if p is None:
        p = DiPerson(tenant_id=tenant_id, project_id=project_id, created_by=actor)
        db.add(p)
    for k, v in body.model_dump().items():
        setattr(p, k, v.strip() if isinstance(v, str) else [s.strip()[:40] for s in v if s.strip()] if k == "skills" else v)
    db.flush()
    audit(db, "di.person.saved", tenant_id=tenant_id, workspace_id=project_id, actor=actor, person=p.person)
    return p


def delete(db: Session, p: DiPerson, actor: str) -> None:
    """A person with recorded effort is made inactive instead, so that figures per person keep their meaning."""
    if db.scalar(select(DiWorklog.id).where(DiWorklog.project_id == p.project_id, DiWorklog.person == p.person).limit(1)):
        raise HTTPException(409, f"{p.person} has recorded effort. Make them inactive instead.")
    audit(db, "di.person.deleted", tenant_id=p.tenant_id, workspace_id=p.project_id, actor=actor, person=p.person)
    db.delete(p)


def person_view(p: DiPerson) -> dict:
    return {"id": p.id, "person": p.person, "display_name": p.display_name, "role": p.role, "hours_per_day": p.hours_per_day,
            "allocation": p.allocation, "skills": p.skills, "active": p.active, "team": p.team, "location": p.location}


class AwayIn(BaseModel):
    period_id: str
    days_off: float = Field(ge=0, le=366)
    note: str = Field(default="", max_length=500)


def set_away(db: Session, p: DiPerson, body: AwayIn) -> None:
    per = db.get(DiPeriod, body.period_id)
    if per is None or per.project_id != p.project_id:
        raise HTTPException(404, "Period not found.")
    a = db.scalar(select(DiAvailability).where(DiAvailability.person_id == p.id, DiAvailability.period_id == per.id))
    if a is None:
        a = DiAvailability(tenant_id=p.tenant_id, project_id=p.project_id, person_id=p.id, period_id=per.id)
        db.add(a)
    a.days_off, a.note = body.days_off, body.note
    db.flush()


def workdays(start: date | None, end: date | None) -> int:
    if not start or not end or end < start:
        return 0
    n, d = 0, start
    while d <= end:
        n += d.weekday() < 5
        d += timedelta(days=1)
    return n


def holidays_between(db: Session, tenant_id: str, project_id: str, start: date | None, end: date | None) -> list[DiHoliday]:
    """Holidays on working days of a period: the organisation's and the project's own."""
    if not start or not end:
        return []
    return [h for h in db.scalars(select(DiHoliday).where(DiHoliday.tenant_id == tenant_id, DiHoliday.on_date >= start, DiHoliday.on_date <= end,
                                                          (DiHoliday.project_id.is_(None)) | (DiHoliday.project_id == project_id)))
            if h.on_date.weekday() < 5]


def period_capacity(db: Session, tenant_id: str, project_id: str, per: DiPeriod) -> dict:
    focus = config.value(db, tenant_id, project_id, "capacity.focus_factor")
    days = workdays(per.starts_on, per.ends_on)
    hols = holidays_between(db, tenant_id, project_id, per.starts_on, per.ends_on)
    away = {a.person_id: a for a in db.scalars(select(DiAvailability).where(DiAvailability.period_id == per.id))}
    leave = leave_between(db, project_id, per.starts_on, per.ends_on)
    all_hols = holidays_between(db, tenant_id, project_id, *_widest(leave, per))
    rows = []
    for p in db.scalars(select(DiPerson).where(DiPerson.project_id == project_id, DiPerson.active.is_(True)).order_by(DiPerson.person)):
        off = away[p.id].days_off if p.id in away else 0
        mine = sorted({h.on_date for h in hols if h.location in ("", p.location)})
        on_leave = round(sum(leave_days(lv, per.starts_on, per.ends_on, {h.on_date for h in all_hols if h.location in ("", p.location)})
                             for lv in leave if lv.person_id == p.id), 2)
        h = round(max(days - len(mine) - off - on_leave, 0) * p.hours_per_day * p.allocation * focus, 1)
        rows.append({"person_id": p.id, "person": p.person, "role": p.role, "team": p.team, "location": p.location, "days": days,
                     "holidays": len(mine), "holiday_dates": [d.isoformat() for d in mine], "days_off": off, "leave_days": on_leave, "hours": h})
    load = {}
    for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.period_id == per.id, DiWorkItem.archived.is_(False))):
        if i.assignee:
            load[i.assignee] = load.get(i.assignee, 0) + (i.remaining_hours if i.remaining_hours is not None else i.estimate_hours or 0)
    for r in rows:
        r["assigned_h"] = round(load.pop(r["person"], 0), 1)
        r["load"] = round(r["assigned_h"] / r["hours"], 2) if r["hours"] else None
    total = round(sum(r["hours"] for r in rows), 1)
    return {"period_id": per.id, "period": per.name, "workdays": days, "focus_factor": focus, "people": rows, "computed_h": total,
            "set_h": per.capacity_hours, "assigned_to_others": {k: round(v, 1) for k, v in load.items()},
            "holidays": [holiday_view(x) for x in sorted(hols, key=lambda x: (x.on_date, x.location))],
            "formula": "(working days − holidays of the person's location − days off − leave) × hours per day × allocation × focus factor"}


# ------------------------------------------------------------------ leave (advanced level)

class LeaveIn(BaseModel):
    person_id: str
    starts_on: date
    ends_on: date
    days: float | None = Field(default=None, gt=0, le=366)
    kind: str = Field(default="leave", max_length=40)
    note: str = Field(default="", max_length=500)


def _widest(leave: list[DiLeave], per: DiPeriod) -> tuple[date | None, date | None]:
    starts = [x.starts_on for x in leave] + ([per.starts_on] if per.starts_on else [])
    ends = [x.ends_on for x in leave] + ([per.ends_on] if per.ends_on else [])
    return (min(starts) if starts else None, max(ends) if ends else None)


def _workdays_set(start: date, end: date, skip: set[date]) -> list[date]:
    out, d = [], start
    while d <= end:
        if d.weekday() < 5 and d not in skip:
            out.append(d)
        d += timedelta(days=1)
    return out


def leave_days(lv: DiLeave, start: date | None, end: date | None, holiday_dates: set[date]) -> float:
    """Working days of a leave inside [start, end], holidays left out. Half days of the HR system are spread over its working days."""
    if not start or not end or lv.ends_on < start or lv.starts_on > end:
        return 0.0
    whole = _workdays_set(lv.starts_on, lv.ends_on, holiday_dates)
    inside = [d for d in whole if start <= d <= end]
    if not whole:
        return 0.0
    share = min(lv.days, len(whole)) / len(whole) if lv.days is not None else 1.0
    return round(len(inside) * share, 2)


def leave_between(db: Session, project_id: str, start: date | None, end: date | None) -> list[DiLeave]:
    if not start or not end:
        return []
    return list(db.scalars(select(DiLeave).where(DiLeave.project_id == project_id, DiLeave.starts_on <= end, DiLeave.ends_on >= start)))


def leave_view(lv: DiLeave, names: dict[str, str] | None = None) -> dict:
    return {"id": lv.id, "person_id": lv.person_id, "person": (names or {}).get(lv.person_id, ""), "starts_on": lv.starts_on.isoformat(),
            "ends_on": lv.ends_on.isoformat(), "days": lv.days, "kind": lv.kind, "source": lv.source, "note": lv.note}


def leave_list(db: Session, project_id: str, year: int | None = None) -> list[dict]:
    names = {p.id: p.person for p in db.scalars(select(DiPerson).where(DiPerson.project_id == project_id))}
    q = select(DiLeave).where(DiLeave.project_id == project_id)
    if year:
        q = q.where(DiLeave.ends_on >= date(year, 1, 1), DiLeave.starts_on <= date(year, 12, 31))
    return [leave_view(x, names) for x in db.scalars(q.order_by(DiLeave.starts_on))]


def add_leave(db: Session, tenant_id: str, project_id: str, actor: str, body: LeaveIn, source: str = "manual", source_id: str | None = None) -> DiLeave:
    p = person(db, project_id, body.person_id)
    if body.ends_on < body.starts_on:
        raise HTTPException(422, "The leave ends before it starts.")
    if (body.ends_on - body.starts_on).days > 366:
        raise HTTPException(422, "A leave is at most a year long.")
    lv = DiLeave(tenant_id=tenant_id, project_id=project_id, person_id=p.id, starts_on=body.starts_on, ends_on=body.ends_on, days=body.days,
                 kind=body.kind.strip() or "leave", note=body.note, source=source, source_id=source_id, created_by=actor)
    db.add(lv)
    db.flush()
    audit(db, "di.leave.added", tenant_id=tenant_id, workspace_id=project_id, actor=actor, person=p.person, starts=body.starts_on.isoformat(),
          ends=body.ends_on.isoformat(), source=source)
    return lv


def delete_leave(db: Session, project_id: str, lid: str, actor: str) -> None:
    lv = db.get(DiLeave, lid)
    if lv is None or lv.project_id != project_id:
        raise HTTPException(404, "Leave not found.")
    if lv.source == "hr":
        raise HTTPException(409, "This leave comes from the HR system. Change it there; the next pull follows.")
    audit(db, "di.leave.removed", tenant_id=lv.tenant_id, workspace_id=project_id, actor=actor, leave=lv.id)
    db.delete(lv)


def _match(name: str, people: list[DiPerson]) -> DiPerson | None:
    n = " ".join(name.lower().split())
    if not n:
        return None
    exact = [p for p in people if n in (p.person.lower(), (p.display_name or "").lower())]
    if exact:
        return exact[0]
    first = [p for p in people if n.split(" ")[0] in (p.person.lower().split(".")[0], (p.display_name or " ").lower().split(" ")[0])]
    return first[0] if len(first) == 1 else None


def import_leave(db: Session, tenant_id: str, project_id: str, actor: str, text: str) -> dict:
    """CSV: person, from (YYYY-MM-DD), to, days (optional), kind (optional). The person is the id or display name of a team member."""
    people = list(db.scalars(select(DiPerson).where(DiPerson.project_id == project_id)))
    rows = list(csv.reader(io.StringIO(text.strip())))
    if rows and rows[0] and rows[0][0].strip().lower() in ("person", "name", "employee"):
        rows = rows[1:]
    if len(rows) > 5000:
        raise HTTPException(422, "Up to 5000 rows at a time.")
    added, errors = 0, []
    for n, r in enumerate(rows, start=1):
        if not r or not any(x.strip() for x in r):
            continue
        p = _match(r[0], people)
        if p is None:
            errors.append({"row": n, "problem": f"{r[0].strip()[:60]} is not in the team"})
            continue
        try:
            body = LeaveIn(person_id=p.id, starts_on=date.fromisoformat(r[1].strip()), ends_on=date.fromisoformat((r[2] if len(r) > 2 and r[2].strip() else r[1]).strip()),
                           days=float(r[3]) if len(r) > 3 and r[3].strip() else None, kind=(r[4] if len(r) > 4 else "").strip() or "leave")
            with db.begin_nested():
                add_leave(db, tenant_id, project_id, actor, body, source="csv")
            added += 1
        except (ValueError, IndexError, HTTPException) as e:
            errors.append({"row": n, "problem": (getattr(e, "detail", None) or str(e))[:200]})
    return {"added": added, "errors": errors}


def apply_hr(db: Session, tenant_id: str, project_id: str, actor: str, data: dict, start: date, end: date) -> dict:
    """Leave from the HR system between two dates: new rows added, changed rows updated, rows no longer there (cancelled) removed."""
    people = list(db.scalars(select(DiPerson).where(DiPerson.project_id == project_id)))
    have = {x.source_id: x for x in db.scalars(select(DiLeave).where(DiLeave.project_id == project_id, DiLeave.source == "hr",
                                                                    DiLeave.ends_on >= start, DiLeave.starts_on <= end))}
    added, updated, unmatched, seen = 0, 0, set(), set()
    for r in data.get("leave") or []:
        p = _match(str(r.get("person") or ""), people)
        try:
            s, e = date.fromisoformat(str(r.get("starts_on"))[:10]), date.fromisoformat(str(r.get("ends_on") or r.get("starts_on"))[:10])
        except ValueError:
            continue
        if p is None:
            unmatched.add(str(r.get("person") or "?")[:60])
            continue
        sid = str(r.get("id") or f"{p.id}:{s}:{e}")[:120]
        seen.add(sid)
        days = float(r["days"]) if r.get("days") not in (None, "") else None
        if sid in have:
            lv = have[sid]
            if (lv.person_id, lv.starts_on, lv.ends_on, lv.days, lv.kind) != (p.id, s, e, days, str(r.get("kind") or "leave")[:40]):
                lv.person_id, lv.starts_on, lv.ends_on, lv.days, lv.kind = p.id, s, e, days, str(r.get("kind") or "leave")[:40]
                updated += 1
        elif e >= s:
            add_leave(db, tenant_id, project_id, actor, LeaveIn(person_id=p.id, starts_on=s, ends_on=e, days=days, kind=str(r.get("kind") or "leave")[:40]),
                      source="hr", source_id=sid)
            added += 1
    removed = 0
    for sid, lv in have.items():
        if sid not in seen:
            db.delete(lv)
            removed += 1
    db.flush()
    return {"added": added, "updated": updated, "removed": removed, "unmatched": sorted(unmatched)}


# ------------------------------------------------------------------ holiday calendars

class HolidayIn(BaseModel):
    on_date: date
    name: str = Field(min_length=1, max_length=160)
    location: str = Field(default="", max_length=60)


def holiday_view(h: DiHoliday) -> dict:
    return {"id": h.id, "on_date": h.on_date.isoformat(), "name": h.name, "location": h.location, "scope": "project" if h.project_id else "organisation"}


def holidays(db: Session, tenant_id: str, project_id: str | None, year: int | None = None) -> list[DiHoliday]:
    q = select(DiHoliday).where(DiHoliday.tenant_id == tenant_id)
    q = q.where(DiHoliday.project_id.is_(None)) if project_id is None else q.where((DiHoliday.project_id.is_(None)) | (DiHoliday.project_id == project_id))
    if year:
        q = q.where(DiHoliday.on_date >= date(year, 1, 1), DiHoliday.on_date <= date(year, 12, 31))
    return list(db.scalars(q.order_by(DiHoliday.on_date, DiHoliday.location)))


def add_holiday(db: Session, tenant_id: str, project_id: str | None, actor: str, body: HolidayIn) -> DiHoliday:
    loc = body.location.strip()
    if db.scalar(select(DiHoliday.id).where(DiHoliday.tenant_id == tenant_id, DiHoliday.on_date == body.on_date, DiHoliday.location == loc,
                                            DiHoliday.project_id.is_(None) if project_id is None else DiHoliday.project_id == project_id)):
        raise HTTPException(409, f"{body.on_date} is a holiday{' in ' + loc if loc else ''} already.")
    h = DiHoliday(tenant_id=tenant_id, project_id=project_id, on_date=body.on_date, name=body.name.strip(), location=loc, created_by=actor)
    db.add(h)
    db.flush()
    audit(db, "di.holiday.added", tenant_id=tenant_id, workspace_id=project_id, actor=actor, on=body.on_date.isoformat(), location=loc)
    return h


def delete_holiday(db: Session, tenant_id: str, project_id: str | None, hid: str, actor: str) -> None:
    h = db.get(DiHoliday, hid)
    if h is None or h.tenant_id != tenant_id or h.project_id != project_id:
        raise HTTPException(404, "Holiday not found here." + (" An organisation holiday is removed in Organisation, Delivery." if h and h.project_id is None else ""))
    audit(db, "di.holiday.removed", tenant_id=tenant_id, workspace_id=project_id, actor=actor, on=h.on_date.isoformat(), location=h.location)
    db.delete(h)


def import_holidays(db: Session, tenant_id: str, project_id: str | None, actor: str, text: str) -> dict:
    """A calendar as CSV: date (YYYY-MM-DD), name, location (empty: everybody). A date already there is skipped."""
    added, skipped, errors = 0, 0, []
    rows = list(csv.reader(io.StringIO(text.strip())))
    if rows and rows[0] and rows[0][0].strip().lower() in ("date", "on_date", "day"):
        rows = rows[1:]
    if len(rows) > 2000:
        raise HTTPException(422, "Up to 2000 holidays at a time.")
    for n, r in enumerate(rows, start=1):
        if not r or not any(x.strip() for x in r):
            continue
        try:
            body = HolidayIn(on_date=date.fromisoformat(r[0].strip()), name=(r[1] if len(r) > 1 else "").strip() or "Holiday",
                             location=(r[2] if len(r) > 2 else "").strip())
        except (ValueError, IndexError) as e:
            errors.append({"row": n, "problem": f"{e}"[:200]})
            continue
        try:
            with db.begin_nested():
                add_holiday(db, tenant_id, project_id, actor, body)
            added += 1
        except HTTPException:
            skipped += 1
    return {"added": added, "skipped": skipped, "errors": errors}
