"""GAP analysis becomes an optional check at the end: its own table, and no longer one of the chosen documents.

Runs that already generated a GAP document keep it.

Revision ID: 0011
Revises: 0010
"""
import json

from alembic import op
import sqlalchemy as sa


revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'gap_checks',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('run_id', sa.String(36), sa.ForeignKey('pipeline_runs.id'), nullable=False),
        sa.Column('feature_id', sa.String(36), sa.ForeignKey('features.id', ondelete='CASCADE'), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('items', sa.JSON(), nullable=False),
        sa.Column('progress', sa.JSON(), nullable=False),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('started_by', sa.String(120), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('run_id', 'feature_id', name='uq_gap_check'),
    )
    op.create_index('ix_gap_checks_run_id', 'gap_checks', ['run_id'])
    op.create_index('ix_gap_checks_feature_id', 'gap_checks', ['feature_id'])
    db = op.get_bind()
    written = {tuple(r) for r in db.execute(sa.text("SELECT DISTINCT run_id, feature_id FROM document_versions WHERE code = 'J'"))}
    for fid, run_id, docs in db.execute(sa.text("SELECT id, run_id, documents FROM features")).fetchall():
        codes = json.loads(docs) if isinstance(docs, str) else docs
        if codes and 'J' in codes and (run_id, fid) not in written:
            db.execute(sa.text("UPDATE features SET documents = :d WHERE id = :i"), {"d": json.dumps([c for c in codes if c != 'J']), "i": fid})


def downgrade() -> None:
    op.drop_table('gap_checks')
