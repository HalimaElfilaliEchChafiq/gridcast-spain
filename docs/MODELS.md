# Models

Checked on 2026-12-27. Scores are in the leaderboard of the dashboard and in the
[README](../README.md); this page says what each model is, where it comes from and what it may be
used for.

## Pretrained models

| Model | Hugging Face repository | Pinned revision | License | Released | Download |
|---|---|---|---|---|---|
| Chronos-2 | `amazon/chronos-2` | `915ec4364a8c2ad819c5cbfaf17fb092943969b0` | Apache-2.0 | 2025-10-30 | 0.8 GB |
| TimesFM 2.5 | `google/timesfm-2.5-200m-pytorch` | `1d952420fba87f3c6dee4f240de0f1a0fbc790e3` | Apache-2.0 | 2025-09-02 | 0.9 GB |
| TiRex-2 | `NX-AI/TiRex-2` | `352636173653592b6dceb3fbeee9224ca97952a9` | Apache-2.0 | 2026-06-16 | 0.3 GB |

Weights are downloaded on first use and are never stored in this repository.

**Could they have seen the test year?** The test year runs from 26 December 2025 to 25 December 2026.
Chronos-2 and TimesFM 2.5 were released before it, so it is new to them. TiRex-2 was released in the
middle of it. Its training data may overlap with the test year, so it appears in the leaderboard only
and never in the published forecast.

Moirai 2.0 was considered and left out: its weights have a non-commercial license.

## Models trained here

| Name | What it is | Inputs | Trained again every |
|---|---|---|---|
| Ridge | linear model per system and time of day, with spline temperature curves | lags, weather, calendar | 14 days |
| Random forest | scikit-learn | same table | 28 days |
| LightGBM | boosted trees, one model for all systems or one per system | same table | 14 days |
| CatBoost | boosted trees, one model for all systems | same table | 28 days |
| Linear start | LightGBM that also reads the forecast of the linear model | same table | 14 days |
| Hybrid, all systems | linear start that also reads the forecast of Chronos-2 | same table | 14 days |
| Hybrid, per system | linear start that also reads the forecast of Chronos-2, tuned | same table | 14 days |
| Chronos-2, tuned | Chronos-2 after 4,500 training steps on the twelve Spanish series | raw series, weather, calendar | 182 days |
| GRU, N-HiTS, TFT | neural networks from `neuralforecast`, targets scaled per window | raw series, weather, calendar | 28 days |
| MSTL, ETS | statistical models from `statsforecast` | raw series | every forecast |

Training always stops before the first forecast it serves. Tuning choices were made on the
validation year, 26 December 2024 to 25 December 2025, and never on the test year.

## What the published forecast uses

The published forecast is a weighted average, corrected with the errors of the latest days and given
calibrated intervals ([ADR 0006](adr/0006-combination-and-intervals.md)). Which members it averages
depends on the machine:

| Installation | Members |
|---|---|
| Graphics card (`train` job) | Hybrid for all systems, Hybrid per system, Chronos-2 tuned, N-HiTS |
| Full history on a processor | Ridge, LightGBM per system, Linear start |
| Sample | Ridge, LightGBM |

## Limits

- The models know demand as it is published. Self-consumption behind the meter is invisible to them
  except through its effect on demand.
- The smallest systems, such as El Hierro, have a noisy series: a few customers can move the curve.
- Unusual days without a precedent, such as the day after the blackout of April 2025, stay hard.
