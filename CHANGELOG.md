# Changelog

All notable changes are listed here. Versions follow [Semantic Versioning](https://semver.org).

## 1.0.0 - 2026-12-27

First public release.

### Data

- Hourly demand since 2018 for Spain, the peninsula, the Balearic Islands, the Canary Islands and
  seven of their systems, Ceuta and Melilla, from public sources without a key.
- Checks for complete local days of 23, 24 or 25 hours, duplicates and plausible values.
- Archived weather forecasts of 25 cities, weighted by population.
- A versioned table of abnormal periods, such as the blackout of 28 April 2025.

### Forecasts

- Day-ahead hourly forecasts and week-ahead daily forecasts with calibrated intervals.
- Seasonal naive, statistical, linear, tree, neural and pretrained models under one protocol.
- Rolling backtests with an issue-time cutoff, significance tests and a comparison with the grid
  operator's published forecast.

### Application

- API and dashboard: overview map, zone forecast, backtest explorer, leaderboard and what-if.
- Docker Compose stack with a quick sample, a full option, a daily refresh and a GPU option.
