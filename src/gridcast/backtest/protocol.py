"""The rules every model follows: periods, weekly refits and what may be learned from."""

from dataclasses import dataclass
from datetime import date, timedelta

import polars as pl

from gridcast.features.build import TARGET

REFIT_DAYS = 7


@dataclass(frozen=True, slots=True)
class Period:
    """A half-open range of target days ``[start, end)``."""

    start: date
    end: date

    def __post_init__(self) -> None:
        if self.start >= self.end:
            raise ValueError("A period needs at least one day")


TEST = Period(date(2025, 12, 26), date(2026, 12, 26))
VALIDATION = Period(date(2024, 12, 26), date(2025, 12, 26))


@dataclass(frozen=True, slots=True)
class Fold:
    """One refit: learn from days before ``train_end``, forecast ``[start, end)``."""

    start: date
    end: date
    train_end: date


def folds(period: Period, lead: int = 1, every: int = REFIT_DAYS) -> list[Fold]:
    """Split a period into weekly refits.

    The first forecast of a fold is issued ``lead`` days before ``start``. On that morning the
    newest complete day is the one before, so training stops there.
    """
    out = []
    start = period.start
    while start < period.end:
        end = min(start + timedelta(days=every), period.end)
        out.append(Fold(start, end, start - timedelta(days=lead)))
        start = end
    return out


def training_rows(features: pl.DataFrame, fold: Fold) -> pl.DataFrame:
    """Return the rows a model may learn from: known, normal hours before the first issue."""
    return training_window(features, fold.train_end)


def training_window(features: pl.DataFrame, end: date) -> pl.DataFrame:
    """Return the rows with a known, normal target before ``end``."""
    return features.filter(pl.col("day") < end).drop_nulls(TARGET)


def forecast_rows(features: pl.DataFrame, fold: Fold) -> pl.DataFrame:
    """Return the rows to forecast, without the target."""
    return features.filter(pl.col("day").is_between(fold.start, fold.end, closed="left")).drop(
        TARGET
    )
