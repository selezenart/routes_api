"""run_once: lock, plan-hour bookkeeping, throttle, station isolation (offline, SQLite)."""

from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import event, select

from tracker.collector.client import TimetablesClient
from tracker.collector.job import run_once
from tracker.collector.parser import BERLIN
from tracker.db.models import PlanHour, StopEvent
from tracker.db.session import create_schema, make_engine, make_session_factory

NOW = datetime(2026, 11, 13, 12, 10, tzinfo=BERLIN)
EMPTY = "<timetable/>"
HEILBRONN = "8000157"
STUTTGART = "8000096"


class Api:
    def __init__(self, plan_xml, fchg_xml):
        self.plan_xml, self.fchg_xml = plan_xml, fchg_xml
        self.paths: list[str] = []
        self.failing: set[str] = set()

    def __call__(self, request):
        path = request.url.path
        self.paths.append(path)
        if "/plan/" in path:
            eva = path.split("/")[-3]
            return httpx.Response(200, text=self.plan_xml if eva == HEILBRONN and path.endswith("/12") else EMPTY)
        if path.rsplit("/", 1)[-1] in self.failing:
            return httpx.Response(500)
        return httpx.Response(200, text=self.fchg_xml)

    def count(self, kind, eva=None):
        return len([p for p in self.paths if f"/{kind}/" in p and (eva is None or f"/{eva}" in p)])


class FakeTime:
    def __init__(self):
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def env(plan_xml, fchg_xml):
    api = Api(plan_xml, fchg_xml)
    fake = FakeTime()
    client = TimetablesClient("id", "key", transport=httpx.MockTransport(api), clock=fake.clock, sleep=fake.sleep)
    engine = make_engine("sqlite:///:memory:")
    create_schema(engine)
    factory = make_session_factory(engine)

    def run(now=NOW, stations=None, **kwargs):
        kwargs.setdefault("min_interval", 0.0)
        return run_once(
            client, factory, stations=stations or {HEILBRONN: "Heilbronn Hbf"},
            clock=lambda: now, sleep=fake.sleep, **kwargs,
        )

    return api, fake, factory, run


def stop_rows(factory, eva=HEILBRONN):
    with factory() as session:
        return {r.stop_id[:1]: r for r in session.scalars(select(StopEvent).where(StopEvent.eva == eva))}


def test_first_run_fetches_window_and_stores_delays(env):
    api, _, factory, run = env
    report = run()
    assert not report.skipped and [r.error for r in report.results] == [None]
    assert api.count("plan") == 5 and api.count("fchg") == 1
    rows = stop_rows(factory)
    assert rows["1"].delay_minutes == 8
    assert rows["2"].cancelled
    assert rows["6"].delay_minutes == 2  # extra train
    with factory() as session:
        recorded = session.scalars(select(PlanHour)).all()
    assert len(recorded) == 5 and sum(p.stops for p in recorded) == 4


def test_second_run_fetches_only_missing_hours(env):
    api, _, _, run = env
    run()
    api.paths.clear()
    run(now=NOW + timedelta(hours=1))  # window moves by one hour: only hour 15 is new
    assert [p.rsplit("/", 1)[-1] for p in api.paths if "/plan/" in p] == ["15"]
    assert api.count("fchg") == 1


def test_same_window_fetches_no_plans_but_keeps_delays(env):
    api, _, factory, run = env
    run()
    api.paths.clear()
    report = run(now=NOW + timedelta(minutes=3))
    assert api.count("plan") == 0 and api.count("fchg") == 1
    assert report.results[0].stops_saved > 0
    assert stop_rows(factory)["1"].delay_minutes == 8


def test_second_run_merges_changes_with_planned_stops_read_from_db(env):
    api, _, factory, run = env
    api.fchg_xml = EMPTY
    run()
    assert stop_rows(factory)["1"].delay_minutes == 0
    api.fchg_xml = open_fchg()
    api.paths.clear()
    run(now=NOW + timedelta(minutes=3))
    assert api.count("plan") == 0  # plan not fetched again, yet the delay is applied
    row = stop_rows(factory)["1"]
    assert row.delay_minutes == 8 and row.changed_platform == "5" and row.number == "19412"
    assert stop_rows(factory)["2"].cancelled


