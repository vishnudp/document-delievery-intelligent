"""Security intelligence: vulnerabilities, vulnerable dependencies and the security gate.

Where findings come from (di_security_findings):
* the connector "dependabot" (Import → Connectors): the Dependabot alerts of a GitHub repository;
* scanner reports uploaded here (POST …/security/upload), recognised by their shape: Trivy JSON, OWASP Dependency-Check JSON, npm audit
  JSON (version 2) and SARIF 2.1 (CodeQL, Semgrep and most code scanners). A new report of the same tool for the same component marks
  the findings it no longer has as fixed;
* people (POST …/security/findings).

A person decides what is not fixed: accepting a risk or calling a finding a false positive needs the permission release_approve and a
note; other changes need qa_work.

How it is worked out (compute):
* Overdue: open, and found more than security.sla_days[severity] days ago (default critical 7, high 30, medium 90, low 180).
* Mean time to fix, by severity: average of fixed_on − found_on of the fixed findings.
* The security gate (security.gate): for each name open_<severity> or overdue_<severity>, the count must not be above the number given.
  The default: no open critical finding and no overdue high one.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.delivery import config, connectors, insights
from app.delivery.api import project
from app.delivery.api_more import _gate, _see
from app.delivery.insights import Col, Ctx, Note, Report, Section, Tile
from app.delivery.intel.pipeline_base import SEV_ORDER, SEVERITIES, parse_time, read_json
from app.delivery.intel.pipeline_base import severity as level
from app.delivery.models import DiPeriod, DiQualityMeasure, DiSecurityFinding, DiWorkItem
from app.pipeline.engine import audit
from app.roles import can

MODULE = "security"
STATUSES = ("open", "fixed", "accepted", "false_positive")
CATEGORIES = ("dependency", "code", "container", "secret", "configuration")


def _today() -> date:
    return date.today()


# ------------------------------------------------------------------ reading scanner reports

def _purl(p: str) -> tuple[str, str]:
    """pkg:maven/org.apache.logging.log4j/log4j-core@2.14.1 → (org.apache.logging.log4j:log4j-core, 2.14.1)."""
    body = p.split(":", 1)[1] if p.startswith("pkg:") else p
    body = body.split("?", 1)[0].split("#", 1)[0]
    name, _, ver = body.partition("@")
    parts = name.split("/")
    eco = parts[0] if len(parts) > 1 else ""
    rest = parts[1:] if len(parts) > 1 else parts
    return (":".join(rest) if eco == "maven" else "/".join(rest)), ver


def _f(identifier, title, sev, category, package="", version="", fixed_in="", url="") -> dict:
    return {"identifier": str(identifier or "")[:200], "title": str(title or identifier or "")[:500], "severity": level(sev),
            "category": category, "package": str(package or "")[:200], "version": str(version or "")[:80], "fixed_in": str(fixed_in or "")[:80],
            "url": str(url or "")[:500]}


def read_trivy(d: dict) -> tuple[str, str, list[dict]]:
    out = []
    for r in d.get("Results") or []:
        container = (r.get("Class") or "") == "os-pkgs"
        for v in r.get("Vulnerabilities") or []:
            out.append(_f(v.get("VulnerabilityID"), v.get("Title") or v.get("Description", "")[:200], v.get("Severity"),
                          "container" if container else "dependency", v.get("PkgName"), v.get("InstalledVersion"), v.get("FixedVersion"), v.get("PrimaryURL")))
        for m in r.get("Misconfigurations") or []:
            out.append(_f(m.get("ID") or m.get("AVDID"), m.get("Title") or m.get("Message"), m.get("Severity"), "configuration", r.get("Target")))
        for s in r.get("Secrets") or []:
            out.append(_f(s.get("RuleID"), s.get("Title"), s.get("Severity"), "secret", r.get("Target")))
    return "trivy", str(d.get("ArtifactName") or ""), out


def read_dependency_check(d: dict) -> tuple[str, str, list[dict]]:
    out = []
    for dep in d.get("dependencies") or []:
        pkg, ver = "", ""
        for p in dep.get("packages") or []:
            if p.get("id"):
                pkg, ver = _purl(p["id"])
                break
        pkg = pkg or dep.get("fileName") or ""
        for v in dep.get("vulnerabilities") or []:
            sev = v.get("severity") or (v.get("cvssv3") or {}).get("baseSeverity") or (v.get("cvssv2") or {}).get("severity")
            out.append(_f(v.get("name"), (v.get("description") or v.get("name") or "")[:300], sev, "dependency", pkg, ver))
    return "dependency-check", str((d.get("projectInfo") or {}).get("name") or ""), out


def read_npm_audit(d: dict) -> tuple[str, str, list[dict]]:
    out = []
    for name, v in (d.get("vulnerabilities") or {}).items():
        fix = v.get("fixAvailable")
        fixed_in = ""
        if isinstance(fix, dict) and fix.get("version"):
            fixed_in = fix["version"] if fix.get("name") == name else f"{fix.get('name')}@{fix['version']}"
        for via in v.get("via") or []:
            if not isinstance(via, dict):
                continue           # a package that is only vulnerable through another one: that one is counted on its own
            url = via.get("url") or ""
            ident = url.rstrip("/").rsplit("/", 1)[-1] if "GHSA-" in url else str(via.get("source") or via.get("title") or "")
            out.append(_f(ident, via.get("title"), via.get("severity") or v.get("severity"), "dependency", name, via.get("range") or v.get("range"),
                          fixed_in, url))
    return "npm-audit", "", out


def _cvss(x) -> str | None:
    try:
        n = float(x)
    except (TypeError, ValueError):
        return None
    return "critical" if n >= 9 else "high" if n >= 7 else "medium" if n >= 4 else "low"


def read_sarif(d: dict) -> tuple[str, str, list[dict]]:
    out, tool = [], "sarif"
    for run in d.get("runs") or []:
        driver = (run.get("tool") or {}).get("driver") or {}
        tool = str(driver.get("name") or "sarif").strip().lower().replace(" ", "-")[:60] or "sarif"
        rules = {r.get("id"): r for r in driver.get("rules") or [] if isinstance(r, dict)}
        for res in run.get("results") or []:
            rid = res.get("ruleId") or (res.get("rule") or {}).get("id") or ""
            rule = rules.get(rid) or {}
            level = res.get("level") or (rule.get("defaultConfiguration") or {}).get("level") or "warning"
            sev = _cvss((rule.get("properties") or {}).get("security-severity")) or {"error": "high", "warning": "medium", "note": "low", "none": "low"}.get(level, "medium")
            loc = ((res.get("locations") or [{}])[0].get("physicalLocation") or {})
            uri = (loc.get("artifactLocation") or {}).get("uri") or ""
            title = (res.get("message") or {}).get("text") or (rule.get("shortDescription") or {}).get("text") or rid
            secret = any("secret" in str(t).lower() for t in (rule.get("properties") or {}).get("tags") or [])
            out.append(_f(rid, title, sev, "secret" if secret else "code", uri, url=rule.get("helpUri") or ""))
    return tool, "", out


def read_report(d) -> tuple[str, str, list[dict]]:
    if isinstance(d, dict) and isinstance(d.get("Results"), list) or (isinstance(d, dict) and d.get("SchemaVersion") and "ArtifactName" in d):
        return read_trivy(d)
    if isinstance(d, dict) and isinstance(d.get("dependencies"), list) and ("reportSchema" in d or "scanInfo" in d or "projectInfo" in d):
        return read_dependency_check(d)
    if isinstance(d, dict) and isinstance(d.get("vulnerabilities"), dict):
        return read_npm_audit(d)
    if isinstance(d, dict) and isinstance(d.get("runs"), list) and (str(d.get("version", "")).startswith("2") or "$schema" in d):
        return read_sarif(d)
    raise HTTPException(422, "This report is not one that can be read: give Trivy JSON, OWASP Dependency-Check JSON, npm audit JSON (version 2) or SARIF 2.1.")


# ------------------------------------------------------------------ recording findings

def _rank(f: dict) -> int:
    return SEV_ORDER.get(f["severity"], 9)


def finding_view(f: DiSecurityFinding, sla: dict | None = None, today: date | None = None) -> dict:
    today = today or _today()
    age = (today - f.found_on).days
    limit = (sla or {}).get(f.severity)
    return {"id": f.id, "tool": f.tool, "category": f.category, "severity": f.severity, "identifier": f.identifier, "title": f.title, "package": f.package,
            "version": f.version, "fixed_in": f.fixed_in, "component": f.component, "status": f.status, "found_on": f.found_on.isoformat(),
            "fixed_on": f.fixed_on.isoformat() if f.fixed_on else None, "release_id": f.release_id, "item_id": f.item_id, "note": f.note, "url": f.url,
            "age_days": age, "overdue": f.status == "open" and limit is not None and age > limit}


def apply_findings(db: Session, tenant_id: str, project_id: str, actor: str, tool: str, component: str, found: list[dict], apply: bool,
                   release_id: str | None = None, found_on: date | None = None, close_missing: bool = True) -> dict:
    """Upserts the findings of one report (one tool, one component). Those of the same tool and component missing from it become fixed."""
    today = _today()
    uniq: dict[tuple, dict] = {}
    for f in found:
        k = (f["identifier"], f["package"])
        if k not in uniq or _rank(f) < _rank(uniq[k]):
            uniq[k] = f
    have = {(x.identifier, x.package): x for x in db.scalars(select(DiSecurityFinding).where(
        DiSecurityFinding.project_id == project_id, DiSecurityFinding.tool == tool, DiSecurityFinding.component == component))}
    rows, counts = [], Counter()
    for k, f in sorted(uniq.items(), key=lambda kv: (_rank(kv[1]), kv[0])):
        x = have.get(k)
        state = "new" if x is None else "reopened" if x.status == "fixed" else "known"
        counts[state] += 1
        rows.append({**f, "status": state})
        if not apply:
            continue
        if x is None:
            x = DiSecurityFinding(tenant_id=tenant_id, project_id=project_id, tool=tool, component=component, identifier=f["identifier"], package=f["package"],
                                  found_on=f.get("found_on") or found_on or today, created_by=actor, release_id=release_id)
            db.add(x)
        x.category, x.severity, x.title, x.version, x.fixed_in = f["category"], f["severity"], f["title"], f["version"], f["fixed_in"]
        x.url = f["url"] or x.url
        if state == "reopened":
            x.status, x.fixed_on = "open", None
    gone = [x for k, x in have.items() if k not in uniq and x.status in ("open", "accepted")] if close_missing else []
    counts["fixed"] = len(gone)
    if apply:
        for x in gone:
            x.status, x.fixed_on = "fixed", today
        db.flush()
    return {"tool": tool, "component": component, "applied": apply, "counts": {k: counts.get(k, 0) for k in ("new", "known", "reopened", "fixed")},
            "by_severity": dict(Counter(f["severity"] for f in uniq.values())), "rows": rows[:500],
            "fixed": [{"identifier": x.identifier, "package": x.package, "severity": x.severity} for x in gone][:200]}


class UploadIn(BaseModel):
    file_name: str = Field(default="report.json", min_length=1, max_length=300)
    content_base64: str = Field(min_length=1, max_length=14_000_000)
    component: str = Field(default="", max_length=200)
    release_id: str | None = None
    apply: bool = False


def _release(db: Session, project_id: str, rid: str | None) -> DiPeriod | None:
    if not rid:
        return None
    r = db.get(DiPeriod, rid)
    if r is None or r.project_id != project_id or r.kind != "release":
        raise HTTPException(404, "Release not found.")
    return r


@project.post("/security/upload", status_code=201)
def upload_report(ws_id: str, body: UploadIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Reads a scanner report: Trivy JSON, OWASP Dependency-Check JSON, npm audit JSON (version 2) or SARIF 2.1, recognised by its shape.
    Body: file_name, content_base64, component (the service, image or repository; default: the name the report gives, or the file name),
    release_id and apply. With apply=false it shows what would happen: new, known and reopened findings, and the ones of the same tool and
    component that the report no longer has, which apply=true marks fixed. Returns {tool, component, applied, counts, by_severity, rows, fixed}."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "upload security reports", MODULE)
    rel = _release(db, ws.id, body.release_id)
    tool, named, found = read_report(read_json(body.content_base64))
    if len(found) > 20_000:
        raise HTTPException(413, "The report has more than 20000 findings. Split it.")
    component = (body.component or named or body.file_name.rsplit(".", 1)[0]).strip()[:200]
    out = apply_findings(db, ws.tenant_id, ws.id, actor, tool, component, found, body.apply, rel.id if rel else None)
    if body.apply:
        audit(db, "di.security.report", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, file=body.file_name, tool=tool, component=component, **out["counts"])
        db.commit()
    else:
        db.rollback()
    return out


class FindingIn(BaseModel):
    identifier: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=500)
    severity: str = Field(default="medium", pattern="^(critical|high|medium|low)$")
    category: str = Field(default="code", pattern="^(dependency|code|container|secret|configuration)$")
    package: str = Field(default="", max_length=200)
    version: str = Field(default="", max_length=80)
    fixed_in: str = Field(default="", max_length=80)
    component: str = Field(default="", max_length=200)
    found_on: date | None = None
    release_id: str | None = None
    item_key: str = Field(default="", max_length=40)
    note: str = Field(default="", max_length=4000)
    url: str = Field(default="", max_length=500)


@project.post("/security/findings", status_code=201)
def add_finding(ws_id: str, body: FindingIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Records a security finding by hand (for example from a penetration test). Body: identifier (CVE or own id), title, severity,
    category (dependency, code, container, secret or configuration), package, version, fixed_in, component, found_on (default today),
    release_id, item_key (the work item that fixes it), note and url. Returns the finding."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "record security findings", MODULE)
    rel = _release(db, ws.id, body.release_id)
    if body.found_on and body.found_on > _today():
        raise HTTPException(422, "A finding cannot be found in the future.")
    item_id = None
    if body.item_key:
        item_id = db.scalar(select(DiWorkItem.id).where(DiWorkItem.project_id == ws.id, DiWorkItem.key == body.item_key.strip().upper()))
        if item_id is None:
            raise HTTPException(404, f"There is no work item {body.item_key}.")
    clash = db.scalar(select(DiSecurityFinding.id).where(DiSecurityFinding.project_id == ws.id, DiSecurityFinding.tool == "manual",
                                                         DiSecurityFinding.identifier == body.identifier, DiSecurityFinding.package == body.package,
                                                         DiSecurityFinding.component == body.component))
    if clash:
        raise HTTPException(409, "This finding is recorded already.")
    f = DiSecurityFinding(tenant_id=ws.tenant_id, project_id=ws.id, tool="manual", category=body.category, severity=body.severity, identifier=body.identifier,
                          title=body.title, package=body.package, version=body.version, fixed_in=body.fixed_in, component=body.component,
                          found_on=body.found_on or _today(), release_id=rel.id if rel else None, item_id=item_id, note=body.note, url=body.url, created_by=actor)
    db.add(f)
    db.flush()
    audit(db, "di.security.recorded", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, finding=f.id, severity=f.severity)
    db.commit()
    return finding_view(f, config.value(db, ws.tenant_id, ws.id, "security.sla_days"))


class StatusIn(BaseModel):
    status: str = Field(pattern="^(open|fixed|accepted|false_positive)$")
    note: str = Field(default="", max_length=2000)


@project.put("/security/findings/{finding_id}")
def change_finding(ws_id: str, finding_id: str, body: StatusIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                   actor: str = Depends(get_actor)):
    """Changes the status of a security finding: open, fixed, accepted (the risk is accepted) or false_positive, with a note.
    Accepting a risk or calling a finding a false positive needs the permission to approve releases and a note saying why; other changes
    need qa_work. Returns the finding."""
    decides = body.status in ("accepted", "false_positive")
    ws = _gate(db, c, ws_id, actor, "release_approve" if decides else "qa_work",
               "accept a security risk or call a finding a false positive" if decides else "change security findings", MODULE)
    f = db.get(DiSecurityFinding, finding_id)
    if f is None or f.project_id != ws.id:
        raise HTTPException(404, "Finding not found.")
    if decides and len(body.note.strip()) < 3:
        raise HTTPException(422, "Say why in the note.")
    before = f.status
    f.status = body.status
    f.fixed_on = _today() if body.status == "fixed" else None if body.status == "open" else f.fixed_on
    if body.note.strip():
        f.note = (f.note + "\n" if f.note else "") + f"{_today().isoformat()} {actor}: {body.note.strip()}"
    audit(db, "di.security.status", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, finding=f.id, before=before, after=f.status)
    db.commit()
    return finding_view(f, config.value(db, ws.tenant_id, ws.id, "security.sla_days"))


@project.get("/security/findings")
def list_findings(ws_id: str, status: str = "", severity: str = "", tool: str = "", component: str = "", limit: int = 500,
                  db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Lists security findings, worst first, optionally by status, severity, tool or component.
    Returns {findings, can_decide}: can_decide says whether the person may accept a risk or call a false positive."""
    ws = _see(db, c, ws_id, MODULE)
    q = select(DiSecurityFinding).where(DiSecurityFinding.project_id == ws.id)
    for col, v in ((DiSecurityFinding.status, status), (DiSecurityFinding.severity, severity), (DiSecurityFinding.tool, tool), (DiSecurityFinding.component, component)):
        if v:
            q = q.where(col == v)
    sla = config.value(db, ws.tenant_id, ws.id, "security.sla_days") or {}
    rows = sorted(db.scalars(q.limit(max(1, min(limit, 5000)))), key=lambda f: (f.status != "open", SEV_ORDER.get(f.severity, 9), f.found_on))
    return {"findings": [finding_view(f, sla) for f in rows], "can_decide": "release_approve" in can(db, ws_id, actor)}


