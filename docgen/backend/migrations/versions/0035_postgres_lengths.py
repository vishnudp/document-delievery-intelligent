"""Room for "sheet:<source id>" in source_system. PostgreSQL enforces the length; SQLite does not, but its declared type follows
(a database that ran an earlier, PostgreSQL-only version of this step keeps 30 there, which SQLite never checks)

Revision ID: 0035
Revises: 0034
"""
from alembic import op
import sqlalchemy as sa


revision = '0035'
down_revision = '0034'
branch_labels = None
depends_on = None

TABLES = ('di_periods', 'di_work_items', 'di_worklogs', 'di_source_links')


def upgrade() -> None:
    for t in TABLES:
        with op.batch_alter_table(t) as b:
            b.alter_column('source_system', type_=sa.String(length=80), existing_type=sa.String(length=30))


def downgrade() -> None:
    for t in TABLES:
        with op.batch_alter_table(t) as b:
            b.alter_column('source_system', type_=sa.String(length=30), existing_type=sa.String(length=80))
