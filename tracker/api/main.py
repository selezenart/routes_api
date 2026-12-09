"""FastAPI app factory. ``uvicorn tracker.api.main:app``."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from datetime import datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session, sessionmaker

from tracker.api.deps import BERLIN
from tracker.api.routes import router
from tracker.config import load_settings
from tracker.db.session import make_engine, make_session_factory

# one INFO line per DB API call would flood the logs of /internal/collect
for _noisy in ("httpx", "httpcore"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

_lazy_factory: sessionmaker[Session] | None = None


def default_clock() -> datetime:
    return datetime.now(BERLIN)


def lazy_session() -> Session:
    """Session from an engine built on first use, so importing this module never connects."""
    global _lazy_factory
    if _lazy_factory is None:
        _lazy_factory = make_session_factory(make_engine(load_settings(require_api=False).database_url))
    return _lazy_factory()


def create_app(
    session_factory: Callable[[], Session],
    clock: Callable[[], datetime] = default_clock,
    cors_origins: Sequence[str] | None = None,
) -> FastAPI:
    """App with GET-only CORS for ``cors_origins`` (default: settings, ``CORS_ORIGINS`` env)."""
    if cors_origins is None:
        cors_origins = load_settings(require_api=False).cors_origins
    app = FastAPI(title="Bahn Delay Tracker API", description="Delay statistics from Deutsche Bahn Timetables data.")
    app.state.session_factory = session_factory
    app.state.clock = clock
    app.add_middleware(CORSMiddleware, allow_origins=list(cors_origins), allow_methods=["GET"])
    app.include_router(router)
    return app


app = create_app(lazy_session)
