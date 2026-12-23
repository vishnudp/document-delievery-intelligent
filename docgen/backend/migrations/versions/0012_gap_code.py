"""GAP analysis reads the repositories and branches a person chooses: the choice, and the code that was read.

Revision ID: 0012
Revises: 0011
"""
from alembic import op
import sqlalchemy as sa


revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('gap_checks') as t:
        t.add_column(sa.Column('code', sa.JSON(), nullable=False, server_default='{}'))
    op.create_table(
        'gap_code',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('run_id', sa.String(36), sa.ForeignKey('pipeline_runs.id'), nullable=False),
        sa.Column('feature_id', sa.String(36), sa.ForeignKey('features.id', ondelete='CASCADE'), nullable=False),
        sa.Column('number', sa.Integer(), nullable=False),
        sa.Column('repo', sa.String(200), nullable=False),
        sa.Column('path', sa.String(1000), nullable=False),
        sa.Column('sha', sa.String(64), nullable=False),
        sa.Column('sections', sa.JSON(), nullable=False),
        sa.Column('mock', sa.Boolean(), nullable=False),
        sa.UniqueConstraint('run_id', 'number', name='uq_gap_code'),
    )
    op.create_index('ix_gap_code_run_id', 'gap_code', ['run_id'])
    op.create_index('ix_gap_code_feature_id', 'gap_code', ['feature_id'])


def downgrade() -> None:
    op.drop_table('gap_code')
    with op.batch_alter_table('gap_checks') as t:
        t.drop_column('code')
