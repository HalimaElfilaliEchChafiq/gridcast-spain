"""Rolling-origin backtests of the models that read one row per hour."""

from collections.abc import Callable
from functools import partial
from pathlib import Path

import polars as pl

from gridcast.backtest.checkpoint import fingerprint, fold_forecast
from gridcast.backtest.protocol import Fold, Period, folds, forecast_rows, training_rows
from gridcast.features.build import TARGET
from gridcast.models.tabular import TabularModel

FORECAST_COLUMNS = ("zone", "ts", "day", "hour", "lead", "q0.5")


def _forecast(make: Callable[[], TabularModel], features: pl.DataFrame, fold: Fold) -> pl.DataFrame:
    model = make().fit(training_rows(features, fold))
    rows = forecast_rows(features, fold)
    return rows.with_columns(pl.Series("q0.5", model.predict(rows))).select(FORECAST_COLUMNS)


def _digest(table: pl.DataFrame) -> bytes:
    return table.hash_rows(seed=7).to_numpy().tobytes()


def run_tabular(
    name: str,
    make: Callable[[], TabularModel],
    features: pl.DataFrame,
    period: Period,
    checkpoint_dir: Path,
    every: int = 7,
    inputs: pl.DataFrame | None = None,
) -> pl.DataFrame:
    """Refit on every fold and return the median forecasts of the whole period.

    ``inputs`` are the forecasts of another model that ``features`` were built from.
    """
    lead = int(features["lead"][0])
    ordered = features.select("zone", "day", "ts", TARGET).sort("zone", "ts")
    parts = []
    for fold in folds(period, lead, every):
        before = pl.col("day") < fold.end
        data = [_digest(ordered.filter(before))]
        if inputs is not None:
            data.append(_digest(inputs.filter(before).select("zone", "ts", "q0.5")))
        key = fingerprint(make(), features.columns, *data)
        parts.append(
            fold_forecast(checkpoint_dir, name, fold, key, partial(_forecast, make, features, fold))
        )
    return pl.concat(parts)
