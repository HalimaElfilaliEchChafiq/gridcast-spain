"""Calendar features, abnormal periods and the weather availability rule."""

from datetime import UTC, date, datetime, timedelta

import polars as pl
import pytest
from hypothesis import given
from hypothesis import strategies as st

from gridcast.data.abnormal import mask_expression, reason_for
from gridcast.data.calendar import (
    bridge_share,
    calendar_frame,
    calendar_row,
    easter_offset,
    holiday_name,
    holiday_share,
)
from gridcast.data.weather import known_at, smallest_usable_lead
from gridcast.zones import CITIES, ZONES


def test_national_and_regional_holidays() -> None:
    peninsula, canary = ZONES["peninsula"], ZONES["canary"]
    assert holiday_share(peninsula, date(2025, 12, 25)) == 1.0
    assert holiday_share(canary, date(2025, 5, 30)) == 1.0
    assert holiday_share(peninsula, date(2025, 5, 30)) == 0.0
    assert 0 < holiday_share(peninsula, date(2025, 5, 2)) < 0.5
    assert holiday_name(peninsula, date(2025, 12, 25))
    assert holiday_name(peninsula, date(2025, 5, 2)) is None


def test_bridge_days() -> None:
    zone = ZONES["peninsula"]
    assert bridge_share(zone, date(2025, 12, 26)) == 1.0
    assert bridge_share(zone, date(2025, 11, 14)) == 0.0
    assert bridge_share(zone, date(2025, 11, 12)) == 0.0


@pytest.mark.parametrize("sunday", [date(2024, 3, 31), date(2025, 4, 20), date(2026, 4, 5)])
def test_easter(sunday: date) -> None:
    assert easter_offset(sunday) == 0
    assert easter_offset(sunday - timedelta(days=2)) == -2


def test_calendar_table() -> None:
    frame = calendar_frame("balearic", [date(2025, 8, 15), date(2025, 12, 31)])
    assert frame["august_depth"].to_list() == [16, 0]
    assert frame["christmas_period"].to_list() == [0, 1]
    assert calendar_row(ZONES["balearic"], date(2025, 8, 16))["is_weekend"] == 1


@given(
    st.datetimes(datetime(2024, 2, 1), datetime(2026, 12, 1)),
    st.integers(min_value=1, max_value=120),
)
def test_no_weather_forecast_is_used_before_it_was_published(issue: datetime, ahead: int) -> None:
    issue = issue.replace(tzinfo=UTC)
    valid = issue + timedelta(hours=ahead)
    lead = smallest_usable_lead(valid, issue)
    assert known_at(valid, lead) <= issue
    assert lead == 1 or known_at(valid, lead - 1) > issue


def test_too_distant_forecast_is_refused() -> None:
    issue = datetime(2025, 1, 1, tzinfo=UTC)
    with pytest.raises(ValueError, match="No archived forecast"):
        smallest_usable_lead(issue + timedelta(days=9), issue)


def test_blackout_mask_covers_the_mainland_only() -> None:
    frame = pl.DataFrame({"ts": [datetime(2025, 4, 28, 11, tzinfo=UTC)]})
    assert frame.select(mask_expression("peninsula")).item()
    assert not frame.select(mask_expression("tenerife")).item()


def test_every_zone_has_weather_points() -> None:
    for zone in ZONES.values():
        assert zone.cities
        assert all(city in CITIES for city in zone.cities)


def test_a_known_event_is_explained_but_never_masked() -> None:
    noon = datetime(2026, 11, 11, 12, tzinfo=UTC)
    assert reason_for("peninsula", noon, noon) == "Nationwide general strike"
    assert reason_for("peninsula", noon + timedelta(days=1), noon + timedelta(days=1)) is None
    hours = pl.DataFrame({"ts": [noon]}, schema={"ts": pl.Datetime("us", "UTC")})
    assert hours.select(mask_expression("peninsula").alias("masked"))["masked"].to_list() == [False]
