import os
from typing import Any

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from tracker.db.models import Base


def engine_options(url: str) -> dict[str, Any]:
    """Keyword arguments for ``create_engine``.

    Postgres: psycopg's automatic prepared statements are off, because hosted poolers
    (PgBouncer in transaction mode on Neon or Supabase) break them. On Vercel each function
    instance is short-lived, so connections are not pooled there (the database pooler does
    that); elsewhere stale connections are checked before use.
    """
    if url.startswith("sqlite"):
        return {}
    options: dict[str, Any] = {"connect_args": {"prepare_threshold": None}}
    if os.environ.get("VERCEL"):
        options["poolclass"] = NullPool
    else:
        options["pool_pre_ping"] = True
    return options


def make_engine(url: str) -> Engine:
    """Engine for ``url``. Tables come from Alembic (``alembic upgrade head``)."""
    return create_engine(url, **engine_options(url))


def create_schema(engine: Engine) -> None:
    """Create all tables directly. For tests and local SQLite only; PostgreSQL uses Alembic."""
    Base.metadata.create_all(engine)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)
