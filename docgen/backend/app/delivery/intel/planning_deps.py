"""Dependency intelligence: which work waits on which, across teams and services, which of those put dates at risk, the longest chains,
the circles and the hubs everything waits on.

Where dependencies come from:
* recorded ones (di_dependencies): "A blocks B" and "B depends on A" both mean B waits on A; "relates" is a link without waiting;
* inferred ones: an item whose title or description names another item's key (DDMD-12) waits on it ("mentions"); a pull request that
  names two or more items links them ("shared change").
Team of a side: the team of its assignee (people of the project). Service of a side: its module, else the services of the pull requests
that name it. Risk of a waiting link whose blocker is open: at risk when the blocker is planned in a later sprint than the dependent, is
due after the dependent starts, has no sprint while the dependent has one, has no assignee or is blocked; otherwise waiting. Done: ok.
"""
from __future__ import annotations

from collections import Counter, defaultdict

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.delivery import insights
from app.delivery.agents.base import Evidence
from app.delivery.insights import Col, Ctx, Insight, Note, Report, Section, Tile
from app.delivery.intel.planning_common import DONE, all_items, people
from app.delivery.models import DiCodeChange, DiDependency, DiPeriod

WAITS = ("blocks", "depends_on", "mentions")
LABEL = {"blocks": "blocks", "depends_on": "depends on", "relates": "relates to", "mentions": "mentions", "shared_change": "shared change"}


class Params(BaseModel):
    period_id: str | None = None
    team: str | None = Field(default=None, max_length=60)


def _links(db, pid: str, items: dict) -> list[dict]:
    """Every dependency as {dependent, blocker, kind, explicit}: the dependent waits on the blocker (for links without waiting: a, b)."""
    out, seen = [], set()
    for d in db.scalars(select(DiDependency).where(DiDependency.project_id == pid)):
        if d.from_item_id not in items or d.to_item_id not in items:
            continue
        dep, blk = (d.to_item_id, d.from_item_id) if d.kind == "blocks" else (d.from_item_id, d.to_item_id)
        out.append({"id": d.id, "dependent": dep, "blocker": blk, "kind": d.kind, "explicit": True, "note": d.note})
        seen.add(frozenset((dep, blk)))
    by_key = {i.key.upper(): i.id for i in items.values()}
    for i in items.values():
        for k in insights.item_keys(i.title, i.description):
            other = by_key.get(k)
            if other and other != i.id and frozenset((i.id, other)) not in seen:
                seen.add(frozenset((i.id, other)))
                out.append({"id": "", "dependent": i.id, "blocker": other, "kind": "mentions", "explicit": False,
                            "note": f"{i.key} names {items[other].key}"})
    return out


def _services(db, pid: str, items: dict) -> tuple[dict[str, set[str]], list[dict], int]:
    by_key = {i.key.upper(): i.id for i in items.values()}
    svc: dict[str, set[str]] = defaultdict(set)
    shared, n = [], 0
    for c in db.scalars(select(DiCodeChange).where(DiCodeChange.project_id == pid, DiCodeChange.kind == "pull_request")):
        n += 1
        ids = [by_key[k.upper()] for k in (c.item_keys or []) if k.upper() in by_key]
        for x in ids:
            svc[x] |= {s for s in (c.services or []) if s}
        for a, b in zip(ids, ids[1:]):
            if a != b:
                shared.append({"id": "", "dependent": a, "blocker": b, "kind": "shared_change", "explicit": False,
                               "note": f"pull request {c.repo}#{c.ref}".replace(" #", " ")})
    return svc, shared, n


def _cycles(edges: dict[str, set[str]]) -> list[list[str]]:
    """Strongly connected parts with more than one item (Tarjan, iterative)."""
    index, low, on, stack, out, n = {}, {}, set(), [], [], [0]
    for root in list(edges):
        if root in index:
            continue
        work = [(root, iter(edges.get(root, ())))]
        index[root] = low[root] = n[0]
        n[0] += 1
        stack.append(root)
        on.add(root)
        while work:
            v, it = work[-1]
            w = next(it, None)
            if w is not None:
                if w not in index:
                    index[w] = low[w] = n[0]
                    n[0] += 1
                    stack.append(w)
                    on.add(w)
                    work.append((w, iter(edges.get(w, ()))))
                elif w in on:
                    low[v] = min(low[v], index[w])
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[v])
            if low[v] == index[v]:
                part = []
                while True:
                    x = stack.pop()
                    on.discard(x)
                    part.append(x)
                    if x == v:
                        break
                if len(part) > 1:
                    out.append(part)
    return out


