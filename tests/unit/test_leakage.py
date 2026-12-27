"""Nothing published after the issue time may influence a feature.

The strongest form of the check: replace everything that became known after the issue time with
garbage and require every feature to stay exactly the same.
"""

from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl
import pytest
from polars.testing import assert_frame_equal

from gridcast.data.weather import PUBLICATION_LAG, VARIABLES
from gridcast.features.build import (
    DATA_LATENCY,
    KEYS,
    TARGET,
    build_features,
    feature_names,
    issue_time,
    known_hours_on_issue_day,
    zone_weather,
)
from gridcast.zones import ZONES

GARBAGE = 9.9e5
START = datetime(2023, 6, 1, tzinfo=UTC)
ARCHIVE = datetime(2024, 1, 20, tzinfo=UTC)
END = datetime(2025, 6, 1, tzinfo=UTC)


def make_demand() -> pl.DataFrame:
    ts = pl.datetime_range(START, END, "1h", time_unit="us", eager=True)
    rng = np.random.default_rng(7)
    hour, weekday = ts.dt.hour().to_numpy(), ts.dt.weekday().to_numpy()
    value = (
        100 + 20 * np.sin(hour / 24 * 2 * np.pi) - 15 * (weekday > 5) + rng.normal(0, 1, len(ts))
    )
    return pl.DataFrame({"ts": ts, "value": value})


def make_weather(zone_key: str) -> pl.DataFrame:
    rng = np.random.default_rng(11)
    parts = []
    for city in ZONES[zone_key].cities:
        for lead in range(8):
            ts = pl.datetime_range(
                START if lead == 0 else ARCHIVE, END, "1h", time_unit="us", eager=True
            )
            columns = {v: rng.normal(18, 6, len(ts)).astype("float32") for v in VARIABLES}
            parts.append(
                pl.DataFrame({"ts": ts, **columns}).with_columns(
                    lead_days=pl.lit(lead, pl.Int8), city=pl.lit(city)
                )
            )
    return pl.concat(parts)


@pytest.fixture(scope="module")
def demand() -> pl.DataFrame:
    return make_demand()


@pytest.mark.parametrize("zone_key", ["balearic", "tenerife"])
@pytest.mark.parametrize("lead", [1, 2, 6, 7])
@pytest.mark.parametrize(
    "day", [date(2025, 2, 12), date(2024, 10, 27), date(2025, 3, 30), date(2025, 3, 31)], ids=str
)
def test_features_ignore_everything_after_the_issue_time(
    demand: pl.DataFrame, zone_key: str, lead: int, day: date
) -> None:
    issue = issue_time(day, lead)
    weather = make_weather(zone_key)
    published = pl.col("ts") + timedelta(hours=1) + DATA_LATENCY
    spoiled_demand = demand.with_columns(
        value=pl.when(published > issue).then(GARBAGE).otherwise(pl.col("value"))
    )
    available = pl.col("ts") - pl.duration(days=pl.col("lead_days")) + PUBLICATION_LAG
    # Observed weather is never legitimate once forecasts are archived.
    hidden = (
        pl.when(pl.col("lead_days") == 0).then(pl.col("ts") >= ARCHIVE).otherwise(available > issue)
    )
    spoiled_weather = weather.with_columns(
        **{
            v: pl.when(hidden).then(GARBAGE).otherwise(pl.col(v)).cast(pl.Float32)
            for v in VARIABLES
        }
    )
    zone = ZONES[zone_key]
    clean = build_features(zone_key, demand, zone_weather(weather, zone), [day], lead)
    spoiled = build_features(
        zone_key, spoiled_demand, zone_weather(spoiled_weather, zone), [day], lead
    )
    names = feature_names(clean)
    assert_frame_equal(clean.select(names), spoiled.select(names), check_exact=True)
    assert clean["lag_7d"].null_count() == 0
    assert not clean["temperature_2m"].is_null().any()


def test_target_is_not_a_feature(demand: pl.DataFrame) -> None:
    weather = zone_weather(make_weather("ceuta"), ZONES["ceuta"])
    frame = build_features("ceuta", demand, weather, [date(2025, 2, 12)])
    names = feature_names(frame)
    assert TARGET not in names
    assert "value" not in names
    assert not set(KEYS) & set(names)
    for name in names:
        column = frame[name].cast(pl.Float64)
        assert not (column == frame[TARGET]).all(), name


def test_issue_time_is_the_morning_before() -> None:
    assert issue_time(date(2025, 7, 2), 1) == datetime(2025, 7, 1, 8, tzinfo=UTC)
    assert issue_time(date(2025, 1, 2), 1) == datetime(2025, 1, 1, 9, tzinfo=UTC)
    assert known_hours_on_issue_day(ZONES["peninsula"]) == 9
    assert known_hours_on_issue_day(ZONES["tenerife"]) == 8


def test_abnormal_hours_are_neither_targets_nor_lags() -> None:
    ts = pl.datetime_range(START, END, "1h", time_unit="us", eager=True)
    demand = pl.DataFrame({"ts": ts, "value": np.full(len(ts), 100.0)})
    blackout = pl.col("ts").is_between(
        datetime(2025, 4, 28, 10, tzinfo=UTC), datetime(2025, 4, 29, 9, tzinfo=UTC)
    )
    demand = demand.with_columns(value=pl.when(blackout).then(0.0).otherwise(pl.col("value")))
    weather = zone_weather(make_weather("peninsula"), ZONES["peninsula"])
    days = [date(2025, 4, 28), date(2025, 4, 30), date(2025, 5, 5), date(2025, 5, 6)]
    frame = build_features("peninsula", demand, weather, days)
    assert frame.filter(pl.col("day") == days[0])[TARGET].null_count() == 12
    assert frame[TARGET].drop_nulls().min() == 100.0
    for name in ("lag_2d", "lag_7d", "same_weekday_mean", "hour_mean_7d", "level_7d"):
        assert frame[name].min() == pytest.approx(100.0), name
