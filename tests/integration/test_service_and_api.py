"""From stored data to published forecasts to HTTP answers."""

import json
import time
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from threading import Thread

import numpy as np
import polars as pl
import pytest
from fastapi.testclient import TestClient

from gridcast import scheduler, service
from gridcast.backtest import ablation
from gridcast.backtest.protocol import Period
from gridcast.backtest.week_ahead import ISSUE_WEEKDAY, run_week_ahead, score_week_ahead
from gridcast.data.curves import SourceUnavailableError
from gridcast.data.store import Store
from gridcast.serving import api
from gridcast.serving.export import export_static
from gridcast.serving.repository import PUBLISH_MARKER, open_repository
from gridcast.settings import Settings
from gridcast.zones import ZONES
from tests.synthetic import LAST_FORECAST, SIZES, TODAY


@pytest.fixture
def client(published: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(api, "get_settings", lambda: published)
    with TestClient(api.app) as session:
        yield session


def test_health_names_the_newest_forecast(client: TestClient) -> None:
    answer = client.get("/api/health")
    assert answer.json() == {"status": "ok", "newest_day": str(LAST_FORECAST)}
    assert answer.headers["X-Content-Type-Options"] == "nosniff"
    assert answer.headers["Cache-Control"] == "no-store"
    assert "max-age" in client.get("/api/overview").headers["Cache-Control"]
    assert client.get("/api/forecast/atlantis").headers["Cache-Control"] == "no-store"


def test_a_missing_publication_is_explained(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(api, "get_settings", lambda: Settings(data_dir=tmp_path, _env_file=None))
    answer = TestClient(api.app).get("/api/health")
    assert answer.status_code == 503
    assert "gridcast sample" in answer.json()["detail"]


def test_tomorrow_has_a_forecast_with_ordered_intervals_and_no_actuals(client: TestClient) -> None:
    body = client.get("/api/forecast/national").json()
    assert body["day"] == str(LAST_FORECAST)
    assert body["issued_at"].startswith(str(TODAY))
    assert len(body["hours"]) == 24
    for hour in body["hours"]:
        bands = [hour[q] for q in ("q025", "q10", "q25", "q50", "q75", "q90", "q975")]
        assert bands == sorted(bands)
        assert hour["actual"] is None
    assert body["mape"] is None


def test_a_past_day_is_scored_against_what_happened(client: TestClient) -> None:
    day = str(TODAY - timedelta(days=3))
    body = client.get("/api/forecast/tenerife", params={"day": day}).json()
    actual = np.array([h["actual"] for h in body["hours"]])
    median = np.array([h["q50"] for h in body["hours"]])
    assert body["mape"] == pytest.approx(np.mean(np.abs(median / actual - 1)) * 100, abs=0.01)
    assert body["mape"] < 3
    assert body["operator_mape"] == pytest.approx(1, abs=0.05)
    assert body["timezone"] == "Atlantic/Canary"


def test_unknown_zone_and_day_answer_404(client: TestClient) -> None:
    assert client.get("/api/forecast/atlantis").status_code == 404
    answer = client.get("/api/forecast/national", params={"day": "2001-01-01"})
    assert answer.status_code == 404
    assert "2001-01-01" in answer.json()["detail"]


def test_overview_lists_every_published_system(client: TestClient) -> None:
    body = client.get("/api/overview").json()
    assert {z["key"] for z in body["zones"]} == set(SIZES)
    # Today is still incomplete, so the newest error is the one of yesterday.
    assert {z["latest_day"] for z in body["zones"]} == {str(TODAY - timedelta(days=1))}
    assert all(z["latest_mape"] > 0 for z in body["zones"])
    for zone in body["zones"]:
        # The synthetic history is shorter than a year, so there is no seasonal normal.
        assert zone["versus_normal"] is None
        assert zone["peak"] == pytest.approx(max(zone["shape"]), rel=0.01)


def test_leaderboard_ranks_the_ensemble_ahead_of_the_simple_guess(client: TestClient) -> None:
    rows = client.get("/api/leaderboard").json()
    mase = {(r["zone"], r["model"]): r["mase"] for r in rows}
    for zone in SIZES:
        assert mase[zone, "ensemble"] < mase[zone, "seasonal_naive_week"]
    assert set(client.get("/api/models").json()) >= {"ensemble", "ridge", "lightgbm"}


def test_backtest_breaks_the_error_down(client: TestClient) -> None:
    body = client.get("/api/backtest/national").json()
    assert len(body["heatmap"]) == 7 * 24
    assert sum(b["share"] for b in body["residuals"]) == pytest.approx(100)
    board = client.get("/api/leaderboard").json()
    [listed] = [r for r in board if r["model"] == body["model"] and r["zone"] == "national"]
    assert body["mape"] == pytest.approx(listed["mape"], rel=1e-4)
    empty = client.get("/api/backtest/national", params={"model": "nothing"})
    assert empty.status_code == 404


def test_quality_counts_the_hours_of_the_clock_change(client: TestClient) -> None:
    days = {d["day"]: d for d in client.get("/api/quality/national").json()["days"]}
    assert days["2025-10-26"]["status"] == "long"
    assert days["2025-10-26"]["hours"] == 25
    assert days[str(TODAY)]["status"] == "incomplete"


def test_a_scenario_without_changes_returns_the_forecast(client: TestClient) -> None:
    question = {"zone": "national", "day": str(LAST_FORECAST)}
    began = time.perf_counter()
    body = client.post("/api/scenario", json=question).json()
    assert time.perf_counter() - began < 1
    assert body["changed"] == pytest.approx(body["base"])
    assert body["peak_change"] == pytest.approx(0)
    too_hot = client.post("/api/scenario", json={**question, "temperature_change": 40})
    assert too_hot.status_code == 422
    missing = client.post("/api/scenario", json={**question, "day": "2001-01-01"})
    assert missing.status_code == 404


def test_new_forecasts_are_served_without_a_restart(published: Settings) -> None:
    folder = published.data_dir / "app"
    before = open_repository(folder)
    assert open_repository(folder) is before
    marker = folder / PUBLISH_MARKER
    time.sleep(0.02)
    marker.write_text(marker.read_text(encoding="utf-8"), encoding="utf-8")
    assert open_repository(folder) is not before


def test_tables_of_another_format_are_not_served(published: Settings) -> None:
    marker = published.data_dir / "app" / PUBLISH_MARKER
    written = marker.read_text(encoding="utf-8")
    try:
        marker.write_text(written.split()[0], encoding="utf-8")
        assert not service.is_published(published)
        with pytest.raises(FileNotFoundError, match="gridcast sample"):
            open_repository(published.data_dir / "app")
    finally:
        marker.write_text(written, encoding="utf-8")


def test_the_best_ensemble_also_gives_the_one_for_a_processor(published, monkeypatch) -> None:
    monkeypatch.setattr(service, "CPU_MEMBERS", service.SAMPLE_MEMBERS)
    monkeypatch.setattr(service, "BEST_MEMBERS", ("lightgbm", "chronos2_tuned"))
    root = published.data_dir
    tuned = service.stored_forecasts(root)["ridge"]
    service.store_forecasts(root, "chronos2_tuned", tuned)
    monkeypatch.setattr(service, "PRETRAINED_SOURCE", {"hybrid": "chronos2_tuned"})
    seen = {}
    monkeypatch.setattr(service, "publish", lambda _root, tables, *_: seen.update(tables))
    try:
        service.forecast_and_publish(published, service.sample_scope(TODAY), LAST_FORECAST)
    finally:
        for name in ("chronos2_tuned", service.CPU_MODEL):
            (root / "backtest" / f"{name}.parquet").unlink(missing_ok=True)
    assert {"ensemble", service.CPU_MODEL, "ridge", "lightgbm", "chronos2_tuned"} <= set(seen)
    weights = pl.read_parquet(root / "ensemble_weights.parquet")
    assert "chronos2_tuned" in weights.columns


def test_two_writers_take_turns(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, _env_file=None)
    order: list[str] = []

    def second() -> None:
        with service.only_writer(settings):
            order.append("second")

    with service.only_writer(settings):
        waiting = Thread(target=second)
        waiting.start()
        time.sleep(0.2)
        order.append("first")
    waiting.join(timeout=5)
    assert order == ["first", "second"]


def test_a_missing_reference_forecast_does_not_stop_the_download(tmp_path, monkeypatch) -> None:
    done = []

    def curves(_settings, kind: str, *_: object) -> None:
        if kind == "operator_forecast":
            raise SourceUnavailableError("down")
        done.append(kind)

    monkeypatch.setattr(service, "check_source", lambda _s: None)
    monkeypatch.setattr(service, "update_curves", curves)
    monkeypatch.setattr(service, "update_weather", lambda *_: done.append("weather"))
    service.download(Settings(data_dir=tmp_path, _env_file=None), TODAY, TODAY)
    assert done == ["demand", "weather"]


def test_measured_weather_is_compared_with_forecasts(published, monkeypatch) -> None:
    monkeypatch.setattr(ablation, "MODEL", "ridge")
    root = published.data_dir
    store = Store(root)
    store.write_table(ablation.MEASURED, store.read_table("weather_forecast"))
    period = Period(TODAY - timedelta(days=14), TODAY)
    table = ablation.perfect_weather(root, date(2025, 8, 20), period)
    assert table.columns == ["zone", "forecast_weather", "measured_weather"]
    assert set(table["zone"]) == set(SIZES)
    assert (table["measured_weather"] < 5).all()


def test_large_answers_are_compressed(client: TestClient) -> None:
    assert client.get("/api/forecast/national").headers["Content-Encoding"] == "gzip"
    assert "Content-Encoding" not in client.get("/api/health").headers


def test_ensemble_weights_sum_to_one(published: Settings) -> None:
    weights = pl.read_parquet(published.data_dir / "ensemble_weights.parquet")
    totals = weights.select(pl.sum_horizontal(pl.exclude("zone", "start"))).to_series()
    assert totals.to_numpy() == pytest.approx(1)


def test_the_dashboard_opens_for_page_addresses_only(tmp_path) -> None:
    (tmp_path / "index.html").write_text("<title>GridCast</title>", encoding="utf-8")
    target = api.FastAPI()
    api.mount_dashboard(target, tmp_path)
    client = TestClient(target)
    assert client.get("/leaderboard").text == "<title>GridCast</title>"
    assert client.get("/missing.js").status_code == 404
    assert client.get("/api/missing").status_code == 404


def test_the_static_export_answers_like_the_server(
    client: TestClient, published: Settings, tmp_path
) -> None:
    export_static(published.data_dir / "app", tmp_path, days=3)
    for name, address in {
        "zones": "zones",
        "leaderboard": "leaderboard",
        f"forecast/tenerife/{TODAY}": f"forecast/tenerife?day={TODAY}",
        "backtest/national/ridge": "backtest/national?model=ridge",
    }.items():
        stored = json.loads((tmp_path / f"{name}.json").read_text(encoding="utf-8"))
        assert stored == client.get(f"/api/{address}").json()
    factors = json.loads(
        (tmp_path / f"scenario/national/{LAST_FORECAST}.json").read_text(encoding="utf-8")
    )
    assert factors["0"] == [1.0] * 24


def test_scores_are_printed_per_system(published: Settings) -> None:
    text = service.score_matrix(published, "mase")
    for word in ("national", "tenerife", "GridCast ensemble", "Same hour last week"):
        assert word in text


def test_weekly_forecasts_are_replayed_for_every_lead(published: Settings) -> None:
    period = Period(date(2025, 11, 3), date(2025, 11, 17))
    table = run_week_ahead(published.data_dir, date(2025, 8, 20), period)
    assert table["lead"].unique().sort().to_list() == list(range(1, 8))
    assert set(table["issue"].dt.weekday().to_list()) == {ISSUE_WEEKDAY + 1}
    scores = score_week_ahead(table)
    assert (scores["mape"] < 3).all()


def test_scope_follows_the_stored_history(published: Settings) -> None:
    assert service.current_scope(published, TODAY) == service.sample_scope(TODAY)
    assert service.is_published(published)


def test_daily_job_runs_after_the_issue_time_and_survives_a_failure(monkeypatch) -> None:
    job = scheduler.build_scheduler().get_jobs()[0]
    fields = {f.name: str(f) for f in job.trigger.fields}
    assert (fields["hour"], fields["minute"]) == ("10-22", "5")
    now = datetime(2025, 11, 20, 10, 5, tzinfo=ZONES["peninsula"].tz)
    for newest, at, missed in [
        (date(2025, 11, 20), now, True),
        (date(2025, 11, 20), now.replace(minute=4), False),
        (date(2025, 11, 21), now, False),
        (None, now, True),
    ]:
        monkeypatch.setattr(service, "newest_published_day", lambda _s, day=newest: day)
        assert scheduler.missed_today(Settings(_env_file=None), at) is missed
    calls = []

    def broken(*_: object) -> None:
        calls.append(1)
        raise RuntimeError("the network is down")

    monkeypatch.setattr(service, "current_scope", broken)
    monkeypatch.setattr(scheduler, "missed_today", lambda *_: True)
    scheduler.daily_job()
    assert calls == [1]
    monkeypatch.setattr(scheduler, "missed_today", lambda *_: False)
    scheduler.daily_job()
    assert calls == [1]


@pytest.mark.parametrize("pause", [0, 40])
def test_refresh_downloads_every_day_since_the_newest_one(monkeypatch, pause: int) -> None:
    seen = {}
    newest = date.today() - timedelta(days=pause)
    monkeypatch.setattr(service, "newest_complete_day", lambda _root: newest)
    monkeypatch.setattr(service, "download", lambda _s, start, today: seen.update(a=(start, today)))
    monkeypatch.setattr(
        service, "forecast_and_publish", lambda _s, _scope, last: seen.update(last=last)
    )
    service.refresh(Settings(_env_file=None), service.sample_scope(date.today()))
    start, today = seen["a"]
    assert (newest - start).days == service.REFRESH_DAYS
    assert today >= newest
    assert seen["last"] == today + timedelta(days=1)


def test_quality_names_every_flagged_period(client: TestClient) -> None:
    flagged = client.get("/api/quality/national").json()["flagged"]
    assert [period["start"][:10] for period in flagged] == ["2020-03-14", "2025-04-28"]
    assert all(period["reason"] and period["source"] for period in flagged)
