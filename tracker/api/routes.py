"""Stats routes. Stats functions are imported by name so tests can replace them."""

from __future__ import annotations

import hmac
import re
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi.responses import JSONResponse
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tracker.api.deps import BERLIN, PeriodRange, get_clock, get_period, get_session
from tracker.api.schemas import (
    CollectionStatus,
    ConnectionSearch,
    DelaySummary,
    LineDetail,
    LineList,
    Period,
    StationDetail,
    StationList,
    StationStats,
)
from tracker.collector.client import TimetablesClient
from tracker.collector.job import STALE_MINUTES, run_once
from tracker.config import load_settings
from tracker.db.models import StopEvent
from tracker.db.stats import MIN_STOPS_FOR_RANKING, hour_stats, line_stats, station_stats
from tracker.routing.search import WINDOW_HOURS, search_connections
from tracker.stations import STATIONS

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_session)]
OLD_DAYS_NOTE = "Days older than 14 days are counted in whole months."
PeriodDep = Annotated[PeriodRange, Depends(get_period)]
CONNECTION_DAYS = 14
_HHMM = re.compile(r"([01][0-9]|2[0-3]):([0-5][0-9])")


def get_connection_period(
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
    from_: Annotated[date | None, Query(alias="from", description="First day (Europe/Berlin), inclusive")] = None,
    to: Annotated[date | None, Query(description="Last day (Europe/Berlin), inclusive")] = None,
) -> PeriodRange:
    """Like ``get_period`` (same validation), but the default is the last 14 days."""
    last = to or clock().astimezone(BERLIN).date()
    first = from_ or last - timedelta(days=CONNECTION_DAYS - 1)
    return get_period(clock, first, last)


ConnectionPeriodDep = Annotated[PeriodRange, Depends(get_connection_period)]


def _period(p: PeriodRange) -> Period:
    return Period(start=p.first, end=p.last)


