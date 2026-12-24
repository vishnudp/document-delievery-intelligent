"""First steps, on Home: what an organisation does first, each ticked from what is already recorded. Read only, no model.

Connect Jira, add people, create a project, run requirements, run documentation, plan a sprint. Each step says whether it is done and
the page where it is done.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.delivery.models import DiPeriod
from app.models import PipelineRun, Tenant, TenantMember, Workspace, WorkspaceMember
from app.tenancy import settings_of


def first_steps(db: Session, settings, tenant_id: str) -> dict:
    t = db.get(Tenant, tenant_id)
    s = settings_of(settings, t) if t else settings
    projects = list(db.scalars(select(Workspace).where(Workspace.tenant_id == tenant_id, Workspace.archived.is_(False))
                               .order_by(Workspace.created_at.desc())))
    ids = [w.id for w in projects]
    latest = projects[0].id if projects else None

    def runs(requirements: bool) -> int:
        if not ids:
            return 0
        kind = PipelineRun.kind == "requirements" if requirements else func.coalesce(PipelineRun.kind, "documentation") != "requirements"
        return db.scalar(select(func.count()).select_from(PipelineRun).where(PipelineRun.workspace_id.in_(ids), kind)) or 0

    people = set(db.scalars(select(TenantMember.user).where(TenantMember.tenant_id == tenant_id)))     # in the organisation or in a project
    if ids:
        people |= set(db.scalars(select(WorkspaceMember.user).where(WorkspaceMember.workspace_id.in_(ids))))
    sprints = db.scalar(select(func.count()).select_from(DiPeriod).where(DiPeriod.tenant_id == tenant_id, DiPeriod.kind == "sprint")) if ids else 0
    jira = bool(t and ((t.connections or {}).get("jira") or (t.uses_server and s.jira_base_url)))
    steps = [
        {"key": "connect", "title": "Connect Jira", "detail": "So requirements, work and tickets come from where the team already works.",
         "done": jira, "href": "#organisation/connections"},
        {"key": "people", "title": "Add people and their roles", "detail": "Approvals go to the people whose roles allow them.",
         "done": len(people) > 1, "href": "#organisation/people"},
        {"key": "project", "title": "Create a project", "detail": "A project holds its runs, plan, work and documents.",
         "done": bool(projects), "href": "#create"},
        {"key": "requirements", "title": "Start a requirement run", "detail": "From meeting notes and documents to approved requirements.",
         "done": runs(True) > 0, "href": "#requirements"},
        {"key": "documentation", "title": "Start a documentation run", "detail": "From the code and requirements to documents on the docs site.",
         "done": runs(False) > 0, "href": "#new"},
        {"key": "sprint", "title": "Plan the first sprint", "detail": "Quarters and sprints let Home show progress, effort and risk.",
         "done": bool(sprints), "href": f"#ws-{latest}/delivery/plan" if latest else "#create"},
    ]
    return {"done": sum(s["done"] for s in steps), "total": len(steps), "steps": steps}
