"""The statistical references must be fair: a forecast without a daily cycle is not a rival."""

from datetime import date

import numpy as np
import pytest

pytest.importorskip("statsforecast")

from gridcast.features.build import zone_weather
from gridcast.models.sequence import build_series, forecast_table, window
from gridcast.models.statistical import StatisticalModel
from gridcast.zones import ZONES
from tests.unit.test_leakage import make_demand, make_weather


@pytest.mark.parametrize("kind", ["ets", "mstl"])
def test_the_daily_cycle_is_kept(kind: str) -> None:
    demand = make_demand()
    weather = zone_weather(make_weather("peninsula"), ZONES["peninsula"])
    series = build_series("peninsula", demand, weather, date(2025, 5, 1))
    windows = [window(series, date(2025, 2, day), 1344) for day in (5, 6, 11, 12)]
    table = forecast_table(windows, StatisticalModel(kind, jobs=1).predict(windows))
    joined = table.join(demand.rename({"value": "target"}), on="ts")
    truth, forecast = joined["target"].to_numpy(), joined["q0.5"].to_numpy()
    assert np.corrcoef(truth, forecast)[0, 1] > 0.8
    assert np.std(forecast) > 0.5 * np.std(truth)
