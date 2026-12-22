"""Connection search on in-memory SQLite, history built with upsert_stops."""

from __future__ import annotations

from datetime import datetime, time, timedelta

import json
import random

import pytest
from sqlalchemy import delete, select

from tracker.collector.parser import BERLIN, Event, Stop
from tracker.db.models import LegBuildState, LegService, StopEvent
from tracker.db.session import create_schema, make_engine, make_session_factory
from tracker.db.store import upsert_stops
from tracker.routing import search as search_module
from tracker.routing.search import (
    Run,
    _berlin,
    MISSED_TRANSFER_PENALTY_MINUTES,
    build_services,
    _day_type,
    load_runs,
    legs_ready,
    load_services,
    search_connections,
)

A, C, B = "8000157", "8000096", "8000261"  # Heilbronn, Stuttgart, Muenchen
START = datetime(2026, 11, 1, tzinfo=BERLIN)
END = datetime(2026, 11, 20, tzinfo=BERLIN)
NOW = datetime(2026, 11, 25, 12, 0, tzinfo=BERLIN)
THU, FRI, SAT = (datetime(2026, 11, d, tzinfo=BERLIN) for d in (12, 13, 14))


def at(day: datetime, hhmm: str) -> datetime:
    h, m = hhmm.split(":")
    return day.replace(hour=int(h), minute=int(m))


def ev(day, hhmm, late=0, line="RE1", cancelled=False):
    t = at(day, hhmm)
    return Event(planned_time=t, changed_time=t + timedelta(minutes=late) if late else None,
                 line=line, status="c" if cancelled else None)


@pytest.fixture(autouse=True)
def one_run_is_enough(monkeypatch):
    """Most tests build tiny histories; MIN_RUNS has its own tests."""
    monkeypatch.setattr(search_module, "MIN_RUNS", 1)


@pytest.fixture
def session():
    engine = make_engine("sqlite:///:memory:")
    create_schema(engine)
    with make_session_factory(engine)() as session:
        yield session


def train(session, trip, day, stops, line="RE1", observed_at=NOW):
    """stops: (eva, arrival hh:mm | None, departure hh:mm | None, arrival late[, cancelled])."""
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


