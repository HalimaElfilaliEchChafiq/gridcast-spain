"""Read access to the published forecasts; everything is loaded once and kept in memory."""

from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np
import polars as pl

from gridcast.backtest.metrics import QUANTILE_COLUMNS, mape
from gridcast.data.abnormal import ABNORMAL_PERIODS, reason_for
from gridcast.data.calendar import holiday_name, holiday_share
from gridcast.features.build import issue_time
from gridcast.serving import schemas as s
from gridcast.zones import ZONES

FINAL_MODEL = "ensemble"
NAIVE_MODEL = "seasonal_naive_week"
API_QUANTILES = ("q025", "q10", "q25", "q50", "q75", "q90", "q975")
NORMAL_REACH_DAYS = 14
PUBLISH_MARKER = "published.txt"
# Raise it when the published tables change shape, so that older ones are made again.
PUBLISH_FORMAT = 1
RESIDUAL_LIMIT = 10.0
RESIDUAL_BINS = 41
SEASONS = {
    month: name
    for name, months in {
        "Winter": (12, 1, 2),
        "Spring": (3, 4, 5),
        "Summer": (6, 7, 8),
        "Autumn": (9, 10, 11),
    }.items()
    for month in months
}
MAJOR_HOLIDAY = 0.5
LOOK_BACK_DAYS = 7


class NotPublishedError(LookupError):
    """The requested day, zone or model has no stored forecast."""


