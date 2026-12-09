"""Keep two collection runs from overlapping (GitHub Actions and Vercel may fire together)."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import text
from sqlalchemy.orm import Session

logger = logging.getLogger("tracker.collector")

COLLECTION_LOCK_KEY = 7_021_207_001  # arbitrary, fixed for this app


@contextmanager
def collection_lock(session: Session) -> Iterator[bool]:
    """Yield True if this run got the collection lock, False if another run holds it.

    PostgreSQL: a transaction-level advisory lock (``pg_try_advisory_xact_lock``), held while
    ``session`` keeps its transaction open and released when the block ends. Transaction level
    works behind PgBouncer in transaction mode (Neon pooler), where session-level locks do not.
    The lock lives in one open transaction for the whole run, so the server must not cut it:
    keep ``idle_in_transaction_session_timeout`` above the run time (or off) for this role.
    Other databases (SQLite in tests and local use): always granted.
    """
    if session.get_bind().dialect.name != "postgresql":
        yield True
        return
    try:
        granted = bool(session.execute(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": COLLECTION_LOCK_KEY}).scalar())
        yield granted
    finally:
        try:
            session.rollback()  # ends the transaction, which releases the lock
        except Exception as exc:  # never mask the error from the body; the server frees the lock later
            logger.warning("releasing the collection lock failed: %s", exc)
