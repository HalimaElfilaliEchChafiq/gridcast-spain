"""A small synthetic grid: two systems, half a year, published once per test session."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from gridcast import service
from gridcast.data.store import Store
from gridcast.data.weather import VARIABLES
from gridcast.settings import Settings
from gridcast.zones import CITIES, ZONES

FIRST = datetime(2025, 6, 1, tzinfo=UTC)
TODAY = date(2025, 11, 20)
LAST_FORECAST = TODAY + timedelta(days=1)
SIZES = {"national": 25_000.0, "tenerife": 400.0}


def _clock(last: datetime) -> pl.Series:
    return pl.datetime_range(FIRST, last, "1h", time_unit="us", eager=True)


def synthetic_demand(size: float) -> pl.DataFrame:
    """Return demand with a daily and weekly cycle that ends on the morning of TODAY."""
    ts = _clock(datetime(TODAY.year, TODAY.month, TODAY.day, 7, tzinfo=UTC))
    hour, weekday = ts.dt.hour().to_numpy(), ts.dt.weekday().to_numpy()
    cycle = 1 + 0.2 * np.sin((hour - 8) / 24 * 2 * np.pi) - 0.12 * (weekday > 5)
    noise = np.random.default_rng(7).normal(0, 0.01, len(ts))
    return pl.DataFrame({"ts": ts, "value": size * (cycle + noise)})


def synthetic_weather() -> pl.DataFrame:
    """Return archived forecasts for every city and lead time."""
    ts = _clock(datetime(2025, 11, 22, 23, tzinfo=UTC))
    rng = np.random.default_rng(3)
    base = 18 + 6 * np.sin(ts.dt.hour().to_numpy() / 24 * 2 * np.pi)
    parts = []
    for city in CITIES:
        for lead in range(1, 8):
            columns = {v: (base + rng.normal(0, 1, len(ts))).astype("float32") for v in VARIABLES}
            parts.append(
                pl.DataFrame({"ts": ts, **columns}).with_columns(
                    lead_days=pl.lit(lead, pl.Int8), city=pl.lit(city)
                )
            )
    return pl.concat(parts)


@pytest.fixture(scope="session")
def published(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Settings]:
    """Return settings that point at a complete, published data folder."""
    root: Path = tmp_path_factory.mktemp("data")
    settings = Settings(data_dir=root, dashboard_dir=root / "none", _env_file=None)
    store = Store(root)
    for key, size in SIZES.items():
        assert key in ZONES
        demand = synthetic_demand(size)
        store.write_series("demand", key, demand)
        store.write_series("operator_forecast", key, demand.with_columns(pl.col("value") * 1.01))
    store.write_table("weather_forecast", synthetic_weather())
    scope = service.Scope(date(2025, 8, 20), 50, 21, ("ridge", "lightgbm"))
    service.forecast_and_publish(settings, scope, LAST_FORECAST)
    yield settings
