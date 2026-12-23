"""Environment intelligence, per microservice: which version of each service runs in each environment, and where that goes wrong.

environment_management (operations.py) keeps the environment registry (development, QA, UAT, staging, production in promotion order) and
one version per environment from the deployments. This module adds the service: di_service_versions holds what Kubernetes or Argo CD
reported running (or a person recorded by hand), one row per environment, service and source; deployments with a `service` say what
was deployed. From these the insight `service_versions` works out:

* the matrix: services × environments in promotion order (environments without any data still shown). A cell is, in this order:
    1. what Kubernetes reported, when observed within environments.observation_hours (default 24);
    2. else what Argo CD reported within that time;
    3. else the newer of a version recorded by hand and the latest successful deployment of that service to that environment;
    4. else the last observation of Kubernetes or Argo CD, marked stale.
  A workload Kubernetes no longer reports in a namespace it read is "no longer running".
* skipped testing: walking the environments in promotion order, a later environment runs a version that is newer than the version of the
  testing stage before it (QA, UAT or staging), and that stage never had it (no deployment, observation or record of it) → problem.
  "Newer" is semantic-version order where both versions have the shape 1.2 or 1.2.3 (1.10.0 > 1.9.2), else the order of their first
  successful deployment; when neither tells, "order unknown", and a version the earlier stage never had still counts.
* production behind after an approved release: the latest release whose UAT sign-offs are all approved, and production runs a version
  other than staging's (else UAT's) → warning.
* in plain words, per service whose QA, UAT and production versions differ: "QA is testing X while UAT has Y and production has Z".
* stale tests: the latest finished test job of an environment ran against a version other than the one its service runs now (the job's
  service: named in its suite's name or target, else the service whose versions in that environment include the job's version); or,
  without test jobs, the latest test run of the environment is dated before the running version's first successful deployment there.
* recorded vs running: the latest successful deployment says one version, Kubernetes or Argo CD reports another (and Argo CD against
  Kubernetes).
* unhealthy or out-of-sync workloads, services missing from an environment where other services run, stale observations.

The connectors "kubernetes" and "argocd" (app/tools/devops_k8s.py) only read; nothing here applies, syncs, scales, restarts or rolls back.
Advice goes to the Decision register. No model is used: every figure is counted from records.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.delivery import config, connectors
from app.delivery import insights as I
from app.delivery.agents.base import Evidence, Proposal
from app.delivery.api import project
from app.delivery.api_more import _gate, _see
from app.delivery.intel import operations_common as oc
from app.delivery.models import DiDeployment, DiPeriod, DiServiceVersion, DiTestJob, DiTestRun, DiTestSuite, DiUatSignoff
from app.pipeline.engine import audit

C = I.Col
_L = ("platform", "tenant", "business_unit", "project")
config.register(config.Key("environments.observation_hours", "What Kubernetes or Argo CD reported counts as current for this many hours", "int", 24, _L,
                           "Environments", minimum=1, maximum=720,
                           help="An older observation is shown as stale, and the latest deployment of the service is used instead when there is one."))

OBSERVED = ("kubernetes", "argocd")
LABEL = {"kubernetes": "Kubernetes", "argocd": "Argo CD", "manual": "by hand", "deployment": "deployment"}
TESTING = ("qa", "uat", "staging")
KIND_WORD = {"dev": "development", "qa": "QA", "uat": "UAT", "staging": "staging", "production": "production"}
SERVICE = r"^[A-Za-z0-9][A-Za-z0-9_.\-/]{0,119}$"


# ------------------------------------------------------------------ versions

def parsed(v: str) -> tuple[int, ...] | None:
    """The numbers of a version shaped like 1.2 or v1.2.3 (1.10.0 → (1, 10, 0)); None for anything else (a commit, "latest")."""
    return oc.version_key(v) if v and re.search(r"\d+\.\d+", v) else None


def compare(a: str, b: str, first: dict[str, datetime]) -> tuple[int | None, str]:
    """1 when a is newer than b, -1 when older, 0 when equal, None when it cannot be told; and on what basis:
    semantic version (both parse and differ), else first deployment date (the earliest successful deployment of each, anywhere)."""
    if a == b:
        return 0, "same"
    ka, kb = parsed(a), parsed(b)
    if ka is not None and kb is not None and ka != kb:
        return (1 if ka > kb else -1), "semantic version"
    ta, tb = first.get(a), first.get(b)
    if ta and tb and ta != tb:
        return (1 if ta > tb else -1), "first deployment date"
    return None, "order unknown"


# ------------------------------------------------------------------ environment names and mappings

def pairs(text: str) -> list[tuple[str, str]]:
    """'dev=learning-dev, qa=learning-qa' → [(dev, learning-dev), (qa, learning-qa)]; a part without '=' → ("", part)."""
    out = []
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        k, _, v = part.partition("=") if "=" in part else ("", "", part)
        out.append((k.strip(), v.strip()))
    return out[:20]


def resolve(name: str, envs: list[oc.Env]) -> str | None:
    """An environment of the project: the same name (any case), else the first one of the kind the name suggests (prod → production)."""
    n = (name or "").strip().lower()
    if not n:
        return None
    for e in envs:
        if e.name.lower() == n:
            return e.name
    kind = oc.guess_kind(n)
    return next((e.name for e in envs if e.kind == kind), None) if kind != "other" else None


# ------------------------------------------------------------------ recording observations

@dataclass
class Obs:
    environment: str
    service: str
    version: str
    image: str = ""
    revision: str = ""
    ready: int | None = None
    desired: int | None = None
    health: str = ""
    sync: str = ""


def record(db: Session, tenant_id: str, project_id: str, actor: str, source: str, rows: list[Obs], covered: set[str], mock: bool) -> dict:
    """Upserts one row per environment + service + source (observed_at = now). A version change is audited. A service of this source
    that is no longer reported in an environment that was read (`covered`) is marked health "missing". Returns the counts."""
    now = oc.aware(I.now())
    have = {(r.environment, r.service): r for r in db.scalars(select(DiServiceVersion).where(DiServiceVersion.project_id == project_id,
                                                                                            DiServiceVersion.source == source))}
    counts = {"new": 0, "changed": 0, "unchanged": 0, "duplicate": 0, "gone": 0}
    seen: set[tuple[str, str]] = set()
    for o in rows:
        k = (o.environment, o.service)
        if k in seen:
            counts["duplicate"] += 1
            continue
        seen.add(k)
        r = have.get(k)
        if r is None:
            r = DiServiceVersion(tenant_id=tenant_id, project_id=project_id, environment=o.environment, service=o.service, source=source)
            db.add(r)
            have[k] = r
            counts["new"] += 1
        elif r.version != o.version or r.health == "missing":
            counts["changed"] += 1
            if r.version != o.version:
                audit(db, "di.service_version.changed", tenant_id=tenant_id, workspace_id=project_id, actor=actor, environment=o.environment,
                      service=o.service, source=source, before=r.version, after=o.version, mock=mock)
        else:
            counts["unchanged"] += 1
        r.version, r.image, r.revision = o.version[:120], o.image[:300], o.revision[:64]
        r.replicas_ready, r.replicas_desired, r.health, r.sync_status = o.ready, o.desired, o.health[:20], o.sync[:20]
        r.observed_at = now
    for k, r in have.items():
        if k not in seen and r.environment in covered and r.health != "missing" and r.source in OBSERVED:
            r.health, r.observed_at = "missing", now
            counts["gone"] += 1
    db.flush()
    audit(db, "di.service_version.pulled", tenant_id=tenant_id, workspace_id=project_id, actor=actor, source=source, mock=mock, **counts)
    return counts


def _summary(title: str, counts: dict, more: str = "") -> str:
    n = counts["new"] + counts["changed"] + counts["unchanged"]
    return (f"{n} service version(s) from {title}: {counts['new']} new, {counts['changed']} changed, {counts['unchanged']} unchanged"
            + (f", {counts['gone']} no longer running" if counts["gone"] else "") + "." + more)


def k8s_map(cfg: dict, envs: list[oc.Env]) -> tuple[dict[str, str], list[str]]:
    """The connector's setting namespaces ('dev=learning-dev, qa=learning-qa') → {namespace: environment}, and the parts it could not place."""
    out, bad = {}, []
    for env, ns in pairs(cfg.get("namespaces", "")):
        e = resolve(env or ns, envs)
        if e and ns:
            out[ns] = e
        else:
            bad.append(f"{env}={ns}" if env else ns)
    return out, bad


