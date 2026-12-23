"""advanced level of delivery intelligence: leave of people (typed, CSV or from an HR system)

Revision ID: 0033
Revises: 0032
"""
from alembic import op
import sqlalchemy as sa


revision = '0033'
down_revision = '0032'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('di_leave',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('tenant_id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('person_id', sa.String(length=36), nullable=False),
    sa.Column('starts_on', sa.Date(), nullable=False),
    sa.Column('ends_on', sa.Date(), nullable=False),
    sa.Column('days', sa.Float(), nullable=True),
    sa.Column('kind', sa.String(length=40), nullable=False),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('source_id', sa.String(length=120), nullable=True),
    sa.Column('note', sa.Text(), nullable=False),
    sa.Column('created_by', sa.String(length=120), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['person_id'], ['di_people.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('project_id', 'source', 'source_id', name='uq_di_leave_source')
    )
    with op.batch_alter_table('di_leave', schema=None) as b:
        b.create_index(b.f('ix_di_leave_tenant_id'), ['tenant_id'], unique=False)
        b.create_index(b.f('ix_di_leave_project_id'), ['project_id'], unique=False)
        b.create_index(b.f('ix_di_leave_person_id'), ['person_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('di_leave', schema=None) as b:
        b.drop_index(b.f('ix_di_leave_person_id'))
        b.drop_index(b.f('ix_di_leave_project_id'))
        b.drop_index(b.f('ix_di_leave_tenant_id'))
    op.drop_table('di_leave')
