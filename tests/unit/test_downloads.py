"""The download of every source, against a simulated network."""

import json
from datetime import UTC, date, datetime, timedelta

import httpx
import polars as pl
import pytest
import respx
from structlog.testing import capture_logs

from gridcast.data import pipeline
from gridcast.data.store import Store
from gridcast.data.weather import FORECAST_ARCHIVE_START, VARIABLES, WeatherClient
from gridcast.settings import Settings
from gridcast.zones import CITIES, ZONES
from tests.unit.test_time_and_curves import BASE, samples


def weather_answer(request: httpx.Request) -> httpx.Response:
    """Answer like the weather service: the value encodes the lead time of its column."""
    first, last = (date.fromisoformat(request.url.params[k]) for k in ("start_date", "end_date"))
    start = datetime(first.year, first.month, first.day)
    hours = [start + timedelta(hours=h) for h in range(24 * ((last - first).days + 1))]
    hourly: dict[str, list[object]] = {"time": [f"{h:%Y-%m-%dT%H:%M}" for h in hours]}
    for column in request.url.params["hourly"].split(","):
        hourly[column] = [float(column[-1]) if column[-1].isdigit() else 0.5] * len(hours)
    return httpx.Response(200, json={"hourly": hourly})


@respx.mock
def test_archived_forecasts_keep_their_lead_time_and_are_cached(tmp_path) -> None:
    route = respx.get(url__startswith="https://previous-runs").mock(side_effect=weather_answer)
    client = WeatherClient(tmp_path, pause=0)
    city = CITIES["madrid"]
    table = client.archived_forecast(city, date(2025, 1, 1), date(2025, 1, 3))
    assert table.group_by("lead_days").len().sort("lead_days")["len"].to_list() == [48] * 7
    assert (table["shortwave_radiation"] == table["lead_days"]).all()
    known = table.group_by("lead_days").agg(pl.col("wind_speed_10m").is_not_null().all())
    assert dict(known.iter_rows()) == {k: k <= 2 for k in range(1, 8)}
    calls = route.call_count
    client.archived_forecast(city, date(2025, 1, 1), date(2025, 1, 3))
    assert route.call_count == calls


@respx.mock
def test_a_pause_at_the_hourly_limit_is_explained(tmp_path, monkeypatch) -> None:
    waits: list[float] = []
    monkeypatch.setattr(WeatherClient._get.retry, "sleep", waits.append)  # type: ignore[attr-defined]
    refusals = [httpx.Response(429, text="Hourly API request limit exceeded.")]
    respx.get(url__startswith="https://previous-runs").mock(
        side_effect=lambda request: refusals.pop() if refusals else weather_answer(request)
    )
    with capture_logs() as logs:
        WeatherClient(tmp_path, pause=0).archived_forecast(
            CITIES["madrid"], date(2025, 1, 1), date(2025, 1, 2)
        )
    pauses = [entry for entry in logs if entry["event"] == "weather_waiting"]
    assert [entry["reason"] for entry in pauses] == ["429 Hourly API request limit exceeded."]
    assert [entry["next_try_in_seconds"] for entry in pauses] == waits == [5]


@respx.mock
def test_measured_weather_is_only_downloaded_for_the_oldest_years(tmp_path, monkeypatch) -> None:
    measured = respx.get(url__startswith="https://archive-api").mock(side_effect=weather_answer)
    respx.get(url__startswith="https://previous-runs").mock(side_effect=weather_answer)
    monkeypatch.setattr(pipeline, "CITIES", {"madrid": CITIES["madrid"]})
    monkeypatch.setattr("gridcast.data.weather.PAUSE_SECONDS", 0)
    settings = Settings(data_dir=tmp_path, _env_file=None)
    pipeline.update_weather(settings, date(2023, 12, 30), date(2024, 3, 1))
    store = Store(tmp_path)
    latest = store.read_table("weather_observed")["ts"].max()
    assert isinstance(latest, datetime)
    assert latest.date() < FORECAST_ARCHIVE_START + pipeline.OBSERVED_OVERLAP
    assert store.read_table("weather_forecast")["ts"].min() == datetime(2024, 1, 20, tzinfo=UTC)
    assert set(VARIABLES) <= set(store.read_table("weather_forecast").columns)
    calls = measured.call_count
    pipeline.update_weather(settings, date(2025, 1, 1), date(2025, 1, 5))
    assert measured.call_count == calls


@respx.mock
def test_curves_are_checked_stored_and_reported(tmp_path) -> None:
    zone, gap = ZONES["ceuta"], date(2025, 3, 2)

    def answer(request: httpx.Request) -> httpx.Response:
        day = date.fromisoformat(request.url.params["fecha"])
        rows = [] if day == gap else samples(day, zone, 25.0)
        body = {"values": [{"ts": t, "dem": v} for t, v in rows]}
        return httpx.Response(200, text=f"null({json.dumps(body)});")

    respx.get(url__startswith=BASE).mock(side_effect=answer)
    settings = Settings(data_dir=tmp_path, curve_base_url=BASE, _env_file=None)
    report = pipeline.update_curves(
        settings, "demand", ["ceuta"], date(2025, 3, 1), date(2025, 3, 4)
    )[0]
    assert (report["days"], report["complete_days"]) == (3, 2)
    assert list(report["flagged"]) == [str(gap)]
    stored = Store(tmp_path).read_series("demand", "ceuta")
    assert stored.height == 48
    assert stored["value"].min() == pytest.approx(25)
    assert (tmp_path / "reports" / "demand_ceuta.json").exists()


@respx.mock
def test_one_impossible_value_becomes_a_gap_and_stops_nothing(tmp_path) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        rows = samples(date.fromisoformat(request.url.params["fecha"]), ZONES["ceuta"], 25.0)
        wrong = {i for i, (t, _) in enumerate(rows) if t.endswith(("05:00", "05:30"))}
        values = [{"ts": t, "dem": 9e6 if i in wrong else v} for i, (t, v) in enumerate(rows)]
        return httpx.Response(200, text=f"null({json.dumps({'values': values})});")

    respx.get(url__startswith=BASE).mock(side_effect=answer)
    settings = Settings(data_dir=tmp_path, curve_base_url=BASE, _env_file=None)
    span = (date(2025, 3, 1), date(2025, 3, 2))
    reports = pipeline.update_curves(settings, "demand", ["ceuta", "melilla"], *span)
    assert [r["zone"] for r in reports] == ["ceuta", "melilla"]
    assert reports[0]["flagged"] == {"2025-03-01": {"hours": 23, "expected": 24}}


def test_the_store_answers_sql_and_explains_missing_data(tmp_path) -> None:
    store = Store(tmp_path)
    with pytest.raises(FileNotFoundError, match="gridcast data"):
        store.read_series("demand", "ceuta")
    ts = [datetime(2025, 1, 1, h, tzinfo=UTC) for h in range(3)]
    store.write_series("demand", "ceuta", pl.DataFrame({"ts": ts, "value": [1.0, 2.0, 3.0]}))
    result = store.query("SELECT zone, avg(value) AS mean FROM demand GROUP BY zone")
    assert result.rows() == [("ceuta", 2.0)]
    assert store.zones("demand") == ["ceuta"]