# ------------------------------------------------------------------ the connector: Dependabot

def _dependabot(db: Session, tenant_id: str, project_id: str, actor: str, s, data: dict, mock: bool) -> dict:
    repo = data.get("repo") or ((s.defaults or {}).get("connector") or {}).get("repo") or ""
    have = {(x.identifier, x.package): x for x in db.scalars(select(DiSecurityFinding).where(
        DiSecurityFinding.project_id == project_id, DiSecurityFinding.tool == "dependabot", DiSecurityFinding.component == repo))}
    counts = Counter()
    for a in data.get("alerts") or []:
        ident = (a.get("cve") or a.get("ghsa") or f"alert-{a.get('number')}")[:200]
        pkg = str(a.get("package") or "")[:200]
        x = have.get((ident, pkg))
        state = str(a.get("state") or "open")
        reason = str(a.get("dismissed_reason") or "")
        status = ("fixed" if state == "fixed" else "false_positive" if state.endswith("dismissed") and reason in ("inaccurate", "false_positive")
                  else "accepted" if state.endswith("dismissed") else "open")
        found = (parse_time(a.get("created_at")) or insights.now()).date()
        if x is None:
            x = DiSecurityFinding(tenant_id=tenant_id, project_id=project_id, tool="dependabot", category="dependency", identifier=ident, package=pkg,
                                  component=repo[:200], found_on=found, created_by=actor, status=status)
            db.add(x)
            have[(ident, pkg)] = x
            counts["new"] += 1
        else:
            counts["updated"] += 1
            # a decision taken here (accepted, false positive) stays while Dependabot still calls it open; fixed there is fixed here
            if status != "open" or x.status == "fixed":
                x.status = status
        x.severity, x.title, x.version, x.fixed_in = level(a.get("severity")), str(a.get("summary") or ident)[:500], str(a.get("vulnerable_range") or "")[:80], \
            str(a.get("fixed_in") or "")[:80]
        x.url = str(a.get("url") or "")[:500]
        if x.status == "fixed":
            x.fixed_on = x.fixed_on or (parse_time(a.get("fixed_at")) or insights.now()).date()
        else:
            x.fixed_on = None
        if status in ("accepted", "false_positive") and reason and "Dependabot" not in (x.note or ""):
            x.note = (x.note + "\n" if x.note else "") + f"Dismissed in Dependabot: {reason.replace('_', ' ')}."
    db.flush()
    open_n = sum(1 for x in have.values() if x.status == "open")
    audit(db, "di.security.pulled", tenant_id=tenant_id, workspace_id=project_id, actor=actor, source=s.id, mock=mock, **counts)
    return {"security": {"new": counts["new"], "updated": counts["updated"], "open": open_n},
            "summary": f"{len(data.get('alerts') or [])} Dependabot alert(s) of {repo}: {counts['new']} new, {open_n} open."}


