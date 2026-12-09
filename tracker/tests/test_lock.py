from unittest.mock import MagicMock

import pytest

from sqlalchemy.orm import Session

from tracker.db.lock import COLLECTION_LOCK_KEY, collection_lock
from tracker.db.session import make_engine, make_session_factory


def test_sqlite_always_granted():
    factory = make_session_factory(make_engine("sqlite:///:memory:"))
    with factory() as session, collection_lock(session) as first, collection_lock(session) as second:
        assert first is True and second is True


def _fake_pg_session(granted: bool):
    session = MagicMock(spec=Session)
    session.get_bind.return_value.dialect.name = "postgresql"
    session.execute.return_value.scalar.return_value = granted
    return session


def test_postgres_takes_advisory_xact_lock_and_releases_by_ending_transaction():
    session = _fake_pg_session(True)
    with collection_lock(session) as acquired:
        assert acquired is True
        session.rollback.assert_not_called()
    statement, params = session.execute.call_args.args
    assert "pg_try_advisory_xact_lock" in str(statement)
    assert params == {"key": COLLECTION_LOCK_KEY}
    session.rollback.assert_called_once()


def test_postgres_lock_held_elsewhere_yields_false():
    session = _fake_pg_session(False)
    with collection_lock(session) as acquired:
        assert acquired is False
    session.rollback.assert_called_once()


def test_postgres_releases_when_body_raises():
    session = _fake_pg_session(True)
    try:
        with collection_lock(session):
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    session.rollback.assert_called_once()


def test_postgres_rollback_failure_is_logged_and_does_not_mask_body_error(caplog):
    session = _fake_pg_session(True)
    session.rollback.side_effect = RuntimeError("connection gone")
    with pytest.raises(ValueError):
        with collection_lock(session):
            raise ValueError("original")
    assert "releasing the collection lock failed" in caplog.text
