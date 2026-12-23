"""correlation ids: the request behind an assistant message, a tool call of the assistant and a model call

Revision ID: 0034
Revises: 0033
"""
from alembic import op
import sqlalchemy as sa


revision = '0034'
down_revision = '0033'
branch_labels = None
depends_on = None

TABLES = ('as_messages', 'as_tool_calls', 'llm_calls')


def upgrade() -> None:
    for t in TABLES:
        with op.batch_alter_table(t) as b:
            b.add_column(sa.Column('correlation_id', sa.String(length=64), nullable=True))
            b.create_index(f'ix_{t}_correlation_id', ['correlation_id'])


def downgrade() -> None:
    for t in TABLES:
        with op.batch_alter_table(t) as b:
            b.drop_index(f'ix_{t}_correlation_id')
            b.drop_column('correlation_id')