def _k8s_args(cfg: dict) -> dict:
    nss = [ns for _, ns in pairs(cfg.get("namespaces", "")) if ns][:10]
    return {"namespaces": nss, **({"label_selector": cfg["label_selector"]} if cfg.get("label_selector") else {})}


def _k8s_apply(db: Session, tenant_id: str, project_id: str, actor: str, source, data: dict, mock: bool) -> dict:
    """Records the workloads of the namespaces read as the running version of each service in the environment of its namespace."""
    cfg = (source.defaults or {}).get("connector") or {}
    envs = oc.environments(db, tenant_id, project_id)
    ns_env, bad = k8s_map(cfg, envs)
    rows, unmapped = [], 0
    for w in data.get("workloads") or []:
        env = ns_env.get(str(w.get("namespace") or ""))
        svc = str(w.get("service") or w.get("name") or "")[:120]
        if not env or not svc:
            unmapped += 1
            continue
        images = [str(i) for i in w.get("images") or []]
        rows.append(Obs(env, svc, str(w.get("version") or ""), images[0] if images else "", "", w.get("ready"), w.get("desired"), str(w.get("health") or "")))
    covered = {ns_env[ns] for ns in data.get("namespaces") or [] if ns in ns_env}
    counts = record(db, tenant_id, project_id, actor, "kubernetes", rows, covered, mock)
    notes = []
    if bad:
        notes.append(f"No environment of the project fits {', '.join(bad)}: write namespaces as environment=namespace, e.g. qa=learning-qa.")
    if unmapped:
        notes.append(f"{unmapped} workload(s) were in no mapped namespace or had no name, and were left out.")
    return {"summary": _summary("Kubernetes", counts), "counts": counts, "notes": notes}


def argo_service(app: dict, env: str) -> str:
    """The service of an Argo CD application: its label app.kubernetes.io/name, else its name without the words of its environment and
    namespace (api-qa in learning-qa → api)."""
    lab = (app.get("labels") or {}).get("app.kubernetes.io/name")
    if lab:
        return str(lab)[:120]
    drop = {env.lower(), *re.split(r"[-_.]", str(app.get("namespace") or "").lower())}
    parts = [t for t in re.split(r"[-_.]", str(app.get("name") or "")) if t and t.lower() not in drop and oc.guess_kind(t) == "other"]
    return ("-".join(parts) or str(app.get("name") or ""))[:120]


def _argo_apply(db: Session, tenant_id: str, project_id: str, actor: str, source, data: dict, mock: bool) -> dict:
    """Records each Argo CD application as the version of its service in the environment of its destination (setting environments:
    'learning-qa=qa', else guessed from the namespace, else from the application's name). The history entry of the revision now synced
    is recorded once as a deployment (source argocd, commit_sha = revision); older entries have no known version and are left out."""
    from app.tools.devops_k8s import image_tag
    cfg = (source.defaults or {}).get("connector") or {}
    envs = oc.environments(db, tenant_id, project_id)
    fixed = {ns: resolve(env, envs) for ns, env in pairs(cfg.get("environments", "")) if ns}
    known = set(db.scalars(select(DiDeployment.build_ref).where(DiDeployment.project_id == project_id, DiDeployment.source == "argocd")))
    rows, unmapped, deployed = [], [], 0
    for a in data.get("applications") or []:
        ns = str(a.get("namespace") or "")
        env = fixed.get(ns) or resolve(ns, envs) or resolve(str(a.get("name") or ""), envs)
        if not env:
            unmapped.append(str(a.get("name") or "?"))
            continue
        svc = argo_service(a, env)
        images = [str(i) for i in a.get("images") or []]
        image = next((i for i in images if i.split("@")[0].rsplit("/", 1)[-1].split(":")[0] == svc), images[0] if images else "")
        version = image_tag(image)
        rev = str(a.get("revision") or "")
        rows.append(Obs(env, svc, version, image, rev, None, None, str(a.get("health") or ""), str(a.get("sync") or "")))
        for h in a.get("history") or []:
            if not version or not rev or str(h.get("revision") or "") != rev:
                continue
            ref = f"argocd:{a.get('name')}:{h.get('id')}:{rev[:12]}"
            if ref in known:
                continue
            known.add(ref)
            db.add(DiDeployment(tenant_id=tenant_id, project_id=project_id, environment=env, service=svc, version=version[:80], status="succeeded",
                                build_ref=ref, source="argocd", commit_sha=rev[:64], artifact=image[:300] or None,
                                deployed_at=oc.parse_time(h.get("deployed_at")) or I.now(), created_by="argocd"))
            deployed += 1
    counts = record(db, tenant_id, project_id, actor, "argocd", rows, set(), mock)
    counts["deployments"] = deployed
    notes = [f"No environment fits the application(s) {', '.join(unmapped[:10])}: add environments=namespace=environment, e.g. learning-qa=qa."] if unmapped else []
    return {"summary": _summary("Argo CD", counts, f" {deployed} deployment(s) recorded from its history."), "counts": counts, "notes": notes}


connectors.register_kind(connectors.Kind(
    kind="kubernetes", title="Kubernetes", tool="k8s.workloads", needs=("namespaces",), brings="service versions", integration="kubernetes",
    args=_k8s_args, count=lambda d: len(d.get("workloads") or []), apply=_k8s_apply,
    hint="The version of each service running in each environment: the Deployments and StatefulSets of the namespaces named (image tag or "
         "app.kubernetes.io/version, replicas ready, health). Uses the server's Kubernetes token and CA file; read only.",
    fields={"namespaces": "environment=namespace, comma separated, e.g. dev=learning-dev, qa=learning-qa, production=learning-prod",
            "label_selector": "only workloads with these labels, e.g. team=learning (optional)"}))

connectors.register_kind(connectors.Kind(
    kind="argocd", title="Argo CD", tool="argocd.applications", needs=(), brings="service versions", integration="argocd",
    args=lambda cfg: {k: cfg[k] for k in ("project", "selector") if cfg.get(k)}, count=lambda d: len(d.get("applications") or []), apply=_argo_apply,
    hint="Argo CD applications: the version, Git revision, sync status and health of each service per environment, and the deployments of "
         "the revision synced now. Uses the server's Argo CD token; read only: nothing is synced.",
    fields={"project": "Argo CD project (optional)", "selector": "label selector of the applications (optional)",
            "environments": "namespace=environment, comma separated, when the namespace does not say it, e.g. learning-qa=qa (optional)"}))


