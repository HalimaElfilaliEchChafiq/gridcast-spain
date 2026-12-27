"""Command line entry point."""

import logging
import multiprocessing
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

import structlog
import typer
import uvicorn
from typer.core import TyperGroup

from gridcast import service
from gridcast.data.curves import SourceUnavailableError
from gridcast.data.pipeline import update_curves, update_weather
from gridcast.data.store import Store
from gridcast.scheduler import run_forever
from gridcast.serving.export import EXPORT_DAYS, export_static
from gridcast.settings import get_settings
from gridcast.zones import OPERATOR_ZONES, ZONES


class Commands(TyperGroup):
    """Shows an unreachable source as one line instead of a stack trace."""

    def invoke(self, ctx: Any) -> object:
        """Run the command."""
        try:
            return super().invoke(ctx)
        except SourceUnavailableError as error:
            typer.echo(str(error), err=True)
            raise typer.Exit(1) from error


app = typer.Typer(cls=Commands, no_args_is_help=True, add_completion=False)
HISTORY_START = "2018-01-01"
FORECAST_HISTORY_START = "2024-01-01"


@app.callback()
def configure() -> None:
    """Forecast Spanish electricity demand one day ahead."""
    # Libraries that start their own processes must not copy one that already runs threads.
    multiprocessing.set_start_method("spawn", force=True)
    level = logging.getLevelNamesMapping()[get_settings().log_level.upper()]
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(level))


def _day(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


@app.command()
def demand(
    start: str = HISTORY_START,
    end: Annotated[str, typer.Option(help="First day not included; default today.")] = "",
    zone: Annotated[list[str] | None, typer.Option()] = None,
) -> None:
    """Download and check hourly demand."""
    last = _day(end) if end else service.today_in_spain()
    with service.only_writer(get_settings()):
        update_curves(get_settings(), "demand", zone or list(ZONES), _day(start), last)


@app.command("operator-forecast")
def operator_forecast(
    start: str = FORECAST_HISTORY_START,
    end: str = "",
    zone: Annotated[list[str] | None, typer.Option()] = None,
) -> None:
    """Download the grid operator's own demand forecast, the reference to compare with."""
    last = _day(end) if end else service.today_in_spain()
    with service.only_writer(get_settings()):
        update_curves(
            get_settings(), "operator_forecast", zone or list(OPERATOR_ZONES), _day(start), last
        )


@app.command()
def weather(start: str = HISTORY_START, end: str = "") -> None:
    """Download observed weather and archived weather forecasts."""
    last = _day(end) if end else service.today_in_spain()
    with service.only_writer(get_settings()):
        update_weather(get_settings(), _day(start), last)


@app.command()
def data(start: str = HISTORY_START) -> None:
    """Download everything: demand, the operator's forecast and weather."""
    service.download(get_settings(), _day(start), service.today_in_spain())
    typer.echo("Data ready. Next step: gridcast backtest")


@app.command()
def backtest(
    last_day: Annotated[str, typer.Option(help="Last day to forecast; default tomorrow.")] = "",
) -> None:
    """Replay the last year and its run-in, build the final forecast and publish it."""
    last = _day(last_day) if last_day else None
    service.forecast_and_publish(get_settings(), service.full_scope(), last)
    typer.echo("Ready. Open the dashboard to see the results.")


@app.command()
def train(
    last_day: Annotated[str, typer.Option(help="Last day to forecast; default tomorrow.")] = "",
    model: Annotated[list[str] | None, typer.Option(help="Repeat to choose models.")] = None,
) -> None:
    """Backtest the neural and pretrained models; best with an NVIDIA graphics card."""
    settings = get_settings()
    last = _day(last_day) if last_day else service.last_forecast_day(settings)
    service.train(settings, last, model or [])


@app.command()
def compare(
    last_day: Annotated[str, typer.Option(help="Last day to forecast; default tomorrow.")] = "",
    model: Annotated[list[str] | None, typer.Option(help="Repeat to choose models.")] = None,
) -> None:
    """Backtest the reference models that only appear in the leaderboard."""
    settings = get_settings()
    last = _day(last_day) if last_day else service.last_forecast_day(settings)
    service.compare(settings, last, model or [])


@app.command("week-ahead")
def week_ahead(
    last_day: Annotated[str, typer.Option(help="Last day to forecast; default yesterday.")] = "",
) -> None:
    """Replay a year of weekly forecasts of daily demand and print the errors."""
    last = _day(last_day) if last_day else service.today_in_spain() - timedelta(days=1)
    typer.echo(service.week_ahead_scores(get_settings(), last))


@app.command("perfect-weather")
def perfect_weather(
    last_day: Annotated[str, typer.Option(help="Last day of the year; default yesterday.")] = "",
) -> None:
    """Show what measured weather, which nobody has in advance, would pretend to gain."""
    last = _day(last_day) if last_day else service.today_in_spain() - timedelta(days=1)
    typer.echo(service.perfect_weather_scores(get_settings(), last))


@app.command()
def query(sql: Annotated[str, typer.Argument(help="SQL over the view `demand`.")]) -> None:
    """Run SQL on the stored demand."""
    typer.echo(Store(get_settings().data_dir).query(sql))


@app.command()
def scores(
    metric: Annotated[str, typer.Option(help="mape, mase, rmse, crps or coverage_80.")] = "mape",
) -> None:
    """Print the error of every model in every system, best model first."""
    typer.echo(service.score_matrix(get_settings(), metric))


@app.command()
def sample(
    if_empty: Annotated[bool, typer.Option(help="Do nothing when forecasts exist.")] = False,
) -> None:
    """Quick option: download the latest weeks, train small models and publish."""
    today = service.today_in_spain()
    settings = get_settings()
    if if_empty and service.is_published(settings):
        typer.echo("Forecasts are already published; nothing to do.")
        return
    service.download(settings, today - timedelta(days=service.SAMPLE_DAYS), today)
    service.forecast_and_publish(settings, service.sample_scope(today), today + timedelta(days=1))
    typer.echo("Ready. Open the dashboard to see tomorrow's forecast.")


@app.command()
def export(
    folder: Annotated[Path, typer.Argument(help="Where to write the files.")] = Path(
        "web/dist-static/static"
    ),
    days: int = EXPORT_DAYS,
) -> None:
    """Write the published forecasts as files, for a dashboard without a server."""
    count = export_static(get_settings().data_dir / "app", folder, days)
    typer.echo(f"{count} files written to {folder}")


@app.command()
def refresh() -> None:
    """Daily job: download the newest data and forecast tomorrow."""
    settings = get_settings()
    service.refresh(settings, service.current_scope(settings, service.today_in_spain()))


@app.command()
def schedule() -> None:
    """Run the daily job every morning, just after the issue time."""
    run_forever()


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8410) -> None:
    """Start the API and, when it has been built, the dashboard."""
    uvicorn.run("gridcast.serving.api:app", host=host, port=port, log_level="info")


if __name__ == "__main__":
    app()
