# 0009 Trees on top of a linear and a pretrained model

Status: accepted

## Context

Three families make different mistakes. A linear model follows temperature beyond the range it has
seen, but misses interactions. Boosted trees find interactions, but cannot extrapolate. A pretrained
model reads the shape of the latest weeks well, but knows little about Spanish holidays.

## Options considered

- Average the three with weights learned from recent errors.
- Give the forecasts of the first two to the trees as features, and let the trees learn when to trust
  which one.
- One large neural network for everything.

## Decision

The trees receive two extra features: the forecast of the linear model and the forecast of the
pretrained model. The weighted average of [ADR 0006](0006-combination-and-intervals.md) then combines
a pooled version, a version per system, the fine-tuned pretrained model and N-HiTS.

The two versions read different forecasts. The pooled one reads Chronos-2 as released; the one per
system reads Chronos-2 tuned on Spanish demand. On the validation year the tuned input lowered the
error of the average by 2 to 4 % for Spain, the peninsula, the Balearic Islands, the Canary Islands
and La Palma, the five systems where nothing else changed. Giving it to both raised the error for
Spain by 1.2 % and helped only three small ones, because the two versions then make the same mistakes.

A feature like this is only honest if its training values contain the same kind of error as its live
values:

- the linear forecast of each past year comes from a model fitted on the other years;
- the pretrained forecast of each past day is made with the data known at its own issue time, and the
  tuned one with weights that were tuned on earlier days only.

## Consequences

- On the validation year this lowered the national error more than any other single change.
- The best ensemble needs the output of `gridcast train`. Without it, the linear model and the trees
  run alone on any processor. The log of `gridcast backtest` names the models behind each publication.
- The training period of Chronos-2 ended before its release in October 2025, so the test year is new
  to it. The validation year may not be.