# ------------------------------------------------------------------ the matrix

@dataclass
class Cell:
    version: str
    source: str                    # kubernetes | argocd | manual | deployment
    at: datetime | None
    state: str                     # running | recorded | stale | gone
    health: str = ""
    sync: str = ""
    ready: int | None = None
    desired: int | None = None
    image: str = ""
    revision: str = ""
    ref: str = ""

    def where(self, now: datetime) -> str:
        age = I.hours_between(self.at, now) if self.at else None
        when = f" {age:g} h ago" if age is not None and self.source in OBSERVED else f" {oc.aware(self.at):%Y-%m-%d}" if self.at else ""
        word = {"running": "", "recorded": "", "stale": ", stale", "gone": ", no longer running"}[self.state]
        return f"{LABEL[self.source]}{when}{word}"

    def text(self) -> str:
        bits = [self.version or "?"]
        if self.state == "gone":
            bits = [f"not running (was {self.version or '?'})"]
        bits.append(LABEL[self.source])
        if self.state == "stale":
            bits.append("stale")
        if self.health in ("degraded", "progressing") and self.state != "gone":
            bits.append(self.health + (f" {self.ready}/{self.desired}" if self.desired else ""))
        if self.sync == "out_of_sync":
            bits.append("out of sync")
        return " · ".join(bits)


@dataclass
class Data:
    envs: list[oc.Env]
    services: list[str]
    obs: list[DiServiceVersion]
    deps: list[DiDeployment]
    cells: dict[tuple[str, str], Cell]
    had: dict[tuple[str, str], set[str]]
    first: dict[str, dict[str, datetime]]                  # service → version → first successful deployment anywhere
    arrived: dict[tuple[str, str, str], datetime]          # (environment, service, version) → first successful deployment there
    hours: int
    now: datetime


def gather(db: Session, tenant_id: str, project_id: str, service: str = "") -> Data:
    """Everything the matrix needs, read once: environments in promotion order, observations, deployments with a service, the cells."""
    now = oc.aware(I.now())
    hours = int(config.value(db, tenant_id, project_id, "environments.observation_hours"))
    envs = oc.environments(db, tenant_id, project_id)
    obs = list(db.scalars(select(DiServiceVersion).where(DiServiceVersion.project_id == project_id)))
    deps = list(db.scalars(select(DiDeployment).where(DiDeployment.project_id == project_id, DiDeployment.service.is_not(None), DiDeployment.service != "")
                           .order_by(DiDeployment.deployed_at, DiDeployment.id)))
    if service:
        s = service.lower()
        obs = [o for o in obs if o.service.lower() == s]
        deps = [d for d in deps if (d.service or "").lower() == s]
    services = sorted({o.service for o in obs} | {d.service for d in deps if d.service}, key=str.lower)
    had: dict[tuple[str, str], set[str]] = defaultdict(set)
    first: dict[str, dict[str, datetime]] = defaultdict(dict)
    arrived: dict[tuple[str, str, str], datetime] = {}
    for d in deps:
        if d.status == "succeeded" and d.version:
            had[(d.environment, d.service)].add(d.version)
            first[d.service].setdefault(d.version, oc.aware(d.deployed_at))
            arrived.setdefault((d.environment, d.service, d.version), oc.aware(d.deployed_at))
    seen_first: dict[tuple[str, str], datetime] = {}
    for o in obs:
        if o.version and o.health != "missing":
            had[(o.environment, o.service)].add(o.version)
            t = oc.aware(o.observed_at)
            k = (o.service, o.version)
            seen_first[k] = min(seen_first.get(k, t), t)
    for (svc, ver), t in seen_first.items():          # a version never deployed through a record: when it was first observed
        first[svc].setdefault(ver, t)
    by: dict[tuple[str, str], list[DiServiceVersion]] = defaultdict(list)
    for o in obs:
        by[(o.environment, o.service)].append(o)
    last_dep: dict[tuple[str, str], DiDeployment] = {}
    for d in deps:
        if d.status == "succeeded":
            last_dep[(d.environment, d.service)] = d
    cells = {}
    for e in envs:
        for s in services:
            c = pick(by.get((e.name, s), []), last_dep.get((e.name, s)), hours, now)
            if c is not None:
                cells[(e.name, s)] = c
    return Data(envs, services, obs, deps, cells, had, first, arrived, hours, now)


def _cell(o: DiServiceVersion, state: str) -> Cell:
    return Cell(o.version, o.source, oc.aware(o.observed_at), state, o.health, o.sync_status, o.replicas_ready, o.replicas_desired, o.image, o.revision,
                f"service_version:{o.id}")


def pick(mine: list[DiServiceVersion], dep: DiDeployment | None, hours: int, now: datetime) -> Cell | None:
    """The cell of one environment and service (the order of the module's text): fresh Kubernetes, fresh Argo CD, the newer of by hand and
    the latest successful deployment, a stale observation. Sync status comes from a fresh Argo CD row whatever the cell's source."""
    fresh = [o for o in mine if o.source in OBSERVED and (now - oc.aware(o.observed_at)) <= timedelta(hours=hours)]
    argo = next((o for o in fresh if o.source == "argocd"), None)
    sync = argo.sync_status if argo else ""
    running = sorted((o for o in fresh if o.health != "missing"), key=lambda o: OBSERVED.index(o.source))
    if running:
        c = _cell(running[0], "running")
        c.sync = sync or c.sync
        return c
    gone = [o for o in fresh if o.health == "missing"]
    if gone and not (dep and oc.aware(dep.deployed_at) > oc.aware(gone[0].observed_at)):
        return _cell(gone[0], "gone")
    manual = max((o for o in mine if o.source == "manual"), key=lambda o: oc.aware(o.observed_at), default=None)
    if manual or dep:
        if manual and (dep is None or oc.aware(manual.observed_at) >= oc.aware(dep.deployed_at)):
            return _cell(manual, "recorded")
        return Cell(dep.version, "deployment", oc.aware(dep.deployed_at), "recorded", sync=sync, image=dep.artifact or "", revision=dep.commit_sha or "",
                    ref=f"deployment:{dep.id}")
    stale = max((o for o in mine if o.source in OBSERVED and o.health != "missing"), key=lambda o: oc.aware(o.observed_at), default=None)
    return _cell(stale, "stale") if stale else None


# ------------------------------------------------------------------ the insight

class Params(BaseModel):
    service: str = Field(default="", max_length=120)          # one service; empty: all


def _approved_release(db: Session, project_id: str) -> tuple[DiPeriod, datetime] | None:
    """The latest release whose UAT sign-offs (at least one) are all approved, with the time of the last approval."""
    got: dict[str, list[DiUatSignoff]] = defaultdict(list)
    for s in db.scalars(select(DiUatSignoff).where(DiUatSignoff.project_id == project_id)):
        got[s.release_id].append(s)
    best = None
    for rid, ss in got.items():
        if ss and all(s.status == "approved" for s in ss):
            at = max((oc.aware(s.decided_at) for s in ss if s.decided_at), default=None)
            if at and (best is None or at > best[1]):
                rel = db.get(DiPeriod, rid)
                if rel is not None:
                    best = (rel, at)
    return best


