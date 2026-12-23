"""Projects: a workspace has its own settings, its own feature master and its own master prompt.

Until now the feature master was shared. Every feature goes to the project whose runs or documents use it; one used
in several projects is copied, so each keeps its documents and version numbers. Platform topics exist in every project.

Revision ID: 0009
Revises: 0008
"""
import json
import re
import uuid

from alembic import op
import sqlalchemy as sa


revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def _quarters(*texts: str) -> list[str]:
    for t in texts:
        found = {int(n) for n in re.findall(r"(?<![A-Za-z0-9])Q\s?-?(\d{1,2})(?!\d)", t or "", re.I)} - {0}
        if found:
            return [f"Q{n}" for n in sorted(found)]
    return []


def upgrade() -> None:
    op.add_column('workspaces', sa.Column('settings', sa.JSON(), server_default='{}', nullable=False))
    op.add_column('workspaces', sa.Column('archived', sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_table('prompt_versions',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('workspace_id', sa.String(length=36), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('text', sa.Text(), nullable=True),
    sa.Column('documents', sa.JSON(), nullable=False),
    sa.Column('created_by', sa.String(length=120), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('workspace_id', 'version', name='uq_prompt_version')
    )
    op.create_index('ix_prompt_versions_workspace_id', 'prompt_versions', ['workspace_id'])
    op.add_column('master_features', sa.Column('workspace_id', sa.String(length=36), nullable=True))
    op.add_column('master_features', sa.Column('releases', sa.JSON(), server_default='[]', nullable=False))
    with op.batch_alter_table('master_features', schema=None) as batch_op:
        batch_op.drop_constraint('uq_master_jira_key', type_='unique')

    db = op.get_bind()
    q = lambda sql, **p: db.execute(sa.text(sql), p).fetchall()  # noqa: E731
    every = [r[0] for r in q("SELECT id FROM workspaces ORDER BY created_at")]
    used: dict[str, list[str]] = {}
    for m, ws in [*q("SELECT DISTINCT f.master_id, r.workspace_id FROM features f JOIN pipeline_runs r ON r.id = f.run_id "
                     "WHERE f.master_id IS NOT NULL"),
                  *q("SELECT DISTINCT v.master_id, r.workspace_id FROM document_versions v JOIN pipeline_runs r ON "
                     "r.id = v.run_id WHERE v.master_id IS NOT NULL")]:
        if ws not in used.setdefault(m, []):
            used[m].append(ws)
    versions: dict[str, list[str]] = {}
    for m, fv in q("SELECT master_id, fix_versions FROM features WHERE master_id IS NOT NULL"):
        versions.setdefault(m, []).extend(json.loads(fv) if isinstance(fv, str) else fv or [])
    for mid, name, canon, category, key, counters, by, at in q(
            "SELECT id, name, canon, category, jira_key, counters, created_by, created_at FROM master_features"):
        # a topic, or a feature nobody used yet, belongs to every project
        owners = every if category == "other" or mid not in used else used[mid]
        if not owners:
            db.execute(sa.text("DELETE FROM master_features WHERE id = :m"), {"m": mid})
            continue
        rel = json.dumps(_quarters(name, " ".join(str(v) for v in versions.get(mid, []))))
        db.execute(sa.text("UPDATE master_features SET workspace_id = :w, releases = :r WHERE id = :m"),
                   {"w": owners[0], "r": rel, "m": mid})
        for ws in owners[1:]:
            new = str(uuid.uuid4())
            db.execute(sa.text("INSERT INTO master_features (id, workspace_id, name, canon, category, jira_key, releases, counters, "
                               "created_by, created_at) VALUES (:i, :w, :n, :c, :g, :k, :r, :o, :b, :t)"),
                       {"i": new, "w": ws, "n": name, "c": canon, "g": category, "k": key, "r": rel,
                        "o": counters if isinstance(counters, str) else json.dumps(counters or {}), "b": by, "t": at})
            for table in ("features", "document_versions"):
                db.execute(sa.text(f"UPDATE {table} SET master_id = :new WHERE master_id = :old AND run_id IN "
                                   "(SELECT id FROM pipeline_runs WHERE workspace_id = :w)"), {"new": new, "old": mid, "w": ws})

    with op.batch_alter_table('master_features', schema=None) as batch_op:
        batch_op.alter_column('workspace_id', existing_type=sa.String(length=36), nullable=False)
        batch_op.create_unique_constraint('uq_master_jira_key', ['workspace_id', 'jira_key'])
        batch_op.create_index('ix_master_features_workspace_id', ['workspace_id'])


def downgrade() -> None:
    raise NotImplementedError("Restore the copy of the database made before this upgrade: projects cannot be merged again.")