@router.get("/health", summary="Liveness check", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/stations", summary="All stations, worst delay first", description=OLD_DAYS_NOTE, tags=["stats"])
def stations(session: SessionDep, p: PeriodDep) -> StationList:
    rows = station_stats(session, p.start, p.end, p.now)
    return StationList(period=_period(p), stations=rows)


@router.get("/stations/{eva}", summary="One station: by hour and worst lines", description=OLD_DAYS_NOTE, tags=["stats"])
def station_detail(eva: str, session: SessionDep, p: PeriodDep) -> StationDetail:
    if eva not in STATIONS:
        raise HTTPException(404, f"Unknown station {eva}")
    rows = station_stats(session, p.start, p.end, p.now, eva=eva)
    station = rows[0] if rows else StationStats(
        eva=eva, name=STATIONS[eva], stops=0, cancelled=0, on_time_share=None, avg_delay_minutes=None
    )
    return StationDetail(
        period=_period(p),
        station=station,
        by_hour=hour_stats(session, p.start, p.end, p.now, eva=eva),
        worst_lines=line_stats(
            session, p.start, p.end, p.now, eva=eva, limit=5, min_stops=MIN_STOPS_FOR_RANKING
        ),
    )


@router.get("/lines", summary="All lines, worst delay first", description=OLD_DAYS_NOTE, tags=["stats"])
def lines(session: SessionDep, p: PeriodDep) -> LineList:
    return LineList(
        period=_period(p),
        lines=line_stats(session, p.start, p.end, p.now, min_stops=MIN_STOPS_FOR_RANKING),
    )


@router.get("/lines/{line}", summary="One line: by station and hour", description=OLD_DAYS_NOTE, tags=["stats"])
def line_detail(line: str, session: SessionDep, p: PeriodDep) -> LineDetail:
    rows = line_stats(session, p.start, p.end, p.now, line=line)
    if not rows or rows[0].stops == 0:
        raise HTTPException(404, f"No stops for line {line!r} in this period")
    return LineDetail(
        period=_period(p),
        line=line,
        summary=DelaySummary(**rows[0].model_dump(exclude={"line"})),
        by_station=station_stats(session, p.start, p.end, p.now, line=line),
        by_hour=hour_stats(session, p.start, p.end, p.now, line=line),
    )


@router.get(
    "/connections",
    summary="Most reliable connections between two stations",
    tags=["connections"],
)
def connections(
    session: SessionDep,
    p: ConnectionPeriodDep,
    from_eva: Annotated[str, Query(description="Start station EVA number")],
    to_eva: Annotated[str, Query(description="Destination station EVA number")],
    depart_after: Annotated[str, Query(description="Earliest departure, HH:MM Europe/Berlin")],
    day: Annotated[Literal["weekday", "weekend"] | None, Query(description="Day type; default: today")] = None,
    via_eva: Annotated[str | None, Query(description="Required stop: transfer there or pass it directly")] = None,
    max_minutes: Annotated[int | None, Query(ge=1, le=1440, description="Longest planned travel time")] = None,
    max_transfers: Annotated[int, Query(ge=0, le=2, description="Most changes an option may have")] = 1,
) -> ConnectionSearch:
    for eva in (from_eva, to_eva, via_eva):
        if eva is not None and eva not in STATIONS:
            raise HTTPException(404, f"Unknown station {eva}")
    if from_eva == to_eva:
        raise HTTPException(422, "'from_eva' and 'to_eva' must differ")
    if via_eva is not None and via_eva in (from_eva, to_eva):
        raise HTTPException(422, "'via_eva' must differ from 'from_eva' and 'to_eva'")
    m = _HHMM.fullmatch(depart_after)
    if not m:
        raise HTTPException(422, "'depart_after' must be HH:MM (00:00-23:59)")
    depart = time(int(m[1]), int(m[2]))
    day_type = day or ("weekend" if p.now.astimezone(BERLIN).weekday() >= 5 else "weekday")
    options = search_connections(
        session, from_eva, to_eva, depart, day_type, p.start, p.end, p.now,
        via_eva=via_eva, max_minutes=max_minutes, max_transfers=max_transfers,
    )
    message = None
    if not options:
        end_hour = (depart.hour + WINDOW_HOURS) % 24
        message = (
            f"No connection between {STATIONS[from_eva]} and {STATIONS[to_eva]} departing "
            f"{depart_after}-{end_hour:02d}:{depart.minute:02d}"
            f"{f' via {STATIONS[via_eva]}' if via_eva else ''}"
            f"{f' within {max_minutes} min' if max_minutes else ''}"
            f"{f' with up to {max_transfers} changes' if max_transfers != 1 else ''} on "
            f"{'weekdays' if day_type == 'weekday' else 'weekends'} in the observed data."
        )
    return ConnectionSearch(
        period=_period(p),
        from_eva=from_eva,
        from_name=STATIONS[from_eva],
        to_eva=to_eva,
        to_name=STATIONS[to_eva],
        depart_after=depart_after,
        day_type=day_type,
        via_eva=via_eva,
        max_minutes=max_minutes,
        max_transfers=max_transfers,
        options=options,
        message=message,
    )


@router.get("/status", summary="When data was last collected", tags=["status"])
def status(session: SessionDep, clock: Annotated[Callable[[], datetime], Depends(get_clock)]) -> CollectionStatus:
    last = session.scalar(select(func.max(StopEvent.updated_at)))
    if last is None:
        return CollectionStatus(last_collected_at=None, minutes_since=None, stale=True, stations=len(STATIONS))
    if last.tzinfo is None:  # SQLite drops the offset; the collector stores Berlin time
        last = last.replace(tzinfo=BERLIN)
    minutes = max(0, int((clock() - last).total_seconds() // 60))
    return CollectionStatus(
        last_collected_at=last.astimezone(UTC),
        minutes_since=minutes,
        stale=minutes > STALE_MINUTES,
        stations=len(STATIONS),
    )


@router.api_route("/internal/collect", methods=["GET", "POST"], include_in_schema=False)
def collect(request: Request, authorization: Annotated[str | None, Header()] = None) -> JSONResponse:
    """Vercel Schedules target: one collection run, guarded by ``Authorization: Bearer $CRON_SECRET``."""
    settings = load_settings(require_api=False)
    if not settings.cron_secret:
        raise HTTPException(503, "Collection is not configured")
    expected = f"Bearer {settings.cron_secret}".encode()
    if not hmac.compare_digest((authorization or "").encode(), expected):
        raise HTTPException(401, "Unauthorized")
    if not (settings.client_id and settings.api_key):
        raise HTTPException(503, "Collection is not configured")
    client = TimetablesClient(settings.client_id, settings.api_key)
    try:
        report = run_once(client, request.app.state.session_factory, stations=STATIONS, archive_dir=None)
    finally:
        client.close()
    body = {
        "skipped": report.skipped,
        "stations": [
            {"eva": r.eva, "stops_saved": r.stops_saved, "error": r.error[:200] if r.error else None}
            for r in report.results
        ],
    }
    all_failed = bool(report.results) and all(r.error for r in report.results)
    # 500 when nothing worked, so Vercel's schedule history shows the failure
    return JSONResponse(body, status_code=500 if all_failed and not report.skipped else 200)
