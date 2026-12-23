"""Production defects and production quality (Production and incidents → cause and learn).

The end of the loop: … → root cause → **defect proposal → approval → Jira / ServiceNow → Delivery Intelligence**. No model is used;
every figure is counted from records with the formula shown next to it.

Defect proposals (routes below, action incident.defect)
* POST …/incidents/{id}/defect-proposal {note?, targets?} (Plan and update work items; module production_defects) builds the defect from
  the incident: title "Fix KEY: title", priority from the severity (sev1 critical, sev2 high, sev3 medium, sev4 low), module = the
  service, and a description with the evidence: error, occurrences, users affected, service, version, deployment, artifact, pull
  requests, commits, stories, release, change requests (each with the rule that linked it, from incident.correlation when the incident
  intelligence worked it out, else from item_keys, release_id, the confirmed cause and root cause intelligence's suspects), the confirmed
  root cause, and links. It is filed in the Decision register as incident.defect (risk by severity: sev1 critical, sev2 high, sev3
  medium, sev4 low). Refused (409) when the incident has a bug already or a proposal is open.
* targets: where it goes besides Delivery, of the setting incidents.defect_targets (delivery, jira, servicenow; default delivery only).
  The bug in Delivery is always created: it is how Delivery Intelligence sees the work.
* incident.defect always needs approval by a person with "Approve delivery decisions", not the person who proposed it (the register's rule,
  setting governance.self_approval). Approving checks that the incident has no bug yet and did not change since the proposal (its
  title, severity, service, cause and correlation), else the decision fails as stale.
* On approval the handler creates the bug in Delivery (work.create_item) and links it (incident.bug_id), with custom fields: incident,
  found_in "production", environment, found_in_release(_id), caused_by (the story keys it came from), service. The external targets are
  queued; send_after_decision (called right after the approval) writes them: Jira through jira.create_issue (allow_write; project key
  of the project's ticket settings, else its Jira project keys, else the JQL of its Jira source; issue type of the ticket settings, else
  "Bug"), ServiceNow through servicenow.create (table of incidents.servicenow_table, problem by default). The key / number and link are
  kept in incident.external.jira / .servicenow (under "defect"), on the bug (custom and a source link) and in external.defect.targets.
* A failed write leaves the Delivery bug and records the error; POST …/incidents/{id}/defect/retry {target?} sends the failed (or still
  queued) target(s) again under the same approval. Without credentials the tools are labelled mocks: the write is recorded as a
  demonstration (mock=true), never as real. Every step is audited (di.incident.defect_*).

Insight production_defects (group cause): incidents without a defect by severity, proposals waiting, defects created and where, fixed vs
open, time from incident to defect (bug created − incident started) and to fix (bug done − incident started), in days.

Insight production_quality (group learn), in a window of `days` (90):
* releases by production issues: issues = incidents of the release + production defects of the release that no counted incident points to;
  per 10 stories shipped = issues ÷ done stories of the release × 10. Release of an incident: correlation release, else its release_id,
  else the release of the correlated deployment, else of a production deployment of its version.
* recurring incidents per service: incidents per service (two or more), the days between one and the next (median, mean), the share with
  the same root cause (incidents whose confirmed cause another incident of the service shares ÷ incidents of the service), trend = second
  half of the window against the first; confirmed causes as root cause intelligence lists them.
* effort on production defects = hours logged on production defects ÷ all hours logged in the window; by service and by sprint. A
  production defect is a bug an incident points to (bug_id or item_keys), or whose custom found_in / environment is a production environment.
* defect leakage per feature = production defects ÷ (pre-production + production defects) of the feature (the top parent of the bug, else of
  the story it was caused by), bugs created in the window.
* MTTR = resolved − started of the incidents resolved that started in the window: median and mean, overall and per severity. Across
  projects: GET /api/organisation/delivery/production-quality, only projects the person may open (as the portfolio).
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import timedelta
from typing import Any, Literal

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db, get_tenant_id
from app.container import Container
from app.delivery import config, governance, modules, work
from app.delivery import insights as I
from app.delivery.agents.base import Evidence, Proposal
from app.delivery.api import organisation, project
from app.delivery.api_more import _gate, _see
from app.delivery.intel import operations_common as oc
from app.delivery.intel.operations_api import BUG_PRIORITY
from app.delivery.models import DiDecision, DiDeployment, DiIncident, DiPeriod, DiSource, DiSourceLink, DiWorkItem, DiWorklog, utcnow
from app.models import Workspace
from app.pipeline.engine import audit
from app.roles import can
from app.tools import prod_defects as _snow_tool  # noqa: F401  (registers servicenow.create before the tool registry is built)

MODULE = "production_defects"
ACTION = "incident.defect"
TARGETS = ("delivery", "jira", "servicenow")
EXTERNAL = ("jira", "servicenow")
RISK = {"sev1": "critical", "sev2": "high", "sev3": "medium", "sev4": "low"}
SEV_ORDER = {s: n for n, s in enumerate(oc.SEVERITIES)}
IMPACT = {"sev1": "1", "sev2": "2", "sev3": "3", "sev4": "3"}
URGENCY = {"sev1": "1", "sev2": "1", "sev3": "2", "sev4": "3"}
BUG_KINDS = ("bug", "defect")
C = I.Col
_L = ("platform", "tenant", "business_unit", "project")
GROUP = "Production defects"

config.register(config.Key("incidents.defect_targets", "Where an approved production defect is written", "list", ["delivery"], _L, GROUP,
                           choices=TARGETS,
                           help="Of delivery, jira and servicenow. The bug in Delivery is always created; jira and servicenow are offered when they "
                                "are listed here. Nothing is written anywhere before a person approves the defect in Decisions."))
config.register(config.Key("incidents.servicenow_table", "ServiceNow table of production defects", "enum", "problem", _L, GROUP,
                           choices=("problem", "incident"), help="problem: a ServiceNow problem record (default); incident: an incident record."))


# ============================================================================ the incident's evidence

def _val(x: Any) -> str:
    """The value of a correlated thing: a string, or a dict with key/value/ref/name/id/version/sha/number."""
    if isinstance(x, dict):
        for k in ("key", "value", "ref", "number", "name", "version", "sha", "id", "title"):
            if x.get(k) not in (None, "", [], {}):
                return str(x[k])
        return ""
    return "" if x is None else str(x)


def _rule(x: Any) -> str:
    if not isinstance(x, dict):
        return ""
    bits = [str(x["rule"]) if x.get("rule") else "", f"confidence {x['confidence']}" if x.get("confidence") not in (None, "") else ""]
    return ", ".join(b for b in bits if b)


def _many(x: Any) -> list:
    if x in (None, "", {}):
        return []
    return list(x) if isinstance(x, (list, tuple)) else [x]


def _corr(inc: DiIncident) -> dict:
    return inc.correlation if isinstance(inc.correlation, dict) else {}


def _first(c: dict, *names: str) -> Any:
    for n in names:
        if c.get(n) not in (None, "", [], {}):
            return c[n]
    return None


def stories_of(inc: DiIncident, items_by_key: dict[str, DiWorkItem] | None = None) -> list[str]:
    """Story keys the incident came from: the correlation's stories, else its item_keys that are not bugs, else the work item of its
    confirmed cause."""
    keys = [_val(x).upper() for x in _many(_first(_corr(inc), "stories", "story_keys", "items"))]
    if not keys:
        keys = [str(k).upper() for k in inc.item_keys or []]
        if items_by_key is not None:
            keys = [k for k in keys if k not in items_by_key or items_by_key[k].kind not in BUG_KINDS]
    cause = inc.cause or {}
    if not keys and cause.get("kind") == "work_item":
        m = I.KEY.search(str(cause.get("title") or "").upper())
        if m:
            keys = [m.group(1)]
    return list(dict.fromkeys(k for k in keys if k))[:50]


def _releases(db: Session, project_id: str) -> dict[str, str]:
    return dict(db.execute(select(DiPeriod.id, DiPeriod.name).where(DiPeriod.project_id == project_id, DiPeriod.kind == "release")).all())


class _Rel:
    """Which release an incident belongs to, by the first rule that answers (see the module)."""

    def __init__(self, db: Session, project_id: str, prod: set[str]):
        self.names = _releases(db, project_id)
        deps = list(db.scalars(select(DiDeployment).where(DiDeployment.project_id == project_id).order_by(DiDeployment.deployed_at)))
        self.by_id = {d.id: d for d in deps}
        self.by_version: dict[str, str] = {}
        for d in deps:
            if d.version and d.release_id and d.environment.lower() in prod and d.status == "succeeded":
                self.by_version.setdefault(d.version, d.release_id)
        for d in deps:                      # any environment, when production has none
            if d.version and d.release_id:
                self.by_version.setdefault(d.version, d.release_id)

    def of(self, inc: DiIncident) -> tuple[str | None, str]:
        c = _corr(inc)
        rel = c.get("release")
        rid = c.get("release_id") or (rel.get("id") if isinstance(rel, dict) else None)
        if isinstance(rid, dict):
            rid = rid.get("value") or rid.get("id")
        if rid in self.names:
            return rid, "correlation"
        if isinstance(rel, (str, dict)) or c.get("release_name"):
            name = c.get("release_name") or (rel.get("name") if isinstance(rel, dict) else rel)
            hit = next((i for i, n in self.names.items() if name and n == name), None)
            if hit:
                return hit, "correlation"
        if inc.release_id in self.names:
            return inc.release_id, "release of the incident"
        dep = c.get("deployment")
        did = (dep.get("id") if isinstance(dep, dict) else dep) if dep else None
        if did and (d := self.by_id.get(str(did))) and d.release_id in self.names:
            return d.release_id, "release of the correlated deployment"
        version = _val(c.get("version")) or inc.version
        if version and self.by_version.get(version) in self.names:
            return self.by_version[version], f"release of a deployment of version {version}"
        return None, ""


def _suspects(ctx: I.Ctx, inc: DiIncident) -> list[dict]:
    """Root cause intelligence's top candidates of this incident (not confirmed), for the description."""
    try:
        from app.delivery.intel.operations import CauseParams, root_cause
        r = root_cause(ctx, CauseParams(incident_key=inc.key, days=365))
    except Exception:       # noqa: BLE001  evidence is optional; the proposal does not depend on it
        return []
    sec = next((s for s in r.sections if s.key == "candidates"), None)
    return [x for x in (sec.rows if sec else []) if x.get("incident") == inc.key][:3]


