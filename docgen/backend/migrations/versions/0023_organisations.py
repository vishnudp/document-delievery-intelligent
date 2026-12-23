"""Organisations. Everything that exists goes to one organisation, "default", which keeps using the connections of backend/.env.

Whoever was administrator of the installation becomes administrator of that organisation and of the platform.

Revision ID: 0023
Revises: 0022
"""
from alembic import op
import sqlalchemy as sa


revision = '0023'
down_revision = '0022'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('tenants', sa.Column('id', sa.String(36), primary_key=True), sa.Column('name', sa.String(120), nullable=False),
                    sa.Column('status', sa.String(20), nullable=False, server_default='active'),
                    sa.Column('uses_server', sa.Boolean(), nullable=False, server_default=sa.false()),
                    sa.Column('connections', sa.JSON(), nullable=False, server_default='{}'), sa.Column('secrets', sa.Text(), nullable=True),
                    sa.Column('models', sa.JSON(), nullable=True), sa.Column('limits', sa.JSON(), nullable=False, server_default='{}'),
                    sa.Column('deleted_usage', sa.JSON(), nullable=False, server_default='{}'), sa.Column('revision', sa.Integer(), nullable=False, server_default='1'),
                    sa.Column('created_by', sa.String(120), nullable=False), sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
                    sa.UniqueConstraint('name'))
    op.execute("INSERT INTO tenants (id, name, uses_server, created_by, created_at) VALUES ('default', 'My organisation', "
               + ("true" if op.get_bind().dialect.name == "postgresql" else "1") + ", 'system', CURRENT_TIMESTAMP)")
    op.create_table('tenant_members', sa.Column('tenant_id', sa.String(36), sa.ForeignKey('tenants.id', ondelete='CASCADE'), primary_key=True),
                    sa.Column('user', sa.String(120), sa.ForeignKey('accounts.user', ondelete='CASCADE'), primary_key=True),
                    sa.Column('is_admin', sa.Boolean(), nullable=False), sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_tenant_members_user', 'tenant_members', ['user'])
    op.execute('INSERT INTO tenant_members (tenant_id, "user", is_admin, created_at) SELECT \'default\', "user", is_admin, created_at FROM accounts')
    op.execute('ALTER TABLE accounts RENAME COLUMN is_admin TO is_platform_admin')
    op.add_column('workspaces', sa.Column('tenant_id', sa.String(36), nullable=False, server_default='default'))
    op.create_index('ix_workspaces_tenant_id', 'workspaces', ['tenant_id'])
    op.drop_index('ix_workspaces_name', 'workspaces', if_exists=True)      # a database from the first delivery has none
    op.create_index('ix_workspaces_name', 'workspaces', ['name'])
    op.create_index('uq_workspace_name', 'workspaces', ['tenant_id', 'name'], unique=True)
    op.add_column('llm_calls', sa.Column('tenant_id', sa.String(36), nullable=False, server_default='default'))
    op.create_index('ix_llm_calls_tenant_id', 'llm_calls', ['tenant_id'])
    op.add_column('audit_events', sa.Column('tenant_id', sa.String(36), nullable=True))
    op.create_index('ix_audit_events_tenant_id', 'audit_events', ['tenant_id'])
    op.add_column('sign_ins', sa.Column('tenant_id', sa.String(36), nullable=True))


def downgrade() -> None:
    op.drop_column('sign_ins', 'tenant_id')
    for table in ('audit_events', 'llm_calls'):
        op.drop_index(f'ix_{table}_tenant_id', table)
        op.drop_column(table, 'tenant_id')
    for name in ('uq_workspace_name', 'ix_workspaces_name', 'ix_workspaces_tenant_id'):
        op.drop_index(name, 'workspaces')
    op.create_index('ix_workspaces_name', 'workspaces', ['name'], unique=True)
    op.drop_column('workspaces', 'tenant_id')
    op.execute('ALTER TABLE accounts RENAME COLUMN is_platform_admin TO is_admin')
    op.drop_table('tenant_members')
    op.drop_table('tenants')
