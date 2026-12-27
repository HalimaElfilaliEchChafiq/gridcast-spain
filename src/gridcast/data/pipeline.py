"""Incremental download, validation and storage of every source."""

from datetime import date, timedelta
from itertools import pairwise
from typing import Any

import polars as pl
import structlog

from gridcast.data.contracts import completeness, demand_contract, drop_impossible_values
from gridcast.data.curves import CurveClient, Kind
from gridcast.data.store import Store
from gridcast.data.weather import FORECAST_ARCHIVE_START, WeatherClient
from gridcast.settings import Settings
from gridcast.timeutil import date_range
from gridcast.zones import CITIES, ZONES

log = structlog.get_logger()

OBSERVED_OVERLAP = timedelta(days=30)


def update_curves(
    settings: Settings, kind: Kind, zones: list[str], start: date, end: date
) -> list[dict[str, Any]]:
    """Download ``[start, end)`` for several zones, validate it and store it."""
    store = Store(settings.data_dir)
    client = CurveClient(
        settings.data_dir / "cache" / "curves",
        settings.curve_base_url,
        settings.download_workers,
    )
    reports = []
    try:
        for key in zones:
            zone = ZONES[key]
            raw = client.hourly(zone, kind, date_range(start, end))
            frame = drop_impossible_values(raw, key)
            if frame.height < raw.height:
                log.warning(
                    "impossible_hours", zone=key, kind=kind, hours=raw.height - frame.height
                )
            demand_contract(key).validate(frame)
            store.write_series(kind, key, frame)
            report = completeness(frame, zone, start, end)
            store.write_report(f"{kind}_{key}", report)
            log.info(
                "zone_ready",
                zone=key,
                kind=kind,
                days=report["days"],
                complete=report["complete_days"],
            )
            reports.append(report)
    finally:
        client.close()
    return reports


def _year_spans(start: date, end: date) -> list[tuple[date, date]]:
    cuts = [start, *(date(y, 1, 1) for y in range(start.year + 1, end.year + 1)), end]
    return [(a, b) for a, b in pairwise(cuts) if a < b]


def update_weather(settings: Settings, start: date, end: date) -> None:
    """Download observed weather and archived forecasts of ``[start, end)`` for every city.

    Observed weather is needed only before the forecast archive begins.
    """
    store = Store(settings.data_dir)
    client = WeatherClient(settings.data_dir / "cache" / "weather")
    observed_end = min(end, FORECAST_ARCHIVE_START + OBSERVED_OVERLAP)
    try:
        observed, forecast = [], []
        for city in CITIES.values():
            observed += [client.observed(city, a, b) for a, b in _year_spans(start, observed_end)]
            forecast += [
                client.archived_forecast(city, a, b)
                for a, b in _year_spans(max(start, FORECAST_ARCHIVE_START), end)
            ]
            log.info("city_ready", city=city.key)
    finally:
        client.close()
    keys = ["city", "ts", "lead_days"]
    if observed:
        store.merge_table("weather_observed", pl.concat(observed), keys)
    store.merge_table("weather_forecast", pl.concat(forecast), keys)
