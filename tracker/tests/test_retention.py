"""roll_up: Berlin day boundaries, additive month rows, deletion rules (offline, SQLite)."""

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from tracker.collector.parser import BERLIN
from tracker.db.models import MonthlyStats, PlanHour, RetentionState, StopEvent
from tracker.db.retention import MAX_DAYS_PER_RUN, RAW_DAYS, roll_up, rolled_until
from tracker.db.session import create_schema, make_engine, make_session_factory

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=BERLIN)  # cutoff day = 2026-12-07
_n = 0


@pytest.fixture
def session():
    engine = make_engine("sqlite:///:memory:")
    create_schema(engine)
    with make_session_factory(engine)() as s:
        yield s


def add(session, planned, *, eva="1", line="ICE 1", delay=0, cancelled=False, observed=True, station="A", **kw):
    """One stop; planned is Berlin-aware. updated_at after planned when observed."""
    global _n
    _n += 1
    planned = planned.astimezone(BERLIN)
    updated = planned + timedelta(minutes=1 if observed else -1)
    session.add(StopEvent(
        eva=eva, stop_id=f"s{_n}", station=station, line=line, cancelled=cancelled,
        updated_at=updated, planned_time=planned, delay_minutes=delay,
        hour_berlin=planned.hour, weekday_berlin=planned.weekday(), **kw,
    ))
    session.commit()


def months(session):
    return {(r.month, r.eva, r.line, r.hour_berlin, r.day_type): r for r in session.scalars(select(MonthlyStats))}


def test_empty_table_is_a_noop(session):
    report = roll_up(session, NOW)
    assert (report.days, report.rows_rolled, report.rows_deleted) == ([], 0, 0)
    assert rolled_until(session) is None


def test_nothing_due_inside_window(session):
    add(session, datetime(2026, 12, 7, 10, 0, tzinfo=BERLIN))  # exactly the cutoff day: kept
    assert RAW_DAYS == 14
    report = roll_up(session, NOW)
    assert report.days == []
    assert session.scalar(select(StopEvent.id)) is not None


def test_counts_match_stats_rules(session):
    day = datetime(2026, 12, 1, 8, 5, tzinfo=BERLIN)  # Tuesday
    add(session, day, delay=0)
    add(session, day, delay=5)  # on time (5 < 6)
    add(session, day, delay=6)  # late
    add(session, day, cancelled=True, delay=30)  # not judged, not in delay sums
    add(session, day, delay=None)  # judged, on_time NULL compare false, no delay
    report = roll_up(session, NOW, max_days=1)
    row = months(session)[(date(2026, 12, 1), "1", "ICE 1", 8, "weekday")]
    assert (row.stops, row.cancelled, row.judged, row.on_time, row.delay_sum, row.delay_count) == (5, 1, 4, 2, 11, 3)
    assert (report.rows_rolled, report.rows_deleted) == (5, 5)
    assert report.days == [date(2026, 12, 1)]
    assert rolled_until(session) == date(2026, 12, 2)


def test_berlin_day_boundary(session):
    add(session, datetime(2026, 12, 1, 23, 59, tzinfo=BERLIN), eva="1")
    add(session, datetime(2026, 12, 2, 0, 0, tzinfo=BERLIN), eva="2")
    report = roll_up(session, NOW, max_days=2)
    assert report.days == [date(2026, 12, 1), date(2026, 12, 2)]
    got = months(session)
    assert {k[1:4] for k in got} == {("1", "ICE 1", 23), ("2", "ICE 1", 0)}


def test_day_boundary_from_utc_instant(session):
    # 22:30 UTC on Nov 30 is 23:30 Berlin Nov 30; 23:30 UTC is 00:30 Berlin Dec 1.
    add(session, datetime(2026, 11, 30, 22, 30, tzinfo=timezone.utc), eva="1")
    add(session, datetime(2026, 11, 30, 23, 30, tzinfo=timezone.utc), eva="2")
    report = roll_up(session, NOW, max_days=1)
    assert report.days == [date(2026, 11, 30)]
    assert {k[1] for k in months(session)} == {"1"}
    assert session.scalars(select(StopEvent.eva)).all() == ["2"]
    assert {k[0] for k in months(session)} == {date(2026, 11, 1)}


