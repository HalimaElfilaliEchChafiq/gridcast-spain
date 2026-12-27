"""The shortcut for held-out forecasts gives the same answer as a refit."""

from datetime import date

import numpy as np
import polars as pl
import pytest

from gridcast.models.linear import SplineRidge
from tests.unit.test_backtest import features  # noqa: F401 - shared fixture


def test_leaving_a_block_out_equals_training_without_it(features) -> None:  # noqa: F811
    table = features.filter(pl.col("zone") == "ceuta", pl.col("day") < date(2025, 2, 1))
    table = table.drop_nulls("target").sort("ts")
    blocks = pl.Series((np.arange(table.height) >= table.height // 2).astype(int))
    spoiled = table.with_columns(
        target=pl.when(blocks == 1).then(pl.col("target") * 3).otherwise(pl.col("target"))
    )
    answers = SplineRidge().fit_held_out(table, blocks)
    others = SplineRidge().fit_held_out(spoiled, blocks)
    second = blocks.to_numpy() == 1
    assert others[second] == pytest.approx(answers[second])
    assert not np.allclose(others[~second], answers[~second])


def test_rows_without_an_outcome_teach_nothing(features) -> None:  # noqa: F811
    table = features.filter(pl.col("zone") == "ceuta").sort("ts")
    known = table.with_columns(
        target=pl.when(pl.col("day") < date(2025, 1, 1)).then(pl.col("target"))
    )
    model = SplineRidge()
    answers = model.fit_held_out(known, known["day"].dt.month())
    assert np.isnan(answers[known["target"].is_null().to_numpy()]).all()
    assert np.isfinite(model.predict(table.tail(24))).all()
