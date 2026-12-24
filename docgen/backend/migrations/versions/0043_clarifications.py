"""Requirement runs: Clarify open questions. The answer to each open question of a feature, who gave it, when and how,
and the requirement it adds.

Revision ID: 0043
Revises: 0042
"""
from alembic import op
import sqlalchemy as sa


revision = '0043'
down_revision = '0042'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('clarifications',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('run_id', sa.String(length=36), nullable=False),
    sa.Column('feature_id', sa.String(length=36), nullable=False),
    sa.Column('question', sa.Text(), nullable=False),
    sa.Column('outcome', sa.String(length=20), nullable=False),
    sa.Column('answer', sa.Text(), nullable=False),
    sa.Column('answered_by', sa.String(length=200), nullable=False),
    sa.Column('channel', sa.String(length=20), nullable=False),
    sa.Column('answered_on', sa.String(length=10), nullable=False),
    sa.Column('statement', sa.Text(), nullable=True),
    sa.Column('req_type', sa.String(length=20), nullable=True),
    sa.Column('req_id', sa.String(length=60), nullable=True),
    sa.Column('recorded_by', sa.String(length=120), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['feature_id'], ['features.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['run_id'], ['pipeline_runs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('clarifications', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_clarifications_feature_id'), ['feature_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_clarifications_run_id'), ['run_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('clarifications', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_clarifications_run_id'))
        batch_op.drop_index(batch_op.f('ix_clarifications_feature_id'))
    op.drop_table('clarifications')
