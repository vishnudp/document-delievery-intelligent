"""Playwright MCP: what each feature uses it for, what the portal showed, and whether a GAP analysis used it.

Only new, empty columns and a new, empty table. Everything is off until somebody turns it on.

Revision ID: 0020
Revises: 0019
"""
from alembic import op
import sqlalchemy as sa


revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('master_features') as t:
        t.add_column(sa.Column('playwright', sa.JSON(), nullable=False, server_default='{}'))
    with op.batch_alter_table('gap_checks') as t:
        t.add_column(sa.Column('ui', sa.JSON(), nullable=False, server_default='{}'))
    op.create_table('ui_explorations', sa.Column('id', sa.String(36), primary_key=True),
                    sa.Column('run_id', sa.String(36), sa.ForeignKey('pipeline_runs.id'), nullable=False),
                    sa.Column('feature_id', sa.String(36), sa.ForeignKey('features.id', ondelete='CASCADE'), nullable=False),
                    sa.Column('status', sa.String(20), nullable=False), sa.Column('config', sa.JSON(), nullable=False),
                    sa.Column('pages', sa.JSON(), nullable=False), sa.Column('progress', sa.JSON(), nullable=False),
                    sa.Column('error', sa.Text(), nullable=True), sa.Column('started_by', sa.String(120), nullable=False),
                    sa.Column('read_at', sa.DateTime(timezone=True), nullable=True), sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
                    sa.UniqueConstraint('run_id', 'feature_id', name='uq_ui_exploration'))
    op.create_index('ix_ui_explorations_run_id', 'ui_explorations', ['run_id'])
    op.create_index('ix_ui_explorations_feature_id', 'ui_explorations', ['feature_id'])


def downgrade() -> None:
    op.drop_table('ui_explorations')
    with op.batch_alter_table('gap_checks') as t:
        t.drop_column('ui')
    with op.batch_alter_table('master_features') as t:
        t.drop_column('playwright')
