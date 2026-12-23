"""Production and incident intelligence: alerts of monitoring tools, change requests (ServiceNow), and the acknowledgement,
external ids and correlation of incidents.

Revision ID: 0041
Revises: 0040
"""
from alembic import op
import sqlalchemy as sa


revision = '0041'
down_revision = '0040'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('di_change_requests',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('tenant_id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('source', sa.String(length=30), nullable=False),
    sa.Column('number', sa.String(length=60), nullable=False),
    sa.Column('title', sa.String(length=500), nullable=False),
    sa.Column('service', sa.String(length=200), nullable=False),
    sa.Column('environment', sa.String(length=40), nullable=False),
    sa.Column('state', sa.String(length=30), nullable=False),
    sa.Column('risk', sa.String(length=20), nullable=False),
    sa.Column('outcome', sa.String(length=30), nullable=False),
    sa.Column('version', sa.String(length=80), nullable=False),
    sa.Column('item_keys', sa.JSON(), nullable=False),
    sa.Column('planned_start', sa.DateTime(timezone=True), nullable=True),
    sa.Column('planned_end', sa.DateTime(timezone=True), nullable=True),
    sa.Column('actual_start', sa.DateTime(timezone=True), nullable=True),
    sa.Column('actual_end', sa.DateTime(timezone=True), nullable=True),
    sa.Column('url', sa.String(length=500), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['project_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('project_id', 'source', 'number', name='uq_di_change_request')
    )
    with op.batch_alter_table('di_change_requests', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_di_change_requests_project_id'), ['project_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_di_change_requests_tenant_id'), ['tenant_id'], unique=False)

    op.create_table('di_alerts',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('tenant_id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('source', sa.String(length=30), nullable=False),
    sa.Column('external_id', sa.String(length=300), nullable=False),
    sa.Column('title', sa.String(length=500), nullable=False),
    sa.Column('service', sa.String(length=200), nullable=False),
    sa.Column('environment', sa.String(length=40), nullable=False),
    sa.Column('severity', sa.String(length=20), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('metric', sa.String(length=200), nullable=False),
    sa.Column('value', sa.Float(), nullable=True),
    sa.Column('labels', sa.JSON(), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('url', sa.String(length=500), nullable=False),
    sa.Column('incident_id', sa.String(length=36), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['incident_id'], ['di_incidents.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['project_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('project_id', 'source', 'external_id', name='uq_di_alert')
    )
    with op.batch_alter_table('di_alerts', schema=None) as batch_op:
        batch_op.create_index('ix_di_alerts_firing', ['project_id', 'status', 'started_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_di_alerts_incident_id'), ['incident_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_di_alerts_project_id'), ['project_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_di_alerts_tenant_id'), ['tenant_id'], unique=False)

    with op.batch_alter_table('di_incidents', schema=None) as batch_op:
        batch_op.add_column(sa.Column('acknowledged_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('external', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('correlation', sa.JSON(), nullable=True))



def downgrade() -> None:
    with op.batch_alter_table('di_incidents', schema=None) as batch_op:
        batch_op.drop_column('correlation')
        batch_op.drop_column('external')
        batch_op.drop_column('acknowledged_at')

    with op.batch_alter_table('di_alerts', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_di_alerts_tenant_id'))
        batch_op.drop_index(batch_op.f('ix_di_alerts_project_id'))
        batch_op.drop_index(batch_op.f('ix_di_alerts_incident_id'))
        batch_op.drop_index('ix_di_alerts_firing')

    op.drop_table('di_alerts')
    with op.batch_alter_table('di_change_requests', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_di_change_requests_tenant_id'))
        batch_op.drop_index(batch_op.f('ix_di_change_requests_project_id'))

    op.drop_table('di_change_requests')
