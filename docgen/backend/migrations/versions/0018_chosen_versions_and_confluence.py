"""The docs site shows the versions that people chose, and documents can be written to Confluence.

Until now a newer version appeared by itself. What every project shows at this moment is written down as the choice, so nothing
changes in the docs site today, and nothing changes later unless somebody chooses another version.

Revision ID: 0018
Revises: 0017
"""
import json

from alembic import op
import sqlalchemy as sa


revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None

APPROVED = ('approved', 'published')


def _json(x):
    return (json.loads(x) if isinstance(x, str) else x) or {}


def _shown(rows, choice, mode, approved):
    """The rule before this version. `rows`: (id, status), newest first."""
    if choice == 'hidden' or (mode == 'hidden' and not choice):
        return None
    seen = [r for r in rows if not approved or r[1] in APPROVED]
    if fixed := next((r for r in seen if r[0] == choice), None):
        return fixed[0]
    if mode in ('approved', 'hidden'):
        seen = [r for r in seen if r[1] in APPROVED]
    return seen[0][0] if seen else None


def upgrade() -> None:
    with op.batch_alter_table('workspaces') as t:
        t.add_column(sa.Column('confluence', sa.JSON(), nullable=False, server_default='{}'))
    op.create_table(
        'confluence_pages',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id'), nullable=False),
        sa.Column('master_id', sa.String(36), nullable=False),
        sa.Column('doc_key', sa.String(100), nullable=False),
        sa.Column('space_id', sa.String(40), nullable=False),
        sa.Column('page_id', sa.String(40), nullable=False),
        sa.Column('url', sa.String(1000), nullable=False),
        sa.Column('page_version', sa.Integer(), nullable=False),
        sa.Column('version_id', sa.String(36), nullable=True),
        sa.Column('version', sa.Integer(), nullable=True),
        sa.Column('written_by', sa.String(120), nullable=False),
        sa.Column('written_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('master_id', 'doc_key', name='uq_confluence_page'))
    for c in ('workspace_id', 'master_id', 'page_id'):
        op.create_index(f'ix_confluence_pages_{c}', 'confluence_pages', [c])

    db = op.get_bind()
    q = lambda sql, **p: db.execute(sa.text(sql), p)      # noqa: E731
    docs = {}
    for vid, mid, key, status in q("SELECT id, master_id, COALESCE(doc_key, code), status FROM document_versions WHERE master_id IS NOT NULL "
                                   "ORDER BY version DESC, created_at DESC").all():
        docs.setdefault(mid, {}).setdefault(key, []).append((vid, status))
    project = {i: _json(s).get('mode') or 'latest' for i, s in q("SELECT id, site_versions FROM workspaces").all()}
    for mid, ws, own in q("SELECT id, workspace_id, site_versions FROM master_features").all():
        own = _json(own)
        mode, chosen = own.get('mode') or project.get(ws, 'latest'), own.get('documents') or {}
        documents, readers = {k: v for k, v in chosen.items() if v == 'hidden'}, {}
        for key, rows in docs.get(mid, {}).items():
            team, seen = (_shown(rows, chosen.get(key), mode, a) for a in (False, True))
            if team:
                documents[key] = team
                if seen and seen != team:
                    readers[key] = seen
        if documents or own:
            q("UPDATE master_features SET site_versions = :s WHERE id = :i", i=mid,
              s=json.dumps({'mode': 'hidden' if mode == 'hidden' else None, 'documents': documents, 'readers': readers}))
    q("UPDATE workspaces SET site_versions = :s", s=json.dumps({'mode': 'chosen'}))


def downgrade() -> None:
    op.drop_table('confluence_pages')
    with op.batch_alter_table('workspaces') as t:
        t.drop_column('confluence')