def _first_of(envs: list[oc.Env], kind: str) -> oc.Env | None:
    return next((e for e in envs if e.kind == kind), None)


def plain_words(svc: str, envs: list[oc.Env], cells: dict[tuple[str, str], Cell]) -> str | None:
    """'QA is testing 2.0.3 while UAT has 2.1.0 and production has 2.0.3', when the QA, UAT and production versions of a service differ."""
    parts = []
    for kind in ("qa", "uat", "production"):
        e = _first_of(envs, kind)
        if e is not None:
            c = cells.get((e.name, svc))
            parts.append((kind, c.version if c and c.state != "gone" and c.version else None))
    if len(parts) < 2 or len({v for _, v in parts}) < 2:
        return None
    say = lambda v: v or "nothing"  # noqa: E731
    groups: list[tuple[str | None, list[str]]] = []      # neighbours on the same version together: "QA and UAT have 2.4.0"
    for k, v in parts:
        if groups and groups[-1][0] == v:
            groups[-1][1].append(k)
        else:
            groups.append((v, [k]))

    def clause(v: str | None, kinds: list[str], first: bool) -> str:
        names = " and ".join(KIND_WORD[k] for k in kinds)
        if first and kinds == ["qa"]:
            return f"QA is testing {say(v)}"
        return f"{names} {'has' if len(kinds) == 1 else 'have'} {say(v)}"
    head, *rest = groups
    return f"{svc}: {clause(*head, True)} while " + " and ".join(clause(v, ks, False) for v, ks in rest) + "."


def _test_rows(db: Session, project_id: str, d: Data) -> tuple[list[dict], list[str]]:
    """Stale test results (see the module's text). Returns the rows and notes about missing data."""
    rows, notes = [], []
    suites = {s.id: s for s in db.scalars(select(DiTestSuite).where(DiTestSuite.project_id == project_id))}
    jobs = list(db.scalars(select(DiTestJob).where(DiTestJob.project_id == project_id, DiTestJob.status.in_(("passed", "failed", "error")))))
    latest: dict[str, DiTestJob] = {}
    for j in sorted(jobs, key=lambda j: oc.aware(j.finished_at or j.requested_at)):
        latest[j.environment] = j
    done: set[tuple[str, str]] = set()
    no_version = 0
    for env, j in latest.items():
        if not j.version:
            no_version += 1
            continue
        suite = suites.get(j.suite_id)
        text = f"{suite.name} {suite.target}".lower() if suite else ""
        named = [s for s in d.services if re.search(rf"(?<![a-z0-9]){re.escape(s.lower())}(?![a-z0-9])", text)]
        mine = named or [s for s in d.services if j.version in d.had.get((env, s), set())]
        for s in mine:
            c = d.cells.get((env, s))
            if c is None or not c.version or c.state == "gone":
                continue
            done.add((env, s))
            if c.version != j.version:
                rows.append({"environment": env, "service": s, "running": c.version, "tested": j.version, "tested_at": oc.iso(j.finished_at or j.requested_at),
                             "suite": suite.name if suite else "", "basis": "test job version" + (" (suite names the service)" if named else ""),
                             "_ref": f"test_job:{j.id}", "_kind": "job"})
    if no_version:
        notes.append(f"{no_version} environment(s) have a latest test job without a version, so it cannot be compared with what runs there.")
    runs = dict(db.execute(select(DiTestRun.environment, func.max(DiTestRun.executed_on)).where(DiTestRun.project_id == project_id)
                           .group_by(DiTestRun.environment)).all())
    for env, day in runs.items():
        if env in latest and latest[env].version:
            continue
        for s in d.services:
            c = d.cells.get((env, s))
            if (env, s) in done or c is None or not c.version or c.state == "gone":
                continue
            since = d.arrived.get((env, s, c.version))
            if since and day and day < since.date():
                rows.append({"environment": env, "service": s, "running": c.version, "tested": f"run on {day}", "tested_at": day.isoformat(), "suite": "",
                             "basis": f"test run date: before {c.version} arrived on {since:%Y-%m-%d}", "_ref": "", "_kind": "run"})
    if not latest and not runs:
        notes.append("No test jobs or test runs are recorded, so it cannot be said which version the tests ran against.")
    elif runs and not latest:
        notes.append("Test runs record no version; they are compared by date with the first deployment of the running version.")
    return rows, notes