def incident_fingerprint(inc: DiIncident) -> str:
    return governance.fingerprint({"title": inc.title, "severity": inc.severity, "service": inc.service, "cause": inc.cause or {},
                                   "correlation": inc.correlation or {}, "bug": inc.bug_id})[:64]


def build_defect(db: Session, tenant_id: str, project_id: str, actor: str, inc: DiIncident, note: str = "") -> dict:
    """The defect as it would be proposed: title, priority, module, description with the evidence, the stories it came from and the
    release it was found in. Reads only."""
    c = _corr(inc)
    prod = _prod_names(db, tenant_id, project_id)
    rel_id, rel_how = _Rel(db, project_id, prod).of(inc)
    rel_name = _releases(db, project_id).get(rel_id) if rel_id else ""
    items = {w.key: w for w in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id,
                                                                   DiWorkItem.key.in_([str(k).upper() for k in inc.item_keys or []] or [""])))}
    stories = stories_of(inc, items)
    service = _val(c.get("service")) or inc.service
    version = _val(c.get("version")) or inc.version
    lines = [f"Production defect raised from incident {inc.key} ({inc.severity}, {inc.environment}, {inc.status}).", "",
             f"- Error: {inc.title}", f"- Occurrences: {inc.occurrences}" + (f"; users affected: {inc.users_affected}" if inc.users_affected is not None else ""),
             f"- Started: {oc.iso(inc.started_at)}" + (f"; resolved: {oc.iso(inc.resolved_at)}" if inc.resolved_at else "")]
    evidence = [{"ref": f"incident:{inc.id}", "text": f"{inc.key} {inc.title} ({inc.severity}, {inc.occurrences} occurrence(s))"}]

    def line(label: str, raw: Any, fallback: str = "") -> None:
        vals = [(_val(x), _rule(x)) for x in _many(raw)]
        vals = [(v, r) for v, r in vals if v]
        if not vals and fallback:
            vals = [(fallback, "")]
        if vals:
            lines.append(f"- {label}: " + "; ".join(v + (f" ({r})" if r else "") for v, r in vals[:20]))

    line("Service", c.get("service"), inc.service)
    line("Version", c.get("version"), inc.version)
    dep = c.get("deployment")
    if isinstance(dep, dict):
        what = " ".join(str(x) for x in (dep.get("version"), ("to " + str(dep["environment"])) if dep.get("environment") else "", dep.get("at") or dep.get("deployed_at")) if x)
        lines.append(f"- Deployment: {what or _val(dep)}" + (f" ({_rule(dep)})" if _rule(dep) else ""))
        if dep.get("id"):
            evidence.append({"ref": f"deployment:{dep['id']}", "text": f"Deployment {what}"[:200]})
    elif (inc.cause or {}).get("kind") == "deployment":
        lines.append(f"- Deployment: {(inc.cause or {}).get('title')} (confirmed cause)")
    line("Artifact", c.get("artifact"))
    line("Pull requests", _first(c, "prs", "pull_requests"))
    line("Commits", c.get("commits"))
    line("Stories", _first(c, "stories", "story_keys"), ", ".join(stories))
    if rel_name:
        lines.append(f"- Release: {rel_name} ({rel_how})")
    line("Change requests", _first(c, "change_requests", "changes"))
    cause = inc.cause or {}
    if cause.get("title"):
        lines += ["", f"Root cause (confirmed by {cause.get('by') or 'a person'}): {cause['title']}" + (f". {cause['note']}" if cause.get("note") else "")]
    else:
        sus = _suspects(I.Ctx(db, None, tenant_id, project_id, actor), inc)
        if sus:
            lines += ["", "Root cause not confirmed yet. Suspects of root cause intelligence:"]
            lines += [f"- {x['what']} (score {x['score']}: {x['why']})" for x in sus]
    links = [inc.url] if inc.url else []
    for k, v in (inc.external or {}).items():
        if k != "defect" and isinstance(v, dict) and (v.get("url") or v.get("link")):
            links.append(f"{k}: {v.get('url') or v.get('link')}")
    if links:
        lines += ["", "Links:"] + [f"- {u}" for u in links[:10]]
    if note.strip():
        lines += ["", note.strip()]
    for s in stories[:10]:
        evidence.append({"ref": f"work_item_key:{s}", "text": f"Story {s}"})
    return {"title": f"Fix {inc.key}: {inc.title}"[:500], "priority": BUG_PRIORITY.get(inc.severity, "medium"), "module": (service or "")[:120],
            "description": "\n".join(lines)[:20_000], "caused_by": stories, "found_in_release_id": rel_id, "found_in_release": (rel_name or "")[:120],
            "version": version, "evidence": evidence}


# ============================================================================ the action incident.defect

class DefectPayload(BaseModel):
    incident_id: str = Field(max_length=36)
    incident_key: str = Field(max_length=60)
    targets: list[Literal["jira", "servicenow"]] = Field(default_factory=list, max_length=2)
    title: str = Field(min_length=3, max_length=500)
    description: str = Field(default="", max_length=20_000)
    priority: str = Field(default="medium", pattern="^(critical|high|medium|low)$")
    module: str = Field(default="", max_length=120)
    caused_by: list[str] = Field(default_factory=list, max_length=50)
    found_in_release_id: str | None = Field(default=None, max_length=36)
    found_in_release: str = Field(default="", max_length=120)
    incident_fingerprint: str = Field(default="", max_length=64)


def _incident(db: Session, project_id: str, inc_id: str) -> DiIncident:
    """An incident by id or by key (INC-A-3, PD-101), as the incident routes take it."""
    i = db.get(DiIncident, inc_id)
    if i is None or i.project_id != project_id:
        i = db.scalar(select(DiIncident).where(DiIncident.project_id == project_id, DiIncident.key == inc_id.strip()))
    if i is None:
        raise HTTPException(404, "Incident not found.")
    return i


def _execute(ctx: governance.Context, payload: dict) -> dict:
    """incident.defect, run by the register when a person approves: the bug in Delivery, linked to the incident; Jira and ServiceNow are
    queued and written right after (send_after_decision). Stale when the incident is gone, has a bug, or changed since the proposal."""
    db = ctx.db
    inc = db.get(DiIncident, payload["incident_id"])
    if inc is None or inc.project_id != ctx.project_id:
        raise governance.Stale("The incident is gone.")
    if inc.bug_id:
        raise governance.Stale(f"{inc.key} has a bug already.")
    if payload.get("incident_fingerprint") and incident_fingerprint(inc) != payload["incident_fingerprint"]:
        raise governance.Stale(f"{inc.key} changed after the proposal (title, severity, service, cause or correlation). Propose the defect again.")
    ws = db.get(Workspace, ctx.project_id)
    rel_id = payload.get("found_in_release_id")
    custom = {"incident": inc.key, "incident_id": inc.id, "found_in": "production", "environment": inc.environment, "service": inc.service,
              "found_in_release": payload.get("found_in_release") or "", "found_in_release_id": rel_id, "caused_by": payload.get("caused_by") or [],
              "defect_decision": ctx.decision_id}
    bug = work.create_item(db, ctx.tenant_id, ctx.project_id, ws.name if ws else "", ctx.actor, work.ItemIn(
        title=payload["title"], kind="bug", priority=payload.get("priority") or "medium", module=payload.get("module") or "",
        description=payload.get("description") or "", custom=custom))
    inc.bug_id = bug.id
    ext = dict(inc.external or {})
    ext["defect"] = {"state": "created", "decision_id": ctx.decision_id, "bug_id": bug.id, "bug_key": bug.key, "approved_by": ctx.actor,
                     "at": utcnow().isoformat(timespec="seconds"), "targets": {t: {"state": "queued", "attempts": 0} for t in payload.get("targets") or []}}
    inc.external = ext
    db.flush()
    audit(db, "di.incident.defect_created", tenant_id=ctx.tenant_id, workspace_id=ctx.project_id, actor=ctx.actor, incident=inc.key, bug=bug.key,
          decision=ctx.decision_id, queued=list(payload.get("targets") or []))
    return {"incident": inc.key, "bug_id": bug.id, "bug_key": bug.key, "queued": list(payload.get("targets") or []),
            "note": "The bug is in Delivery. Jira and ServiceNow, when chosen, are written right after this approval."}