def open_fchg():
    from pathlib import Path

    return (Path(__file__).parent / "fixtures" / "fchg_8000157.xml").read_text(encoding="utf-8")


def test_plan_hours_older_than_six_hours_are_fetched_again_without_losing_delays(env):
    api, _, factory, run = env
    run()
    with factory() as session:
        for row in session.scalars(select(PlanHour)):
            if row.hour_start.hour == 12:
                row.fetched_at = row.fetched_at - timedelta(hours=7)
        session.commit()
    api.paths.clear()
    run()
    assert [p.rsplit("/", 1)[-1] for p in api.paths if "/plan/" in p] == ["12"]
    assert stop_rows(factory)["1"].delay_minutes == 8  # refetch must not reset changes
    with factory() as session:
        assert len(session.scalars(select(PlanHour)).all()) == 5


def test_skipped_when_lock_is_held(env, monkeypatch):
    from contextlib import contextmanager

    @contextmanager
    def held(session):
        yield False

    monkeypatch.setattr("tracker.collector.job.collection_lock", held)
    api, _, factory, run = env
    report = run()
    assert report.skipped and report.results == []
    assert api.paths == []


def test_requests_are_spaced_by_min_interval(env):
    api, fake, _, run = env
    run(min_interval=1.0)
    assert len(api.paths) == 6
    assert len(fake.sleeps) == 5 and all(s == pytest.approx(1.0) for s in fake.sleeps)


def test_failing_station_does_not_stop_others(env):
    api, _, factory, run = env
    api.failing = {HEILBRONN}
    report = run(stations={HEILBRONN: "Heilbronn Hbf", STUTTGART: "Stuttgart Hbf"})
    by_eva = {r.eva: r for r in report.results}
    assert by_eva[HEILBRONN].error and "500" in by_eva[HEILBRONN].error
    assert by_eva[STUTTGART].error is None and by_eva[STUTTGART].stops_saved == 1
    assert stop_rows(factory, STUTTGART)["6"].delay_minutes == 2
    assert stop_rows(factory)["1"].delay_minutes == 0  # plan stops of the failed station were kept


def test_plan_failure_still_polls_changes_and_reports_error(env):
    api, _, _, run = env
    api.plan_xml = "<timetable><broken"
    report = run()
    result = report.results[0]
    assert result.error.startswith("plan:") and result.stops_saved == 1
    assert api.count("fchg") == 1


def test_warm_run_makes_one_fchg_per_station(env):
    api, _, factory, run = env
    from tracker.stations import STATIONS

    n = len(STATIONS)
    assert n >= 21
    run(stations=STATIONS)
    assert api.count("plan") == n * 5 and api.count("fchg") == n
    api.paths.clear()
    report = run(stations=STATIONS, now=NOW + timedelta(minutes=5))
    assert api.count("plan") == 0 and api.count("fchg") == n
    assert len(report.results) == n and all(r.error is None for r in report.results)
    api.paths.clear()
    run(stations=STATIONS, now=NOW + timedelta(hours=1, minutes=5))
    assert api.count("plan") == n and api.count("fchg") == n


def test_only_given_stations_are_written(env):
    _, _, factory, run = env
    run()
    with factory() as session:
        assert {r.eva for r in session.scalars(select(StopEvent))} == {HEILBRONN}


def test_archive_is_optional_and_used_when_given(env, tmp_path):
    _, _, _, run = env
    run(archive_dir=tmp_path)
    assert any(tmp_path.rglob("fchg_*.xml.gz"))


def test_revoked_cancellation_does_not_stick(env):
    api, _, factory, run = env
    run()
    assert stop_rows(factory)["2"].cancelled
    api.fchg_xml = EMPTY  # the feed no longer mentions the cancellation
    run(now=NOW + timedelta(minutes=3))
    assert not stop_rows(factory)["2"].cancelled


