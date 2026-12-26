"""Accuracy measures against hand-computed values and invariants."""

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st
from hypothesis.extra.numpy import arrays

from gridcast.backtest import metrics as m

VALUES = st.floats(1, 1e4)


def test_hand_computed_values() -> None:
    actual, forecast = np.array([100.0, 200.0]), np.array([110.0, 180.0])
    assert m.mae(actual, forecast) == 15
    assert m.rmse(actual, forecast) == pytest.approx(np.sqrt(250))
    assert m.mape(actual, forecast) == pytest.approx(10)
    assert m.smape(actual, forecast) == pytest.approx(100 * (10 / 105 + 20 / 190) / 2)
    assert m.coverage(actual, np.array([90.0, 201.0]), np.array([120.0, 300.0])) == 50


def test_pinball_penalises_the_right_side() -> None:
    loss = m.pinball(np.array([10.0]), np.array([[8.0, 12.0]]), (0.1, 0.9))
    assert loss == pytest.approx([0.2, 0.2])


@given(arrays(np.float64, 30, elements=VALUES), arrays(np.float64, 30, elements=VALUES))
def test_error_measures_are_consistent(actual: np.ndarray, forecast: np.ndarray) -> None:
    assert m.rmse(actual, forecast) >= m.mae(actual, forecast) - 1e-6
    assert 0 <= m.smape(actual, forecast) <= 200
    assert m.mae(actual, actual) == 0


def test_crps_of_a_point_forecast_is_its_absolute_error() -> None:
    actual, point = np.array([3.0, 9.0, 4.0]), np.array([5.0, 5.0, 5.0])
    quantiles = np.repeat(point[:, None], len(m.QUANTILES), axis=1)
    assert m.crps(actual, quantiles) == pytest.approx(m.mae(actual, point), rel=0.02)


def test_crps_prefers_the_true_distribution() -> None:
    rng = np.random.default_rng(0)
    actual = rng.normal(0, 1, 20_000)
    from scipy.stats import norm  # noqa: PLC0415

    def score(scale: float) -> float:
        return m.crps(actual, np.tile(norm.ppf(m.QUANTILES, scale=scale), (len(actual), 1)))

    assert score(1) < score(0.6)
    assert score(1) < score(1.6)
    assert score(1) == pytest.approx(1 / np.sqrt(np.pi), rel=0.05)


def test_diebold_mariano_finds_a_real_difference_only() -> None:
    rng = np.random.default_rng(1)
    base = rng.gamma(4, 1, 365)
    better = m.diebold_mariano(base * 0.8 + rng.normal(0, 0.1, 365), base)
    assert better.statistic < 0
    assert better.p_value < 0.001
    same = m.diebold_mariano(base, rng.permutation(base))
    assert same.p_value > 0.05
    assert m.diebold_mariano(base, base).p_value == 1


def test_bootstrap_interval_contains_the_mean() -> None:
    daily = np.random.default_rng(2).normal(10, 2, 365)
    low, high = m.block_bootstrap_interval(daily)
    assert low < daily.mean() < high
    assert high - low < 1
