"""Ensemble weights."""

from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from gridcast.models.ensemble import MIN_DAYS, learn_weights, rolling_ensemble
from tests.unit.test_backtest import make_forecasts


@settings(max_examples=30, deadline=None)
@given(st.integers(0, 1000), st.integers(2, 6))
def test_weights_are_a_convex_combination(seed: int, count: int) -> None:
    rng = np.random.default_rng(seed)
    actual = rng.uniform(50, 150, 400)
    predictions = actual[:, None] * (1 + rng.normal(0, 0.05, (400, count)))
    weights = learn_weights(predictions, actual)
    assert weights.sum() == pytest.approx(1)
    assert (weights >= 0).all()


def test_the_better_model_weighs_more_and_the_mix_beats_both() -> None:
    rng = np.random.default_rng(5)
    actual = rng.uniform(50, 150, 5000)
    noise = rng.normal(0, [0.02, 0.04], (5000, 2))
    predictions = actual[:, None] * (1 + noise)
    weights = learn_weights(predictions, actual)
    assert weights[0] > weights[1]
    error = np.abs(predictions @ weights / actual - 1).mean()
    assert error < np.abs(noise[:, 0]).mean()


def test_weights_do_not_see_the_issue_day_or_later() -> None:
    base, actual = make_forecasts(80, 5)
    other = base.with_columns(pl.col("q0.5") * 1.1)
    models = {
        name: frame.with_columns(lead=pl.lit(1)) for name, frame in (("a", base), ("b", other))
    }
    start = date(2025, 1, 1) + timedelta(days=49)
    changed = actual.with_columns(
        target=pl.when(pl.col("ts").dt.date() >= start - timedelta(days=1))
        .then(500.0)
        .otherwise(pl.col("target"))
    )
    _, first = rolling_ensemble(models, actual)
    _, second = rolling_ensemble(models, changed)
    until = pl.col("start") <= start
    assert first.filter(until).equals(second.filter(until))
    assert first["a"][0] == 0.5
    assert (
        first.filter(pl.col("start") > date(2025, 1, 1) + timedelta(MIN_DAYS + 7))["a"].min() > 0.8
    )
