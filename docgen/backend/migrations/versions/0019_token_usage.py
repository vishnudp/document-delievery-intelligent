"""How many tokens each model request used, and what it was for.

Only new, empty columns on `llm_calls`. Requests from before have no count; `python -m app.usage_backfill` can fill in those that
a local model answered, from Ollama's own log.

Revision ID: 0019
Revises: 0018
"""
from alembic import op
import sqlalchemy as sa


revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None

INTS = ('input_tokens', 'output_tokens', 'repeated_tokens', 'cached_tokens', 'attempt')
TEXTS = {'model_id': 120, 'tokens_from': 12, 'feature_id': 36, 'master_id': 36, 'doc_code': 2, 'doc_key': 100, 'section': 200, 'document_version_id': 36}


def upgrade() -> None:
    if not sa.inspect(op.get_bind()).has_table('llm_calls'):      # the very first version had none
        op.create_table('llm_calls', sa.Column('id', sa.String(36), primary_key=True), sa.Column('run_id', sa.String(36), nullable=True),
                        sa.Column('stage_no', sa.Integer(), nullable=True), sa.Column('prompt_id', sa.String(120), nullable=False),
                        sa.Column('prompt_version', sa.String(20), nullable=False), sa.Column('model_alias', sa.String(80), nullable=False),
                        sa.Column('provider', sa.String(40), nullable=False), sa.Column('cache_hit', sa.Boolean(), nullable=False),
                        sa.Column('latency_ms', sa.Integer(), nullable=False), sa.Column('guard_ok', sa.Boolean(), nullable=False),
                        sa.Column('guard_report', sa.JSON(), nullable=False), sa.Column('at', sa.DateTime(timezone=True), nullable=False))
    with op.batch_alter_table('llm_calls') as t:
        for c in INTS:
            t.add_column(sa.Column(c, sa.Integer(), nullable=True))
        for c, n in TEXTS.items():
            t.add_column(sa.Column(c, sa.String(n), nullable=True))
        t.add_column(sa.Column('parts', sa.JSON(), nullable=True))
        t.add_column(sa.Column('traced_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_llm_calls_master_id', 'llm_calls', ['master_id'])
    op.create_index('ix_llm_calls_at', 'llm_calls', ['at'])


def downgrade() -> None:
    op.drop_index('ix_llm_calls_at', 'llm_calls')
    op.drop_index('ix_llm_calls_master_id', 'llm_calls')
    with op.batch_alter_table('llm_calls') as t:
        for c in (*INTS, *TEXTS, 'parts', 'traced_at'):
            t.drop_column(c)
