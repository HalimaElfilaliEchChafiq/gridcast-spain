"""The recent weather response: it finds the true slope and never looks ahead."""

from datetime import date

import numpy as np
import pytest

from gridcast.features.build import HOURS, RESPONSE_SCALES, DayGrid, weather_response

DAYS = 200


def example(seed: int = 1):
    rng = np.random.default_rng(seed)
    changes = {n: rng.normal(0, s, (DAYS, HOURS)) for n, s in RESPONSE_SCALES.items()}
    reference = np.full((DAYS, HOURS), 1000.0)
    effect = -0.04 * changes["radiation"] / RESPONSE_SCALES["radiation"]
    values = reference * np.exp(effect + rng.normal(0, 0.002, effect.shape))
    return DayGrid(date(2025, 1, 1), values), reference, changes, np.ones(DAYS, bool)


def test_the_slope_of_the_simulated_effect_is_recovered() -> None:
    result = weather_response(*example(), lead=1)
    assert result["slope_radiation"][-1].mean() == pytest.approx(-0.04, abs=0.005)
    assert abs(result["slope_heating"][-1].mean()) < 0.003


@pytest.mark.parametrize("lead", [1, 4])
def test_coefficients_use_complete_days_only(lead: int) -> None:
    grid, reference, changes, usable = example()
    day = 150
    before = weather_response(grid, reference, changes, usable, lead)
    spoiled = grid.values.copy()
    spoiled[day - lead :] = 1.0
    after = weather_response(DayGrid(grid.first, spoiled), reference, changes, usable, lead)
    for name, values in before.items():
        assert np.array_equal(values[: day + 1], after[name][: day + 1])
        assert not np.array_equal(values[day + 1], after[name][day + 1])


def test_holidays_teach_nothing() -> None:
    grid, reference, changes, usable = example()
    grid.values[100] *= 0.5
    skipped = usable.copy()
    skipped[100] = False
    with_day = weather_response(grid, reference, changes, usable, 1)["recent_bias"][105]
    without = weather_response(grid, reference, changes, skipped, 1)["recent_bias"][105]
    assert abs(without.mean()) < 0.01 < abs(with_day.mean())
