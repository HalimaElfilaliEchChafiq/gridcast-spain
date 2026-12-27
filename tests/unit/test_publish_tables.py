"""The seasonal normal needs a whole year of history."""

from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from gridcast.data.store import Store
from gridcast.serving.publish import NORMALS_SCHEMA, normals_table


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
