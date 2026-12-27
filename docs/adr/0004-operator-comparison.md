# 0004. The operator's curve is shown as a reference, not as a rival

Date checked: 2026-12-27. Status: accepted.

## Context

The natural benchmark is the forecast of the grid operator. The public curve called "forecast" on
its demand page is very accurate, so we checked when it is made.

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
- A like-for-like comparison needs the day-ahead forecast that operators send to the European
  transparency platform. Reading it takes a personal token there.
