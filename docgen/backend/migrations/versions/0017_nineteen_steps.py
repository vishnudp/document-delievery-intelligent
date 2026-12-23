"""19 steps: the diagrams are drawn in the document check, and the GAP review gate is gone (GAP analysis is an optional check).

The old steps 14 and 15 leave every run; the old steps 16 to 21 become 14 to 19.

Revision ID: 0017
Revises: 0016
"""
import json

from alembic import op
import sqlalchemy as sa


revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None

KEYS = {'gate_e_documents': 'gate_d_documents', 'gate_f_publish': 'gate_e_publish'}


def new(no):
    return no - 2 if isinstance(no, int) and no >= 16 else no


def moved(detail: dict) -> dict:
    """The step numbers inside an entry of the history."""
    d = dict(detail)
    if d.get('stage_no') in (14, 15):
        d['removed_step'] = d.pop('stage_no')
    for k in ('stage_no', 'return_to', 'returned_to'):
        if k in d:
            d[k] = new(d[k])
    if isinstance(d.get('stale'), list):
        d['stale'] = [new(n) for n in d['stale'] if n not in (14, 15)]
    if isinstance(d.get('before'), dict):
        d['before'] = {str(new(int(n))): s for n, s in d['before'].items() if int(n) not in (14, 15)}
    return d


def upgrade() -> None:
    db = op.get_bind()
    q = lambda sql, **p: db.execute(sa.text(sql), p)      # noqa: E731
    # A run that stood at one of the two steps goes on with the document check.
    q("UPDATE stage_runs SET status = 'ready' WHERE stage_no = 16 AND status = 'locked' AND run_id IN "
      "(SELECT run_id FROM stage_runs WHERE stage_no = 13 AND status = 'completed')")
    q("UPDATE stage_runs SET status = 'stale' WHERE stage_no = 16 AND status = 'completed' AND run_id IN "
      "(SELECT run_id FROM stage_runs WHERE stage_no IN (14, 15) AND status <> 'completed')")
    q("DELETE FROM stage_events WHERE stage_no IN (14, 15)")
    q("DELETE FROM stage_runs WHERE stage_no IN (14, 15)")
    q("UPDATE approvals SET stage_no = 13, comment = 'GAP review, a step that no longer exists. ' || comment WHERE stage_no = 15")
    q("UPDATE approvals SET return_to = return_to - 2 WHERE return_to >= 16")
    calls = sa.inspect(db).has_table('llm_calls')      # the very first version had none
    if calls:
        q("UPDATE llm_calls SET stage_no = 0 WHERE stage_no IN (14, 15)")     # calls of the GAP analysis: they belong to no step
    for no in range(16, 22):        # one after the other: a run has each number once
        for table in ('stage_runs', 'stage_events', 'approvals', *(['llm_calls'] if calls else [])):
            q(f"UPDATE {table} SET stage_no = :b WHERE stage_no = :a", a=no, b=no - 2)
    for a, b in KEYS.items():
        q("UPDATE stage_runs SET stage_key = :b WHERE stage_key = :a", a=a, b=b)
    for eid, detail in (q("SELECT id, detail FROM audit_events").all() if sa.inspect(db).has_table('audit_events') else []):
        d = json.loads(detail) if isinstance(detail, str) else detail
        if isinstance(d, dict) and (m := moved(d)) != d:
            q("UPDATE audit_events SET detail = :d WHERE id = :i", d=json.dumps(m), i=eid)


def downgrade() -> None:
    raise NotImplementedError("Two steps were removed with their history. Restore the copy of the database made before this version.")
