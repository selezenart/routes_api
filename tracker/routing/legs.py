"""Precomputed legs for the connection search (week 9, step 2).

Building trip-linked runs from raw stops on every /connections request loads every stop of the
period (~660k rows at 100 stations). Instead each collection run folds newly finished runs into
``leg_services`` (see the model), and the search reads only the services it needs.

Build window: runs whose planned arrival at B is in [built_until - OVERLAP, end), with
end = min(now, built_until + MAX_SPAN). OVERLAP re-checks recent runs, because the collector
keeps updating stops up to ~3 h after they are due (tracker.collector.poller.window_hours).
First build (no state): built_until = Berlin midnight of today - (RAW_DAYS - 1), so a backlog is
built MAX_SPAN at a time over several runs.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

OVERLAP = timedelta(hours=3)
MAX_SPAN = timedelta(hours=24)  # most arrival time one call folds in (bounds backlog work)
MAX_TRIP = timedelta(hours=12)  # longest planned A -> B ride: stops this far before the window are loaded


@dataclass(frozen=True)
class LegBuildReport:
    built_from: datetime | None  # window actually processed; None when nothing was due
    built_until: datetime | None
    runs: int  # runs folded in (new or replaced entries)
    services: int  # leg_services rows inserted or updated


def build_legs(session: Session, now: datetime, *, time_left: Callable[[], bool] = lambda: True) -> LegBuildReport:
    """Fold runs finished in the build window into leg_services. Task A implements this.

    1. Load observed stops (``updated_at >= planned_time``, planned_time < now) at collected
       stations with planned_time in [window_start - MAX_TRIP, window_end), columns as
       ``tracker.routing.search.link_runs`` needs; link them with ``link_runs``.
    2. Keep runs whose planned arrival is in the window. Group them by service key exactly as
       ``build_services`` does (same dep_min/arr_wall/duration/day_type rules).
    3. Load the existing rows for those keys in as few queries as possible (not one per key),
       replace/insert each run's entry by trip, union ``passed``, update ``last_date``,
       ``updated_at``; insert new rows. Then set leg_build_state.built_until = window_end.
    One transaction per call; commit at the end. ``time_left`` is asked before starting.
    Works on SQLite (tests) and PostgreSQL; Berlin-aware datetimes as elsewhere.
    """
    raise NotImplementedError


def prune_legs(session: Session, before: date) -> int:
    """Delete leg_services whose ``last_date`` is before ``before``; returns rows deleted.

    Task A implements this; job.py calls it with retention's ``rolled_until`` after roll_up.
    Old entries inside kept rows are dropped by the next build that touches the row; the
    search filters entries by period anyway.
    """
    raise NotImplementedError
