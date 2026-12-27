"""What the backtest would claim if it could look up tomorrow's measured weather.

Nothing here feeds a published forecast. The comparison shows the size of a common mistake.
"""

from datetime import date, timedelta
from pathlib import Path

import polars as pl

from gridcast.backtest.dataset import build_dataset
from gridcast.backtest.pipeline import TABULAR, backtest_dir
from gridcast.backtest.protocol import Period
from gridcast.backtest.run import run_tabular
from gridcast.data.contracts import drop_frozen_values
from gridcast.data.store import Store
from gridcast.data.weather import WeatherClient
from gridcast.features.build import TARGET
from gridcast.zones import CITIES

MODEL = "linear_trees"
MEASURED = "weather_measured"
MEASURED_DELAY = timedelta(days=7)
LEAD_IN = timedelta(days=12)


def download_measured_weather(root: Path, period: Period) -> None:
    """Store the measured weather of the period in a table of its own."""
    client = WeatherClient(root / "cache" / "weather")
    try:
        parts = [
            client.observed(city, period.start - LEAD_IN, period.end) for city in CITIES.values()
        ]
    finally:
        client.close()
    Store(root).write_table(MEASURED, pl.concat(parts))


def _errors(forecast: pl.DataFrame, actuals: pl.DataFrame, name: str) -> pl.DataFrame:
    error = (pl.col("q0.5") / pl.col(TARGET) - 1).abs().mean() * 100
    return forecast.join(actuals, on=["zone", "ts"]).group_by("zone").agg(error.alias(name))


def perfect_weather(root: Path, first_day: date, period: Period) -> pl.DataFrame:
    """Return the MAPE of one model per system, with forecast and with measured weather."""
    zones = Store(root).zones("demand")
    honest = build_dataset(root, first_day, period.end, zones=zones)
    measured = build_dataset(root, period.start, period.end, zones=zones, weather=(MEASURED,))
    before = honest.filter(pl.col("day") < period.start)
    actuals = drop_frozen_values(
        honest.select("zone", "ts", "day", TARGET).drop_nulls(TARGET), TARGET
    ).select("zone", "ts", TARGET)
    plan, folder = TABULAR[MODEL], backtest_dir(root) / "folds"
    cases = {
        "forecast_weather": (MODEL, honest),
        "measured_weather": (f"{MODEL}_measured_weather", pl.concat([before, measured])),
    }
    errors = [
        _errors(
            run_tabular(name, plan.make, rows, period, folder, plan.refit_days), actuals, column
        )
        for column, (name, rows) in cases.items()
    ]
    table = errors[0].join(errors[1], on="zone")
    order = {zone: place for place, zone in enumerate(zones)}
    return table.sort(pl.col("zone").replace_strict(order))