governance.register(governance.Action(ACTION, "Raise a production defect from an incident", MODULE, "delivery_approve", DefectPayload, _execute,
                                      risk="high", always_approval=True))


def _decisions(db: Session, project_id: str) -> dict[str, list[DiDecision]]:
    """The decisions incident.defect of the project, by incident id, newest first."""
    out: dict[str, list[DiDecision]] = defaultdict(list)
    for d in db.scalars(select(DiDecision).where(DiDecision.project_id == project_id, DiDecision.action == ACTION).order_by(DiDecision.number.desc())):
        out[str((d.payload or {}).get("incident_id"))].append(d)
    return out


def allowed_targets(db: Session, tenant_id: str, project_id: str) -> list[str]:
    got = [t for t in (config.value(db, tenant_id, project_id, "incidents.defect_targets") or []) if t in TARGETS]
    return ["delivery"] + [t for t in EXTERNAL if t in got]


class DefectIn(BaseModel):
    note: str = Field(default="", max_length=4000)
    targets: list[str] | None = Field(default=None, max_length=3)


def propose_defect(db: Session, tenant_id: str, project_id: str, actor: str, inc: DiIncident, body: DefectIn) -> DiDecision:
    if inc.bug_id:
        key = db.scalar(select(DiWorkItem.key).where(DiWorkItem.id == inc.bug_id))
        raise HTTPException(409, f"{inc.key} has the bug {key or 'linked'} already.")
    open_ = next((d for d in _decisions(db, project_id).get(inc.id, []) if d.status in governance.OPEN), None)
    if open_:
        raise HTTPException(409, f"A defect for {inc.key} is proposed already (decision {open_.number}).")
    allowed = allowed_targets(db, tenant_id, project_id)
    wanted = list(dict.fromkeys(body.targets if body.targets is not None else allowed))
    bad = [t for t in wanted if t not in allowed]
    if bad:
        raise HTTPException(422, f"Not allowed for this project: {', '.join(bad)}. Allowed (setting incidents.defect_targets): {', '.join(allowed)}.")
    external = [t for t in EXTERNAL if t in wanted]
    df = build_defect(db, tenant_id, project_id, actor, inc, body.note)
    payload = {"incident_id": inc.id, "incident_key": inc.key, "targets": external, "title": df["title"], "description": df["description"],
               "priority": df["priority"], "module": df["module"], "caused_by": df["caused_by"], "found_in_release_id": df["found_in_release_id"],
               "found_in_release": df["found_in_release"], "incident_fingerprint": incident_fingerprint(inc)}
    where = " and ".join(["Delivery"] + [{"jira": "Jira", "servicenow": "ServiceNow"}[t] for t in external])
    d = governance.propose(db, tenant_id, project_id, ACTION, payload, actor=actor, title=f"Raise a production defect for {inc.key} in {where}",
                           summary=(f"{inc.title} ({inc.severity}). Approving creates the bug {df['title']!r} in Delivery"
                                    + (f" and writes it to {where.split(' and ', 1)[1]}" if external else "") + ". Nothing is written before that."),
                           evidence=df["evidence"], impact={"targets": ["delivery"] + external, "priority": df["priority"], "service": df["module"],
                                                            "release": df["found_in_release"] or None, "stories": df["caused_by"]},
                           risk=RISK.get(inc.severity, "medium"), period_id=df["found_in_release_id"])
    audit(db, "di.incident.defect_proposed", tenant_id=tenant_id, workspace_id=project_id, actor=actor, incident=inc.key, decision=d.id, targets=external)
    db.flush()
    return d


# ============================================================================ writing to Jira and ServiceNow (after the approval)

def jira_project(db: Session, ws: Workspace) -> tuple[str, dict]:
    """(project key, issue type) for a Jira issue of this project: the ticket settings, else its Jira project keys, else the JQL of a
    Jira source (project = KEY). ValueError when none is known."""
    own = dict(ws.tickets or {})
    key = ((own.get("project") or {}).get("key") or "").strip()
    itype = {"id": str(own["type"]["id"])} if key and (own.get("type") or {}).get("id") and own.get("tool") != "other" else {"name": "Bug"}
    if key and own.get("tool") != "other":
        return key, itype
    try:
        from app.domain import project as dp
        keys = dp.ProjectSettings(**(ws.settings or {})).jira_project_keys
    except Exception:       # noqa: BLE001  settings that do not validate: look further
        keys = []
    if keys:
        return keys[0], {"name": "Bug"}
    for s in db.scalars(select(DiSource).where(DiSource.project_id == ws.id, DiSource.kind == "jira")):
        m = re.search(r"\bproject\s*(?:=|in\s*\()\s*\"?([A-Z][A-Z0-9_]{1,19})\b", str((s.defaults or {}).get("jql") or ""), re.I)
        if m:
            return m.group(1).upper(), {"name": "Bug"}
    raise ValueError("No Jira project is known for this project: choose one under Tickets in the settings, or add a Jira source.")


def _jira_args(db: Session, ws: Workspace, inc: DiIncident, bug: DiWorkItem) -> dict:
    from app.domain.tickets import to_adf
    key, itype = jira_project(db, ws)
    text = f"{bug.description}\n\nDelivery Intelligence: {bug.key}."
    return {"fields": {"project": {"key": key}, "issuetype": itype, "summary": bug.title[:250], "description": to_adf(text),
                       "labels": ["production-defect", re.sub(r"[^A-Za-z0-9_-]", "-", inc.key)[:60]]}}


def _snow_args(db: Session, inc: DiIncident, bug: DiWorkItem) -> dict:
    table = config.value(db, inc.tenant_id, inc.project_id, "incidents.servicenow_table") or "problem"
    title = bug.title if len(bug.title) <= 160 else bug.title[:157] + "..."
    return {"table": table, "fields": {"short_description": title, "description": f"{bug.description}\n\nDelivery Intelligence: {bug.key}."[:20_000],
                                       "impact": IMPACT.get(inc.severity, "3"), "urgency": URGENCY.get(inc.severity, "3"),
                                       "correlation_id": inc.key[:100], "correlation_display": "Delivery Intelligence"}}


async def send(db: Session, c, inc: DiIncident, actor: str, only: str | None = None) -> dict:
    """Writes the queued or failed external targets of the incident's defect (only one when `only` is given). Never raises for one target;
    the result of each is kept in incident.external.defect.targets. The caller commits."""
    st = dict((inc.external or {}).get("defect") or {})
    targets = {k: dict(v) for k, v in (st.get("targets") or {}).items()}
    bug = db.get(DiWorkItem, st.get("bug_id") or inc.bug_id or "")
    ws = db.get(Workspace, inc.project_id)
    ext = dict(inc.external or {})
    written, failed = [], []
    for t in EXTERNAL:
        s = targets.get(t)
        if s is None or (only and t != only) or s.get("state") not in ("queued", "failed"):
            continue
        attempts = int(s.get("attempts") or 0) + 1
        try:
            if bug is None:
                raise ValueError("the bug in Delivery is gone")
            tool, args = ("jira.create_issue", _jira_args(db, ws, inc, bug)) if t == "jira" else ("servicenow.create", _snow_args(db, inc, bug))
            r = await c.tools.call(tool, args, allowed={tool}, allow_write=True)
            if not r.ok:
                unknown = bool((r.data or {}).get("unknown")) if isinstance(r.data, dict) else False
                raise _Refused(r.error or "refused", unknown)
            data = r.data if isinstance(r.data, dict) else {}
            key = str(data.get("key") or data.get("number") or data.get("sys_id") or "")
            s = {"state": "written", "key": key, "url": data.get("url"), "mock": bool(r.mock), "table": data.get("table"),
                 "at": utcnow().isoformat(timespec="seconds"), "attempts": attempts, "by": actor}
            prev = ext.get(t) if isinstance(ext.get(t), dict) else {}
            ext[t] = {**prev, "defect": {"key": key, "url": data.get("url"), "mock": bool(r.mock)},
                      **({} if prev.get("key") or prev.get("number") else {"key": key, "url": data.get("url")})}
            bug.custom = {**(bug.custom or {}), f"{t}_key": key, f"{t}_url": data.get("url"), f"{t}_mock": bool(r.mock)}
            db.add(DiSourceLink(tenant_id=bug.tenant_id, project_id=bug.project_id, entity="work_item", entity_id=bug.id, source_system=t,
                                source_record_id=key[:200], source_file="production defect, written after approval" + (" (demonstration)" if r.mock else ""),
                                original={}, normalised={"key": key, "url": data.get("url"), "mock": bool(r.mock)}))
            written.append({"target": t, "key": key, "mock": bool(r.mock)})
        except Exception as e:  # noqa: BLE001  one failing target must not stop the other, nor undo the bug in Delivery
            unknown = getattr(e, "unknown", False)
            err = str(getattr(e, "detail", e))[:300] + (" It is not known whether it was created: look for it there before retrying." if unknown else "")
            s = {"state": "failed", "error": err, "unknown": unknown, "at": utcnow().isoformat(timespec="seconds"), "attempts": attempts, "by": actor}
            failed.append({"target": t, "error": err})
        targets[t] = s
    st["targets"] = targets
    ext["defect"] = st
    inc.external = ext
    db.flush()
    if written or failed:
        audit(db, "di.incident.defect_written", tenant_id=inc.tenant_id, workspace_id=inc.project_id, actor=actor, incident=inc.key,
              bug=st.get("bug_key"), written=written, failed=failed)
    return {"written": written, "failed": failed}


