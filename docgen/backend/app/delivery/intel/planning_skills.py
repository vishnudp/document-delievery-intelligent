"""Resource skill intelligence: does the work of a sprint have people with the skills it needs, and the time?

Skills of a person: their skills on the team list, "python" or "python:4" (level 1 to 5, 3 when not given).
Skills an item needs, the first that gives some: custom["skills"] on the item (a list or "java, spring"); the setting skills.by_module
("payments: java, spring; web: react") for its module or requirement type; else the known skills (somebody's) named in its title or module.
Capacity: the sprint's capacity per person (app/delivery/capacity.period_capacity): free hours = hours − assigned hours; load = assigned ÷ hours.
Match share of a person for an item = needed skills they have ÷ needed skills. Candidates: match share, then the sum of their levels, then free hours.
Single point of knowledge (bus factor 1): a needed skill only one active person has, or a module only one person has logged work on.
"""
from __future__ import annotations

import re
from collections import defaultdict

from pydantic import BaseModel
from sqlalchemy import select

from app.delivery import capacity, config, insights
from app.delivery.agents.base import Evidence
from app.delivery.insights import Col, Ctx, Insight, Note, Report, Section, Tile
from app.delivery.intel.planning_common import DONE, L, all_items, people, pick
from app.delivery.models import DiPeriod, DiWorkItem, DiWorklog

config.register(config.Key("skills.by_module", "Skills each module needs", "str", "", L, "Skills",
                           help="Module or requirement type, a colon, then its skills; modules separated by semicolons. "
                                "Example: payments: java, spring; web: react, typescript"))


class Params(BaseModel):
    period_id: str | None = None


def parse_skill(s: str) -> tuple[str, int]:
    name, _, lvl = str(s).partition(":")
    try:
        level = max(1, min(5, int(lvl.strip()))) if lvl.strip() else 3
    except ValueError:
        level = 3
    return name.strip().lower(), level


def skills_of(p) -> dict[str, int]:
    out: dict[str, int] = {}
    for s in p.skills or []:
        n, lv = parse_skill(s)
        if n:
            out[n] = max(out.get(n, 0), lv)
    return out