def _longest(edges: dict[str, set[str]], skip: set[str]) -> list[str]:
    """The longest chain blocker → dependent → … (items inside a circle are left out)."""
    memo: dict[str, list[str]] = {}

    def go(v: str, path: set[str]) -> list[str]:
        if v in memo:
            return memo[v]
        best: list[str] = []
        for w in edges.get(v, ()):
            if w in skip or w in path:
                continue
            c = go(w, path | {w})
            if len(c) > len(best):
                best = c
        memo[v] = [v] + best
        return memo[v]

    best: list[str] = []
    for v in edges:
        if v not in skip:
            c = go(v, {v})
            if len(c) > len(best):
                best = c
    return best


def compute(ctx: Ctx, p: Params) -> Report:
    db, pid = ctx.db, ctx.project_id
    items = all_items(db, pid)
    periods = {x.id: x for x in db.scalars(select(DiPeriod).where(DiPeriod.project_id == pid))}
    if p.period_id and (p.period_id not in periods):
        raise HTTPException(404, "Sprint not found.")
    team_of = {x.person: x.team for x in people(db, pid, active=False)}
    svc_pr, shared, prs = _services(db, pid, items)
    links, pairs = _links(db, pid, items), set()
    for ln in links:
        pairs.add(frozenset((ln["dependent"], ln["blocker"])))
    for ln in shared:
        if (k := frozenset((ln["dependent"], ln["blocker"]))) not in pairs:
            pairs.add(k)
            links.append(ln)

    def team(i) -> str:
        return team_of.get(i.assignee, "") if i.assignee else ""

    def services(i) -> set[str]:
        return {i.module} if i.module else svc_pr.get(i.id, set())

    def start(i):
        per = periods.get(i.period_id or "")
        return i.starts_on or (per.starts_on if per else None)

    rows = []
    for ln in links:
        a, b = items[ln["dependent"]], items[ln["blocker"]]
        ta, tb, sa, sb = team(a), team(b), services(a), services(b)
        reasons: list[str] = []
        if ln["kind"] not in WAITS:
            status = "linked"
        elif b.status in DONE or a.status in DONE:
            status = "ok"
        else:
            pa, pb = periods.get(a.period_id or ""), periods.get(b.period_id or "")
            if b.status == "blocked":
                reasons.append(f"{b.key} is blocked")
            if pa and pb and pa.starts_on and pb.starts_on and pb.starts_on > pa.starts_on:
                reasons.append(f"{b.key} is planned in {pb.name}, after {pa.name}")
            if pa and not pb:
                reasons.append(f"{b.key} is in no sprint")
            if b.due_on and start(a) and b.due_on > start(a):
                reasons.append(f"{b.key} is due {b.due_on.isoformat()}, after {a.key} starts")
            if not b.assignee:
                reasons.append(f"{b.key} has no assignee")
            status = "at risk" if reasons else "waiting"
        rows.append({"id": ln["id"], "dependent_id": a.id, "blocker_id": b.id, "dependent": a.key, "dependent_title": a.title, "blocker": b.key,
                     "blocker_title": b.title, "kind": LABEL[ln["kind"]], "origin": "recorded" if ln["explicit"] else "inferred",
                     "dependent_team": ta or "–", "blocker_team": tb or "–", "dependent_service": ", ".join(sorted(sa)) or "–",
                     "blocker_service": ", ".join(sorted(sb)) or "–", "cross_team": bool(ta and tb and ta != tb),
                     "cross_service": bool(sa and sb and not (sa & sb)), "blocker_status": b.status.replace("_", " "), "status": status,
                     "why": "; ".join(reasons) or ln["note"], "_waits": ln["kind"] in WAITS})
    if p.period_id:
        rows = [r for r in rows if items[r["dependent_id"]].period_id == p.period_id or items[r["blocker_id"]].period_id == p.period_id]
    if p.team:
        t = p.team.strip().lower()
        rows = [r for r in rows if t in (r["dependent_team"].lower(), r["blocker_team"].lower())]

    edges: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        if r["_waits"]:
            edges[r["blocker"]].add(r["dependent"])
    cycles = _cycles(edges)
    in_cycle = {k for c in cycles for k in c}
    open_edges: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        if r["_waits"] and r["status"] != "ok":
            open_edges[r["blocker"]].add(r["dependent"])
    chain = _longest(open_edges, in_cycle)
    chain_len = len(chain) - 1 if len(chain) > 1 else 0

    hubs: dict[str, dict] = {}
    for r in rows:
        if r["_waits"]:
            h = hubs.setdefault(r["blocker"], {"item": r["blocker"], "title": r["blocker_title"], "status": r["blocker_status"],
                                               "team": r["blocker_team"], "dependents": 0, "open": 0})
            h["dependents"] += 1
            h["open"] += r["status"] != "ok"
    svc_hub: Counter = Counter()
    for r in rows:
        if r["cross_service"]:
            for s in r["blocker_service"].split(", "):
                svc_hub[s] += 1
    matrix: dict[tuple[str, str], dict] = {}
    for r in rows:
        k = (r["dependent_team"], r["blocker_team"])
        m = matrix.setdefault(k, {"from_team": k[0], "to_team": k[1], "count": 0, "at_risk": 0})
        m["count"] += 1
        m["at_risk"] += r["status"] == "at risk"

    n = len(rows)
    risk = [r for r in rows if r["status"] == "at risk"]
    xt = sum(r["cross_team"] for r in rows)
    xs = sum(r["cross_service"] for r in rows)
    rep = Report(scope={"sprint": periods[p.period_id].name if p.period_id else "all", "team": p.team or "all"}, records=n,
                 options={"period_id": insights.period_options(db, pid)})
    if not n:
        rep.summary = "No dependencies were found" + (" for this sprint or team." if p.period_id or p.team else ".")
        rep.notes.append("Record dependencies on a work item (Plan → item → Dependencies), name another item's key (DDMD-12) in a description, "
                         "or bring in pull requests (code connectors) that name the items they touch.")
        return rep
    rep.summary = (f"{n} dependencies: {xt} cross-team, {xs} cross-service, {len(risk)} at risk"
                   + (f", {len(cycles)} circular" if cycles else "") + (f". Longest open chain: {' → '.join(chain)}." if chain_len >= 2 else "."))
    rep.tiles = [
        Tile(key="dependencies", label="Dependencies", value=n, hint=f"{sum(r['origin'] == 'inferred' for r in rows)} inferred",
             formula="recorded dependencies + items naming another item's key + pull requests naming two items"),
        Tile(key="cross_team", label="Cross-team", value=xt, formula="both sides have an assignee with a team, and the teams differ"),
        Tile(key="cross_service", label="Cross-service", value=xs, formula="both sides have a module or service, and they have none in common"),
        Tile(key="at_risk", label="At risk", value=len(risk), tone="bad" if risk else "good",
             formula="blocker open and (planned later, due after the dependent starts, in no sprint, no assignee, or blocked)"),
        Tile(key="cycles", label="Circles", value=len(cycles), tone="bad" if cycles else "good", formula="groups of items that wait on each other"),
        Tile(key="longest_chain", label="Longest open chain", value=chain_len, hint=" → ".join(chain) if chain_len else "",
             formula="the most waiting links one after another, among open ones"),
    ]
    cols = [Col(key="dependent", label="Waiting item"), Col(key="blocker", label="Waits on"), Col(key="kind", label="Link"),
            Col(key="origin", label="Origin"), Col(key="dependent_team", label="Team"), Col(key="blocker_team", label="Their team"),
            Col(key="dependent_service", label="Service"), Col(key="blocker_service", label="Their service"),
            Col(key="blocker_status", label="Their status"), Col(key="status", label="Risk", format="status"), Col(key="why", label="Why")]
    order = {"at risk": 0, "waiting": 1, "linked": 2, "ok": 3}
    rows.sort(key=lambda r: (order[r["status"]], not r["cross_team"], r["dependent"]))
    rep.sections = [
        Section(key="dependencies", title="Dependencies", columns=cols, rows=rows, ask=r"at risk|risky|which dependenc|list"),
        Section(key="cross_team", title="Cross-team dependencies", columns=cols, rows=[r for r in rows if r["cross_team"]],
                empty="No dependency crosses teams (or the assignees have no team set).", ask=r"cross[- ]?team|other teams?|between teams"),
        Section(key="cross_service", title="Cross-service dependencies", columns=cols, rows=[r for r in rows if r["cross_service"]],
                empty="No dependency crosses services.", ask=r"cross[- ]?(service|micro\w*)|services?|micro\w*"),
        Section(key="matrix", title="Team to team", description="Rows: the waiting team, then the team it waits on.",
                columns=[Col(key="from_team", label="Team"), Col(key="to_team", label="Waits on team"), Col(key="count", label="Dependencies", format="num"),
                         Col(key="at_risk", label="At risk", format="num")],
                rows=sorted(matrix.values(), key=lambda m: (-m["count"], m["from_team"])), ask=r"\bteam to team|matrix|which teams\b"),
        Section(key="hubs", title="Most depended-on items", columns=[Col(key="item", label="Item"), Col(key="title", label="Title"),
                                                                    Col(key="team", label="Team"), Col(key="status", label="Status"),
                                                                    Col(key="dependents", label="Waiting on it", format="num"),
                                                                    Col(key="open", label="Still open", format="num")],
                rows=sorted(hubs.values(), key=lambda h: (-h["dependents"], h["item"]))[:20], ask=r"hubs?|most depended|bottleneck|critical"),
        Section(key="services", title="Most depended-on services", columns=[Col(key="service", label="Service"), Col(key="count", label="Cross-service dependencies", format="num")],
                rows=[{"service": s, "count": c} for s, c in svc_hub.most_common(20) if s != "–"], empty="No cross-service dependency.",
                ask=r"which services?|micro\w*"),
        Section(key="cycles", title="Circles", columns=[Col(key="items", label="Items that wait on each other", format="list")],
                rows=[{"items": sorted(c)} for c in cycles], empty="No circle.", ask=r"circ\w*|cycles?|loops?"),
    ]
    for r in risk[:20]:
        rep.findings.append(Note(statement=f"{r['dependent']} waits on {r['blocker']}, which is at risk: {r['why']}.", severity="problem",
                                 ref=f"work_item:{r['blocker_id']}", ref_text=r["blocker"]))
    for c in cycles:
        rep.findings.append(Note(statement=f"These items wait on each other: {', '.join(sorted(c))}.", severity="problem"))
    if any(r["dependent_team"] == "–" or r["blocker_team"] == "–" for r in rows):
        rep.notes.append("Some sides have no team: set the team of each person (Team → people) to see cross-team dependencies.")
    if not prs:
        rep.notes.append("No pull requests are recorded, so no dependency is inferred from code and services come from item modules only.")
    for r in rows:
        r.pop("_waits", None)
    if risk:
        rep.proposals.append(insights.Proposal(
            action="advice", title=f"Resolve {len(risk)} dependencies at risk", risk="low",
            summary="Agree with the other team or move the work: " + "; ".join(f"{r['dependent']} waits on {r['blocker']} ({r['why']})" for r in risk[:10]),
            payload={"dependencies": [{"dependent": r["dependent"], "blocker": r["blocker"], "why": r["why"], "teams": [r["dependent_team"], r["blocker_team"]]} for r in risk]},
            evidence=[Evidence(ref=f"work_item:{r['blocker_id']}", text=f"{r['dependent']} waits on {r['blocker']}") for r in risk[:20]]))
    return rep


