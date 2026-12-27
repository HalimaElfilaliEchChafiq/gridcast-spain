"""Open-Meteo client: observed weather for training history, archived forecasts for everything else.

The archive of past forecasts is aligned by lead time: ``lead_days = k`` is the value predicted
``24 k`` hours before the valid time. It could be read ``PUBLICATION_LAG`` later, which is what the
issue-time cutoff compares against.
"""

import hashlib
import time
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import polars as pl
import structlog
from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from gridcast.zones import City

log = structlog.get_logger()

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
PREVIOUS_RUNS_URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
FORECAST_ARCHIVE_START = date(2024, 1, 20)
PUBLICATION_LAG = timedelta(hours=6)
VARIABLES = (
    "temperature_2m",
    "relative_humidity_2m",
    "shortwave_radiation",
    "wind_speed_10m",
    "cloud_cover",
)
LONG_RANGE = ("temperature_2m", "shortwave_radiation")
MAX_LEAD_DAYS = 7
PAUSE_SECONDS = 1.0
FRESH_SECONDS = 3 * 3600


def _say_why_it_waits(state: RetryCallState) -> None:
    """Log each pause: the free service allows a number of requests per hour, then refuses."""
    error = state.outcome.exception() if state.outcome else None
    limited = (
        isinstance(error, httpx.HTTPStatusError)
        and error.response.status_code == httpx.codes.TOO_MANY_REQUESTS
    )
    log.warning(
        "weather_waiting",
        reason="hourly limit of the free service reached" if limited else type(error).__name__,
        next_try_in_seconds=round(state.next_action.sleep) if state.next_action else 0,
    )


class WeatherClient:
    """Download hourly weather per city, with a cache so that nothing is fetched twice."""

    def __init__(self, cache_dir: Path, pause: float = PAUSE_SECONDS) -> None:
        self._cache_dir = cache_dir
        self._pause = pause
        self._http = httpx.Client(timeout=90)

    def close(self) -> None:
        """Release the network connections."""
        self._http.close()

    @staticmethod
    def _still_valid(path: Path, end: date) -> bool:
        """Tell whether a stored answer may be used: a span that reaches today ages quickly."""
        if end < date.today() - timedelta(days=1):
            return True
        return time.time() - path.stat().st_mtime < FRESH_SECONDS

    @retry(
        retry=retry_if_exception_type(httpx.HTTPError),
        stop=stop_after_attempt(45),
        wait=wait_exponential(multiplier=5, max=120),
        before_sleep=_say_why_it_waits,
        reraise=True,
    )
    def _get(self, url: str, params: dict[str, Any]) -> dict[str, list[Any]]:
        response = self._http.get(url, params=params)
        response.raise_for_status()
        time.sleep(self._pause)
        hourly: dict[str, list[Any]] = response.json()["hourly"]
        return hourly

    def _hourly(
        self, url: str, city: City, start: date, end: date, columns: Sequence[str]
    ) -> pl.DataFrame:
        params: dict[str, Any] = {
            "latitude": city.latitude,
            "longitude": city.longitude,
            "hourly": ",".join(columns),
            "start_date": start.isoformat(),
            "end_date": (end - timedelta(days=1)).isoformat(),
            "timezone": "GMT",
        }
        digest = hashlib.sha256(f"{url}{sorted(params.items())}".encode()).hexdigest()[:16]
        path = self._cache_dir / city.key / f"{start}_{end}_{digest}.parquet"
        if path.exists() and self._still_valid(path, end):
            return pl.read_parquet(path)
        payload = self._get(url, params)
        frame = pl.DataFrame(
            {
                "ts": [datetime.fromisoformat(t).replace(tzinfo=UTC) for t in payload["time"]],
                **{c: pl.Series(payload[c], dtype=pl.Float32, strict=False) for c in columns},
            },
            schema_overrides={"ts": pl.Datetime("us", "UTC")},
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".tmp")
        frame.write_parquet(partial)
        partial.replace(path)
        log.info("weather_downloaded", city=city.key, start=str(start), end=str(end))
        return frame

    def observed(self, city: City, start: date, end: date) -> pl.DataFrame:
        """Return reanalysis weather for ``[start, end)``; allowed in training rows only."""
        frame = self._hourly(ARCHIVE_URL, city, start, end, VARIABLES)
        return frame.with_columns(lead_days=pl.lit(0, pl.Int8), city=pl.lit(city.key))

    def archived_forecast(self, city: City, start: date, end: date) -> pl.DataFrame:
        """Return archived forecasts for ``[start, end)`` in long form, one row per lead time."""
        short = [f"{v}_previous_day{k}" for k in (1, 2) for v in VARIABLES]
        long = [f"{v}_previous_day{k}" for k in range(3, MAX_LEAD_DAYS + 1) for v in LONG_RANGE]
        wide = self._hourly(PREVIOUS_RUNS_URL, city, start, end, short).join(
            self._hourly(PREVIOUS_RUNS_URL, city, start, end, long), on="ts"
        )
        leads = []
        for lead in range(1, MAX_LEAD_DAYS + 1):
            present = {
                v: pl.col(f"{v}_previous_day{lead}")
                if f"{v}_previous_day{lead}" in wide.columns
                else pl.lit(None, pl.Float32)
                for v in VARIABLES
            }
            leads.append(wide.select("ts", **present, lead_days=pl.lit(lead, pl.Int8)))
        return pl.concat(leads).with_columns(city=pl.lit(city.key))
