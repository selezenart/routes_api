"""Precomputed legs for the connection search (week 9, step 2).

Building trip-linked runs from raw stops on every /connections request loads every stop of the
period (~660k rows at 100 stations). Instead each collection run folds newly finished runs into
``leg_services`` (see the model), and the search reads only the services it needs.

Build window: runs whose planned arrival at B is in [built_until, end), with
end = min(now - SETTLE, built_until + MAX_SPAN). The collector keeps updating stops up to 3 h
after they are due (tracker.collector.poller.window_hours); SETTLE waits for that, so each run is
folded in once and never re-read. A build is due only when the window spans BUILD_EVERY: each
build also reads MAX_TRIP of earlier stops, and reads are what Neon's free plan limits. So the
search history ends 3 to 15 hours before now, which does not matter for two weeks of runs.
First build (no state): built_until = Berlin midnight of today - (RAW_DAYS - 1), so a backlog is
built MAX_SPAN at a time over several runs.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, select, tuple_
from sqlalchemy.orm import Session

from tracker.collector.parser import BERLIN
from tracker.db.models import LegBuildState, LegService
from tracker.db.models import StopEvent as S
from tracker.db.retention import RAW_DAYS
from tracker.routing.search import Run, _day_type, link_runs
from tracker.stations import STATIONS

SETTLE = timedelta(hours=3)  # stops are final this long after they are due
BUILD_EVERY = timedelta(hours=12)  # smallest window worth a build
MAX_SPAN = timedelta(hours=24)  # most arrival time one call folds in (bounds backlog work)
CHUNK = 150  # rows per tuple-IN query: 6 variables each, stays far below any dialect limit
MAX_TRIP = timedelta(hours=12)  # longest planned A -> B ride: stops this far before the window are loaded


@dataclass(frozen=True)
class LegBuildReport:
    built_from: datetime | None  # window actually processed; None when nothing was due
    built_until: datetime | None
    runs: int  # runs folded in (new or replaced entries)
    services: int  # leg_services rows inserted or updated


def build_legs(session: Session, now: datetime, *, time_left: Callable[[], bool] = lambda: True) -> LegBuildReport:
    """Fold runs finished in the build window into leg_services (see the module docstring).

    One transaction per call; ``time_left`` is asked before starting. Existing rows are loaded
    in chunks by key (not one query per service). Entries are replaced by trip, ``passed`` is
    unioned, entries older than the raw window are dropped from touched rows.
    """
    now = now.astimezone(BERLIN)
    if not time_left():
        return LegBuildReport(None, None, 0, 0)
    state = session.get(LegBuildState, 1)
    if state is None:
        first_day = now.date() - timedelta(days=RAW_DAYS - 1)
        built_until = datetime.combine(first_day, datetime.min.time(), tzinfo=BERLIN)
    else:
        built_until = _aware(state.built_until)
    window_start = built_until
    # On UTC instants: Berlin wall-clock arithmetic can land in the hour skipped in spring.
    start_utc = built_until.astimezone(UTC)
    end_utc = min(now.astimezone(UTC) - SETTLE, start_utc + MAX_SPAN)
    window_end = end_utc.astimezone(BERLIN)
    if end_utc - start_utc < BUILD_EVERY:
        return LegBuildReport(None, None, 0, 0)
    rows = session.execute(
        select(
            S.eva, S.stop_id, S.line, S.cancelled, S.planned_arrival, S.changed_arrival,
            S.planned_departure,
        ).where(
            S.eva.in_(list(STATIONS)),
            # planned_time is the departure: a train that arrives in the window may leave after it
            S.planned_time >= window_start - MAX_TRIP, S.planned_time < window_end + SETTLE,
            S.planned_time < now, S.updated_at >= S.planned_time,
        )
    )
    groups: dict[tuple, list[Run]] = {}
    count = 0
    for run in link_runs(rows):
        if window_start <= run.arrival < window_end:
            groups.setdefault(service_key(run)[0], []).append(run)
            count += 1
    if not time_left():  # stops are loaded: stop before writing, built_until stays
        session.rollback()
        return LegBuildReport(None, None, 0, 0)
    existing = _load_rows(session, list(groups))
    keep_from = (now.date() - timedelta(days=RAW_DAYS - 1)).isoformat()
    changed = 0
    for key, runs in groups.items():
        row = existing.get(key)
        entries: dict[str, list] = {}
        passed: set[str] = set()
        if row is not None:
            entries = {e[2]: e for e in json.loads(row.runs)}
            passed = {p for p in row.passed.split(",") if p}
        for run in runs:
            entries[run.trip] = [run.departure.date().isoformat(), run.arrival_delay, run.trip]
            passed.update(run.passed)
        kept = sorted((e for e in entries.values() if e[0] >= keep_from), key=lambda e: (e[0], e[2]))
        if not kept:  # every entry is older than the raw window
            if row is not None:
                session.delete(row)
                changed += 1
            continue
        values = {
            "runs": json.dumps(kept, separators=(",", ":")),
            "passed": ",".join(sorted(passed)),
            "last_date": date.fromisoformat(kept[-1][0]),
        }
        if row is None:
            line, from_eva, to_eva, dep_min, arr_wall, day_type = key
            session.add(LegService(
                line=line, from_eva=from_eva, to_eva=to_eva, dep_min=dep_min, arr_wall=arr_wall,
                duration=service_key(runs[0])[1], day_type=day_type, updated_at=now, **values,
            ))
            changed += 1
        elif any(getattr(row, name) != value for name, value in values.items()):
            for name, value in values.items():
                setattr(row, name, value)
            row.updated_at = now
            changed += 1
    if state is None:
        session.add(LegBuildState(id=1, built_until=window_end))
    else:
        state.built_until = window_end
    session.commit()
    return LegBuildReport(window_start, window_end, count, changed)


def service_key(run: Run) -> tuple[tuple, int]:
    """((line, from, to, dep_min, arr_wall, day_type), duration) exactly as ``build_services``."""
    dep_min = run.departure.hour * 60 + run.departure.minute
    arr_wall = run.arrival.hour * 60 + run.arrival.minute
    # elapsed minutes on UTC instants: wall-clock subtraction is wrong across DST changes
    duration = int((run.arrival.astimezone(UTC) - run.departure.astimezone(UTC)).total_seconds() // 60)
    key = (run.line, run.from_eva, run.to_eva, dep_min, arr_wall, _day_type(run.departure))
    return key, duration


def _aware(value: datetime) -> datetime:
    """SQLite returns naive Berlin wall time, PostgreSQL aware datetimes."""
    return value.replace(tzinfo=BERLIN) if value.tzinfo is None else value.astimezone(BERLIN)


def _load_rows(session: Session, keys: list[tuple]) -> dict[tuple, LegService]:
    """Existing rows for ``keys`` in chunked tuple-IN queries."""
    cols = (LegService.line, LegService.from_eva, LegService.to_eva, LegService.dep_min,
            LegService.arr_wall, LegService.day_type)
    size = CHUNK
    found: dict[tuple, LegService] = {}
    for i in range(0, len(keys), size):
        for row in session.scalars(select(LegService).where(tuple_(*cols).in_(keys[i:i + size]))):
            found[(row.line, row.from_eva, row.to_eva, row.dep_min, row.arr_wall, row.day_type)] = row
    return found


def prune_legs(session: Session, before: date) -> int:
    """Delete leg_services whose ``last_date`` is before ``before``; returns rows deleted.

    Old entries inside kept rows are dropped by the next build that touches the row; the
    search filters entries by period anyway.
    """
    deleted = session.execute(delete(LegService).where(LegService.last_date < before)).rowcount
    session.commit()
    return deleted
