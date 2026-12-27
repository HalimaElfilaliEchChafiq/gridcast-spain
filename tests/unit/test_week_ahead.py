"""Daily averages and scores of the week-ahead task."""

from datetime import UTC, date, datetime, timedelta

import polars as pl
import pytest

from gridcast.backtest.week_ahead import ISSUE_WEEKDAY, daily_mean, score_week_ahead


def test_a_day_with_a_missing_hour_has_no_daily_mean() -> None:
    start = datetime(2025, 1, 6, tzinfo=UTC)
    hours = [start + timedelta(hours=h) for h in range(48)]
    values = [10.0] * 24 + [20.0] * 23 + [None]
    table = pl.DataFrame(
        {"zone": "ceuta", "ts": hours, "day": [h.date() for h in hours], "value": values}
    )
    result = daily_mean(table, "value")
    assert result.rows() == [("ceuta", date(2025, 1, 6), 10.0)]


def test_scores_compare_with_the_same_day_last_week() -> None:
    table = pl.DataFrame(
        {"zone": ["ceuta"] * 2, "actual": [100.0, 200.0], "forecast": [101.0, 198.0],
         "naive": [110.0, 180.0]}
    )  # fmt: skip
    row = score_week_ahead(table).row(0, named=True)
    assert row["mape"] == pytest.approx(1.0)
    assert row["naive_mape"] == pytest.approx(10.0)
    assert row["mae_ratio"] == pytest.approx(3 / 30)


def test_forecasts_are_issued_on_mondays() -> None:
    assert date(2025, 1, 6).weekday() == ISSUE_WEEKDAY
