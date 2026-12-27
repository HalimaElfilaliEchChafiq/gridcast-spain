"""Turns backtest results into the compact tables that the API reads."""

from collections.abc import Mapping
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from gridcast.backtest.dataset import load_zone_weather
from gridcast.backtest.metrics import QUANTILE_COLUMNS
from gridcast.backtest.protocol import Period, training_window
from gridcast.backtest.score import compare, score
from gridcast.data.abnormal import mask_expression
from gridcast.data.contracts import drop_frozen_values
from gridcast.data.store import Store
from gridcast.features.build import TARGET, past_weather
from gridcast.models.tabular import GradientBoosting
from gridcast.serving.repository import (
    FINAL_MODEL,
    NAIVE_MODEL,
    NORMAL_REACH_DAYS,
    PUBLISH_FORMAT,
    PUBLISH_MARKER,
)
from gridcast.timeutil import date_range, expected_hours
from gridcast.zones import ZONES

SIGNIFICANCE = 0.05
YEAR_DAYS = 365
NORMALS_SCHEMA = {
    "day_of_year": pl.Int16, "weekday": pl.Int8, "normal": pl.Float64, "zone": pl.String,
}  # fmt: skip
MIN_COVERAGE = 0.98
OPERATOR = "operator"
MODEL_CARDS: Mapping[str, tuple[str, str]] = {
    FINAL_MODEL: ("GridCast ensemble", "weighted combination"),
    "ensemble_cpu": ("GridCast, processor only", "weighted combination"),
    OPERATOR: ("Grid operator", "revised during the day itself"),
    NAIVE_MODEL: ("Same hour last week", "simple guess"),
    "seasonal_naive_day": ("Newest complete day", "simple guess"),
    "mstl": ("MSTL", "statistical"),
    "ets": ("AutoETS", "statistical"),
    "ridge": ("Ridge regression", "linear"),
    "random_forest": ("Random forest", "trees"),
    "lightgbm": ("LightGBM", "boosted trees"),
    "lightgbm_zone": ("LightGBM per system", "boosted trees"),
    "catboost": ("CatBoost", "boosted trees"),
    "linear_trees": ("Ridge + LightGBM", "combined model"),
    "hybrid": ("Chronos-2 + ridge + LightGBM", "combined model"),
    "hybrid_zone": ("Chronos-2 + ridge + LightGBM per system", "combined model"),
    "gru": ("GRU", "neural network"),
    "nhits": ("N-HiTS", "neural network"),
    "tft": ("Temporal Fusion Transformer", "neural network"),
    "chronos2": ("Chronos-2", "pretrained model"),
    "chronos2_tuned": ("Chronos-2, tuned on Spain", "pretrained model"),
    "timesfm25": ("TimesFM 2.5", "pretrained model"),
    "tirex2": ("TiRex-2", "pretrained model"),
}


def on_common_hours(
    forecasts: Mapping[str, pl.DataFrame], actuals: pl.DataFrame, period: Period
) -> dict[str, pl.DataFrame]:
    """Keep the hours that every model of a zone has forecast, so that scores are comparable.

    A model that misses more than a few hours of the period in a zone is left out there, instead of
    shortening the comparison for the others.
    """
    known = actuals.drop_nulls(TARGET).filter(
        pl.col("day").is_between(period.start, period.end, closed="left")
    )
    expected = known.group_by("zone").agg(expected=pl.len())
    kept = {}
    for name, table in forecasts.items():
        valid = table.filter(pl.col("q0.5").is_not_null() & pl.col("q0.5").is_not_nan())
        covered = (
            valid.join(known, on=["zone", "ts"], how="semi")
            .group_by("zone")
            .len()
            .join(expected, on="zone")
            .filter(pl.col("len") >= MIN_COVERAGE * pl.col("expected"))
        )
        kept[name] = valid.join(covered, on="zone", how="semi")
    zones = {name: set(table["zone"].unique()) for name, table in kept.items()}
    shared = known.select("zone", "ts")
    for name, table in kept.items():
        other = ~pl.col("zone").is_in(list(zones[name]))
        shared = pl.concat(
            [shared.filter(other), shared.join(table, on=["zone", "ts"], how="semi")]
        )
    return {
        name: table.join(shared, on=["zone", "ts"], how="semi")
        for name, table in kept.items()
        if zones[name]
    }


def _against(
    table: pl.DataFrame, final: pl.DataFrame, actuals: pl.DataFrame, period: Period
) -> pl.DataFrame:
    """Say per zone whether a model is better or worse than the ensemble beyond chance."""
    if table is final:
        return pl.DataFrame(schema={"zone": pl.String, "against_ensemble": pl.String})
    return compare(table, final, actuals, period).select(
        "zone",
        against_ensemble=pl.when(pl.col("p_value") >= SIGNIFICANCE)
        .then(pl.lit("unclear"))
        .when(pl.col("statistic") < 0)
        .then(pl.lit("better"))
        .otherwise(pl.lit("worse")),
    )


