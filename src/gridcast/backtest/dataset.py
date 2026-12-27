"""Builds and caches the feature table shared by every tabular model."""

from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import polars as pl

from gridcast.data.store import Store
from gridcast.features.build import build_features, zone_weather
from gridcast.timeutil import date_range
from gridcast.zones import ZONES

FIRST_TRAINING_DAY = date(2018, 7, 1)
BUILD_WORKERS = 4
WEATHER_TABLES = ("weather_observed", "weather_forecast")


def load_zone_weather(store: Store, zone_key: str) -> pl.DataFrame:
    """Return population-weighted weather of a zone for every lead time."""
    zone = ZONES[zone_key]
    tables = [
        store.read_table(name).filter(pl.col("city").is_in(list(zone.cities)))
        for name in WEATHER_TABLES
        if store.has_table(name)
    ]
    return zone_weather(pl.concat(tables, how="diagonal"), zone)


def _build_one(root: Path, zone_key: str, start: date, end: date, lead: int) -> pl.DataFrame:
    store = Store(root)
    demand = store.read_series("demand", zone_key).select("ts", "value")
    return build_features(
        zone_key, demand, load_zone_weather(store, zone_key), date_range(start, end), lead
    )


def build_dataset(
    root: Path, start: date, end: date, lead: int = 1, zones: Sequence[str] = tuple(ZONES)
) -> pl.DataFrame:
    """Build the feature rows of several zones in parallel processes."""
    n = len(zones)
    with ProcessPoolExecutor(min(BUILD_WORKERS, n)) as pool:
        parts = pool.map(_build_one, [root] * n, zones, [start] * n, [end] * n, [lead] * n)
        return pl.concat(parts).sort("zone", "ts")


def load_dataset(root: Path, end: date, lead: int = 1, *, refresh: bool = False) -> pl.DataFrame:
    """Return the full feature table, building it when it is not cached yet."""
    path = root / "features" / f"lead={lead}_until={end}.parquet"
    if refresh or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        build_dataset(root, FIRST_TRAINING_DAY, end, lead).write_parquet(path)
    return pl.read_parquet(path)


def newest_complete_day(root: Path) -> date:
    """Return the last local day for which the national demand is complete."""
    frame = Store(root).read_series("demand", "national")
    newest = frame["ts"].dt.convert_time_zone(ZONES["national"].timezone).dt.date().max()
    if not isinstance(newest, date):
        raise RuntimeError("The demand store is empty")
    return newest - timedelta(days=1)