connectors.register_kind(connectors.Kind(
    kind="dependabot", title="Dependabot (GitHub)", tool="github.dependabot_alerts", needs=("repo",), brings="security", integration="security",
    args=lambda cfg: {"repo": cfg["repo"], "state": cfg.get("state") if cfg.get("state") in ("open", "fixed", "dismissed", "all") else "all"},
    count=lambda d: len(d.get("alerts") or []), apply=_dependabot,
    hint="Vulnerable dependencies of a GitHub repository become security findings; alerts fixed in GitHub are marked fixed here.",
    fields={"repo": "owner/repository", "state": "open, fixed, dismissed or all (default all)"}))


# ------------------------------------------------------------------ the gate (also for release readiness)

def _scope(db: Session, project_id: str, rel: DiPeriod | None) -> list[DiSecurityFinding]:
    q = select(DiSecurityFinding).where(DiSecurityFinding.project_id == project_id)
    rows = list(db.scalars(q))
    if rel is None:
        return rows
    end = rel.ends_on or _today()
    return [f for f in rows if f.release_id == rel.id or (f.release_id is None and f.found_on <= end)]


def gate(findings: list[DiSecurityFinding], sla: dict, rules: dict, today: date) -> dict:
    """The security gate: for each rule open_<severity> or overdue_<severity>, the count may not be above its number."""
    open_ = [f for f in findings if f.status == "open"]
    overdue = [f for f in open_ if sla.get(f.severity) is not None and (today - f.found_on).days > sla[f.severity]]
    checks, unknown = [], []
    for name, most in (rules or {}).items():
        what, _, sev = str(name).partition("_")
        if what not in ("open", "overdue") or sev not in SEVERITIES:
            unknown.append(name)
            continue
        hit = [f for f in (open_ if what == "open" else overdue) if f.severity == sev]
        ok = len(hit) <= most
        checks.append({"rule": name, "title": f"{'Open' if what == 'open' else 'Overdue'} {sev} findings", "count": len(hit), "most": most,
                       "state": "passed" if ok else "failed", "findings": hit})
    failed = [c for c in checks if c["state"] == "failed"]
    reasons = [f"{c['count']} {c['title'].lower()} (at most {c['most']:g})" for c in failed]
    return {"passed": not failed, "checks": checks, "reasons": reasons, "unknown": unknown, "open": open_, "overdue": overdue}


