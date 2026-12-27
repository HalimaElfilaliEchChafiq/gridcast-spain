"""Every command calls the right service with the right dates."""

from datetime import date, timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from gridcast import cli
from gridcast.data.curves import SourceUnavailableError
from gridcast.settings import Settings

TODAY = cli.service.today_in_spain()
SETTINGS = Settings(_env_file=None)


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    seen: list[tuple] = []

    def record(name: str):
        return lambda *args, **_: seen.append((name, *args[1:]))

    monkeypatch.setattr(cli, "get_settings", lambda: SETTINGS)
    for name in ("download", "forecast_and_publish", "train", "refresh"):
        monkeypatch.setattr(cli.service, name, record(name))
    for name in ("update_curves", "update_weather"):
        monkeypatch.setattr(cli, name, record(name))
    monkeypatch.setattr(cli, "run_forever", lambda: seen.append(("schedule",)))
    monkeypatch.setattr(cli.uvicorn, "run", lambda *_, **options: seen.append(("serve", options)))
    monkeypatch.setattr(cli, "export_static", lambda _source, folder, days: len([folder, days]))
    return seen


def run(*arguments: str) -> str:
    result = CliRunner().invoke(cli.app, list(arguments), catch_exceptions=False)
    assert result.exit_code == 0, result.output
    return result.output


def test_data_downloads_the_whole_history(calls: list[tuple]) -> None:
    run("data")
    assert calls == [("download", date(2018, 1, 1), TODAY)]


def test_single_sources_accept_a_period(calls: list[tuple]) -> None:
    period = ("--start", "2025-01-01", "--end", "2025-02-01")
    run("demand", *period, "--zone", "ceuta")
    run("operator-forecast", *period, "--zone", "ceuta")
    run("weather", *period)
    first, last = date(2025, 1, 1), date(2025, 2, 1)
    assert calls == [
        ("update_curves", "demand", ["ceuta"], first, last),
        ("update_curves", "operator_forecast", ["ceuta"], first, last),
        ("update_weather", first, last),
    ]


def test_backtest_and_train_end_on_the_chosen_day(calls: list[tuple]) -> None:
    run("backtest", "--last-day", "2025-12-25")
    run("train", "--last-day", "2025-12-25", "--model", "gru")
    assert calls[0] == ("forecast_and_publish", cli.service.full_scope(), date(2025, 12, 25))
    assert calls[1] == ("train", date(2025, 12, 25), ["gru"])


def test_the_sample_is_skipped_when_forecasts_exist(
    calls: list[tuple], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli.service, "is_published", lambda _: True)
    assert "already published" in run("sample", "--if-empty")
    assert calls == []
    run("sample")
    assert [c[0] for c in calls] == ["download", "forecast_and_publish"]
    assert calls[1][2] == TODAY + timedelta(days=1)


def test_an_unreachable_source_is_one_clear_line(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*_: object) -> None:
        raise SourceUnavailableError("the service does not answer")

    monkeypatch.setattr(cli.service, "download", blocked)
    result = CliRunner().invoke(cli.app, ["data"])
    assert result.exit_code == 1
    assert "does not answer" in result.output
    assert "Traceback" not in result.output


def test_the_other_commands_start(calls: list[tuple], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli.service, "current_scope", lambda *_: "scope")
    run("refresh")
    run("schedule")
    run("serve", "--port", "9000")
    monkeypatch.setattr(cli.service, "week_ahead_scores", lambda _, last: f"until {last}")
    assert "until 2025-12-25" in run("week-ahead", "--last-day", "2025-12-25")
    monkeypatch.setattr(cli.service, "perfect_weather_scores", lambda _, last: f"weather {last}")
    assert "weather 2025-12-25" in run("perfect-weather", "--last-day", "2025-12-25")
    assert calls[0] == ("refresh", "scope")
    assert calls[1] == ("schedule",)
    assert calls[2][1]["port"] == 9000
    assert str(Path("site")) in run("export", "site")
