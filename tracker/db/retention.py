"""Raw-data retention: roll old stop_events up into monthly_stats, then delete them.

Week 9, step 1. Neon free tier is 512 MB; at 100 stations raw rows grow ~19 MB/day, so raw
rows are kept ``RAW_DAYS`` days and older ones survive only as monthly sums.

``rolled_until`` (RetentionState) is the boundary: every Berlin day before it lives only in
monthly_stats, every day from it on only in stop_events. Each day is moved in one transaction
(add to monthly_stats, delete from stop_events, move the boundary), so a stop is never counted
twice and never lost, even if a run dies halfway.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from tracker.db.models import RetentionState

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


def roll_up(session: Session, now: datetime, *, max_days: int = MAX_DAYS_PER_RUN) -> RollupReport:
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
    """
    raise NotImplementedError
