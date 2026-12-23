"""The planning insights of Delivery Intelligence (phase 7), each written once as an app/delivery/insights.Insight, so each is also an agent,
an HTTP endpoint, a Markdown report, an assistant capability and an MCP tool:

    requirement_readiness    (Plan)     planning_ready.py   definition of ready, item by item, before sprint planning
    dependency_intelligence  (Plan)     planning_deps.py    cross-team and cross-service dependencies, chains, circles, risk
    resource_skills          (Team)     planning_skills.py  skills work needs against the people who have them and their time
    retrospective            (Reports)  planning_retro.py   what went well, what slowed the sprint down, what to try next

They only read. The records they need are written through existing routes: work items (PATCH …/items/{id}, custom.acceptance_criteria
and custom.skills), dependencies (POST …/items/{id}/dependencies) and people with their skills (PUT …/people/{id}).
`demo()` adds a small plausible set of those records to a project, for a demonstration.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery.intel import planning_deps, planning_ready, planning_retro, planning_skills  # noqa: F401  (they register themselves)
from app.delivery.models import DiDependency, DiPerson, DiWorkItem
from app.pipeline.engine import audit

DEMO_NOTE = "demo: planning insights"
DEMO_PEOPLE = (("asha.dev", "Asha (demo)", "developer", "payments", ["java:4", "spring:4", "sql:3"]),
               ("ben.dev", "Ben (demo)", "developer", "web", ["react:4", "typescript:4", "css:3"]),
               ("chen.qa", "Chen (demo)", "tester", "quality", ["selenium:4", "api testing:3", "sql:2"]))
SKILLS_BY_ROLE = {"developer": ["python:3", "sql:3"], "tester": ["selenium:3", "api testing:3"], "lead": ["architecture:4", "java:3"]}
AC_TEXT = ("Given a signed-in user\nWhen they complete the step described above\nThen the result is saved and shown to them\n"
           "And an error message is shown when it fails")


def demo(db: Session, tenant_id: str, project_id: str, actor: str = "demo") -> dict:
    """Skills on the people of the project (three demonstration people when there are none), acceptance criteria on some open stories,
    and a few dependencies between stories of different people. Does nothing when it has run already. Returns what it added."""
    if db.scalar(select(DiDependency.id).where(DiDependency.project_id == project_id, DiDependency.note == DEMO_NOTE).limit(1)):
        return {"skipped": True, "people": 0, "skills": 0, "acceptance_criteria": 0, "dependencies": 0, "skills_needed": 0}
    team = list(db.scalars(select(DiPerson).where(DiPerson.project_id == project_id).order_by(DiPerson.person)))
    added_people = skilled = 0
    if not team:
        for person, name, role, t, skills in DEMO_PEOPLE:
            team.append(DiPerson(tenant_id=tenant_id, project_id=project_id, person=person, display_name=name, role=role, team=t, skills=skills,
                                 created_by=actor))
            db.add(team[-1])
            added_people += 1
    else:
        teams = ("payments", "web", "quality")
        for n, p in enumerate(team):
            if not p.skills:
                p.skills = list(DEMO_PEOPLE[n % 3][4]) if not p.role else SKILLS_BY_ROLE.get(p.role, list(DEMO_PEOPLE[n % 3][4]))
                skilled += 1
            if not p.team:
                p.team = teams[n % 3]
    db.flush()
    stories = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.archived.is_(False),
                                                       DiWorkItem.kind.in_(("story", "requirement")), DiWorkItem.status.not_in(("done", "cancelled")))
                              .order_by(DiWorkItem.key)))
    ac = 0
    for i in stories[::2][:6]:
        if not (i.custom or {}).get("acceptance_criteria"):
            i.custom = {**(i.custom or {}), "acceptance_criteria": AC_TEXT}
            ac += 1
    # the skills open work needs, from its title, so the skill match has something to match (one needs a skill nobody has)
    needs = 0
    work = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.archived.is_(False),
                                                    DiWorkItem.kind.in_(("story", "task", "bug")), DiWorkItem.status.not_in(("done", "cancelled")))
                           .order_by(DiWorkItem.key)))
    for n, i in enumerate(work[:12]):
        if (i.custom or {}).get("skills"):
            continue
        t = f"{i.title} {i.module}".lower()
        want = (["react", "typescript"] if any(w in t for w in ("viewer", "page", "screen", "form", "ui", "upload", "dashboard"))
                else ["python", "sql"] if any(w in t for w in ("payment", "gateway", "api", "otp", "sign", "password", "service", "report"))
                else ["selenium"] if "test" in t else ["python"])
        if n == 3:
            want = want + ["kubernetes"]          # nobody on the team has it: shows as a skill gap
        i.custom = {**(i.custom or {}), "skills": want}
        needs += 1
    deps = 0
    team_of = {p.person: p.team for p in team}
    pairs, seen = [], set()
    for a in stories[:40]:
        for b in stories[:40]:
            if a.id != b.id and a.assignee and b.assignee and team_of.get(a.assignee) != team_of.get(b.assignee) and (b.id, a.id) not in seen:
                pairs.append((a, b))
                seen.add((a.id, b.id))
    if not pairs:
        pairs = list(zip(stories, stories[1:]))
    have = {(f, t) for f, t in db.execute(select(DiDependency.from_item_id, DiDependency.to_item_id).where(DiDependency.project_id == project_id))}
    for a, b in pairs[:3]:
        if (a.id, b.id) in have or (b.id, a.id) in have:
            continue
        db.add(DiDependency(tenant_id=tenant_id, project_id=project_id, from_item_id=a.id, to_item_id=b.id, kind="blocks", note=DEMO_NOTE, created_by=actor))
        have.add((a.id, b.id))
        deps += 1
    out = {"skipped": False, "people": added_people, "skills": skilled + added_people, "acceptance_criteria": ac, "dependencies": deps,
           "skills_needed": needs}
    audit(db, "di.demo.planning", tenant_id=tenant_id, workspace_id=project_id, actor=actor, **{k: v for k, v in out.items() if k != "skipped"})
    db.flush()
    return out
