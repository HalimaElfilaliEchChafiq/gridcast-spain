"""Data contracts and the completeness report."""

from collections.abc import Mapping
from datetime import date
from typing import Any

import pandera.polars as pa
import polars as pl

from gridcast.data.abnormal import mask_expression
from gridcast.timeutil import date_range, expected_hours
from gridcast.zones import Zone

# Megawatts that no system has come close to: about one and a half times its record since 2018.
HIGHEST_DEMAND: Mapping[str, float] = {
    "national": 68_000, "peninsula": 64_000, "balearic": 2_300, "canary": 2_300,
    "gran_canaria": 900, "tenerife": 900, "lanzarote_fuerteventura": 420, "la_palma": 75,
    "la_gomera": 80, "el_hierro": 55, "ceuta": 60, "melilla": 70,
}  # fmt: skip

FROZEN_HOURS = 4


def demand_contract(zone: str) -> pa.DataFrameSchema:
    """Return the rules for the hourly demand of one system."""
    return pa.DataFrameSchema(
        {
            "ts": pa.Column(pl.Datetime("us", "UTC"), unique=True, nullable=False),
            "value": pa.Column(
                pl.Float64, pa.Check.in_range(0, HIGHEST_DEMAND[zone]), nullable=False
            ),
            "samples": pa.Column(pl.Int32, pa.Check.in_range(1, 12)),
        },
        strict=True,
    )


def drop_impossible_values(frame: pl.DataFrame, zone: str) -> pl.DataFrame:
    """Remove demand that the system cannot have: nothing or less, or far above its record.

    An electricity system never consumes exactly nothing unless it is blacked out, so such values
    are telemetry gaps. They become missing hours that the completeness report lists, and one wrong
    value never stops the other systems.
    """
    value = pl.col("value")
    low = (value > 0) | (mask_expression(zone) & (value == 0))
    return frame.filter(low & (value <= HIGHEST_DEMAND[zone]))


def drop_frozen_values(frame: pl.DataFrame, column: str = "value") -> pl.DataFrame:
    """Remove hours in which the meter repeats one value for ``FROZEN_HOURS`` hours or more.

    Hourly averages of a living system never repeat exactly. ``frame`` holds one zone, or several
    with a ``zone`` column. Hours without a value are kept as they are.
    """
    zone = ["zone"] if "zone" in frame.columns else []
    starts = pl.any_horizontal(
        pl.col(column, *zone).ne_missing(pl.col(column, *zone).shift()),
        pl.col("ts").diff() != pl.duration(hours=1),
    )
    return (
        frame.sort(*zone, "ts")
        .with_columns(_run=starts.fill_null(True).cum_sum())
        .filter(pl.col(column).is_null() | (pl.len().over("_run") < FROZEN_HOURS))
        .drop("_run")
    )


def completeness(frame: pl.DataFrame, zone: Zone, start: date, end: date) -> dict[str, Any]:
    """Compare every local day of ``[start, end)`` with the hours it should have."""
    counts = dict(
        frame.group_by(day=pl.col("ts").dt.convert_time_zone(zone.timezone).dt.date())
        .len()
        .iter_rows()
    )
    days = date_range(start, end)
    incomplete = {
        str(day): {"hours": counts.get(day, 0), "expected": expected_hours(day, zone.tz)}
        for day in days
        if counts.get(day, 0) != expected_hours(day, zone.tz)
    }
    return {
        "zone": zone.key,
        "days": len(days),
        "complete_days": len(days) - len(incomplete),
        "days_23h": sum(expected_hours(d, zone.tz) == 23 for d in days),  # noqa: PLR2004
        "days_25h": sum(expected_hours(d, zone.tz) == 25 for d in days),  # noqa: PLR2004
        "flagged": incomplete,
    }
