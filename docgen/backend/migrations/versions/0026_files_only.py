"""Features that use uploaded files only, without Jira and Confluence. Nothing changes for what is there.

Revision ID: 0026
Revises: 0025
"""
from alembic import op
import sqlalchemy as sa


revision = '0026'
down_revision = '0025'
branch_labels = None
depends_on = None
TABLES = ('import_entries', 'master_features', 'features')


def upgrade() -> None:
    for t in TABLES:
        op.add_column(t, sa.Column('files_only', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    for t in TABLES:
        with op.batch_alter_table(t) as b:
            b.drop_column('files_only')
