"""Backtests of the models that read raw series."""

import time
from collections.abc import Callable, Sequence
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import structlog

from gridcast.backtest.dataset import load_zone_weather
from gridcast.backtest.protocol import Period, folds
from gridcast.data.store import Store
from gridcast.models.foundation import SequenceModel
from gridcast.models.sequence import Series, build_series, forecast_table, window
from gridcast.timeutil import date_range
from gridcast.zones import ZONES

log = structlog.get_logger()

MIN_CONTEXT = timedelta(days=60)


def load_series(root: Path, end: date, zones: Sequence[str] = tuple(ZONES)) -> list[Series]:
    """Return every zone on its hourly grid."""
    store = Store(root)
    return [
        build_series(
            key, store.read_series("demand", key).select("ts", "value"),
            load_zone_weather(store, key), end,
        )
        for key in zones
    ]  # fmt: skip


def run_sequence(
    name: str,
    make: Callable[[Sequence[Series], date], SequenceModel],
    series: Sequence[Series],
    period: Period,
    checkpoint_dir: Path,
    context_hours: int,
    every: int,
) -> pl.DataFrame:
    """Refit (or reload) the model on every fold and forecast each day of it."""
    parts = []
    for fold in folds(period, 1, every):
        path = checkpoint_dir / name / f"{fold.start}_{fold.end}.parquet"
        if not path.exists():
            began = time.perf_counter()
            model = make(series, fold.train_end)
            windows = [
                window(item, day, context_hours)
                for item in series
                for day in date_range(fold.start, fold.end)
                if day >= item.start.date() + MIN_CONTEXT
            ]
            result = forecast_table(windows, model.predict(windows))
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_suffix(".tmp")
            result.write_parquet(partial)
            partial.replace(path)
            seconds = round(time.perf_counter() - began, 1)
            log.info("fold_done", model=name, start=str(fold.start), seconds=seconds)
        parts.append(pl.read_parquet(path))
    return pl.concat(parts)