def test_month_rows_are_additive_over_two_calls_and_station_is_latest(session):
    add(session, datetime(2026, 12, 1, 8, 0, tzinfo=BERLIN), delay=2, station="Old")
    add(session, datetime(2026, 12, 8 - 6, 8, 0, tzinfo=BERLIN), delay=8, station="New")  # Dec 2
    # Dec 1 and Dec 2 are both Tue/Wed: same row.
    roll_up(session, NOW, max_days=1)
    roll_up(session, NOW, max_days=1)
    (row,) = months(session).values()
    assert (row.stops, row.on_time, row.delay_sum, row.station) == (2, 1, 10, "New")


def test_unobserved_deleted_not_counted(session):
    add(session, datetime(2026, 12, 1, 8, 0, tzinfo=BERLIN), observed=False)
    report = roll_up(session, NOW)
    assert months(session) == {}
    assert (report.rows_rolled, report.rows_deleted) == (0, 1)
    assert session.scalar(select(StopEvent.id)) is None


def test_null_line_becomes_empty_string(session):
    add(session, datetime(2026, 12, 1, 8, 0, tzinfo=BERLIN), line=None)
    roll_up(session, NOW)
    assert [k[2] for k in months(session)] == [""]


def test_weekday_weekend_split(session):
    add(session, datetime(2026, 12, 5, 8, 0, tzinfo=BERLIN))  # Saturday
    add(session, datetime(2026, 12, 4, 8, 0, tzinfo=BERLIN))  # Friday
    roll_up(session, NOW)
    assert {k[4] for k in months(session)} == {"weekend", "weekday"}


def test_null_planned_time_rows_deleted_when_old(session):
    old = datetime(2026, 12, 1, 8, 0, tzinfo=BERLIN)
    add(session, old)
    session.add(StopEvent(eva="1", stop_id="n1", station="A", cancelled=False, updated_at=old))
    session.add(StopEvent(eva="1", stop_id="n2", station="A", cancelled=False, updated_at=old + timedelta(days=3)))
    session.commit()
    report = roll_up(session, NOW, max_days=1)
    assert report.rows_deleted == 2
    assert session.scalars(select(StopEvent.stop_id)).all() == ["n2"]


def test_plan_hours_cleanup(session):
    add(session, datetime(2026, 12, 1, 8, 0, tzinfo=BERLIN))
    fetched = datetime(2026, 12, 1, 9, 0, tzinfo=BERLIN)
    for hour in (datetime(2026, 12, 1, 23, 0, tzinfo=BERLIN), datetime(2026, 12, 2, 0, 0, tzinfo=BERLIN)):
        session.add(PlanHour(eva="1", hour_start=hour, fetched_at=fetched, stops=1))
    session.commit()
    roll_up(session, NOW, max_days=1)
    assert [h.hour_start.replace(tzinfo=None).day for h in session.scalars(select(PlanHour))] == [2]


def test_max_days_cap_and_default(session):
    for d in range(1, 7):
        add(session, datetime(2026, 12, d, 8, 0, tzinfo=BERLIN))
    report = roll_up(session, NOW)
    assert len(report.days) == MAX_DAYS_PER_RUN == 3
    assert rolled_until(session) == date(2026, 12, 4)
    assert len(session.scalars(select(StopEvent.id)).all()) == 3
    assert len(roll_up(session, NOW, max_days=1).days) == 1


def test_second_call_with_nothing_due_is_noop(session):
    add(session, datetime(2026, 12, 1, 8, 0, tzinfo=BERLIN))
    add(session, datetime(2026, 12, 19, 8, 0, tzinfo=BERLIN))
    roll_up(session, NOW, max_days=30)
    before = {k: r.stops for k, r in months(session).items()}
    report = roll_up(session, NOW)
    assert report.days == []
    assert {k: r.stops for k, r in months(session).items()} == before
    assert len(session.scalars(select(StopEvent.id)).all()) == 1


def test_rolled_until_advances_and_state_row_is_single(session):
    add(session, datetime(2026, 12, 1, 8, 0, tzinfo=BERLIN))
    roll_up(session, NOW, max_days=1)
    assert rolled_until(session) == date(2026, 12, 2)
    roll_up(session, NOW, max_days=2)
    assert rolled_until(session) == date(2026, 12, 4)
    assert len(session.scalars(select(RetentionState)).all()) == 1


def test_time_left_stops_between_days(session):
    for d in range(1, 5):
        add(session, datetime(2026, 12, d, 8, 0, tzinfo=BERLIN))
    answers = iter([True, False])
    report = roll_up(session, NOW, time_left=lambda: next(answers))
    assert report.days == [date(2026, 12, 1)]
    assert rolled_until(session) == date(2026, 12, 2)
    assert roll_up(session, NOW, time_left=lambda: False).days == []
