"""A branch set for a repository, and document types added for single features.

Revision ID: 0006
Revises: 0005
"""
from alembic import op
import sqlalchemy as sa


revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('repositories', sa.Column('branch', sa.String(length=200), nullable=True))
    op.add_column('custom_document_types',
                  sa.Column('optional', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table('custom_document_types', schema=None) as batch_op:
        batch_op.drop_column('optional')
    with op.batch_alter_table('repositories', schema=None) as batch_op:
        batch_op.drop_column('branch')
