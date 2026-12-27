"""Ridge regression on spline-expanded features, with fast held-out forecasts.

The normal equations of a ridge model are sums over rows. Keeping one matrix per block of days makes
leaving a block out a subtraction and a small solve, instead of a new fit on all remaining rows.
"""

from dataclasses import dataclass, field
from typing import Any, Self

import numpy as np
import numpy.typing as npt
import polars as pl
from scipy.linalg import cho_factor, cho_solve
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import SplineTransformer, StandardScaler

from gridcast.features.build import TARGET
from gridcast.models.tabular import REFERENCE, PerZoneScikit, relative_target

Array = npt.NDArray[np.float64]

ALPHA = 30.0
KNOTS = 6


@dataclass
class _ZoneModel:
    prepare: Any
    weights: Array

    def relative(self, frame: pl.DataFrame) -> Array:
        """Return the logarithm of demand relative to the reference."""
        result: Array = _design(self.prepare.transform(PerZoneScikit.matrix(frame))) @ self.weights
        return result


def _design(expanded: npt.NDArray[np.float64]) -> Array:
    return np.hstack([np.ones((len(expanded), 1)), expanded])


def _solve(square: Array, cross: Array) -> Array:
    penalty = np.full(len(square), ALPHA)
    penalty[0] = 1e-6  # the intercept is free; the tiny value keeps the matrix invertible
    solution: Array = cho_solve(cho_factor(square + np.diag(penalty)), cross)
    return solution


@dataclass
class SplineRidge:
    """One regularised linear model per zone."""

    fitted: dict[str, _ZoneModel] = field(default_factory=dict)

    def fit(self, train: pl.DataFrame) -> Self:
        """Train one model per zone."""
        self.fit_held_out(train, pl.Series(np.zeros(train.height)))
        return self

    def fit_held_out(self, train: pl.DataFrame, blocks: pl.Series) -> Array:
        """Train on everything and return, for each row, the answer of a model without its block.

        The return value is relative to the reference and NaN for rows that cannot be used.
        """
        answers = np.full(train.height, np.nan)
        zones = train["zone"].to_numpy()
        usable = (
            train.select(pl.col(REFERENCE).is_not_nan() & (pl.col(TARGET) > 0))
            .to_series()
            .fill_null(value=False)
            .to_numpy()
        )
        numbers = blocks.to_numpy()
        for zone in np.unique(zones):
            rows = np.flatnonzero((zones == zone) & usable)
            part = train[rows]
            prepare = make_pipeline(
                SimpleImputer(strategy="median", keep_empty_features=True),
                StandardScaler(),
                SplineTransformer(n_knots=KNOTS, degree=3, extrapolation="linear"),
            )
            design = _design(prepare.fit_transform(PerZoneScikit.matrix(part)))
            outcome = relative_target(part)
            inside = [np.flatnonzero(numbers[rows] == b) for b in np.unique(numbers[rows])]
            squares = [design[i].T @ design[i] for i in inside]
            crosses = [design[i].T @ outcome[i] for i in inside]
            square, cross = np.sum(squares, axis=0), np.sum(crosses, axis=0)
            self.fitted[str(zone)] = _ZoneModel(prepare, _solve(square, cross))
            if len(inside) > 1:
                for i, own_square, own_cross in zip(inside, squares, crosses, strict=True):
                    weights = _solve(square - own_square, cross - own_cross)
                    answers[rows[i]] = design[i] @ weights
        return answers

    def relative(self, rows: pl.DataFrame) -> Array:
        """Forecast the logarithm of demand relative to the reference."""
        out = np.empty(rows.height)
        zones = rows["zone"].to_numpy()
        for zone in np.unique(zones):
            index = np.flatnonzero(zones == zone)
            out[index] = self.fitted[str(zone)].relative(rows[index])
        return out

    def predict(self, rows: pl.DataFrame) -> Array:
        """Forecast in megawatts."""
        forecast: Array = np.exp(self.relative(rows)) * rows[REFERENCE].to_numpy()
        return forecast
