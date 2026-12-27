"""The combined model, and the replay of models that read raw series."""

from datetime import date

import numpy as np
import polars as pl
import pytest

from gridcast.backtest.metrics import mape
from gridcast.backtest.protocol import Period
from gridcast.backtest.sequence_run import SequencePlan, load_series, run_sequence
from gridcast.data.store import Store
from gridcast.models.hybrid import PRETRAINED, LinearStart, with_pretrained
from gridcast.models.tabular import CatBoost, PerZone, random_forest
from gridcast.timeutil import date_range
from tests.unit.test_backtest import features  # noqa: F401 - shared fixture
from tests.unit.test_leakage import make_demand, make_weather

SPLIT = date(2025, 2, 3)
END = date(2025, 3, 3)


def split(table: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    rows = table.filter(pl.col("day").is_between(SPLIT, END, closed="left")).drop_nulls("target")
    return table.filter(pl.col("day") < SPLIT).drop_nulls("target"), rows


def test_trees_correct_the_linear_model_and_beat_the_simple_guess(features) -> None:  # noqa: F811
    train, rows = split(features)
    forecast = LinearStart(rounds=60).fit(train).predict(rows.drop("target"))
    truth = rows["target"].to_numpy()
    assert mape(truth, forecast) < 0.8 * mape(truth, rows["lag_7d"].to_numpy())


def test_a_good_pretrained_forecast_is_used(features) -> None:  # noqa: F811
    oracle = features.select("zone", "ts", pl.col("target").alias("q0.5")).drop_nulls()
    train, rows = split(with_pretrained(features, oracle))
    forecast = LinearStart(rounds=200).fit(train).predict(rows.drop("target"))
    assert mape(rows["target"].to_numpy(), forecast) < 0.5


def test_the_pretrained_forecast_is_relative_and_may_be_missing(features) -> None:  # noqa: F811
    one = features.head(1).select("zone", "ts", pl.col("ordinary_mean").alias("q0.5"))
    result = with_pretrained(features, one)
    assert result.height == features.height
    assert result[PRETRAINED][0] == pytest.approx(0)
    assert result[PRETRAINED].null_count() == features.height - 1


@pytest.mark.parametrize("make", [LinearStart, lambda: PerZone(CatBoost), CatBoost])
def test_models_refuse_to_forecast_before_training(make, features) -> None:  # noqa: F811
    with pytest.raises((RuntimeError, KeyError, AttributeError)):
        make().predict(features.head(2))


def test_the_random_forest_learns(features) -> None:  # noqa: F811
    train, rows = split(features.filter(pl.col("zone") == "ceuta"))
    forecast = random_forest().fit(train).predict(rows.drop("target"))
    assert mape(rows["target"].to_numpy(), forecast) < 3


class LastWeek:
    """Repeats the context of one week before; enough to check the plumbing."""

    def predict(self, windows):
        return [w.context[-168:][: w.horizon] for w in windows]


def test_sequence_replay_is_aligned_and_cached(tmp_path) -> None:
    store = Store(tmp_path)
    demand = make_demand()
    store.write_series("demand", "ceuta", demand)
    store.write_table("weather_forecast", make_weather("ceuta"))
    series = load_series(tmp_path, END, ["ceuta"])
    built = []

    def make(_series, before: date) -> LastWeek:
        built.append(before)
        return LastWeek()

    period, plan = Period(SPLIT, END), SequencePlan(make, 336, 14)
    table = run_sequence("last_week", plan, series, period, tmp_path / "folds")
    joined = table.join(demand, on="ts")
    assert table["day"].unique().sort().to_list() == date_range(SPLIT, END)
    assert mape(joined["value"].to_numpy(), joined["q0.5"].to_numpy()) < 3
    assert len(built) == 2
    again = run_sequence("last_week", plan, series, period, tmp_path / "folds")
    assert again.equals(table)
    assert len(built) == 2
    other = SequencePlan(make, 336, 14, settings="more steps")
    run_sequence("last_week", other, series, period, tmp_path / "folds")
    assert len(built) == 4
    assert np.isfinite(table["q0.5"].to_numpy()).all()