def release_gate(db: Session, tenant_id: str, project_id: str, rel: DiPeriod) -> dict:
    """For release readiness (qa.gates): the security gate of a release, as {passed, value, need, how}."""
    sla = config.value(db, tenant_id, project_id, "security.sla_days") or {}
    g = gate(_scope(db, project_id, rel), sla, config.value(db, tenant_id, project_id, "security.gate") or {}, _today())
    return {"passed": g["passed"], "value": sum(c["count"] for c in g["checks"] if c["state"] == "failed"), "need": 0,
            "how": "; ".join(g["reasons"]) or f"{len(g['open'])} open finding(s), none against the gate"}


# ------------------------------------------------------------------ the insight

class Params(BaseModel):
    release_id: str = Field(default="", max_length=36, description="Only the findings of this release")


def compute(ctx: Ctx, p: Params) -> Report:
    db, pid, today = ctx.db, ctx.project_id, ctx.today
    rel = None
    if p.release_id:
        rel = db.get(DiPeriod, p.release_id)
        if rel is None or rel.project_id != pid or rel.kind != "release":
            raise HTTPException(404, "Release not found.")
    options = {"release_id": [{"value": "", "label": "All findings"}] + insights.period_options(db, pid, ("release",))}
    scope = {"release": rel.name if rel else "all"}
    findings = _scope(db, pid, rel)
    sla = config.value(db, ctx.tenant_id, pid, "security.sla_days") or {}
    rules = config.value(db, ctx.tenant_id, pid, "security.gate") or {}
    sonar = {}
    for metric in ("vulnerabilities", "security_hotspots"):
        q = select(DiQualityMeasure).where(DiQualityMeasure.project_id == pid, DiQualityMeasure.metric == metric)
        if rel is not None:
            q = q.where(DiQualityMeasure.release_id == rel.id)
        m = db.scalar(q.order_by(DiQualityMeasure.measured_at.desc()).limit(1))
        if m is not None:
            sonar[metric] = m
    if not findings and not sonar:
        return Report(summary="There are no security findings" + (f" for {rel.name}" if rel else "") + ". Bring them in with the Dependabot connector "
                              "(Import → Connectors) or upload a scanner report (Trivy, OWASP Dependency-Check, npm audit or SARIF) below.",
                      scope=scope, options=options, records=0, notes=["Nothing to go on: no security findings and no SonarQube security figures."])
    g = gate(findings, sla, rules, today)
    open_, overdue = g["open"], g["overdue"]
    over_ids = {f.id for f in overdue}
    by_sev = Counter(f.severity for f in open_)
    fixed = [f for f in findings if f.status == "fixed" and f.fixed_on]
    ttf: dict[str, list[int]] = defaultdict(list)
    for f in fixed:
        ttf[f.severity].append((f.fixed_on - f.found_on).days)
    mean_all = round(sum(sum(v) for v in ttf.values()) / sum(len(v) for v in ttf.values()), 1) if fixed else None
    month = today - timedelta(days=30)
    new30 = sum(1 for f in findings if f.found_on >= month)
    fixed30 = sum(1 for f in fixed if f.fixed_on >= month)

    sev_rows = [{"severity": s, "open": by_sev.get(s, 0), "overdue": sum(1 for f in overdue if f.severity == s), "sla": sla.get(s),
                 "mean_fix": round(sum(ttf[s]) / len(ttf[s]), 1) if ttf.get(s) else None, "fixed": len(ttf.get(s, []))} for s in SEVERITIES]
    cat_rows = [{"category": cat, "open": n, "critical_high": sum(1 for f in open_ if f.category == cat and f.severity in ("critical", "high"))}
                for cat, n in Counter(f.category for f in open_).most_common()]
    upgrades: dict[tuple, dict] = {}
    for f in open_:
        if f.category not in ("dependency", "container") or not f.package:
            continue
        k = (f.package, f.component)
        u = upgrades.setdefault(k, {"package": f.package, "component": f.component, "version": f.version, "fixed_in": "", "identifiers": [], "severity": f.severity})
        u["identifiers"].append(f.identifier)
        if f.fixed_in and (not u["fixed_in"] or _ver(f.fixed_in) > _ver(u["fixed_in"])):
            u["fixed_in"] = f.fixed_in
        if SEV_ORDER.get(f.severity, 9) < SEV_ORDER.get(u["severity"], 9):
            u["severity"] = f.severity
    up_rows = sorted(upgrades.values(), key=lambda u: (SEV_ORDER.get(u["severity"], 9), -len(u["identifiers"])))
    comp = defaultdict(Counter)
    for f in open_:
        comp[f.component or "(not said)"][f.severity] += 1
    comp_rows = sorted(({"component": c, "open": sum(n.values()), "critical": n.get("critical", 0), "high": n.get("high", 0),
                         "overdue": sum(1 for f in overdue if (f.component or "(not said)") == c)} for c, n in comp.items()),
                       key=lambda r: (-r["critical"], -r["high"], -r["open"]))
    sorted_open = sorted(open_, key=lambda f: (SEV_ORDER.get(f.severity, 9), f.found_on))

    def frow(f: DiSecurityFinding) -> dict:
        age = (today - f.found_on).days
        lim = sla.get(f.severity)
        return {"id": f.id, "severity": f.severity, "identifier": f.identifier, "title": f.title, "package": f.package, "fixed_in": f.fixed_in,
                "component": f.component, "tool": f.tool, "found_on": f.found_on.isoformat(), "age": age,
                "days_over": age - lim if lim is not None and age > lim else None, "state": "overdue" if f.id in over_ids else f.status, "url": f.url}

    gate_rows = [{"rule": c["title"], "count": c["count"], "most": c["most"], "state": c["state"]} for c in g["checks"]]
    for metric, m in sonar.items():
        gate_rows.append({"rule": f"SonarQube {metric.replace('_', ' ')} (shown, not part of the gate)", "count": m.value, "most": None, "state": "info"})
    tiles = [
        Tile(key="open", label="Open findings", value=len(open_), tone="bad" if by_sev.get("critical") else "warn" if open_ else "good",
             hint=", ".join(f"{by_sev[s]} {s}" for s in SEVERITIES if by_sev.get(s)), formula="findings with status open" + (f" of {rel.name}" if rel else ""),
             inputs=dict(by_sev)),
        Tile(key="critical", label="Critical open", value=by_sev.get("critical", 0), tone="bad" if by_sev.get("critical") else "good", formula="open findings of severity critical"),
        Tile(key="high", label="High open", value=by_sev.get("high", 0), tone="warn" if by_sev.get("high") else "good", formula="open findings of severity high"),
        Tile(key="overdue", label="Overdue", value=len(overdue), tone="bad" if overdue else "good",
             hint=" · ".join(f"{s} {sla[s]:g} d" for s in SEVERITIES if s in sla),
             formula="open findings found more than security.sla_days[severity] days ago", inputs={"sla_days": sla}),
        Tile(key="mean_time_to_fix", label="Mean time to fix", value=mean_all, format="days", hint=f"{len(fixed)} fixed",
             formula="average of fixed on − found on, over the fixed findings"),
        Tile(key="new_vs_fixed", label="New vs fixed (30 days)", value=new30 - fixed30, tone="bad" if new30 > fixed30 else "good",
             hint=f"{new30} new, {fixed30} fixed", formula="findings found in the last 30 days − findings fixed in the last 30 days",
             inputs={"new": new30, "fixed": fixed30}),
        Tile(key="gate", label="Security gate", value="passed" if g["passed"] else "failed", format="text", tone="good" if g["passed"] else "bad",
             hint="; ".join(g["reasons"])[:120] or "every rule holds",
             formula="each rule of security.gate (open_<severity> or overdue_<severity>: the most allowed) holds", inputs={"rules": rules}),
    ]
    for metric, m in sonar.items():
        tiles.append(Tile(key=f"sonar_{metric}", label=f"SonarQube {metric.replace('_', ' ')}", value=m.value, hint=f"measured {m.measured_at:%Y-%m-%d}",
                          tone="warn" if m.value else "good", formula=f"latest SonarQube measure {metric}" + (f" of {rel.name}" if rel else "")))

    notes = []
    if g["unknown"]:
        notes.append(f"Rules of security.gate that are not understood and were left out: {', '.join(g['unknown'])}. Use open_<severity> or overdue_<severity>.")
    if rel is not None:
        notes.append(f"Findings of {rel.name}: those recorded for it, and those not tied to a release that were found before it ends.")
    accepted = [f for f in findings if f.status == "accepted"]
    out_notes = [Note(statement=f"{c['count']} {c['title'].lower()}, at most {c['most']:g} allowed: the security gate fails.", severity="problem")
                 for c in g["checks"] if c["state"] == "failed"]
    out_notes += [Note(statement=f"{f.identifier} in {f.package or f.component or 'the code'} ({f.severity}) is {(today - f.found_on).days - sla[f.severity]} day(s) "
                                 f"past its {sla[f.severity]:g} days to fix." + (f" Upgrade to {f.fixed_in}." if f.fixed_in else ""),
                       severity="problem" if f.severity in ("critical", "high") else "warning", ref=f"security_finding:{f.id}", ref_text=f.url or f.title)
                  for f in sorted(overdue, key=lambda f: (SEV_ORDER.get(f.severity, 9), f.found_on))[:8]]
    if accepted:
        out_notes.append(Note(statement=f"{len(accepted)} risk(s) are accepted and not counted as open.", severity="info"))
    proposals = []
    if not g["passed"]:
        bad = [f for c in g["checks"] if c["state"] == "failed" for f in c["findings"]]
        proposals.append(insights.Proposal(
            action="advice", title="Fix what fails the security gate" + (f" of {rel.name}" if rel else ""),
            summary="The security gate fails: " + "; ".join(g["reasons"]) + ". Fix: " +
                    "; ".join(f"{f.identifier} in {f.package or f.component or 'the code'}" + (f" (upgrade to {f.fixed_in})" if f.fixed_in else "") for f in bad[:10]) +
                    ". A risk can also be accepted, with a reason, by someone who approves releases.",
            payload={"release_id": rel.id if rel else None, "findings": [f.id for f in bad]},
            evidence=[insights.Evidence(ref=f"security_finding:{f.id}", text=f"{f.identifier} {f.package}".strip()) for f in bad[:10]], risk="low"))
    summary = (f"{len(open_)} open security finding(s)" + (f" for {rel.name}" if rel else "") +
               (f" ({', '.join(f'{by_sev[s]} {s}' for s in SEVERITIES if by_sev.get(s))})" if open_ else "") +
               f", {len(overdue)} overdue. The security gate {'passes' if g['passed'] else 'fails'}" + (f": {'; '.join(g['reasons'])}" if g["reasons"] else "") + ".")
    cols_f = [Col(key="severity", label="Severity", format="status"), Col(key="identifier", label="Identifier"), Col(key="title", label="Title"),
              Col(key="package", label="Package or file"), Col(key="fixed_in", label="Fixed in"), Col(key="component", label="Component"),
              Col(key="found_on", label="Found", format="date"), Col(key="age", label="Age", format="days"), Col(key="state", label="State", format="status"),
              Col(key="url", label="Link", format="link")]
    sections = [
        Section(key="gate", title="Security gate", description="Each rule of the setting security.gate and whether it holds.", ask=r"gate|release|pass|block",
                columns=[Col(key="rule", label="Rule"), Col(key="count", label="Found", format="num"), Col(key="most", label="Most allowed", format="num"),
                         Col(key="state", label="State", format="status")], rows=gate_rows, empty="No rules set."),
        Section(key="overdue", title="Overdue findings", description="Open and past their days to fix.", ask=r"overdue|sla|late|past",
                columns=cols_f[:6] + [Col(key="days_over", label="Days over", format="num"), cols_f[9]],
                rows=[frow(f) for f in sorted(overdue, key=lambda f: (SEV_ORDER.get(f.severity, 9), f.found_on))], empty="Nothing is overdue."),
        Section(key="upgrades", title="Dependencies to upgrade", description="Vulnerable packages with the version that fixes them.",
                ask=r"upgrade|dependenc|package|librar|version", rows=up_rows, empty="No vulnerable dependencies.",
                columns=[Col(key="package", label="Package"), Col(key="component", label="Component"), Col(key="version", label="Version"),
                         Col(key="fixed_in", label="Upgrade to"), Col(key="severity", label="Worst", format="status"), Col(key="identifiers", label="Vulnerabilities", format="list")]),
        Section(key="open", title="Open findings", description="Worst first.", ask=r"open|critical|high|vulnerab|cve", columns=cols_f,
                rows=[frow(f) for f in sorted_open[:500]], empty="No open findings."),
        Section(key="severity", title="By severity", ask=r"severity|time to fix|mttf|how long",
                columns=[Col(key="severity", label="Severity", format="status"), Col(key="open", label="Open", format="num"), Col(key="overdue", label="Overdue", format="num"),
                         Col(key="sla", label="Days to fix", format="num"), Col(key="fixed", label="Fixed", format="num"),
                         Col(key="mean_fix", label="Mean days to fix", format="days")], rows=sev_rows),
        Section(key="category", title="By category", ask=r"categor|secret|container|config",
                columns=[Col(key="category", label="Category"), Col(key="open", label="Open", format="num"), Col(key="critical_high", label="Critical or high", format="num")],
                rows=cat_rows, empty="No open findings."),
        Section(key="components", title="Components most affected", ask=r"component|service|which (app|repo)",
                columns=[Col(key="component", label="Component"), Col(key="open", label="Open", format="num"), Col(key="critical", label="Critical", format="num"),
                         Col(key="high", label="High", format="num"), Col(key="overdue", label="Overdue", format="num")], rows=comp_rows, empty="No open findings."),
        Section(key="accepted", title="Accepted risks and false positives", ask=r"accept|false positive|risk",
                columns=[Col(key="severity", label="Severity", format="status"), Col(key="identifier", label="Identifier"), Col(key="package", label="Package or file"),
                         Col(key="status", label="Status"), Col(key="note", label="Why")],
                rows=[{"severity": f.severity, "identifier": f.identifier, "package": f.package, "status": f.status.replace("_", " "), "note": f.note}
                      for f in findings if f.status in ("accepted", "false_positive")], empty="None."),
    ]
    return Report(summary=summary, scope=scope, tiles=tiles, sections=sections, findings=out_notes, notes=notes, records=len(findings) + len(sonar),
                  options=options, proposals=proposals)