def test_stop_that_left_the_feed_keeps_its_delay_and_counts_as_checked(env):
    api, _, factory, run = env
    run()
    long_ago = datetime(2026, 11, 1, tzinfo=BERLIN)
    with factory() as session:
        for row in session.scalars(select(StopEvent)):
            row.updated_at = long_ago
        session.commit()
    api.fchg_xml = EMPTY
    report = run(now=NOW + timedelta(minutes=3))
    row = stop_rows(factory)["1"]
    assert row.delay_minutes == 8 and row.changed_platform == "5"
    # updated_at >= planned_time is what makes a stop "observed" for the statistics
    assert row.updated_at > long_ago.replace(tzinfo=None)
    assert report.results[0].stops_saved == len(stop_rows(factory))


def test_warm_run_reads_only_stops_the_feed_mentions(env):
    api, _, factory, run = env
    run()
    api.fchg_xml = '<timetable><s id="2222222222222222222-2611131215-1"><dp cs="p"/></s></timetable>'
    read = []

    def count(state):
        if state.is_select:
            read.append(str(state.statement))

    event.listen(factory, "do_orm_execute", count)
    run(now=NOW + timedelta(minutes=3))
    event.remove(factory, "do_orm_execute", count)
    stops = [sql for sql in read if "FROM stop_events" in sql and "stop_events.category" in sql]
    assert len(stops) == 1 and "stop_events.stop_id IN" in stops[0]


def test_explicit_planned_status_clears_cancellation(env):
    api, _, factory, run = env
    run()
    api.fchg_xml = '<timetable><s id="2222222222222222222-2611131215-1"><dp cs="p"/></s></timetable>'
    run(now=NOW + timedelta(minutes=3))
    assert not stop_rows(factory)["2"].cancelled


THREE = {HEILBRONN: "Heilbronn Hbf", STUTTGART: "Stuttgart Hbf", "8000284": "Nürnberg Hbf"}


def fchg_order(api):
    return [p.rsplit("/", 1)[-1] for p in api.paths if "/fchg/" in p]


def test_starting_station_rotates_between_runs(env):
    api, _, _, run = env
    firsts = set()
    for i in range(3):
        api.paths.clear()
        run(now=NOW + timedelta(minutes=5 * i), stations=THREE)
        order = fchg_order(api)
        assert sorted(order) == sorted(THREE)
        firsts.add(order[0])
    assert firsts == set(THREE)


def test_results_stay_in_station_order(env):
    _, _, _, run = env
    report = run(now=NOW + timedelta(minutes=5), stations=THREE)
    assert [r.eva for r in report.results] == list(THREE)


def test_over_budget_stations_report_out_of_time(env):
    api, _, _, run = env
    ticks = iter(range(100))
    # each clock() call advances 100 s: start 0, checks at 100, 200, 300, 400
    clock = lambda: NOW + timedelta(seconds=100 * next(ticks))
    stations = {**THREE, "8000261": "München Hbf"}
    from tracker.collector.job import run_once

    client_run = env  # reuse api and factory through run's closure
    report = run_once(
        _client(api), client_run[2], stations=stations, clock=clock, sleep=lambda s: None,
        min_interval=0.0, deadline_seconds=240,
    )
    errors = [r.error for r in report.results]
    assert errors.count("out of time") == 2 and errors.count(None) == 2
    assert len(fchg_order(api)) == 2


def _client(api):
    return TimetablesClient("id", "key", transport=httpx.MockTransport(api))


def _age_hours(factory, ages_by_hour):
    with factory() as session:
        for row in session.scalars(select(PlanHour)):
            if row.hour_start.hour in ages_by_hour:
                row.fetched_at = row.fetched_at - timedelta(hours=ages_by_hour[row.hour_start.hour])
        session.commit()


def test_stale_plan_refresh_is_spread_oldest_first(env):
    api, _, factory, run = env
    run()
    _age_hours(factory, {10: 7, 11: 9, 12: 8})  # three stale hours, 11 the oldest
    api.paths.clear()
    run()
    assert [p.rsplit("/", 1)[-1] for p in api.paths if "/plan/" in p] == ["11"]
    api.paths.clear()
    run()
    assert [p.rsplit("/", 1)[-1] for p in api.paths if "/plan/" in p] == ["12"]
    api.paths.clear()
    run(max_stale_refresh=5)
    assert [p.rsplit("/", 1)[-1] for p in api.paths if "/plan/" in p] == ["10"]


