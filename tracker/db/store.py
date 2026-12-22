from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from tracker.collector.parser import BERLIN, Event, Stop
from tracker.db.models import StopEvent

_NONE = Event()


def upsert_stops(session: Session, eva: str, station: str, stops: Sequence[Stop]) -> int:
    """Insert new stop events and update known ones. Returns how many were written.

    The caller commits.
    """
    existing = {
        row.stop_id: row
        for row in session.scalars(
            select(StopEvent).where(
                StopEvent.eva == eva,
                StopEvent.stop_id.in_([stop.stop_id for stop in stops]),
            )
        )
    }
    # Berlin-aware so SQLite (wall time) compares updated_at with planned_time consistently.
    now = datetime.now(UTC).astimezone(BERLIN)
    for stop in stops:
        row = existing.get(stop.stop_id)
        if row is None:
            row = existing[stop.stop_id] = StopEvent(eva=eva, stop_id=stop.stop_id)
            session.add(row)
        _fill(row, station, stop, now)
    return len(stops)


def _fill(row: StopEvent, station: str, stop: Stop, now: datetime) -> None:
    row.station = station
    row.updated_at = now
    for name, value in stop_values(stop).items():
        setattr(row, name, value)


def stop_values(stop: Stop) -> dict[str, object]:
    """Column values that depend only on ``stop`` (not on the station name or the save time)."""
    arrival = stop.arrival or _NONE
    departure = stop.departure or _NONE
    local = stop.planned_time.astimezone(BERLIN) if stop.planned_time else None
    return {
        "category": stop.category,
        "number": stop.number,
        "line": stop.line_name or None,
        "planned_arrival": arrival.planned_time,
        "changed_arrival": arrival.changed_time,
        "planned_departure": departure.planned_time,
        "changed_departure": departure.changed_time,
        "planned_platform": departure.planned_platform or arrival.planned_platform,
        "changed_platform": departure.changed_platform or arrival.changed_platform,
        "cancelled": stop.cancelled,
        "planned_time": stop.planned_time,
        "delay_minutes": stop.delay_minutes,
        "hour_berlin": local.hour if local else None,
        "weekday_berlin": local.weekday() if local else None,
    }
