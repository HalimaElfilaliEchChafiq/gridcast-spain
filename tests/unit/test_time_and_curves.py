"""Local days, clock changes, page boundaries and missing values."""

import gzip
import json
from datetime import UTC, date, datetime, timedelta

import httpx
import polars as pl
import pytest
import respx
from hypothesis import given
from hypothesis import strategies as st

from gridcast.data.contracts import completeness, drop_impossible_values
from gridcast.data.curves import (
    FAILED_DAYS_LIMIT,
    CurveClient,
    SourceUnavailableError,
    to_hourly,
)
from gridcast.data.store import Store
from gridcast.timeutil import date_range, day_hours_utc, expected_hours, parse_curve_timestamp
from gridcast.zones import ZONES, Zone

BASE = "https://curves.test"
CLOCK_CHANGES = [
    (date(2019, 3, 31), 23), (date(2019, 10, 27), 25), (date(2020, 3, 29), 23),
    (date(2020, 10, 25), 25), (date(2023, 3, 26), 23), (date(2023, 10, 29), 25),
    (date(2025, 3, 30), 23), (date(2025, 10, 26), 25), (date(2025, 6, 1), 24),
]  # fmt: skip


def label(moment: datetime, zone: Zone) -> str:
    local = moment.astimezone(zone.tz)
    repeated = local.replace(fold=0).utcoffset() != local.replace(fold=1).utcoffset()
    suffix = "AB"[local.fold] if repeated else ""
    hour = f"{local.hour}{suffix}" if suffix else f"{local.hour:02d}"
    return f"{local:%Y-%m-%d} {hour}:{local:%M}"


def samples(day: date, zone: Zone, value: float = 100.0) -> list[tuple[str, float | None]]:
    """The service's answer for one day: the day itself plus three hours on each side."""
    hours = day_hours_utc(day, zone.tz)
    first, last = hours[0] - timedelta(hours=3), hours[-1] + timedelta(hours=4)
    count = int((last - first) / timedelta(minutes=5))
    return [(label(first + timedelta(minutes=5 * i), zone), value) for i in range(count)]


@pytest.mark.parametrize(("day", "hours"), CLOCK_CHANGES)
@pytest.mark.parametrize("zone", [ZONES["peninsula"], ZONES["tenerife"]], ids=lambda z: z.key)
def test_every_clock_change_day_is_complete(day: date, hours: int, zone: Zone) -> None:
    frame = to_hourly(samples(day, zone), day, zone)
    assert expected_hours(day, zone.tz) == hours
    assert frame["ts"].to_list() == day_hours_utc(day, zone.tz)


def test_repeated_hour_labels_map_to_two_different_instants() -> None:
    tz = ZONES["peninsula"].tz
    first = parse_curve_timestamp("2025-10-26 2A:00", tz)
    second = parse_curve_timestamp("2025-10-26 2B:00", tz)
    assert first == datetime(2025, 10, 26, 0, tzinfo=UTC)
    assert second - first == timedelta(hours=1)


@given(st.dates(date(2016, 1, 1), date(2030, 12, 31)))
def test_days_tile_the_timeline_without_gap_or_overlap(day: date) -> None:
    tz = ZONES["canary"].tz
    following = day_hours_utc(day + timedelta(days=1), tz)[0]
    assert day_hours_utc(day, tz)[-1] + timedelta(hours=1) == following


def test_missing_samples_stay_missing_and_are_never_zero() -> None:
    zone, day = ZONES["peninsula"], date(2025, 6, 1)
    rows = [(ts, None if " 05:" in ts else v) for ts, v in samples(day, zone)]
    frame = to_hourly(rows, day, zone)
    assert frame.height == 23
    assert frame["value"].min() == 100.0


def test_zero_demand_is_removed_except_in_the_blackout() -> None:
    normal, blackout = datetime(2025, 6, 1, 3, tzinfo=UTC), datetime(2025, 4, 28, 11, tzinfo=UTC)
    frame = pl.DataFrame({"ts": [blackout, normal], "value": [0.0, 0.0]})
    assert drop_impossible_values(frame, "peninsula")["ts"].to_list() == [blackout]
    assert drop_impossible_values(frame, "tenerife").is_empty()


