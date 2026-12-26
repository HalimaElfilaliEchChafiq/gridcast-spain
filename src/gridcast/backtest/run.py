"""Rolling-origin backtests with one checkpoint per refit."""

import time
from collections.abc import Callable, Mapping
from pathlib import Path

import polars as pl
import structlog

from gridcast.backtest.protocol import Period, folds, forecast_rows, training_rows
from gridcast.models.tabular import GradientBoosting, TabularModel, random_forest, ridge

log = structlog.get_logger()

FORECAST_COLUMNS = ("zone", "ts", "day", "hour", "lead", "q0.5")
TABULAR_MODELS: Mapping[str, Callable[[], TabularModel]] = {
    "ridge": ridge,
    "random_forest": random_forest,
    "lightgbm": GradientBoosting,
}


def run_tabular(
    name: str,
    make: Callable[[], TabularModel],
    features: pl.DataFrame,
    period: Period,
    checkpoint_dir: Path,
    every: int = 7,
) -> pl.DataFrame:
    """Refit on every fold and return the median forecasts of the whole period."""
    lead = int(features["lead"][0])
    parts = []
    for fold in folds(period, lead, every):
        path = checkpoint_dir / name / f"{fold.start}_{fold.end}.parquet"
        if not path.exists():
            began = time.perf_counter()
            model = make().fit(training_rows(features, fold))
            rows = forecast_rows(features, fold)
            result = rows.with_columns(pl.Series("q0.5", model.predict(rows))).select(
                FORECAST_COLUMNS
            )
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_suffix(".tmp")
            result.write_parquet(partial)
            partial.replace(path)
            log.info(
                "fold_done",
                model=name,
                start=str(fold.start),
                seconds=round(time.perf_counter() - began, 1),
            )
        parts.append(pl.read_parquet(path))
    return pl.concat(parts)
