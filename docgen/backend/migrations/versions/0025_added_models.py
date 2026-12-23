"""Models that are added in the app: for the platform, or for one organisation. One new, empty table.

Revision ID: 0025
Revises: 0024
"""
from alembic import op
import sqlalchemy as sa


revision = '0025'
down_revision = '0024'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('added_models', sa.Column('id', sa.String(36), primary_key=True), sa.Column('tenant_id', sa.String(36), sa.ForeignKey('tenants.id', ondelete='CASCADE'), nullable=True),
                    sa.Column('alias', sa.String(80), nullable=False), sa.Column('kind', sa.String(20), nullable=False), sa.Column('model', sa.String(200), nullable=False),
                    sa.Column('address', sa.String(500), nullable=False, server_default=''), sa.Column('secret', sa.Text(), nullable=True),
                    sa.Column('context_window', sa.Integer(), nullable=False, server_default='32768'), sa.Column('thinks', sa.Boolean(), nullable=False, server_default=sa.false()),
                    sa.Column('by_platform', sa.Boolean(), nullable=False, server_default=sa.false()), sa.Column('created_by', sa.String(120), nullable=False),
                    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_added_models_tenant_id', 'added_models', ['tenant_id'])


def downgrade() -> None:
    op.drop_table('added_models')
