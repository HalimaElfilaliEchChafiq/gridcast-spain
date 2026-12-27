# Architecture

![Components of GridCast Spain, from the data sources to the grid planner](images/architecture.png)

## Context

A grid planner needs the demand of the next day before the day-ahead market closes at noon. GridCast
Spain answers at 10:05 every morning for twelve series: Spain, the peninsula, the Balearic Islands,
the Canary Islands as a whole, their six separate systems, Ceuta and Melilla.

Three public sources feed it. None of them needs an account.

| Source | What it gives | Access |
|---|---|---|
| Red Eléctrica de España, demand curves | demand every five minutes since 2018 or 2019 | one request per system and day |
| Open-Meteo | weather forecasts as they were issued, reanalysis for older years | one request per city and year |
| `holidays` library | national and regional public holidays | computed locally |

## Components

| Component | Package | Responsibility |
|---|---|---|
| Data pipeline | `gridcast.data` | downloads, caches raw answers, aggregates to hours, checks and stores them |
| Feature builder | `gridcast.features` | turns history into one row per target hour with the issue-time cutoff |
| Models | `gridcast.models` | baselines, linear, tree, neural and pretrained models behind two interfaces |
| Backtester | `gridcast.backtest` | rolling folds, checkpoints, scores, significance tests |
| Ensemble | `gridcast.models.ensemble`, `.correction`, `.intervals` | weights, recent-error correction, conformal intervals |
| Publisher | `gridcast.serving.publish` | writes the compact tables that the API reads |
| API | `gridcast.serving.api` | read-only answers and the what-if endpoint |
| Dashboard | `web/` | React application, served by the API or as static files |
| Scheduler | `gridcast.scheduler` | runs the refresh every day at 10:05 Madrid time, and every hour after a failure |

## The life of a forecast

1. The scheduler downloads everything since ten days before the newest stored day. The source may
   still correct recent days, and a pause of the scheduler leaves no gap.
2. Demand is validated: no duplicates, plausible range for the zone, 23, 24 or 25 local hours per day.
   Gaps stay gaps, and an impossible value becomes one. Hours in which a meter repeats the same value
   for four hours or more are not scored; they stay in the training data, where they are under
   0.3 % of the hours of Ceuta and Melilla and none elsewhere.
3. The feature builder makes one row for each hour of tomorrow. `issue_time()` is the cutoff; anything
   published later cannot enter ([ADR 0001](adr/0001-issue-time.md),
   [ADR 0002](adr/0002-weather-as-forecast.md)).
4. Every member of the ensemble forecasts tomorrow. Finished backtest folds come from checkpoints, so
   only the newest fold is computed.
5. The ensemble weighs the members by their errors in the latest 120 days, carries over part of the
   recent error, and adds calibrated intervals
   ([ADR 0006](adr/0006-combination-and-intervals.md)).
6. The publisher writes Parquet tables and, last, a marker file. The API notices the new marker and
   loads the tables again without a restart.

Finished folds are reused only when nothing they depend on has changed. The file name of each fold
carries a digest of every feature value and target up to the end of the fold and of the settings of the
model, including the revision of pretrained weights.

Scores compare models on the same hours: an hour counts only when every model of that system has
forecast it, and a model with less than 98 % of the hours is left out of the ranking.

## Two kinds of models, two interfaces

- `TabularModel.fit(rows)` and `.predict(rows)` for ridge regression, random forest, LightGBM, CatBoost
  and the combined model.
- `SequenceModel.predict(windows)` for statistical, neural and pretrained models. A `Window` is cut at
  the issue time before a model sees it.

The backtester only knows these two interfaces. A new model is one entry in `TABULAR`
(`backtest/pipeline.py`) or `SEQUENCE` (`backtest/sequence_plans.py`).

## Storage

```text
data/
  demand/zone=<zone>/year=<year>/part.parquet
  operator_forecast/zone=<zone>/year=<year>/part.parquet
  weather_observed.parquet, weather_forecast.parquet
  cache/          raw answers of the sources
  backtest/       one file per model, plus one file per finished fold
  app/            what the API reads
  reports/        completeness per zone
```

Timestamps are stored in UTC. Days are always local: `Europe/Madrid`, or `Atlantic/Canary` for the
Canary Islands. DuckDB runs SQL on the demand files:

```sh
uv run gridcast query "SELECT zone, max(value) AS record FROM demand GROUP BY zone"
```

Only one process at a time downloads or publishes. A file lock makes a second one wait, for example
when the daily refresh starts during a long download. `train` and `compare` only add backtest files, so
they do not hold the lock. Readers never see half a file, because each table is written
next to the final one and then replaces it.

## Hosting without a server

`scripts/export_static.ps1` (or `make static`) builds the dashboard as plain files that hold the
published forecasts of the last 90 days. Upload `web/dist-static` to the root of any static host; an address with
a folder, such as `example.com/gridcast/`, does not work. The what-if page
then interpolates between stored scenarios instead of asking the model.

## Containers

One image serves every role; only the command differs.

| Service | Command | When it runs |
|---|---|---|
| `sample` | `gridcast sample --if-empty` | first start only |
| `app` | `gridcast serve` | always |
| `scheduler` | `gridcast schedule` | always, works from 10:05 until tomorrow has a forecast |
| `data`, `backtest` | `gridcast data`, `gridcast backtest` | on request, profile `full` |
| `train` | `gridcast train` | on request, profile `gpu`, own image with PyTorch |

The services share one volume. They run without root rights and without Linux capabilities.
