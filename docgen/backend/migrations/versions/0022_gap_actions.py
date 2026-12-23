"""Tickets and dismissed results of the GAP analysis, and where a project creates tickets.

Revision ID: 0022
Revises: 0021
"""
from alembic import op
import sqlalchemy as sa


revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('workspaces', sa.Column('tickets', sa.JSON(), nullable=False, server_default='{}'))
    s = lambda name, n, **k: sa.Column(name, sa.String(n), nullable=False, **k)  # noqa: E731
    op.create_table('gap_actions', sa.Column('id', sa.String(36), primary_key=True), sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id'), nullable=False),
                    s('feature_key', 36), s('text_key', 64), s('run_of', 36), s('requirement', 60), sa.Column('text', sa.Text(), nullable=False), s('kind', 20), s('found', 20),
                    s('origin', 20), s('tool', 120), s('key', 120), s('title', 500), sa.Column('url', sa.String(1000), nullable=True), sa.Column('status', sa.String(120), nullable=True),
                    sa.Column('closed', sa.Boolean(), nullable=False), sa.Column('mock', sa.Boolean(), nullable=False), s('why', 20), sa.Column('reason', sa.Text(), nullable=False),
                    s('by', 120), sa.Column('at', sa.DateTime(timezone=True), nullable=False),
                    sa.UniqueConstraint('workspace_id', 'feature_key', 'text_key', 'kind', 'key', name='uq_gap_action'))
    op.create_index('ix_gap_actions_workspace_id', 'gap_actions', ['workspace_id'])
    op.create_index('ix_gap_actions_feature_key', 'gap_actions', ['feature_key'])


def downgrade() -> None:
    op.drop_table('gap_actions')
    op.drop_column('workspaces', 'tickets')
