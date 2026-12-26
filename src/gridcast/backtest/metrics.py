"""Point, probabilistic and comparative accuracy measures."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
from scipy import stats

Array = npt.NDArray[np.float64]

QUANTILES: tuple[float, ...] = (0.025, 0.1, 0.25, 0.5, 0.75, 0.9, 0.975)
INTERVALS: Mapping[int, tuple[float, float]] = {
    50: (0.25, 0.75),
    80: (0.1, 0.9),
    95: (0.025, 0.975),
}


def quantile_column(level: float) -> str:
    """Return the column name of a quantile, for example ``q0.025``."""
    return f"q{level:g}"


QUANTILE_COLUMNS = tuple(quantile_column(q) for q in QUANTILES)


def mae(actual: Array, forecast: Array) -> float:
    """Return the mean absolute error."""
    return float(np.mean(np.abs(actual - forecast)))


def rmse(actual: Array, forecast: Array) -> float:
    """Return the root mean squared error."""
    return float(np.sqrt(np.mean((actual - forecast) ** 2)))


def mape(actual: Array, forecast: Array) -> float:
    """Return the mean absolute percentage error; only for series far away from zero."""
    return float(np.mean(np.abs(actual - forecast) / np.abs(actual)) * 100)


def smape(actual: Array, forecast: Array) -> float:
    """Return the symmetric percentage error, between 0 and 200."""
    return float(np.mean(2 * np.abs(actual - forecast) / (np.abs(actual) + np.abs(forecast))) * 100)


def pinball(actual: Array, quantiles: Array, levels: Sequence[float] = QUANTILES) -> Array:
    """Return the mean pinball loss of each quantile column."""
    level = np.asarray(levels, dtype=np.float64)
    error = actual[:, None] - quantiles
    loss: Array = np.maximum(level * error, (level - 1) * error).mean(axis=0)
    return loss


def crps(actual: Array, quantiles: Array, levels: Sequence[float] = QUANTILES) -> float:
    """Approximate the CRPS as twice the pinball loss integrated over the quantile levels.

    Each level stands for the probability mass closest to it, so unevenly spaced levels do not
    bias the score towards the tails.
    """
    level = np.asarray(levels, dtype=np.float64)
    edges = np.concatenate([[0.0], (level[1:] + level[:-1]) / 2, [1.0]])
    return float(2 * np.sum(pinball(actual, quantiles, levels) * np.diff(edges)))


def coverage(actual: Array, lower: Array, upper: Array) -> float:
    """Return the percentage of values that fall inside the interval."""
    return float(np.mean((actual >= lower) & (actual <= upper)) * 100)


@dataclass(frozen=True, slots=True)
class Comparison:
    """Result of a Diebold-Mariano test; a negative statistic favours the first forecast."""

    statistic: float
    p_value: float
    observations: int


def diebold_mariano(daily_loss_a: Array, daily_loss_b: Array, max_lag: int = 7) -> Comparison:
    """Compare two forecasts on daily mean losses.

    Losses are averaged per day first, because the hours of one day share the same issue time and
    are strongly dependent. The variance keeps the remaining dependence between days up to
    ``max_lag`` (Newey-West) and the statistic uses the small-sample t distribution.
    """
    difference = daily_loss_a - daily_loss_b
    n = len(difference)
    centred = difference - difference.mean()
    variance = float(centred @ centred) / n
    for lag in range(1, min(max_lag, n - 1) + 1):
        weight = 1 - lag / (max_lag + 1)
        variance += 2 * weight * float(centred[lag:] @ centred[:-lag]) / n
    if variance <= 0:
        return Comparison(0.0, 1.0, n)
    statistic = float(difference.mean() / np.sqrt(variance / n))
    return Comparison(statistic, float(2 * stats.t.sf(abs(statistic), n - 1)), n)


def block_bootstrap_interval(
    daily: Array, samples: int = 2000, block: int = 7, seed: int = 0
) -> tuple[float, float]:
    """Return a 95 % interval of a daily mean, resampling whole weeks."""
    rng = np.random.default_rng(seed)
    n = len(daily)
    starts = rng.integers(0, n, size=(samples, int(np.ceil(n / block))))
    index = (starts[:, :, None] + np.arange(block)) % n
    means = daily[index.reshape(samples, -1)[:, :n]].mean(axis=1)
    low, high = np.quantile(means, [0.025, 0.975])
    return float(low), float(high)
