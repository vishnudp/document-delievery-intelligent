"""A busy database must not fail a step because a progress line could not be saved."""
from contextlib import contextmanager

import pytest
from sqlalchemy.exc import OperationalError

from app.pipeline.progress import ProgressReporter


@contextmanager
def locked():
    raise OperationalError("INSERT INTO stage_events", {}, Exception("database is locked"))
    yield


def test_a_locked_database_does_not_fail_the_step(caplog):
    r = ProgressReporter(locked, "run", 13, 1)
    r.emit("Grievance tracking: section 3 of 7 written", pct=40)
    r.tick("tokens", "writing, 140 tokens so far")
    assert "not saved" in caplog.text


def test_other_errors_still_count():
    @contextmanager
    def broken():
        raise ValueError("bug")
        yield
    with pytest.raises(ValueError):
        ProgressReporter(broken, "run", 13, 1).emit("x")