def by_module(text: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for part in (text or "").split(";"):
        name, _, sk = part.partition(":")
        if name.strip() and sk.strip():
            out[name.strip().lower()] = [x.strip().lower() for x in sk.split(",") if x.strip()]
    return out


def needed(i: DiWorkItem, rules: dict[str, list[str]], known: set[str]) -> tuple[list[str], str]:
    raw = (i.custom or {}).get("skills")
    if isinstance(raw, str):
        raw = raw.split(",")
    if isinstance(raw, list) and (got := [parse_skill(x)[0] for x in raw if str(x).strip()]):
        return sorted(set(got)), "on the item"
    for k in (i.module, i.requirement_type):
        if k and k.strip().lower() in rules:
            return sorted(set(rules[k.strip().lower()])), f"module {k}"
    text = f"{i.title} {i.module}".lower()
    got = [s for s in known if re.search(r"(?<![\w-])" + re.escape(s) + r"(?![\w-])", text)]
    return sorted(set(got)), "from the title" if got else ""


def compute(ctx: Ctx, p: Params) -> Report:
    db, pid = ctx.db, ctx.project_id
    sprint = pick(db, pid, p.period_id, ctx.today, ("running", "next"))
    team = people(db, pid)
    has = {x.person: skills_of(x) for x in team}
    names = {x.person: x.display_name or x.person for x in team}
    known = {s for v in has.values() for s in v}
    rules = by_module(config.value(db, ctx.tenant_id, pid, "skills.by_module") or "")
    items = all_items(db, pid)
    periods = {x.id: x for x in db.scalars(select(DiPeriod).where(DiPeriod.project_id == pid))}
    if sprint is not None:
        scope = [i for i in items.values() if i.period_id == sprint.id and i.status not in DONE and i.kind != "epic"]
    else:
        scope = [i for i in items.values() if i.status not in DONE and i.kind != "epic"
                 and not (i.period_id in periods and periods[i.period_id].status == "closed")]
    scope.sort(key=lambda i: i.key)
    cap: dict[str, dict] = {}
    if sprint is not None and sprint.starts_on and sprint.ends_on:
        cap = {r["person"]: r for r in capacity.period_capacity(db, ctx.tenant_id, pid, sprint)["people"]}

    def free(person: str) -> float | None:
        r = cap.get(person)
        return round(r["hours"] - r["assigned_h"], 1) if r else None

    def share(person: str, need: list[str]) -> float:
        return round(sum(1 for s in need if s in has.get(person, {})) / len(need), 2) if need else 0.0

    rows, suggestions = [], []
    used: dict[str, set[str]] = defaultdict(set)
    for i in scope:
        need, src = needed(i, rules, known)
        problems: list[str] = []
        m = share(i.assignee, need) if i.assignee and need else None
        cands = sorted((x for x in has if x != i.assignee and need and share(x, need) > 0),
                       key=lambda x: (-share(x, need), -sum(has[x].get(s, 0) for s in need), -(free(x) or 0), x))[:3]
        load = cap.get(i.assignee, {}).get("load") if i.assignee else None
        if not i.assignee:
            problems.append("unassigned")
        elif need and m is not None and m < 1:
            problems.append("assignee lacks skill" + (f": {', '.join(s for s in need if s not in has.get(i.assignee, {}))}" if i.assignee in has else " (not on the team list)"))
        if load is not None and load > 1:
            problems.append("assignee over capacity")
        if i.assignee:
            used[i.assignee] |= {s for s in need if s in has.get(i.assignee, {})}
        status = ("waiting for assignee" if not i.assignee else "missing skill" if any(x.startswith("assignee lacks") for x in problems)
                  else "overloaded" if "assignee over capacity" in problems else "no skills known" if not need else "ok")
        best = [f"{names.get(x, x)} ({insights.pct(share(x, need))}" + (f", {free(x):g} h free)" if free(x) is not None else ")") for x in cands]
        rows.append({"id": i.id, "key": i.key, "title": i.title, "needs": need, "source": src or "–", "assignee": i.assignee or "–",
                     "match": m, "status": status, "problems": "; ".join(problems), "candidates": best,
                     "nobody": bool(need) and not any(share(x, need) == 1 for x in has)})
        if need and (not i.assignee or (m is not None and m < 1)) and cands:
            suggestions.append({"id": i.id, "key": i.key, "current": i.assignee or None, "suggested": cands[0],
                                "match": share(cands[0], need), "free_h": free(cands[0])})

    holders: dict[str, list[str]] = defaultdict(list)
    for person, sk in has.items():
        for s in sk:
            holders[s].append(person)
    need_count: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        for s in r["needs"]:
            need_count[s].append(r["key"])
    gaps = []
    for s, keys in sorted(need_count.items()):
        h = holders.get(s, [])
        if len(h) <= 1:
            gaps.append({"skill": s, "kind": "skill", "people": [names.get(x, x) for x in h], "items": keys,
                         "status": "missing" if not h else "risk: one person"})
    mods = defaultdict(set)
    for mod, person in db.execute(select(DiWorkItem.module, DiWorklog.person).join(DiWorkItem, DiWorkItem.id == DiWorklog.item_id)
                                  .where(DiWorklog.project_id == pid, DiWorkItem.module != "", DiWorklog.person != "").group_by(DiWorkItem.module, DiWorklog.person)):
        mods[mod].add(person)
    mod_gaps = [{"skill": m, "kind": "module", "people": [names.get(x, x) for x in ps], "items": [], "status": "risk: one person"}
                for m, ps in sorted(mods.items()) if len(ps) == 1]
    per_person = []
    for x in team:
        c = cap.get(x.person, {})
        per_person.append({"person": names[x.person], "team": x.team or "–", "skills": [f"{k}:{v}" for k, v in sorted(has[x.person].items())],
                           "used": sorted(used.get(x.person, set())), "hours": c.get("hours"), "assigned": c.get("assigned_h"),
                           "free": free(x.person), "load": c.get("load"),
                           "status": "overloaded" if (c.get("load") or 0) > 1 else "available" if c else "–"})
    n = len(rows)
    with_need = [r for r in rows if r["needs"]]
    matched = [r for r in with_need if r["match"] == 1]
    nobody = [r for r in rows if r["nobody"]]
    missing = [g for g in gaps if g["status"] == "missing"]
    bus = [g for g in gaps if g["status"] != "missing"]
    over = [x for x in per_person if x["status"] == "overloaded"]
    where = sprint.name if sprint is not None else "the backlog"
    rep = Report(scope={"sprint": where, "people": len(team)}, records=n + len(team), options={"period_id": insights.period_options(db, pid)})
    if not team:
        rep.notes.append("Nobody is on the team list yet: add people with their skills (Team → people, or the form below).")
    elif not known:
        rep.notes.append("Nobody has skills recorded: add them per person (\"python:4\", level 1 to 5) to match work with people.")
    if not n:
        rep.summary = f"There is no open work in {where} to match with skills."
        return rep
    if not with_need:
        rep.notes.append("No item says which skills it needs: set custom skills on items, or the setting skills.by_module.")
    rep.summary = (f"{len(matched)} of {len(with_need)} items in {where} that need known skills have an assignee with all of them; "
                   f"{len(nobody)} need skills nobody on the team has together, {len(missing)} skills are missing, {len(bus)} rest on one person"
                   + (f", {len(over)} people are over capacity." if cap else "."))
    rep.tiles = [
        Tile(key="matched", label="Items matched", value=len(matched), hint=f"of {len(with_need)} with known skills",
             formula="items whose assignee has every skill the item needs"),
        Tile(key="no_skilled_person", label="Items without a skilled person", value=len(nobody), tone="bad" if nobody else "good",
             formula="items for which no active person has every skill needed"),
        Tile(key="skill_gaps", label="Skill gaps", value=len(missing), tone="bad" if missing else "good", formula="skills needed by items that nobody has"),
        Tile(key="over_capacity", label="People over capacity", value=len(over) if cap else None, tone="bad" if over else "good" if cap else "",
             formula="assigned hours ÷ capacity hours above 1 in the sprint", hint="" if cap else "needs a sprint with dates"),
        Tile(key="bus_factor_1", label="Bus-factor-1 skills", value=len(bus), tone="warn" if bus else "good",
             formula="skills needed by items that only one active person has", hint=f"and {len(mod_gaps)} modules" if mod_gaps else ""),
    ]
    rep.sections = [
        Section(key="items", title="Work and the skills it needs",
                columns=[Col(key="key", label="Item"), Col(key="title", label="Title"), Col(key="needs", label="Needs", format="list"),
                         Col(key="source", label="From"), Col(key="assignee", label="Assignee"), Col(key="match", label="Match", format="pct"),
                         Col(key="status", label="Status", format="status"), Col(key="problems", label="Problems"),
                         Col(key="candidates", label="Best candidates", format="list")],
                rows=sorted(rows, key=lambda r: (r["status"] == "ok", r["key"])), ask=r"\bwho (should|can|could)|candidates?|assign\w*|match\w*|mismatch"),
        Section(key="people", title="People: skills, time and load",
                columns=[Col(key="person", label="Person"), Col(key="team", label="Team"), Col(key="skills", label="Skills", format="list"),
                         Col(key="used", label="Skills used", format="list"), Col(key="hours", label="Capacity", format="hours"),
                         Col(key="assigned", label="Assigned", format="hours"), Col(key="free", label="Free", format="hours"),
                         Col(key="load", label="Load", format="pct"), Col(key="status", label="Status", format="status")],
                rows=per_person, ask=r"\b(people|person|who has|free|load|over ?capacity|overloaded)\b"),
        Section(key="gaps", title="Skill gaps and single points of knowledge",
                description="Missing: nobody has it. One person: only one active person has the skill, or only one person has logged work on the module.",
                columns=[Col(key="skill", label="Skill or module"), Col(key="kind", label="Kind"), Col(key="people", label="Who has it", format="list"),
                         Col(key="items", label="Items needing it", format="list"), Col(key="status", label="Status", format="status")],
                rows=gaps + mod_gaps, empty="No gaps: every needed skill has at least two people.", ask=r"\bgaps?\b|bus factor|single point|only one|nobody"),
    ]
    for r in rows:
        if r["status"] in ("missing skill", "waiting for assignee") and r["needs"]:
            rep.findings.append(Note(statement=f"{r['key']} needs {', '.join(r['needs'])}: {r['problems']}.", severity="warning",
                                     ref=f"work_item:{r['id']}", ref_text=r["key"]))
    for g in missing:
        rep.findings.append(Note(statement=f"Nobody on the team has {g['skill']}, needed by {', '.join(g['items'][:5])}.", severity="problem"))
    for x in over:
        rep.findings.append(Note(statement=f"{x['person']} is over capacity ({insights.pct(x['load'])} of their hours assigned).", severity="warning"))
    if sprint is not None and not cap:
        rep.notes.append(f"{sprint.name} has no dates, so capacity and free hours are not known.")
    if suggestions:
        rep.proposals.append(insights.Proposal(
            action="advice", title=f"Suggested assignees for {len(suggestions)} items in {where}", risk="low",
            summary="Consider: " + "; ".join(f"{s['key']} → {s['suggested']}" for s in suggestions[:10]) + ". Nothing is assigned until a person does it.",
            payload={"period_id": sprint.id if sprint else None, "items": [{k: v for k, v in s.items() if k != "id"} for s in suggestions]},
            evidence=[Evidence(ref=f"work_item:{s['id']}", text=f"{s['key']}: best match {s['suggested']}") for s in suggestions[:20]]))
    return rep


INSIGHT = insights.register(Insight(
    key="resource_skills", title="Resource skill intelligence", module="skills", tab="team", order=10,
    description="Matches the skills work needs with the people who have them and their free capacity",
    Params=Params, compute=compute,
    how=["Takes the open work of the sprint asked for (by default the running one, else the next planned one).",
         "Works out the skills each item needs: set on the item, from the setting skills.by_module for its module, else the known skills named in its title.",
         "Compares them with the skills of its assignee (\"python:4\" on the team list) and their free hours in the sprint.",
         "Ranks the best candidates for each item by skill match, level and free hours.",
         "Finds skills nobody has, skills and modules only one person knows (bus factor 1) and people over capacity.",
         "Suggests assignees for unassigned or mismatched items; it never assigns anything itself."],
    runs=["By hand on Team → Resource skill intelligence", "From the assistant (\"who has the skills for the payments work?\")",
          "As an agent in workflows, for example at sprint planning", "Through MCP as delivery_resource_skills"],
    proposes="Advice: suggested assignees for unassigned or mismatched items (a person decides and assigns).",
    phrases=(r"\bskills?\b", r"\bskill(ed|set)s?\b", r"\bbus factor\b", r"\bsingle points? of (knowledge|failure)\b",
             r"\bwho (should|could|can) (take|work on|pick up|do)\b", r"\bbest (person|people|candidates?) for\b", r"\bsuggest\w* (an )?assignees?\b",
             r"\bonly one (person|developer) (knows|can)\b"),
    examples=("Who has the skills for the work of this sprint?", "Which skills are missing in the team?", "Who should take the unassigned stories?",
              "Which modules have a bus factor of one?", "Do the assignees have the skills their stories need?"),
    suggestions=("Which skills are missing in the team?",), weight=1.5))
