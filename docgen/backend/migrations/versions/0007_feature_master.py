"""Feature master shared by all workspaces; document versions belong to it.

Features and documents that already exist are linked to a master feature, and four platform topics are added.

Revision ID: 0007
Revises: 0006
"""
import json
import re
import unicodedata
import uuid
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa


revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None

TOPICS = ("Platform Overview", "System Architecture", "Data Pipeline", "Monitoring")
BUILTIN = {"A": "overview", "B": "key_links", "C": "srs", "D": "api", "E": "context", "F": "hld", "G": "lld",
           "H": "sdd", "I": "user_manual", "J": "gap"}


def _canon(name: str) -> str:
    return re.sub(r"[^0-9a-zऀ-ॿ]+", "", unicodedata.normalize("NFKC", name).casefold())


def upgrade() -> None:
    op.create_table('master_features',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('name', sa.String(length=300), nullable=False),
    sa.Column('canon', sa.String(length=300), nullable=False),
    sa.Column('category', sa.String(length=20), nullable=False),
    sa.Column('jira_key', sa.String(length=40), nullable=True),
    sa.Column('counters', sa.JSON(), nullable=False),
    sa.Column('created_by', sa.String(length=120), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('jira_key', name='uq_master_jira_key')
    )
    op.create_index('ix_master_features_canon', 'master_features', ['canon'])
    op.add_column('features', sa.Column('master_id', sa.String(length=36), nullable=True))
    op.create_index('ix_features_master_id', 'features', ['master_id'])
    op.add_column('document_versions', sa.Column('master_id', sa.String(length=36), nullable=True))
    op.add_column('document_versions', sa.Column('doc_key', sa.String(length=100), nullable=True))
    op.create_index('ix_document_versions_master_id', 'document_versions', ['master_id'])

    db = op.get_bind()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    made: dict[str, str] = {}

    def master(name, category, key):
        ident = key or "name:" + _canon(name)
        if ident not in made:
            made[ident] = str(uuid.uuid4())
            db.execute(sa.text("INSERT INTO master_features (id, name, canon, category, jira_key, counters, created_by, "
                               "created_at) VALUES (:i, :n, :c, :g, :k, '{}', 'system', :t)"),
                       {"i": made[ident], "n": name, "c": _canon(name), "g": category, "k": key, "t": now})
        return made[ident]

    for t in TOPICS:
        master(t, "other", None)
    for fid, key, name in db.execute(sa.text("SELECT id, jira_key, name FROM features WHERE name IS NOT NULL AND "
                                             "resolution IN ('resolved', 'manual') ORDER BY name")).fetchall():
        db.execute(sa.text("UPDATE features SET master_id = :m WHERE id = :f"), {"m": master(name, "product", key), "f": fid})
    db.execute(sa.text("UPDATE document_versions SET master_id = (SELECT master_id FROM features WHERE "
                       "features.id = document_versions.feature_id)"))
    for code, key in BUILTIN.items():
        db.execute(sa.text("UPDATE document_versions SET doc_key = :k WHERE code = :c"), {"k": key, "c": code})
    for ws, code, title in db.execute(sa.text("SELECT workspace_id, code, title FROM custom_document_types")).fetchall():
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
        db.execute(sa.text("UPDATE document_versions SET doc_key = :k WHERE code = :c AND run_id IN "
                           "(SELECT id FROM pipeline_runs WHERE workspace_id = :w)"), {"k": f"x-{slug}", "c": code, "w": ws})
    counters: dict[str, dict] = {}
    for m, k, n in db.execute(sa.text("SELECT master_id, doc_key, MAX(version) FROM document_versions WHERE master_id IS "
                                      "NOT NULL AND doc_key IS NOT NULL GROUP BY master_id, doc_key")).fetchall():
        counters.setdefault(m, {})[k] = n
    for m, c in counters.items():
        db.execute(sa.text("UPDATE master_features SET counters = :c WHERE id = :m"), {"c": json.dumps(c), "m": m})


def downgrade() -> None:
    op.drop_index('ix_document_versions_master_id', 'document_versions')
    op.drop_index('ix_features_master_id', 'features')
    with op.batch_alter_table('document_versions', schema=None) as batch_op:
        batch_op.drop_column('doc_key')
        batch_op.drop_column('master_id')
    with op.batch_alter_table('features', schema=None) as batch_op:
        batch_op.drop_column('master_id')
    op.drop_table('master_features')
