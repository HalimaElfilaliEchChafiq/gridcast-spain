"""Rules that keep a replay honest: fresh checkpoints, common hours, consistent scenarios."""

from datetime import UTC, date, datetime, timedelta
from multiprocessing.context import BaseContext

import numpy as np
import polars as pl
import pytest
from pandera.errors import SchemaError, SchemaErrors

from gridcast.backtest import dataset
from gridcast.backtest.protocol import Period
from gridcast.backtest.run import run_tabular
from gridcast.data.contracts import demand_contract, drop_frozen_values
from gridcast.data.curves import CurveServiceError, parse_payload
from gridcast.features.build import TARGET, build_features, expected_change, zone_weather
from gridcast.serving.publish import NAIVE_MODEL, OPERATOR, on_common_hours
from gridcast.serving.scenario import change_inputs
from gridcast.zones import ZONES
from tests.unit.test_leakage import make_demand, make_weather

PERIOD = Period(date(2025, 3, 1), date(2025, 3, 15))


def history(first: date) -> pl.DataFrame:
    start = datetime(first.year, first.month, first.day, tzinfo=UTC)
    end = datetime(2025, 3, 15, tzinfo=UTC)
    ts = pl.datetime_range(start, end, "1h", closed="left", time_unit="us", eager=True)
    return pl.DataFrame({"ts": ts}).select(
        "ts", zone=pl.lit("ceuta"), day=pl.col("ts").dt.date(),
        hour=pl.col("ts").dt.hour().cast(pl.Int32), lead=pl.lit(1, pl.Int32),
        **{TARGET: pl.int_range(pl.len()).cast(pl.Float64) + 100},
    )  # fmt: skip


class Average:
    """Predicts the mean of what it was trained on and counts its fits."""

    fits = 0

    def __init__(self, scale: float = 1.0) -> None:
        self.scale = scale

    def __repr__(self) -> str:
        return f"Average({self.scale})"

    def fit(self, train: pl.DataFrame) -> "Average":
        Average.fits += 1
        self.value = float(np.mean(train[TARGET].to_numpy())) * self.scale
        return self

    def predict(self, rows: pl.DataFrame) -> np.ndarray:
        return np.full(len(rows), self.value)


def test_a_fold_runs_again_only_when_its_data_or_settings_change(tmp_path) -> None:
    def replay(table: pl.DataFrame, scale: float = 1.0) -> tuple[pl.DataFrame, int]:
        before = Average.fits
        result = run_tabular("average", lambda: Average(scale), table, PERIOD, tmp_path)
        return result, Average.fits - before

    long, short = history(date(2024, 1, 1)), history(date(2025, 1, 1))
    first, fits = replay(short)
    assert fits == 2
    again, fits = replay(short)
    assert fits == 0
    assert again.equals(first)
    # The sample option and the full option share a folder but not a history.
    full, fits = replay(long)
    assert fits == 2
    assert not full.equals(first)
    assert replay(short, scale=2.0)[1] == 2
    late = short.with_columns(
        pl.when(pl.col("day") == date(2025, 3, 9)).then(1.0).otherwise(TARGET).alias(TARGET)
    )
    assert replay(late)[1] == 1


def test_models_are_scored_on_the_hours_they_all_cover() -> None:
    actuals = history(date(2025, 3, 1)).select("zone", "ts", "day", TARGET)
    table = actuals.select("zone", "ts", "day", pl.col(TARGET).alias("q0.5"))
    models = {
        NAIVE_MODEL: table,
        OPERATOR: table.slice(3),
        "ridge": table.with_columns(pl.col("q0.5").replace(100.0 + 200, None)),
        "short": table.head(24),
    }
    shared = on_common_hours(models, actuals, PERIOD)
    assert set(shared) == {NAIVE_MODEL, OPERATOR, "ridge"}
    assert {len(t) for t in shared.values()} == {len(table) - 4}


