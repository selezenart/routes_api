"""Raw-data retention: roll old stop_events up into monthly_stats, then delete them.

Week 9, step 1. Neon free tier is 512 MB; at 100 stations raw rows grow ~19 MB/day, so raw
rows are kept ``RAW_DAYS`` days and older ones survive only as monthly sums.

``rolled_until`` (RetentionState) is the boundary: every Berlin day before it lives only in
monthly_stats, every day from it on only in stop_events. Each day is moved in one transaction
(add to monthly_stats, delete from stop_events, move the boundary), so a stop is never counted
twice and never lost, even if a run dies halfway.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import case, delete, func, select
from sqlalchemy.orm import Session

from tracker.collector.parser import BERLIN
from tracker.db.models import MonthlyStats, PlanHour, RetentionState
from tracker.db.models import StopEvent as S

LATE_MINUTES = 6  # same threshold as tracker.db.stats

RAW_DAYS = 14  # Berlin days of raw stop_events kept, today included
MAX_DAYS_PER_RUN = 3  # bounds one run's work when a backlog exists (first run, outage)


@dataclass(frozen=True)
class RollupReport:
    days: list[date]  # Berlin days rolled up and deleted in this call, oldest first
    rows_rolled: int  # observed stop_events added to monthly_stats
    rows_deleted: int  # stop_events deleted (observed or not; includes planned_time NULL rows)


def rolled_until(session: Session) -> date | None:
    """Exclusive Berlin day before which raw stops are gone (only in monthly_stats); None if never."""
    return session.scalar(select(RetentionState.rolled_until).where(RetentionState.id == 1))


def roll_up(
    session: Session, now: datetime, *, max_days: int = MAX_DAYS_PER_RUN,
    time_left: Callable[[], bool] = lambda: True,
) -> RollupReport:
    """Roll up and delete raw days older than the window. Task A implements this.

    Cutoff day = Berlin date of ``now`` minus (RAW_DAYS - 1); days before it are due.
    First day due = ``rolled_until`` if set, else the Berlin day of the oldest planned_time in
    stop_events (nothing to do when the table is empty). At most ``max_days`` days per call,
    oldest first; each day in its own transaction (commit per day):
      1. add that day's observed stops (planned_time in the day, Berlin; updated_at >=
         planned_time) to monthly_stats, keyed by (month, eva, coalesce(line, ''), hour_berlin,
         'weekend' if weekday_berlin >= 5 else 'weekday'); insert or add to existing rows;
      2. delete every stop_events row with planned_time before the next day, and rows with
         planned_time NULL and updated_at before the next day;
      3. delete plan_hours rows with hour_start before the next day;
      4. set rolled_until to the next day.
    Aggregation runs in SQL (INSERT ... SELECT / GROUP BY), works on SQLite and PostgreSQL.
    Cheap when nothing is due: one read of retention_state (plus one MIN on the first run).
    ``time_left`` is asked before each day; when it says no, the call stops (days done stay done).
    Rows for a day before ``rolled_until`` that appear later (the collector never writes them)
    are deleted with the next day, uncounted; stats would not count them either.
    """
    cutoff = now.astimezone(BERLIN).date() - timedelta(days=RAW_DAYS - 1)
    day = rolled_until(session) or _oldest_day(session)
    days: list[date] = []
    rolled = deleted = 0
    while day is not None and day < cutoff and len(days) < max_days and time_left():
        added, removed = _roll_day(session, day, now)
        session.commit()
        days.append(day)
        rolled += added
        deleted += removed
        day += timedelta(days=1)
    return RollupReport(days=days, rows_rolled=rolled, rows_deleted=deleted)


def _midnight(day: date) -> datetime:
    """Berlin midnight, Berlin-aware: SQLite keeps wall time, PostgreSQL the instant."""
    return datetime.combine(day, time(), tzinfo=BERLIN)


def _oldest_day(session: Session) -> date | None:
    oldest = session.scalar(select(func.min(S.planned_time)))
    if oldest is None:
        return None
    # SQLite returns naive Berlin wall time; PostgreSQL returns aware datetimes.
    oldest = oldest.replace(tzinfo=BERLIN) if oldest.tzinfo is None else oldest.astimezone(BERLIN)
    return oldest.date()


def _roll_day(session: Session, day: date, now: datetime) -> tuple[int, int]:
    """Move one Berlin day (see roll_up); returns (observed rows rolled, rows deleted)."""
    start, end = _midnight(day), _midnight(day + timedelta(days=1))
    month = day.replace(day=1)
    day_type = "weekend" if day.weekday() >= 5 else "weekday"
    ok = S.cancelled.is_(False)
    timed = ok & S.delay_minutes.is_not(None)
    line = func.coalesce(S.line, "")
    query = (
        select(
            S.eva,
            line.label("line"),
            S.hour_berlin,
            func.count().label("stops"),
            func.sum(case((S.cancelled, 1), else_=0)).label("cancelled"),
            func.sum(case((ok, 1), else_=0)).label("judged"),
            func.sum(case((ok & (S.delay_minutes < LATE_MINUTES), 1), else_=0)).label("on_time"),
            func.sum(case((timed, S.delay_minutes), else_=0)).label("delay_sum"),
            func.sum(case((timed, 1), else_=0)).label("delay_count"),
        )
        .where(S.planned_time >= start, S.planned_time < end, S.updated_at >= S.planned_time)
        .group_by(S.eva, line, S.hour_berlin)
    )
    names = dict(session.execute(
        select(S.eva, func.max(S.station)).where(S.planned_time >= start, S.planned_time < end).group_by(S.eva)
    ).all())
    # One query for this month's existing rows, not one lookup per group (Neon round trips).
    existing = {
        (row.eva, row.line, row.hour_berlin): row
        for row in session.scalars(
            select(MonthlyStats).where(MonthlyStats.month == month, MonthlyStats.day_type == day_type)
        )
    }
    rolled = 0
    for r in session.execute(query):
        row = existing.get((r.eva, r.line, r.hour_berlin))
        if row is None:
            row = MonthlyStats(
                month=month, eva=r.eva, line=r.line, hour_berlin=r.hour_berlin, day_type=day_type,
                station=names[r.eva], stops=0, cancelled=0, judged=0, on_time=0, delay_sum=0, delay_count=0,
            )
            session.add(row)
        row.station = names[r.eva]
        for column in ("stops", "cancelled", "judged", "on_time", "delay_sum", "delay_count"):
            setattr(row, column, (getattr(row, column) or 0) + int(getattr(r, column) or 0))
        rolled += int(r.stops)
    deleted = session.execute(
        delete(S).where((S.planned_time < end) | (S.planned_time.is_(None) & (S.updated_at < end)))
    ).rowcount
    session.execute(delete(PlanHour).where(PlanHour.hour_start < end))
    state = session.get(RetentionState, 1)
    if state is None:
        session.add(RetentionState(id=1, rolled_until=day + timedelta(days=1), updated_at=now.astimezone(BERLIN)))
    else:
        state.rolled_until, state.updated_at = day + timedelta(days=1), now.astimezone(BERLIN)
    return rolled, deleted
