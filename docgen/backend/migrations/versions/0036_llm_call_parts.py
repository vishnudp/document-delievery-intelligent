"""Which part of the platform a model call was for (pipeline, delivery, assistant) and its project, for usage and cost by part.
Calls before this step came from the pipeline: they keep part empty, which reads as pipeline.

Revision ID: 0036
Revises: 0035
"""
from alembic import op
import sqlalchemy as sa


revision = '0036'
down_revision = '0035'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('llm_calls') as b:
        b.add_column(sa.Column('part', sa.String(length=20), nullable=True))
        b.add_column(sa.Column('project_id', sa.String(length=36), nullable=True))
        b.create_index('ix_llm_calls_part', ['part'])


def downgrade() -> None:
    with op.batch_alter_table('llm_calls') as b:
        b.drop_index('ix_llm_calls_part')
        b.drop_column('project_id')
        b.drop_column('part')