def test_missing_hours_are_fetched_even_when_stale_budget_is_used(env):
    api, _, factory, run = env
    run()
    _age_hours(factory, {10: 7, 11: 8})
    with factory() as session:
        for row in session.scalars(select(PlanHour)):
            if row.hour_start.hour == 13:
                session.delete(row)
        session.commit()
    api.paths.clear()
    run()
    assert sorted(p.rsplit("/", 1)[-1] for p in api.paths if "/plan/" in p) == ["11", "13"]


def test_run_once_calls_roll_up_and_reports_it(env):
    _, _, factory, run = env
    old = datetime(2026, 10, 1, 8, 0, tzinfo=BERLIN)
    with factory() as session:
        session.add(StopEvent(
            eva=HEILBRONN, stop_id="old", station="H", cancelled=False, updated_at=old,
            planned_time=old, delay_minutes=0, hour_berlin=8, weekday_berlin=3,
        ))
        session.commit()
    report = run()
    assert report.rollup is not None and report.rollup.days[0].isoformat() == "2026-10-01"
    assert "old" not in {r.stop_id for r in stop_rows(factory).values()}


def test_run_once_survives_roll_up_failure(env, monkeypatch):
    _, _, factory, run = env

    def boom(session, now):
        raise RuntimeError("db gone")

    monkeypatch.setattr("tracker.collector.job.roll_up", boom)
    report = run()
    assert report.rollup is None and not report.skipped
    assert report.results[0].error is None


def test_roll_up_skipped_when_out_of_time(env, monkeypatch):
    api, _, factory, _ = env
    from tracker.collector.job import run_once

    called = []
    monkeypatch.setattr("tracker.collector.job.roll_up", lambda s, n: called.append(1))
    ticks = iter(range(100))
    clock = lambda: NOW + timedelta(seconds=300 * next(ticks))  # past the deadline after the start
    report = run_once(
        _client(api), factory, stations={HEILBRONN: "Heilbronn Hbf"}, clock=clock,
        sleep=lambda s: None, min_interval=0.0, deadline_seconds=240,
    )
    assert report.rollup is None and not called


def test_run_once_builds_legs_and_reports_them(env):
    _, _, factory, run = env
    report = run()
    assert report.legs is not None and report.legs.built_until is not None


def test_run_once_prunes_legs_up_to_rolled_until(env):
    from datetime import date

    from tracker.db.models import LegService, RetentionState

    _, _, factory, run = env
    with factory() as session:
        session.add(LegService(
            line="RE1", from_eva=HEILBRONN, to_eva="8000096", dep_min=1, arr_wall=2, duration=1,
            day_type="weekday", passed="", runs="[]", last_date=date(2026, 9, 1), updated_at=NOW,
        ))
        session.add(RetentionState(id=1, rolled_until=date(2026, 10, 1), updated_at=NOW))
        session.commit()
    run()
    with factory() as session:
        assert session.scalar(select(LegService.id)) is None


def test_run_once_survives_build_legs_failure(env, monkeypatch):
    _, _, factory, run = env

    def boom(session, now, **kwargs):
        raise RuntimeError("db gone")

    monkeypatch.setattr("tracker.collector.job.build_legs", boom)
    report = run()
    assert report.legs is None and not report.skipped and report.rollup is not None


def test_run_once_calls_build_legs_with_time_left(env, monkeypatch):
    _, _, factory, run = env
    seen = []

    def fake(session, now, *, time_left):
        seen.append(time_left())
        return "report"

    monkeypatch.setattr("tracker.collector.job.build_legs", fake)
    assert run().legs == "report" and seen == [True]


def test_build_legs_skipped_when_out_of_time(env, monkeypatch):
    api, _, factory, _ = env
    from tracker.collector.job import run_once

    called = []
    monkeypatch.setattr("tracker.collector.job.build_legs", lambda *a, **k: called.append(1))
    ticks = iter(range(100))
    clock = lambda: NOW + timedelta(seconds=300 * next(ticks))
    report = run_once(
        _client(api), factory, stations={HEILBRONN: "Heilbronn Hbf"}, clock=clock,
        sleep=lambda s: None, min_interval=0.0, deadline_seconds=240,
    )
    assert report.legs is None and not called