@respx.mock
def test_month_boundaries_are_complete_and_never_downloaded_twice(tmp_path) -> None:
    zone = ZONES["balearic"]

    def answer(request: httpx.Request) -> httpx.Response:
        day = date.fromisoformat(request.url.params["fecha"])
        body = {"values": [{"ts": t, "dem": v} for t, v in samples(day, zone)]}
        return httpx.Response(200, text=f"null({json.dumps(body)});")

    route = respx.get(url__startswith=BASE).mock(side_effect=answer)
    client = CurveClient(tmp_path, BASE, today=lambda: date(2026, 1, 1))
    start, end = date(2025, 1, 29), date(2025, 4, 2)
    frame = client.hourly(zone, "demand", date_range(start, end))
    report = completeness(frame, zone, start, end)
    assert report["flagged"] == {}
    assert report["days_23h"] == 1
    assert frame["ts"].is_unique().all()

    client.hourly(zone, "demand", date_range(start, end))
    assert route.call_count == (end - start).days


def test_recent_days_are_not_frozen_in_the_cache(tmp_path) -> None:
    zone, day = ZONES["ceuta"], date(2025, 6, 1)
    with respx.mock:
        body = json.dumps({"values": [{"ts": t, "dem": v} for t, v in samples(day, zone)]})
        respx.get(url__startswith=BASE).respond(200, text=f"null({body});")
        CurveClient(tmp_path, BASE, today=lambda: day).rows(zone, "demand", day)
        assert not list(tmp_path.rglob("*.gz"))
        CurveClient(tmp_path, BASE, today=lambda: date(2025, 7, 1)).rows(zone, "demand", day)
    cached = next(tmp_path.rglob("*.gz"))
    assert len(json.loads(gzip.decompress(cached.read_bytes()))) > 288


def test_incomplete_day_is_flagged() -> None:
    zone, day = ZONES["melilla"], date(2025, 6, 1)
    frame = to_hourly(samples(day, zone), day, zone).slice(0, 20)
    report = completeness(frame, zone, day, day + timedelta(days=1))
    assert report["flagged"] == {"2025-06-01": {"hours": 20, "expected": 24}}


def test_a_short_refresh_keeps_the_rest_of_the_year(tmp_path) -> None:
    store, zone = Store(tmp_path), ZONES["melilla"]
    days = date_range(date(2025, 6, 1), date(2025, 6, 4))
    for day in days:
        store.write_series("demand", zone.key, to_hourly(samples(day, zone), day, zone))
    newer = to_hourly(samples(days[1], zone, 55.0), days[1], zone)
    store.write_series("demand", zone.key, newer)
    stored = store.read_series("demand", zone.key)
    assert stored.height == 72
    assert stored.filter(pl.col("value") == 55.0).height == 24
    assert store.query("SELECT count(*) AS n FROM demand")["n"].item() == 72


def test_points_between_five_minute_marks_are_ignored() -> None:
    zone = ZONES["canary"]
    rows: list[tuple[str, float | None]] = [
        (f"2026-03-29 03:{minute:02d}", 800.0) for minute in range(0, 60, 5)
    ]
    hourly = to_hourly([*rows, ("2026-03-29 03:59", 8.1)], date(2026, 3, 29), zone)
    assert hourly["value"].to_list() == [800.0]
    assert hourly["samples"].to_list() == [12]


@respx.mock
def test_a_blocked_network_is_reported_at_once(tmp_path) -> None:
    route = respx.get(url__startswith=BASE).mock(side_effect=httpx.ConnectError("blocked"))
    with pytest.raises(SourceUnavailableError, match="does not answer"):
        CurveClient(tmp_path, BASE).check(ZONES["national"])
    assert route.call_count == 1


@respx.mock
def test_a_refusal_is_not_repeated_and_the_download_stops_after_several(tmp_path) -> None:
    route = respx.get(url__startswith=BASE).respond(403)
    client = CurveClient(tmp_path, BASE, workers=1)
    client.check(ZONES["national"])
    days = date_range(date(2025, 1, 1), date(2025, 3, 1))
    with pytest.raises(SourceUnavailableError, match="days failed in a row"):
        client.hourly(ZONES["ceuta"], "demand", days)
    assert route.call_count == 1 + FAILED_DAYS_LIMIT


@respx.mock
def test_a_passing_problem_is_tried_again(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(CurveClient._request.retry, "sleep", lambda _seconds: None)  # type: ignore[attr-defined]
    zone, day = ZONES["ceuta"], date(2025, 6, 1)
    body = json.dumps({"values": [{"ts": t, "dem": v} for t, v in samples(day, zone)]})
    good = httpx.Response(200, text=f"null({body});")
    route = respx.get(url__startswith=BASE).mock(
        side_effect=[httpx.Response(503), httpx.ReadTimeout("slow"), good]
    )
    frame = CurveClient(tmp_path, BASE).hourly(zone, "demand", [day])
    assert route.call_count == 3
    assert frame.height == 24