def compute(ctx: I.Ctx, p: Params) -> I.Report:
    db, pid = ctx.db, ctx.project_id
    d = gather(db, ctx.tenant_id, pid, p.service.strip())
    envs, services, cells, now = d.envs, d.services, d.cells, d.now
    names = [e.name for e in envs]
    findings: list[I.Note] = []
    proposals: list[Proposal] = []

    # the matrix
    matrix = []
    for s in services:
        row = {"service": s}
        for i, e in enumerate(envs):
            c = cells.get((e.name, s))
            row[f"e{i}"] = c.text() if c else None
        matrix.append(row)
    detail = [{"service": s, "environment": e.name, "version": c.version if c.state != "gone" else None, "from": c.where(now), "health": c.health or None,
               "replicas": f"{c.ready}/{c.desired}" if c.desired is not None else None, "sync": (c.sync or "").replace("_", " ") or None,
               "image": c.image or None, "revision": (c.revision or "")[:12] or None}
              for s in services for e in envs if (c := cells.get((e.name, s)))]

    # skipped testing and other order problems
    mism, skipped = [], []
    for s in services:
        present = [(e, cells[(e.name, s)]) for e in envs if (e.name, s) in cells and cells[(e.name, s)].version and cells[(e.name, s)].state != "gone"]
        for (pe, pc), (e, c) in zip(present, present[1:]):
            cmp, basis = compare(c.version, pc.version, d.first.get(s, {}))
            never = c.version not in d.had.get((pe.name, s), set())
            if cmp == 0:
                continue
            if (cmp == 1 or (cmp is None and never)) and pe.kind in TESTING and never:
                verdict, sev = "skipped testing", "problem"
                why = f"{e.name} runs {s} {c.version}, which {pe.name} never had ({pe.name} runs {pc.version})"
                skipped.append((s, e, c, pe, pc, basis))
                findings.append(I.Note(statement=f"{why}: it was not tested in {pe.name} first ({basis}).", severity="problem", ref=c.ref, ref_text=f"{e.name} {s}"))
            elif cmp == 1 and pe.kind in TESTING:
                verdict, sev = f"ahead of {pe.name} (which had it before)", "warning"
                findings.append(I.Note(statement=f"{e.name} runs {s} {c.version}, newer than {pe.name}'s {pc.version}; {pe.name} had {c.version} before "
                                                 "but runs an older version now.", severity="warning", ref=c.ref, ref_text=f"{e.name} {s}"))
            elif cmp == 1:
                verdict, sev = f"ahead of {pe.name}", "info"
            elif cmp == -1:
                verdict, sev = f"behind {pe.name} (waiting for promotion)", "info"
            else:
                verdict, sev = "differs, order unknown", "info"
            mism.append({"service": s, "environment": e.name, "version": c.version, "earlier": pe.name, "earlier_version": pc.version,
                         "verdict": verdict, "severity": sev, "basis": basis})

    # production behind after an approved release
    approved = _approved_release(db, pid)
    prod = _first_of(envs, "production")
    ref_env = _first_of(envs, "staging") or _first_of(envs, "uat")
    late = []
    if approved and prod and ref_env:
        rel, at = approved
        for s in services:
            pc, rc = cells.get((prod.name, s)), cells.get((ref_env.name, s))
            if rc and rc.version and rc.state != "gone" and (pc is None or pc.state == "gone" or pc.version != rc.version):
                cmp, basis = compare(rc.version, pc.version, d.first.get(s, {})) if pc and pc.version and pc.state != "gone" else (1, "not in production")
                if cmp == -1:
                    continue
                late.append((s, rc.version, pc.version if pc and pc.state != "gone" else None))
                findings.append(I.Note(statement=f"{prod.name} runs {s} {pc.version if pc and pc.state != 'gone' else 'nothing'} while {ref_env.name} has {rc.version}, "
                                                 f"and release {rel.name} was approved on {at:%Y-%m-%d}.", severity="warning", ref=rc.ref, ref_text=f"{ref_env.name} {s}"))

    # in plain words
    plain = []
    for s in services:
        t = plain_words(s, envs, cells)
        if t:
            plain.append({"service": s, "statement": t})
            findings.append(I.Note(statement=t, severity="info"))

    # tests against another version
    tests, test_notes = _test_rows(db, pid, d)
    for r in tests:
        did = f"ran against {r['service']} {r['tested']}" if r["_kind"] == "job" else f"{r['tested'].replace('run on', 'ran on')}, before {r['running']} arrived"
        findings.append(I.Note(statement=f"The latest tests in {r['environment']} {did}; {r['environment']} now runs {r['service']} {r['running']}: "
                                         f"their results are stale for {r['service']}.", severity="warning", ref=r["_ref"], ref_text=r["suite"]))

    # recorded vs running
    drift = []
    last_dep: dict[tuple[str, str], DiDeployment] = {}
    for x in d.deps:
        if x.status == "succeeded":
            last_dep[(x.environment, x.service)] = x
    fresh_argo = {(o.environment, o.service): o for o in d.obs if o.source == "argocd" and o.health != "missing"
                  and now - oc.aware(o.observed_at) <= timedelta(hours=d.hours)}
    for (env, s), c in cells.items():
        if c.state != "running":
            continue
        rec = last_dep.get((env, s))
        if rec and rec.version and rec.version != c.version:
            drift.append({"environment": env, "service": s, "recorded": rec.version, "recorded_at": oc.iso(rec.deployed_at),
                          "recorded_by": LABEL.get(rec.source, rec.source), "running": c.version, "running_from": c.where(now)})
            findings.append(I.Note(statement=f"The latest deployment of {s} to {env} says {rec.version} ({oc.iso(rec.deployed_at)}), but "
                                             f"{LABEL[c.source]} reports {c.version} running.", severity="warning", ref=f"deployment:{rec.id}", ref_text=f"{env} {s}"))
        a = fresh_argo.get((env, s))
        if c.source == "kubernetes" and a and a.version and a.version != c.version:
            drift.append({"environment": env, "service": s, "recorded": a.version, "recorded_at": oc.iso(a.observed_at), "recorded_by": "Argo CD",
                          "running": c.version, "running_from": c.where(now)})
            findings.append(I.Note(statement=f"Argo CD expects {s} {a.version} in {env}, but Kubernetes runs {c.version} (a sync in progress, or a change made by hand).",
                                   severity="warning", ref=f"service_version:{a.id}", ref_text=f"{env} {s}"))

    # unhealthy or out of sync, missing, stale observations
    unhealthy: dict[tuple[str, str], dict] = {}
    stale_obs = []
    for o in d.obs:
        if o.source not in OBSERVED:
            continue
        age = I.hours_between(o.observed_at, now)
        if age is not None and age > d.hours:
            stale_obs.append({"environment": o.environment, "service": o.service, "source": LABEL[o.source], "version": o.version,
                              "last_seen": oc.iso(o.observed_at), "hours": age})
            continue
        bad = o.health in ("degraded", "progressing") or o.sync_status == "out_of_sync"
        if bad:
            u = unhealthy.setdefault((o.environment, o.service), {"environment": o.environment, "service": o.service, "health": "", "replicas": None,
                                                                  "sync": None, "sources": [], "_ref": f"service_version:{o.id}"})
            if o.health in ("degraded", "progressing") and not u["health"]:
                u["health"] = o.health
            if o.replicas_desired is not None and o.health in ("degraded", "progressing"):
                u["replicas"] = f"{o.replicas_ready}/{o.replicas_desired}"
            if o.sync_status == "out_of_sync":
                u["sync"] = "out of sync"
            u["sources"].append(LABEL[o.source])
    health_rows = sorted(unhealthy.values(), key=lambda r: (names.index(r["environment"]) if r["environment"] in names else 99, r["service"]))
    for u in health_rows:
        bits = []
        if u["health"]:
            bits.append(u["health"] + (f" ({u['replicas']} ready)" if u["replicas"] else ""))
        if u["sync"]:
            bits.append(u["sync"])
        what = " and ".join(bits)
        findings.append(I.Note(statement=f"{u['service']} in {u['environment']} is {what} ({', '.join(u['sources'])}).",
                               severity="problem" if u["health"] == "degraded" else "warning", ref=u["_ref"], ref_text=f"{u['environment']} {u['service']}"))
    missing = []
    for e in envs:
        if not any((e.name, s) in cells and cells[(e.name, s)].state != "gone" for s in services):
            continue                                   # an environment without any data: nothing to say it misses
        for s in services:
            c = cells.get((e.name, s))
            if c is None or c.state == "gone":
                elsewhere = [f"{x.name} {cells[(x.name, s)].version}" for x in envs if (x.name, s) in cells and cells[(x.name, s)].state != "gone"]
                if elsewhere:
                    missing.append({"environment": e.name, "service": s, "state": "no longer running" if c else "never seen", "elsewhere": elsewhere})
                    findings.append(I.Note(statement=f"{s} is not running in {e.name}" + (f" (Kubernetes no longer reports it; it was {c.version})" if c else "")
                                                     + f", while other services run there; it runs in {', '.join(elsewhere[:3])}.",
                                           severity="warning" if e.kind in ("production", "staging", "uat") else "info"))
    for r in stale_obs:
        findings.append(I.Note(statement=f"{r['source']} has not reported {r['service']} in {r['environment']} for {r['hours']:g} hours "
                                         f"(current for {d.hours}): pull the connector again.", severity="info"))

    # proposals (advice only)
    for s, e, c, pe, pc, basis in skipped:
        proposals.append(Proposal(action="advice", risk="medium", title=f"Deploy {s} {c.version} to {pe.name} before {e.name} tests it",
                                  summary=f"{e.name} runs {s} {c.version}, which {pe.name} never had ({pe.name} runs {pc.version}). Deploy and test it in "
                                          f"{pe.name}, or record why it skipped {pe.name}. Nothing is deployed from here.",
                                  payload={"service": s, "version": c.version, "environment": pe.name, "ahead": e.name, "basis": basis},
                                  evidence=[Evidence(ref=c.ref, text=f"{e.name} {s} {c.version}"), Evidence(ref=pc.ref, text=f"{pe.name} {s} {pc.version}")]))
    by_env: dict[str, list[dict]] = defaultdict(list)
    for r in tests:
        by_env[r["environment"]].append(r)
    for env, rs in by_env.items():
        jobs_ = [r for r in rs if r["_kind"] == "job"]
        title = (f"Re-run {env} tests: they ran against " + ", ".join(r["tested"] for r in jobs_[:3]) + f", {env} now runs " + ", ".join(r["running"] for r in jobs_[:3])
                 if jobs_ else f"Re-run {env} tests: they ran {rs[0]['tested'].replace('run on', 'on')}, before " + ", ".join(f"{r['service']} {r['running']}" for r in rs[:3]) + " arrived")
        proposals.append(Proposal(action="advice", risk="low", title=title,
                                  summary="; ".join(f"{r['service']}: tested {r['tested']}, running {r['running']}" for r in rs[:10])
                                          + ". Their results do not cover what runs now.",
                                  payload={"environment": env, "services": [{k: r[k] for k in ("service", "tested", "running")} for r in rs]},
                                  evidence=[Evidence(ref=r["_ref"], text=f"{r['service']} {r['tested']}") for r in rs[:10] if r["_ref"]]))
    if health_rows:
        proposals.append(Proposal(action="advice", risk="low", title=f"Look at {len(health_rows)} unhealthy or out-of-sync workload(s)",
                                  summary="; ".join(f"{u['service']} in {u['environment']}: {u['health'] or ''}{' ' + u['replicas'] if u['replicas'] else ''}"
                                                    f"{' ' + u['sync'] if u['sync'] else ''}".strip() for u in health_rows[:10])
                                          + ". Ask the owners to check them; nothing is synced, scaled or restarted from here.",
                                  payload={"workloads": [{k: v for k, v in u.items() if not k.startswith("_")} for u in health_rows]},
                                  evidence=[Evidence(ref=u["_ref"], text=f"{u['environment']} {u['service']}") for u in health_rows[:10]]))
    if late and approved:
        rel, at = approved
        proposals.append(Proposal(action="advice", risk="medium", title=f"Bring {prod.name} up to {ref_env.name} for release {rel.name}",
                                  summary="; ".join(f"{s}: {ref_env.name} {v}, {prod.name} {pv or 'nothing'}" for s, v, pv in late[:10])
                                          + f". The release was approved on {at:%Y-%m-%d}: deploy, or record why production waits.",
                                  payload={"release": rel.name, "services": [{"service": s, "version": v, "production": pv} for s, v, pv in late]},
                                  evidence=[Evidence(ref=f"period:{rel.id}", text=rel.name)]))

    # tiles
    n_cells = len(services) * len(envs)
    known = sum(1 for c in cells.values() if c.state != "gone" and c.version)
    tiles = [
        I.Tile(key="services", label="Services", value=len(services), formula="services named by Kubernetes, Argo CD, records by hand or deployments with a service"),
        I.Tile(key="environments", label="Environments", value=len(envs), formula="the project's environments in promotion order (Environment management)"),
        I.Tile(key="coverage", label="Versions known", value=I.ratio(known, n_cells), format="pct", hint=f"{known} of {n_cells} cells",
               formula="cells with a version ÷ (services × environments)", inputs={"known": known, "cells": n_cells}),
        I.Tile(key="skipped", label="Skipped testing", value=len(skipped), tone="bad" if skipped else "good",
               formula="services where a later environment runs a version newer than the testing stage (QA, UAT, staging) before it, which that stage never had"),
        I.Tile(key="differ", label="QA, UAT and production differ", value=len(plain), tone="warn" if plain else "good",
               formula="services whose QA, UAT and production versions are not all the same"),
        I.Tile(key="stale_tests", label="Stale test results", value=len(tests), tone="warn" if tests else "good",
               formula="environment + service whose latest test job ran against another version than runs now (or whose latest test run predates it)"),
        I.Tile(key="drift", label="Recorded vs running", value=len(drift), tone="warn" if drift else "good",
               formula="environment + service where the latest successful deployment (or Argo CD) names another version than Kubernetes/Argo CD reports running"),
        I.Tile(key="unhealthy", label="Unhealthy or out of sync", value=len(health_rows), tone="bad" if any(u["health"] == "degraded" for u in health_rows) else "warn" if health_rows else "good",
               formula="current observations with health degraded or progressing, or Argo CD sync OutOfSync"),
        I.Tile(key="missing", label="Missing from an environment", value=len(missing), tone="warn" if missing else "good",
               formula="services not running in an environment where other services run, while they run elsewhere"),
        I.Tile(key="stale_observations", label="Stale observations", value=len(stale_obs), tone="warn" if stale_obs else "",
               formula=f"Kubernetes/Argo CD rows not refreshed for more than {d.hours} h (setting environments.observation_hours)", inputs={"hours": d.hours}),
    ]

    sections = [
        I.Section(key="matrix", title="Service versions per environment",
                  description="Rows: services; columns: environments in promotion order. Each cell: the version, where it comes from (Kubernetes or Argo CD "
                              f"when observed within {d.hours} h, else by hand or the latest deployment, else a stale observation) and any trouble.",
                  columns=[C(key="service", label="Service")] + [C(key=f"e{i}", label=e.name) for i, e in enumerate(envs)],
                  rows=matrix, empty="No service versions are recorded: pull the Kubernetes or Argo CD connector, record deployments with a service, or record a version by hand.",
                  ask=r"\b(service versions?|microservice|matrix|which version|what version|versions? (of|per|for))\b"),
        I.Section(key="plain", title="QA, UAT and production in plain words",
                  columns=[C(key="service", label="Service"), C(key="statement", label="What runs where")], rows=plain,
                  empty="QA, UAT and production run the same version of every service.", ask=r"\b(qa is testing|testing|while|same version|different version)\b"),
        I.Section(key="mismatches", title="Order of versions along the promotion path",
                  description="Each environment against the one before it that runs the service. Skipped testing: newer than a testing stage that never had it.",
                  columns=[C(key="service", label="Service"), C(key="environment", label="Environment"), C(key="version", label="Version"),
                           C(key="earlier", label="Before it"), C(key="earlier_version", label="Its version"), C(key="verdict", label="Verdict"),
                           C(key="severity", label="Severity", format="status"), C(key="basis", label="Compared by")],
                  rows=sorted(mism, key=lambda r: ({"problem": 0, "warning": 1, "info": 2}[r["severity"]], r["service"])),
                  empty="Every environment runs the same version as the one before it.", ask=r"\b(skip\w*|ahead|mismatch\w*|newer|order|promotion path)\b"),
        I.Section(key="tests", title="Tests against another version",
                  columns=[C(key="environment", label="Environment"), C(key="service", label="Service"), C(key="running", label="Running"),
                           C(key="tested", label="Tested"), C(key="tested_at", label="Tested at", format="datetime"), C(key="suite", label="Suite"),
                           C(key="basis", label="Compared by")],
                  rows=[{k: v for k, v in r.items() if not k.startswith("_")} for r in tests], empty="No stale test results were found.",
                  ask=r"\btests?\b.*\b(stale|wrong|old\w*|different|against)\b|\bstale (test|results?)\b|\bre-?run\b"),
        I.Section(key="drift", title="Recorded vs running",
                  columns=[C(key="environment", label="Environment"), C(key="service", label="Service"), C(key="recorded", label="Recorded"),
                           C(key="recorded_by", label="Recorded by"), C(key="recorded_at", label="Recorded at", format="datetime"),
                           C(key="running", label="Running"), C(key="running_from", label="Reported by")],
                  rows=drift, empty="What is recorded matches what runs.", ask=r"\b(recorded|running)\b.*\b(drift|differ\w*|disagree|match)\b"),
        I.Section(key="health", title="Unhealthy or out-of-sync workloads",
                  columns=[C(key="environment", label="Environment"), C(key="service", label="Service"), C(key="health", label="Health", format="status"),
                           C(key="replicas", label="Ready"), C(key="sync", label="Sync", format="status"), C(key="sources", label="Reported by", format="list")],
                  rows=[{k: v for k, v in u.items() if not k.startswith("_")} for u in health_rows], empty="Every observed workload is healthy and in sync.",
                  ask=r"\b(unhealthy|degraded|out of sync|replicas?|health\w*|argo ?cd|kubernetes|k8s)\b"),
        I.Section(key="missing", title="Services missing from an environment",
                  columns=[C(key="environment", label="Environment"), C(key="service", label="Service"), C(key="state", label="State"),
                           C(key="elsewhere", label="Runs in", format="list")],
                  rows=missing, empty="No service is missing from an environment where the others run.", ask=r"\bmissing\b|\bnot (deployed|running)\b"),
        I.Section(key="stale_observations", title="Stale observations",
                  columns=[C(key="environment", label="Environment"), C(key="service", label="Service"), C(key="source", label="Source"),
                           C(key="version", label="Version"), C(key="last_seen", label="Last seen", format="datetime"), C(key="hours", label="Hours ago", format="hours")],
                  rows=stale_obs, empty="Every observation is current.", ask=r"\b(stale|not seen|observ\w*)\b"),
        I.Section(key="cells", title="Where each version comes from",
                  columns=[C(key="service", label="Service"), C(key="environment", label="Environment"), C(key="version", label="Version"),
                           C(key="from", label="From"), C(key="health", label="Health", format="status"), C(key="replicas", label="Ready"),
                           C(key="sync", label="Sync", format="status"), C(key="image", label="Image"), C(key="revision", label="Revision")],
                  rows=detail, empty="No versions are known.", ask=r"\b(comes? from|image|revision|source)\b"),
    ]

    notes = ["Read only: nothing is deployed, synced, scaled, restarted or rolled back from here; advice goes to Decisions.",
             f"Versions are compared as semantic versions where both look like 1.2 or 1.2.3 (1.10.0 is newer than 1.9.2); otherwise by the date each "
             f"was first deployed successfully. A cell is current when Kubernetes or Argo CD reported it within {d.hours} h (environments.observation_hours)."]
    if not any(o.source in OBSERVED for o in d.obs):
        notes.append("Kubernetes and Argo CD have reported nothing: add the connector Kubernetes (namespaces: environment=namespace) or Argo CD "
                     "under Import → Connectors, so the matrix shows what actually runs, not only what was deployed.")
    if not d.deps:
        notes.append("No deployment names a service: record deployments with a service (or pull Argo CD) to compare recorded with running versions.")
    unknown = sorted({o.environment for o in d.obs} | {x.environment for x in d.deps} - set(names))
    if unknown:
        notes.append(f"Records name environments that are not in the project's list: {', '.join(unknown)}.")
    if p.service and not services:
        notes.append(f"Nothing is recorded for the service {p.service}.")
    notes += test_notes
    if not approved:
        notes.append("No release has all its UAT sign-offs approved, so production is not checked against an approved release.")

    records = len(d.obs) + len(d.deps)
    summary = (f"{len(services)} service(s) in {len(envs)} environment(s): {len(skipped)} skipped testing, {len(plain)} with QA, UAT and production "
               f"on different versions, {len(tests)} stale test result(s), {len(drift)} recorded-vs-running difference(s), {len(health_rows)} unhealthy "
               f"or out of sync, {len(missing)} missing." if records else
               "No service versions are recorded yet: pull Kubernetes or Argo CD, or record deployments with a service.")
    if plain:
        summary += " " + " ".join(r["statement"] for r in plain[:3])
    order = {"problem": 0, "warning": 1, "info": 2}
    findings.sort(key=lambda f: order.get(f.severity, 3))
    return I.Report(summary=summary, scope={"service": p.service or "all", "environments": " → ".join(names)}, tiles=tiles, sections=sections,
                    findings=findings, notes=notes, records=records, proposals=proposals,
                    options={"service": [{"value": s, "label": s} for s in services]} if not p.service else {})


