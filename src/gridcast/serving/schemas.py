"""Response shapes of the public API; the web client generates its types from them."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class ZoneInfo(BaseModel):
    """One electricity system."""

    key: str
    name: str
    timezone: str
    model: str
    mape: float
    mase: float
    operator_mape: float | None


class HourPoint(BaseModel):
    """One hour of a forecast with everything known about it."""

    ts: datetime
    hour: int
    actual: float | None
    operator: float | None
    temperature: float | None
    q025: float
    q10: float
    q25: float
    q50: float
    q75: float
    q90: float
    q975: float


class DayForecast(BaseModel):
    """The forecast of one local day."""

    zone: str
    day: date
    issued_at: datetime
    timezone: str
    holiday: str | None
    abnormal: str | None
    peak: float
    peak_hour: int
    energy: float = Field(description="Forecast energy of the day, MWh")
    mape: float | None
    operator_mape: float | None
    naive_mape: float | None
    hours: list[HourPoint]


class ZoneOverview(BaseModel):
    """The next day of one zone compared with what is normal for the season."""

    key: str
    name: str
    peak: float
    peak_low: float = Field(description="Lower end of the 80 % range in the peak hour")
    peak_high: float = Field(description="Upper end of the 80 % range in the peak hour")
    peak_hour: int
    energy: float
    versus_normal: float | None = Field(
        description="Forecast energy against the seasonal normal, percent; needs a year of history"
    )
    actual_peak: float | None = Field(description="Highest measured hour, once the day is complete")
    mape: float | None = Field(description="Error of this day, once it is complete")
    latest_mape: float | None = Field(description="Error of the newest complete day before it")
    latest_day: date | None
    shape: list[float]


class Overview(BaseModel):
    """Everything on the first screen."""

    day: date
    first_day: date
    last_day: date
    holiday: str | None = Field(description="Public holiday for most of the country")
    zones: list[ZoneOverview]


class ModelScore(BaseModel):
    """One model in one zone over the evaluation year."""

    model: str
    label: str
    family: str
    zone: str
    hours: int = Field(description="Hours that every model of the zone has forecast")
    mae: float
    rmse: float
    mape: float
    smape: float
    mase: float
    crps: float | None
    coverage_80: float | None
    coverage_95: float | None
    better_than_naive: bool | None = Field(
        description="Diebold-Mariano at 5 % against the weekly seasonal naive"
    )
    against_ensemble: Literal["better", "worse", "unclear"] | None = Field(
        description="Diebold-Mariano at 5 % against the published ensemble"
    )


class HeatCell(BaseModel):
    """Mean error of one weekday and hour."""

    weekday: int
    hour: int
    mape: float


class DayError(BaseModel):
    """Mean error of one day."""

    day: date
    mape: float
    holiday: str | None
    event: str | None = Field(description="Known event that explains an unusual day")


class ErrorGroup(BaseModel):
    """Mean error of one group of hours."""

    group: str
    label: str
    mape: float
    hours: int


class ResidualBin(BaseModel):
    """One bar of the error distribution."""

    centre: float
    share: float


class Backtest(BaseModel):
    """Error analysis of one model in one zone."""

    zone: str
    model: str
    start: date
    end: date
    mape: float
    bias: float
    heatmap: list[HeatCell]
    days: list[DayError]
    groups: list[ErrorGroup]
    residuals: list[ResidualBin]


class ScenarioRequest(BaseModel):
    """What to change about a day."""

    zone: str
    day: date
    temperature_change: float = Field(0, ge=-8, le=8)
    holiday: bool = False


class Scenario(BaseModel):
    """The same day with and without the change."""

    zone: str
    day: date
    base: list[float]
    changed: list[float]
    hours: list[datetime]
    peak_change: float
    energy_change: float
    evening_peak_change: float


class QualityDay(BaseModel):
    """One local day of the history."""

    day: date
    hours: int
    expected: int
    status: str


class FlaggedPeriod(BaseModel):
    """A period that models do not learn from."""

    start: datetime
    end: datetime
    reason: str
    source: str


class Quality(BaseModel):
    """Completeness of one zone's history."""

    zone: str
    complete_days: int
    total_days: int
    days: list[QualityDay]
    flagged: list[FlaggedPeriod]