INSIGHT = insights.register(Insight(
    key="dependency_intelligence", title="Dependency intelligence", module="dependencies", tab="plan", order=20,
    description="Cross-team and cross-service dependencies, chains, circles and the ones that put dates at risk",
    Params=Params, compute=compute,
    how=["Reads the recorded dependencies, and infers more: an item that names another item's key waits on it, and a pull request "
         "naming two items links them.",
         "Finds the team of each side (from its assignee) and its service (its module, else the services of its pull requests).",
         "Marks a link at risk when what it waits on is open and planned later, due after the waiting item starts, in no sprint, "
         "unassigned or blocked.",
         "Finds the longest open chain, circles of items waiting on each other, the items and services most waited on, and a team-to-team count.",
         "Advises on the dependencies at risk."],
    runs=["By hand on Plan → Dependency intelligence", "From the assistant (\"which cross-team dependencies are at risk?\")",
          "As an agent in workflows, for example before sprint planning", "Through MCP as delivery_dependency_intelligence"],
    proposes="Advice: resolve the dependencies at risk with the other team or move the work (a person decides; nothing is changed).",
    phrases=(r"\bcross[- ]?(team|service|micro\s?service)s?\b", r"\b(between|across|other) (teams|services|microservices)\b.*\bdepend",
             r"\bdepend\w*\b.*\b(between|across) (teams|services|microservices)\b", r"\bdependency (chains?|intelligence|map|graph|risks?|hubs?)\b",
             r"\b(circular|cyclic) dependenc\w*", r"\bdependenc\w* (cycles?|circles?|loops?)\b", r"\bmost depended[- ]on\b",
             r"\bdependenc\w*\b.*\bat risk\b", r"\bmicroservices?\b.*\bdepend\w*"),
    examples=("Which cross-team dependencies are at risk?", "Show dependencies between microservices.",
              "Are there circular dependencies in the backlog?", "Which items are most depended on?",
              "Show the dependency chains for the next sprint."),
    suggestions=("Which cross-team dependencies are at risk?",), weight=1.5))