I.register(I.Insight(
    key="service_versions", title="Service versions", module="service_versions", tab="devops", group="environment", order=55,
    description="Environment intelligence: the version of each microservice in each environment (Kubernetes, Argo CD, deployments), "
                "and where QA, UAT and production disagree.",
    Params=Params, compute=compute,
    how=["Takes the environments in promotion order (dev → QA → UAT → staging → production) and every service named by Kubernetes, Argo CD, "
         "a record by hand or a deployment with a service.",
         "Each cell: what Kubernetes, else Argo CD, reported within environments.observation_hours; else the newer of a record by hand and the "
         "latest successful deployment; else the last observation, marked stale.",
         "Walks each service along the promotion path: a later environment running a version newer than a testing stage that never had it is "
         "skipped testing (semantic versions, else first deployment date).",
         "States in plain words where QA, UAT and production differ; checks production against staging after a release's UAT sign-offs are all approved.",
         "Compares the latest test job (its version) or test run (its date) of each environment with what runs there now; the latest deployment "
         "with what runs; and lists unhealthy, out-of-sync, missing and stale observations."],
    runs=["By hand on DevOps and release → Service versions.", "From the assistant: \"is QA testing the same version as UAT?\", \"which version of api runs in qa?\".",
          "After a pull of the Kubernetes or Argo CD connector, in workflows and through MCP (delivery_service_versions)."],
    proposes="Advice: deploy a version to the stage it skipped; re-run tests that ran against another version; look at unhealthy or "
             "out-of-sync workloads; bring production up to an approved release. Nothing is deployed or synced.",
    phrases=(r"\bservice versions?\b", r"\bmicroservice versions?\b", r"\bversions? (of|per|for) (each|every|all|the) (micro)?services?\b",
             r"\b(which|what) versions? of (the )?[\w-]+ (is|are|runs?|running) (running |deployed )?(in|on)\b",
             r"\bis qa testing (the same|a different|another|an older|a newer|the wrong|the right) version\b", r"\bqa is testing\b.*\bwhile\b",
             r"\b(kubernetes|k8s|argo ?cd)\b", r"\bout of sync\b", r"\bskipped (qa|testing|uat)\b",
             r"\btests? (ran|run|were run|was run) against (the )?(wrong|old|older|previous|a different|another) version\b",
             r"\b(uat|staging|production|prod) (is )?ahead of (qa|uat|staging)\b", r"\brecorded (vs\.?|versus|and) running\b",
             r"\bwhat (is )?(actually )?running in (each|every) environment\b"),
    examples=("Is QA testing the same version as UAT?", "Which version of api is running in qa?", "Show the service versions per environment.",
              "Which Argo CD applications are out of sync?", "Did UAT skip testing in QA?", "Did the tests run against the wrong version?"),
    suggestions=("Is QA testing the same version as UAT?", "Show the service versions per environment."), weight=1.35))