def fill_legs(session, runs=None):
    """Replace leg_services by the services of the whole stop history (key rules as build_services)."""
    if runs is None:
        wide = (datetime(2000, 1, 1, tzinfo=BERLIN), datetime(2100, 1, 1, tzinfo=BERLIN))
        runs = load_runs(session, *wide, wide[1])
    session.execute(delete(LegService))
    rows: dict[tuple, LegService] = {}
    for r in sorted(runs, key=lambda r: (r.departure, r.trip)):
        dep_min = r.departure.hour * 60 + r.departure.minute
        duration = int((r.arrival.astimezone(search_module.UTC) - r.departure.astimezone(search_module.UTC))
                       .total_seconds() // 60)
        key = (r.line, r.from_eva, r.to_eva, dep_min, r.arrival.hour * 60 + r.arrival.minute,
               _day_type(r.departure))
        row = rows.get(key)
        if row is None:
            row = rows[key] = LegService(
                line=key[0], from_eva=key[1], to_eva=key[2], dep_min=dep_min, arr_wall=key[4],
                duration=duration, day_type=key[5], passed="", runs="[]", last_date=r.departure.date(),
                updated_at=NOW)
        entries = json.loads(row.runs) + [[r.departure.date().isoformat(), r.arrival_delay, r.trip]]
        row.runs = json.dumps(entries)
        row.passed = ",".join(sorted(set(filter(None, row.passed.split(","))) | set(r.passed)))
        row.last_date = max(row.last_date, r.departure.date())
    session.add_all(rows.values())
    session.merge(LegBuildState(id=1, built_until=datetime(2100, 1, 1, tzinfo=BERLIN)))
    session.commit()


def search(session, frm, to, after="08:00", day_type="weekday", **kw):
    fill_legs(session)
    h, m = after.split(":")
    return search_connections(session, frm, to, time(int(h), int(m)), day_type, START, END, NOW, **kw)


def direct(session, trip, day, dep="08:10", arr="09:10", late=0, line="RE1", cancelled=False):
    train(session, trip, day, [(A, None, dep, 0), (B, arr, None, late, cancelled)], line)


def lines(options):
    return [o.legs[0].line for o in options]


def test_direct_train_found(session):
    direct(session, "t1", THU)
    direct(session, "t2", FRI, late=4)
    [opt] = search(session, A, B)
    assert opt.transfers == 0 and opt.transfer_minutes == [] and opt.missed_transfer_share is None
    assert (opt.planned_departure, opt.planned_arrival, opt.planned_duration_minutes) == ("08:10", "09:10", 60)
    [leg] = opt.legs
    assert (leg.line, leg.from_name, leg.to_name, leg.runs) == ("RE1", "Heilbronn Hbf", "München Hbf", 2)
    assert leg.avg_arrival_delay_minutes == 2.0
    assert opt.expected_arrival_delay_minutes == 2.0 and opt.on_time_share == 1.0


def test_cancelled_runs_lower_on_time_share(session):
    direct(session, "t1", THU)
    direct(session, "t2", FRI, cancelled=True)
    [opt] = search(session, A, B)
    assert opt.legs[0].cancelled_share == 0.5
    assert opt.on_time_share == 0.5
    assert opt.expected_arrival_delay_minutes == pytest.approx(0.5 * MISSED_TRANSFER_PENALTY_MINUTES)


def test_late_edge_five_vs_six_minutes(session):
    direct(session, "t1", THU, late=5)
    direct(session, "t2", FRI, late=6)
    [opt] = search(session, A, B)
    assert opt.on_time_share == 0.5


def change(session, day, trip, first_late=0, second_dep="09:20", second_arr="10:20", second_line="RE2"):
    """A 08:10 -> C 09:00 (first leg), then C -> B on another train."""
    train(session, f"{trip}a", day, [(A, None, "08:10", 0), (C, "09:00", None, first_late)])
    train(session, f"{trip}b", day, [(C, None, second_dep, 0), (B, second_arr, None, 0)], second_line)


def test_one_transfer_found_via_middle_station(session):
    change(session, THU, "x")
    [opt] = search(session, A, B)
    assert opt.transfers == 1 and opt.transfer_minutes == [20]
    assert [leg.to_eva for leg in opt.legs] == [C, B]
    assert (opt.planned_departure, opt.planned_arrival, opt.planned_duration_minutes) == ("08:10", "10:20", 130)
    assert opt.missed_transfer_share == 0.0 and opt.on_time_share == 1.0


def test_too_tight_transfer_rejected(session):
    change(session, THU, "x", second_dep="09:04", second_arr="10:00")
    assert search(session, A, B) == []
    change(session, FRI, "y", second_dep="09:05", second_arr="10:00")
    [opt] = search(session, A, B)
    assert opt.transfer_minutes == [5]


def test_missed_transfer_share_from_first_leg_delays(session):
    # slack 20: arrival delay 15 is fine (5 min left), 16 misses; cancelled first leg misses
    change(session, THU, "a", first_late=15)
    change(session, FRI, "b", first_late=16)
    train(session, "cz", datetime(2026, 11, 5, tzinfo=BERLIN),
          [(A, None, "08:10", 0), (C, "09:00", None, 0, True)])
    change(session, datetime(2026, 11, 6, tzinfo=BERLIN), "d")
    [opt] = search(session, A, B)
    assert opt.missed_transfer_share == 0.5  # 2 of 4 runs
    assert opt.on_time_share == 0.5


def test_miss_cost_uses_next_later_service(session):
    change(session, THU, "x", first_late=30)  # always misses
    train(session, "n1", THU, [(C, None, "09:50", 0), (B, "10:50", None, 4)], "RE3")
    options = search(session, A, B, limit=10)
    opt = next(o for o in options if o.legs[1].line == "RE2")
    # next service arrives 10:50 vs 10:20 planned (+30) plus its avg delay 4
    assert opt.missed_transfer_share == 1.0
    assert opt.expected_arrival_delay_minutes == 34.0
    assert opt.on_time_share == 0.0


def test_miss_cost_penalty_without_later_service(session):
    change(session, THU, "x", first_late=30)
    [opt] = search(session, A, B)
    assert opt.expected_arrival_delay_minutes == MISSED_TRANSFER_PENALTY_MINUTES


def test_same_train_through_c_is_direct_not_transfer(session):
    train(session, "t", THU, [(A, None, "08:10", 0), (C, "09:00", "09:10", 0), (B, "10:00", None, 0)])
    options = search(session, A, B)
    assert [o.transfers for o in options] == [0]
    assert options[0].legs[0].departure == "08:10" and options[0].legs[0].arrival == "10:00"


def test_ranking_and_limit(session):
    direct(session, "slow", THU, dep="08:10", arr="09:10", late=20, line="RE1")  # 09:30
    direct(session, "fast", THU, dep="08:30", arr="09:20", line="ICE1")  # 09:20
    direct(session, "mid", FRI, dep="08:40", arr="09:20", late=7, line="RE9")  # 09:27
    assert lines(search(session, A, B, limit=10)) == ["ICE1", "RE9", "RE1"]
    assert lines(search(session, A, B, limit=2)) == ["ICE1", "RE9"]


def test_ties_prefer_higher_on_time_share(session):
    direct(session, "a", THU, dep="08:10", arr="09:10", line="RE1", late=2)
    direct(session, "b", FRI, dep="08:10", arr="09:10", line="RE1", late=4)
    direct(session, "c", THU, dep="08:00", arr="09:10", line="RE2", late=0)
    direct(session, "d", FRI, dep="08:00", arr="09:10", line="RE2", late=6)
    # RE1: expected delay 3, on time 1.0 -> 09:13; RE2: 3 as well, on time 0.5
    assert lines(search(session, A, B)) == ["RE1", "RE2"]


def test_window_bounds(session):
    direct(session, "in", THU, dep="10:59", arr="11:59", line="IN")
    direct(session, "out", THU, dep="11:00", arr="12:00", line="OUT")
    direct(session, "early", THU, dep="07:59", arr="08:59", line="EARLY")
    direct(session, "start", THU, dep="08:00", arr="09:00", line="START")
    assert sorted(lines(search(session, A, B, after="08:00", limit=10))) == ["IN", "START"]


def test_window_crossing_midnight(session):
    direct(session, "late", THU, dep="23:30", arr="23:50", line="LATE")
    direct(session, "early", THU, dep="01:10", arr="02:10", line="EARLY")
    direct(session, "noon", THU, dep="12:00", arr="13:00", line="NOON")
    assert lines(search(session, A, B, after="22:30", limit=10)) == ["LATE", "EARLY"]


def test_weekday_and_weekend_separate(session):
    direct(session, "wd", THU, line="WD")
    direct(session, "we", SAT, line="WE")
    assert lines(search(session, A, B, day_type="weekday")) == ["WD"]
    assert lines(search(session, A, B, day_type="weekend")) == ["WE"]


def test_unobserved_and_future_stops_ignored(session):
    direct(session, "t", THU)
    # polled before the train was due: only a prediction
    train(session, "u", FRI, [(A, None, "08:10", 0), (B, "09:10", None, 0)],
          observed_at=at(FRI, "07:00"))
    # planned after "now"
    train(session, "f", datetime(2026, 11, 26, tzinfo=BERLIN),
          [(A, None, "08:10", 0), (B, "09:10", None, 0)])
    [opt] = search(session, A, B)
    assert opt.legs[0].runs == 1


def test_outside_period_and_unknown_stations_ignored(session):
    direct(session, "old", datetime(2026, 10, 1, tzinfo=BERLIN))
    train(session, "x", THU, [(A, None, "08:10", 0), ("9999999", "09:10", None, 0)])
    assert search(session, A, B) == []
    assert search(session, A, "9999999") == []


def test_no_options_is_empty_and_wrong_direction_ignored(session):
    assert search(session, A, B) == []
    direct(session, "t", THU)
    assert search(session, B, A) == []


def test_never_revisits_station(session):
    train(session, "p", THU, [(A, None, "08:10", 0), (C, "09:00", None, 0)])
    train(session, "q", THU, [(C, None, "09:20", 0), (A, "10:00", None, 0)])
    train(session, "r", THU, [(A, None, "10:10", 0), (B, "11:00", None, 0)])
    options = search(session, A, B, after="08:00", limit=10)
    assert [o.transfers for o in options] == [0]  # A -> C -> A -> B is never built


def test_max_transfers_zero_and_out_of_range(session):
    change(session, THU, "x")
    assert search(session, A, B, max_transfers=0) == []
    assert len(search(session, A, B, max_transfers=2)) == 1
    for bad in (3, -1):
        with pytest.raises(ValueError):
            search(session, A, B, max_transfers=bad)


def test_load_runs_and_services(session):
    direct(session, "t1", THU)
    direct(session, "t2", FRI, late=3)
    runs = load_runs(session, START, END, NOW)
    assert len(runs) == 2 and {r.arrival_delay for r in runs} == {0, 3}
    [service] = build_services(runs)
    assert (service.dep_min, service.duration, service.day_type, service.runs) == (490, 60, "weekday", 2)


def test_min_runs_drops_thin_services(session, monkeypatch):
    monkeypatch.setattr(search_module, "MIN_RUNS", 3)
    direct(session, "a", THU, line="THIN")
    direct(session, "b", THU, line="THIN")
    for i, day in enumerate((THU, FRI, datetime(2026, 11, 16, tzinfo=BERLIN))):
        direct(session, f"c{i}", day, dep="08:20", arr="09:20", line="OK")
    assert lines(search(session, A, B)) == ["OK"]
    # a thin service is not a leg either
    change(session, THU, "x")
    assert [o.transfers for o in search(session, A, B)] == [0]


def test_one_second_train_cannot_fill_the_list(session):
    # three first trains all connect to the same C -> B train
    for i, dep in enumerate(("07:50", "08:10", "08:30")):
        train(session, f"f{i}", THU, [(A, None, dep, 0), (C, "09:00", None, 0)], f"F{i}")
    train(session, "s", THU, [(C, None, "09:20", 0), (B, "10:20", None, 0)], "RE2")
    direct(session, "d", THU, dep="08:40", arr="11:00", line="SLOW")
    options = search(session, A, B, limit=3)
    assert len(options) == 2
    via = [o for o in options if o.transfers == 1]
    assert len(via) == 1 and via[0].legs[0].line == "F2"  # same on time share: later departure


def test_miss_cost_next_service_must_be_catchable(session):
    change(session, THU, "x", first_late=30)
    # leaves 09:25: after the planned arrival (09:00) but before arrival + avg delay + 5 (09:35)
    train(session, "n1", THU, [(C, None, "09:25", 0), (B, "10:25", None, 0)], "RE3")
    train(session, "n2", THU, [(C, None, "09:40", 0), (B, "10:40", None, 2)], "RE4")
    options = search(session, A, B, limit=10)
    opt = next(o for o in options if o.legs[1].line == "RE2")
    assert opt.expected_arrival_delay_minutes == 22.0  # 09:40 train: 20 min later + 2 delay


def test_duration_across_dst_change_uses_elapsed_time():
    day = datetime(2026, 3, 29, tzinfo=BERLIN)  # clocks jump 02:00 -> 03:00
    run = Run("t", "RE1", A, B, at(day, "01:30"), at(day, "03:30"), 0)
    [service] = build_services([run])
    assert service.duration == 60


def test_berlin_handles_aware_and_naive():
    from datetime import UTC
    assert _berlin(datetime(2026, 11, 12, 9, 0, tzinfo=UTC)).hour == 10
    assert _berlin(datetime(2026, 11, 12, 9, 0)).hour == 9


def test_malformed_and_same_order_stop_ids_ignored(session):
    for sid, eva, kw in (("nodash", A, {}), ("x-abc", A, {})):
        upsert_stops(session, eva, "x", [Stop(stop_id=sid, departure=ev(THU, "08:10"))])
    # same order number at two stations is not a leg; neither are two stops at one station
    upsert_stops(session, A, "x", [Stop(stop_id="s-1", departure=ev(THU, "08:10"))])
    upsert_stops(session, B, "x", [Stop(stop_id="s-1", arrival=ev(THU, "09:10"))])
    upsert_stops(session, A, "x", [Stop(stop_id="r-1", departure=ev(THU, "08:10")),
                                   Stop(stop_id="r-2", arrival=ev(THU, "09:10"))])
    for row in session.scalars(select(StopEvent)):
        row.updated_at = NOW
    session.commit()
    assert load_runs(session, START, END, NOW) == []


def test_arrival_not_after_departure_is_no_run(session):
    train(session, "w", THU, [(A, None, "09:10", 0), (B, "08:10", None, 0)])
    assert load_runs(session, START, END, NOW) == []


# --- via_eva and max_minutes ---


def through(session, trip, day, dep="08:10", arr="09:10"):
    """A -> C -> B on one train (stops at C)."""
    train(session, trip, day, [(A, None, dep, 0), (C, "08:40", "08:42", 0), (B, arr, None, 0)])


def test_via_direct_train_passing_via(session):
    through(session, "p1", THU)
    [opt] = search(session, A, B, via_eva=C)
    assert opt.transfers == 0 and [leg.to_eva for leg in opt.legs] == [B]


def test_via_direct_train_skipping_via_excluded(session):
    direct(session, "s1", THU)
    assert search(session, A, B, via_eva=C) == []
    assert len(search(session, A, B)) == 1


def test_via_transfer_at_via_kept_other_transfer_station_dropped(session):
    change(session, THU, "x")
    assert [leg.to_eva for leg in search(session, A, B, via_eva=C)[0].legs] == [C, B]
    D = "8000105"  # Frankfurt
    assert search(session, A, B, via_eva=D) == []


def test_via_keeps_only_matching_options(session):
    through(session, "p1", THU, dep="08:10", arr="09:10")
    direct(session, "s1", THU, dep="08:20", arr="09:20", line="RE9")
    assert lines(search(session, A, B)) == ["RE1", "RE9"]
    assert lines(search(session, A, B, via_eva=C)) == ["RE1"]


def test_via_equal_to_ends_raises(session):
    for via in (A, B):
        with pytest.raises(ValueError):
            search(session, A, B, via_eva=via)


def test_via_after_destination_does_not_count(session):
    train(session, "w1", THU, [(A, None, "08:10", 0), (B, "09:10", "09:12", 0), (C, "09:40", None, 0)])
    assert search(session, A, B, via_eva=C) == []


def test_max_minutes_drops_slow_option_and_faster_moves_up(session):
    direct(session, "slow", THU, dep="08:00", arr="10:00", line="SLOW")  # 120 min, arrives first
    direct(session, "fast", THU, dep="09:30", arr="10:30", line="FAST")  # 60 min
    assert lines(search(session, A, B, limit=1)) == ["SLOW"]
    assert lines(search(session, A, B, limit=1, max_minutes=90)) == ["FAST"]
    assert search(session, A, B, max_minutes=60)[0].planned_duration_minutes == 60
    assert search(session, A, B, max_minutes=59) == []


def test_max_minutes_applies_to_transfer_duration(session):
    change(session, THU, "x")  # 130 min with the wait
    assert len(search(session, A, B, max_minutes=130)) == 1
    assert search(session, A, B, max_minutes=129) == []


# --- pass-through bug and two changes ---

D, E = "8000105", "8000191"  # Frankfurt, Karlsruhe


def test_leg_riding_past_destination_is_dropped(session):
    """Stuttgart -> Erlangen on a train that stops at Nuernberg, then S1 back: not a connection."""
    N, ER = "8000284", "8001844"
    train(session, "ic", THU, [(A, None, "08:10", 0), (N, "10:18", "10:20", 0), (ER, "10:40", None, 0)], "IC")
    train(session, "s1", THU, [(ER, None, "10:50", 0), (N, "11:10", None, 0)], "S1")
    for k in (1, 2):
        options = search(session, A, N, limit=10, max_transfers=k)
        assert [(o.transfers, o.legs[0].line) for o in options] == [(0, "IC")]


def test_leg_passing_unused_station_is_kept(session):
    train(session, "a1", THU, [(A, None, "08:10", 0), (C, "09:00", None, 0)])
    train(session, "a2", THU, [(C, None, "09:20", 0), (D, "09:50", "09:52", 0), (B, "10:30", None, 0)], "RE2")
    train(session, "a3", THU, [(A, None, "08:20", 0), (D, "09:00", None, 0)], "RE3")
    # RE2 passes D, which the chain does not use: kept
    options = search(session, A, B, limit=10)
    assert any(o.transfers == 1 and o.legs[0].to_eva == C for o in options)


def test_two_change_chain_found(session):
    train(session, "p", THU, [(A, None, "08:10", 0), (C, "09:00", None, 0)], "L1")
    train(session, "q", THU, [(C, None, "09:10", 0), (D, "10:00", None, 0)], "L2")
    train(session, "r", THU, [(D, None, "10:15", 0), (B, "11:00", None, 0)], "L3")
    assert search(session, A, B, max_transfers=1) == []
    [opt] = search(session, A, B, max_transfers=2)
    assert opt.transfers == 2 and [leg.line for leg in opt.legs] == ["L1", "L2", "L3"]
    assert opt.transfer_minutes == [10, 15] and opt.planned_duration_minutes == 170
    assert (opt.planned_arrival, opt.missed_transfer_share, opt.on_time_share) == ("11:00", 0.0, 1.0)


def test_two_change_scoring_combines_misses(session):
    # leg 1 is 6 min late on 1 of 2 days: slack 10 (miss > 5): miss1 = 0.5
    for day, late in ((THU, 0), (FRI, 6)):
        train(session, f"p{late}", day, [(A, None, "08:10", 0), (C, "09:00", None, late)], "L1")
        train(session, f"q{late}", day, [(C, None, "09:10", 0), (D, "10:00", None, 0)], "L2")
        train(session, f"r{late}", day, [(D, None, "10:15", 0), (B, "11:00", None, 0)], "L3")
    # leg 2 is 11 min late both... only on FRI: slack 15, miss when > 10
    [opt] = search(session, A, B, max_transfers=2)
    assert opt.missed_transfer_share == 0.5  # 1 - 0.5 * 1.0
    assert opt.on_time_share == 0.5
    # penalty applies: no later service anywhere -> 60 min, last leg on time
    assert opt.expected_arrival_delay_minutes == pytest.approx(0.5 * 60 + 0.5 * 0)
    assert opt.legs[1].on_time_share == 1.0


def test_two_change_both_changes_can_miss(session):
    for day, l1, l2 in ((THU, 0, 0), (FRI, 6, 0), (datetime(2026, 11, 16, tzinfo=BERLIN), 0, 11)):
        n = day.day
        train(session, f"p{n}", day, [(A, None, "08:10", 0), (C, "09:00", None, l1)], "L1")
        train(session, f"q{n}", day, [(C, None, "09:10", 0), (D, "10:00", None, l2)], "L2")
        train(session, f"r{n}", day, [(D, None, "10:15", 0), (B, "11:00", None, 0)], "L3")
    [opt] = search(session, A, B, max_transfers=2)
    # miss1 = 1/3 (6 > 10-5), miss2 = 1/3 (11 > 15-5): 1 - (2/3)^2
    assert opt.missed_transfer_share == pytest.approx(1 - (2 / 3) ** 2, abs=1e-3)
    assert opt.on_time_share == pytest.approx((2 / 3) ** 2, abs=1e-3)


def test_two_change_not_same_trip_and_not_station_revisit(session):
    # A -> C -> A -> ... is never built, and a through train is not a transfer
    train(session, "p", THU, [(A, None, "08:10", 0), (C, "09:00", "09:02", 0), (D, "09:30", None, 0)])
    train(session, "r", THU, [(D, None, "09:45", 0), (B, "10:30", None, 0)], "L3")
    options = search(session, A, B, max_transfers=2, limit=10)
    assert [o.transfers for o in options] == [1]  # A -> D on p, then L3; no A -> C -> D split


def test_direct_and_one_change_unchanged_by_max_two(session):
    change(session, THU, "x")
    direct(session, "d", THU, dep="08:20", arr="09:30", line="RE9")
    one = search(session, A, B, max_transfers=1, limit=10)
    two = search(session, A, B, max_transfers=2, limit=10)
    assert [o.model_dump() for o in one] == [o.model_dump() for o in two]


def test_via_with_two_changes_and_pass_through_via(session):
    train(session, "p", THU, [(A, None, "08:10", 0), (C, "09:00", None, 0)], "L1")
    train(session, "q", THU, [(C, None, "09:10", 0), (D, "10:00", None, 0)], "L2")
    train(session, "r", THU, [(D, None, "10:15", 0), (B, "11:00", None, 0)], "L3")
    assert len(search(session, A, B, max_transfers=2, via_eva=D)) == 1
    assert search(session, A, B, max_transfers=2, via_eva=E) == []


def test_21_station_history_answers_fast(session):
    import time as clock
    from tracker.stations import STATIONS
    evas = list(STATIONS)[:21]  # sized for 21 stations; 100-station speed is week 9 step 2
    services = []
    for fi, f in enumerate(evas):
        for ti, t in enumerate(evas):
            if f == t:
                continue
            for k in range(50):
                dep = (k * 29 + fi * 7 + ti * 3) % 1440
                s = search_module.Service(f"L{fi}{ti}", f, t, dep, 20 + (fi + ti) % 40, "weekday")
                s.delays = [0, 3, 7]
                s.trips = {f"{f}{t}{k}"}
                services.append(s)
    start = clock.perf_counter()
    cache: dict = {}
    chains = search_module._chains(services, evas[0], evas[1], 8 * 60, 2)
    index = search_module.index_services(services)
    for chain in chains:
        search_module.score(index, chain, 8 * 60, cache)
    assert chains
    assert clock.perf_counter() - start < 4


def test_same_first_train_changes_and_arrival_collapse_to_best(session):
    """RE28 and RE14 both go C -> B arriving 10:20 after the same first leg: one option."""
    train(session, "f", THU, [(A, None, "08:10", 0), (C, "09:00", None, 0)], "RE8")
    train(session, "g1", THU, [(C, None, "09:20", 0), (B, "10:20", None, 8)], "RE28")
    train(session, "g2", THU, [(C, None, "09:25", 0), (B, "10:20", None, 0)], "RE14")
    options = search(session, A, B, limit=3)
    assert [o.legs[1].line for o in options] == ["RE14"]  # on time beats late


def test_leg_then_change_to_station_an_earlier_leg_passed_is_dropped(session):
    """A -> C rides through D; then C -> D would go back to a station the first train passed."""
    train(session, "p", THU, [(A, None, "08:10", 0), (D, "08:40", "08:42", 0), (C, "09:00", None, 0)], "L1")
    train(session, "q", THU, [(C, None, "09:20", 0), (D, "09:50", None, 0)], "L2")
    train(session, "r", THU, [(D, None, "10:10", 0), (B, "11:00", None, 0)], "L3")
    options = search(session, A, B, max_transfers=2, limit=10)
    assert all([leg.to_eva for leg in o.legs] != [C, D, B] for o in options)
    # sanity: the same history with the first train not stopping at D is accepted
    train(session, "p2", FRI, [(A, None, "08:10", 0), (C, "09:00", None, 0)], "L9")
    train(session, "q2", FRI, [(C, None, "09:20", 0), (D, "09:50", None, 0)], "L2")
    train(session, "r2", FRI, [(D, None, "10:10", 0), (B, "11:00", None, 0)], "L3")
    assert any(o.transfers == 2 for o in search(session, A, B, max_transfers=2, limit=10, day_type="weekday"))


def test_load_runs_passed_is_fast_on_long_trips(session):
    import time as clock
    evas = list(search_module.STATIONS)[:50]  # one train past 50 stations; the search reads precomputed legs now
    rows = []
    for t in range(600):
        day = THU + timedelta(days=t % 5)
        for k, eva in enumerate(evas, start=1):
            when = at(day, "08:00") + timedelta(minutes=3 * k)
            rows.append(StopEvent(
                eva=eva, stop_id=f"T{t}-{k}", station="x", line="ICE1", cancelled=False,
                planned_arrival=when if k > 1 else None, planned_departure=when, planned_time=when,
                updated_at=NOW,
            ))
    session.add_all(rows)
    session.commit()
    start = clock.perf_counter()
    runs = load_runs(session, START, END, NOW)
    assert len(runs) > 600 * 100
    assert max(len(r.passed) for r in runs) >= 15
    assert clock.perf_counter() - start < 30


# --- load_services (leg_services table) ---


def _summary(services):
    return sorted(
        (s.line, s.from_eva, s.to_eva, s.dep_min, s.duration, s.day_type, sorted(s.delays), s.cancelled,
         sorted(s.trips), sorted(s.passed))
        for s in services
    )


def _history(session):
    """Direct A-B, one change A-C-B, two changes A-C-D-E... via a through train; two days each."""
    for day, late in ((THU, 0), (FRI, 7)):
        t = day.day
        train(session, f"d{t}", day, [(A, None, "08:10", 0), (E, "08:40", "08:41", 0), (B, "09:10", None, late)], "ICE1")
        train(session, f"p{t}", day, [(A, None, "08:15", 0), (C, "09:00", None, late)], "L1")
        train(session, f"q{t}", day, [(C, None, "09:10", 0), (D, "10:00", None, 0)], "L2")
        train(session, f"r{t}", day, [(D, None, "10:15", 0), (B, "11:00", None, 0)], "L3")
        train(session, f"x{t}", day, [(C, None, "09:20", 0), (B, "10:20", None, 0, t == 13)], "L4")


def test_load_services_equals_build_services_on_same_history(session):
    _history(session)
    fill_legs(session)
    old = [s for s in build_services(load_runs(session, START, END, NOW)) if s.day_type == "weekday"]
    new = load_services(session, A, B, "weekday", START, END, NOW, max_transfers=2)
    assert new and {(s.line, s.from_eva, s.to_eva) for s in new} <= {(s.line, s.from_eva, s.to_eva) for s in old}
    # everything a 2-change A -> B search can use is identical to the old path
    useful = [s for s in old if (s.line, s.from_eva, s.to_eva) in {(n.line, n.from_eva, n.to_eva) for n in new}]
    assert _summary(new) == _summary(useful)
    assert {s.line for s in new} == {"ICE1", "L1", "L2", "L3", "L4"}


@pytest.mark.parametrize("kw", [
    {}, {"max_transfers": 0}, {"max_transfers": 2}, {"via_eva": E}, {"via_eva": C, "max_transfers": 2},
    {"max_minutes": 100, "max_transfers": 2},
])
def test_search_same_options_as_old_path(session, kw):
    _history(session)
    fill_legs(session)
    got = search_connections(session, A, B, time(8, 0), "weekday", START, END, NOW, limit=10, **kw)
    # old path: all services of the history, same chain search
    services = [s for s in build_services(load_runs(session, START, END, NOW)) if s.day_type == "weekday"]
    index = search_module.index_services(services)
    mt = kw.get("max_transfers", 1)
    scored = [search_module.score(index, c, 480) for c in search_module._chains(services, A, B, 480, mt)
              if kw.get("via_eva") is None or search_module._passes_via(c, kw["via_eva"])]
    scored = [sc for sc in scored if kw.get("max_minutes") is None or sc.duration <= kw["max_minutes"]]
    wanted = {(tuple(s.line for s in sc.chain), round(sc.expected, 1)) for sc in scored}
    for o in got:
        assert (tuple(leg.line for leg in o.legs), o.expected_arrival_delay_minutes) in wanted
    if "via_eva" not in kw and "max_minutes" not in kw:
        assert got


def test_station_filter_loads_no_unrelated_services(session):
    _history(session)
    train(session, "u1", THU, [(D, None, "12:00", 0), (E, "12:30", None, 0)], "U1")
    train(session, "u2", THU, [(E, None, "13:00", 0), (D, "13:30", None, 0)], "U2")
    fill_legs(session)
    direct_only = load_services(session, A, B, "weekday", START, END, NOW, max_transfers=0)
    assert {(s.from_eva, s.to_eva) for s in direct_only} == {(A, B)}
    one = load_services(session, A, B, "weekday", START, END, NOW, max_transfers=1)
    assert all(s.from_eva == A or s.to_eva == B for s in one) and "U1" not in {s.line for s in one}
    two = load_services(session, A, B, "weekday", START, END, NOW, max_transfers=2)
    assert {s.line for s in two} >= {"L2"} and "U1" not in {s.line for s in two}
    assert "U2" in {s.line for s in two}  # E -> D: E is reached from A, D has a service into B
    assert load_services(session, A, B, "weekend", START, END, NOW) == []


def test_entries_filtered_by_period_and_now(session):
    _history(session)
    fill_legs(session)
    def direct_runs(start, end, now):
        [s] = [s for s in load_services(session, A, B, "weekday", start, end, now, max_transfers=0)]
        return s.runs
    assert direct_runs(START, END, NOW) == 2
    assert direct_runs(at(THU, "00:00"), at(FRI, "00:00"), NOW) == 1  # end is exclusive
    assert direct_runs(at(FRI, "00:00"), END, NOW) == 1
    assert direct_runs(at(FRI, "00:00"), at(FRI, "12:00"), NOW) == 1  # end inside a day keeps that day
    # now on the day of a run: departure 08:10 must be <= now's minute
    assert direct_runs(START, END, at(FRI, "08:09")) == 1
    assert direct_runs(START, END, at(FRI, "08:10")) == 2


def test_services_without_entries_are_dropped(session):
    _history(session)
    fill_legs(session)
    assert load_services(session, A, B, "weekday", at(THU, "00:00") + timedelta(days=30),
                         END + timedelta(days=60), NOW + timedelta(days=90), max_transfers=2) == []
    assert load_services(session, A, B, "weekday", START, END, at(THU, "08:00")) == []


def test_cancelled_entries_and_passed_are_loaded(session):
    _history(session)
    fill_legs(session)
    [ice] = [s for s in load_services(session, A, B, "weekday", START, END, NOW, max_transfers=0)]
    assert ice.passed == {E} and sorted(ice.delays) == [0, 7] and ice.cancelled == 0
    l4 = [s for s in load_services(session, A, B, "weekday", START, END, NOW, max_transfers=1) if s.line == "L4"]
    assert l4 == [] or l4[0].cancelled == 1  # C -> B only; cancelled run counted as null entry


def test_100_station_leg_services_two_change_search_is_fast(session):
    import random
    import time as clock
    rng = random.Random(7)
    evas = [f"90{i:05d}" for i in range(100)]
    # unknown evas have no names: patch the name lookup for the legs of the result
    names = {e: f"S{i}" for i, e in enumerate(evas)}
    search_module.STATIONS.update(names)
    try:
        rows, seen = [], set()
        for line in range(500):  # ~5 stops of each of 100 stations... lines of 8 stations, both ways
            stops = rng.sample(evas, 8)
            dep0 = rng.randrange(5 * 60, 20 * 60)
            for i in range(7):
                for j in range(i + 1, 8):
                    for k in range(3):  # three departures per line
                        dep = (dep0 + k * 60 + 8 * i) % 1440
                        dur = 8 * (j - i)
                        key = (f"L{line}", stops[i], stops[j], dep, (dep + dur) % 1440, "weekday")
                        if key in seen:
                            continue
                        seen.add(key)
                        entries = [["2026-11-%02d" % d, rng.choice([0, 2, 9, None]), f"t{line}{k}{d}"]
                                   for d in range(2, 8)]
                        rows.append(LegService(
                            line=key[0], from_eva=key[1], to_eva=key[2], dep_min=dep, arr_wall=key[4],
                            duration=dur, day_type="weekday", passed=",".join(stops[i + 1:j]),
                            runs=json.dumps(entries), last_date=datetime(2026, 11, 7).date(), updated_at=NOW))
        session.add_all(rows)
        session.commit()
        start = clock.perf_counter()
        options = search_connections(session, evas[0], evas[1], time(8, 0), "weekday", START, END, NOW,
                                     max_transfers=2)
        took = clock.perf_counter() - start
    finally:
        for e in evas:
            search_module.STATIONS.pop(e, None)
    print(f"100-station 2-change search over {len(rows)} leg_services: {took:.2f}s, {len(options)} options")
    assert took < 5


def test_legs_are_ready_once_built_even_when_behind(session):
    assert not legs_ready(session)
    session.add(LegBuildState(id=1, built_until=NOW - timedelta(days=9)))
    session.commit()
    assert legs_ready(session)


def test_search_reads_raw_stops_only_before_the_first_leg_build(session):
    direct(session, "t1", THU)
    direct(session, "t2", FRI, late=4)
    # no leg_services, no state: the fallback still finds the train
    [opt] = search_connections(session, A, B, time(8, 0), "weekday", START, END, NOW)
    assert opt.legs[0].runs == 2
    fill_legs(session)
    session.get(LegBuildState, 1).built_until = NOW - timedelta(days=9)  # collection was down
    session.execute(delete(StopEvent))  # raw stops are not needed any more
    session.commit()
    [opt] = search_connections(session, A, B, time(8, 0), "weekday", START, END, NOW)
    assert opt.legs[0].runs == 2


@pytest.mark.parametrize("seed", range(4))
def test_time_window_for_middle_legs_does_not_change_the_results(session, monkeypatch, seed):
    """Two-change searches with and without the depart_after filter, around midnight too."""
    rng = random.Random(seed)
    evas = list(search_module.STATIONS)[:7]
    for n in range(900):
        a, b = rng.sample(evas, 2)
        dep, duration = rng.randrange(1440), rng.randrange(15, 200)
        runs = [["2026-11-1%d" % d, rng.choice([0, 3, 12, 40, None]), f"t{n}-{d}"] for d in (2, 3, 6)]
        session.add(LegService(
            line=f"L{n}", from_eva=a, to_eva=b, dep_min=dep, arr_wall=(dep + duration) % 1440, duration=duration,
            day_type="weekday", passed="", runs=json.dumps(runs), last_date=FRI.date(), updated_at=NOW))
    session.add(LegBuildState(id=1, built_until=NOW))
    session.commit()

    def results():
        return [search_connections(session, evas[0], evas[1], time(h, 30), "weekday", START, END, NOW,
                                   max_transfers=2, limit=20) for h in (0, 7, 15, 20, 23)]

    windowed = results()
    full = search_module.load_services

    def without_window(*args, depart_after, **kwargs):
        return full(*args, **kwargs)

    monkeypatch.setattr(search_module, "load_services", without_window)
    assert windowed == results()
    assert any(o.transfers == 2 for options in windowed for o in options)


def test_search_uses_leg_services_when_ready(session):
    direct(session, "t1", THU)
    fill_legs(session)
    session.execute(delete(LegService))  # ready but empty: legs path finds nothing
    session.commit()
    assert search_connections(session, A, B, time(8, 0), "weekday", START, END, NOW) == []
