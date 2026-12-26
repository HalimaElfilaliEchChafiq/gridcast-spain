"""Sequence inputs obey the same issue-time cutoff as the feature table."""

from datetime import date

import numpy as np
import polars as pl
import pytest

from gridcast.features.build import DATA_LATENCY, issue_time, zone_weather
from gridcast.models.sequence import build_series, fill_from_past, forecast_table, window
from gridcast.zones import ZONES
from tests.unit.test_leakage import ARCHIVE, GARBAGE, make_demand, make_weather


@pytest.mark.parametrize("zone_key", ["ceuta", "la_palma"])
@pytest.mark.parametrize("day", [date(2025, 2, 12), date(2025, 3, 30), date(2024, 10, 27)], ids=str)
def test_window_ignores_everything_after_the_issue_time(zone_key: str, day: date) -> None:
    demand, zone, issue = make_demand(), ZONES[zone_key], issue_time(day, 1)
    late = pl.col("ts") + pl.duration(hours=1) + DATA_LATENCY > issue
    spoiled = demand.with_columns(value=pl.when(late).then(GARBAGE).otherwise(pl.col("value")))
    raw = make_weather(zone_key)
    not_published = (pl.col("ts") >= ARCHIVE) & (pl.col("lead_days") < 2)
    raw_spoiled = raw.with_columns(
        temperature_2m=pl.when(not_published).then(GARBAGE).otherwise(pl.col("temperature_2m"))
    )
    end = date(2025, 5, 1)
    first = window(build_series(zone_key, demand, zone_weather(raw, zone), end), day, 500)
    second = window(build_series(zone_key, spoiled, zone_weather(raw_spoiled, zone), end), day, 500)
    assert np.array_equal(first.context, second.context)
    assert np.array_equal(first.future_covariates, second.future_covariates)
    assert np.array_equal(first.past_covariates, second.past_covariates)
    assert len(first.context) == 500
    known = demand.filter(~late)["value"]
    assert first.context[-1] == pytest.approx(known[-1], rel=1e-6)


def test_paths_are_aligned_with_the_target_day() -> None:
    demand, day = make_demand(), date(2025, 3, 30)
    weather = zone_weather(make_weather("ceuta"), ZONES["ceuta"])
    item = window(build_series("ceuta", demand, weather, date(2025, 5, 1)), day, 100)
    table = forecast_table([item], [np.arange(item.horizon, dtype=np.float32)])
    assert table.height == 23
    assert table["hour"].to_list() == [0, 1, *range(3, 24)]
    assert table["q0.5"][-1] == item.horizon - 1


def test_gaps_are_filled_from_earlier_weeks_only() -> None:
    values = np.arange(12, dtype=np.float32)
    values[[2, 9]] = np.nan
    filled = fill_from_past(values, period=5)
    assert np.isnan(filled[2])
    assert filled[9] == 4
