"""Local-day arithmetic that stays correct on the days when the clocks change."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

HOUR = timedelta(hours=1)


def day_start_utc(day: date, tz: ZoneInfo) -> datetime:
    """Return the UTC instant at which the local ``day`` begins."""
    return datetime.combine(day, time(), tzinfo=tz).astimezone(UTC)


def day_hours_utc(day: date, tz: ZoneInfo) -> list[datetime]:
    """Return the UTC start of each hour of the local ``day`` (23, 24 or 25 items)."""
    start = day_start_utc(day, tz)
    end = day_start_utc(day + timedelta(days=1), tz)
    return [start + HOUR * i for i in range(int((end - start) / HOUR))]


def expected_hours(day: date, tz: ZoneInfo) -> int:
    """Return how many hours the local ``day`` has."""
    return len(day_hours_utc(day, tz))


def date_range(start: date, end: date) -> list[date]:
    """Return the days of the half-open interval ``[start, end)``."""
    return [start + timedelta(days=i) for i in range((end - start).days)]


def parse_curve_timestamp(text: str, tz: ZoneInfo) -> datetime:
    """Convert a grid-operator timestamp to UTC.

    Hours repeated in autumn are labelled ``2A``/``2B`` (``1A``/``1B`` in the Canary Islands):
    ``A`` is the first pass through the hour and ``B`` the second.
    """
    day, clock = text.split(" ")
    hour, minute = clock.split(":")
    fold = 0
    if hour[-1] in "AB":
        fold = int(hour[-1] == "B")
        hour = hour[:-1]
    local = datetime.combine(
        date.fromisoformat(day), time(int(hour), int(minute), fold=fold), tzinfo=tz
    )
    return local.astimezone(UTC)
