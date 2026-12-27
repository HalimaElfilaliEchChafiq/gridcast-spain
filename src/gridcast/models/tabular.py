"""Models that read one feature row per target hour, trained on all zones together.

Zones differ in size by a factor of ten thousand, so every model predicts the logarithm of demand
relative to the recent level of the same weekday and hour. One model can then share what it
learns about weather and holidays between zones.
"""

import os
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol, Self

import lightgbm as lgb
import numpy as np
import numpy.typing as npt
import polars as pl
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline

from gridcast.features.build import TARGET, feature_names
from gridcast.zones import ZONES

Array = npt.NDArray[np.float64]

REFERENCE = "ordinary_mean"
_RELATIVE_PREFIXES = (
    "lag_",
    "hour_mean",
    "level_",
    "last_day",
    "last_known",
    "same_weekday",
    "sunday_mean",
)
_ZONE_CODE = {key: code for code, key in enumerate(ZONES)}


def relative_matrix(frame: pl.DataFrame) -> pl.DataFrame:
    """Express every demand feature relative to the reference level; add the zone and hour."""
    columns = []
    for name in feature_names(frame):
        if name == REFERENCE:
            continue
        column = pl.col(name)
        if name.startswith(_RELATIVE_PREFIXES):
            column = column / pl.col(REFERENCE)
        columns.append(column.cast(pl.Float32).alias(name))
    return frame.select(
        *columns,
        pl.col("hour").cast(pl.Float32),
        pl.col("zone").replace_strict(_ZONE_CODE, return_dtype=pl.Float32),
    )


def relative_target(frame: pl.DataFrame) -> Array:
    """Return ``log(demand / reference)``."""
    ratio: Array = np.log(frame[TARGET].to_numpy() / frame[REFERENCE].to_numpy())
    return ratio


def recency_weight(days: pl.Series, newest: date, half_life_days: float | None) -> Array | None:
    """Return weights that halve every ``half_life_days``; ``None`` weighs all rows equally."""
    if half_life_days is None:
        return None
    age = (pl.Series([newest]).item() - days).dt.total_days().to_numpy()
    weight: Array = np.power(0.5, age / half_life_days)
    return weight


class TabularModel(Protocol):
    """Fits on feature rows and returns the median forecast in megawatts."""

    def fit(self, train: pl.DataFrame) -> Self:
        """Learn from rows that contain the target."""
        ...

    def predict(self, rows: pl.DataFrame) -> Array:
        """Forecast rows that do not contain the target."""
        ...


GBM_PARAMETERS: Mapping[str, Any] = {
    "objective": "l2",
    "learning_rate": 0.05,
    "num_leaves": 8,
    "min_data_in_leaf": 60,
    "feature_fraction": 0.6,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "lambda_l2": 5.0,
    "max_bin": 255,
    "verbosity": -1,
    "seed": 7,
}
NOISY_LAGS = ("lag_364d", "lag_3d", "lag_8d", "lag_14d", "lag_21d", "lag_28d", "lag_35d")
THREADS = 4
CATEGORICAL = ("zone", "weekday", "month")


@dataclass
class GradientBoosting:
    """LightGBM on the relative target."""

    parameters: Mapping[str, Any] = field(default_factory=lambda: GBM_PARAMETERS)
    rounds: int = 2500
    half_life_days: float | None = None
    threads: int = THREADS
    drop: tuple[str, ...] = field(default_factory=lambda: NOISY_LAGS)
    booster: lgb.Booster | None = None

    def _matrix(self, frame: pl.DataFrame) -> pl.DataFrame:
        return relative_matrix(frame).drop(self.drop, strict=False)

    def fit(self, train: pl.DataFrame) -> Self:
        """Train on every zone at once."""
        usable = train.filter(pl.col(REFERENCE).is_not_nan() & (pl.col(TARGET) > 0))
        matrix = self._matrix(usable)
        newest = usable["day"].max()
        if not isinstance(newest, date):
            raise TypeError("There are no rows to learn from")
        data = lgb.Dataset(
            matrix.to_numpy(),
            relative_target(usable),
            weight=recency_weight(usable["day"], newest, self.half_life_days),
            feature_name=matrix.columns,
            categorical_feature=[c for c in CATEGORICAL if c in matrix.columns],
            free_raw_data=True,
        )
        parameters = {**self.parameters, "num_threads": self.threads}
        self.booster = lgb.train(parameters, data, num_boost_round=self.rounds)
        return self

    def predict(self, rows: pl.DataFrame) -> Array:
        """Forecast in megawatts."""
        if self.booster is None:
            raise RuntimeError("Call fit before predict")
        relative = np.asarray(self.booster.predict(self._matrix(rows).to_numpy()))
        forecast: Array = np.exp(relative) * rows[REFERENCE].to_numpy()
        return forecast


