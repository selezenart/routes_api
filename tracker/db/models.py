from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Index, Integer, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class StopEvent(Base):
    """One train stopping at one station, with planned and latest known times."""

    __tablename__ = "stop_events"
    __table_args__ = (
        UniqueConstraint("eva", "stop_id", name="uq_stop_events_eva_stop_id"),
        Index("ix_stop_events_eva_planned_time", "eva", "planned_time"),
        Index("ix_stop_events_line_planned_time", "line", "planned_time"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    eva: Mapped[str] = mapped_column(String(16), index=True)
    stop_id: Mapped[str] = mapped_column(String(64))
    station: Mapped[str] = mapped_column(String(128))
    category: Mapped[str | None] = mapped_column(String(16))
    number: Mapped[str | None] = mapped_column(String(16))
    line: Mapped[str | None] = mapped_column(String(32), index=True)
    planned_arrival: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    changed_arrival: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    planned_departure: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    changed_departure: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    planned_platform: Mapped[str | None] = mapped_column(String(8))
    changed_platform: Mapped[str | None] = mapped_column(String(8))
    cancelled: Mapped[bool] = mapped_column(default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Precomputed for stats: main event (departure, else arrival) and its Berlin hour/weekday.
    planned_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delay_minutes: Mapped[int | None] = mapped_column(Integer)
    hour_berlin: Mapped[int | None] = mapped_column(SmallInteger)
    weekday_berlin: Mapped[int | None] = mapped_column(SmallInteger)  # 0 = Monday

    @property
    def arrival_delay(self) -> int | None:
        return _delay(self.planned_arrival, self.changed_arrival)

    @property
    def departure_delay(self) -> int | None:
        return _delay(self.planned_departure, self.changed_departure)


def _delay(planned: datetime | None, changed: datetime | None) -> int | None:
    if planned is None:
        return None
    if changed is None:
        return 0
    return int((changed - planned).total_seconds() // 60)


class PlanHour(Base):
    """A planned-timetable hour already fetched for a station, so it is not fetched again."""

    __tablename__ = "plan_hours"

    eva: Mapped[str] = mapped_column(String(16), primary_key=True)
    hour_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    stops: Mapped[int] = mapped_column(Integer)  # planned stops that hour had


class MonthlyStats(Base):
    """Stop counts rolled up from stop_events older than the raw window (week 9, step 1).

    One row per (Berlin month, station, line, Berlin hour, day type). Only observed stops are
    rolled up (``updated_at >= planned_time``, same rule as tracker.db.stats). ``line`` is ''
    for stops without a line (a primary key column cannot be NULL). Sums are additive: rolling
    up another day adds to the row, so a month fills day by day.
    """

    __tablename__ = "monthly_stats"

    month: Mapped[date] = mapped_column(Date, primary_key=True)  # first day of the Berlin month
    eva: Mapped[str] = mapped_column(String(16), primary_key=True)
    line: Mapped[str] = mapped_column(String(32), primary_key=True)  # '' = no line
    hour_berlin: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    day_type: Mapped[str] = mapped_column(String(8), primary_key=True)  # 'weekday' | 'weekend'
    station: Mapped[str] = mapped_column(String(128))  # latest name seen
    stops: Mapped[int] = mapped_column(Integer)  # observed stops
    cancelled: Mapped[int] = mapped_column(Integer)
    judged: Mapped[int] = mapped_column(Integer)  # not cancelled
    on_time: Mapped[int] = mapped_column(Integer)  # not cancelled and delay < LATE_MINUTES
    delay_sum: Mapped[int] = mapped_column(Integer)  # sum of delay_minutes over judged, non-null
    delay_count: Mapped[int] = mapped_column(Integer)  # how many delays delay_sum adds up


class RetentionState(Base):
    """Single row (id = 1): raw stop_events before ``rolled_until`` (Berlin day) were rolled up
    into monthly_stats and deleted. No row = nothing rolled up yet."""

    __tablename__ = "retention_state"

    id: Mapped[int] = mapped_column(primary_key=True)
    rolled_until: Mapped[date] = mapped_column(Date)  # exclusive
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LegService(Base):
    """Precomputed leg service (week 9, step 2): one line from collected station A to B at the
    same planned times of day and day type, with its recent runs packed in.

    Key as ``tracker.routing.search.build_services``: (line, from_eva, to_eva, dep_min,
    arr_wall, day_type). ``runs`` is JSON text, a list of ``[date, delay, trip]``: Berlin date of
    the departure at A (``YYYY-MM-DD``), arrival delay at B in minutes (null = cancelled at A or
    B), trip id; one entry per trip (a later build replaces the entry of the same trip), sorted by
    date then trip. ``passed`` is the comma-joined set of collected stations any run stopped at
    between A and B ('' if none). ``last_date`` = newest entry date (for pruning).
    """

    __tablename__ = "leg_services"
    __table_args__ = (
        UniqueConstraint(
            "line", "from_eva", "to_eva", "dep_min", "arr_wall", "day_type", name="uq_leg_services_key"
        ),
        Index("ix_leg_services_from", "from_eva", "day_type"),
        Index("ix_leg_services_to", "to_eva", "day_type"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    line: Mapped[str] = mapped_column(String(32))
    from_eva: Mapped[str] = mapped_column(String(16))
    to_eva: Mapped[str] = mapped_column(String(16))
    dep_min: Mapped[int] = mapped_column(SmallInteger)  # planned departure at A, Berlin minutes
    arr_wall: Mapped[int] = mapped_column(SmallInteger)  # planned arrival at B, Berlin minutes
    duration: Mapped[int] = mapped_column(SmallInteger)  # planned minutes A -> B (UTC instants)
    day_type: Mapped[str] = mapped_column(String(8))  # 'weekday' | 'weekend'
    passed: Mapped[str] = mapped_column(Text, default="")
    runs: Mapped[str] = mapped_column(Text)  # JSON, see class docstring
    last_date: Mapped[date] = mapped_column(Date)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LegBuildState(Base):
    """Single row (id = 1): runs whose planned arrival at B is before ``built_until`` were
    folded into leg_services (minus the re-check overlap, see tracker.routing.legs)."""

    __tablename__ = "leg_build_state"

    id: Mapped[int] = mapped_column(primary_key=True)
    built_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
