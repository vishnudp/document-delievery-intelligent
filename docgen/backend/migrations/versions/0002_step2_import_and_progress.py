"""Step 2: import batches and entries; live progress (stage events, stage inputs and progress).

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("stage_runs") as b:
        b.add_column(sa.Column("inputs", sa.JSON(), nullable=True))
        b.add_column(sa.Column("progress", sa.JSON(), nullable=True))

    op.create_table(
        "stage_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.String(36), nullable=False),
        sa.Column("stage_no", sa.Integer(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("level", sa.String(10), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("pct", sa.Float(), nullable=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_stage_events_run_id", "stage_events", ["run_id"])

    op.create_table(
        "import_batches",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("pipeline_runs.id"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("browse_items", sa.JSON(), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("text_sha256", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("stats", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_import_batches_workspace_id", "import_batches", ["workspace_id"])
    op.create_index("ix_import_batches_run_id", "import_batches", ["run_id"])

    op.create_table(
        "import_entries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("batch_id", sa.String(36), sa.ForeignKey("import_batches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("name", sa.String(200), nullable=True),
        sa.Column("aliases", sa.JSON(), nullable=False),
        sa.Column("jira_key", sa.String(40), nullable=True),
        sa.Column("url", sa.String(1000), nullable=True),
        sa.Column("raw_values", sa.JSON(), nullable=False),
        sa.Column("lines", sa.JSON(), nullable=False),
        sa.Column("sources", sa.JSON(), nullable=False),
        sa.Column("merged_count", sa.Integer(), nullable=False),
        sa.Column("notes", sa.JSON(), nullable=False),
        sa.Column("possible_duplicate_of", sa.JSON(), nullable=False),
        sa.Column("included", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("batch_id", "position", name="uq_entry_position"),
    )
    op.create_index("ix_import_entries_batch_id", "import_entries", ["batch_id"])
    op.create_index("ix_import_entries_jira_key", "import_entries", ["jira_key"])


def downgrade() -> None:
    op.drop_table("import_entries")
    op.drop_table("import_batches")
    op.drop_table("stage_events")
    with op.batch_alter_table("stage_runs") as b:
        b.drop_column("progress")
        b.drop_column("inputs")