def _ver(v: str) -> tuple:
    out = []
    for part in v.replace("-", ".").split("."):
        out.append((0, int(part), "") if part.isdigit() else (1, 0, part))
    return tuple(out)


INSIGHT = insights.register(insights.Insight(
    key="security_intelligence", title="Security intelligence", module=MODULE, tab="engineering", order=60, Params=Params, compute=compute,
    description="Security Intelligence: vulnerability, dependency and security gate tracking.",
    how=["Reads the security findings (Dependabot, uploaded Trivy, Dependency-Check, npm audit and SARIF reports, and findings entered by hand) "
         "and the SonarQube security figures; with a release, only the findings of that release.",
         "Counts the open findings by severity, category and component, and the overdue ones against the days to fix (security.sla_days).",
         "Works out the mean time to fix by severity, the new and fixed findings of the last 30 days and the dependencies to upgrade.",
         "Checks the security gate (security.gate) and says which rule fails and why.",
         "When the gate fails, proposes advice listing what to fix. Accepting a risk is always a person's decision."],
    runs=["By hand on the Engineering tab", "From the assistant (“are there critical vulnerabilities?”)", "As an agent in workflows, for example before a release",
          "Through MCP as delivery_security_intelligence"],
    proposes="Advice (into Decisions, with propose=true) when the security gate fails, listing what to fix.",
    phrases=(r"\bvulnerab\w*\b.{0,30}\b(overdue|open|unfixed|critical|high|sla|late)\b", r"\b(cves?|security findings?)\b", r"\b(critical|high|open|overdue|new|fixed|unfixed|fix|known)\b.{0,30}\bvulnerab\w*",
             r"\bvulnerab\w*\b.{0,40}\b(open|overdue|fix\w*|release|gate|upgrade|dependenc\w*|packages?)\b",
             r"\b(cves?|dependabot|trivy|sarif|owasp|npm audit|codeql)\b", r"\bsecurity (finding|issue|gate|scan|risk|vulnerabilit\w*)s?\b",
             r"\bvulnerable (dependenc\w*|packages?|librar\w*)\b", r"\b(dependenc\w*|packages?|librar\w*) (do we need |we need |need |)to (upgrade|update|patch)\b",
             r"\bsecurity intelligence\b"),
    examples=("Are there critical vulnerabilities open?", "Does the release pass the security gate?", "Which dependencies do we need to upgrade?",
              "Which security findings are overdue?", "How long do we take to fix vulnerabilities?"),
    suggestions=("Are there critical vulnerabilities open?", "Does the release pass the security gate?"),
    weight=2.0))
