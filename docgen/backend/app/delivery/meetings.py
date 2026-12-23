"""Meeting notes, what they decided, and the action items they gave (phase 5).

Notes are typed or pasted, or a Microsoft Teams transcript (.vtt) is uploaded. Actions, decisions and risks are found by fixed
rules (no model): lines that start with "Action:", "AI:", "TODO", "[ ]", "Decision:", "Agreed:", "Risk:", "Blocker:" and the
like (requirements and open questions too, for Requirement Intelligence: app/requirements/meeting_rules.py), with "@person" or "Owner: person" for whom and "by 2027-01-15" or "due 15 Jan" for when. Each found line keeps its line
number. Action items become work items only through the register (action meeting.actions), so a person checks them first.

Notifications: when the setting notify.teams_webhook holds an incoming-webhook address of Microsoft Teams, a short message is
sent for every decision that waits for a person. Nothing is sent when it is empty (the default).

A local model may read the notes as well (POST …/suggest, advanced level): it suggests action items the rules did not find, with an
owner and a due date. Each suggestion must quote a line of the notes, its owner must be an attendee or a person of the team and its
date must be a real date after the meeting; anything else is dropped. Suggestions are kept apart from what the rules found, marked
as written by a model, and become work items only through the same register action, after a person approved them.
"""
from __future__ import annotations

import logging
import re
import threading
from datetime import date, datetime

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import ai, config, governance
from app.delivery import work as w
from app.delivery.models import DiMeeting, DiPeriod, DiPerson
from app.models import Workspace
from app.pipeline.engine import audit
from app.requirements import meeting_rules

log = logging.getLogger(__name__)
_L = ("platform", "tenant", "business_unit", "project")
config.register(config.Key("meetings.kinds", "Kinds of meeting", "list", ["standup", "planning", "review", "retrospective", "steering", "client", "meeting",
                                                                         "discovery", "requirements workshop", "refinement"],
                           _L, "Meetings"))
config.register(config.Key("meetings.action_kind", "Kind of work item an action becomes", "str", "task", _L, "Meetings"))
config.register(config.Key("notify.teams_webhook", "Microsoft Teams incoming webhook for decisions that wait", "str", "", ("tenant", "business_unit", "project"),
                           "Notifications", help="Empty: nothing is sent. Only https addresses are used."))

ACTION = re.compile(r"^\s*(?:[-*•]\s*)?(?:\[ \]|action(?: item)?s?\s*[:\-]|ai\s*[:\-]|todo\s*[:\-]?|follow[- ]?up\s*[:\-])\s*(.+)$", re.I)
DECISION = re.compile(r"^\s*(?:[-*•]\s*)?(?:decision|decided|agreed|resolved)\s*[:\-]\s*(.+)$", re.I)
RISK = re.compile(r"^\s*(?:[-*•]\s*)?(?:risk|issue|blocker|concern)\s*[:\-]\s*(.+)$", re.I)
OWNER = re.compile(r"(?:@([\w.\-]+)|owner\s*[:=]\s*([\w.\- ]+?)(?=[,;)]|$| by | due ))", re.I)
DUE = re.compile(r"\b(?:by|due|before)\s+(\d{4}-\d{2}-\d{2}|\d{1,2}\s+[A-Za-z]{3,9}(?:\s+\d{4})?)", re.I)


def _due(text: str, held: date) -> str | None:
    m = DUE.search(text)
    if not m:
        return None
    s = m.group(1)
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%d %b", "%d %B"):
        try:
            d = datetime.strptime(s, fmt).date()
            if "%Y" not in fmt:
                d = d.replace(year=held.year if d >= held.replace(year=d.year) else held.year + 1)
            return d.isoformat()
        except ValueError:
            continue
    return None


def extract(notes: str, held: date) -> dict:
    out = {"actions": [], "decisions": [], "risks": []}
    for n, line in enumerate(notes.splitlines(), start=1):
        text = re.sub(r"^\s*[\w .'-]{1,40}:\s+(?=(?:action|ai|todo|decision|agreed|risk|blocker)\b)", "", line, flags=re.I)   # "Ravi: Action: …" in transcripts
        if m := ACTION.match(text):
            body = m.group(1).strip()
            o = OWNER.search(body)
            title = re.sub(r"\s+", " ", OWNER.sub("", DUE.sub("", body))).strip(" -,;.")
            if len(title) >= 3:
                out["actions"].append({"line": n, "text": body[:500], "title": title[:300], "assignee": (o.group(1) or o.group(2)).strip() if o else "",
                                       "due_on": _due(body, held)})
        elif m := DECISION.match(text):
            out["decisions"].append({"line": n, "text": m.group(1).strip()[:1000]})
        elif m := RISK.match(text):
            out["risks"].append({"line": n, "text": m.group(1).strip()[:1000]})
    out.update(meeting_rules.extract(notes))      # requirements and open questions, for Requirement Intelligence
    return out