class _Refused(Exception):
    def __init__(self, msg: str, unknown: bool = False):
        super().__init__(msg)
        self.unknown = unknown


async def send_after_decision(db: Session, c, tenant_id: str, project_id: str, decision_id: str) -> dict | None:
    """Right after incident.defect was approved and carried out: writes its Jira / ServiceNow targets. For the decide route
    (app/delivery/api.py), like writeback.send_queued for sync.write_back."""
    d = db.get(DiDecision, decision_id)
    if d is None or d.action != ACTION or d.status not in ("executed", "auto_executed"):
        return None
    inc = db.get(DiIncident, (d.approved_payload or d.payload or {}).get("incident_id") or "")
    if inc is None or inc.project_id != project_id:
        return None
    return await send(db, c, inc, d.decided_by or "register")


# ============================================================================ state and routes

def _ext_view(t: str, s: dict) -> dict:
    return {"target": t, "state": s.get("state"), "key": s.get("key"), "url": s.get("url"), "mock": bool(s.get("mock")), "error": s.get("error"),
            "unknown": bool(s.get("unknown")), "at": s.get("at"), "attempts": s.get("attempts", 0), "table": s.get("table")}


def defect_state(db: Session, inc: DiIncident, decisions: list[DiDecision] | None = None, allowed: list[str] | None = None,
                 bug: DiWorkItem | None = None) -> dict:
    decs = decisions if decisions is not None else _decisions(db, inc.project_id).get(inc.id, [])
    last = decs[0] if decs else None
    st = (inc.external or {}).get("defect") or {}
    if bug is None and inc.bug_id:
        bug = db.get(DiWorkItem, inc.bug_id)
    targets = {"delivery": {"target": "delivery", "state": "written" if bug else ("queued" if last and last.status in governance.OPEN else None),
                            "key": bug.key if bug else None, "url": None, "mock": False, "error": None}}
    for t, s in (st.get("targets") or {}).items():
        targets[t] = _ext_view(t, s)
    if bug:
        state = "created"
    elif last and last.status in governance.OPEN:
        state = "proposed"
    elif last:
        state = last.status            # rejected, withdrawn, failed (stale)
    else:
        state = "none"
    return {"incident": {"id": inc.id, "key": inc.key, "title": inc.title, "severity": inc.severity, "status": inc.status, "service": inc.service,
                         "started_at": oc.iso(inc.started_at), "resolved_at": oc.iso(inc.resolved_at)},
            "state": state, "via": "proposal" if st.get("decision_id") else "demo" if st.get("demo") else "root cause (raise bug)" if bug else None,
            "decision": {"id": last.id, "number": last.number, "status": last.status, "proposed_by": last.proposed_by, "decided_by": last.decided_by,
                         "targets": (last.approved_payload or last.payload or {}).get("targets", []), "result": last.result} if last else None,
            "bug": {"id": bug.id, "key": bug.key, "status": bug.status, "done_on": bug.done_on.isoformat() if bug.done_on else None} if bug else None,
            "targets": targets, "failed": [t for t, s in targets.items() if s.get("state") == "failed"],
            "can_propose": not bug and not (last and last.status in governance.OPEN), "allowed_targets": allowed}


@project.post("/incidents/{inc_id}/defect-proposal", status_code=201)
def create_defect_proposal(ws_id: str, inc_id: str, body: DefectIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                           actor: str = Depends(get_actor)):
    """Proposes a production defect for an incident in the Decision register (action incident.defect). Body: note (added to the
    description) and targets (of delivery, jira, servicenow, as the setting incidents.defect_targets allows; default all it allows). Nothing
    is created or written before a person approves it. 409 when the incident has a bug or an open proposal. Returns the defect's state."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "propose production defects", MODULE)
    inc = _incident(db, ws.id, inc_id)
    propose_defect(db, ws.tenant_id, ws.id, actor, inc, body)
    db.commit()
    return defect_state(db, inc, allowed=allowed_targets(db, ws.tenant_id, ws.id))


@project.get("/incidents/{inc_id}/defect")
def get_defect(ws_id: str, inc_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """The production defect of an incident: none, proposed (with its decision), rejected, or created (the bug in Delivery and the state of
    the Jira and ServiceNow writes, with keys, links, mock and errors). Also the defect a proposal would carry now (preview). Read only."""
    ws = _see(db, c, ws_id, MODULE)
    inc = _incident(db, ws.id, inc_id)
    out = defect_state(db, inc, allowed=allowed_targets(db, ws.tenant_id, ws.id))
    if out["can_propose"]:
        df = build_defect(db, ws.tenant_id, ws.id, actor, inc)
        out["preview"] = {k: df[k] for k in ("title", "priority", "module", "description", "caused_by", "found_in_release")}
    return out


class RetryIn(BaseModel):
    target: Literal["", "jira", "servicenow"] = ""


@project.post("/incidents/{inc_id}/defect/retry")
async def retry_defect(ws_id: str, inc_id: str, body: RetryIn | None = None, db: Session = Depends(get_db), c: Container = Depends(get_container),
                       actor: str = Depends(get_actor)):
    """Sends a failed (or still queued) Jira or ServiceNow write of an approved defect again, under the same approval. Body: target (jira or
    servicenow; empty: every failed one). The bug in Delivery is not touched. Returns the defect's state with {sent}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "retry writing production defects", MODULE)
    inc = _incident(db, ws.id, inc_id)
    targets = ((inc.external or {}).get("defect") or {}).get("targets") or {}
    if not targets:
        raise HTTPException(409, f"{inc.key} has no approved defect for Jira or ServiceNow.")
    want = (body.target if body else "") or None
    todo = [t for t, s in targets.items() if s.get("state") in ("queued", "failed") and (want is None or t == want)]
    if not todo:
        raise HTTPException(409, f"Nothing to send again{' to ' + want if want else ''}: it is written already or was not chosen.")
    from app import tenancy
    out = await send(db, tenancy.container_of_project(c, ws), inc, actor, only=want)
    audit(db, "di.incident.defect_retry", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, incident=inc.key, target=want or "failed")
    db.commit()
    return {**defect_state(db, inc, allowed=allowed_targets(db, ws.tenant_id, ws.id)), "sent": out}


