"""A logo and an address for each organisation, and the menu of each project.

The address is the part of a public address that names the organisation. It starts as the name in small letters.

Revision ID: 0027
Revises: 0026
"""
import re

from alembic import op
import sqlalchemy as sa


revision = '0027'
down_revision = '0026'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('tenants', sa.Column('address', sa.String(60), nullable=True))
    op.add_column('tenants', sa.Column('logo', sa.LargeBinary(), nullable=True))
    op.add_column('tenants', sa.Column('logo_mark', sa.String(16), nullable=True))
    db, taken = op.get_bind(), set()
    for tid, name in db.execute(sa.text('SELECT id, name FROM tenants ORDER BY created_at, id')).all():
        base = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:50].strip('-') or 'organisation'
        address = next(x for x in (base, *(f'{base}-{n}' for n in range(2, 100000))) if x not in taken)
        taken.add(address)
        db.execute(sa.text('UPDATE tenants SET address = :a WHERE id = :i'), {'a': address, 'i': tid})
    op.create_index('uq_tenant_address', 'tenants', ['address'], unique=True)
    op.add_column('workspaces', sa.Column('menu_off', sa.JSON(), nullable=False, server_default='[]'))


def downgrade() -> None:
    op.drop_column('workspaces', 'menu_off')
    op.drop_index('uq_tenant_address', 'tenants')
    for name in ('logo_mark', 'logo', 'address'):
        op.drop_column('tenants', name)
