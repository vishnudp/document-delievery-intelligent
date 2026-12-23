"""Base for single sign-on: which person of a sign-in service owns which account. One new, empty table; nothing uses it yet.

Revision ID: 0021
Revises: 0020
"""
from alembic import op
import sqlalchemy as sa


revision = '0021'
down_revision = '0020'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('account_identities', sa.Column('provider', sa.String(60), primary_key=True), sa.Column('subject', sa.String(255), primary_key=True),
                    sa.Column('user', sa.String(120), sa.ForeignKey('accounts.user', ondelete='CASCADE'), nullable=False),
                    sa.Column('email', sa.String(320), nullable=False), sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
                    sa.Column('seen_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_account_identities_user', 'account_identities', ['user'])


def downgrade() -> None:
    op.drop_table('account_identities')
