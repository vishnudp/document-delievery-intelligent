"""A feature can cover several Jira issues.

Revision ID: 0010
Revises: 0009
"""
from alembic import op
import sqlalchemy as sa


revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ('features', 'master_features'):
        op.add_column(table, sa.Column('jira_issues', sa.JSON(), nullable=False, server_default='[]'))


def downgrade() -> None:
    for table in ('features', 'master_features'):
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.drop_column('jira_issues')