def score_table(
    forecasts: Mapping[str, pl.DataFrame], actuals: pl.DataFrame, period: Period
) -> pl.DataFrame:
    """Score every model in every zone; test it against last week's value and the ensemble."""
    forecasts = on_common_hours(forecasts, actuals, period)
    naive, final = forecasts[NAIVE_MODEL], forecasts[FINAL_MODEL]
    parts = []
    for name, table in forecasts.items():
        scored = score(table, actuals, period)
        if scored.is_empty():
            continue
        for column in ("crps", "coverage_80", "coverage_95"):
            if column not in scored.columns:
                scored = scored.with_columns(pl.lit(None, pl.Float64).alias(column))
        if name == NAIVE_MODEL:
            scored = scored.with_columns(better_than_naive=pl.lit(None, pl.Boolean))
        else:
            tested = compare(table, naive, actuals, period).select(
                "zone",
                better_than_naive=(pl.col("p_value") < SIGNIFICANCE) & (pl.col("statistic") < 0),
            )
            scored = scored.join(tested, on="zone", how="left")
        scored = scored.join(_against(table, final, actuals, period), on="zone", how="left")
        label, family = MODEL_CARDS[name]
        parts.append(
            scored.select(
                "zone", "hours", "mae", "rmse", "mape", "smape", "mase", "crps", "coverage_80",
                "coverage_95", "better_than_naive", "against_ensemble", model=pl.lit(name),
                label=pl.lit(label), family=pl.lit(family),
            )
        )  # fmt: skip
    return pl.concat(parts)


def _forecast_table(name: str, table: pl.DataFrame) -> pl.DataFrame:
    missing = [c for c in QUANTILE_COLUMNS if c not in table.columns]
    return table.with_columns(pl.lit(None, pl.Float64).alias(c) for c in missing).select(
        "zone", "ts", "day", pl.col("hour").cast(pl.Int8),
        *(pl.col(c).cast(pl.Float32) for c in QUANTILE_COLUMNS), model=pl.lit(name),
    )  # fmt: skip


def hours_table(root: Path, naive: pl.DataFrame, first: date, last: date) -> pl.DataFrame:
    """Return actual demand, the operator's forecast, temperature and the simple guess."""
    store = Store(root)
    parts = []
    for zone in ZONES.values():
        rows = naive.filter(
            pl.col("zone") == zone.key, pl.col("day").is_between(first, last)
        ).select("zone", "ts", "day", hour=pl.col("hour").cast(pl.Int64), naive="q0.5")
        if rows.is_empty():
            continue
        actual = drop_frozen_values(store.read_series("demand", zone.key)).select(
            "ts", actual="value"
        )
        try:
            operator = store.read_series("operator_forecast", zone.key).select(
                "ts", operator="value"
            )
        except FileNotFoundError:
            operator = actual.clear().rename({"actual": "operator"})
        grid = past_weather(load_zone_weather(store, zone.key), zone, first, last)
        day = (rows["day"] - first).dt.total_days().to_numpy()
        rows = rows.with_columns(
            temperature=pl.Series(grid.values[day, rows["hour"].to_numpy()]).fill_nan(None)
        )
        parts.append(
            rows.drop("day", "hour")
            .join(actual, on="ts", how="left")
            .join(operator, on="ts", how="left")
        )
    return pl.concat(parts).with_columns(
        pl.col("actual", "operator", "temperature", "naive").cast(pl.Float32)
    )


def normals_table(root: Path, before: date) -> pl.DataFrame:
    """Return the typical demand per day of the year and weekday, from the three latest years.

    Only days before ``before`` count, and a slow drift in the level is not corrected: "normal"
    means what this season looked like recently. A system with less than a year of history has no
    seasonal normal and is left out.
    """
    store = Store(root)
    parts = [pl.DataFrame(schema=NORMALS_SCHEMA)]
    reach = np.arange(-NORMAL_REACH_DAYS, NORMAL_REACH_DAYS + 1)
    for zone in ZONES.values():
        try:
            series = store.read_series("demand", zone.key)
        except FileNotFoundError:
            continue
        local = pl.col("ts").dt.convert_time_zone(zone.timezone).dt.date()
        daily = (
            series.filter(~mask_expression(zone.key))
            .group_by(day=local)
            .agg(pl.col("value").mean())
            .filter(pl.col("day") < before)
            .filter(pl.col("day") >= before - timedelta(days=3 * YEAR_DAYS))
            .with_columns(
                weekday=pl.col("day").dt.weekday() - 1, of_year=pl.col("day").dt.ordinal_day()
            )
        )
        oldest = daily["day"].min()
        if not isinstance(oldest, date) or (before - oldest).days < YEAR_DAYS:
            continue
        shifts = pl.DataFrame({"shift": reach}, schema={"shift": pl.Int16})
        spread = daily.join(shifts, how="cross").with_columns(
            day_of_year=(pl.col("of_year") + pl.col("shift") - 1) % 366 + 1
        )
        smooth = spread.group_by("day_of_year", "weekday").agg(normal=pl.col("value").median())
        overall = daily["value"].median()
        grid = pl.DataFrame({"day_of_year": range(1, 367)}).join(
            pl.DataFrame({"weekday": range(7)}), how="cross"
        )
        parts.append(
            grid.with_columns(pl.col("day_of_year").cast(pl.Int16), pl.col("weekday").cast(pl.Int8))
            .join(
                smooth.with_columns(
                    pl.col("day_of_year").cast(pl.Int16), pl.col("weekday").cast(pl.Int8)
                ),
                on=["day_of_year", "weekday"],
                how="left",
            )
            .with_columns(pl.col("normal").fill_null(overall), zone=pl.lit(zone.key))
            .select(*NORMALS_SCHEMA)
        )
    return pl.concat(parts)