@dataclass
class CatBoost:
    """CatBoost on the same matrix and target as LightGBM."""

    iterations: int = 2500
    threads: int = 8
    model: Any = None

    def fit(self, train: pl.DataFrame) -> Self:
        """Train on every zone at once."""
        from catboost import CatBoostRegressor  # noqa: PLC0415 - optional dependency

        usable = train.filter(pl.col(REFERENCE).is_not_nan() & (pl.col(TARGET) > 0))
        self.model = CatBoostRegressor(
            iterations=self.iterations, learning_rate=0.05, depth=6, l2_leaf_reg=5.0,
            random_seed=7, thread_count=self.threads, verbose=False, allow_writing_files=False,
        )  # fmt: skip
        self.model.fit(relative_matrix(usable).to_numpy(), relative_target(usable))
        return self

    def predict(self, rows: pl.DataFrame) -> Array:
        """Forecast in megawatts."""
        relative = np.asarray(self.model.predict(relative_matrix(rows).to_numpy()))
        forecast: Array = np.exp(relative) * rows[REFERENCE].to_numpy()
        return forecast


@dataclass(repr=False)
class PerZone:
    """Any tabular model, trained separately for every zone."""

    make: Callable[[], TabularModel]
    fitted: dict[str, TabularModel] = field(default_factory=dict)

    def __repr__(self) -> str:
        """Name the settings of the inner model; finished folds are tied to them."""
        return f"PerZone({self.make()!r})"

    def fit(self, train: pl.DataFrame) -> Self:
        """Train one model per zone, several zones at a time.

        Each model uses few threads, and the libraries release the interpreter while they train.
        """
        parts = {str(zone): part for (zone,), part in train.group_by("zone")}
        workers = max(1, (os.cpu_count() or 1) // THREADS)
        with ThreadPoolExecutor(workers) as pool:
            models = pool.map(lambda part: self.make().fit(part), parts.values())
            self.fitted = dict(zip(parts, models, strict=True))
        return self

    def predict(self, rows: pl.DataFrame) -> Array:
        """Forecast each row with the model of its zone."""
        out = np.empty(rows.height)
        zones = rows["zone"].to_numpy()
        for zone in np.unique(zones):
            mask = zones == zone
            out[mask] = self.fitted[str(zone)].predict(rows.filter(pl.Series(mask)))
        return out


@dataclass(repr=False)
class PerZoneScikit:
    """A scikit-learn regressor per zone on the same relative features."""

    make: Callable[[], Any]
    history_days: int = 5000
    fitted: dict[str, Any] = field(default_factory=dict)

    def __repr__(self) -> str:
        """Name the settings of the inner regressor; finished folds are tied to them."""
        return f"PerZoneScikit({self.make()!r}, {self.history_days})"

    @staticmethod
    def matrix(frame: pl.DataFrame) -> npt.NDArray[np.float32]:
        """Return the relative features with one column per weekday."""
        weekday = [(pl.col("weekday") == d).cast(pl.Float32).alias(f"w{d}") for d in range(7)]
        extra = frame.select(*weekday)
        return np.hstack([relative_matrix(frame).drop("zone").to_numpy(), extra.to_numpy()])

    def fit(self, train: pl.DataFrame) -> Self:
        """Train one regressor per zone on the most recent years."""
        for (zone,), part in train.group_by("zone"):
            newest = part["day"].max()
            usable = part.filter(
                (pl.lit(newest) - pl.col("day")).dt.total_days() <= self.history_days,
                pl.col(REFERENCE).is_not_nan(),
                pl.col(TARGET) > 0,
            )
            self.fitted[str(zone)] = self.make().fit(self.matrix(usable), relative_target(usable))
        return self

    def predict(self, rows: pl.DataFrame) -> Array:
        """Forecast in megawatts."""
        out = np.empty(rows.height)
        zones = rows["zone"].to_numpy()
        for zone in np.unique(zones):
            mask = zones == zone
            part = rows.filter(pl.Series(mask))
            relative = self.fitted[str(zone)].predict(self.matrix(part))
            out[mask] = np.exp(relative) * part[REFERENCE].to_numpy()
        return out


def random_forest() -> PerZoneScikit:
    """Return a random forest of moderate depth."""
    return PerZoneScikit(
        lambda: make_pipeline(
            SimpleImputer(strategy="median", keep_empty_features=True),
            RandomForestRegressor(
                n_estimators=150, min_samples_leaf=5, max_features=0.33, n_jobs=8, random_state=7
            ),
        ),
        history_days=730,
    )
