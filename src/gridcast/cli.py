"""Command line entry point."""

from datetime import date, datetime
from typing import Annotated

import typer

from gridcast.data.pipeline import update_curves, update_weather
from gridcast.settings import get_settings
from gridcast.zones import ZONES

app = typer.Typer(no_args_is_help=True, add_completion=False)
HISTORY_START = "2018-01-01"
FORECAST_HISTORY_START = "2024-01-01"


def _day(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


@app.command()
def demand(
    start: str = HISTORY_START,
    end: Annotated[str, typer.Option(help="First day not included; default today.")] = "",
    zone: Annotated[list[str] | None, typer.Option()] = None,
) -> None:
    """Download and check hourly demand."""
    last = _day(end) if end else date.today()
    update_curves(get_settings(), "demand", zone or list(ZONES), _day(start), last)


@app.command("operator-forecast")
def operator_forecast(
    start: str = FORECAST_HISTORY_START,
    end: str = "",
    zone: Annotated[list[str] | None, typer.Option()] = None,
) -> None:
    """Download the grid operator's own demand forecast, the reference to compare with."""
    last = _day(end) if end else date.today()
    update_curves(get_settings(), "operator_forecast", zone or list(ZONES), _day(start), last)


@app.command()
def weather(start: str = HISTORY_START, end: str = "") -> None:
    """Download observed weather and archived weather forecasts."""
    update_weather(get_settings(), _day(start), _day(end) if end else date.today())


if __name__ == "__main__":
    app()
