# 0001. Forecasts are issued at 10:00 on the day before

Date checked: 2026-12-26. Status: accepted.

## Context

A backtest is only worth something if it repeats the conditions of real use. A feature that was not
published when the forecast was made turns the backtest into a cheat, and the most common ones are
easy to miss: measured weather, an average that includes the target day, the last hours of the day
on which the forecast is made.

## Options considered

1. Issue at midnight. Simple, but nobody plans at midnight and the whole issue day would be known.
2. Issue at 10:00 Madrid time on the day before, ahead of the day-ahead market, which closes at noon.
3. Issue in the evening. More data, but too late for the market.

## Decision

Option 2, with 30 minutes allowed for the newest hour to be published. The horizon therefore covers
14 to 38 hours. `gridcast.features.build.issue_time` is the only place that defines it.

A test builds the features twice: once from the real data, and once after replacing everything
published later than the issue time with noise. Both tables must be identical. The same test runs
for the inputs of the neural and pretrained models.

## Consequences

- Only the first hours of the issue day are known (nine in mainland Spain, eight in the Canary
  Islands).
- The newest complete day is two days before the target day, so the shortest daily lag is two days.
- Results are not comparable with studies that issue at midnight; ours are harder to reach.
