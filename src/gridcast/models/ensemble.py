"""Weighted combination of models, with weights learned from past errors only."""

from collections.abc import Mapping
from datetime import date, timedelta

import numpy as np
import numpy.typing as npt
import polars as pl
from scipy.optimize import nnls

Array = npt.NDArray[np.float64]

WINDOW_DAYS = 120
MIN_DAYS = 28
SHRINKAGE = 0.15
KEYS = ("zone", "ts", "day", "hour", "lead")


def align(forecasts: Mapping[str, pl.DataFrame]) -> pl.DataFrame:
    """Put the medians of several models side by side on the hours they all cover."""
    names = list(forecasts)
    table = forecasts[names[0]].select(*KEYS, pl.col("q0.5").alias(names[0]))
    for name in names[1:]:
        table = table.join(
            forecasts[name].select("zone", "ts", pl.col("q0.5").alias(name)), on=["zone", "ts"]
        )
    return table.sort("zone", "ts")


def learn_weights(predictions: Array, actual: Array) -> Array:
    """Return non-negative weights that sum to one.

    Errors are relative to the actual value. A pull towards equal weights keeps the solution
    stable when models are nearly identical.
    """
    count = predictions.shape[1]
    equal = np.full(count, 1 / count)
    relative = predictions / actual[:, None] - 1
    # Minimise |relative @ w| subject to sum(w) = 1, written as a penalised least squares problem.
    strength = 1e3 * np.sqrt(np.mean(relative**2)) * np.sqrt(len(actual))
    matrix = np.vstack([relative, np.full((1, count), strength)])
    target = np.concatenate([np.zeros(len(actual)), [strength]])
    weights, _ = nnls(matrix, target)
    total = weights.sum()
    learned = weights / total if total > 0 else equal
    result: Array = (1 - SHRINKAGE) * learned + SHRINKAGE * equal
    return result


def rolling_ensemble(
    forecasts: Mapping[str, pl.DataFrame],
    actuals: pl.DataFrame,
    lead: int = 1,
    window: int = WINDOW_DAYS,
    every: int = 7,
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Combine models per zone; return the forecasts and the weights that were used.

    Weights for a week come from the ``window`` days whose actuals were complete when the first
    forecast of that week was issued. Until enough days exist, all models weigh the same.
    """
    names = list(forecasts)
    table = align(forecasts).join(
        actuals.select("zone", "ts", "target"), on=["zone", "ts"], how="left"
    )
    parts, used = [], []
    for (zone,), part in table.group_by("zone", maintain_order=True):
        predictions = part.select(names).to_numpy()
        actual = part["target"].cast(pl.Float64).fill_null(np.nan).to_numpy()
        days = part["day"].to_numpy().astype("datetime64[D]").astype(int)
        combined = np.full(len(part), np.nan)
        for start in range(int(days.min()), int(days.max()) + 1, every):
            past = (days < start - lead) & (days >= start - lead - window) & np.isfinite(actual)
            past &= np.isfinite(predictions).all(axis=1)
            weights = (
                learn_weights(predictions[past], actual[past])
                if len(np.unique(days[past])) >= MIN_DAYS
                else np.full(len(names), 1 / len(names))
            )
            now = (days >= start) & (days < start + every)
            combined[now] = predictions[now] @ weights
            first = date(1970, 1, 1) + timedelta(days=start)
            used.append(
                {"zone": zone, "start": first, **dict(zip(names, weights.tolist(), strict=True))}
            )
        parts.append(part.select(KEYS).with_columns(pl.Series("q0.5", combined)))
    return pl.concat(parts), pl.DataFrame(used)
