"""The complete backtest: every model, then the combination that is published.

Results are cached per model and week, so an interrupted run continues where it stopped.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import polars as pl
import structlog

from gridcast.backtest.protocol import Period
from gridcast.backtest.run import run_tabular
from gridcast.features.build import TARGET
from gridcast.models.baselines import BASELINES, seasonal_naive
from gridcast.models.correction import correct_recent_error
from gridcast.models.ensemble import rolling_ensemble
from gridcast.models.hybrid import (
    TUNED_PARAMETERS,
    TUNED_ROUNDS,
    LinearStart,
    with_pretrained,
)
from gridcast.models.intervals import add_intervals
from gridcast.models.linear import SplineRidge
from gridcast.models.tabular import (
    CatBoost,
    GradientBoosting,
    PerZone,
    TabularModel,
    random_forest,
)  # fmt: skip

log = structlog.get_logger()

FINAL_MODEL = "ensemble"


@dataclass(frozen=True, slots=True)
class TabularPlan:
    """How to build a tabular model and how many days one fit serves."""

    make: Callable[[], TabularModel]
    refit_days: int = 14


POOLED_ROUNDS = 2500
# Which pretrained forecast each hybrid reads. Two different ones keep the hybrids diverse, which
# makes their average better than when both read the tuned one.
PRETRAINED_SOURCE = {"hybrid": "chronos2", "hybrid_zone": "chronos2_tuned"}
TABULAR: Mapping[str, TabularPlan] = {
    "ridge": TabularPlan(SplineRidge),
    "random_forest": TabularPlan(random_forest, 28),
    "lightgbm": TabularPlan(GradientBoosting),
    "lightgbm_zone": TabularPlan(lambda: PerZone(GradientBoosting)),
    "catboost": TabularPlan(CatBoost, 28),
    "linear_trees": TabularPlan(lambda: PerZone(LinearStart)),
    "hybrid": TabularPlan(lambda: LinearStart(rounds=POOLED_ROUNDS)),
    "hybrid_zone": TabularPlan(
        lambda: PerZone(lambda: LinearStart(TUNED_PARAMETERS, TUNED_ROUNDS))
    ),
}


def backtest_dir(root: Path) -> Path:
    """Return the folder with one checkpoint per model and fold."""
    return root / "backtest"


def run_tabular_models(
    root: Path, features: pl.DataFrame, period: Period, names: Sequence[str] = tuple(TABULAR)
) -> None:
    """Backtest the chosen tabular models and store their forecasts."""
    for name in names:
        plan = TABULAR[name]
        rows = features
        if name in PRETRAINED_SOURCE:
            rows = with_pretrained(features, read_forecasts(root, PRETRAINED_SOURCE[name]))
        folder = backtest_dir(root) / "folds"
        table = run_tabular(name, plan.make, rows, period, folder, plan.refit_days)
        store_forecasts(root, name, table)


def store_forecasts(root: Path, name: str, table: pl.DataFrame) -> None:
    """Write the forecasts of one model over the whole period."""
    path = backtest_dir(root) / f"{name}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".tmp")
    table.write_parquet(partial)
    partial.replace(path)
    log.info("model_ready", model=name, rows=table.height)


def read_forecasts(root: Path, name: str) -> pl.DataFrame:
    """Return the stored forecasts of one model."""
    return pl.read_parquet(backtest_dir(root) / f"{name}.parquet")


def newest_forecast(root: Path, name: str) -> object:
    """Return the last day a model has forecast, or ``None`` when it has never run."""
    path = backtest_dir(root) / f"{name}.parquet"
    return pl.read_parquet(path, columns=["day"])["day"].max() if path.exists() else None


def stored_forecasts(root: Path) -> dict[str, pl.DataFrame]:
    """Return the forecasts of every model that has been backtested."""
    return {p.stem: pl.read_parquet(p) for p in sorted(backtest_dir(root).glob("*.parquet"))}


def baselines(features: pl.DataFrame, period: Period) -> dict[str, pl.DataFrame]:
    """Return the simple guesses over the period."""
    rows = features.filter(pl.col("day").is_between(period.start, period.end, closed="left"))
    return {name: seasonal_naive(rows, name) for name in BASELINES}


def combine(
    members: Mapping[str, pl.DataFrame], features: pl.DataFrame, lead: int = 1
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Return the published forecast with its intervals, and the weights behind it.

    Weights, correction and intervals each learn from days that were complete at the issue time.
    """
    actuals = features.select("zone", "ts", TARGET)
    combined, weights = rolling_ensemble(members, actuals, lead)
    corrected = correct_recent_error(combined, actuals, lead)
    return add_intervals(corrected, actuals, lead), weights
