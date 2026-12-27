"""Neural networks trained on all zones: GRU, N-HiTS and the Temporal Fusion Transformer.

The demand of every window is normalised on its own context before it enters the network, and the
scaling is inverted afterwards. Without it, demand in the tens of thousands would dominate the loss
and the network would collapse towards a constant.

The covariates are not scaled that way. A holiday flag is almost constant over two ordinary weeks,
so dividing by its spread there would turn the next holiday into a value in the hundreds. Weather
is standardised with the averages of the training years, and calendar values keep their own scale.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import partial
from typing import Any

import numpy as np
import pandas as pd
import polars as pl
from neuralforecast import NeuralForecast
from neuralforecast.losses.pytorch import MAE
from neuralforecast.models import GRU, NHITS, TFT

from gridcast.models.sequence import COVARIATES, Array, Series, Window

HORIZON = 41
CONTEXT = 336
EVERY_WINDOW_HOURS = 1
FREQUENCY = "h"
WEATHER_COLUMNS = 6

_COMMON: dict[str, Any] = {
    "h": HORIZON,
    "input_size": CONTEXT,
    "futr_exog_list": list(COVARIATES),
    "loss": MAE(),
    "scaler_type": "standard",
    "learning_rate": 1e-3,
    "num_lr_decays": 3,
    "batch_size": 12,
    "windows_batch_size": 512,
    "inference_windows_batch_size": 512,
    "random_seed": 7,
    "accelerator": "auto",
    "precision": "bf16-mixed",
    "logger": False,
    "enable_checkpointing": False,
    "enable_progress_bar": False,
    "enable_model_summary": False,
}
_SPECIFIC: dict[str, tuple[type, dict[str, Any]]] = {
    "gru": (GRU, {"encoder_hidden_size": 192, "decoder_hidden_size": 192, "encoder_n_layers": 2}),
    "nhits": (NHITS, {"mlp_units": 3 * [[512, 512]], "dropout_prob_theta": 0.1}),
    "tft": (TFT, {"hidden_size": 64, "n_head": 4, "windows_batch_size": 128}),
}


def describe(kind: str) -> str:
    """Return the settings of a network as text."""
    network, specific = _SPECIFIC[kind]
    fields = f"{NeuralModel.max_steps} steps, {NeuralModel.history_days} days"
    return f"{network.__name__} {_COMMON} {specific} {fields} demand-only window scaling"


def _demand_only(statistics: Callable[..., tuple[Any, Any]], **inputs: Any) -> tuple[Any, Any]:
    """Return the shift and scale of a window, neutral for every channel after the demand."""
    shift, scale = statistics(**inputs)
    shift[:, :, 1:], scale[:, :, 1:] = 0.0, 1.0
    return shift, scale


def _hours(start: datetime, count: int) -> pd.DatetimeIndex:
    return pd.date_range(start.replace(tzinfo=None), periods=count, freq=FREQUENCY)


def training_frame(series: Sequence[Series], before: date, history_days: int) -> pd.DataFrame:
    """Return the long table a network learns from; abnormal hours are marked unavailable."""
    parts = []
    for item in series:
        end = datetime(before.year, before.month, before.day, tzinfo=item.start.tzinfo)
        stop = item.position(end - timedelta(hours=2))
        begin = max(0, stop - history_days * 24)
        table = pd.DataFrame(item.covariates[begin:stop], columns=list(COVARIATES))
        table.insert(0, "y", np.nan_to_num(item.demand[begin:stop]))
        table.insert(0, "ds", _hours(item.start + timedelta(hours=begin), stop - begin))
        table.insert(0, "unique_id", item.zone)
        table["available_mask"] = item.observed[begin:stop].astype(np.float32)
        parts.append(table)
    return pd.concat(parts, ignore_index=True)


@dataclass
class NeuralModel:
    """A network from neuralforecast behind the same window interface as the other models."""

    kind: str
    max_steps: int = 1500
    history_days: int = 1460
    overrides: dict[str, Any] = field(default_factory=dict)
    fitted: NeuralForecast | None = None
    weather_mean: Array = field(default_factory=lambda: np.zeros(WEATHER_COLUMNS, np.float32))
    weather_spread: Array = field(default_factory=lambda: np.ones(WEATHER_COLUMNS, np.float32))

    def _covariates(self, values: Array) -> pd.DataFrame:
        scaled = values.copy()
        scaled[:, :WEATHER_COLUMNS] -= self.weather_mean
        scaled[:, :WEATHER_COLUMNS] /= self.weather_spread
        return pd.DataFrame(scaled, columns=list(COVARIATES))

    def fit(self, series: Sequence[Series], before: date) -> "NeuralModel":
        """Train on the hours before local day ``before``."""
        make, specific = _SPECIFIC[self.kind]
        options = {**_COMMON, **specific, "max_steps": self.max_steps, **self.overrides}
        network = make(**options, alias="y_hat")
        network.scaler.compute_statistics = partial(_demand_only, network.scaler.compute_statistics)
        table = training_frame(series, before, self.history_days)
        weather = table[list(COVARIATES[:WEATHER_COLUMNS])].to_numpy()
        self.weather_mean, self.weather_spread = weather.mean(axis=0), weather.std(axis=0) + 1e-6
        table[list(COVARIATES)] = self._covariates(table[list(COVARIATES)].to_numpy())
        self.fitted = NeuralForecast(models=[network], freq=FREQUENCY)
        self.fitted.fit(table, val_size=0)
        return self

    def predict(self, windows: Sequence[Window]) -> list[Array]:
        """Return one forecast path per window."""
        if self.fitted is None:
            raise RuntimeError("Call fit before predict")
        past, future = [], []
        for index, item in enumerate(windows):
            key = f"{index:06d}"
            first = item.hours[-1] - timedelta(hours=item.horizon - 1)
            start = first - timedelta(hours=len(item.context))
            table = self._covariates(item.past_covariates)
            table.insert(0, "y", item.context)
            table.insert(0, "ds", _hours(start, len(item.context)))
            table.insert(0, "unique_id", key)
            past.append(table)
            padding = np.repeat(item.future_covariates[-1:], HORIZON - item.horizon, axis=0)
            ahead = self._covariates(np.vstack([item.future_covariates, padding]))
            ahead.insert(0, "ds", _hours(first, HORIZON))
            ahead.insert(0, "unique_id", key)
            future.append(ahead)
        output = self.fitted.predict(df=pd.concat(past), futr_df=pd.concat(future))
        table = pl.from_pandas(output[["unique_id", "ds", "y_hat"]]).sort("unique_id", "ds")
        paths = table["y_hat"].to_numpy().reshape(len(windows), HORIZON)
        return [paths[i, : item.horizon].astype(np.float32) for i, item in enumerate(windows)]
