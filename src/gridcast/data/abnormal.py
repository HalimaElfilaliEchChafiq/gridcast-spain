"""Versioned table of periods in which demand was not normal.

The raw values stay untouched. Models never train on these hours, and lag features that would
read one of them look further back instead.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

import polars as pl

_ALL_MAINLAND = ("national", "peninsula")


@dataclass(frozen=True, slots=True)
class AbnormalPeriod:
    """A half-open UTC interval ``[start, end)`` to exclude from learning."""

    start: datetime
    end: datetime
    zones: tuple[str, ...] | None
    reason: str
    source: str

    def covers(self, zone: str) -> bool:
        """Tell whether the period applies to ``zone`` (``None`` means every zone)."""
        return self.zones is None or zone in self.zones


ABNORMAL_PERIODS: tuple[AbnormalPeriod, ...] = (
    AbnormalPeriod(
        datetime(2020, 3, 14, 23, tzinfo=UTC),
        datetime(2020, 6, 20, 22, tzinfo=UTC),
        None,
        "State of alarm: demand distorted by the pandemic lockdown",
        "Royal Decree 463/2020 and its extensions, BOE",
    ),
    AbnormalPeriod(
        datetime(2025, 4, 28, 10, tzinfo=UTC),
        datetime(2025, 4, 29, 10, tzinfo=UTC),
        _ALL_MAINLAND,
        "Total blackout of the peninsular system at 12:33 local time, then restoration",
        "Red Eléctrica incident reports, 2025",
    ),
)


def mask_expression(zone: str, column: str = "ts") -> pl.Expr:
    """Return an expression that is true for the abnormal hours of ``zone``."""
    expression = pl.lit(False)
    for period in ABNORMAL_PERIODS:
        if period.covers(zone):
            expression = expression | (
                (pl.col(column) >= period.start) & (pl.col(column) < period.end)
            )
    return expression
