"""Boosted trees on top of a linear model and, when available, of a pretrained one."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Self

import numpy as np
import polars as pl

from gridcast.features.build import TARGET
from gridcast.models.tabular import (
    GBM_PARAMETERS,
    NOISY_LAGS,
    REFERENCE,
    Array,
    GradientBoosting,
    PerZoneScikit,
    ridge,
)

LINEAR_START_PARAMETERS: Mapping[str, Any] = {**GBM_PARAMETERS, "num_leaves": 15}


PRETRAINED = "pretrained_forecast"


def with_pretrained(features: pl.DataFrame, forecasts: pl.DataFrame) -> pl.DataFrame:
    """Add the forecast of a pretrained model, relative to the reference, as a feature.

    That forecast was made at the same issue time, so it is known when the trees need it.
    """
    known = forecasts.select("zone", "ts", pl.col("q0.5").alias(PRETRAINED))
    relative = (pl.col(PRETRAINED) / pl.col(REFERENCE)).log().alias(PRETRAINED)
    return features.join(known, on=["zone", "ts"], how="left").with_columns(relative)


@dataclass
class LinearStart:
    """Boosted trees that start from the answer of a linear model.

    A linear model extrapolates to temperatures and levels it has never seen, which trees cannot.
    The trees read its forecast as a feature and learn where it is wrong. During training each
    year is forecast by a linear model that was fitted on the other years, so the trees see errors
    of the size they will meet later. Everything stays inside the training rows.
    """

    parameters: Mapping[str, Any] = field(default_factory=lambda: LINEAR_START_PARAMETERS)
    rounds: int = 1000
    linear: PerZoneScikit | None = None
    trees: GradientBoosting | None = None

    def fit(self, train: pl.DataFrame) -> Self:
        """Train the linear model, then the trees."""
        usable = train.filter(pl.col(REFERENCE).is_not_nan() & (pl.col(TARGET) > 0))
        years = usable["day"].dt.year()
        parts = []
        for year in years.unique():
            held_out, rest = usable.filter(years == year), usable.filter(years != year)
            parts.append(_with_linear(held_out, ridge().fit(rest)) if len(rest) else held_out)
        self.linear = ridge().fit(usable)
        self.trees = GradientBoosting(self.parameters, self.rounds, drop=NOISY_LAGS)
        self.trees.fit(pl.concat(parts, how="diagonal").sort("zone", "ts"))
        return self

    def predict(self, rows: pl.DataFrame) -> Array:
        """Forecast in megawatts."""
        if self.linear is None or self.trees is None:
            raise RuntimeError("Call fit before predict")
        return self.trees.predict(_with_linear(rows, self.linear))


def _with_linear(rows: pl.DataFrame, model: PerZoneScikit) -> pl.DataFrame:
    """Add the linear forecast, relative to the reference, as a feature."""
    relative = np.log(model.predict(rows) / rows[REFERENCE].to_numpy())
    return rows.with_columns(pl.Series("linear_forecast", relative))
