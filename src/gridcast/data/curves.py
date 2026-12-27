"""Client for the grid operator's public demand curves (no key needed).

One request returns one electricity system for one local day at five-minute resolution, padded
with a few hours of the neighbouring days. Only the requested local day is kept, so windows are
half-open and no hour can be lost or duplicated at a boundary.
"""

import gzip
import json
import re
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import httpx
import polars as pl
import structlog
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from gridcast.timeutil import HOUR, day_start_utc, expected_hours, parse_curve_timestamp
from gridcast.zones import Zone

log = structlog.get_logger()

Kind = Literal["demand", "operator_forecast"]
_RESOURCE: dict[Kind, tuple[str, str]] = {
    "demand": ("demandaGeneracion", "dem"),
    "operator_forecast": ("prevProg", "pre"),
}
_JSONP = re.compile(r"\((\{.*\})\)", re.DOTALL)
SAMPLES_PER_HOUR = 12
SAMPLE_MINUTES = 5
MIN_SAMPLES_PER_HOUR = 9
REVISION_DAYS = 10
FINAL_DAYS = 60

HOURLY_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    "ts": pl.Datetime("us", "UTC"),
    "value": pl.Float64,
    "samples": pl.Int32,
}


class CurveServiceError(RuntimeError):
    """The service answered with something that is not a demand curve."""


def parse_payload(text: str, field: str) -> list[tuple[str, float | None]]:
    """Extract ``(timestamp, value)`` pairs from a JSONP response."""
    match = _JSONP.search(text)
    if match is None:
        raise CurveServiceError(f"Unexpected response: {text[:120]!r}")
    try:
        payload: dict[str, list[dict[str, Any]]] = json.loads(match[1])
        rows = next(iter(payload.values()), [])
        return [(row["ts"], row.get(field)) for row in rows]
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise CurveServiceError(f"Unreadable answer: {text[:120]!r}") from error


def to_hourly(rows: Iterable[tuple[str, float | None]], day: date, zone: Zone) -> pl.DataFrame:
    """Average five-minute samples into the hours of one local day.

    An hour with fewer than ``MIN_SAMPLES_PER_HOUR`` samples is left out: a gap stays a gap and is
    never filled with zero. Points between two five-minute marks are telemetry glitches that the
    service adds around clock changes, so they are ignored.
    """
    start, end = day_start_utc(day, zone.tz), day_start_utc(day + timedelta(days=1), zone.tz)
    samples: dict[datetime, float] = {}
    for text, value in rows:
        moment = parse_curve_timestamp(text, zone.tz)
        on_grid = moment.minute % SAMPLE_MINUTES == 0
        if value is not None and on_grid and start <= moment < end:
            samples[moment] = float(value)
    hours: dict[datetime, list[float]] = {}
    for moment, value in samples.items():
        hours.setdefault(start + HOUR * ((moment - start) // HOUR), []).append(value)
    kept = [
        (hour, sum(values) / len(values), len(values))
        for hour, values in sorted(hours.items())
        if len(values) >= MIN_SAMPLES_PER_HOUR
    ]
    return pl.DataFrame(kept, schema=HOURLY_SCHEMA, orient="row")


class CurveClient:
    """Download demand curves politely, with retries and an on-disk cache."""

    def __init__(
        self,
        cache_dir: Path,
        base_url: str,
        workers: int = 4,
        today: Callable[[], date] = date.today,
    ) -> None:
        self._cache_dir = cache_dir
        self._workers = workers
        self._today = today
        self._http = httpx.Client(base_url=base_url, timeout=30)

    def close(self) -> None:
        """Release the network connections."""
        self._http.close()

    def _cache_path(self, zone: Zone, kind: Kind, day: date) -> Path:
        return self._cache_dir / kind / zone.key / str(day.year) / f"{day}.json.gz"

    @retry(
        retry=retry_if_exception_type((httpx.HTTPError, CurveServiceError)),
        stop=stop_after_attempt(12),
        wait=wait_exponential(multiplier=2, max=60),
        reraise=True,
    )
    def _request(self, zone: Zone, kind: Kind, day: date) -> list[tuple[str, float | None]]:
        resource, field = _RESOURCE[kind]
        response = self._http.get(
            f"/WSvisionaMoviles{zone.service}Rest/resources/{resource}{zone.service}",
            params={"curva": zone.curve, "fecha": day.isoformat()},
        )
        response.raise_for_status()
        return parse_payload(response.text, field)

    def _is_final(self, rows: list[tuple[str, float | None]], day: date, zone: Zone) -> bool:
        """Tell whether an answer may be kept.

        The source corrects recent days, and it may still fill a gap for some weeks.
        """
        age = (self._today() - day).days
        if not rows or age <= REVISION_DAYS:
            return False
        complete = to_hourly(rows, day, zone).height == expected_hours(day, zone.tz)
        return complete or age > FINAL_DAYS

    def rows(self, zone: Zone, kind: Kind, day: date) -> list[tuple[str, float | None]]:
        """Return the samples of one day, from the cache when it is already there."""
        path = self._cache_path(zone, kind, day)
        if path.exists():
            return [(ts, value) for ts, value in json.loads(gzip.decompress(path.read_bytes()))]
        rows = self._request(zone, kind, day)
        if self._is_final(rows, day, zone):
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_suffix(".part")
            partial.write_bytes(gzip.compress(json.dumps(rows).encode()))
            partial.replace(path)
        return rows

    def hourly(self, zone: Zone, kind: Kind, days: list[date]) -> pl.DataFrame:
        """Return the hourly series of several local days; failed days are logged and left out."""

        def one(day: date) -> pl.DataFrame:
            try:
                return to_hourly(self.rows(zone, kind, day), day, zone)
            except (httpx.HTTPError, CurveServiceError) as error:
                log.warning("day_failed", zone=zone.key, kind=kind, day=str(day), error=str(error))
                return pl.DataFrame(schema=HOURLY_SCHEMA)

        with ThreadPoolExecutor(self._workers) as pool:
            return pl.concat([pl.DataFrame(schema=HOURLY_SCHEMA), *pool.map(one, days)]).sort("ts")
