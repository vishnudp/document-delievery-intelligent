"""Roles that an organisation or a project changed or added, and roles in every project of an organisation. Nothing changes for anybody at first.

Revision ID: 0024
Revises: 0023
"""
from alembic import op
import sqlalchemy as sa


revision = '0024'
down_revision = '0023'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('tenants', sa.Column('roles', sa.JSON(), nullable=False, server_default='{}'))
    op.add_column('workspaces', sa.Column('roles', sa.JSON(), nullable=False, server_default='{}'))
    op.add_column('tenant_members', sa.Column('roles', sa.JSON(), nullable=False, server_default='[]'))


def downgrade() -> None:
    op.drop_column('tenant_members', 'roles')
    op.drop_column('workspaces', 'roles')
    op.drop_column('tenants', 'roles')
