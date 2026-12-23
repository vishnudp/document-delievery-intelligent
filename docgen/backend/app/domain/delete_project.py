"""Delete a project with everything that belongs to it."""
from __future__ import annotations

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.models import AuditEvent, Base, PipelineRun, Workspace

KEPT = {AuditEvent.__tablename__}   # who did what stays on record


def delete_rows(db: Session, ws_id: str) -> list[str]:
    """Remove every row that points to the project, directly or through its runs. Returns the ids of its runs."""
    runs = list(db.scalars(select(PipelineRun.id).where(PipelineRun.workspace_id == ws_id)))
    owned = {}   # table name -> condition for the rows of this project
    tables = [t for t in Base.metadata.sorted_tables if t.name not in KEPT]   # parents first
    for t in tables:
        if t.name == Workspace.__tablename__:
            owned[t.name] = t.c.id == ws_id
        elif "workspace_id" in t.c:
            owned[t.name] = t.c.workspace_id == ws_id
        elif "run_id" in t.c:
            owned[t.name] = t.c.run_id.in_(runs)
        else:
            via = [fk.parent.in_(select(fk.column).where(owned[fk.column.table.name]))
                   for fk in t.foreign_keys if fk.column.table.name in owned]
            if via:
                owned[t.name] = or_(*via)
    # a table without a foreign key can be sorted after its parent, so run ids were read above
    for t in reversed(tables):
        if t.name in owned:
            db.execute(delete(t).where(owned[t.name]))
    return runs
