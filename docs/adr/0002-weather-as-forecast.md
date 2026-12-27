# 0002. Backtests use archived weather forecasts, not measurements

Date checked: 2026-12-26. Status: accepted.

## Context

Demand depends on temperature and sunshine. Tomorrow's measured temperature does not exist when the
forecast is issued, yet using it is a common shortcut.

## Options considered

1. Reanalysis weather everywhere. Complete since 1940, but it leaks the future.
2. Open-Meteo Previous Runs API: the value that was forecast 1 to 7 days before each hour.
3. Open-Meteo Single Runs API: complete past model runs, larger downloads for the same information.

## Decision

Option 2 for every hour since its archive starts (January 2024). Older hours use reanalysis weather
and may only be used for training. For each target hour the feature builder picks the smallest lead
whose publication time, plus six hours for the model run, is earlier than the issue time.

The archive ends seven days ahead. For the seventh day of a week-ahead forecast most hours are not
published yet, so they take the forecast of the same hour one day earlier.

Each zone averages several cities by population: people use heating and air conditioning where they
live, not at the geographic centre.

## Consequences

- Validation and test never see a measurement.
- Training mixes reanalysis (before 2024) and forecasts (after). Forecasts are noisier, so weather
  effects learned from the old years are slightly too strong.
- `gridcast perfect-weather` repeats a year with measured weather, labelled as such, to show what the
  shortcut would have been worth. [PERFORMANCE.md](../PERFORMANCE.md) has the result.
- Data by Open-Meteo.com, CC BY 4.0.
