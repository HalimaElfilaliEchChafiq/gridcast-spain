"""Reference forecasts that every model has to beat."""

import polars as pl

BASELINES = {
    "seasonal_naive_week": "lag_7d",
    "seasonal_naive_day": "lag_2d",
}


def seasonal_naive(features: pl.DataFrame, name: str) -> pl.DataFrame:
    """Repeat the same hour of last week, or of the newest day that is complete at issue time."""
    return features.select(
        "zone", "ts", "day", "hour", "lead", pl.col(BASELINES[name]).alias("q0.5")
    )
