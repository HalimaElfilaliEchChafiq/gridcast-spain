"""What the command line and the scheduler run: download, forecast, publish."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import polars as pl
import structlog

from gridcast.backtest.dataset import build_dataset, newest_complete_day
from gridcast.backtest.pipeline import (
    FINAL_MODEL,
    baselines,
    combine,
    run_tabular_models,
    store_forecasts,
    stored_forecasts,
)  # fmt: skip
from gridcast.backtest.protocol import Period
from gridcast.data.pipeline import update_curves, update_weather
from gridcast.data.store import Store
from gridcast.models.tabular import GradientBoosting
from gridcast.serving.publish import OPERATOR, publish
from gridcast.settings import Settings
from gridcast.zones import ZONES

log = structlog.get_logger()

HISTORY_START = date(2018, 1, 1)
OPERATOR_START = date(2024, 1, 1)
WARM_UP_DAYS = 181
FOLD_ANCHOR_DAYS = 28
REFRESH_DAYS = 10
EVALUATION_DAYS = 365
CPU_MEMBERS = ("ridge", "lightgbm", "lightgbm_zone")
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
    return Scope(first, 2 * EVALUATION_DAYS, EVALUATION_DAYS, CPU_MEMBERS)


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

    period = Period(_anchored(last_day, full_scope().replay_days), last_day + timedelta(days=1))
    run_sequence_models(settings.data_dir, period, names or tuple(SEQUENCE))


def is_published(settings: Settings) -> bool:
    """Tell whether the dashboard already has something to show."""
    return (settings.data_dir / "app" / "forecasts.parquet").exists()


def forecast_and_publish(settings: Settings, scope: Scope, last_day: date | None = None) -> None:
    """Replay the past, forecast up to ``last_day`` and write the tables of the dashboard.

    Models that were backtested on a GPU take part as long as their forecasts reach the last day;
    otherwise the processor-only models form the ensemble.
    """
    root = settings.data_dir
    last = last_day or newest_complete_day(root) + timedelta(days=2)
    zones = Store(root).zones("demand")
    features = build_dataset(root, scope.first_day, last + timedelta(days=1), zones=zones)
    period = Period(_anchored(last, scope.replay_days), last + timedelta(days=1))
    run_tabular_models(root, features, period, scope.members)
    tables = {k: v for k, v in stored_forecasts(root).items() if k != FINAL_MODEL}
    members = {k: v for k, v in tables.items() if v["day"].max() == last}
    final, weights = combine(members, features)
    store_forecasts(root, FINAL_MODEL, final)
    Store(root).write_table("ensemble_weights", weights)
    shown = Period(last - timedelta(days=scope.evaluation_days - 1), last + timedelta(days=1))
    within = pl.col("day").is_between(shown.start, shown.end, closed="left")
    everything = {
        FINAL_MODEL: final, **tables, **baselines(features, period), **operator_table(settings),
    }  # fmt: skip
    everything = {name: table.filter(within) for name, table in everything.items()}
    publish(root, everything, features, shown, GradientBoosting())
    log.info("published", first=str(shown.start), last=str(last), members=list(members))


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
    """Run the daily job: newest data in, tomorrow's forecast out."""
    today = datetime.now(ZONES["peninsula"].tz).date()
    download(settings, today - timedelta(days=REFRESH_DAYS), today)
    forecast_and_publish(settings, scope, today + timedelta(days=1))
