"""Removes the part of the error that repeats from one day to the next.

A cold spell or a strike shifts demand for several days in a way no feature describes. The mean
relative error of the latest complete days, smoothed over neighbouring hours, carries over in part
to the next forecast. Only days that were complete at the issue time count.
"""

from datetime import date, timedelta

import numpy as np
import numpy.typing as npt
import polars as pl

Array = npt.NDArray[np.float64]

HALF_LIFE_DAYS = 4.0
STRENGTH = 0.25
LIMIT = 0.05
HOUR_REACH = 2
HOURS = 24
MIN_DAYS = 2


def _smooth_over_clock(values: Array) -> Array:
    """Average every hour with its neighbours; midnight follows 23:00."""
    shifts = range(-HOUR_REACH, HOUR_REACH + 1)
    smooth: Array = np.mean([np.roll(values, s, axis=-1) for s in shifts], axis=0)
    return smooth


def recent_error(errors: Array, lead: int, half_life: float = HALF_LIFE_DAYS) -> Array:
    """Return the weighted mean of past relative errors for every ``[day, hour]``.

    ``errors`` is a ``[day, hour]`` grid with NaN where the outcome is unknown. Day ``d`` uses
    rows up to ``d - lead - 1``, the newest day that was complete when its forecast was issued.
    """
    decay = 0.5 ** (1 / half_life)
    known = np.isfinite(errors)
    total, weight = np.zeros(errors.shape[1]), np.zeros(errors.shape[1])
    out = np.zeros_like(errors)
    for day in range(len(errors)):
        newest = day - lead - 1
        if newest >= 0:
            total = total * decay + np.where(known[newest], errors[newest], 0)
            weight = weight * decay + known[newest]
        if newest + 1 >= MIN_DAYS:
            out[day] = np.divide(total, weight, out=np.zeros_like(total), where=weight > 0)
    return out


def correct_recent_error(
    forecasts: pl.DataFrame, actuals: pl.DataFrame, lead: int = 1, strength: float = STRENGTH
) -> pl.DataFrame:
    """Shift each forecast by a share of the zone's recent error at the same time of day."""
    joined = forecasts.join(
        actuals.select("zone", "ts", "target"), on=["zone", "ts"], how="left"
    ).sort("zone", "ts")
    parts = []
    for (_,), part in joined.group_by("zone", maintain_order=True):
        first, last = part["day"].min(), part["day"].max()
        if not isinstance(first, date) or not isinstance(last, date):
            continue
        rows = (part["day"] - first).dt.total_days().to_numpy()
        hours = part["hour"].to_numpy()
        point = part["q0.5"].to_numpy()
        grid = np.full(((last - first) // timedelta(days=1) + 1, HOURS), np.nan)
        grid[rows, hours] = part["target"].cast(pl.Float64).fill_null(np.nan).to_numpy() / point - 1
        shift = _smooth_over_clock(np.clip(recent_error(grid, lead), -LIMIT, LIMIT))
        parts.append(
            part.with_columns(pl.Series("q0.5", point * (1 + strength * shift[rows, hours])))
        )
    return pl.concat(parts).drop("target")
