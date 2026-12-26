"""Conformal intervals: turn past forecast errors into calibrated quantiles.

Errors are measured relative to the forecast and pooled over neighbouring hours of the same zone.
Only errors of days that were complete at the issue time are used.
"""

from datetime import date

import numpy as np
import numpy.typing as npt
import polars as pl

from gridcast.backtest.metrics import QUANTILE_COLUMNS, QUANTILES

Array = npt.NDArray[np.float64]

WINDOW_DAYS = 90
MIN_DAYS = 28
HOUR_REACH = 2
HOURS = 24


def _conformal_quantiles(errors: Array) -> Array:
    """Return quantiles with the finite-sample correction that widens the outer ones."""
    n = len(errors)
    levels = np.asarray(QUANTILES)
    corrected = np.where(
        levels > 0.5,  # noqa: PLR2004 - the median
        np.minimum(1, np.ceil(levels * (n + 1)) / n),
        np.maximum(0, np.floor(levels * (n + 1)) / n),
    )
    corrected[levels == 0.5] = 0.5  # noqa: PLR2004
    return np.asarray(np.quantile(errors, corrected), dtype=np.float64)


def add_intervals(
    forecasts: pl.DataFrame, actuals: pl.DataFrame, lead: int = 1, window: int = WINDOW_DAYS
) -> pl.DataFrame:
    """Add every quantile to a table with ``zone, ts, day, hour, q0.5``.

    ``actuals`` has ``zone, ts, target``. Days without enough past errors are dropped.
    """
    joined = forecasts.join(actuals, on=["zone", "ts"], how="left").sort("zone", "ts")
    parts = []
    for (_,), part in joined.group_by("zone", maintain_order=True):
        point = part["q0.5"].to_numpy()
        error = part["target"].cast(pl.Float64).fill_null(np.nan).to_numpy() / point - 1
        days = part["day"].to_numpy().astype("datetime64[D]").astype(int)
        hours = part["hour"].to_numpy()
        quantiles = np.full((len(part), len(QUANTILES)), np.nan)
        for day in np.unique(days):
            past = (days < day - lead) & (days >= day - lead - window) & np.isfinite(error)
            if len(np.unique(days[past])) < MIN_DAYS:
                continue
            for index in np.flatnonzero(days == day):
                gap = np.abs(hours - hours[index])
                near = np.minimum(gap, HOURS - gap) <= HOUR_REACH
                quantiles[index] = _conformal_quantiles(error[past & near])
        # The median stays the model's own forecast: only the spread is calibrated.
        spread = quantiles - quantiles[:, [QUANTILES.index(0.5)]]
        values = np.maximum(0, point[:, None] * (1 + spread))
        parts.append(
            part.with_columns(
                **{name: pl.Series(values[:, i]) for i, name in enumerate(QUANTILE_COLUMNS)}
            )
        )
    return pl.concat(parts).filter(pl.col("q0.1").is_not_nan()).drop("target")


def first_day_with_intervals(first: date, lead: int = 1) -> date:
    """Return the first day that can have calibrated intervals."""
    return date.fromordinal(first.toordinal() + MIN_DAYS + lead)
