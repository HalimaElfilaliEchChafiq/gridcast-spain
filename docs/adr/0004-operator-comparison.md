# 0004. The operator's curve is shown as a reference, not as a rival

Date checked: 2026-12-28. Status: accepted.

## Context

The natural benchmark is the forecast of the grid operator. The public curve called "forecast" on
its demand page is accurate, so we checked when it is made.

On 28 April 2025 mainland Spain lost its supply at 12:33. A forecast made the day before cannot know
that. The published curve does: it falls together with demand from the next hour on, and it stays
near zero until the morning of the 29th.

## Decision

The curve is revised during the day, so it knows most of the day it describes. We therefore

- show it in the dashboard with the label "revised during the day itself";
- report its error next to ours, on the same hours, with this difference stated;
- never use it as a feature or as a model in the ensemble.

## Consequences

- Our forecast, fixed 14 to 38 hours ahead, is not expected to beat it, and the tables say so.
- The operator also fixes a forecast the day before, for the European transparency platform.
  Energy-Charts serves it without a key. We tested it as one more member of the ensemble and left it
  out:

  | Peninsula, mean error | Without it | With it |
  |---|---|---|
  | Validation, 25 August to 25 December 2025 | 1.49 % | 1.31 % |
  | Test year | 1.49 % | 1.49 % |

  From December 2025 on, that series falls 5 to 16 % below the measured demand around midday and
  matches it at night. The gap follows the sun, which suggests that it now leaves out solar
  self-consumption; we found no notice that confirms it. It therefore describes another quantity
  than the demand forecast here, and its error is not a fair measure of the operator's skill.
  Correcting it now would mean tuning on the test year, so we did not.
