"""Week-ahead forecasts of daily demand, issued once a week.

Each of the seven days ahead has its own model, trained on rows built for exactly that lead time.
The hourly forecasts are averaged into one value per local day.
"""

from collections.abc import Callable, Mapping
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from gridcast.backtest.dataset import build_dataset
from gridcast.backtest.metrics import mape
from gridcast.backtest.protocol import Period
from gridcast.backtest.run import run_tabular
from gridcast.data.store import Store
from gridcast.features.build import TARGET
from gridcast.models.hybrid import LinearStart
from gridcast.models.linear import SplineRidge
from gridcast.models.tabular import PerZone, TabularModel

LEADS = range(1, 8)
ISSUE_WEEKDAY = 0
REFIT_DAYS = 28
MEMBERS: Mapping[str, Callable[[], TabularModel]] = {
    "ridge": SplineRidge,
    "linear_trees": lambda: PerZone(LinearStart),
}


def daily_mean(table: pl.DataFrame, column: str) -> pl.DataFrame:
    """Average the hours of each complete local day; days with a missing hour are left out."""
    return (
        table.group_by("zone", "day")
        .agg(pl.col(column).mean(), missing=pl.col(column).is_null().any())
        .filter(~pl.col("missing"))
        .drop("missing")
    )


def run_lead(root: Path, first_day: date, period: Period, lead: int) -> pl.DataFrame:
    """Return daily actuals, forecasts and the seasonal naive for one lead time."""
    features = build_dataset(root, first_day, period.end, lead, Store(root).zones("demand"))
    folder = root / "backtest" / "week_ahead" / f"lead={lead}"
    paths = [
        run_tabular(name, make, features, period, folder, REFIT_DAYS)
        for name, make in MEMBERS.items()
    ]
    issued = pl.col("day").dt.weekday() - 1 == (ISSUE_WEEKDAY + lead) % 7
    rows = features.filter(issued, pl.col("day").is_between(period.start, period.end, "left"))
    blend = paths[0].select("zone", "ts", "day", pl.col("q0.5").alias("a"))
    for other in paths[1:]:
        blend = blend.join(other.select("zone", "ts", b="q0.5"), on=["zone", "ts"]).select(
            "zone", "ts", "day", a=(pl.col("a") + pl.col("b")) / 2
        )
    joined = rows.select("zone", "ts", "day", TARGET, naive="lag_7d").join(
        blend.drop("day"), on=["zone", "ts"]
    )
    daily = daily_mean(joined, TARGET)
    for column in ("a", "naive"):
        daily = daily.join(daily_mean(joined, column), on=["zone", "day"])
    return daily.rename({"a": "forecast", TARGET: "actual"}).with_columns(
        lead=pl.lit(lead, pl.Int32), issue=pl.col("day") - timedelta(days=lead)
    )


def run_week_ahead(root: Path, first_day: date, period: Period) -> pl.DataFrame:
    """Replay every weekly issue of the period and store the daily forecasts."""
    table = pl.concat([run_lead(root, first_day, period, lead) for lead in LEADS])
    table.write_parquet(root / "backtest" / "week_ahead" / "daily.parquet")
    return table


def score_week_ahead(table: pl.DataFrame) -> pl.DataFrame:
    """Return the daily error per zone, for the forecast and for the same day last week.

    ``mae_ratio`` divides the two mean absolute errors over the same days.
    """
    rows = []
    for (zone,), part in table.group_by("zone", maintain_order=True):
        actual = part["actual"].to_numpy()
        model, naive = part["forecast"].to_numpy(), part["naive"].to_numpy()
        rows.append(
            {
                "zone": zone,
                "days": part.height,
                "mape": mape(actual, model),
                "naive_mape": mape(actual, naive),
                "mae_ratio": float(np.abs(actual - model).mean() / np.abs(actual - naive).mean()),
            }
        )
    return pl.DataFrame(rows)
