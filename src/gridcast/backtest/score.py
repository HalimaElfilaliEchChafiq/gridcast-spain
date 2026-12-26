"""Turns stored forecasts into comparable scores."""

from datetime import date, timedelta

import numpy as np
import polars as pl

from gridcast.backtest import metrics
from gridcast.backtest.protocol import Period

SCALE_DAYS = 365
ACTUAL = "target"


def seasonal_scale(actuals: pl.DataFrame, before: date) -> pl.DataFrame:
    """Return the MASE denominator: the weekly seasonal-naive error of the year before ``before``.

    It is computed once, before the scored period starts, so all models share the same scale.
    """
    shifted = actuals.select("zone", ts=pl.col("ts") + timedelta(days=7), past=pl.col(ACTUAL))
    window = pl.col("day").is_between(before - timedelta(days=SCALE_DAYS), before, closed="left")
    return (
        actuals.filter(window)
        .join(shifted, on=["zone", "ts"])
        .group_by("zone")
        .agg(scale=(pl.col(ACTUAL) - pl.col("past")).abs().mean())
    )


def score(
    forecasts: pl.DataFrame, actuals: pl.DataFrame, period: Period, *, by: tuple[str, ...] = ()
) -> pl.DataFrame:
    """Score one model per zone (and per extra key) on the normal hours of ``period``."""
    scale = seasonal_scale(actuals, period.start)
    joined = (
        forecasts.filter(pl.col("day").is_between(period.start, period.end, closed="left"))
        .join(actuals.drop("day"), on=["zone", "ts"])
        .drop_nulls([ACTUAL, "q0.5"])
        .filter(pl.col("q0.5").is_not_nan())
        .join(scale, on="zone")
    )
    has_quantiles = set(metrics.QUANTILE_COLUMNS) <= set(joined.columns)
    rows = []
    for key, part in joined.group_by("zone", *by, maintain_order=True):
        actual, point = part[ACTUAL].to_numpy(), part["q0.5"].to_numpy()
        error = metrics.mae(actual, point)
        row: dict[str, object] = dict(zip(("zone", *by), key, strict=True))
        row |= {
            "hours": len(part),
            "mae": error,
            "rmse": metrics.rmse(actual, point),
            "mape": metrics.mape(actual, point),
            "smape": metrics.smape(actual, point),
            "mase": error / float(part["scale"][0]),
        }
        if has_quantiles:
            quantiles = part.select(metrics.QUANTILE_COLUMNS).to_numpy()
            row["crps"] = metrics.crps(actual, quantiles)
            for level, (low, high) in metrics.INTERVALS.items():
                row[f"coverage_{level}"] = metrics.coverage(
                    actual,
                    part[metrics.quantile_column(low)].to_numpy(),
                    part[metrics.quantile_column(high)].to_numpy(),
                )
        rows.append(row)
    return pl.DataFrame(rows)


def compare(
    first: pl.DataFrame, second: pl.DataFrame, actuals: pl.DataFrame, period: Period
) -> pl.DataFrame:
    """Run a Diebold-Mariano test per zone on exactly the hours both forecasts cover."""
    joined = (
        first.select("zone", "ts", a=pl.col("q0.5"))
        .join(second.select("zone", "ts", b=pl.col("q0.5")), on=["zone", "ts"])
        .join(actuals, on=["zone", "ts"])
        .filter(pl.col("day").is_between(period.start, period.end, closed="left"))
        .drop_nulls()
        .with_columns(
            a=(pl.col("a") - pl.col(ACTUAL)).abs(), b=(pl.col("b") - pl.col(ACTUAL)).abs()
        )
    )
    daily = joined.group_by("zone", "day").agg(pl.col("a").mean(), pl.col("b").mean())
    rows = []
    for (zone,), part in daily.sort("day").group_by("zone", maintain_order=True):
        a, b = part["a"].to_numpy(), part["b"].to_numpy()
        test = metrics.diebold_mariano(a, b)
        low, high = metrics.block_bootstrap_interval(a - b)
        rows.append(
            {
                "zone": zone,
                "mae_first": float(np.mean(a)),
                "mae_second": float(np.mean(b)),
                "difference_low": low,
                "difference_high": high,
                "statistic": test.statistic,
                "p_value": test.p_value,
                "days": test.observations,
            }
        )
    return pl.DataFrame(rows)