# ------------------------------------------------------------------ routes

class ServiceVersionIn(BaseModel):
    environment: str = Field(min_length=1, max_length=40)
    service: str = Field(pattern=SERVICE)
    version: str = Field(min_length=1, max_length=120)
    image: str = Field(default="", max_length=300)


def view(o: DiServiceVersion) -> dict:
    return {"id": o.id, "environment": o.environment, "service": o.service, "version": o.version, "image": o.image, "revision": o.revision,
            "replicas_ready": o.replicas_ready, "replicas_desired": o.replicas_desired, "health": o.health, "sync_status": o.sync_status,
            "source": o.source, "observed_at": oc.iso(o.observed_at)}


@project.post("/service-versions", status_code=201)
def record_service_version(ws_id: str, body: ServiceVersionIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                           actor: str = Depends(get_actor)):
    """Records by hand which version of a service runs in an environment (source manual; one row per environment and service, replaced
    by a later record). Body: environment (one of the project's environments), service, version, image (optional). Returns the record."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "record service versions", "service_versions")
    envs = oc.environments(db, ws.tenant_id, ws.id)
    env = next((e.name for e in envs if e.name.lower() == body.environment.strip().lower()), None)
    if env is None:
        raise HTTPException(422, f"Environment is one of {', '.join(e.name for e in envs)}.")
    record(db, ws.tenant_id, ws.id, actor, "manual", [Obs(env, body.service.strip(), body.version.strip(), body.image.strip())], set(), False)
    o = db.scalar(select(DiServiceVersion).where(DiServiceVersion.project_id == ws.id, DiServiceVersion.environment == env,
                                                 DiServiceVersion.service == body.service.strip(), DiServiceVersion.source == "manual"))
    db.commit()
    return view(o)


@project.get("/service-versions")
def list_service_versions(ws_id: str, service: str = "", db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """The matrix of service versions as JSON: {environments (in promotion order), services, cells: [{environment, service, version, source,
    state (running | recorded | stale | gone), at, health, sync, replicas_ready, replicas_desired, image, revision, text}], observations: [...],
    observation_hours}. service: only that service."""
    ws = _see(db, c, ws_id, "service_versions")
    d = gather(db, ws.tenant_id, ws.id, service[:120].strip())
    cells = [{"environment": e.name, "service": s, "version": x.version, "source": x.source, "state": x.state, "at": oc.iso(x.at), "health": x.health,
              "sync": x.sync, "replicas_ready": x.ready, "replicas_desired": x.desired, "image": x.image, "revision": x.revision, "text": x.text(),
              "from": x.where(d.now)}
             for s in d.services for e in d.envs if (x := d.cells.get((e.name, s)))]
    return {"environments": [{"name": e.name, "kind": e.kind, "position": e.position} for e in d.envs], "services": d.services, "cells": cells,
            "observations": [view(o) for o in sorted(d.obs, key=lambda o: (o.service, o.environment, o.source))], "observation_hours": d.hours}


# ------------------------------------------------------------------ demonstration data

def demo(db: Session, tenant_id: str, project_id: str, actor: str = "demo") -> dict:
    """Adds the Kubernetes and Argo CD demonstration (app/tools/devops_k8s.py) as service versions, deployments with a service (with a
    history, and one deployment that disagrees with what runs: notifications 0.9.0 recorded in UAT, 0.8.5 running), and a QA test job that
    ran against api 1.4.9 while QA now runs 1.5.0. Does nothing when Kubernetes or Argo CD rows exist already. Flushes; the caller commits."""
    from app.tools.devops_k8s import MOCK_NAMESPACE, MOCK_VERSIONS, _mock_applications, _mock_workloads
    if db.scalar(select(DiServiceVersion.id).where(DiServiceVersion.project_id == project_id, DiServiceVersion.source.in_(OBSERVED)).limit(1)):
        return {"added": 0, "note": "The service versions demonstration is there already."}
    envs = oc.environments(db, tenant_id, project_id)
    env_of = {kind: _first_of(envs, kind).name for kind in MOCK_VERSIONS if _first_of(envs, kind)}
    if not env_of:
        return {"added": 0, "note": "The project has no development, QA, UAT, staging or production environment."}
    ns_env = {MOCK_NAMESPACE[k]: e for k, e in env_of.items()}
    data = _mock_workloads({"namespaces": list(ns_env)})
    rows = [Obs(ns_env[w["namespace"]], w["service"], w["version"], w["images"][0], "", w["ready"], w["desired"], w["health"]) for w in data["workloads"]]
    k = record(db, tenant_id, project_id, actor, "kubernetes", rows, set(ns_env.values()), True)
    argo = [Obs(ns_env[a["namespace"]], argo_service(a, ns_env[a["namespace"]]), a["images"][0].rsplit(":", 1)[1], a["images"][0], a["revision"], None, None,
                a["health"], a["sync"]) for a in _mock_applications({})["applications"] if a["namespace"] in ns_env]
    a = record(db, tenant_id, project_id, actor, "argocd", argo, set(), True)
    now = I.now().replace(minute=0, second=0, microsecond=0)
    order = {"dev": 6, "qa": 5, "uat": 4, "staging": 3, "production": 2}
    deps = 0
    history = {("qa", "api"): ["1.4.2", "1.4.9"], ("dev", "api"): ["1.4.9", "1.5.0"], ("production", "api"): ["1.4.0"], ("uat", "api"): ["1.4.1"]}
    for kind, svcs in MOCK_VERSIONS.items():
        if kind not in env_of:
            continue
        for svc, ver in svcs.items():
            past = history.get((kind, svc), [])
            for n, v in enumerate([*past, ver]):
                at = now - timedelta(days=order[kind] + 2 * (len(past) - n), hours=svc.__len__())
                db.add(DiDeployment(tenant_id=tenant_id, project_id=project_id, environment=env_of[kind], service=svc, version=v, status="succeeded",
                                    build_ref=f"demo:{env_of[kind]}:{svc}:{v}", source="demo", artifact=f"registry.example.org/learning/{svc}:{v}",
                                    deployed_at=at, created_by=actor))
                deps += 1
    if "uat" in env_of:                      # recorded, but not what runs
        db.add(DiDeployment(tenant_id=tenant_id, project_id=project_id, environment=env_of["uat"], service="notifications", version="0.9.0", status="succeeded",
                            build_ref=f"demo:{env_of['uat']}:notifications:0.9.0", source="demo", deployed_at=now - timedelta(hours=10), created_by=actor))
        deps += 1
    job = 0
    if "qa" in env_of:
        suite = DiTestSuite(tenant_id=tenant_id, project_id=project_id, name="api regression", tool="github_actions", target="example/learning-api:regression.yml",
                            environment=env_of["qa"], kind="regression", created_by=actor)
        db.add(suite)
        db.flush()
        db.add(DiTestJob(tenant_id=tenant_id, project_id=project_id, suite_id=suite.id, status="passed", environment=env_of["qa"], version="1.4.9",
                         totals={"passed": 120, "failed": 0, "skipped": 2, "total": 122}, mock=True, requested_by=actor,
                         requested_at=now - timedelta(days=6), finished_at=now - timedelta(days=6) + timedelta(minutes=40)))
        job = 1
    db.flush()
    audit(db, "di.service_version.demo", tenant_id=tenant_id, workspace_id=project_id, actor=actor, kubernetes=k["new"], argocd=a["new"], deployments=deps)
    return {"added": k["new"] + a["new"], "kubernetes": k["new"], "argocd": a["new"], "deployments": deps, "test_jobs": job}
