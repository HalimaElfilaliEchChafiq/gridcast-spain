# 0006. Weights and intervals are learned from recent past errors

Status: accepted.

## Context

Combining different kinds of models is the most reliable way to lower the error. The risk is to pick
the weights while looking at the test year.

## Decision

- Every model is replayed over two years. The first is the validation year, used for every choice;
  the second is the test year, looked at once.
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
