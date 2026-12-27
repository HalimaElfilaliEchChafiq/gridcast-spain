# 0006. Weights and intervals are learned from recent past errors

Status: accepted.

## Context

Combining different kinds of models is the most reliable way to lower the error. The risk is to pick
the weights while looking at the test year.

## Decision

- Every choice is made on the validation year. The test year only measures the result.
- A neural network joins the average only if it lowers the mean error of the twelve systems by at
  least 0.5 % and that of the peninsula significantly. On August to December 2025, N-HiTS lowered the
  mean by 1.1 % and the peninsula by 3.5 % (p = 0.044). TFT added 0.3 % on top and GRU nothing, so
  they stay in the leaderboard only. The evidence is modest: five months, and seven combinations
  compared. N-HiTS was added after the test year had first been scored without it.
- The replay starts 215 days before the scored year: 120 days of forecasts to learn the first weights
  from, then 90 days for the first intervals, and a small margin.
- For each zone and each week, non-negative weights that sum to one are fitted on the preceding 120
  days, then pulled 15 % towards equal weights.
- Part of the relative error of the latest complete days is carried over to the next forecast.
- Intervals are conformal: quantiles of recent relative errors per hour of the day, adjusted until the
  past coverage matches the nominal level.

All three steps read only days that were complete at the issue time. A test changes later values and
expects the same answer.

## Consequences

- The published system adapts by itself; nothing is hand-tuned per zone.
- After a sudden change, intervals need some weeks to widen or shrink.