def with_requirements(m: DiMeeting) -> dict:
    """The extraction of a meeting, with requirements and questions. A meeting saved before they were found by the rules gets them now
    (kept on the meeting; the caller commits)."""
    ex = dict(m.extracted or {})
    if "requirements" not in ex or "questions" not in ex:
        ex.update(meeting_rules.extract(m.notes or ""))
        m.extracted = ex
    return ex


def from_vtt(raw: str) -> str:
    """A Teams transcript (WebVTT) as plain lines "Speaker: text"."""
    lines, speaker = [], None
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith(("WEBVTT", "NOTE")) or "-->" in s or s.isdigit():
            continue
        if m := re.match(r"<v\s+([^>]+)>(.*?)(?:</v>)?$", s):
            speaker, s = m.group(1).strip(), m.group(2).strip()
        if re.fullmatch(r"[0-9a-f-]{8,}(/\d+-\d+)?", s):
            continue
        lines.append(f"{speaker}: {s}" if speaker else s)
    return "\n".join(lines)


class MeetingIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    kind: str = Field(default="meeting", max_length=40)
    held_on: date
    period_id: str | None = None
    attendees: list[str] = Field(default_factory=list, max_length=200)
    notes: str = Field(default="", max_length=200_000)
    transcript_vtt: str | None = Field(default=None, max_length=2_000_000)


def meeting(db: Session, project_id: str, mid: str) -> DiMeeting:
    m = db.get(DiMeeting, mid)
    if m is None or m.project_id != project_id:
        raise HTTPException(404, "Meeting not found.")
    return m


def save(db: Session, tenant_id: str, project_id: str, actor: str, body: MeetingIn, m: DiMeeting | None = None) -> DiMeeting:
    kinds = config.value(db, tenant_id, project_id, "meetings.kinds")
    if body.kind not in kinds:
        raise HTTPException(422, f"Kind is one of {', '.join(kinds)} (setting meetings.kinds).")
    if body.period_id and ((p := db.get(DiPeriod, body.period_id)) is None or p.project_id != project_id):
        raise HTTPException(404, "Period not found.")
    if body.held_on > date.today():
        raise HTTPException(422, "Notes are of a meeting that took place.")
    notes = body.notes
    source = m.source if m else "manual"
    if body.transcript_vtt:
        notes = (notes + "\n\n" if notes else "") + from_vtt(body.transcript_vtt)
        source = "teams"
    if not notes.strip():
        raise HTTPException(422, "Add the notes or a transcript.")
    if m is None:
        m = DiMeeting(tenant_id=tenant_id, project_id=project_id, created_by=actor)
        db.add(m)
    m.title, m.kind, m.held_on, m.period_id, m.notes, m.source = body.title, body.kind, body.held_on, body.period_id, notes, source
    m.attendees = [a.strip()[:120] for a in body.attendees if a.strip()]
    m.extracted = extract(notes, body.held_on)
    db.flush()
    audit(db, "di.meeting.saved", tenant_id=tenant_id, workspace_id=project_id, actor=actor, meeting=m.id, actions=len(m.extracted["actions"]))
    return m


def view(m: DiMeeting, full: bool = False) -> dict:
    out = {"id": m.id, "title": m.title, "kind": m.kind, "held_on": m.held_on.isoformat(), "period_id": m.period_id, "attendees": m.attendees,
           "source": m.source, "counts": {k: len(v) for k, v in (m.extracted or {}).items()}, "by": m.created_by, "at": m.created_at.isoformat()}
    if full:
        out.update(notes=m.notes, extracted={**(m.extracted or {}), **({} if "requirements" in (m.extracted or {}) else meeting_rules.extract(m.notes or ""))})
    return out


class Actions(BaseModel):
    meeting_id: str
    actions: list[dict] = Field(min_length=1, max_length=100)


def propose_actions(db: Session, m: DiMeeting, actor: str, lines: list[int] | None, suggested: list[int] | None = None):
    acts = [a for a in m.extracted.get("actions", []) if lines is None or a["line"] in lines] if lines is None or lines else []
    if suggested:
        acts += [a for a in ((m.extracted or {}).get("suggested") or {}).get("actions", []) if a["line"] in suggested]
    if not acts:
        raise HTTPException(422, "No action items to propose.")
    by_model = [a for a in acts if a.get("by") == "model"]
    return governance.propose(db, m.tenant_id, m.project_id, "meeting.actions",
                              {"meeting_id": m.id, "actions": [{k: a[k] for k in ("line", "title", "assignee", "due_on")} for a in acts]}, actor=actor,
                              title=f"{len(acts)} action item(s) from {m.title} ({m.held_on.isoformat()})",
                              summary="Each becomes a work item when approved. Change the list before approving if needed."
                                      + (f" {len(by_model)} of them were suggested by a local model; check the owner and the date." if by_model else ""),
                              evidence=[{"ref": f"meeting:{m.id}#L{a['line']}", "text": a["text"] + (" (suggested by a local model)" if a.get("by") == "model" else "")}
                                        for a in acts[:20]])


