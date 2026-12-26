"""Data contracts and the completeness report."""

from datetime import date
from typing import Any

import pandera.polars as pa
import polars as pl

from gridcast.data.abnormal import mask_expression
from gridcast.timeutil import date_range, expected_hours
from gridcast.zones import Zone

demand_contract = pa.DataFrameSchema(
    {
        "ts": pa.Column(pl.Datetime("us", "UTC"), unique=True, nullable=False),
        "value": pa.Column(pl.Float64, pa.Check.in_range(0, 60_000), nullable=False),
        "samples": pa.Column(pl.Int32, pa.Check.in_range(1, 12)),
    },
    strict=True,
)


def drop_impossible_values(frame: pl.DataFrame, zone: str) -> pl.DataFrame:
    """Remove zero or negative demand outside the known abnormal periods.

    An electricity system never consumes exactly nothing unless it is blacked out, so such values
    are telemetry gaps. They become missing hours that the completeness report lists.
    """
    return frame.filter((pl.col("value") > 0) | mask_expression(zone))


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