@project.get("/production-defects")
def list_production_defects(ws_id: str, limit: int = 300, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Incidents with the state of their production defect, newest first (at most 1000), with the targets the project allows
    (setting incidents.defect_targets) and the ServiceNow table. Read only. Returns {allowed_targets, servicenow_table, incidents}."""
    ws = _see(db, c, ws_id, MODULE)
    allowed = allowed_targets(db, ws.tenant_id, ws.id)
    incs = list(db.scalars(select(DiIncident).where(DiIncident.project_id == ws.id).order_by(DiIncident.started_at.desc()).limit(max(1, min(limit, 1000)))))
    decs = _decisions(db, ws.id)
    bugs = {b.id: b for b in db.scalars(select(DiWorkItem).where(DiWorkItem.id.in_([i.bug_id for i in incs if i.bug_id] or [""])))}
    return {"allowed_targets": allowed, "servicenow_table": config.value(db, ws.tenant_id, ws.id, "incidents.servicenow_table"),
            "incidents": [defect_state(db, i, decs.get(i.id, []), allowed, bugs.get(i.bug_id or "")) for i in incs]}


# ============================================================================ shared figures

def _prod_names(db: Session, tenant_id: str, project_id: str) -> set[str]:
    return {n.lower() for n in oc.production_names(oc.environments(db, tenant_id, project_id))} | {"production", "prod"}


def is_prod_incident(inc: DiIncident, prod: set[str]) -> bool:
    env = (inc.environment or "").strip().lower()
    return not env or env in prod or oc.guess_kind(env) == "production"


def production_bugs(bugs: list[DiWorkItem], incidents: list[DiIncident], prod: set[str]) -> dict[str, DiIncident | None]:
    """Bug id → the incident behind it (None when only its found_in / environment says production)."""
    by_key = {b.key.upper(): b.id for b in bugs}
    ids = {b.id for b in bugs}
    out: dict[str, DiIncident | None] = {}
    for x in incidents:
        if x.bug_id in ids:
            out.setdefault(x.bug_id, x)
        for k in x.item_keys or []:
            if str(k).upper() in by_key:
                out.setdefault(by_key[str(k).upper()], x)
    for b in bugs:
        env = str((b.custom or {}).get("found_in") or (b.custom or {}).get("environment") or "").strip().lower()
        if b.id not in out and env and (env in prod or oc.guess_kind(env) == "production"):
            out[b.id] = None
    return out


def _mean(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 1) if xs else None


def mttr(incidents: list[DiIncident]) -> dict:
    hrs = [I.hours_between(i.started_at, i.resolved_at) for i in incidents if i.resolved_at]
    hrs = [h for h in hrs if h is not None]
    return {"resolved": len(hrs), "median_hours": round(I.median(hrs), 1) if hrs else None, "mean_hours": _mean(hrs)}


def project_figures(db: Session, tenant_id: str, project_id: str, days: int) -> dict:
    """MTTR, incidents and defect leakage of one project in the window (for the view across projects)."""
    since = I.now() - timedelta(days=days)
    prod = _prod_names(db, tenant_id, project_id)
    incs = [i for i in db.scalars(select(DiIncident).where(DiIncident.project_id == project_id, DiIncident.started_at >= since)) if is_prod_incident(i, prod)]
    allinc = list(db.scalars(select(DiIncident).where(DiIncident.project_id == project_id)))
    bugs = [b for b in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.kind.in_(BUG_KINDS), DiWorkItem.archived.is_(False),
                                                           DiWorkItem.created_at >= since))]
    pb = production_bugs(bugs, allinc, prod)
    m = mttr(incs)
    return {"incidents": len(incs), "open": sum(1 for i in incs if i.status in oc.OPEN_INCIDENT), "sev1_sev2": sum(1 for i in incs if i.severity in ("sev1", "sev2")),
            **m, "defects": len(bugs), "production_defects": len(pb), "leakage": I.ratio(len(pb), len(bugs))}


# ============================================================================ insight: production defects (cause)

class DefectsParams(BaseModel):
    days: int = Field(default=90, ge=1, le=365)


def production_defects(ctx: I.Ctx, p: DefectsParams) -> I.Report:
    db, pid = ctx.db, ctx.project_id
    since = I.now() - timedelta(days=p.days)
    incs = list(db.scalars(select(DiIncident).where(DiIncident.project_id == pid, DiIncident.started_at >= since).order_by(DiIncident.started_at.desc()).limit(2000)))
    decs = _decisions(db, pid)
    bugs = {b.id: b for b in db.scalars(select(DiWorkItem).where(DiWorkItem.id.in_([i.bug_id for i in incs if i.bug_id] or [""])))}
    allowed = allowed_targets(db, ctx.tenant_id, pid)
    without, waiting, defects, findings, proposals = [], [], [], [], []
    to_defect, to_fix = [], []
    fixed = failed_writes = 0
    where = Counter()
    for inc in incs:
        ds = decs.get(inc.id, [])
        open_ = next((d for d in ds if d.status in governance.OPEN), None)
        bug = bugs.get(inc.bug_id or "")
        if open_ and not bug:
            waiting.append({"incident": inc.key, "title": inc.title, "severity": inc.severity, "decision": open_.number, "proposed_by": open_.proposed_by,
                            "targets": ["delivery"] + list((open_.payload or {}).get("targets") or []), "proposed_at": oc.iso(open_.proposed_at),
                            "incident_id": inc.id, "decision_id": open_.id})
            continue
        if not bug:
            last = ds[0].status if ds else None
            without.append({"incident": inc.key, "title": inc.title, "severity": inc.severity, "status": inc.status, "service": inc.service or None,
                            "started_at": oc.iso(inc.started_at), "last_proposal": last, "incident_id": inc.id})
            continue
        st = defect_state(db, inc, ds, allowed, bug)
        jira, snow = st["targets"].get("jira") or {}, st["targets"].get("servicenow") or {}
        where["delivery"] += 1
        for t, s in (("jira", jira), ("servicenow", snow)):
            if s.get("state") == "written":
                where[t] += 1
            if s.get("state") == "failed":
                failed_writes += 1
                findings.append(I.Note(statement=f"{inc.key}: writing the defect {bug.key} to {'Jira' if t == 'jira' else 'ServiceNow'} failed: {s.get('error')}. "
                                                 "Retry it under Production defects.", severity="problem", ref=f"incident:{inc.id}", ref_text=inc.key))
        td = I.days_between(inc.started_at, bug.created_at)
        tf = I.days_between(oc.aware(inc.started_at).date(), bug.done_on) if bug.done_on and bug.status == "done" else None
        if td is not None:
            to_defect.append(max(0.0, td))
        if tf is not None:
            to_fix.append(max(0.0, tf))
            fixed += 1

        def show(s: dict) -> str | None:
            if not s.get("state"):
                return None
            if s["state"] == "written":
                return f"{s.get('key')}" + (" (demonstration)" if s.get("mock") else "")
            return s["state"]
        defects.append({"incident": inc.key, "severity": inc.severity, "bug": bug.key, "bug_status": bug.status, "fixed": "fixed" if tf is not None else "open",
                        "jira": show(jira), "jira_url": jira.get("url"), "servicenow": show(snow), "servicenow_url": snow.get("url"),
                        "failures": ", ".join(f"{t}: {s.get('error')}" for t, s in (("jira", jira), ("servicenow", snow)) if s.get("state") == "failed") or None,
                        "days_to_defect": round(td, 1) if td is not None else None, "days_to_fix": tf, "via": st["via"], "incident_id": inc.id, "bug_id": bug.id})
    without.sort(key=lambda r: (SEV_ORDER.get(r["severity"], 9), r["started_at"] or ""))
    bad = [r for r in without if r["severity"] in ("sev1", "sev2")]
    for r in bad:
        findings.append(I.Note(statement=f"{r['incident']} ({r['severity']}) has no defect: propose one so that the fix is planned.", severity="warning",
                               ref=f"incident:{r['incident_id']}", ref_text=r["incident"]))
        if len(proposals) < 5:
            proposals.append(Proposal(action="advice", title=f"Propose a production defect for {r['incident']}", risk="low",
                                      summary=f"{r['title']} ({r['severity']}, {r['status']}) has no bug in Delivery. Propose a defect on Production defects; "
                                              "it is created after a second person approves it.",
                                      payload={"incident_id": r["incident_id"], "incident": r["incident"]},
                                      evidence=[Evidence(ref=f"incident:{r['incident_id']}", text=r["incident"])]))
    n_def = len(defects)
    summary = (f"{len(incs)} incident(s) in {p.days} days: {n_def} with a defect ({fixed} fixed), {len(waiting)} proposal(s) waiting, "
               f"{len(without)} without a defect ({len(bad)} sev1/sev2)." if incs else f"No incidents in the last {p.days} days.")
    notes = [f"Incidents that started in the last {p.days} days. A defect is the bug in Delivery linked to the incident (proposed here and approved in "
             "Decisions, or raised when the root cause was confirmed).",
             "Days to defect = bug created − incident started; days to fix = bug done − incident started (only bugs that are done).",
             f"Targets this project allows (setting incidents.defect_targets): {', '.join(allowed)}. Writes to Jira and ServiceNow happen only after the "
             "approval; without credentials they are demonstrations (mock) and are marked so."]
    sev_counts = Counter(r["severity"] for r in without)
    return I.Report(
        summary=summary, records=len(incs), scope={"days": p.days},
        tiles=[I.Tile(key="without", label="Without a defect", value=len(without), tone="bad" if bad else "good" if incs else "",
                      hint=", ".join(f"{s} {sev_counts[s]}" for s in oc.SEVERITIES if sev_counts[s]) or "none",
                      formula="incidents of the window with no linked bug and no open proposal"),
               I.Tile(key="waiting", label="Proposals waiting", value=len(waiting), tone="warn" if waiting else "",
                      formula="incident.defect decisions that are proposed or deferred"),
               I.Tile(key="created", label="Defects created", value=n_def, hint=f"Jira {where['jira']}, ServiceNow {where['servicenow']}",
                      formula="incidents of the window with a linked bug in Delivery"),
               I.Tile(key="failed_writes", label="Failed writes", value=failed_writes, tone="bad" if failed_writes else "",
                      formula="Jira or ServiceNow writes of approved defects that failed (retry them)"),
               I.Tile(key="fixed", label="Fixed", value=fixed, hint=f"{n_def - fixed} open", formula="defects whose bug is done"),
               I.Tile(key="days_to_defect", label="Days to defect (median)", value=I.median(to_defect), format="days",
                      formula="median of bug created − incident started"),
               I.Tile(key="days_to_fix", label="Days to fix (median)", value=I.median(to_fix), format="days",
                      formula="median of bug done − incident started, of fixed defects")],
        sections=[I.Section(key="without", title="Incidents without a defect", description="Most severe first.",
                            columns=[C(key="incident", label="Incident"), C(key="title", label="Title"), C(key="severity", label="Severity", format="status"),
                                     C(key="status", label="Status", format="status"), C(key="service", label="Service"),
                                     C(key="started_at", label="Started", format="datetime"), C(key="last_proposal", label="Last proposal", format="status")],
                            rows=without, empty="Every incident of the window has a defect or a proposal.", ask=r"without|no (defect|bug)|missing"),
                  I.Section(key="waiting", title="Proposals waiting for approval",
                            columns=[C(key="incident", label="Incident"), C(key="title", label="Title"), C(key="severity", label="Severity", format="status"),
                                     C(key="decision", label="Decision", format="num"), C(key="proposed_by", label="Proposed by"),
                                     C(key="targets", label="Goes to", format="list"), C(key="proposed_at", label="Proposed", format="datetime")],
                            rows=waiting, empty="No defect proposal is waiting.", ask=r"waiting|proposal|approv|pending"),
                  I.Section(key="defects", title="Production defects and where they are",
                            columns=[C(key="incident", label="Incident"), C(key="severity", label="Severity", format="status"), C(key="bug", label="Delivery"),
                                     C(key="bug_status", label="Bug status", format="status"), C(key="jira", label="Jira"), C(key="servicenow", label="ServiceNow"),
                                     C(key="failures", label="Failures"), C(key="fixed", label="Fixed", format="status"),
                                     C(key="days_to_defect", label="Days to defect", format="days"), C(key="days_to_fix", label="Days to fix", format="days")],
                            rows=defects, empty="No production defect yet.", ask=r"jira|servicenow|created|where|fixed|open|defects?")],
        findings=findings, notes=notes, proposals=proposals)


# ============================================================================ insight: production quality (learn)

class QualityParams(BaseModel):
    days: int = Field(default=90, ge=7, le=365)


def _feature(b: DiWorkItem, items: dict[str, DiWorkItem], by_key: dict[str, DiWorkItem], story_keys: list[str]) -> DiWorkItem | None:
    """The top parent of the bug, else the top parent (or itself) of the first story it was caused by."""
    def top(x: DiWorkItem) -> DiWorkItem:
        seen = set()
        while x.parent_id and x.parent_id in items and x.parent_id not in seen:
            seen.add(x.id)
            x = items[x.parent_id]
        return x
    if b.parent_id and b.parent_id in items:
        return top(b)
    for k in story_keys:
        s = by_key.get(str(k).upper())
        if s is not None and s.id != b.id:
            return top(s)
    return None


def _sprint_of(day, sprints: list[DiPeriod]) -> str:
    for s in sprints:
        if s.starts_on and s.ends_on and s.starts_on <= day <= s.ends_on:
            return s.name
    return "(no sprint)"


def production_quality(ctx: I.Ctx, p: QualityParams) -> I.Report:
    db, pid = ctx.db, ctx.project_id
    now = I.now()
    since = now - timedelta(days=p.days)
    half = since + timedelta(days=p.days / 2)
    prod = _prod_names(db, ctx.tenant_id, pid)
    allinc = list(db.scalars(select(DiIncident).where(DiIncident.project_id == pid).order_by(DiIncident.started_at)))
    incs = [i for i in allinc if oc.aware(i.started_at) >= since and is_prod_incident(i, prod)]
    items = {w.id: w for w in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == pid, DiWorkItem.archived.is_(False)))}
    by_key = {w.key.upper(): w for w in items.values()}
    allbugs = [w for w in items.values() if w.kind in BUG_KINDS]
    pb_all = production_bugs(allbugs, allinc, prod)
    bugs = [b for b in allbugs if oc.aware(b.created_at) >= since]
    rel = _Rel(db, pid, prod)
    findings: list[I.Note] = []
    notes: list[str] = []

    # ---- 1. releases by production issues
    R: dict[str | None, dict] = defaultdict(lambda: {"incidents": 0, "defects": 0, "issues": 0})
    inc_rel = {i.id: rel.of(i)[0] for i in allinc}
    counted = {i.id for i in incs}
    for i in incs:
        r = R[inc_rel[i.id]]
        r["incidents"] += 1
        r["issues"] += 1
    for b in bugs:
        if b.id not in pb_all:
            continue
        x = pb_all[b.id]
        rid = (b.custom or {}).get("found_in_release_id") or (inc_rel.get(x.id) if x else None)
        if rid not in rel.names:
            rid = None
        R[rid]["defects"] += 1
        if x is None or x.id not in counted:
            R[rid]["issues"] += 1
    done_stories = Counter(w.release_id for w in items.values() if w.kind == "story" and w.status == "done" and w.release_id)
    rel_rows = []
    for rid, r in R.items():
        st = done_stories.get(rid, 0) if rid else None
        rel_rows.append({"release": rel.names.get(rid, "(release not known)") if rid else "(release not known)", "incidents": r["incidents"],
                         "defects": r["defects"], "issues": r["issues"], "stories": st,
                         "per_10_stories": round(r["issues"] / st * 10, 2) if st else None, "release_id": rid})
    rel_rows.sort(key=lambda r: (r["release_id"] is None, -r["issues"], -(r["per_10_stories"] or 0), r["release"]))
    known = [r for r in rel_rows if r["release_id"]]
    top_rel = known[0] if known else None
    if top_rel:
        findings.append(I.Note(statement=f"{top_rel['release']} introduced the most production issues: {top_rel['issues']} ({top_rel['incidents']} incident(s), "
                                         f"{top_rel['defects']} production defect(s))" + (f", {top_rel['per_10_stories']:g} per 10 stories shipped." if top_rel["per_10_stories"] is not None else "."),
                               severity="warning", ref=f"period:{top_rel['release_id']}", ref_text=top_rel["release"]))
    unknown = next((r for r in rel_rows if not r["release_id"]), None)
    if unknown:
        notes.append(f"{unknown['issues']} issue(s) could not be tied to a release: give incidents a release, or let incident intelligence correlate them.")

    # ---- 2. recurring incidents per service
    groups: dict[str, list[DiIncident]] = defaultdict(list)
    for i in incs:
        groups[i.service or "(no service)"].append(i)
    try:
        from app.delivery.intel.operations import CauseParams, root_cause
        rc = root_cause(ctx, CauseParams(days=p.days))
        rc_rows = {r["service"]: r for s in rc.sections if s.key == "recurring" for r in s.rows}
    except Exception:       # noqa: BLE001  the confirmed causes column is optional
        rc_rows = {}
    rec_rows = []
    for s, xs in groups.items():
        if len(xs) < 2:
            continue
        xs = sorted(xs, key=lambda x: oc.aware(x.started_at))
        gaps = [I.days_between(a.started_at, b.started_at) for a, b in zip(xs, xs[1:])]
        sig = Counter(((x.cause or {}).get("kind"), ((x.cause or {}).get("ref") or (x.cause or {}).get("title") or "").lower()) for x in xs if (x.cause or {}).get("kind"))
        same = sum(1 for x in xs if (x.cause or {}).get("kind") and sig[((x.cause or {}).get("kind"), ((x.cause or {}).get("ref") or (x.cause or {}).get("title") or "").lower())] >= 2)
        first = sum(1 for x in xs if oc.aware(x.started_at) < half)
        second = len(xs) - first
        rec_rows.append({"service": s, "incidents": len(xs), "sev1_sev2": sum(1 for x in xs if x.severity in ("sev1", "sev2")),
                         "median_gap_days": I.median(gaps), "mean_gap_days": _mean([g for g in gaps if g is not None]),
                         "same_cause": I.ratio(same, len(xs)), "trend": "rising" if second > first else "falling" if second < first else "steady",
                         "first_half": first, "second_half": second, "causes": (rc_rows.get(s) or {}).get("causes"),
                         "last": oc.iso(xs[-1].started_at)})
    rec_rows.sort(key=lambda r: (-r["incidents"], r["service"]))
    for r in rec_rows[:3]:
        if r["incidents"] >= 3 or r["trend"] == "rising":
            findings.append(I.Note(statement=f"{r['service']} has recurring incidents: {r['incidents']} in {p.days} days, every {r['median_gap_days']:g} days (median), "
                                             f"trend {r['trend']}" + (f"; {pct(r['same_cause'])} with the same root cause." if r["same_cause"] else "."),
                                   severity="warning", ref=f"service:{r['service']}", ref_text=r["service"]))

    # ---- 3. effort on production defects
    logs = list(db.scalars(select(DiWorklog).where(DiWorklog.project_id == pid, DiWorklog.on_date >= since.date())))
    sprints = list(db.scalars(select(DiPeriod).where(DiPeriod.project_id == pid, DiPeriod.kind == "sprint").order_by(DiPeriod.starts_on)))
    all_h = sum(w.hours or 0 for w in logs)
    prod_h = 0.0
    by_service: dict[str, float] = defaultdict(float)
    by_sprint: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for w in logs:
        sp = _sprint_of(w.on_date, sprints)
        by_sprint[sp][1] += w.hours or 0
        if w.item_id in pb_all:
            prod_h += w.hours or 0
            by_sprint[sp][0] += w.hours or 0
            b, x = items.get(w.item_id), pb_all[w.item_id]
            by_service[(b.module if b and b.module else "") or (x.service if x else "") or "(no service)"] += w.hours or 0
    share = I.ratio(prod_h, all_h)
    eff_service = sorted(({"service": s, "hours": round(h, 1), "share": I.ratio(h, prod_h)} for s, h in by_service.items()), key=lambda r: -r["hours"])
    order = {s.name: n for n, s in enumerate(sprints)}
    eff_sprint = sorted(({"sprint": s, "production_hours": round(v[0], 1), "all_hours": round(v[1], 1), "share": I.ratio(v[0], v[1])}
                         for s, v in by_sprint.items()), key=lambda r: order.get(r["sprint"], 10_000))
    if share is not None and share >= 0.2:
        findings.append(I.Note(statement=f"{pct(share)} of the effort logged in {p.days} days went to production defects ({prod_h:g} of {all_h:g} h).",
                               severity="warning"))

    # ---- 4. defect leakage per feature
    F: dict[str, dict] = {}
    for b in bugs:
        x = pb_all.get(b.id) if b.id in pb_all else None
        keys = list((b.custom or {}).get("caused_by") or []) + (stories_of(x, by_key) if x else [])
        f = _feature(b, items, by_key, keys)
        k = f.id if f else ""
        row = F.setdefault(k, {"feature": f"{f.key} {f.title}"[:200] if f else "(no feature)", "kind": f.kind if f else None, "production": 0, "pre_production": 0,
                               "feature_id": f.id if f else None})
        row["production" if b.id in pb_all else "pre_production"] += 1
    leak_rows = []
    for r in F.values():
        tot = r["production"] + r["pre_production"]
        leak_rows.append({**r, "total": tot, "leakage": I.ratio(r["production"], tot)})
    leak_rows.sort(key=lambda r: (r["feature_id"] is None, -(r["leakage"] or 0), -r["production"], r["feature"]))
    top_leak = next((r for r in leak_rows if r["feature_id"] and r["production"]), None)
    if top_leak:
        findings.append(I.Note(statement=f"{top_leak['feature']} has the highest defect leakage: {pct(top_leak['leakage'])} ({top_leak['production']} of "
                                         f"{top_leak['total']} defects found in production).", severity="warning",
                               ref=f"work_item:{top_leak['feature_id']}", ref_text=top_leak["feature"]))
    prod_bugs_window = sum(1 for b in bugs if b.id in pb_all)

    # ---- 5. MTTR
    m = mttr(incs)
    sev_rows = []
    for s in oc.SEVERITIES:
        xs = [i for i in incs if i.severity == s]
        if xs:
            ms = mttr(xs)
            sev_rows.append({"severity": s, "incidents": len(xs), "resolved": ms["resolved"], "open": sum(1 for i in xs if i.status in oc.OPEN_INCIDENT),
                             "median_hours": ms["median_hours"], "mean_hours": ms["mean_hours"]})

    records = len(incs) + len(bugs) + len(logs)
    notes += [f"Window: the last {p.days} days (incidents by start, defects by creation, effort by the day it was logged). Incidents of production "
              "environments only (and those without an environment).",
              "A production defect is a bug that an incident points to (its bug, or a key it names), or whose custom field found_in / environment is a "
              "production environment. Every other bug counts as found before production."]
    if not logs:
        notes.append("No effort is logged in the window, so the share of effort on production defects cannot be worked out.")
    summary = (f"In {p.days} days: {len(incs)} production incident(s), {prod_bugs_window} production defect(s) of {len(bugs)}; "
               f"MTTR {('%g h' % m['median_hours']) if m['median_hours'] is not None else '–'} (median)"
               + (f"; most issues: {top_rel['release']}" if top_rel else "") + f"; effort on production defects {pct(share)}.")
    return I.Report(
        summary=summary, records=records, scope={"days": p.days},
        tiles=[I.Tile(key="top_release", label="Release with most issues", value=top_rel["release"] if top_rel else None, format="text",
                      hint=f"{top_rel['issues']} issue(s)" if top_rel else "", formula="incidents + production defects not linked to a counted incident, per release"),
               I.Tile(key="recurring", label="Services with recurring incidents", value=len(rec_rows), formula="services with two or more production incidents in the window"),
               I.Tile(key="effort_share", label="Effort on production defects", value=share, format="pct", hint=f"{prod_h:g} of {all_h:g} h",
                      tone="bad" if share and share >= 0.2 else "", formula="hours logged on production defects ÷ all hours logged in the window",
                      inputs={"production_hours": round(prod_h, 1), "all_hours": round(all_h, 1)}),
               I.Tile(key="leakage", label="Defect leakage", value=I.ratio(prod_bugs_window, len(bugs)), format="pct",
                      hint=f"{prod_bugs_window} of {len(bugs)} defects", formula="production defects ÷ all defects created in the window"),
               I.Tile(key="mttr_median", label="MTTR (median)", value=m["median_hours"], format="hours", hint=f"{m['resolved']} resolved",
                      formula="median of resolved − started, incidents of the window that are resolved"),
               I.Tile(key="mttr_mean", label="MTTR (mean)", value=m["mean_hours"], format="hours", formula="mean of resolved − started")],
        sections=[I.Section(key="releases", title="Releases by production issues",
                            description="Issues = incidents + production defects not linked to a counted incident. Per 10 stories = issues ÷ done stories of the release × 10.",
                            columns=[C(key="release", label="Release"), C(key="incidents", label="Incidents", format="num"),
                                     C(key="defects", label="Production defects", format="num"), C(key="issues", label="Issues", format="num"),
                                     C(key="stories", label="Stories shipped", format="num"), C(key="per_10_stories", label="Per 10 stories", format="num")],
                            rows=rel_rows, empty="No production incident or defect in the window.",
                            ask=r"releases?\b.*\b(most|introduc|brought|caus)|which release"),
                  I.Section(key="recurring", title="Microservices with recurring incidents",
                            description="Gap = days from one incident of the service to the next. Same cause = share whose confirmed cause another incident shares. "
                                        "Trend = second half of the window against the first.",
                            columns=[C(key="service", label="Service"), C(key="incidents", label="Incidents", format="num"),
                                     C(key="sev1_sev2", label="sev1/sev2", format="num"), C(key="median_gap_days", label="Gap (median)", format="days"),
                                     C(key="mean_gap_days", label="Gap (mean)", format="days"), C(key="same_cause", label="Same cause", format="pct"),
                                     C(key="trend", label="Trend", format="status"), C(key="causes", label="Confirmed causes"),
                                     C(key="last", label="Last", format="datetime")],
                            rows=rec_rows, empty="No service had more than one production incident.", ask=r"recurr|repeat|microservice|services?"),
                  I.Section(key="effort_service", title="Effort on production defects by service",
                            columns=[C(key="service", label="Service"), C(key="hours", label="Hours", format="hours"),
                                     C(key="share", label="Share of production-defect hours", format="pct")],
                            rows=eff_service, empty="No effort is logged on production defects in the window.", ask=r"effort|hours|spent|time"),
                  I.Section(key="effort_sprint", title="Effort on production defects by sprint",
                            description="Share = hours on production defects ÷ all hours logged in the sprint (by the day it was logged).",
                            columns=[C(key="sprint", label="Sprint"), C(key="production_hours", label="On production defects", format="hours"),
                                     C(key="all_hours", label="All", format="hours"), C(key="share", label="Share", format="pct")],
                            rows=eff_sprint, empty="No effort is logged in the window.", ask=r"sprint"),
                  I.Section(key="leakage", title="Defect leakage by feature",
                            description="Leakage = production defects ÷ (found before production + production) of the feature (top parent of the bug, "
                                        "else of the story it was caused by).",
                            columns=[C(key="feature", label="Feature"), C(key="production", label="In production", format="num"),
                                     C(key="pre_production", label="Before production", format="num"), C(key="total", label="All", format="num"),
                                     C(key="leakage", label="Leakage", format="pct")],
                            rows=leak_rows, empty="No defect was created in the window.", ask=r"leak|escap|features?"),
                  I.Section(key="mttr", title="MTTR by severity", description="Resolved − started, in hours, of the incidents of the window that are resolved.",
                            columns=[C(key="severity", label="Severity", format="status"), C(key="incidents", label="Incidents", format="num"),
                                     C(key="resolved", label="Resolved", format="num"), C(key="open", label="Open", format="num"),
                                     C(key="median_hours", label="MTTR (median)", format="hours"), C(key="mean_hours", label="MTTR (mean)", format="hours")],
                            rows=sev_rows, empty="No production incident in the window.", ask=r"mttr|time to (recover|resolve|restore|repair)|severity")],
        findings=findings, notes=notes)


def pct(x: float | None) -> str:
    return I.pct(x)


# ============================================================================ across projects

def across_projects(db: Session, settings, tenant_id: str, user: str, admin: bool, days: int = 90) -> dict:
    """MTTR, incidents and defect leakage per project the person may open (as the portfolio: Delivery on, and the right to work on delivery
    there, or an administrator of the organisation). Projects without Production defects switched on are listed as skipped."""
    days = max(7, min(int(days), 365))
    rows, skipped = [], []
    for ws in db.scalars(select(Workspace).where(Workspace.tenant_id == tenant_id).order_by(Workspace.name)):
        if not modules.state(db, settings, tenant_id, ws.id, "delivery").on:
            continue
        if not admin and "delivery_work" not in can(db, ws.id, user):
            continue
        st = modules.state(db, settings, tenant_id, ws.id, MODULE)
        if not st.on:
            skipped.append({"id": ws.id, "name": ws.name, "reason": st.reason or "Production defects is switched off."})
            continue
        rows.append({"id": ws.id, "name": ws.name, **project_figures(db, tenant_id, ws.id, days)})
    rows.sort(key=lambda r: (r["median_hours"] is None, -(r["median_hours"] or 0), r["name"]))
    return {"days": days, "projects": rows, "skipped": skipped, "as_of": I.now().isoformat(timespec="seconds"),
            "formulas": {"mttr": "median (and mean) of resolved − started, production incidents that started in the window and are resolved",
                         "leakage": "production defects ÷ all defects created in the window"}}


@organisation.get("/production-quality")
def org_production_quality(request: Request, days: int = 90, db: Session = Depends(get_db), tid: str = Depends(get_tenant_id),
                           c: Container = Depends(get_container)):
    """MTTR (median and mean), incidents and defect leakage per project in the last `days` (7–365, default 90), only of projects the person
    may open (as the portfolio). Returns {days, projects, skipped, formulas}."""
    return across_projects(db, c.settings, tid, request.state.user, bool(request.state.tenant_admin), days)


def _answer_across(a) -> Any:
    from app.assistant.capabilities import Result
    m = re.search(r"\b(\d{1,3}) days\b", a.words)
    out = across_projects(a.db, a.settings, a.tenant_id, a.user, a.admin, int(m.group(1)) if m else 90)
    rows = [{"project": r["name"], "incidents": r["incidents"], "MTTR median (h)": r["median_hours"] if r["median_hours"] is not None else "–",
             "MTTR mean (h)": r["mean_hours"] if r["mean_hours"] is not None else "–", "resolved": r["resolved"],
             "defect leakage": pct(r["leakage"])} for r in out["projects"]]
    text = (f"MTTR of {len(rows)} project(s) you may open, last {out['days']} days." if rows else "None of the projects you may open has Production defects switched on.")
    if out["skipped"]:
        text += f" Not counted ({len(out['skipped'])}): Production defects is off there."
    return Result(text, rows=rows, columns=["project", "incidents", "MTTR median (h)", "MTTR mean (h)", "resolved", "defect leakage"], as_of=out["as_of"],
                  definition=f"MTTR: {out['formulas']['mttr']}. Leakage: {out['formulas']['leakage']}.",
                  sources=[{"title": "Production quality across projects", "link": "#organisation/delivery", "kind": "page"}],
                  outcome="answered" if rows else "unavailable")


def _capability_across() -> None:
    from app.assistant.capabilities import CAPABILITIES, Capability, register as register_cap
    if "delivery.production_quality_projects" in CAPABILITIES:
        return
    register_cap(Capability(
        "delivery.production_quality_projects", "Production quality across projects", "delivery", None, None, "internal", "read",
        (r"\b(mttr|mean time to (recover|resolve|restore|repair))\b.*\b(for|of|per|by|across|in) (each|every|all|our|the) (of (the|our) )?projects?\b",
         r"\b(mttr|mean time to (recover|resolve|restore|repair)) (per|by|across) projects?\b",
         r"\bproduction quality (across|of|for|per|by) (all |each |every |our |the )*projects\b",
         r"\b(production incidents|defect leakage) (per|by|across|for each|of each|in each) projects?\b"),
        _answer_across, needs_project=False, weight=1.6, suggestions=("What is the MTTR for each project?",),
        description="MTTR, incidents and defect leakage of every project you may open", examples=("What is the MTTR for each project?",
                                                                                                    "Compare MTTR across projects", "Defect leakage per project")))


_capability_across()


# ============================================================================ registration

I.register(I.Insight(
    key="production_defects", title="Production defects", module=MODULE, group="cause", order=45,
    description="Defect proposals from production incidents, approved before they reach Delivery, Jira or ServiceNow",
    Params=DefectsParams, compute=production_defects, tab="operations",
    how=["Takes the incidents of the window and their links: the bug in Delivery, the open proposal (action incident.defect) and the writes to Jira "
         "and ServiceNow with their keys, links and errors.",
         "Lists incidents without a defect, most severe first; proposals that wait for approval; and every defect with where it is.",
         "Counts fixed against open defects, days from the incident to the defect and to the fix (medians).",
         "Advises proposing a defect for each sev1 or sev2 incident without one."],
    runs=["By hand on Production and incidents → Root cause and defects", "From the assistant", "As an agent in an incident workflow",
          "Through the MCP tool delivery_production_defects"],
    proposes="Advice: propose a production defect for a sev1/sev2 incident without one. The defect itself is proposed by a person (incident.defect).",
    phrases=(r"\bproduction defects?\b(?!.*\b(effort|hours|time|spent|leak\w*)\b)", r"\bdefect proposals?\b", r"\bincidents? (without|with no|(have|has) no) (a )?(defect|bug)s?\b",
             r"\b(raise|create|propose|file) (a )?(production )?(defect|bug) (for|from) (the |this |an )?(incident|inc-?\d+)\b",
             r"\bdefects? (in|to|written to) (jira|servicenow)\b"),
    examples=("Which incidents have no defect yet?", "Show the production defects and where they are", "Which defect proposals are waiting?",
              "Raise a defect for the incident"),
    suggestions=("Which incidents have no defect?", "Show production defects"), weight=1.4))

I.register(I.Insight(
    key="production_quality", title="Production quality", module=MODULE, group="learn", order=60,
    description="Which release brought most production issues, recurring incidents per service, effort on production defects, defect leakage per feature, MTTR",
    Params=QualityParams, compute=production_quality, tab="operations",
    how=["Releases: counts production incidents and production defects per release (from the correlation, the incident's release, the correlated "
         "deployment, or a deployment of its version), and per 10 stories shipped.",
         "Microservices: incidents per service, days between them, share with the same confirmed root cause, and the trend.",
         "Effort: hours logged on production defects ÷ all hours logged, by service and by sprint.",
         "Leakage: production defects ÷ all defects per feature (top parent of the bug, or of the story it was caused by).",
         "MTTR: median and mean of resolved − started, by severity. Across projects: GET /api/organisation/delivery/production-quality."],
    runs=["By hand on Production and incidents → Production quality", "From the assistant", "As an agent on a schedule (for example monthly)",
          "Through the MCP tool delivery_production_quality"],
    proposes="Nothing: the figures and findings are for retrospectives and planning.",
    phrases=(r"\bwhich releases? (introduced|brought|caused|created|had|has|produced) (the )?most (production )?(issues|incidents|defects|bugs|problems)\b",
             r"\breleases? (with|by) (the )?most (production )?(issues|incidents|defects)\b",
             r"\b(micro)?services? (have|has|with|had) (the most )?recurring (incidents?|issues|outages?|problems)\b",
             r"\brecurring incidents? (per|by|of) microservices?\b",
             r"\b(development |dev |engineering )?effort (is |was )?(spent |logged |going |goes )?(on|to|into) production (defects?|bugs?|issues|incidents)\b",
             r"\b(hours|time) (is |was )?(spent |logged )?on production (defects?|bugs?)\b",
             r"\bdefect leakage\b", r"\bleakage\b.*\bfeatures?\b", r"\bfeatures?\b.*\b(leakage|leak|escaped? (to|into) production)\b",
             r"\bproduction quality\b(?!.*\bprojects\b)", r"\bmttr (by|per) severity\b"),
    examples=("Which release introduced the most production issues?", "Which microservices have recurring incidents?",
              "How much development effort is spent on production defects?", "Which features have the highest defect leakage?",
              "What is the MTTR by severity?"),
    suggestions=("Which release introduced the most production issues?", "Which features have the highest defect leakage?"), weight=1.5))


# ============================================================================ demonstration data

def demo(db: Session, tenant_id: str, project_id: str, actor: str = "demo") -> dict:
    """Production defects for the demonstration incidents: INC-3 (sev1) in Delivery only and fixed, INC-5 (sev2) in Delivery and "in Jira"
    through the Jira mock (marked as a demonstration), with effort logged on both. Incidents that have a bug already are left alone, so it adds
    nothing twice. Flushes; the caller commits."""
    from app.tools.mock import FIXTURES
    ws = db.get(Workspace, project_id)
    incs = {i.key: i for i in db.scalars(select(DiIncident).where(DiIncident.project_id == project_id, DiIncident.key.in_(("INC-3", "INC-5"))))}
    added, logs = [], 0
    for key, to_jira, hours in (("INC-3", False, (6.0, 3.5)), ("INC-5", True, (4.0,))):
        inc = incs.get(key)
        if inc is None or inc.bug_id:
            continue
        df = build_defect(db, tenant_id, project_id, actor, inc)
        bug = work.create_item(db, tenant_id, project_id, ws.name if ws else "", actor, work.ItemIn(
            title=df["title"], kind="bug", priority=df["priority"], module=df["module"], description=df["description"] + "\n\n(Demonstration data.)",
            custom={"incident": inc.key, "incident_id": inc.id, "found_in": "production", "environment": inc.environment, "service": inc.service,
                    "found_in_release": df["found_in_release"], "found_in_release_id": df["found_in_release_id"], "caused_by": df["caused_by"], "demo": True}))
        inc.bug_id = bug.id
        st: dict[str, Any] = {"state": "created", "decision_id": None, "demo": True, "bug_id": bug.id, "bug_key": bug.key, "approved_by": actor,
                              "at": utcnow().isoformat(timespec="seconds"), "targets": {}}
        ext = dict(inc.external or {})
        if to_jira:
            got = FIXTURES["jira.create_issue"]({"fields": {"project": {"key": "MOCK"}, "issuetype": {"name": "Bug"}, "summary": bug.title[:250]}})
            st["targets"]["jira"] = {"state": "written", "key": got["key"], "url": None, "mock": True, "at": st["at"], "attempts": 1, "by": actor}
            prev = ext.get("jira") if isinstance(ext.get("jira"), dict) else {}
            ext["jira"] = {**prev, "defect": {"key": got["key"], "url": None, "mock": True}}
            bug.custom = {**(bug.custom or {}), "jira_key": got["key"], "jira_mock": True}
        ext["defect"] = st
        inc.external = ext
        day = oc.aware(inc.started_at).date()
        for n, h in enumerate(hours):
            db.add(DiWorklog(tenant_id=tenant_id, project_id=project_id, item_id=bug.id, person=actor, category="development", hours=h,
                             on_date=min(day + timedelta(days=n), I.now().date()), note="Fixing the production defect (demonstration).", created_by=actor))
            logs += 1
        if inc.status in ("resolved", "closed") and key == "INC-3":
            bug.status, bug.done_on = "done", min(day + timedelta(days=2), I.now().date())
        added.append(bug.key)
    db.flush()
    return {"added": bool(added), "defects": added, "worklogs": logs}

