"""What the command line and the scheduler run: download, forecast, publish."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl
import structlog

from gridcast.backtest.dataset import build_dataset, newest_complete_day
from gridcast.backtest.pipeline import (
    FINAL_MODEL,
    PRETRAINED_SOURCE,
    TABULAR,
    baselines,
    combine,
    newest_forecast,
    run_tabular_models,
    store_forecasts,
    stored_forecasts,
)  # fmt: skip
from gridcast.backtest.protocol import Period
from gridcast.backtest.week_ahead import run_week_ahead, score_week_ahead
from gridcast.data.pipeline import update_curves, update_weather
from gridcast.data.store import Store
from gridcast.models import ensemble, intervals
from gridcast.models.tabular import GradientBoosting
from gridcast.serving.publish import OPERATOR, publish
from gridcast.serving.repository import PUBLISH_MARKER
from gridcast.settings import Settings
from gridcast.zones import ZONES

log = structlog.get_logger()

HISTORY_START = date(2018, 1, 1)
OPERATOR_START = date(2024, 1, 1)
WARM_UP_DAYS = 181
FOLD_ANCHOR_DAYS = 28
REFRESH_DAYS = 10
EVALUATION_DAYS = 365
# Before the scored year: the past that the weights and the intervals of its first day look at.
RUN_IN_DAYS = ensemble.WINDOW_DAYS + intervals.WINDOW_DAYS + 5
# Chosen on the validation year. The first group needs the forecasts of `gridcast train`.
BEST_MEMBERS = ("hybrid", "hybrid_zone", "chronos2_tuned", "nhits")
CPU_MEMBERS = ("ridge", "lightgbm_zone", "linear_trees")
CPU_MODEL = "ensemble_cpu"
COMPARED = ("random_forest", "lightgbm", "catboost")
SAMPLE_MEMBERS = ("ridge", "lightgbm")
SAMPLE_DAYS = 100
SAMPLE_BACKTEST_DAYS = 50
SAMPLE_EVALUATION_DAYS = 21


@dataclass(frozen=True, slots=True)
class Scope:
    """How much history to learn from and how many days to replay."""

    first_day: date
    replay_days: int
    evaluation_days: int
    members: Sequence[str]


def full_scope() -> Scope:
    """Return the scope behind the published results."""
    first = HISTORY_START + timedelta(days=WARM_UP_DAYS)
    return Scope(first, RUN_IN_DAYS + EVALUATION_DAYS, EVALUATION_DAYS, CPU_MEMBERS)


def sample_scope(today: date) -> Scope:
    """Return a small scope that runs in minutes on any laptop."""
    first = today - timedelta(days=SAMPLE_DAYS - 8)
    return Scope(first, SAMPLE_BACKTEST_DAYS, SAMPLE_EVALUATION_DAYS, SAMPLE_MEMBERS)


def current_scope(settings: Settings, today: date) -> Scope:
    """Return the full scope when the whole history is stored, the sample scope otherwise."""
    stored = Store(settings.data_dir).read_series("demand", "national")["ts"].min()
    has_history = isinstance(stored, datetime) and stored.date() < OPERATOR_START
    return full_scope() if has_history else sample_scope(today)


def download(settings: Settings, start: date, today: date) -> None:
    """Download demand, the operator's forecast and weather, including tomorrow's forecast."""
    tomorrow = today + timedelta(days=1)
    zones = list(ZONES)
    update_curves(settings, "demand", zones, start, tomorrow)
    update_curves(settings, "operator_forecast", zones, max(start, OPERATOR_START), tomorrow)
    update_weather(settings, start, tomorrow + timedelta(days=1))


def _anchored(last: date, days: int) -> date:
    """Return a first day that moves in steps, so that finished folds stay valid for weeks."""
    first = last.toordinal() - days + 1
    return date.fromordinal(first - first % FOLD_ANCHOR_DAYS)


def train(settings: Settings, last_day: date, names: Sequence[str]) -> None:
    """Backtest the neural and pretrained models up to ``last_day``; needs the train extras."""
    from gridcast.backtest.sequence_plans import SEQUENCE, run_sequence_models  # noqa: PLC0415

    scope, end = full_scope(), last_day + timedelta(days=1)
    period = Period(_anchored(last_day, scope.replay_days), end)
    history = Period(_anchored(scope.first_day, 1), end)
    run_sequence_models(settings.data_dir, period, history, names or tuple(SEQUENCE))


def compare(settings: Settings, last_day: date, names: Sequence[str]) -> None:
    """Backtest the tabular models that only appear in the leaderboard, over the scored year."""
    end = last_day + timedelta(days=1)
    zones = Store(settings.data_dir).zones("demand")
    features = build_dataset(settings.data_dir, full_scope().first_day, end, zones=zones)
    period = Period(_anchored(last_day, EVALUATION_DAYS), end)
    run_tabular_models(settings.data_dir, features, period, names or COMPARED)


def last_forecast_day(settings: Settings) -> date:
    """Return tomorrow, seen from the newest complete day in the store."""
    return newest_complete_day(settings.data_dir) + timedelta(days=2)


def is_published(settings: Settings) -> bool:
    """Tell whether the dashboard already has something to show."""
    return newest_published_day(settings) is not None


def newest_published_day(settings: Settings) -> date | None:
    """Return the last day of the finished publication; the marker is written after the tables."""
    marker = settings.data_dir / "app" / PUBLISH_MARKER
    return date.fromisoformat(marker.read_text("utf-8").strip()) if marker.exists() else None


def choose_members(root: Path, scope: Scope, last_day: date) -> Sequence[str]:
    """Return the best ensemble when its pretrained parts reach the last day."""
    needed = {*PRETRAINED_SOURCE.values(), *(m for m in BEST_MEMBERS if m not in TABULAR)}
    ready = all(newest_forecast(root, name) == last_day for name in needed)
    if scope.members != CPU_MEMBERS:
        return scope.members
    if not ready:
        log.warning(
            "pretrained_forecasts_missing", last_day=str(last_day), used=list(CPU_MEMBERS),
            hint="run `gridcast train` first for the best ensemble",
        )  # fmt: skip
    return BEST_MEMBERS if ready else CPU_MEMBERS


def forecast_and_publish(settings: Settings, scope: Scope, last_day: date | None = None) -> None:
    """Replay the past, forecast up to ``last_day`` and write the tables of the dashboard.

    The best ensemble needs the pretrained models of ``gridcast train``. When their forecasts do
    not reach the last day, the models that run on any processor take over.
    """
    root = settings.data_dir
    last = last_day or last_forecast_day(settings)
    zones = Store(root).zones("demand")
    features = build_dataset(root, scope.first_day, last + timedelta(days=1), zones=zones)
    period = Period(_anchored(last, scope.replay_days), last + timedelta(days=1))
    chosen = choose_members(root, scope, last)
    run_tabular_models(root, features, period, [m for m in chosen if m in TABULAR])
    results = (FINAL_MODEL, CPU_MODEL)
    tables = {k: v for k, v in stored_forecasts(root).items() if k not in results}
    replayed = pl.col("day").is_between(period.start, period.end, closed="left")
    members = {name: tables[name].filter(replayed) for name in chosen}
    final, weights = combine(members, features)
    store_forecasts(root, FINAL_MODEL, final)
    Store(root).write_table("ensemble_weights", weights)
    if chosen == BEST_MEMBERS and set(CPU_MEMBERS) <= set(tables):
        # The version for computers without a graphics card, for comparison.
        smaller = {name: tables[name].filter(replayed) for name in CPU_MEMBERS}
        tables[CPU_MODEL] = combine(smaller, features)[0]
        store_forecasts(root, CPU_MODEL, tables[CPU_MODEL])
    shown = Period(last - timedelta(days=scope.evaluation_days - 1), last + timedelta(days=1))
    within = pl.col("day").is_between(shown.start, shown.end, closed="left")
    everything = {
        FINAL_MODEL: final, **tables, **baselines(features, period), **operator_table(settings),
    }  # fmt: skip
    everything = {name: table.filter(within) for name, table in everything.items()}
    publish(root, everything, features, shown, GradientBoosting())
    log.info("published", first=str(shown.start), last=str(last), members=list(members))


def _printed(table: pl.DataFrame) -> str:
    with pl.Config(tbl_rows=-1, tbl_cols=-1, float_precision=2, tbl_hide_dataframe_shape=True):
        return str(table)


def score_matrix(settings: Settings, metric: str) -> str:
    """Return the published scores as text: one row per model, one column per system."""
    table = pl.read_parquet(settings.data_dir / "app" / "scores.parquet")
    order = [zone for zone in ZONES if zone in set(table["zone"])]
    wide = table.pivot("zone", index="label", values=metric).select("label", *order)
    return _printed(wide.sort(order[0], nulls_last=True))


def week_ahead_scores(settings: Settings, last_day: date) -> str:
    """Replay the weekly forecasts of the last year and return their errors as text."""
    end = last_day + timedelta(days=1)
    period = Period(end - timedelta(days=EVALUATION_DAYS), end)
    table = run_week_ahead(settings.data_dir, full_scope().first_day, period)
    return _printed(score_week_ahead(table))


def operator_table(settings: Settings) -> dict[str, pl.DataFrame]:
    """Return the grid operator's published forecast in the format of a model."""
    store = Store(settings.data_dir)
    parts = []
    for zone in ZONES.values():
        try:
            series = store.read_series("operator_forecast", zone.key)
        except FileNotFoundError:
            continue
        local = pl.col("ts").dt.convert_time_zone(zone.timezone)
        parts.append(
            series.select(
                pl.lit(zone.key).alias("zone"), "ts", local.dt.date().alias("day"),
                local.dt.hour().cast(pl.Int32).alias("hour"), pl.col("value").alias("q0.5"),
            )
        )  # fmt: skip
    return {OPERATOR: pl.concat(parts)} if parts else {}


def refresh(settings: Settings, scope: Scope) -> None:
    """Run the daily job: newest data in, tomorrow's forecast out.

    The download starts ten days before the newest stored day, so a pause leaves no gap.
    """
    today = datetime.now(ZONES["peninsula"].tz).date()
    start = newest_complete_day(settings.data_dir) - timedelta(days=REFRESH_DAYS)
    download(settings, start, today)
    forecast_and_publish(settings, scope, today + timedelta(days=1))
