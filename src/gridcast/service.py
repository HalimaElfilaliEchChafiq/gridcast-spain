"""What the command line and the scheduler run: download, forecast, publish."""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl
import structlog
from filelock import FileLock, Timeout

from gridcast.backtest.ablation import (
    MEASURED_DELAY,
    download_measured_weather,
    perfect_weather,
)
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
from gridcast.data.curves import CurveClient, SourceUnavailableError
from gridcast.data.pipeline import update_curves, update_weather
from gridcast.data.store import Store
from gridcast.models import ensemble, intervals
from gridcast.models.tabular import GradientBoosting
from gridcast.serving.publish import OPERATOR, publish
from gridcast.serving.repository import published_day
from gridcast.settings import Settings
from gridcast.zones import OPERATOR_ZONES, ZONES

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
NAME_WIDTH = 8


@dataclass(frozen=True, slots=True)
class Scope:
    """How much history to learn from and how many days to replay."""

    first_day: date
    replay_days: int
    evaluation_days: int
    members: Sequence[str]


def today_in_spain() -> date:
    """Return the date in Madrid; a container usually runs on universal time."""
    return datetime.now(ZONES["peninsula"].tz).date()


@contextmanager
def only_writer(settings: Settings) -> Iterator[None]:
    """Let one process at a time change the data; a second one waits for its turn."""
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    lock = FileLock(settings.data_dir / "writing.lock")
    try:
        lock.acquire(timeout=0)
    except Timeout:
        log.info("waiting", reason="another gridcast process is writing to the same folder")
        lock.acquire()
    try:
        yield
    finally:
        lock.release()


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
    """Download demand, the operator's forecast and weather, including tomorrow's forecast.

    The operator's forecast is only a reference: without it, everything else still works.
    """
    tomorrow = today + timedelta(days=1)
    zones = list(ZONES)
    with only_writer(settings):
        check_source(settings)
        update_curves(settings, "demand", zones, start, tomorrow)
        try:
            update_curves(
                settings,
                "operator_forecast",
                list(OPERATOR_ZONES),
                max(start, OPERATOR_START),
                tomorrow,
            )
        except SourceUnavailableError as error:
            log.warning("operator_forecast_missing", error=str(error))
        update_weather(settings, start, tomorrow + timedelta(days=1))


def check_source(settings: Settings) -> None:
    """Fail within seconds when the grid operator cannot be reached."""
    client = CurveClient(settings.data_dir / "cache" / "curves", settings.curve_base_url)
    try:
        client.check(ZONES["national"])
    finally:
        client.close()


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
    return published_day(settings.data_dir / "app")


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
    with only_writer(settings):
        _forecast_and_publish(settings, scope, last_day)


def _forecast_and_publish(settings: Settings, scope: Scope, last_day: date | None) -> None:
    root = settings.data_dir
    last = last_day or last_forecast_day(settings)
    zones = Store(root).zones("demand")
    features = build_dataset(root, scope.first_day, last + timedelta(days=1), zones=zones)
    period = Period(_anchored(last, scope.replay_days), last + timedelta(days=1))
    chosen = choose_members(root, scope, last)
    # The smaller ensemble is always computed: it is the reference for computers without a card.
    needed = [name for name in TABULAR if name in {*chosen, *scope.members}]
    run_tabular_models(root, features, period, needed)
    results = (FINAL_MODEL, CPU_MODEL)
    tables = {k: v for k, v in stored_forecasts(root).items() if k not in results}
    replayed = pl.col("day").is_between(period.start, period.end, closed="left")
    members = {name: tables[name].filter(replayed) for name in chosen}
    final, weights = combine(members, features)
    store_forecasts(root, FINAL_MODEL, final)
    Store(root).write_table("ensemble_weights", weights)
    if chosen == BEST_MEMBERS:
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


def _text(value: object) -> str:
    if value is None:
        return "-"
    return f"{value:.2f}" if isinstance(value, float) else str(value)


def _printed(table: pl.DataFrame) -> str:
    """Return the table as lines of text, names on the left and numbers on the right."""
    rows = [table.columns, *([_text(v) for v in row] for row in table.rows())]
    widths = [max(map(len, column)) for column in zip(*rows, strict=True)]
    return "\n".join(
        "  ".join([row[0].ljust(widths[0]), *map(str.rjust, row[1:], widths[1:])]) for row in rows
    )


def score_matrix(settings: Settings, metric: str) -> str:
    """Return the published scores as text: one row per model, one column per system.

    Long names of systems are cut, so that a row fits on one line of a wide terminal.
    """
    table = pl.read_parquet(settings.data_dir / "app" / "scores.parquet")
    order = [zone for zone in ZONES if zone in set(table["zone"])]
    wide = table.pivot("zone", index="label", values=metric).select("label", *order)
    short = {zone: zone[:NAME_WIDTH] for zone in order}
    return _printed(wide.sort(order[0], nulls_last=True).rename(short))


def week_ahead_scores(settings: Settings, last_day: date) -> str:
    """Replay the weekly forecasts of the last year and return their errors as text."""
    end = last_day + timedelta(days=1)
    period = Period(end - timedelta(days=EVALUATION_DAYS), end)
    table = run_week_ahead(settings.data_dir, full_scope().first_day, period)
    return _printed(score_week_ahead(table))


def perfect_weather_scores(settings: Settings, last_day: date) -> str:
    """Compare forecast weather with the measured weather that nobody has in advance."""
    end = last_day + timedelta(days=1) - MEASURED_DELAY
    period = Period(end - timedelta(days=EVALUATION_DAYS), end)
    download_measured_weather(settings.data_dir, period)
    return _printed(perfect_weather(settings.data_dir, full_scope().first_day, period))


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
    today = today_in_spain()
    start = newest_complete_day(settings.data_dir) - timedelta(days=REFRESH_DAYS)
    download(settings, start, today)
    forecast_and_publish(settings, scope, today + timedelta(days=1))
