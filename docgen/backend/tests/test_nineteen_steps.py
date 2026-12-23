"""Runs made with 21 steps keep their progress when the diagram step and the GAP gate are taken out."""
import json
import sqlite3

import pytest
from alembic import command

from app.db import make_engine
from app.migrate import alembic_config


@pytest.mark.parametrize("at, want", [
    ({n: "completed" for n in range(1, 21)}, {14: "completed", 15: "completed", 18: "completed", 19: "locked"}),       # a finished run
    ({n: "completed" for n in range(1, 13)} | {13: "failed"}, {13: "failed", 14: "locked"}),
    ({n: "completed" for n in range(1, 14)} | {14: "ready"}, {13: "completed", 14: "ready", 15: "locked"}),             # it stood at the diagrams
    ({n: "completed" for n in range(1, 15)} | {15: "awaiting_review"}, {14: "ready", 15: "locked"}),                    # it waited for the GAP review
])
def test_old_runs_go_on(tmp_path, at, want):
    path = tmp_path / "old.db"
    cfg = alembic_config(make_engine(f"sqlite:///{path}"))
    command.upgrade(cfg, "0016")
    db = sqlite3.connect(path)
    db.execute("PRAGMA foreign_keys = OFF")
    for n in range(1, 22):
        db.execute("INSERT INTO stage_runs (id, run_id, stage_no, stage_key, status, attempt, warnings) VALUES (?, 'r', ?, ?, ?, 1, '[]')",
                   (f"s{n}", n, {17: "gate_e_documents"}.get(n, f"k{n}"), at.get(n, "locked")))
    for n, back in ((17, 13), (19, 17), (15, None)):
        db.execute("INSERT INTO approvals (id, run_id, stage_no, decision, actor, roles, comment, return_to, at) VALUES (?, 'r', ?, 'approve', 'a', '[]', 'ok', ?, '2026-12-01')", (f"a{n}", n, back))
    db.execute("INSERT INTO audit_events (id, run_id, actor, action, detail, at) VALUES ('e', 'r', 'a', 'stage.reopened', ?, '2026-12-01')",
               (json.dumps({"stage_no": 13, "stale": [14, 15, 16, 17], "before": {"13": "completed", "14": "completed", "17": "awaiting_review"}}),))
    db.commit()
    db.close()
    command.upgrade(cfg, "head")
    db = sqlite3.connect(path)
    got = dict(db.execute("SELECT stage_no, status FROM stage_runs"))
    assert sorted(got) == list(range(1, 20)) and {n: got[n] for n in want} == want
    assert db.execute("SELECT stage_key FROM stage_runs WHERE stage_no = 15").fetchone()[0] == "gate_d_documents"
    assert sorted(db.execute("SELECT stage_no, return_to FROM approvals").fetchall(), key=str) == [(13, None), (15, 13), (17, 15)]
    d = json.loads(db.execute("SELECT detail FROM audit_events").fetchone()[0])
    assert d == {"stage_no": 13, "stale": [14, 15], "before": {"13": "completed", "15": "awaiting_review"}}
