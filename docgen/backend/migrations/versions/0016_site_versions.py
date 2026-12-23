"""Which version of each document the docs site shows, for a project and for single features.

Revision ID: 0016
Revises: 0015
"""
from alembic import op
import sqlalchemy as sa


revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ('workspaces', 'master_features'):
        with op.batch_alter_table(table) as t:
            t.add_column(sa.Column('site_versions', sa.JSON(), nullable=False, server_default='{}'))


def downgrade() -> None:
    for table in ('master_features', 'workspaces'):
        with op.batch_alter_table(table) as t:
            t.drop_column('site_versions')