def test_a_scenario_changes_the_derived_columns_too() -> None:
    zone = ZONES["ceuta"]
    weather = zone_weather(make_weather("ceuta"), zone)
    rows = build_features("ceuta", make_demand(), weather, [date(2025, 2, 12)])
    warmer = change_inputs(rows, 3.0, holiday=False)
    assert not warmer["expected_change"].equals(rows["expected_change"])
    assert warmer["expected_change"].equals(warmer.select(expected_change())["recent_bias"])
    unchanged = change_inputs(rows, 0.0, holiday=False)
    np.testing.assert_allclose(unchanged["expected_change"], rows["expected_change"])


def test_a_forecast_seven_days_ahead_has_weather_for_the_whole_day() -> None:
    weather = zone_weather(make_weather("ceuta"), ZONES["ceuta"])
    day = date(2025, 2, 12)
    rows = build_features("ceuta", make_demand(), weather, [day], lead=7)
    assert rows["temperature_2m"].null_count() == 0
    known = weather.filter(pl.col("lead_days") == 7).select(
        ts=pl.col("ts") + timedelta(days=1), before="temperature_2m"
    )
    evening = rows.join(known, on="ts").filter(pl.col("hour") >= 12)
    assert (evening["temperature_2m"] == evening["before"]).all()


@pytest.mark.parametrize(("zone", "value"), [("el_hierro", 30_000.0), ("national", 90_000.0)])
def test_demand_outside_the_range_of_its_system_is_refused(zone: str, value: float) -> None:
    table = pl.DataFrame(
        {"ts": [datetime(2025, 1, 1, tzinfo=UTC)], "value": [value], "samples": [12]},
        schema_overrides={"ts": pl.Datetime("us", "UTC"), "samples": pl.Int32},
    )
    with pytest.raises((SchemaError, SchemaErrors)):
        demand_contract(zone).validate(table)


@pytest.mark.parametrize("text", ["null({not json});", 'null({"values": [{"dem": 1}]});', "oops"])
def test_an_unreadable_answer_is_a_service_error(text: str) -> None:
    with pytest.raises(CurveServiceError):
        parse_payload(text, "dem")


def test_a_frozen_meter_counts_as_missing() -> None:
    first = datetime(2026, 7, 7, tzinfo=UTC)
    ts = pl.datetime_range(first, first + timedelta(hours=11), "1h", eager=True)
    values = [30.0, 31.0, 27.4, 27.4, 27.4, 27.4, 29.0, 28.0, 28.0, 28.0, None, 33.0]
    one = pl.DataFrame({"ts": ts, "value": values})
    kept = drop_frozen_values(one)["value"].to_list()
    assert kept == [30.0, 31.0, 29.0, 28.0, 28.0, 28.0, None, 33.0]
    both = pl.concat([one.with_columns(zone=pl.lit(z)) for z in ("ceuta", "melilla")])
    assert drop_frozen_values(both)["value"].to_list() == kept * 2


def test_equal_values_with_a_gap_between_them_are_not_frozen() -> None:
    hours = [0, 1, 2, 5, 6]
    frame = pl.DataFrame(
        {"ts": [datetime(2026, 7, 7, h, tzinfo=UTC) for h in hours], "value": 28.0}
    )
    assert drop_frozen_values(frame).height == len(hours)


def test_workers_never_copy_a_process_with_threads(monkeypatch, tmp_path) -> None:
    used: list[str] = []

    class Pool:
        def __init__(self, _size: int, mp_context: BaseContext) -> None:
            used.append(mp_context.get_start_method())
            raise InterruptedError

    monkeypatch.setattr(dataset, "ProcessPoolExecutor", Pool)
    with pytest.raises(InterruptedError):
        dataset.build_dataset(tmp_path, date(2026, 1, 1), date(2026, 1, 2), zones=["ceuta"])
    assert used == ["spawn"]
