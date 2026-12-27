"""Folds, learning rules, interval calibration and scoring."""

from datetime import UTC, date, datetime, timedelta
from itertools import pairwise

import numpy as np
import polars as pl
import pytest

from gridcast.backtest.protocol import (
    TEST,
    VALIDATION,
    Period,
    folds,
    forecast_rows,
    training_rows,
)
from gridcast.backtest.run import run_tabular
from gridcast.backtest.score import compare, score, seasonal_scale
from gridcast.features.build import build_features, issue_time, zone_weather
from gridcast.models.baselines import seasonal_naive
from gridcast.models.intervals import MIN_DAYS, add_intervals
from gridcast.models.linear import SplineRidge
from gridcast.models.tabular import GradientBoosting, recency_weight
from gridcast.timeutil import date_range
from gridcast.zones import ZONES
from tests.unit.test_leakage import make_demand, make_weather


@pytest.fixture(scope="module")
def features() -> pl.DataFrame:
    demand = make_demand()
    days = date_range(date(2024, 8, 1), date(2025, 5, 1))
    parts = []
    for size, zone in ((1.0, "ceuta"), (300.0, "balearic")):
        weather = zone_weather(make_weather(zone), ZONES[zone])
        scaled = demand.with_columns(pl.col("value") * size)
        parts.append(build_features(zone, scaled, weather, days))
    return pl.concat(parts)


def test_validation_ends_before_the_test_year_begins() -> None:
    assert VALIDATION.end <= TEST.start
    assert (TEST.end - TEST.start).days == 365


@pytest.mark.parametrize("lead", [1, 3, 7])
def test_folds_cover_the_period_and_learn_only_from_complete_days(lead: int) -> None:
    parts = folds(TEST, lead)
    assert parts[0].start == TEST.start
    assert parts[-1].end == TEST.end
    for previous, current in pairwise(parts):
        assert previous.end == current.start
    for fold in parts:
        newest_training_hour = datetime.combine(
            fold.train_end, datetime.min.time(), tzinfo=ZONES["peninsula"].tz
        ).astimezone(UTC)
        assert newest_training_hour <= issue_time(fold.start, lead)


def test_rows_to_forecast_carry_no_target(features: pl.DataFrame) -> None:
    fold = folds(Period(date(2025, 4, 1), date(2025, 4, 8)))[0]
    assert "target" not in forecast_rows(features, fold).columns
    assert training_rows(features, fold)["day"].max() < date(2025, 3, 31)


@pytest.mark.parametrize("name", ["lightgbm", "ridge"])
def test_models_beat_seasonal_naive_on_every_scale(features, tmp_path, name) -> None:
    make = {"lightgbm": lambda: GradientBoosting(rounds=80, threads=2), "ridge": SplineRidge}[name]
    # The synthetic cycle follows UTC, so the window avoids weeks with a clock change.
    period = Period(date(2025, 2, 3), date(2025, 3, 3))
    actuals = features.select("zone", "ts", "day", "target")
    model = run_tabular(name, make, features, period, tmp_path, every=14)
    naive = seasonal_naive(features, "seasonal_naive_week")
    ours, reference = (score(f, actuals, period).sort("zone") for f in (model, naive))
    assert (ours["mae"] < reference["mae"]).all()
    result = compare(model, naive, actuals, period)
    assert (result["p_value"] < 0.05).all()
    assert (result["statistic"] < 0).all()
    stored = {f.name: f.stat().st_mtime_ns for f in tmp_path.rglob("*.parquet")}
    again = run_tabular(name, make, features, period, tmp_path, every=14)
    assert {f.name: f.stat().st_mtime_ns for f in tmp_path.rglob("*.parquet")} == stored
    assert again.equals(model)


def make_forecasts(days: int, noise: float) -> tuple[pl.DataFrame, pl.DataFrame]:
    start = datetime(2025, 1, 1, tzinfo=UTC)
    ts = [start + timedelta(hours=i) for i in range(24 * days)]
    rng = np.random.default_rng(3)
    forecast = pl.DataFrame(
        {"zone": "ceuta", "ts": ts, "day": [t.date() for t in ts], "hour": [t.hour for t in ts],
         "q0.5": 100.0}
    )  # fmt: skip
    actual = pl.DataFrame({"zone": "ceuta", "ts": ts, "target": rng.normal(100, noise, len(ts))})
    return forecast, actual


def test_intervals_reach_their_nominal_coverage() -> None:
    forecast, actual = make_forecasts(300, 5)
    result = add_intervals(forecast, actual)
    actuals = actual.join(forecast.select("zone", "ts", "day"), on=["zone", "ts"])
    period = Period(date(2025, 3, 1), date(2025, 10, 1))
    row = score(result, actuals, period).row(0, named=True)
    assert row["coverage_80"] == pytest.approx(80, abs=2)
    assert row["coverage_95"] == pytest.approx(95, abs=2)
    columns = result.select("q0.025", "q0.1", "q0.25", "q0.5", "q0.75", "q0.9", "q0.975").to_numpy()
    assert (np.diff(columns, axis=1) >= 0).all()


def test_intervals_never_use_errors_from_the_issue_day_or_later() -> None:
    forecast, actual = make_forecasts(60, 5)
    day = date(2025, 2, 15)
    changed = actual.with_columns(
        target=pl.when(pl.col("ts").dt.date() >= day - timedelta(days=1))
        .then(1e6)
        .otherwise(pl.col("target"))
    )
    first, second = (
        add_intervals(forecast, a).filter(pl.col("day") == day) for a in (actual, changed)
    )
    assert first.equals(second)
    assert add_intervals(forecast, actual)["day"].min() > date(2025, 1, 1) + timedelta(MIN_DAYS)


def test_scale_uses_only_the_year_before() -> None:
    forecast, actual = make_forecasts(60, 5)
    actuals = actual.join(forecast.select("zone", "ts", "day"), on=["zone", "ts"])
    before = date(2025, 2, 1)
    spoiled = actuals.with_columns(
        target=pl.when(pl.col("day") >= before).then(0.0).otherwise(pl.col("target"))
    )
    assert seasonal_scale(actuals, before).equals(seasonal_scale(spoiled, before))


def test_recency_weights_halve() -> None:
    days = pl.Series([date(2025, 1, 1), date(2024, 1, 2)])
    weight = recency_weight(days, date(2025, 1, 1), 365)
    assert weight is not None
    assert weight == pytest.approx([1.0, 0.5])
    assert recency_weight(days, date(2025, 1, 1), None) is None
