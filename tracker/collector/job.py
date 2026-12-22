"""One collection run, shared by the CLI (`collect --once`), GitHub Actions and Vercel Schedules.

Week 7, task A implements it. Contract:
- Takes a database lock first (PostgreSQL advisory lock; always granted on SQLite). If another
  run holds it, returns at once with ``skipped=True`` and makes no API call.
- Planned timetable hours already fetched are read back from the database (table
  ``plan_hours`` records which hours were fetched); only missing hours are fetched.
- Then fetches the change feed per station, merges and upserts, like ``Poller.poll_changes``.
- Reads from the database are kept small: Neon's free plan allows 5 GB of transfer a month.
  Only stops the feed mentions are read, once; writes do not count. Measure changes here with
  ``_tools/measure_transfer.py``.
- API calls are spaced at least ``min_interval`` seconds apart (free quota: 60 per minute).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from tracker.collector.client import TimetablesClient
from tracker.collector.parser import BERLIN, Event, Stop, parse_timetable
from tracker.collector.poller import CycleResult, archive_quietly, merge_window, window_hours
from tracker.collector.retry import call_with_retries
from tracker.db.lock import collection_lock
from tracker.db.models import PlanHour, StopEvent
from tracker.db.retention import RollupReport, roll_up, rolled_until
from tracker.db.store import stop_values, upsert_stops
from tracker.routing.legs import LegBuildReport, build_legs, prune_legs

logger = logging.getLogger("tracker.collector")

STALE_MINUTES = 60  # /status calls data stale after this long without a saved stop
PLAN_MAX_AGE = timedelta(hours=6)  # plans change rarely; fetch an hour again after this long
ROTATE_MINUTES = 5  # the starting station moves one place per this many minutes
OUT_OF_TIME = "out of time"


@dataclass(frozen=True)
class CollectionReport:
    skipped: bool  # another run held the lock
    results: list[CycleResult] = field(default_factory=list)  # one per station unless skipped
    rollup: RollupReport | None = None  # None when skipped, out of time or failed
    legs: LegBuildReport | None = None  # same


def run_once(
    client: TimetablesClient,
    session_factory: sessionmaker[Session],
    *,
    stations: Mapping[str, str],
    archive_dir: Path | None = None,
    min_interval: float = 1.25,  # <= 48 requests per minute; another trigger shares the key
    clock: Callable[[], datetime] = lambda: datetime.now(BERLIN),
    sleep: Callable[[float], None] = time.sleep,
    deadline_seconds: float = 240.0,
    max_stale_refresh: int = 1,
) -> CollectionReport:
    """Run one collection (see the module docstring).

    Time budget: before each station, if more than ``deadline_seconds`` have passed on
    ``clock``, the remaining stations get ``CycleResult(error="out of time")``. The starting
    station rotates every ``ROTATE_MINUTES`` so the same stations are not always the starved ones.
    Plan hours never fetched are always fetched; hours older than PLAN_MAX_AGE are refreshed at
    most ``max_stale_refresh`` per station and run (oldest first), which spreads the refresh.
    """
    client.configure_throttle(min_interval, sleep)
    with session_factory() as lock_session, collection_lock(lock_session) as acquired:
        if not acquired:
            return CollectionReport(skipped=True)
        now = clock()
        hours = window_hours(now)
        items = list(stations.items())
        shift = (int(now.timestamp()) // 60 // ROTATE_MINUTES) % len(items) if items else 0
        done: dict[str, CycleResult] = {}
        for eva, name in items[shift:] + items[:shift]:
            if (clock() - now).total_seconds() > deadline_seconds:
                logger.warning("collect %s (%s): out of time", name, eva)
                done[eva] = CycleResult(eva, error=OUT_OF_TIME)
                continue
            done[eva] = _run_station(
                client, session_factory, eva, name, hours, now, archive_dir, sleep, max_stale_refresh
            )
        rollup = legs = None
        time_left = lambda: (clock() - now).total_seconds() <= deadline_seconds  # noqa: E731
        if time_left():
            rollup = _roll_up(session_factory, now, time_left)
        if time_left():
            legs = _build_legs(session_factory, now, time_left)
    return CollectionReport(skipped=False, results=[done[eva] for eva, _ in items], rollup=rollup, legs=legs)


def _build_legs(
    session_factory: sessionmaker[Session], now: datetime, time_left: Callable[[], bool]
) -> LegBuildReport | None:
    """Fold finished runs into leg_services, then prune. Never raises."""
    try:
        with session_factory() as session:
            report = build_legs(session, now, time_left=time_left)
        with session_factory() as session:
            if (until := rolled_until(session)) is not None:
                prune_legs(session, until)
        return report
    except Exception as exc:
        logger.warning("leg build failed: %s", str(exc) or type(exc).__name__)
        return None


def _roll_up(
    session_factory: sessionmaker[Session], now: datetime, time_left: Callable[[], bool]
) -> RollupReport | None:
    """Retention in its own session. Never raises: a failed rollup must not fail collection."""
    try:
        with session_factory() as session:
            return roll_up(session, now, time_left=time_left)
    except Exception as exc:
        logger.warning("rollup failed: %s", str(exc) or type(exc).__name__)
        return None


def _run_station(client, session_factory, eva, name, hours, now, archive_dir, sleep, max_stale_refresh) -> CycleResult:
    """Plans (missing hours only), then changes, for one station. Never raises."""
    plan_error: str | None = None
    try:
        with session_factory() as session:
            plan_error = _fetch_missing_plans(
                client, session, eva, name, hours, now, archive_dir, sleep, max_stale_refresh
            )
            saved = _poll_changes(client, session, eva, name, hours, now, archive_dir, sleep)
    except Exception as exc:  # one broken station must not stop the others
        error = str(exc) or type(exc).__name__
        logger.warning("collect %s (%s) failed: %s", name, eva, error)
        return CycleResult(eva, error=error)
    if plan_error:
        logger.warning("plan %s (%s) failed: %s", name, eva, plan_error)
        return CycleResult(eva, stops_saved=saved, error=f"plan: {plan_error}")
    logger.info("collect %s (%s): %d stops saved", name, eva, saved)
    return CycleResult(eva, stops_saved=saved)


def _fetch_missing_plans(
    client, session, eva, name, hours, now, archive_dir, sleep, max_stale_refresh
) -> str | None:
    """Fetch plan hours not recorded (or older than PLAN_MAX_AGE). Returns an error text or None.

    Stops are stored at once and the hour is recorded, so a failure later keeps earlier hours.
    Stops already in the database are left as they are: they may hold newer change data. So a
    stale-plan refresh only adds new stop ids; changed planned times of existing rows are not
    updated (the change feed covers delays). At most ``max_stale_refresh`` stale hours are
    refreshed per call, oldest first; hours never fetched are always fetched.
    """
    known = {
        _utc(row.hour_start): _utc(row.fetched_at)
        for row in session.scalars(
            select(PlanHour).where(PlanHour.eva == eva, PlanHour.hour_start.in_([_db_time(h) for h in hours]))
        )
    }
    cutoff = now.astimezone(timezone.utc) - PLAN_MAX_AGE
    stale = sorted((known[h], h) for h in hours if h in known and known[h] < cutoff)
    refresh = {hour for _, hour in stale[: max(max_stale_refresh, 0)]}
    for hour in hours:
        if hour in known and hour not in refresh:
            continue
        try:
            xml = call_with_retries(lambda: client.plan(eva, hour), sleep=sleep)
            stops = parse_timetable(xml).stops
            archive_quietly(archive_dir, eva, f"plan_{hour.astimezone(BERLIN):%y%m%d%H}", now, xml)
            _insert_new(session, eva, name, stops)
            _record_hour(session, eva, hour, now, len(stops), exists=hour in known)
            session.commit()
        except Exception as exc:
            session.rollback()
            return str(exc) or type(exc).__name__
    return None


def _insert_new(session: Session, eva: str, name: str, stops: list[Stop]) -> None:
    ids = [s.stop_id for s in stops]
    present = set(session.scalars(select(StopEvent.stop_id).where(StopEvent.eva == eva, StopEvent.stop_id.in_(ids))))
    upsert_stops(session, eva, name, [s for s in stops if s.stop_id not in present])


def _record_hour(session: Session, eva: str, hour: datetime, now: datetime, count: int, *, exists: bool) -> None:
    if exists:
        row = session.scalars(
            select(PlanHour).where(PlanHour.eva == eva, PlanHour.hour_start == _db_time(hour))
        ).one()
        row.fetched_at, row.stops = _db_time(now), count
    else:
        session.add(PlanHour(eva=eva, hour_start=_db_time(hour), fetched_at=_db_time(now), stops=count))


def _poll_changes(client, session, eva, name, hours, now, archive_dir, sleep) -> int:
    start, end = hours[0], hours[-1] + timedelta(hours=1)
    xml = call_with_retries(lambda: client.full_changes(eva), sleep=sleep)
    archive_quietly(archive_dir, eva, "fchg", now, xml)
    changes = parse_timetable(xml).stops
    mentioned = [change.stop_id for change in changes]
    window = (
        StopEvent.eva == eva, StopEvent.planned_time >= _db_time(start), StopEvent.planned_time < _db_time(end)
    )
    rows = {
        row.stop_id: row
        for row in session.execute(select(*_POLL_COLUMNS).where(*window, StopEvent.stop_id.in_(mentioned)))
    }
    # Every stop in the window was checked now. One the feed does not mention keeps its last
    # known times, but not a cancellation. Both happen in the database, without reading rows.
    saved = session.execute(
        update(StopEvent).where(*window).values(updated_at=_db_time(datetime.now(timezone.utc)), station=name),
        execution_options={"synchronize_session": False},
    ).rowcount
    session.execute(
        update(StopEvent)
        .where(*window, StopEvent.cancelled.is_(True), StopEvent.stop_id.not_in(mentioned))
        .values(cancelled=False),
        execution_options={"synchronize_session": False},
    )
    known = {stop_id: _stop_from_row(row) for stop_id, row in rows.items()}
    extra, changed = [], []
    for stop in merge_window(list(known.values()), changes, start, end):
        row = rows.get(stop.stop_id)
        if row is None:
            extra.append(stop)
        elif (values := stop_values(stop)) != {**stop_values(known[stop.stop_id]), "cancelled": row.cancelled}:
            changed.append({"id": row.id, **values})
    if changed:
        session.execute(update(StopEvent), changed)  # by primary key, returns nothing
    if extra:
        saved += upsert_stops(session, eva, name, extra)
    session.commit()
    return saved


_POLL_COLUMNS = (
    StopEvent.id, StopEvent.stop_id, StopEvent.category, StopEvent.number, StopEvent.line,
    StopEvent.planned_arrival, StopEvent.changed_arrival, StopEvent.planned_departure,
    StopEvent.changed_departure, StopEvent.planned_platform, StopEvent.changed_platform,
    StopEvent.cancelled,
)


def _stop_from_row(row) -> Stop:
    """Rebuild the planned (plus last known changed) stop from its stored row."""
    # status stays None on purpose: the latest change feed decides on cancellation, so a
    # revoked cancellation does not stick. Changed times and platform are carried on purpose: a
    # stop that dropped out of the feed keeps its last known delay.

    def event(planned, changed) -> Event | None:
        if planned is None and changed is None:
            return None
        return Event(
            planned_time=_aware(planned),
            changed_time=_aware(changed),
            planned_platform=row.planned_platform,
            changed_platform=row.changed_platform,
            line=row.line,
            status=None,
        )

    return Stop(
        stop_id=row.stop_id,
        category=row.category,
        number=row.number,
        arrival=event(row.planned_arrival, row.changed_arrival),
        departure=event(row.planned_departure, row.changed_departure),
    )


def _aware(value: datetime | None) -> datetime | None:
    """SQLite returns naive Berlin wall time; PostgreSQL returns aware datetimes."""
    if value is None:
        return None
    return value.replace(tzinfo=BERLIN) if value.tzinfo is None else value.astimezone(BERLIN)


def _utc(value: datetime) -> datetime:
    return _aware(value).astimezone(timezone.utc)


def _db_time(value: datetime) -> datetime:
    """Berlin-aware, like ``upsert_stops``, so SQLite (wall time) and PostgreSQL agree."""
    return value.astimezone(BERLIN)
