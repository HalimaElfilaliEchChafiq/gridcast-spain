# 0007. Which pretrained models take part

Date checked: 2026-12-26. Status: accepted.

## Context

Pretrained time-series models promise good forecasts without training. A public project needs a
permissive license, and a backtest needs to know whether a model may have seen the test data.

| Model | License | Released | Decision |
|---|---|---|---|
| Chronos-2 | Apache-2.0 | 2025-10-30 | used as released, and tuned on Spanish demand |
| TimesFM 2.5 | Apache-2.0 | 2025-09-02 | used as released |
| TiRex-2 | Apache-2.0 | 2026-06-16 | used as released, with a note |
| Moirai 2.0 | CC-BY-NC-4.0 | - | not used: non-commercial license |

## Decision

Only Chronos-2 is tuned, because it accepts weather and calendar inputs and has a documented tuning
procedure. Tuning uses hours before each refit only.

## Consequences

- The test year starts on 26 December 2025, after the release of Chronos-2 and TimesFM 2.5. TiRex-2
  was released during the test year, and its training data may overlap with it. The leaderboard and
  `docs/MODELS.md` say so.
- Weights are downloaded from the Hugging Face Hub at a pinned revision and never stored here.
