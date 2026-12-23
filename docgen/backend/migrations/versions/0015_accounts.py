"""Accounts and sign-in, and what of a project is on the public documentation site.

Revision ID: 0015
Revises: 0014
"""
from alembic import op
import sqlalchemy as sa


revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('workspaces') as t:
        t.add_column(sa.Column('public_site', sa.JSON(), nullable=False, server_default='{}'))
    op.create_table(
        'accounts',
        sa.Column('user', sa.String(120), primary_key=True),
        sa.Column('display_name', sa.String(120), nullable=False),
        sa.Column('password_hash', sa.String(300), nullable=False),
        sa.Column('is_admin', sa.Boolean(), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'sign_ins',
        sa.Column('token_hash', sa.String(64), primary_key=True),
        sa.Column('user', sa.String(120), sa.ForeignKey('accounts.user', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('sign_ins')
    op.drop_table('accounts')
    with op.batch_alter_table('workspaces') as t:
        t.drop_column('public_site')