# ------------------------------------------------------------------ suggestions by a local model (advanced level)

SUGGEST_SCHEMA = {"type": "object", "properties": {
    "actions": {"type": "array", "items": {"type": "object", "properties": {"title": {"type": "string"}, "owner": {"type": "string"},
                                                                           "due": {"type": "string"}, "quote": {"type": "string"}}, "required": ["title", "quote"]}},
    "decisions": {"type": "array", "items": {"type": "object", "properties": {"text": {"type": "string"}, "quote": {"type": "string"}}, "required": ["text", "quote"]}},
    "risks": {"type": "array", "items": {"type": "object", "properties": {"text": {"type": "string"}, "quote": {"type": "string"}}, "required": ["text", "quote"]}}},
    "required": ["actions"]}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").lower()).strip(" .,;:-\"'")


def _line_of(notes: list[str], quote: str) -> int | None:
    q = _norm(quote)
    if len(q) < 8:
        return None
    return next((n for n, line in enumerate(notes, start=1) if q in _norm(line)), None)


def _person(name: str, known: dict[str, str]) -> str:
    """The known person a model named: same id, same display name, or the same first name when only one person has it."""
    n = _norm(name).lstrip("@")
    if not n:
        return ""
    if n in known:
        return known[n]
    first = [v for k, v in known.items() if k.split(" ")[0] == n.split(" ")[0]]
    return first[0] if len(set(first)) == 1 else ""


_SMALL = {"the", "and", "for", "with", "from", "into", "onto", "about", "before", "after", "will", "should", "must", "need", "needs", "to", "by", "on", "of", "in", "a", "an"}


def _title(title: str, line: str) -> str:
    """The model's title when every word of it is in the line it quotes; otherwise the line itself. A small model sometimes
    answers with the examples of its instructions ('Ben will add tests') instead of words of the notes."""
    words = [w for w in re.findall(r"[a-z0-9]{3,}", _norm(title)) if w not in _SMALL]
    said = set(re.findall(r"[a-z0-9]{3,}", _norm(line)))
    if words and all(w in said for w in words):
        return title
    plain = re.sub(r"^\s*(?:[-*•]\s*)?(?:action(?: item)?|todo|\[ \])\s*:?\s*", "", line, flags=re.I).strip().rstrip(".")
    return plain[:300] or title


def _named_in(line: str, known: dict[str, str]) -> str:
    """The one known person whose name or user name is written in the line, or ''."""
    text = _norm(line)
    hit = {v for k, v in known.items() if k and re.search(r"(?<![\w.])@?" + re.escape(k) + r"(?![\w])", text)}
    return hit.pop() if len(hit) == 1 else ""


def _date(s: str, held: date) -> str | None:
    s = (s or "").strip()
    d = _due(f"by {s}", held) if s else None
    if d is None:
        return None
    dd = date.fromisoformat(d)
    return d if held <= dd <= held.replace(year=held.year + 1) else None


