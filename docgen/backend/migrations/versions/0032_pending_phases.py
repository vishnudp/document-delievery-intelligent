"""pending phases: teams and locations of people, holiday calendars, published reports, connector schedules, tokens per answer

Revision ID: 0032
Revises: 0031
"""
from alembic import op
import sqlalchemy as sa


revision = '0032'
down_revision = '0031'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('di_people', schema=None) as b:
        b.add_column(sa.Column('team', sa.String(length=60), server_default='', nullable=False))
        b.add_column(sa.Column('location', sa.String(length=60), server_default='', nullable=False))

    op.create_table('di_holidays',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('tenant_id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=True),
    sa.Column('location', sa.String(length=60), nullable=False),
    sa.Column('on_date', sa.Date(), nullable=False),
    sa.Column('name', sa.String(length=160), nullable=False),
    sa.Column('created_by', sa.String(length=120), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['project_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'project_id', 'location', 'on_date', name='uq_di_holiday')
    )
    with op.batch_alter_table('di_holidays', schema=None) as b:
        b.create_index(b.f('ix_di_holidays_tenant_id'), ['tenant_id'], unique=False)
        b.create_index(b.f('ix_di_holidays_project_id'), ['project_id'], unique=False)
        b.create_index(b.f('ix_di_holidays_on_date'), ['on_date'], unique=False)

    with op.batch_alter_table('di_reports', schema=None) as b:
        b.add_column(sa.Column('published', sa.JSON(), server_default='{}', nullable=False))

    with op.batch_alter_table('di_sources', schema=None) as b:
        b.add_column(sa.Column('last_pulled_at', sa.DateTime(timezone=True), nullable=True))

    with op.batch_alter_table('as_messages', schema=None) as b:
        b.add_column(sa.Column('tokens_in', sa.Integer(), server_default='0', nullable=False))
        b.add_column(sa.Column('tokens_out', sa.Integer(), server_default='0', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('as_messages', schema=None) as b:
        b.drop_column('tokens_out')
        b.drop_column('tokens_in')
    with op.batch_alter_table('di_sources', schema=None) as b:
        b.drop_column('last_pulled_at')
    with op.batch_alter_table('di_reports', schema=None) as b:
        b.drop_column('published')
    with op.batch_alter_table('di_holidays', schema=None) as b:
        b.drop_index(b.f('ix_di_holidays_on_date'))
        b.drop_index(b.f('ix_di_holidays_project_id'))
        b.drop_index(b.f('ix_di_holidays_tenant_id'))
    op.drop_table('di_holidays')
    with op.batch_alter_table('di_people', schema=None) as b:
        b.drop_column('location')
        b.drop_column('team')
