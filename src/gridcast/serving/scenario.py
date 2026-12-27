"""What-if questions: the same day, a few degrees warmer or as a public holiday.

The gradient-boosting model is evaluated twice, with the original and with the changed inputs. The
ratio between the two answers is applied to the published forecast, so a scenario without changes
returns exactly the forecast on screen.
"""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import lightgbm as lgb
import numpy as np
import numpy.typing as npt
import polars as pl

from gridcast.features.build import COOLING_BASE, HEATING_BASE, expected_change
from gridcast.models.tabular import GradientBoosting

Array = npt.NDArray[np.float64]

SHIFTED = (
    "temperature_2m", "warmest_city", "coldest_city", "day_max", "day_min", "day_mean",
    "temperature_change_ref", "temperature_change_7d", "temperature_change_2d",
)  # fmt: skip
SMOOTHED = {"temperature_mean_24h": 24, "temperature_mean_72h": 72}


def change_inputs(rows: pl.DataFrame, temperature_change: float, *, holiday: bool) -> pl.DataFrame:
    """Return the feature rows of one day under changed weather or calendar.

    The change starts at midnight of the target day, so running means follow it gradually.
    """
    temperature, shift = pl.col("temperature_2m"), temperature_change
    elapsed = pl.int_range(1, pl.len() + 1)

    def degrees_below(base: float, value: pl.Expr) -> pl.Expr:
        return (base - value).clip(lower_bound=0)

    def degrees_above(base: float, value: pl.Expr) -> pl.Expr:
        return (value - base).clip(lower_bound=0)

    heating = pl.col("heating") + (
        degrees_below(HEATING_BASE, temperature + shift) - degrees_below(HEATING_BASE, temperature)
    )
    cooling = pl.col("cooling") + (
        degrees_above(COOLING_BASE, temperature + shift) - degrees_above(COOLING_BASE, temperature)
    )
    changed = rows.with_columns(
        heating=heating.clip(lower_bound=0),
        cooling=cooling.clip(lower_bound=0),
        **{
            f"{name}_change_{span}": pl.col(f"{name}_change_{span}") + value - pl.col(name)
            for name, value in (("heating", heating), ("cooling", cooling))
            for span in ("ref", "7d", "2d")
        },
        **{name: pl.col(name) + shift for name in SHIFTED},
        **{
            name: pl.col(name) + shift * pl.min_horizontal(elapsed, pl.lit(hours)) / hours
            for name, hours in SMOOTHED.items()
        },
    ).with_columns(expected_change=expected_change())
    if holiday:
        changed = changed.with_columns(holiday_share=pl.lit(1.0), bridge_share=pl.lit(0.0))
    return changed


@dataclass
class ScenarioEngine:
    """The scenario model and the inputs of every published day."""

    model: GradientBoosting
    rows: dict[tuple[str, date], pl.DataFrame]

    @classmethod
    def load(cls, root: Path) -> "ScenarioEngine":
        """Read the model and inputs written by ``gridcast backtest``."""
        booster = lgb.Booster(model_file=str(root / "scenario_model.txt"))
        table = pl.read_parquet(root / "scenario_rows.parquet").sort("zone", "ts")
        rows = {
            (str(zone), day): part
            for (zone, day), part in table.group_by("zone", "day", maintain_order=True)
        }
        return cls(GradientBoosting(booster=booster), rows)

    def ratio(
        self, zone: str, day: date, temperature_change: float, *, holiday: bool
    ) -> Array | None:
        """Return the hourly change factor, or ``None`` when the day has no stored inputs."""
        rows = self.rows.get((zone, day))
        if rows is None:
            return None
        changed = change_inputs(rows, temperature_change, holiday=holiday)
        both = self.model.predict(pl.concat([rows, changed], how="vertical_relaxed"))
        factor: Array = both[len(rows) :] / both[: len(rows)]
        return factor
