"""One collection run, shared by the CLI (`collect --once`), GitHub Actions and Vercel Schedules.

Week 7, task A implements it. Contract:
- Takes a database lock first (PostgreSQL advisory lock; always granted on SQLite). If another
  run holds it, returns at once with ``skipped=True`` and makes no API call.
- Planned timetable hours already fetched are read back from the database (table
  ``plan_hours`` records which hours were fetched); only missing hours are fetched.
- Then fetches the change feed per station, merges and upserts, like ``Poller.poll_changes``.
- API calls are spaced at least ``min_interval`` seconds apart (free quota: 60 per minute).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from tracker.collector.client import TimetablesClient
from tracker.collector.parser import BERLIN
from tracker.collector.poller import CycleResult

STALE_MINUTES = 60  # /status calls data stale after this long without a saved stop


@dataclass(frozen=True)
class CollectionReport:
    skipped: bool  # another run held the lock
    results: list[CycleResult] = field(default_factory=list)  # one per station unless skipped


def run_once(
    client: TimetablesClient,
    session_factory: sessionmaker[Session],
    *,
    stations: Mapping[str, str],
    archive_dir: Path | None = None,
    min_interval: float = 1.0,
    clock: Callable[[], datetime] = lambda: datetime.now(BERLIN),
    sleep: Callable[[float], None] = time.sleep,
) -> CollectionReport:
    raise NotImplementedError  # week 7, task A
