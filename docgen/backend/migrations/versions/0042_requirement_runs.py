"""Requirement Intelligence: a pipeline run has a kind, documentation (the 19 steps) or requirements (BRD, PRD and FRS without code;
steps 11 and 12 are passed over).

Revision ID: 0042
Revises: 0041
"""
from alembic import op
import sqlalchemy as sa


revision = '0042'
down_revision = '0041'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('pipeline_runs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('kind', sa.String(length=20), server_default='documentation', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('pipeline_runs', schema=None) as batch_op:
        batch_op.drop_column('kind')