@dataclass
class Repository:
    """Tables written by ``gridcast backtest``."""

    root: Path
    forecasts: pl.DataFrame = field(init=False)
    hours: pl.DataFrame = field(init=False)
    scores: pl.DataFrame = field(init=False)
    normals: pl.DataFrame = field(init=False)
    quality: pl.DataFrame = field(init=False)

    def __post_init__(self) -> None:
        if published_day(self.root) is None:
            raise FileNotFoundError(
                "No forecast is published yet. Run `gridcast sample` for the quick "
                "option or `gridcast backtest` for the whole history."
            )
        for name in ("forecasts", "hours", "scores", "normals", "quality"):
            setattr(self, name, pl.read_parquet(self.root / f"{name}.parquet"))
        self._days = {
            (str(zone), day): part
            for (zone, day), part in self.forecasts.filter(pl.col("model") == FINAL_MODEL)
            .join(self.hours, on=["zone", "ts"], how="left")
            .sort("ts")
            .group_by("zone", "day", maintain_order=True)
        }

    @property
    def span(self) -> tuple[date, date]:
        """Return the first and last day with a final forecast."""
        days = [day for _, day in self._days]
        return min(days), max(days)

    def zones(self) -> list[s.ZoneInfo]:
        """Return every zone with the headline scores of its final forecast."""
        best = {
            r["zone"]: r for r in self.scores.iter_rows(named=True) if r["model"] == FINAL_MODEL
        }
        operator = {r["zone"]: r["mape"] for r in self.scores.iter_rows(named=True)
                    if r["model"] == "operator"}  # fmt: skip
        return [
            s.ZoneInfo(
                key=z.key, name=z.name, timezone=z.timezone, model=FINAL_MODEL,
                mape=best[z.key]["mape"], mase=best[z.key]["mase"],
                operator_mape=operator.get(z.key),
            )
            for z in ZONES.values()
            if z.key in best
        ]  # fmt: skip

    def day_table(self, zone: str, day: date) -> pl.DataFrame:
        """Return the hours of one final forecast."""
        try:
            return self._days[zone, day]
        except KeyError:
            raise NotPublishedError(f"No forecast for zone '{zone}' on {day}") from None

    def day(self, zone_key: str, day: date) -> s.DayForecast:
        """Return one day with actuals, the operator's forecast and errors."""
        table = self.day_table(zone_key, day)
        zone = ZONES[zone_key]
        median = table["q0.5"].to_numpy()
        peak = int(np.argmax(median))
        renamed = table.rename(dict(zip(QUANTILE_COLUMNS, API_QUANTILES, strict=True)))
        points = [
            s.HourPoint.model_validate({k: row.get(k) for k in s.HourPoint.model_fields})
            for row in renamed.iter_rows(named=True)
        ]
        return s.DayForecast(
            zone=zone_key,
            day=day,
            issued_at=issue_time(day, 1),
            timezone=zone.timezone,
            holiday=holiday_name(zone, day),
            abnormal=reason_for(zone_key, table["ts"][0], table["ts"][-1]),
            peak=float(median[peak]),
            peak_hour=int(table["hour"][peak]),
            energy=float(median.sum()),
            mape=_error(table, "q0.5"),
            operator_mape=_error(table, "operator"),
            naive_mape=_error(table, "naive"),
            hours=points,
        )

    def overview(self, day: date) -> s.Overview:
        """Compare every zone's forecast with the normal level for that time of the year."""
        first, last = self.span
        zones = []
        for zone in ZONES.values():
            if (zone.key, day) not in self._days:
                continue
            table = self._days[zone.key, day]
            median = table["q0.5"].to_numpy()
            peak = int(np.argmax(median))
            normal = self._normal(zone.key, day)
            latest = self._latest_error(zone.key, day)
            zones.append(
                s.ZoneOverview(
                    key=zone.key,
                    name=zone.name,
                    peak=float(median[peak]),
                    peak_low=float(table["q0.1"][peak]),
                    peak_high=float(table["q0.9"][peak]),
                    peak_hour=int(table["hour"][peak]),
                    energy=float(median.sum()),
                    versus_normal=(float(median.mean()) / normal - 1) * 100 if normal else None,
                    actual_peak=_complete_peak(table),
                    mape=_error(table, "q0.5"),
                    latest_mape=latest[1] if latest else None,
                    latest_day=latest[0] if latest else None,
                    shape=[round(float(v), 3) for v in median],
                )
            )
        if not zones:
            raise NotPublishedError(f"No forecast on {day}")
        holiday = holiday_name(ZONES["national"], day)
        return s.Overview(day=day, first_day=first, last_day=last, holiday=holiday, zones=zones)

    def _latest_error(self, zone: str, before: date) -> tuple[date, float] | None:
        """Return the newest day before ``before`` whose demand is complete, and its error.

        Today is never complete, so for tomorrow's forecast this is usually yesterday.
        """
        for back in range(1, LOOK_BACK_DAYS + 1):
            day = before - timedelta(days=back)
            table = self._days.get((zone, day))
            if table is None or table["actual"].null_count():
                continue
            error = _error(table, "q0.5")
            if error is not None:
                return day, error
        return None

    def _normal(self, zone: str, day: date) -> float | None:
        row = self.normals.filter(
            pl.col("zone") == zone,
            pl.col("day_of_year") == day.timetuple().tm_yday,
            pl.col("weekday") == day.weekday(),
        )
        return None if row.is_empty() else float(row["normal"][0])

    def leaderboard(self) -> list[s.ModelScore]:
        """Return every model in every zone."""
        return [s.ModelScore(**row) for row in self.scores.iter_rows(named=True)]

    def models(self) -> list[str]:
        """Return the models with stored forecasts."""
        return self.forecasts["model"].unique().sort().to_list()

    def backtest(self, zone_key: str, model: str, start: date, end: date) -> s.Backtest:
        """Break the error of one model down by hour, weekday, season and holiday.

        Only the hours that every model covers count, as in the leaderboard, so that both give the
        same average.
        """
        table = (
            self.forecasts.filter(
                pl.col("zone") == zone_key,
                pl.col("model") == model,
                pl.col("day").is_between(start, end),
            )
            .join(self.hours, on=["zone", "ts"])
            .filter("scored")
            .with_columns(error=(pl.col("q0.5") / pl.col("actual") - 1) * 100)
            .with_columns(size=pl.col("error").abs(), weekday=pl.col("day").dt.weekday() - 1)
        )
        if table.is_empty():
            raise NotPublishedError(f"No '{model}' forecasts for '{zone_key}' in this period")
        zone = ZONES[zone_key]
        days = (
            table.group_by("day")
            .agg(pl.col("size").mean(), first=pl.col("ts").min(), last=pl.col("ts").max())
            .sort("day")
        )
        free = {d for d in days["day"] if holiday_share(zone, d) >= MAJOR_HOLIDAY}
        heat = table.group_by("weekday", "hour").agg(pl.col("size").mean()).sort("weekday", "hour")
        grouped = table.with_columns(
            season=pl.col("day").dt.month().replace_strict(SEASONS, return_dtype=pl.String),
            kind=pl.when(pl.col("day").is_in(list(free)))
            .then(pl.lit("Public holiday"))
            .when(pl.col("weekday") >= 5)  # noqa: PLR2004 - Saturday
            .then(pl.lit("Weekend"))
            .otherwise(pl.lit("Workday")),
        )
        groups = [
            s.ErrorGroup(group=group, label=str(label), mape=value, hours=count)
            for group in ("season", "kind")
            for label, value, count in grouped.group_by(group)
            .agg(pl.col("size").mean(), pl.len())
            .sort(group)
            .iter_rows()
        ]
        error = table["error"].to_numpy()
        edges = np.linspace(-RESIDUAL_LIMIT, RESIDUAL_LIMIT, RESIDUAL_BINS + 1)
        counts, _ = np.histogram(np.clip(error, -RESIDUAL_LIMIT, RESIDUAL_LIMIT), edges)
        return s.Backtest(
            zone=zone_key,
            model=model,
            start=days["day"][0],
            end=days["day"][-1],
            mape=float(np.abs(error).mean()),
            bias=float(error.mean()),
            heatmap=[s.HeatCell(weekday=w, hour=h, mape=v) for w, h, v in heat.iter_rows()],
            days=[
                s.DayError(
                    day=d,
                    mape=v,
                    holiday=holiday_name(zone, d) if d in free else None,
                    event=reason_for(zone_key, first, last),
                )
                for d, v, first, last in days.iter_rows()
            ],
            groups=groups,
            residuals=[
                s.ResidualBin(centre=float(c), share=float(n / len(error) * 100))
                for c, n in zip((edges[1:] + edges[:-1]) / 2, counts, strict=True)
            ],
        )

    def zone_quality(self, zone: str) -> s.Quality:
        """Return the completeness of every day of one zone."""
        table = self.quality.filter(pl.col("zone") == zone).drop("zone").sort("day")
        if table.is_empty():
            raise NotPublishedError(f"No quality report for zone '{zone}'")
        days = [s.QualityDay(**row) for row in table.iter_rows(named=True)]
        complete = sum(d.hours == d.expected for d in days)
        flagged = [
            s.FlaggedPeriod(start=p.start, end=p.end, reason=p.reason, source=p.source)
            for p in ABNORMAL_PERIODS
            if p.covers(zone)
        ]
        return s.Quality(
            zone=zone, complete_days=complete, total_days=len(days), days=days, flagged=flagged
        )


