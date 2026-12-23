"""DevOps and release: the service, commit, artifact, approval and rollback of deployments; build artifacts; the versions
running in each environment (Kubernetes, Argo CD); feature flags (LaunchDarkly); deployment approvals.

Revision ID: 0040
Revises: 0039
"""
from alembic import op
import sqlalchemy as sa


revision = '0040'
down_revision = '0039'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('di_feature_flags',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('tenant_id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('key', sa.String(length=200), nullable=False),
    sa.Column('name', sa.String(length=300), nullable=False),
    sa.Column('environment', sa.String(length=40), nullable=False),
    sa.Column('on', sa.Boolean(), nullable=False),
    sa.Column('rollout', sa.Float(), nullable=True),
    sa.Column('temporary', sa.Boolean(), nullable=False),
    sa.Column('item_keys', sa.JSON(), nullable=False),
    sa.Column('tags', sa.JSON(), nullable=False),
    sa.Column('changed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at_source', sa.DateTime(timezone=True), nullable=True),
    sa.Column('source', sa.String(length=30), nullable=False),
    sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['project_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('project_id', 'key', 'environment', name='uq_di_feature_flag')
    )
    with op.batch_alter_table('di_feature_flags', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_di_feature_flags_project_id'), ['project_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_di_feature_flags_tenant_id'), ['tenant_id'], unique=False)

    op.create_table('di_service_versions',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('tenant_id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('environment', sa.String(length=40), nullable=False),
    sa.Column('service', sa.String(length=120), nullable=False),
    sa.Column('version', sa.String(length=120), nullable=False),
    sa.Column('image', sa.String(length=300), nullable=False),
    sa.Column('revision', sa.String(length=64), nullable=False),
    sa.Column('replicas_ready', sa.Integer(), nullable=True),
    sa.Column('replicas_desired', sa.Integer(), nullable=True),
    sa.Column('health', sa.String(length=20), nullable=False),
    sa.Column('sync_status', sa.String(length=20), nullable=False),
    sa.Column('source', sa.String(length=30), nullable=False),
    sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['project_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('project_id', 'environment', 'service', 'source', name='uq_di_service_version')
    )
    with op.batch_alter_table('di_service_versions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_di_service_versions_project_id'), ['project_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_di_service_versions_tenant_id'), ['tenant_id'], unique=False)

    op.create_table('di_build_artifacts',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('tenant_id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('build_id', sa.String(length=36), nullable=True),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('name', sa.String(length=300), nullable=False),
    sa.Column('version', sa.String(length=120), nullable=False),
    sa.Column('digest', sa.String(length=100), nullable=False),
    sa.Column('size_bytes', sa.Integer(), nullable=True),
    sa.Column('service', sa.String(length=120), nullable=False),
    sa.Column('repo', sa.String(length=200), nullable=False),
    sa.Column('commit_sha', sa.String(length=64), nullable=False),
    sa.Column('url', sa.String(length=500), nullable=False),
    sa.Column('source', sa.String(length=60), nullable=False),
    sa.Column('source_id', sa.String(length=300), nullable=False),
    sa.Column('built_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['build_id'], ['di_builds.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['project_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('project_id', 'source', 'source_id', name='uq_di_build_artifact')
    )
    with op.batch_alter_table('di_build_artifacts', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_di_build_artifacts_build_id'), ['build_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_di_build_artifacts_project_id'), ['project_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_di_build_artifacts_tenant_id'), ['tenant_id'], unique=False)

    op.create_table('di_deployment_approvals',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('tenant_id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('release_id', sa.String(length=36), nullable=True),
    sa.Column('environment', sa.String(length=40), nullable=False),
    sa.Column('service', sa.String(length=120), nullable=False),
    sa.Column('version', sa.String(length=120), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('decision_id', sa.String(length=36), nullable=True),
    sa.Column('checks', sa.JSON(), nullable=False),
    sa.Column('note', sa.Text(), nullable=False),
    sa.Column('requested_by', sa.String(length=120), nullable=False),
    sa.Column('requested_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('decided_by', sa.String(length=120), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('valid_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('deployment_id', sa.String(length=36), nullable=True),
    sa.ForeignKeyConstraint(['project_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['release_id'], ['di_periods.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('di_deployment_approvals', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_di_deployment_approvals_project_id'), ['project_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_di_deployment_approvals_release_id'), ['release_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_di_deployment_approvals_tenant_id'), ['tenant_id'], unique=False)

    with op.batch_alter_table('di_deployments', schema=None) as batch_op:
        batch_op.add_column(sa.Column('service', sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column('commit_sha', sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column('artifact', sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column('approval_id', sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column('failure_reason', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('rollback_of', sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column('duration_s', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('url', sa.String(length=500), nullable=True))



def downgrade() -> None:
    with op.batch_alter_table('di_deployments', schema=None) as batch_op:
        batch_op.drop_column('url')
        batch_op.drop_column('duration_s')
        batch_op.drop_column('rollback_of')
        batch_op.drop_column('failure_reason')
        batch_op.drop_column('approval_id')
        batch_op.drop_column('artifact')
        batch_op.drop_column('commit_sha')
        batch_op.drop_column('service')

    with op.batch_alter_table('di_deployment_approvals', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_di_deployment_approvals_tenant_id'))
        batch_op.drop_index(batch_op.f('ix_di_deployment_approvals_release_id'))
        batch_op.drop_index(batch_op.f('ix_di_deployment_approvals_project_id'))

    op.drop_table('di_deployment_approvals')
    with op.batch_alter_table('di_build_artifacts', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_di_build_artifacts_tenant_id'))
        batch_op.drop_index(batch_op.f('ix_di_build_artifacts_project_id'))
        batch_op.drop_index(batch_op.f('ix_di_build_artifacts_build_id'))

    op.drop_table('di_build_artifacts')
    with op.batch_alter_table('di_service_versions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_di_service_versions_tenant_id'))
        batch_op.drop_index(batch_op.f('ix_di_service_versions_project_id'))

    op.drop_table('di_service_versions')
    with op.batch_alter_table('di_feature_flags', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_di_feature_flags_tenant_id'))
        batch_op.drop_index(batch_op.f('ix_di_feature_flags_project_id'))

    op.drop_table('di_feature_flags')
