"""Backtests of the models that read raw series."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import partial
from pathlib import Path

import polars as pl

from gridcast.backtest.checkpoint import fingerprint, fold_forecast
from gridcast.backtest.dataset import load_zone_weather
from gridcast.backtest.protocol import Fold, Period, folds
from gridcast.data.store import Store
from gridcast.models.sequence import SequenceModel, Series, build_series, forecast_table, window
from gridcast.timeutil import date_range
from gridcast.zones import ZONES

MIN_CONTEXT = timedelta(days=60)
Maker = Callable[[Sequence[Series], date], SequenceModel]


@dataclass(frozen=True, slots=True)
class SequencePlan:
    """How to build a sequence model, what it sees and how many days one build serves.

    A model whose forecasts become a feature needs forecasts of older days too: the whole history
    when it never learns, or everything since ``first_build``, each build learning from the days
    before it. That day is fixed, so finished builds stay valid while the backtest moves on.
    ``settings`` describes the model in words; a change makes every fold run again.
    """

    make: Maker
    context_hours: int
    refit_days: int
    whole_history: bool = False
    first_build: date | None = None
    settings: str = ""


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


def _seen(series: Sequence[Series], fold: Fold) -> bytes:
    """Return the demand and the covariates that a fold can depend on, zone by zone."""
    parts = []
    for item in series:
        end = datetime(fold.end.year, fold.end.month, fold.end.day, tzinfo=UTC)
        stop = max(0, item.position(end))
        known = (item.demand, item.observed, item.covariates)
        parts += [item.zone.encode(), *(values[:stop].tobytes() for values in known)]
    return b"".join(parts)


def run_sequence(
    name: str,
    plan: SequencePlan,
    series: Sequence[Series],
    period: Period,
    checkpoint_dir: Path,
) -> pl.DataFrame:
    """Refit (or reload) the model on every fold and forecast each day of it."""

    def compute(fold: Fold) -> pl.DataFrame:
        model = plan.make(series, fold.train_end)
        windows = [
            window(item, day, plan.context_hours)
            for item in series
            for day in date_range(fold.start, fold.end)
            if day >= item.start.date() + MIN_CONTEXT
        ]
        return forecast_table(windows, model.predict(windows))

    parts = []
    for fold in folds(period, 1, plan.refit_days):
        key = fingerprint(plan.settings, plan.context_hours, _seen(series, fold))
        parts.append(fold_forecast(checkpoint_dir, name, fold, key, partial(compute, fold)))
    return pl.concat(parts)
