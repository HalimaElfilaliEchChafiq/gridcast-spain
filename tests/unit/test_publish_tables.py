"""The published tables: seasonal normals and the comparison of the models."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from gridcast.backtest.pipeline import FINAL_MODEL
from gridcast.backtest.protocol import Period
from gridcast.data.store import Store
from gridcast.features.build import TARGET
from gridcast.serving.publish import NORMALS_SCHEMA, normals_table, score_table


def _store(root: Path, first: datetime) -> date:
    ts = pl.datetime_range(first, datetime(2025, 3, 1, tzinfo=UTC), "1h", eager=True)
    weekend = ts.dt.convert_time_zone("Europe/Madrid").dt.weekday().to_numpy() > 5
    Store(root).write_series(
        "demand", "national", pl.DataFrame({"ts": ts, "value": np.where(weekend, 20e3, 30e3)})
    )
    return date(2025, 2, 27)


def test_a_short_history_has_no_seasonal_normal(tmp_path: Path) -> None:
    table = normals_table(tmp_path, _store(tmp_path, datetime(2024, 11, 1, tzinfo=UTC)))
    assert table.is_empty()
    assert table.schema == pl.Schema(NORMALS_SCHEMA)


def test_the_normal_of_a_sunday_is_a_sunday(tmp_path: Path) -> None:
    table = normals_table(tmp_path, _store(tmp_path, datetime(2024, 1, 1, tzinfo=UTC)))
    assert table.height == 366 * 7
    means = dict(table.group_by("weekday").agg(pl.col("normal").median()).iter_rows())
    assert means[6] == pytest.approx(20e3)
    assert means[2] == pytest.approx(30e3)


def test_models_are_compared_with_the_published_forecast() -> None:
    start = date(2025, 3, 1)
    ts = pl.datetime_range(
        datetime(2024, 2, 20, tzinfo=UTC), datetime(2025, 4, 30, tzinfo=UTC), "1h", eager=True
    )
    rng = np.random.default_rng(3)
    demand = 1000 + 200 * np.sin(np.arange(len(ts)) / 7)
    actuals = pl.DataFrame({"ts": ts, "zone": "peninsula", "day": ts.dt.date(), TARGET: demand})

    def forecast(noise: float) -> pl.DataFrame:
        values = demand + rng.normal(0, noise, len(ts))
        return actuals.drop(TARGET).with_columns(pl.Series("q0.5", values))

    table = score_table(
        {
            FINAL_MODEL: forecast(20),
            "seasonal_naive_week": forecast(60),
            "ridge": forecast(20),
            "operator": forecast(5),
        },
        actuals,
        Period(start, start + timedelta(days=50)),
    )
    verdicts = dict(table.select("model", "against_ensemble").iter_rows())
    assert verdicts == {
        FINAL_MODEL: None,
        "seasonal_naive_week": "worse",
        "ridge": "unclear",
        "operator": "better",
    }
