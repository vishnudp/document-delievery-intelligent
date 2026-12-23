"""Order and parents of features in the docs site.

Revision ID: 0014
Revises: 0013
"""
from alembic import op
import sqlalchemy as sa


revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('master_features') as t:
        t.add_column(sa.Column('parent_id', sa.String(36), nullable=True))
        t.add_column(sa.Column('position', sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('master_features') as t:
        t.drop_column('position')
        t.drop_column('parent_id')