async def suggest(db: Session, c, m: DiMeeting, actor: str) -> dict:
    """Ask the local model for what the rules may have missed. Raises HTTP 503 when no local model answers."""
    text = m.notes or ""
    lines = text.splitlines()
    known: dict[str, str] = {}
    for p in db.scalars(select(DiPerson).where(DiPerson.project_id == m.project_id)):
        known[_norm(p.person)] = p.person
        if p.display_name:
            known[_norm(p.display_name)] = p.person
    for a in m.attendees or []:
        known.setdefault(_norm(a), a)
    numbered = "\n".join(f"{n}: {line}" for n, line in enumerate(lines, start=1))[:16_000]
    system = ("You read the notes of a project meeting and list the action items, the decisions and the risks. An action item is anything a person "
              "will do, said in any words: 'Ben will add tests', 'Anya to check with the client', 'we need someone to update the plan'. List every one, "
              "including those already marked 'Action:'. A decision is something agreed; a risk is something that may go wrong or blocks the work. "
              "For each, copy in `quote` the exact words of the note it comes from. `owner` is the person who will do it, as written in the notes; "
              "`due` is the date it is due as written (2027-01-15 or 15 Jan), or empty. Leave out what is not in the notes.")
    user = f"Meeting: {m.title} on {m.held_on.isoformat()}. Attendees: {', '.join(m.attendees or []) or 'not given'}.\n\nNotes (numbered lines):\n{numbered}"
    try:
        data, alias = await ai.ask_json(db, c, m.tenant_id, m.project_id, system, user, SUGGEST_SCHEMA, purpose="delivery.meeting_actions")
    except ai.NoModel as e:
        raise HTTPException(503, str(e)) from None
    taken = {a["line"] for a in (m.extracted or {}).get("actions", [])}
    found: dict[str, list] = {"actions": [], "decisions": [], "risks": []}
    dropped = []
    for a in (data.get("actions") or [])[:50]:
        if not isinstance(a, dict):
            continue
        n = _line_of(lines, str(a.get("quote") or ""))
        title = re.sub(r"\s+", " ", str(a.get("title") or "")).strip()[:300]
        if n is None or len(title) < 3:
            dropped.append({"title": title[:120], "why": "its quote is not in the notes" if n is None else "no title"})
            continue
        if n in taken or any(x["line"] == n for x in found["actions"]):
            continue                      # the rules found this line already
        owner = _person(str(a.get("owner") or ""), known) or _named_in(lines[n - 1], known)
        title = _title(title, lines[n - 1].strip())
        found["actions"].append({"line": n, "text": lines[n - 1].strip()[:500], "title": title, "assignee": owner, "due_on": _date(str(a.get("due") or ""), m.held_on),
                                 "owner_said": str(a.get("owner") or "")[:120], "by": "model"})
    for kind in ("decisions", "risks"):
        have = {x["line"] for x in (m.extracted or {}).get(kind, [])}
        for x in (data.get(kind) or [])[:50]:
            if not isinstance(x, dict):
                continue
            n = _line_of(lines, str(x.get("quote") or "")) or _line_of(lines, str(x.get("text") or ""))
            if n is None:
                dropped.append({"title": str(x.get("text") or "")[:120], "why": "its quote is not in the notes"})
            elif n not in have and all(y["line"] != n for y in found[kind]):
                found[kind].append({"line": n, "text": str(x.get("text") or lines[n - 1]).strip()[:1000], "by": "model"})
    from app.delivery.models import utcnow
    m.extracted = {**(m.extracted or {}), "suggested": {**found, "model": alias, "at": utcnow().isoformat(), "by": actor, "dropped": dropped[:50]}}
    db.flush()
    audit(db, "di.meeting.suggested", tenant_id=m.tenant_id, workspace_id=m.project_id, actor=actor, meeting=m.id, model=alias,
          actions=len(found["actions"]), dropped=len(dropped))
    return m.extracted["suggested"]


def _execute(ctx: governance.Context, payload: dict) -> dict:
    m = ctx.db.get(DiMeeting, payload["meeting_id"])
    if m is None or m.project_id != ctx.project_id:
        raise governance.Stale("The meeting is gone.")
    kind = config.value(ctx.db, ctx.tenant_id, ctx.project_id, "meetings.action_kind")
    name = ctx.db.get(Workspace, ctx.project_id).name
    keys = []
    for a in payload["actions"]:
        i = w.create_item(ctx.db, ctx.tenant_id, ctx.project_id, name, ctx.actor,
                          w.ItemIn(title=str(a.get("title", ""))[:500] or "Action", kind=kind, assignee=str(a.get("assignee") or "")[:120],
                                   due_on=a.get("due_on") or None, description=f"From the meeting {m.title} on {m.held_on.isoformat()}, line {a.get('line')}."))
        i.custom = {**(i.custom or {}), "meeting": m.id, "line": a.get("line")}
        keys.append(i.key)
    return {"created": keys}


governance.register(governance.Action("meeting.actions", "Turn action items of a meeting into work items", "meetings", "delivery_work", Actions, _execute,
                                      risk="low", allow_auto=True))


# ------------------------------------------------------------------ notifications

def notify_decision(db: Session, d) -> None:
    """Tell a Teams channel that a decision waits. Never blocks the request and never fails it."""
    try:
        url = config.value(db, d.tenant_id, d.project_id, "notify.teams_webhook")
    except Exception:  # noqa: BLE001
        return
    if not url or not str(url).startswith("https://") or d.status not in governance.OPEN:
        return
    text = f"Decision #{d.number} waits: {d.title} (risk {d.risk}). Open Delivery → Decisions to decide."

    def send():
        try:
            httpx.post(url, json={"text": text}, timeout=10)
        except httpx.HTTPError as e:
            log.warning("Teams notification failed: %s", e)
    threading.Thread(target=send, daemon=True).start()
