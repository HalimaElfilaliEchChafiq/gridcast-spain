"""Calendar features known years ahead: national and regional holidays, bridges, seasons."""

from datetime import date, timedelta
from functools import lru_cache

import holidays
import polars as pl

from gridcast.zones import ZONES, Zone

# Resident population of each region, thousands (INE, 1 January 2024, rounded).
REGION_POPULATION = {
    "AN": 8632, "AR": 1351, "AS": 1009, "CB": 590, "CE": 83, "CL": 2391, "CM": 2104, "CN": 2238,
    "CT": 8012, "EX": 1054, "GA": 2705, "IB": 1232, "MC": 1569, "MD": 7010, "ML": 86, "NC": 678,
    "PV": 2227, "RI": 324, "VC": 5319,
}  # fmt: skip
_MONDAY, _FRIDAY, _SATURDAY = 0, 4, 5
FULL_HOLIDAY = 0.5


@lru_cache(maxsize=512)
def _region_holidays(region: str, year: int) -> dict[date, str]:
    return dict(holidays.country_holidays("ES", subdiv=region, years=year, language="en_US"))


def holiday_share(zone: Zone, day: date) -> float:
    """Return the share of the zone's population for whom ``day`` is a public holiday."""
    total = sum(REGION_POPULATION[r] for r in zone.regions)
    off = sum(REGION_POPULATION[r] for r in zone.regions if day in _region_holidays(r, day.year))
    return off / total


def holiday_name(zone: Zone, day: date) -> str | None:
    """Return the name of the holiday observed by most of the zone, if there is one."""
    if holiday_share(zone, day) < FULL_HOLIDAY:
        return None
    return next(
        (n for r in zone.regions if (n := _region_holidays(r, day.year).get(day)) is not None), None
    )


def bridge_share(zone: Zone, day: date) -> float:
    """Return how strongly ``day`` is a bridge: a workday squeezed between a holiday and weekend."""
    if day.weekday() == _MONDAY:
        return holiday_share(zone, day + timedelta(days=1))
    if day.weekday() == _FRIDAY:
        return holiday_share(zone, day - timedelta(days=1))
    return 0.0


def easter_offset(day: date) -> int:
    """Return the signed distance in days from Easter Sunday, limited to two weeks."""
    a, b, c = day.year % 19, day.year // 100, day.year % 100
    d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    e = (32 + 2 * (b % 4) + 2 * (c // 4) - d - c % 4) % 7
    f = d + e - 7 * ((a + 11 * d + 22 * e) // 451) + 114
    offset = (day - date(day.year, f // 31, f % 31 + 1)).days
    return max(-15, min(15, offset))


def calendar_row(zone: Zone, day: date) -> dict[str, float | int | date]:
    """Return every calendar feature of one local day."""
    share = holiday_share(zone, day)
    return {
        "day": day,
        "weekday": day.weekday(),
        "is_weekend": int(day.weekday() >= _SATURDAY),
        "month": day.month,
        "day_of_year": day.timetuple().tm_yday,
        "holiday_share": share,
        "holiday_share_prev": holiday_share(zone, day - timedelta(days=1)),
        "holiday_share_next": holiday_share(zone, day + timedelta(days=1)),
        "bridge_share": bridge_share(zone, day),
        "easter_offset": easter_offset(day),
        "christmas_period": int((day.month, day.day) >= (12, 22) or (day.month, day.day) <= (1, 7)),
        "august_depth": max(0, 16 - abs((day - date(day.year, 8, 15)).days)),
    }


def calendar_frame(zone_key: str, days: list[date]) -> pl.DataFrame:
    """Return the calendar features of several days as a table."""
    return pl.DataFrame([calendar_row(ZONES[zone_key], day) for day in days])
