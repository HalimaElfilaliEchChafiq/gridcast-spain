"""A network trained on demand in the tens of thousands must not collapse to a constant."""

from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

pytest.importorskip("neuralforecast")

from gridcast.features.build import zone_weather
from gridcast.models.neural import CONTEXT, NeuralModel
from gridcast.models.sequence import build_series, forecast_table, window
from gridcast.zones import ZONES
from tests.unit.test_leakage import make_demand, make_weather


@pytest.mark.parametrize("kind", ["gru", "nhits"])
def test_a_network_beats_the_best_constant_on_every_scale(kind: str) -> None:
    series, actual = [], {}
    for zone, size in (("ceuta", 0.2), ("peninsula", 280.0)):
        demand = make_demand().with_columns(pl.col("value") * size)
        weather = zone_weather(make_weather(zone), ZONES[zone])
        series.append(build_series(zone, demand, weather, date(2025, 5, 1)))
        actual[zone] = demand.rename({"value": "target"})
    model = NeuralModel(kind, max_steps=250, history_days=300).fit(series, date(2025, 2, 1))
    days = [date(2025, 2, 3) + timedelta(days=i) for i in range(14)]
    for item in series:
        windows = [window(item, day, CONTEXT) for day in days]
        table = forecast_table(windows, model.predict(windows)).join(actual[item.zone], on="ts")
        truth, forecast = table["target"].to_numpy(), table["q0.5"].to_numpy()
        constant = np.abs(truth - np.median(truth)).mean()
        assert np.abs(truth - forecast).mean() < 0.4 * constant
        assert np.std(forecast) > 0.5 * np.std(truth)
