"""Engineering Intelligence: files changed and the SonarQube analysis of code changes, evidence of automated test results,
and the results of load tests.

Revision ID: 0039
Revises: 0038
"""
from alembic import op
import sqlalchemy as sa


revision = '0039'
down_revision = '0038'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('di_code_changes', schema=None) as b:
        b.add_column(sa.Column('paths', sa.JSON(), nullable=True))
        b.add_column(sa.Column('quality', sa.JSON(), nullable=True))
    with op.batch_alter_table('di_test_runs', schema=None) as b:
        b.add_column(sa.Column('duration_ms', sa.Float(), nullable=True))
        b.add_column(sa.Column('run_ref', sa.String(length=300), nullable=True))
        b.add_column(sa.Column('evidence', sa.JSON(), nullable=True))
    op.create_table('di_load_results',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('tenant_id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=36), nullable=False),
    sa.Column('release_id', sa.String(length=36), nullable=True),
    sa.Column('run_ref', sa.String(length=300), nullable=False),
    sa.Column('tool', sa.String(length=30), nullable=False),
    sa.Column('environment', sa.String(length=40), nullable=False),
    sa.Column('label', sa.String(length=300), nullable=False),
    sa.Column('samples', sa.Integer(), nullable=False),
    sa.Column('errors', sa.Integer(), nullable=False),
    sa.Column('mean_ms', sa.Float(), nullable=True),
    sa.Column('p50_ms', sa.Float(), nullable=True),
    sa.Column('p90_ms', sa.Float(), nullable=True),
    sa.Column('p95_ms', sa.Float(), nullable=True),
    sa.Column('p99_ms', sa.Float(), nullable=True),
    sa.Column('throughput', sa.Float(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_by', sa.String(length=120), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['project_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['release_id'], ['di_periods.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('di_load_results', schema=None) as b:
        b.create_index('ix_di_load_results_run', ['project_id', 'run_ref'], unique=False)
        b.create_index(b.f('ix_di_load_results_project_id'), ['project_id'], unique=False)
        b.create_index(b.f('ix_di_load_results_release_id'), ['release_id'], unique=False)
        b.create_index(b.f('ix_di_load_results_tenant_id'), ['tenant_id'], unique=False)


def downgrade() -> None:
    op.drop_table('di_load_results')
    with op.batch_alter_table('di_test_runs', schema=None) as b:
        b.drop_column('evidence')
        b.drop_column('run_ref')
        b.drop_column('duration_ms')
    with op.batch_alter_table('di_code_changes', schema=None) as b:
        b.drop_column('quality')
        b.drop_column('paths')
