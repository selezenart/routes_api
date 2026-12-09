"""HTTP client for the DB Timetables API (developers.deutschebahn.com).

Returns raw XML text so callers can both parse it and archive it unchanged.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime
from urllib.parse import quote

import httpx

from tracker.collector.parser import BERLIN

BASE_URL = "https://apis.deutschebahn.com/db-api-marketplace/apis/timetables/v1"
EMPTY_TIMETABLE = "<timetable/>"


class TimetablesError(Exception):
    """The API answered with an error status. Never includes credentials."""

    def __init__(self, status_code: int, path: str, retry_after: float | None = None):
        super().__init__(f"Timetables API returned HTTP {status_code} for {path}")
        self.status_code = status_code
        self.path = path
        self.retry_after = retry_after  # seconds from a Retry-After header, if the API sent one


class TimetablesClient:
    def __init__(
        self,
        client_id: str,
        api_key: str,
        *,
        base_url: str = BASE_URL,
        timeout: float = 15.0,
        transport: httpx.BaseTransport | None = None,
        min_interval: float = 0.0,  # seconds between two requests (free quota: 60 per minute)
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.min_interval = min_interval
        self._clock = clock
        self._sleep = sleep
        self._last_request: float | None = None
        self._http = httpx.Client(
            base_url=base_url,
            headers={
                "DB-Client-Id": client_id,
                "DB-Api-Key": api_key,
                "accept": "application/xml",
            },
            timeout=timeout,
            transport=transport,
        )

    def __enter__(self) -> TimetablesClient:
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    def configure_throttle(self, min_interval: float, sleep: Callable[[float], None] | None = None) -> None:
        """Space requests at least ``min_interval`` seconds apart (never loosens an existing limit)."""
        self.min_interval = max(self.min_interval, min_interval)
        if sleep is not None:
            self._sleep = sleep

    def close(self) -> None:
        self._http.close()

    def find_stations(self, pattern: str) -> str:
        """Stations whose name matches ``pattern``, with their EVA numbers."""
        return self._get(f"/station/{quote(pattern, safe='')}")

    def plan(self, eva: str, when: datetime) -> str:
        """Planned stops at ``eva`` during the Berlin-time hour containing ``when``."""
        local = when.astimezone(BERLIN)
        return self._get(f"/plan/{eva}/{local:%y%m%d}/{local:%H}", empty_on_404=True)

    def full_changes(self, eva: str) -> str:
        """All currently known changes at ``eva``."""
        return self._get(f"/fchg/{eva}")

    def recent_changes(self, eva: str) -> str:
        """Changes at ``eva`` learned in roughly the last two minutes."""
        return self._get(f"/rchg/{eva}")

    def _get(self, path: str, *, empty_on_404: bool = False) -> str:
        self._wait_turn()
        response = self._http.get(path)
        if response.status_code == 404 and empty_on_404:
            return EMPTY_TIMETABLE  # the API answers 404 for hours with no trains
        if response.status_code != 200:
            raise TimetablesError(response.status_code, path, _retry_after(response))
        return response.text

    def _wait_turn(self) -> None:
        """Sleep until ``min_interval`` seconds have passed since the previous request started."""
        if self.min_interval > 0 and self._last_request is not None:
            wait = self.min_interval - (self._clock() - self._last_request)
            if wait > 0:
                self._sleep(wait)
        self._last_request = self._clock()


def _retry_after(response: httpx.Response) -> float | None:
    """Seconds from a numeric ``Retry-After`` header; None if absent or not a number of seconds."""
    try:
        seconds = float(response.headers.get("Retry-After", ""))
    except ValueError:
        return None
    return seconds if seconds >= 0 else None