def quality_table(root: Path) -> pl.DataFrame:
    """Return the hours received per finished local day, marking clock changes and gaps."""
    store = Store(root)
    parts = []
    for zone in ZONES.values():
        try:
            series = drop_frozen_values(store.read_series("demand", zone.key))
        except FileNotFoundError:
            continue
        local = pl.col("ts").dt.convert_time_zone(zone.timezone).dt.date()
        counted = series.group_by(day=local).agg(
            hours=pl.len(), abnormal=mask_expression(zone.key).any()
        )
        counted = counted.filter(pl.col("day") < datetime.now(zone.tz).date())
        first, last = counted["day"].min(), counted["day"].max()
        if not isinstance(first, date) or not isinstance(last, date):
            continue
        days = date_range(first, last + timedelta(days=1))
        frame = pl.DataFrame(
            {"day": days, "expected": [expected_hours(d, zone.tz) for d in days]}
        ).join(counted, on="day", how="left")
        parts.append(
            frame.select(
                "day",
                pl.col("hours").fill_null(0).cast(pl.Int32),
                pl.col("expected").cast(pl.Int32),
                status=pl.when(pl.col("abnormal"))
                .then(pl.lit("abnormal"))
                .when(pl.col("hours").fill_null(0) != pl.col("expected"))
                .then(pl.lit("incomplete"))
                .when(pl.col("expected") == 23)  # noqa: PLR2004 - spring clock change
                .then(pl.lit("short"))
                .when(pl.col("expected") == 25)  # noqa: PLR2004 - autumn clock change
                .then(pl.lit("long"))
                .otherwise(pl.lit("complete")),
                zone=pl.lit(zone.key),
            )
        )
    return pl.concat(parts)


def publish(
    root: Path,
    forecasts: Mapping[str, pl.DataFrame],
    features: pl.DataFrame,
    period: Period,
    scenario_model: GradientBoosting,
) -> Path:
    """Write everything the dashboard shows into ``<data>/app``.

    ``forecasts`` holds one table per model, with quantiles for the final one. The scenario model
    learns only from days before the period, like every other model.
    """
    target = root / "app"
    target.mkdir(parents=True, exist_ok=True)
    final = forecasts[FINAL_MODEL]
    first, last = final["day"].min(), final["day"].max()
    if not isinstance(first, date) or not isinstance(last, date):
        raise RuntimeError("There is no final forecast to publish")
    # A frozen meter is not a measurement, so no model is scored on it.
    actuals = drop_frozen_values(features.select("zone", "ts", "day", TARGET), TARGET)
    within = pl.col("day").is_between(first, last)
    known = {n: t for n, t in forecasts.items() if n != OPERATOR}
    common = on_common_hours(forecasts, actuals, period)[FINAL_MODEL]
    hours = hours_table(root, forecasts[NAIVE_MODEL], first, last)
    tables = {
        "forecasts": pl.concat(
            _forecast_table(name, table.filter(within)) for name, table in known.items()
        ),
        "hours": hours.join(
            common.select("zone", "ts", scored=pl.lit(True)), on=["zone", "ts"], how="left"
        ).with_columns(pl.col("scored").fill_null(False)),
        "scores": score_table(forecasts, actuals, period),
        "normals": normals_table(root, first),
        "quality": quality_table(root),
        "scenario_rows": features.filter(within).drop(TARGET),
    }
    scenario_model.fit(training_window(features, first))
    if scenario_model.booster is None:
        raise RuntimeError("The scenario model was not trained")
    scenario_model.booster.save_model(str(target / "scenario_model.txt"))
    for name, table in tables.items():
        partial = target / f"{name}.tmp"
        table.write_parquet(partial, compression="zstd")
        partial.replace(target / f"{name}.parquet")
    # Written last: running services read the tables again when this file changes.
    (target / PUBLISH_MARKER).write_text(f"{last} {PUBLISH_FORMAT}", encoding="utf-8")
    return target