def _complete_peak(table: pl.DataFrame) -> float | None:
    """Return the highest measured hour of a finished day."""
    highest = table["actual"].max()
    return (
        float(highest) if isinstance(highest, float) and not table["actual"].null_count() else None
    )


def _error(table: pl.DataFrame, column: str) -> float | None:
    known = table.drop_nulls(["actual", column])
    if known.height < table.height or known.is_empty():
        return None
    return mape(known["actual"].to_numpy(), known[column].to_numpy())


def published_day(root: Path) -> date | None:
    """Return the last day of a finished publication that this version can read."""
    marker = root / PUBLISH_MARKER
    if not marker.exists():
        return None
    day, _, version = marker.read_text(encoding="utf-8").strip().partition(" ")
    return date.fromisoformat(day) if version == str(PUBLISH_FORMAT) else None


def published_at(root: Path) -> int:
    """Return a stamp that changes when new forecasts are published."""
    marker = root / PUBLISH_MARKER
    return marker.stat().st_mtime_ns if published_day(root) else 0


@lru_cache(maxsize=1)
def _load(root: Path, _stamp: int) -> Repository:
    return Repository(root)


def open_repository(root: Path) -> Repository:
    """Return the shared repository; it is read again after every publication."""
    return _load(root, published_at(root))
