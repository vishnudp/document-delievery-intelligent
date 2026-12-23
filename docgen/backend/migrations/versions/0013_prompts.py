"""What each section of a document says can be changed for a project, and for one feature.

Revision ID: 0013
Revises: 0012
"""
from alembic import op
import sqlalchemy as sa


revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('prompt_versions') as t:
        t.add_column(sa.Column('sections', sa.JSON(), nullable=False, server_default='{}'))
    with op.batch_alter_table('master_features') as t:
        t.add_column(sa.Column('prompts', sa.JSON(), nullable=False, server_default='{}'))


def downgrade() -> None:
    with op.batch_alter_table('master_features') as t:
        t.drop_column('prompts')
    with op.batch_alter_table('prompt_versions') as t:
        t.drop_column('sections')
