"""Most reliable connection between two collected stations. Week 4, task A.

Pipeline: load precomputed leg services (``leg_services``, built from observed stop events by
tracker.routing.legs: runs linked by trip id, grouped by line, A, B, planned departure time of
day, day type), then search the station graph for direct connections and
connections with up to two changes (DFS over stations, as in the original route finder in
src/routes/utils.py). A leg that rides through a station already used by the chain (the
destination, an earlier change, the start) is dropped: nobody travels past the goal and back.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import cached_property
import json
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from tracker.api.schemas import ConnectionLeg, ConnectionOption
from tracker.collector.parser import BERLIN
from tracker.db.models import LegBuildState, LegService
from tracker.db.models import StopEvent as S
from tracker.stations import STATIONS

MIN_TRANSFER_MINUTES = 5
MAX_TRANSFER_MINUTES = 120  # longer waits are not a sensible transfer
MAX_TRANSFERS = 2
MIN_RUNS = 3  # services seen fewer times are too thin to rank on
WINDOW_HOURS = 3
MISSED_TRANSFER_PENALTY_MINUTES = 60  # when no later train to wait for is known
WAIT_MARGIN_MINUTES = 180  # later services loaded to price a missed change, see load_services
LATE_MINUTES = 6  # same threshold as tracker.db.stats
DAY = 24 * 60

DayType = Literal["weekday", "weekend"]


@dataclass(frozen=True)
class Run:
    """One train going from A to B once."""

    trip: str
    line: str
    from_eva: str
    to_eva: str
    departure: datetime
    arrival: datetime
    arrival_delay: int | None  # None: cancelled at A or B
    passed: tuple[str, ...] = ()  # collected stations the trip stops at between A and B


@dataclass
class Service:
    """Runs of one line from A to B at the same planned time of day and day type."""

    line: str
    from_eva: str
    to_eva: str
    dep_min: int  # planned departure, minutes since midnight (Berlin)
    duration: int  # planned minutes A -> B
    day_type: DayType
    delays: list[int] = field(default_factory=list)  # arrival delays of runs that ran
    cancelled: int = 0
    trips: set[str] = field(default_factory=set)
    passed: set[str] = field(default_factory=set)  # stations any run stopped at between A and B

    @property
    def runs(self) -> int:
        return len(self.delays) + self.cancelled

    @property
    def arr_min(self) -> int:
        return self.dep_min + self.duration  # may pass 1440

    @property
    def avg_delay(self) -> float | None:
        return sum(self.delays) / len(self.delays) if self.delays else None

    @property
    def cancelled_share(self) -> float:
        return self.cancelled / self.runs

    @property
    def on_time_share(self) -> float:
        return sum(d < LATE_MINUTES for d in self.delays) / self.runs

    @property
    def expected_delay(self) -> float:
        """Mean delay at B; a cancelled run costs the missed-transfer penalty."""
        c = self.cancelled_share
        return (1 - c) * (self.avg_delay or 0.0) + c * MISSED_TRANSFER_PENALTY_MINUTES


def _berlin(t: datetime) -> datetime:
    """SQLite returns naive Berlin wall time, PostgreSQL aware datetimes."""
    return t.replace(tzinfo=BERLIN) if t.tzinfo is None else t.astimezone(BERLIN)


def _day_type(t: datetime) -> DayType:
    return "weekday" if t.weekday() < 5 else "weekend"


def _hm(minutes: int) -> str:
    minutes %= DAY
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _split_id(stop_id: str) -> tuple[str, int] | None:
    trip, _, order = stop_id.rpartition("-")
    return (trip, int(order)) if trip and order.isdigit() else None


def _minutes(planned: datetime, changed: datetime | None) -> int:
    return 0 if changed is None else int((changed - planned).total_seconds() // 60)


def load_runs(session: Session, start: datetime, end: datetime, now: datetime) -> list[Run]:
    """Observed past leg runs between collected stations, linked by trip id.

    A stop counts when its planned_time (departure, else arrival) is in the period and observed,
    like in tracker/db/stats.py. So a middle stop B, which has a departure, is filtered by its
    departure time, not its arrival.
    """
    start, end, now = (t.astimezone(BERLIN) for t in (start, end, now))
    rows = session.execute(
        select(
            S.eva, S.stop_id, S.line, S.cancelled, S.planned_arrival, S.changed_arrival,
            S.planned_departure,
        ).where(
            S.eva.in_(list(STATIONS)),
            S.planned_time >= start, S.planned_time < end, S.planned_time < now,
            S.updated_at >= S.planned_time,
        )
    )
    return link_runs(rows)


def link_runs(rows) -> list[Run]:
    """Link stop rows into leg runs by trip id (shared by ``load_runs`` and legs building).

    Each row needs ``eva, stop_id, line, cancelled, planned_arrival, changed_arrival,
    planned_departure``; the caller has already filtered them (period, observed).
    """
    trips: dict[str, list[tuple[int, object]]] = defaultdict(list)
    for row in rows:
        if (parts := _split_id(row.stop_id)) is not None:
            trips[parts[0]].append((parts[1], row))
    runs = []
    for trip, stops in trips.items():
        stops.sort(key=lambda item: item[0])
        for i, (order_a, a) in enumerate(stops):
            if a.planned_departure is None:
                continue
            between: list[str] = []  # evas of the stops after A and before the current B
            for order_b, b in stops[i + 1:]:
                run = None
                if not (order_b == order_a or b.eva == a.eva or b.planned_arrival is None):
                    dep, arr = _berlin(a.planned_departure), _berlin(b.planned_arrival)
                    if arr.astimezone(UTC) > dep.astimezone(UTC):
                        delay = None
                        if not (a.cancelled or b.cancelled):
                            delay = _minutes(b.planned_arrival, b.changed_arrival)
                        passed = tuple(between)
                        if a.eva in passed or b.eva in passed:
                            passed = tuple(e for e in passed if e not in (a.eva, b.eva))
                        run = Run(trip, a.line or b.line or "?", a.eva, b.eva, dep, arr, delay, passed)
                if run is not None:
                    runs.append(run)
                between.append(b.eva)
    return runs


def load_services(
    session: Session, from_eva: str, to_eva: str, day_type: DayType, start: datetime, end: datetime,
    now: datetime, *, max_transfers: int = 1, depart_after: time | None = None,
) -> list[Service]:
    """Services from precomputed ``leg_services`` (week 9, step 2).

    Replaces ``build_services(load_runs(...))`` in ``search_connections``. Loads only rows of
    ``day_type`` that a search with ``max_transfers`` can use: services leaving ``from_eva``,
    services into ``to_eva`` and, for 2 changes, services from a station reached from
    ``from_eva`` to a station that has a service into ``to_eva`` (few queries, not one per
    station). With ``depart_after`` those middle services are limited to departures that a first
    leg leaving within WINDOW_HOURS can reach, plus WAIT_MARGIN for the cost of a missed change
    (``_miss_cost``, capped, so later services do not change it). Each row becomes a ``Service`` with only the runs entries whose date lies in the
    Berlin days of [start, end) and whose departure is before ``now``: delays (non-null),
    cancelled (null count), trips; ``passed`` split from the comma list. Services with no entry
    left are dropped (MIN_RUNS stays the caller's filter).
    """
    first_day = start.astimezone(BERLIN).date()
    last_day = (end.astimezone(BERLIN) - timedelta(microseconds=1)).date()
    now_b = now.astimezone(BERLIN)
    today, now_min = now_b.date(), now_b.hour * 60 + now_b.minute
    L = LegService
    base = L.day_type == day_type
    rows: dict[int, LegService] = {}

    def fetch(*conds) -> list[LegService]:
        found = session.scalars(select(L).where(base, *conds)).all()
        rows.update({r.id: r for r in found})
        return list(found)

    out = fetch(L.from_eva == from_eva) if max_transfers else fetch(L.from_eva == from_eva, L.to_eva == to_eva)
    if max_transfers:
        into = fetch(L.to_eva == to_eva)
        if max_transfers >= 2:
            entries = {r.from_eva for r in into} - {from_eva}
            reached = [r for r in out if r.to_eva != to_eva]
            if entries and (middle := _reachable(reached, depart_after)):
                fetch(or_(*middle), L.to_eva.in_(entries))
    services = []
    for row in rows.values():
        service = Service(row.line, row.from_eva, row.to_eva, row.dep_min, row.duration, row.day_type,
                          passed=set(filter(None, row.passed.split(","))))
        for day_s, delay, trip in json.loads(row.runs):
            d = date.fromisoformat(day_s)
            if not first_day <= d <= last_day or d > today or (d == today and row.dep_min > now_min):
                continue
            service.trips.add(trip)
            if delay is None:
                service.cancelled += 1
            else:
                service.delays.append(delay)
        if service.runs:
            services.append(service)
    return services


def _reachable(first_legs: list[LegService], depart_after: time | None) -> list:
    """One condition per station that ``first_legs`` reach: its services a change can use."""
    L = LegService
    if depart_after is None:
        return [L.from_eva == eva for eva in {r.to_eva for r in first_legs}]
    start = depart_after.hour * 60 + depart_after.minute
    arrivals: dict[str, list[int]] = defaultdict(list)  # minutes after ``start``
    for r in first_legs:
        if (offset := (r.dep_min - start) % DAY) < WINDOW_HOURS * 60:
            arrivals[r.to_eva].append(offset + r.duration)
    conditions = []
    for eva, minutes in arrivals.items():
        first = min(minutes) + MIN_TRANSFER_MINUTES
        span = max(minutes) + MAX_TRANSFER_MINUTES + WAIT_MARGIN_MINUTES - first
        if span >= DAY:
            conditions.append(L.from_eva == eva)
            continue
        lo = (start + first) % DAY
        hi = (lo + span) % DAY
        inside = L.dep_min.between(lo, hi) if lo <= hi else or_(L.dep_min >= lo, L.dep_min <= hi)
        conditions.append(and_(L.from_eva == eva, inside))
    return conditions


def build_services(runs: list[Run]) -> list[Service]:
    """Group runs by (line, A, B, departure HH:MM, arrival HH:MM, day type)."""
    services: dict[tuple, Service] = {}
    for run in runs:
        dep_min = run.departure.hour * 60 + run.departure.minute
        # elapsed minutes on UTC instants: wall-clock subtraction is wrong across DST changes
        duration = int((run.arrival.astimezone(UTC) - run.departure.astimezone(UTC)).total_seconds() // 60)
        arr_wall = run.arrival.hour * 60 + run.arrival.minute
        key = (run.line, run.from_eva, run.to_eva, dep_min, arr_wall,
               _day_type(run.departure))
        service = services.get(key)
        if service is None:
            service = services[key] = Service(run.line, run.from_eva, run.to_eva, dep_min,
                                              duration, key[-1])
        service.trips.add(run.trip)
        service.passed.update(run.passed)
        if run.arrival_delay is None:
            service.cancelled += 1
        else:
            service.delays.append(run.arrival_delay)
    return list(services.values())


def _slack(first: Service, second: Service) -> int:
    """Planned minutes between arriving with ``first`` and leaving with ``second``."""
    return (second.dep_min - first.arr_min) % DAY


class _Leaving:
    """Services leaving one station, sorted by departure, for range lookups by time of day."""

    def __init__(self) -> None:
        self.items: list[Service] = []
        self.keys: list[int] = []
        self.by_target: dict[str, tuple[list[Service], list[int]]] = {}

    def add_all(self, services: list[Service]) -> None:
        self.items = sorted(services, key=lambda s: s.dep_min)
        self.keys = [s.dep_min for s in self.items]
        targets: dict[str, list[Service]] = defaultdict(list)
        for s in self.items:
            targets[s.to_eva].append(s)
        self.by_target = {t: (v, [s.dep_min for s in v]) for t, v in targets.items()}

    def within(self, lo: int, span: int, to_eva: str | None = None) -> Iterator[Service]:
        """Services departing at minute ``lo`` .. ``lo + span`` (inclusive, wraps at midnight)."""
        if to_eva is None:
            items, keys = self.items, self.keys
        else:
            items, keys = self.by_target.get(to_eva, ([], []))
        lo %= DAY
        hi = lo + span
        yield from items[bisect_left(keys, lo):bisect_right(keys, min(hi, DAY - 1))]
        if hi >= DAY:
            yield from items[:bisect_right(keys, hi - DAY)]


def _chains(
    services: list[Service], from_eva: str, to_eva: str, rel_start: int, max_transfers: int
) -> list[list[Service]]:
    """DFS over stations: every leg chain from ``from_eva`` to ``to_eva``.

    No station is visited twice and no leg rides through a station the chain already used or
    the destination; no train is boarded twice. Slack and the departure window are applied with
    sorted-time lookups, and the last allowed leg only looks at services into ``to_eva``, so
    21 stations with dozens of services per pair stay fast.
    """
    by_station: dict[str, list[Service]] = defaultdict(list)
    for s in services:
        by_station[s.from_eva].append(s)
    leaving: dict[str, _Leaving] = {}
    for eva, group in by_station.items():
        leaving[eva] = _Leaving()
        leaving[eva].add_all(group)

    found: list[list[Service]] = []

    def walk(station: str, visited: set[str], chain: list[Service]) -> None:
        lv = leaving.get(station)
        if lv is None:
            return
        last_leg = len(chain) >= max_transfers
        target = to_eva if last_leg else None
        if chain:
            candidates = lv.within(chain[-1].arr_min + MIN_TRANSFER_MINUTES,
                                   MAX_TRANSFER_MINUTES - MIN_TRANSFER_MINUTES, target)
        else:
            candidates = lv.within(rel_start, WINDOW_HOURS * 60 - 1, target)
        for s in candidates:
            if s.to_eva in visited or s.passed & (visited | {to_eva}):
                continue
            if any(s.to_eva in c.passed for c in chain):  # riding on to a station an earlier leg passed
                continue
            if any(c.trips & s.trips for c in chain):  # same train again: stay on board instead
                continue
            if s.to_eva == to_eva:
                found.append([*chain, s])
            elif not last_leg:
                walk(s.to_eva, visited | {s.to_eva}, [*chain, s])

    walk(from_eva, {from_eva}, [])
    return found


ServiceIndex = dict[tuple[str, str, DayType], list[Service]]


def index_services(services: list[Service]) -> ServiceIndex:
    """Services per (from, to, day type), sorted by planned departure."""
    index: ServiceIndex = defaultdict(list)
    for s in sorted(services, key=lambda s: s.dep_min):
        index[(s.from_eva, s.to_eva, s.day_type)].append(s)
    return index


def _miss_cost(index: ServiceIndex, first: Service, chosen: Service) -> float:
    """Minutes lost after missing ``chosen``: wait for the next later service, else penalty.

    The next service must leave at least MIN_TRANSFER_MINUTES after the first leg's planned
    arrival plus its average delay, so it is one the late first leg can actually catch.
    """
    earliest = first.arr_min + (first.avg_delay or 0.0) + MIN_TRANSFER_MINUTES
    later = [
        s for s in index[(chosen.from_eva, chosen.to_eva, chosen.day_type)]
        if s.dep_min != chosen.dep_min and (s.dep_min - first.arr_min) % DAY >= earliest - first.arr_min
    ]
    if not later:
        return MISSED_TRANSFER_PENALTY_MINUTES
    nxt = min(later, key=lambda s: (s.dep_min - chosen.dep_min) % DAY)
    wait = (nxt.dep_min - chosen.dep_min) % DAY + nxt.duration - chosen.duration
    return min(wait + (nxt.avg_delay or 0.0), MISSED_TRANSFER_PENALTY_MINUTES)


def _leg(s: Service) -> ConnectionLeg:
    return ConnectionLeg(
        line=s.line, from_eva=s.from_eva, from_name=STATIONS[s.from_eva],
        to_eva=s.to_eva, to_name=STATIONS[s.to_eva],
        departure=_hm(s.dep_min), arrival=_hm(s.arr_min), runs=s.runs,
        avg_arrival_delay_minutes=None if s.avg_delay is None else round(s.avg_delay, 1),
        on_time_share=round(s.on_time_share, 3), cancelled_share=round(s.cancelled_share, 3),
    )


@dataclass
class Scored:
    """Numbers of one chain; the pydantic option is only built when someone asks for it."""

    chain: list[Service]
    slacks: list[int]
    duration: int
    miss: float | None  # chance of missing at least one change
    expected: float  # expected arrival delay, minutes
    expected_arrival: float  # minutes after depart_after, so midnight crossings sort right
    on_time: float
    depart_offset: int = 0  # minutes after depart_after

    @property
    def transfers(self) -> int:
        return len(self.chain) - 1

    @cached_property
    def option(self) -> ConnectionOption:
        first = self.chain[0]
        return ConnectionOption(
            legs=[_leg(s) for s in self.chain], transfers=self.transfers, transfer_minutes=self.slacks,
            planned_departure=_hm(first.dep_min), planned_arrival=_hm(first.dep_min + self.duration),
            planned_duration_minutes=self.duration,
            missed_transfer_share=None if self.miss is None else round(self.miss, 3),
            expected_arrival_delay_minutes=round(self.expected, 1), on_time_share=round(self.on_time, 3),
        )


def score(
    index: ServiceIndex, chain: list[Service], rel_start: int,
    cache: dict[tuple[int, int], float] | None = None,
) -> Scored:
    """Numbers for one chain of one to three legs.

    Independence is assumed: a miss at one change and the delays on other legs are unrelated.
    Change i is missed with chance miss_i (first leg cancelled or later than the slack minus
    MIN_TRANSFER_MINUTES). missed_transfer_share = 1 - prod(1 - miss_i) and
    on_time_share = prod(1 - miss_i) * last leg on_time_share.
    Expected delay, folded from the last change backwards: a miss costs the wait for the next
    catchable later service on that leg's (from, to, day type), else the penalty. Behind the last
    change that is the whole answer; behind an earlier change the trip is assumed to then
    follow the last leg's own expected lateness (simple approximation, further misses after a
    miss are ignored).
    """
    first, last = chain[0], chain[-1]
    slacks = [_slack(a, b) for a, b in zip(chain, chain[1:])]
    misses = [
        (a.cancelled + sum(d > slack - MIN_TRANSFER_MINUTES for d in a.delays)) / a.runs
        for a, slack in zip(chain, slacks)
    ]
    expected = last.expected_delay
    for n in range(len(misses) - 1, -1, -1):
        key = (id(chain[n]), id(chain[n + 1]))
        if cache is None:
            cost = _miss_cost(index, chain[n], chain[n + 1])
        else:  # ids are stable while ``services`` lives; the cache lives for one search only
            cost = cache.get(key)
            if cost is None:
                cost = cache[key] = _miss_cost(index, chain[n], chain[n + 1])
        if n < len(misses) - 1:
            cost += last.expected_delay
        expected = (1 - misses[n]) * expected + misses[n] * cost
    caught = 1.0
    for m in misses:
        caught *= 1 - m
    on_time = caught * last.on_time_share
    duration = sum(s.duration for s in chain) + sum(slacks)
    return Scored(chain, slacks, duration, 1 - caught if misses else None, expected,
                  (first.dep_min - rel_start) % DAY + duration + expected, on_time,
                  (first.dep_min - rel_start) % DAY)


def legs_ready(session: Session) -> bool:
    """True once leg_services was built at all.

    Also when it is behind (collection was down): the fallback reads every raw stop of the
    period, ~90 MB per search at 100 stations, and Neon's free plan allows 5 GB a month.
    So on a new database that already holds two weeks of stops, the search history is partial
    until the first builds have caught up (one day of history per collection run).
    """
    return session.get(LegBuildState, 1) is not None


def search_connections(
    session: Session,
    from_eva: str,
    to_eva: str,
    depart_after: time,
    day_type: Literal["weekday", "weekend"],
    start: datetime,
    end: datetime,
    now: datetime,
    *,
    max_transfers: int = 1,
    limit: int = 3,
    via_eva: str | None = None,
    max_minutes: int | None = None,
) -> list[ConnectionOption]:
    """Up to ``limit`` options leaving ``from_eva`` within WINDOW_HOURS after ``depart_after``.

    Ranked by expected arrival (planned arrival + expected delay), ties by higher on_time_share.
    Only stops observed at or after their planned time count (as in tracker/db/stats.py).
    Services with fewer than MIN_RUNS observed runs are ignored. Per last-leg service and
    change stations only the best chain is kept, so one second train cannot fill the list.
    Services leaving after midnight inside the window still use the requested ``day_type``.
    Transfers wait between MIN_TRANSFER_MINUTES and MAX_TRANSFER_MINUTES (planned slack).
    ``via_eva`` keeps options that change there, or whose train stops there between a leg's
    two stations (ValueError if it equals either end). ``max_minutes`` drops options
    with a longer planned duration before ranking.
    """
    if not 0 <= max_transfers <= MAX_TRANSFERS:
        raise ValueError(f"max_transfers must be 0..{MAX_TRANSFERS}")
    if via_eva is not None and via_eva in (from_eva, to_eva):
        raise ValueError("via_eva must differ from from_eva and to_eva")
    if legs_ready(session):
        loaded = load_services(session, from_eva, to_eva, day_type, start, end, now,
                               max_transfers=max_transfers, depart_after=depart_after)
    else:  # nothing built yet (new database)
        loaded = [s for s in build_services(load_runs(session, start, end, now)) if s.day_type == day_type]
    services = [s for s in loaded if s.runs >= MIN_RUNS]
    index = index_services(services)
    rel_start = depart_after.hour * 60 + depart_after.minute
    best: dict[tuple, Scored] = {}
    cache: dict[tuple[int, int], float] = {}
    for chain in _chains(services, from_eva, to_eva, rel_start, max_transfers):
        if via_eva is not None and not _passes_via(chain, via_eva):
            continue
        sc = score(index, chain, rel_start, cache)
        if max_minutes is not None and sc.duration > max_minutes:
            continue
        # one train must not fill the list: keep the best way to reach each last-leg service
        key = (id(chain[-1]), tuple(s.to_eva for s in chain[:-1]))
        if key not in best or _better(sc, best[key]):
            best[key] = sc
    # same first train, same changes, same planned arrival: the last train is interchangeable
    merged: dict[tuple, Scored] = {}
    for sc in best.values():
        key = (id(sc.chain[0]), tuple(c.to_eva for c in sc.chain[:-1]),
               (sc.chain[0].dep_min + sc.duration) % DAY)
        old = merged.get(key)
        if old is None or (-sc.on_time, sc.expected, sc.transfers) < (-old.on_time, old.expected, old.transfers):
            merged[key] = sc
    scored = sorted(merged.values(), key=lambda sc: (sc.expected_arrival, -sc.on_time, sc.transfers))
    return [sc.option for sc in scored[:limit]]


def _passes_via(chain: list[Service], via_eva: str) -> bool:
    """Via is a change station, or some leg's trip stops there on the way."""
    return any(leg.to_eva == via_eva for leg in chain[:-1]) or any(via_eva in leg.passed for leg in chain)


def _better(new: Scored, old: Scored) -> bool:
    """Same last leg and transfer station: higher on_time, then later first departure, then fewer transfers."""
    return (new.on_time, new.depart_offset, -new.transfers) > (
        old.on_time, old.depart_offset, -old.transfers)
