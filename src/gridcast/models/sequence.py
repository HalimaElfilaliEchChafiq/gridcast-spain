"""Inputs for models that read the raw series instead of one feature row per hour.

Time runs on a continuous UTC grid. The context ends with the last hour published at the issue
time, and the horizon reaches the end of the target day. Weather covariates are the forecasts
made two days ahead, which are published for every hour of the horizon.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Protocol

import numpy as np
import numpy.typing as npt
import polars as pl

from gridcast.data.abnormal import mask_expression
from gridcast.data.calendar import calendar_frame
from gridcast.features.build import DATA_LATENCY, issue_time
from gridcast.timeutil import HOUR, date_range, day_hours_utc
from gridcast.zones import ZONES

Array = npt.NDArray[np.float32]

SAFE_WEATHER_LEAD = 2
WEEK_HOURS = 168
COVARIATES = (
    "temperature_2m", "heating", "cooling", "shortwave_radiation", "relative_humidity_2m",
    "wind_speed_10m", "holiday_share", "holiday_share_prev", "holiday_share_next",
    "bridge_share", "is_weekend", "christmas_period", "august_depth", "hour_sin", "hour_cos",
    "week_sin", "week_cos", "year_sin", "year_cos",
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Series:
    """One zone on a continuous hourly UTC grid that starts at ``start``."""

    zone: str
    start: datetime
    demand: Array
    observed: npt.NDArray[np.bool_]
    covariates: Array

    def position(self, moment: datetime) -> int:
        """Return the index of an hour on the grid."""
        return int((moment - self.start) / HOUR)


@dataclass(frozen=True, slots=True)
class Window:
    """What a model sees for one issue: context, covariates and where the target day lies."""

    zone: str
    day: date
    hours: list[datetime]
    context: Array
    past_covariates: Array
    future_covariates: Array

    @property
    def horizon(self) -> int:
        """Return the number of steps to forecast, including the rest of the issue day."""
        return len(self.future_covariates)


class SequenceModel(Protocol):
    """Turns windows into forecast paths."""

    def predict(self, windows: Sequence[Window]) -> list[Array]:
        """Return one median path per window."""
        ...


def fill_from_past(values: Array, period: int = WEEK_HOURS) -> Array:
    """Replace missing values with the same hour of an earlier week, never a later one."""
    filled = values.copy()
    for index in np.flatnonzero(np.isnan(filled)):
        if index >= period:
            filled[index] = filled[index - period]
    return filled


def _calendar_covariates(zone_key: str, grid: pl.DataFrame) -> pl.DataFrame:
    zone = ZONES[zone_key]
    local = pl.col("ts").dt.convert_time_zone(zone.timezone)
    table = grid.with_columns(day=local.dt.date(), hour=local.dt.hour())
    first, last = table["day"][0], table["day"][-1]
    turn = 2 * np.pi
    week = (pl.col("weekday") * 24 + pl.col("hour")) / WEEK_HOURS * turn
    year = pl.col("day_of_year") / 365.25 * turn
    daily = pl.col("hour") / 24 * turn
    return (
        table.join(
            calendar_frame(zone_key, date_range(first, last + timedelta(days=1))),
            on="day",
            how="left",
            maintain_order="left",
        )
        .with_columns(
            hour_sin=daily.sin(), hour_cos=daily.cos(), week_sin=week.sin(),
            week_cos=week.cos(), year_sin=year.sin(), year_cos=year.cos(),
        )
    )  # fmt: skip


def build_series(zone_key: str, demand: pl.DataFrame, weather: pl.DataFrame, end: date) -> Series:
    """Lay out demand and covariates of a zone up to the end of local day ``end - 1``."""
    zone = ZONES[zone_key]
    start = demand["ts"].min()
    if not isinstance(start, datetime):
        raise ValueError("The demand series is empty")
    stop = day_hours_utc(end - timedelta(days=1), zone.tz)[-1]
    grid = pl.DataFrame({"ts": pl.datetime_range(start, stop, "1h", time_unit="us", eager=True)})
    normal = demand.filter(~mask_expression(zone_key)).select("ts", "value")
    values = grid.join(normal, on="ts", how="left", maintain_order="left")["value"]
    raw = values.cast(pl.Float32).fill_null(np.nan).to_numpy().copy()

    has_forecast = weather.filter(pl.col("lead_days") == SAFE_WEATHER_LEAD).drop_nulls(
        "temperature_2m"
    )
    observed = weather.filter(pl.col("lead_days") == 0).join(
        weather.filter(pl.col("lead_days") > 0).select("ts").unique(), on="ts", how="anti"
    )
    table = grid.join(
        pl.concat([has_forecast, observed]), on="ts", how="left", maintain_order="left"
    )
    covariates = (
        _calendar_covariates(zone_key, table).select(COVARIATES).cast(pl.Float32).fill_nan(None)
    )
    matrix = covariates.fill_null(strategy="forward").fill_null(0).to_numpy()
    return Series(zone_key, start, fill_from_past(raw), ~np.isnan(raw), matrix)


def window(series: Series, day: date, context_hours: int, lead: int = 1) -> Window:
    """Cut the inputs for the forecast of ``day``; nothing after the issue time is included."""
    issue = issue_time(day, lead)
    first_unknown = series.position(issue - DATA_LATENCY)
    hours = day_hours_utc(day, ZONES[series.zone].tz)
    stop = series.position(hours[-1]) + 1
    begin = max(0, first_unknown - context_hours)
    return Window(
        series.zone,
        day,
        hours,
        series.demand[begin:first_unknown],
        series.covariates[begin:first_unknown],
        series.covariates[first_unknown:stop],
    )


def forecast_table(
    windows: Sequence[Window], paths: Sequence[Array], lead: int = 1
) -> pl.DataFrame:
    """Keep the target-day part of each forecast path and label it like the tabular models."""
    parts = []
    for item, path in zip(windows, paths, strict=True):
        zone = ZONES[item.zone]
        parts.append(
            pl.DataFrame(
                {
                    "zone": item.zone,
                    "ts": item.hours,
                    "day": item.day,
                    "hour": [h.astimezone(zone.tz).hour for h in item.hours],
                    "lead": lead,
                    "q0.5": np.asarray(path[-len(item.hours) :], dtype=np.float64),
                },
                schema_overrides={
                    "ts": pl.Datetime("us", "UTC"), "hour": pl.Int32, "lead": pl.Int32,
                },
            )
        )  # fmt: skip
    return pl.concat(parts)
