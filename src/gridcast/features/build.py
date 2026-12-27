"""Feature builder with a strict issue-time cutoff.

A forecast for local day ``d`` with ``lead`` days of notice is issued at 10:00 Madrid time on day
``d - lead``, before the day-ahead market closes at noon. Every feature is a function of what had
been published at that instant:

* demand up to the last hour that was complete ``DATA_LATENCY`` before the issue time;
* the freshest archived weather forecast already published (observed weather only for training
  years older than the forecast archive);
* the calendar, which is known years ahead.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

import numpy as np
import numpy.typing as npt
import polars as pl

from gridcast.data.abnormal import mask_expression
from gridcast.data.calendar import calendar_frame
from gridcast.data.weather import MAX_LEAD_DAYS, PUBLICATION_LAG, VARIABLES
from gridcast.timeutil import date_range, day_hours_utc
from gridcast.zones import CITIES, ZONES, Zone

Array = npt.NDArray[np.float64]

ISSUE_CLOCK = time(10)
DATA_LATENCY = timedelta(minutes=30)
HOURS = 24
WEEK = 7
LAG_DAYS = (2, 3, 7, 8, 14, 21, 28, 35, 364)
LEVEL_WEEKS = 4
MAX_FALLBACK_WEEKS = 16
HEATING_BASE = 15.0
COOLING_BASE = 22.0
HOLIDAY = 0.5
SUNDAY = 6
QUIET_DAYS = ("12-24", "12-31")
REFERENCE_WEATHER = {
    "temperature": "temperature_2m",
    "radiation": "shortwave_radiation",
    "cloud": "cloud_cover",
    "heating": "heating",
    "cooling": "cooling",
}
RESPONSE_SCALES = {"temperature": 5.0, "radiation": 200.0, "heating": 5.0, "cooling": 5.0}
RESPONSE_HALF_LIFE_DAYS = 30
RESPONSE_PENALTY = (0.3, 3.0, 3.0, 3.0, 3.0)
QUIET_HOLIDAY_SHARE = 0.2
KEYS = ("zone", "ts", "day", "hour", "lead", "issue")
TARGET = "target"


def issue_time(day: date, lead: int) -> datetime:
    """Return the UTC instant at which the forecast for local ``day`` is issued."""
    tz = ZONES["peninsula"].tz
    return datetime.combine(day - timedelta(days=lead), ISSUE_CLOCK, tzinfo=tz).astimezone(UTC)


def known_hours_on_issue_day(zone: Zone) -> int:
    """Return how many local hours of the issue day are already published at the issue time."""
    day = date(2025, 1, 15)
    issue = issue_time(day, 0)
    return sum(h + timedelta(hours=1) + DATA_LATENCY <= issue for h in day_hours_utc(day, zone.tz))


@dataclass(frozen=True, slots=True)
class DayGrid:
    """A series laid out as ``values[day, local hour]``; missing or abnormal hours are NaN."""

    first: date
    values: Array

    @classmethod
    def from_series(cls, frame: pl.DataFrame, zone: Zone, first: date, last: date) -> "DayGrid":
        """Lay out hourly demand by local clock, leaving abnormal periods empty."""
        local = pl.col("ts").dt.convert_time_zone(zone.timezone)
        cells = (
            frame.filter(~mask_expression(zone.key))
            .with_columns(day=local.dt.date(), hour=local.dt.hour().cast(pl.Int64))
            .filter(pl.col("day").is_between(first, last))
            .group_by("day", "hour")
            .agg(pl.col("value").mean())
        )
        values = np.full(((last - first).days + 1, HOURS), np.nan)
        rows = (cells["day"] - first).dt.total_days().to_numpy()
        values[rows, cells["hour"].to_numpy()] = cells["value"].to_numpy()
        return cls(first, values)

    def lag(self, days_back: int) -> Array:
        """Return the grid shifted by ``days_back``; holes fall back to earlier same weekdays."""
        shifted = _shift(self.values, days_back)
        for week in range(1, MAX_FALLBACK_WEEKS + 1):
            holes = np.isnan(shifted)
            if not holes.any():
                break
            shifted = np.where(holes, _shift(self.values, days_back + WEEK * week), shifted)
        return shifted


def _shift(values: Array, rows: int) -> Array:
    out = np.full_like(values, np.nan)
    if rows < len(values):
        out[rows:] = values[: len(values) - rows]
    return out


def _nanmean(values: Array, axis: int) -> Array:
    count = np.sum(~np.isnan(values), axis=axis)
    total: Array = np.nansum(values, axis=axis)
    mean: Array = np.divide(total, count, out=np.full(total.shape, np.nan), where=count > 0)
    return mean


def demand_features(grid: DayGrid, zone: Zone, lead: int) -> dict[str, Array]:
    """Return demand features as ``[target day, hour]`` grids for one lead time.

    The issue day is ``target - lead``, so the newest complete day is ``target - lead - 1``.
    """
    shape = grid.values.shape
    known = known_hours_on_issue_day(zone)
    newest = lead + 1
    lags = {k: grid.lag(max(k, newest) if k < WEEK else _same_weekday(k, newest)) for k in LAG_DAYS}
    weekly = np.stack([grid.lag(_same_weekday(WEEK * w, newest)) for w in range(1, 5)])
    features = {f"lag_{k}d": v for k, v in lags.items()}
    features["same_weekday_mean"] = _nanmean(weekly, 0)
    features["same_weekday_spread"] = np.nanmax(
        np.where(np.isnan(weekly), -np.inf, weekly), axis=0
    ) - np.nanmin(np.where(np.isnan(weekly), np.inf, weekly), axis=0)
    features["same_weekday_spread"][~np.isfinite(features["same_weekday_spread"])] = np.nan

    recent = np.stack([grid.lag(newest + i) for i in range(LEVEL_WEEKS * WEEK)])
    features["hour_mean_7d"] = _nanmean(recent[:WEEK], 0)
    features["hour_mean_28d"] = _nanmean(recent, 0)
    daily = _nanmean(recent.transpose(0, 2, 1).reshape(len(recent) * HOURS, -1), 0)
    features["level_28d"] = np.repeat(daily[:, None], HOURS, axis=1)
    last_day = _nanmean(recent[0], 1)
    features["last_day_mean"] = np.repeat(last_day[:, None], HOURS, axis=1)
    week = _nanmean(recent[:WEEK].transpose(0, 2, 1).reshape(WEEK * HOURS, -1), 0)
    features["level_7d"] = np.repeat(week[:, None], HOURS, axis=1)

    morning = _shift(grid.values, lead)[:, :known]
    morning_week = grid.lag(lead + WEEK)[:, :known]
    morning_yesterday = grid.lag(lead + 1)[:, :known]
    features["morning_vs_week"] = np.broadcast_to(
        (_nanmean(morning, 1) / _nanmean(morning_week, 1))[:, None], shape
    ).copy()
    features["morning_vs_yesterday"] = np.broadcast_to(
        (_nanmean(morning, 1) / _nanmean(morning_yesterday, 1))[:, None], shape
    ).copy()
    features["last_known_hour"] = np.broadcast_to(morning[:, -1:], shape).copy()
    return features


def _same_weekday(days_back: int, newest: int) -> int:
    while days_back < newest:
        days_back += WEEK
    return days_back


def zone_weather(weather: pl.DataFrame, zone: Zone) -> pl.DataFrame:
    """Combine the cities of a zone into population-weighted values per hour and lead time."""
    weights = pl.DataFrame(
        {"city": list(zone.cities), "weight": [CITIES[c].weight for c in zone.cities]}
    )
    temperature = pl.col("temperature_2m")
    base = weather.join(weights, on="city")

    def weighted(expression: pl.Expr) -> pl.Expr:
        weight = pl.col("weight").filter(expression.is_not_null())
        total = (expression * pl.col("weight")).sum()
        return pl.when(weight.sum() > 0).then(total / weight.sum())

    return (
        base.group_by("ts", "lead_days")
        .agg(
            *(weighted(pl.col(v)).alias(v) for v in VARIABLES),
            weighted((HEATING_BASE - temperature).clip(lower_bound=0)).alias("heating"),
            weighted((temperature - COOLING_BASE).clip(lower_bound=0)).alias("cooling"),
            temperature.max().alias("warmest_city"),
            temperature.min().alias("coldest_city"),
        )
        .sort("lead_days", "ts")
    )


def weather_as_of(weather: pl.DataFrame, targets: pl.DataFrame) -> pl.DataFrame:
    """Attach to each ``(ts, issue)`` the freshest weather that was published at ``issue``.

    ``lead_days == 0`` marks observed weather; it is used only for hours that have no archived
    forecast at all, which are the oldest training years. The archive reaches seven days ahead, so
    seven days before, most hours have no forecast yet: they take the one of the day before them.
    """
    published = pl.col("ts") - pl.duration(days=pl.col("lead_days")) + PUBLICATION_LAG
    joined = targets.join(weather, on="ts", how="left")
    is_forecast = pl.col("lead_days") > 0
    usable = joined.filter(is_forecast & (published <= pl.col("issue")))
    best = usable.sort("lead_days").unique(["ts", "issue"], keep="first")
    archived = weather.filter(is_forecast).select("ts").unique()
    observed = joined.filter(pl.col("lead_days") == 0).join(archived, on="ts", how="anti")
    longest = weather.filter(pl.col("lead_days") == MAX_LEAD_DAYS).with_columns(
        pl.col("ts") + timedelta(days=1)
    )
    beyond = (
        targets.join(archived, on="ts", how="semi")
        .join(best, on=["ts", "issue"], how="anti")
        .join(longest, on="ts")
    )
    return pl.concat([best, observed, beyond]).sort("issue", "ts")


WEATHER_COLUMNS = (
    *VARIABLES, "heating", "cooling", "warmest_city", "coldest_city",
)  # fmt: skip
_SMOOTHING_HOURS = (24, 72)


def weather_features(
    weather: pl.DataFrame, zone: Zone, days: list[date], lead: int
) -> pl.DataFrame:
    """Return weather features per target hour, including the preceding days' temperature."""
    hours = [
        {"ts": ts, "issue": issue_time(day, lead), "day": day}
        for day in days
        for ts in day_hours_utc(day, zone.tz)
    ]
    schema: dict[str, pl.DataType | type[pl.DataType]] = {
        "ts": pl.Datetime("us", "UTC"),
        "issue": pl.Datetime("us", "UTC"),
        "day": pl.Date,
    }
    targets = pl.DataFrame(hours, schema=schema)
    context = targets.group_by("issue", "day").agg(pl.col("ts").min().alias("start"))
    before = max(_SMOOTHING_HOURS)
    lead_in = (
        context.with_columns(back=pl.lit(list(range(1, before + 1))))
        .explode("back")
        .select(ts=pl.col("start") - pl.duration(hours=pl.col("back")), issue="issue", day="day")
    )
    window = pl.concat([targets, lead_in]).unique(["ts", "issue"])
    table = weather_as_of(weather, window).sort("issue", "ts")
    smooth = [
        pl.col("temperature_2m")
        .rolling_mean(n, min_samples=n // 2)
        .over("issue")
        .alias(f"temperature_mean_{n}h")
        for n in _SMOOTHING_HOURS
    ]
    table = table.with_columns(*smooth)
    day_stats = (
        targets.join(table, on=["ts", "issue"], how="left")
        .group_by("issue")
        .agg(
            day_max=pl.col("temperature_2m").max(),
            day_min=pl.col("temperature_2m").min(),
            day_mean=pl.col("temperature_2m").mean(),
            day_radiation=pl.col("shortwave_radiation").mean(),
        )
    )
    extra = [f"temperature_mean_{n}h" for n in _SMOOTHING_HOURS]
    return (
        targets.join(
            table.select("ts", "issue", *WEATHER_COLUMNS, *extra), on=["ts", "issue"], how="left"
        )
        .join(day_stats, on="issue", how="left")
        .sort("ts")
    )


def past_weather(
    weather: pl.DataFrame, zone: Zone, first: date, last: date, variable: str = "temperature_2m"
) -> DayGrid:
    """Lay out a weather variable of past days as it was forecast one day ahead (or observed)."""
    choice = weather.filter(pl.col("lead_days") <= 2).with_columns(  # noqa: PLR2004
        order=pl.when(pl.col("lead_days") == 2)  # noqa: PLR2004
        .then(0)
        .when(pl.col("lead_days") == 1)
        .then(1)
        .otherwise(2)
    )
    series = (
        choice.drop_nulls(variable)
        .sort("order")
        .unique("ts", keep="first")
        .select("ts", value=pl.col(variable).cast(pl.Float64))
    )
    local = pl.col("ts").dt.convert_time_zone(zone.timezone)
    cells = (
        series.with_columns(day=local.dt.date(), hour=local.dt.hour().cast(pl.Int64))
        .filter(pl.col("day").is_between(first, last))
        .group_by("day", "hour")
        .agg(pl.col("value").mean())
    )
    values = np.full(((last - first).days + 1, HOURS), np.nan)
    values[(cells["day"] - first).dt.total_days().to_numpy(), cells["hour"].to_numpy()] = cells[
        "value"
    ].to_numpy()
    return DayGrid(first, values)


def _without_holidays(values: Array, calendar: pl.DataFrame) -> Array:
    """Empty the days that say little about an ordinary one, so lags skip over them."""
    special = (calendar["holiday_share"] >= HOLIDAY) | calendar["day"].dt.strftime("%m-%d").is_in(
        QUIET_DAYS
    )
    cleaned = values.copy()
    cleaned[special.to_numpy()] = np.nan
    return cleaned


def _same_weekday_mean(values: Array, first: date, lead: int) -> Array:
    grid = DayGrid(first, values)
    weeks = range(1, LEVEL_WEEKS + 1)
    return _nanmean(np.stack([grid.lag(_same_weekday(WEEK * w, lead + 1)) for w in weeks]), 0)


def workday_reference(grid: DayGrid, calendar: pl.DataFrame, lead: int) -> dict[str, Array]:
    """Return the recent level of the same weekday, and of Sundays, without public holidays."""
    ordinary = _without_holidays(grid.values, calendar)
    reference = _same_weekday_mean(ordinary, grid.first, lead)
    sundays = np.where((calendar["weekday"].to_numpy() == SUNDAY)[:, None], ordinary, np.nan)
    recent = np.stack([_shift(sundays, lead + 1 + back) for back in range(LEVEL_WEEKS * WEEK)])
    return {"ordinary_mean": reference, "sunday_mean": _nanmean(recent, 0)}


def reference_weather(
    weather: pl.DataFrame,
    zone: Zone,
    calendar: pl.DataFrame,
    span: tuple[date, date],
    lead: int,
) -> dict[str, Array]:
    """Return the weather of the days that the demand references come from.

    Rooftop solar hides demand around noon. A reference from cloudy weeks is therefore too high
    for a sunny day, and the model can only correct it when it knows both skies.
    """
    out = {}
    for name, variable in REFERENCE_WEATHER.items():
        grid = past_weather(weather, zone, *span, variable)
        out[f"{name}_lag_7d"] = grid.lag(_same_weekday(WEEK, lead + 1))
        out[f"{name}_lag_2d"] = grid.lag(lead + 1)
        out[f"{name}_lag_ref"] = _same_weekday_mean(
            _without_holidays(grid.values, calendar), grid.first, lead
        )
    return out


def weather_response(
    grid: DayGrid,
    reference: Array,
    changes: dict[str, Array],
    usable: npt.NDArray[np.bool_],
    lead: int,
) -> dict[str, Array]:
    """Return how demand has recently reacted to the weather, per clock hour.

    A discounted ridge regression explains ``log(demand / reference)`` by the change in weather
    since the reference days. New rooftop panels and air conditioners show up in its slopes within
    weeks. The coefficients for day ``d`` use days up to ``d - lead - 1``, the newest complete one.
    """
    with np.errstate(divide="ignore", invalid="ignore"):
        outcome = np.log(grid.values / reference)
    columns = [np.ones_like(outcome), *(changes[n] / s for n, s in RESPONSE_SCALES.items())]
    inputs = np.stack(columns, axis=-1)
    known = np.isfinite(outcome) & np.isfinite(inputs).all(-1) & usable[:, None]
    inputs, outcome = np.where(known[..., None], inputs, 0), np.where(known, outcome, 0)
    size = inputs.shape[-1]
    decay = 0.5 ** (1 / RESPONSE_HALF_LIFE_DAYS)
    penalty = np.diag(RESPONSE_PENALTY)
    square, cross = np.zeros((HOURS, size, size)), np.zeros((HOURS, size))
    coefficients = np.zeros((*outcome.shape, size))
    for day in range(len(outcome)):
        newest = day - lead - 1
        if newest >= 0:
            x, y = inputs[newest], outcome[newest]
            square = square * decay + x[:, :, None] * x[:, None, :]
            cross = cross * decay + x * y[:, None]
        coefficients[day] = np.linalg.solve(square + penalty, cross[..., None])[..., 0]
    names = ("recent_bias", *(f"slope_{name}" for name in RESPONSE_SCALES))
    return {name: coefficients[..., i] for i, name in enumerate(names)}


def expected_change() -> pl.Expr:
    """Return the change in demand that the recent response to the weather explains."""
    return pl.col("recent_bias") + pl.sum_horizontal(
        pl.col(f"slope_{name}") * pl.col(f"{name}_change_ref") / scale
        for name, scale in RESPONSE_SCALES.items()
    )


def build_features(
    zone_key: str,
    demand: pl.DataFrame,
    weather: pl.DataFrame,
    days: list[date],
    lead: int = 1,
) -> pl.DataFrame:
    """Return one row per target hour of ``days`` with keys, features and the target.

    ``demand`` has ``ts`` and ``value``; ``weather`` is the output of :func:`zone_weather`.
    The target is empty for hours that are unknown or abnormal, so no model can train on them.
    """
    if not 1 <= lead <= MAX_LEAD_DAYS:
        raise ValueError(f"lead must be between 1 and {MAX_LEAD_DAYS}")
    zone = ZONES[zone_key]
    first = min(days) - timedelta(days=max(LAG_DAYS) + WEEK * MAX_FALLBACK_WEEKS)
    last = max(days)
    grid = DayGrid.from_series(demand, zone, first, last)
    calendar = calendar_frame(zone_key, date_range(first, last + timedelta(days=1)))
    demand_grids = demand_features(grid, zone, lead)
    demand_grids |= workday_reference(grid, calendar, lead)
    skies = reference_weather(weather, zone, calendar, (first, last), lead)
    demand_grids |= skies
    changes = {
        name: past_weather(weather, zone, first, last, REFERENCE_WEATHER[name]).values
        - skies[f"{name}_lag_ref"]
        for name in RESPONSE_SCALES
    }
    usable = (calendar["holiday_share"] <= QUIET_HOLIDAY_SHARE).to_numpy()
    demand_grids |= weather_response(grid, demand_grids["ordinary_mean"], changes, usable, lead)

    frame = weather_features(weather, zone, days, lead)
    local = pl.col("ts").dt.convert_time_zone(zone.timezone)
    frame = frame.with_columns(hour=local.dt.hour().cast(pl.Int32))
    rows = (frame["day"] - first).dt.total_days().to_numpy()
    columns = frame["hour"].to_numpy()
    frame = frame.with_columns(
        **{name: pl.Series(values[rows, columns]) for name, values in demand_grids.items()}
    )
    actual = demand.filter(~mask_expression(zone_key)).select("ts", pl.col("value").alias(TARGET))
    return (
        frame.join(calendar, on="day")
        .with_columns(
            zone=pl.lit(zone_key),
            lead=pl.lit(lead, pl.Int32),
            **{
                f"{name}_change_{span}": pl.col(variable) - pl.col(f"{name}_lag_{span}")
                for name, variable in REFERENCE_WEATHER.items()
                for span in ("ref", "7d", "2d")
            },
        )
        .with_columns(expected_change=expected_change())
        .join(actual, on="ts", how="left")
        .sort("ts")
    )


def feature_names(frame: pl.DataFrame) -> list[str]:
    """Return the model inputs: every column that is neither a key nor the target."""
    return [c for c in frame.columns if c not in (*KEYS, TARGET)]
