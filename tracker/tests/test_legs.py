"""build_legs / prune_legs on in-memory SQLite, history built with upsert_stops."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import func, select

from tracker.collector.parser import BERLIN, Event, Stop
from tracker.db.models import LegBuildState, LegService, StopEvent
from tracker.db.session import create_schema, make_engine, make_session_factory
from tracker.db.store import upsert_stops
from tracker.routing import legs as legs_module
from tracker.routing.legs import MAX_SPAN, build_legs, prune_legs
from tracker.routing.search import build_services, load_runs

A, C, B = "8000157", "8000096", "8000261"
D1 = datetime(2026, 11, 16, tzinfo=BERLIN)  # Monday
NOW = datetime(2026, 11, 20, 12, 0, tzinfo=BERLIN)
BUILT = datetime(2026, 11, 20, tzinfo=BERLIN)  # NOW - SETTLE is 09:00, too short a window after this


def at(day, hhmm):
    h, m = hhmm.split(":")
    return day.replace(hour=int(h), minute=int(m))


def ev(day, hhmm, late=0, line="RE1", cancelled=False):
    t = at(day, hhmm)
    return Event(planned_time=t, changed_time=t + timedelta(minutes=late) if late else None,
                 line=line, status="c" if cancelled else None)


@pytest.fixture
def session():
    engine = make_engine("sqlite:///:memory:")
    create_schema(engine)
    with make_session_factory(engine)() as session:
        yield session


def train(session, trip, day, stops, line="RE1", observed_at=NOW):
    """stops: (eva, arrival | None, departure | None, arrival late[, cancelled])."""
    for i, (eva, arr, dep, late, *cancelled) in enumerate(stops, start=1):
        cancelled = bool(cancelled and cancelled[0])
        stop = Stop(
            stop_id=f"{trip}-{i}", category="RE", number=trip,
            arrival=ev(day, arr, late, line, cancelled) if arr else None,
            departure=ev(day, dep, 0, line, cancelled) if dep else None,
        )
        upsert_stops(session, eva, "x", [stop])
    for row in session.scalars(select(StopEvent).where(StopEvent.stop_id.like(f"{trip}-%"))):
        row.updated_at = observed_at
    session.commit()


def ab(session, trip, day, late=0, **kwargs):
    train(session, trip, day, [(A, None, "08:00", 0), (B, "09:00", None, late)], **kwargs)


def rows(session):
    return list(session.scalars(select(LegService).order_by(LegService.id)))


def entries(row):
    return json.loads(row.runs)


def test_first_build_folds_runs_and_sets_state(session):
    ab(session, "t1", D1, late=4)
    first = build_legs(session, NOW)  # first window is the oldest raw day, not today
    assert first.runs == 0 and first.built_from == datetime(2026, 11, 7, tzinfo=BERLIN)
    reports = []
    while (report := build_legs(session, NOW)).built_until is not None:
        reports.append(report)
    assert sum(r.runs for r in reports) == 1 and sum(r.services for r in reports) == 1
    (row,) = rows(session)
    assert (row.line, row.from_eva, row.to_eva, row.dep_min, row.arr_wall, row.duration, row.day_type) == (
        "RE1", A, B, 480, 540, 60, "weekday")
    assert entries(row) == [["2026-11-16", 4, "t1"]]
    assert row.last_date == date(2026, 11, 16) and row.passed == ""
    state = session.get(LegBuildState, 1)
    assert state.built_until.replace(tzinfo=BERLIN) == BUILT


def test_runs_before_the_window_are_not_built_and_later_ones_wait(session):
    ab(session, "old", datetime(2026, 11, 1, tzinfo=BERLIN))  # before the 14-day start (11-07)
    ab(session, "t1", D1)
    report = build_legs(session, NOW)  # window 11-07..11-08: neither run
    assert report.runs == 0 and rows(session) == []


def test_backlog_is_built_in_max_span_steps(session):
    ab(session, "t1", D1)
    ab(session, "t2", D1 + timedelta(days=2))
    untils = []
    for _ in range(20):
        report = build_legs(session, NOW)
        if report.built_until is None:
            break
        untils.append(report.built_until)
        assert report.built_until - report.built_from <= MAX_SPAN
    assert untils[-1] == BUILT
    assert [e for r in rows(session) for e in entries(r)] == [
        ["2026-11-16", 0, "t1"], ["2026-11-18", 0, "t2"]]
    assert len(untils) >= 12  # days 11-07 .. 11-20 one day at a time


def test_nothing_due_when_built_up_to_now(session):
    ab(session, "t1", D1)
    while build_legs(session, NOW).built_until is not None:
        pass
    report = build_legs(session, NOW)
    assert report.built_from is None and report.runs == 0


def test_second_build_is_idempotent(session):
    ab(session, "t1", D1, late=3)
    for _ in range(20):
        build_legs(session, NOW)
    first = [(r.runs, r.passed, r.last_date) for r in rows(session)]
    session.get(LegBuildState, 1).built_until = datetime(2026, 11, 16, tzinfo=BERLIN)  # rewind
    session.commit()
    for _ in range(20):
        build_legs(session, NOW)
    assert [(r.runs, r.passed, r.last_date) for r in rows(session)] == first
    assert len(rows(session)) == 1


def test_build_waits_until_stops_are_final_and_the_window_is_worth_it(session):
    ab(session, "t1", D1, late=2)  # arrives 09:00
    session.add(LegBuildState(id=1, built_until=D1))
    session.commit()
    # 14:59: only 11:59 h are settled (now - SETTLE), less than BUILD_EVERY
    early = build_legs(session, at(D1, "14:59"))
    assert early.built_until is None and rows(session) == []
    report = build_legs(session, at(D1, "15:00"))
    assert (report.built_from, report.built_until) == (D1, at(D1, "12:00"))
    assert entries(rows(session)[0]) == [["2026-11-16", 2, "t1"]]


def test_each_run_is_folded_in_once(session):
    ab(session, "t1", D1)  # arrives 09:00
    session.add(LegBuildState(id=1, built_until=D1))
    session.commit()
    assert build_legs(session, at(D1, "15:00")).runs == 1
    assert build_legs(session, D1 + timedelta(days=1, hours=3)).runs == 0  # 12:00 .. 24:00


def test_train_that_waits_across_the_window_end_is_not_lost(session):
    # arrives at B 11:50, leaves B 12:20: B's planned_time is after the window end (12:00)
    train(session, "t1", D1, [(A, None, "11:00", 0), (B, "11:50", "12:20", 3)])
    session.add(LegBuildState(id=1, built_until=D1))
    session.commit()
    assert build_legs(session, at(D1, "15:00")).runs == 1
    assert entries(rows(session)[0]) == [["2026-11-16", 3, "t1"]]


def test_window_end_is_never_in_the_hour_skipped_in_spring(session):
    day = datetime(2027, 3, 27, tzinfo=BERLIN)
    session.add(LegBuildState(id=1, built_until=at(day, "12:00")))
    session.commit()
    # 05:30 summer time minus 3 h is 01:30 winter time; wall-clock arithmetic would say 02:30
    report = build_legs(session, at(day + timedelta(days=1), "05:30"))
    assert report.built_until == at(day + timedelta(days=1), "01:30")


def test_unobserved_stops_are_ignored(session):
    ab(session, "t1", D1, observed_at=D1 - timedelta(days=1))  # updated before planned time
    while build_legs(session, NOW).built_until is not None:
        pass
    assert rows(session) == []


def test_future_stops_are_ignored(session):
    ab(session, "t1", D1)
    while build_legs(session, D1.replace(hour=8, minute=30)).built_until is not None:
        pass
    assert rows(session) == []


def test_weekday_and_weekend_are_separate_services(session):
    ab(session, "t1", D1)
    ab(session, "t2", D1 - timedelta(days=2))  # Saturday
    while build_legs(session, NOW).built_until is not None:
        pass
    assert sorted(r.day_type for r in rows(session)) == ["weekday", "weekend"]


def test_passed_is_unioned_across_builds(session):
    train(session, "t1", D1, [(A, None, "08:00", 0), (C, "08:30", "08:32", 0), (B, "09:00", None, 0)])
    ab(session, "t2", D1 + timedelta(days=1))
    while build_legs(session, NOW).built_until is not None:
        pass
    ab_rows = [r for r in rows(session) if (r.from_eva, r.to_eva) == (A, B)]
    assert [r.passed for r in ab_rows] == [C]
    assert len(ab_rows) == 1 and len(entries(ab_rows[0])) == 2


def test_cancelled_run_is_a_null_delay(session):
    train(session, "t1", D1, [(A, None, "08:00", 0, True), (B, "09:00", None, 0, True)])
    while build_legs(session, NOW).built_until is not None:
        pass
    assert entries(rows(session)[0]) == [["2026-11-16", None, "t1"]]


def test_dst_duration_uses_utc_instants(session):
    day = datetime(2026, 10, 25, tzinfo=BERLIN)  # clocks go back at 03:00
    now = datetime(2026, 10, 26, 12, 0, tzinfo=BERLIN)
    train(session, "t1", day, [(A, None, "01:30", 0), (B, "04:30", None, 0)], observed_at=now)
    while build_legs(session, now).built_until is not None:
        pass
    (row,) = rows(session)
    assert row.duration == 240 and row.arr_wall == 270


def test_old_entries_are_dropped_from_touched_rows(session):
    session.add(LegService(
        line="RE1", from_eva=A, to_eva=B, dep_min=480, arr_wall=540, duration=60, day_type="weekday",
        passed="", runs=json.dumps([["2026-10-01", 0, "ancient"]]), last_date=date(2026, 10, 1),
        updated_at=NOW,
    ))
    session.commit()
    ab(session, "t1", D1)
    while build_legs(session, NOW).built_until is not None:
        pass
    (row,) = rows(session)
    assert entries(row) == [["2026-11-16", 0, "t1"]]


def test_time_left_false_does_nothing(session):
    ab(session, "t1", D1)
    report = build_legs(session, NOW, time_left=lambda: False)
    assert report.built_from is None and session.get(LegBuildState, 1) is None


def test_many_services_use_chunked_queries(session):
    for i in range(200):  # more keys than one SQLite chunk
        train(session, f"x{i}", D1, [(A, None, f"{8 + i // 60:02d}:{i % 60:02d}", 0),
                                    (B, f"{12 + i // 60:02d}:{i % 60:02d}", None, 0)])
    while build_legs(session, NOW).built_until is not None:
        pass
    assert session.scalar(select(func.count()).select_from(LegService)) == 200
    session.get(LegBuildState, 1).built_until = datetime(2026, 11, 16, tzinfo=BERLIN)
    session.commit()
    while build_legs(session, NOW).built_until is not None:
        pass
    assert session.scalar(select(func.count()).select_from(LegService)) == 200


def test_prune_legs_deletes_by_last_date(session):
    for d, line in ((date(2026, 11, 1), "RE1"), (date(2026, 11, 10), "RE2")):
        session.add(LegService(
            line=line, from_eva=A, to_eva=B, dep_min=480, arr_wall=540, duration=60, day_type="weekday",
            passed="", runs="[]", last_date=d, updated_at=NOW,
        ))
    session.commit()
    assert prune_legs(session, date(2026, 11, 5)) == 1
    assert [r.line for r in rows(session)] == ["RE2"]


def test_services_from_legs_equal_build_services(session):
    history = [
        ("t1", D1, 0, "RE1", [(A, None, "08:00", 0), (C, "08:30", "08:32", 0), (B, "09:00", None, 5)]),
        ("t2", D1 + timedelta(days=1), 0, "RE1", [(A, None, "08:00", 0), (C, "08:30", "08:32", 0), (B, "09:00", None, 12)]),
        ("t3", D1 + timedelta(days=2), 0, "RE1", [(A, None, "08:00", 0, True), (C, "08:30", "08:32", 0, True), (B, "09:00", None, 0, True)]),
        ("t4", D1 - timedelta(days=2), 0, "RE1", [(A, None, "08:00", 0), (B, "09:00", None, 1)]),  # weekend
        ("t5", D1, 0, "ICE9", [(C, None, "10:00", 0), (B, "11:15", None, 3)]),
        ("t6", D1 + timedelta(days=1), 0, "ICE9", [(C, None, "10:00", 0), (B, "11:15", None, 0)]),
    ]
    for trip, day, _, line, stops in history:
        train(session, trip, day, stops, line=line)
    while build_legs(session, NOW).built_until is not None:
        pass
    expected = build_services(load_runs(session, datetime(2026, 11, 7, tzinfo=BERLIN), NOW, NOW))
    got = []
    from tracker.routing.search import Service
    for r in rows(session):
        es = entries(r)
        got.append(Service(
            r.line, r.from_eva, r.to_eva, r.dep_min, r.duration, r.day_type,
            delays=[e[1] for e in es if e[1] is not None], cancelled=sum(e[1] is None for e in es),
            trips={e[2] for e in es}, passed={p for p in r.passed.split(",") if p},
        ))

    def norm(services):
        return sorted(
            (s.line, s.from_eva, s.to_eva, s.dep_min, s.duration, s.day_type, sorted(s.delays),
             s.cancelled, sorted(s.trips), sorted(s.passed))
            for s in services
        )

    assert norm(got) == norm(expected) and len(got) == len(expected) > 3


def test_night_run_departing_before_keep_from_is_skipped_and_build_advances(session):
    # 23:30 on 11-06 -> 00:30 on 11-07: arrives in the first window, departs before keep_from
    day = datetime(2026, 11, 6, tzinfo=BERLIN)
    for i, (eva, arr, dep) in enumerate(((A, None, at(day, "23:30")), (B, at(day, "23:30") + timedelta(hours=1), None)), 1):
        stop = Stop(
            stop_id=f"n1-{i}", category="RE", number="n1",
            arrival=Event(planned_time=arr, line="RE1") if arr else None,
            departure=Event(planned_time=dep, line="RE1") if dep else None,
        )
        upsert_stops(session, eva, "x", [stop])
    for row in session.scalars(select(StopEvent)):
        row.updated_at = NOW
    session.commit()
    report = build_legs(session, NOW)
    assert report.runs == 1 and report.services == 0 and rows(session) == []
    assert session.get(LegBuildState, 1).built_until is not None


def test_existing_row_with_all_entries_out_is_deleted(session):
    session.add(LegService(
        line="RE1", from_eva=A, to_eva=B, dep_min=1410, arr_wall=30, duration=60, day_type="weekday",
        passed="", runs=json.dumps([["2026-11-06", 0, "old"]]), last_date=date(2026, 11, 6), updated_at=NOW,
    ))
    session.commit()
    day = datetime(2026, 11, 6, tzinfo=BERLIN)
    for i, (eva, arr, dep) in enumerate(((A, None, at(day, "23:30")), (B, at(day, "23:30") + timedelta(hours=1), None)), 1):
        upsert_stops(session, eva, "x", [Stop(
            stop_id=f"n2-{i}", category="RE", number="n2",
            arrival=Event(planned_time=arr, line="RE1") if arr else None,
            departure=Event(planned_time=dep, line="RE1") if dep else None,
        )])
    for row in session.scalars(select(StopEvent)):
        row.updated_at = NOW
    session.commit()
    build_legs(session, NOW)
    assert rows(session) == []


def test_unchanged_rows_are_not_updated_again(session):
    ab(session, "t1", D1, late=3)
    while build_legs(session, NOW).built_until is not None:
        pass
    old_stamp = datetime(2026, 11, 1, 0, 0)
    (row,) = rows(session)
    row.updated_at = old_stamp
    session.get(LegBuildState, 1).built_until = datetime(2026, 11, 16, tzinfo=BERLIN)
    session.commit()
    reports = []
    while (report := build_legs(session, NOW)).built_until is not None:
        reports.append(report)
    assert sum(r.runs for r in reports) == 1 and sum(r.services for r in reports) == 0
    session.expire_all()
    assert rows(session)[0].updated_at.replace(tzinfo=None) == old_stamp


def test_time_left_asked_again_before_writing(session):
    ab(session, "t1", D1)
    while build_legs(session, NOW).built_until is not None:
        pass
    session.get(LegBuildState, 1).built_until = datetime(2026, 11, 16, tzinfo=BERLIN)
    session.commit()
    calls = []

    def budget():
        calls.append(1)
        return len(calls) < 2  # yes at the start, no before the write

    before = session.get(LegBuildState, 1).built_until
    report = build_legs(session, NOW, time_left=budget)
    assert len(calls) == 2 and report.built_until is None and report.services == 0
    session.expire_all()
    assert session.get(LegBuildState, 1).built_until == before


def test_tuple_in_chunks_are_at_most_500():
    assert legs_module.CHUNK <= 500
