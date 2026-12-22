"""Measure how many bytes a day of collection reads out of PostgreSQL (Neon bills this).

Runs the real ``run_once`` for one simulated day against a throwaway local PostgreSQL, through a
small TCP proxy that counts bytes sent by the server. The timetable is synthetic: STATIONS
stations, about ``--stops`` stops a day. No network, no API key.

    docker run -d --rm --name transfer-bench -e POSTGRES_PASSWORD=bench -p 127.0.0.1:55432:5432 postgres:16-alpine
    PYTHONPATH=. .venv/bin/python _tools/measure_transfer.py --every 30

Every measurement creates its own database on that server; stopping the container removes them.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import socket
import threading
import time as clock
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from sqlalchemy import insert, text

from tracker.collector.job import run_once
from tracker.collector.parser import BERLIN
from tracker.db.models import Base, LegBuildState, LegService, StopEvent
from tracker.db.session import make_engine, make_session_factory
from tracker.routing.search import search_connections
from tracker.stations import STATIONS

SERVER = ("127.0.0.1", 55432)
DAY = date(2026, 12, 10)  # a Thursday
EVAS = list(STATIONS)
FEED_SHARE = 0.7  # share of stops the change feed mentions


class CountingProxy:
    """Forwards TCP connections to SERVER; ``sent`` counts bytes from server to client."""

    def __init__(self) -> None:
        self.sent = 0
        self._lock = threading.Lock()
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.port = self._listener.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while True:
            client, _ = self._listener.accept()
            server = socket.create_connection(SERVER)
            for source, target, counted in ((client, server, False), (server, client, True)):
                source.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                threading.Thread(target=self._pump, args=(source, target, counted), daemon=True).start()

    def _pump(self, source, target, counted) -> None:
        try:
            while data := source.recv(65536):
                if counted:
                    with self._lock:
                        self.sent += len(data)
                target.sendall(data)
        except OSError:
            pass
        finally:
            for sock in (source, target):
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass


def make_trips(stops_per_day: int) -> list[tuple]:
    """(trip number, line, [(eva, arrival minute, departure minute)]), the same every day."""
    rng = random.Random(7)
    trips, total = [], 0
    while total < stops_per_day:
        size = rng.choice([1, 2, 2, 3, 3, 4, 6])
        minute = rng.randrange(5 * 60, 23 * 60)
        route = []
        for eva in rng.sample(EVAS, size):
            route.append((eva, minute, minute + 2))
            minute += rng.randrange(10, 45)
        trips.append((len(trips), f"RE{len(trips) % 400}", route))
        total += size
    return trips


class Timetable:
    """Fake TimetablesClient that answers from the synthetic trips."""

    def __init__(self, trips) -> None:
        self.now: datetime | None = None
        self.by_station = defaultdict(list)
        for day in (DAY - timedelta(days=1), DAY, DAY + timedelta(days=1)):
            for stop in day_stops(trips, day):
                self.by_station[stop["eva"]].append(stop)

    def configure_throttle(self, *_args) -> None:
        pass

    def plan(self, eva: str, hour: datetime) -> str:
        found = [s for s in self.by_station[eva] if hour <= s["dep"] < hour + timedelta(hours=1)]
        return self._xml(found, lambda s: (
            f'<s id="{s["id"]}"><tl c="RE" n="{s["number"]}"/>'
            f'<ar pt="{s["arr"]:%y%m%d%H%M}" pp="5" l="{s["line"]}"/>'
            f'<dp pt="{s["dep"]:%y%m%d%H%M}" pp="5" l="{s["line"]}"/></s>'))

    def full_changes(self, eva: str) -> str:
        first, last = self.now - timedelta(hours=2), self.now + timedelta(hours=8)
        found = [s for s in self.by_station[eva] if first <= s["dep"] < last and s["in_feed"]]
        return self._xml(found, lambda s: (
            f'<s id="{s["id"]}"><ar ct="{s["arr"] + self._late(s):%y%m%d%H%M}"/>'
            f'<dp ct="{s["dep"] + self._late(s):%y%m%d%H%M}"/></s>'))

    def _late(self, stop) -> timedelta:
        """The final delay is known from departure on; before that the forecast moves."""
        ahead = max(int((stop["dep"] - self.now).total_seconds() // 1800), 0)
        return timedelta(minutes=max(stop["late"] - ahead, 0))

    @staticmethod
    def _xml(stops, render) -> str:
        return "<timetable>" + "".join(map(render, stops)) + "</timetable>"


def day_stops(trips, day: date):
    midnight = datetime.combine(day, time(), tzinfo=BERLIN)
    rng = random.Random(day.toordinal())
    for number, line, route in trips:
        late, in_feed = rng.choice([0, 0, 1, 2, 4, 9, 20]), rng.random() < FEED_SHARE
        for i, (eva, arr, dep) in enumerate(route, start=1):
            yield {
                "id": f"{trip_id(number, day)}-{i}", "eva": eva, "line": line, "number": number,
                "arr": midnight + timedelta(minutes=arr), "dep": midnight + timedelta(minutes=dep),
                "late": late, "in_feed": in_feed,
            }


def trip_id(number: int, day: date) -> str:
    return f"-{8_000_000_000_000_000_000 + number}-{day:%y%m%d}0500"


def seed(factory, trips) -> int:
    """Yesterday's stops and 13 days of packed runs, as after two weeks of collection."""
    before = DAY - timedelta(days=1)
    stops = [dict(
        eva=s["eva"], stop_id=s["id"], station=STATIONS[s["eva"]], category="RE", number=str(s["number"]),
        line=s["line"], planned_arrival=s["arr"], planned_departure=s["dep"], planned_platform="5",
        changed_arrival=s["arr"] + timedelta(minutes=s["late"]),
        changed_departure=s["dep"] + timedelta(minutes=s["late"]), cancelled=False,
        updated_at=s["dep"] + timedelta(hours=2), planned_time=s["dep"], delay_minutes=s["late"],
        hour_berlin=s["dep"].hour, weekday_berlin=s["dep"].weekday(),
    ) for s in day_stops(trips, before)]
    history = [d for d in (DAY - timedelta(days=n) for n in range(13, 0, -1)) if d.weekday() < 5]
    legs = {}
    for number, line, route in trips:
        runs = json.dumps([[d.isoformat(), 3, trip_id(number, d)] for d in history], separators=(",", ":"))
        for i, (a, _, dep) in enumerate(route):
            for j, (b, arr, _) in enumerate(route[i + 1:], start=i + 1):
                key = (line, a, b, dep, arr % 1440)
                legs[key] = dict(
                    line=line, from_eva=a, to_eva=b, dep_min=dep % 1440, arr_wall=arr % 1440,
                    duration=arr - dep, day_type="weekday", passed=",".join(sorted(r[0] for r in route[i + 1:j])),
                    runs=runs, last_date=before, updated_at=datetime.now(BERLIN),
                )
    unique = {(v["line"], v["from_eva"], v["to_eva"], v["dep_min"], v["arr_wall"]): v for v in legs.values()}
    with factory() as session:
        session.execute(insert(StopEvent), stops)
        session.execute(insert(LegService), list(unique.values()))
        session.add(LegBuildState(id=1, built_until=datetime.combine(DAY, time(), tzinfo=BERLIN) - timedelta(hours=3)))
        session.commit()
    return len(unique)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--every", type=int, default=30, help="minutes between runs")
    parser.add_argument("--stops", type=int, default=46_000, help="stops per day")
    parser.add_argument("--load", type=float, default=0.2,
                        help="share of the stops really simulated; results are scaled up (1 = exact, slow)")
    args = parser.parse_args()

    base = f"postgresql+psycopg://postgres:bench@{SERVER[0]}:{SERVER[1]}"
    name = f"bench_{os.getpid()}"  # own database, so several measurements can run at once
    with make_engine(f"{base}/postgres").connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    direct = make_engine(f"{base}/{name}")
    Base.metadata.create_all(direct)
    trips = make_trips(int(args.stops * args.load))
    services = seed(make_session_factory(direct), trips)
    proxy = CountingProxy()
    factory = make_session_factory(
        make_engine(f"postgresql+psycopg://postgres:bench@127.0.0.1:{proxy.port}/{name}?sslmode=disable")
    )
    client = Timetable(trips)
    midnight = datetime.combine(DAY, time(), tzinfo=BERLIN)
    runs = 24 * 60 // args.every
    started, by_run = clock.perf_counter(), []
    for i in range(runs):
        client.now = midnight + timedelta(minutes=i * args.every)
        before = proxy.sent
        report = run_once(
            client, factory, stations=STATIONS, min_interval=0.0, clock=lambda: client.now, sleep=lambda _s: None
        )
        assert all(r.error is None for r in report.results), [r for r in report.results if r.error][:3]
        assert report.legs is not None and report.rollup is not None
        by_run.append(proxy.sent - before)
    day_mb = proxy.sent / 1e6 / args.load
    print(f"{len(STATIONS)} stations, {args.stops} stops/day, {services / args.load:.0f} leg services, {runs} runs, load {args.load}")
    print(f"collection: {day_mb:.0f} MB/day, {day_mb * 30 / 1000:.1f} GB/month "
          f"(largest run {max(by_run) / 1e6 / args.load:.1f} MB, {(clock.perf_counter() - started) / runs:.1f} s per run)")
    now = midnight + timedelta(hours=24)
    for changes in (0, 1, 2):
        before = proxy.sent
        with factory() as session:
            search_connections(session, EVAS[0], EVAS[1], time(8), "weekday",
                               now - timedelta(days=14), now, now, max_transfers=changes)
        print(f"search with up to {changes} changes: {(proxy.sent - before) / 1e6 / args.load:.2f} MB")
    with direct.connect() as conn:
        rows = conn.execute(text(
            "SELECT count(*), sum(delay_minutes), sum((updated_at >= planned_time)::int) FROM stop_events")).one()
        legs = conn.execute(text("SELECT count(*), sum(length(runs)) FROM leg_services")).one()
    print(f"check: stop_events rows/delays/observed {tuple(rows)}, leg_services rows/chars {tuple(legs)}")


if __name__ == "__main__":
    main()
