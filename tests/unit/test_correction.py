"""The recent-error correction must help after a lasting shift and never look ahead."""

from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl
import pytest
from hypothesis import given
from hypothesis import strategies as st

from gridcast.models.correction import LIMIT, STRENGTH, correct_recent_error, recent_error

START = date(2025, 2, 3)
DAYS = 30


def tables(bias: np.ndarray) -> tuple[pl.DataFrame, pl.DataFrame]:
    hours = [datetime(2025, 2, 2, 23, tzinfo=UTC) + timedelta(hours=h) for h in range(24 * DAYS)]
    base = pl.DataFrame(
        {
            "zone": "peninsula",
            "ts": pl.Series(hours, dtype=pl.Datetime("us", "UTC")),
            "day": [START + timedelta(days=i // 24) for i in range(24 * DAYS)],
            "hour": pl.Series([i % 24 for i in range(24 * DAYS)], dtype=pl.Int32),
        }
    )
    forecasts = base.with_columns(pl.lit(1000.0).alias("q0.5"))
    actuals = base.select("zone", "ts", target=pl.Series(1000 * (1 + np.repeat(bias, 24))))
    return forecasts, actuals


def test_a_lasting_bias_is_partly_removed() -> None:
    forecasts, actuals = tables(np.full(DAYS, 0.02))
    corrected = correct_recent_error(forecasts, actuals)
    assert corrected["q0.5"][-1] == pytest.approx(1000 * (1 + STRENGTH * 0.02))
    assert corrected["q0.5"][0] == 1000


def test_the_correction_is_limited() -> None:
    forecasts, actuals = tables(np.full(DAYS, 0.5))
    corrected = correct_recent_error(forecasts, actuals)
    assert corrected["q0.5"].max() == pytest.approx(1000 * (1 + STRENGTH * LIMIT))


@given(day=st.integers(3, DAYS - 1), lead=st.integers(1, 3))
def test_errors_unknown_at_issue_time_change_nothing(day: int, lead: int) -> None:
    rng = np.random.default_rng(day)
    errors = rng.normal(0, 0.02, (DAYS, 24))
    altered = errors.copy()
    altered[max(0, day - lead) :] = 9.0
    before, after = recent_error(errors, lead), recent_error(altered, lead)
    np.testing.assert_array_equal(before[day], after[day])


def test_unknown_outcomes_are_ignored() -> None:
    errors = np.full((10, 24), 0.01)
    errors[4] = np.nan
    np.testing.assert_allclose(recent_error(errors, 1)[-1], 0.01)
