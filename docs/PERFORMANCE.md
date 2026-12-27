# Performance

Measured on 27 December 2026 on one laptop: Intel Core i7-13620H (10 cores, 16 threads), 32 GB of
memory, NVIDIA RTX 5060 Laptop with 8 GB, Windows 11, on mains power with the Balanced power plan.
Forecast quality is in the [README](../README.md#results-at-a-glance).

## Processor and graphics card

The same work on both, each in its own process, without the time to load the model:

| Task | Processor | Graphics card | Faster by | Video memory |
|---|---|---|---|---|
| Chronos-2: four weeks of forecasts for twelve systems | 263.2 s | 22.5 s | 11.7 times | 1.1 GB |
| Temporal Fusion Transformer: 150 training steps | 441.2 s | 34.8 s | 12.7 times | 3.4 GB |
| N-HiTS: 150 training steps | 24.9 s | 3.7 s | 6.7 times | 0.3 GB |

The two neural networks use 16-bit numbers on the card. The processor has no 16-bit arithmetic and
works with 32 bits, which is its faster setting. Chronos-2 uses 32 bits on both.

```sh
.venv-train/Scripts/python.exe scripts/bench_hardware.py      # Linux: .venv-train/bin/python
```

## The backtest

The year is replayed in folds. A model is trained at the start of a fold and forecasts its days. Median
time of one fold, with twelve systems:

| Model | Hardware | Days in a fold | Time |
|---|---|---|---|
| Ridge | processor | 14 | 36 s |
| LightGBM, all systems | processor | 14 | 73 s |
| LightGBM, per system | processor | 14 | 62 s |
| Hybrid, all systems | processor | 14 | 153 s |
| Hybrid, per system | processor | 14 | 150 s |
| CatBoost | processor | 28 | 168 s |
| Random forest | processor | 28 | 54 s |
| N-HiTS | graphics card | 28 | 99 s |
| GRU | graphics card | 28 | 306 s |
| Temporal Fusion Transformer | graphics card | 28 | 504 s |
| Chronos-2, tuned on Spain | graphics card | 182 | 19 minutes |

Some folds ran next to other work, so these times are upper bounds. Finished folds are stored under a
digest of their inputs: publishing the year again from stored folds takes 2 to 3 minutes.

## The service

`scripts/bench.ps1` runs [k6](https://k6.io) for one minute with 20 readers and 2 planners. 4,515
requests, none failed:

| Request | Median | 95 % under | 99 % under | Target for 95 % |
|---|---|---|---|---|
| Stored forecasts, scores and backtests | 20 ms | 67 ms | 105 ms | 200 ms |
| What-if scenario | 19 ms | 74 ms | 150 ms | 1,000 ms |

## The dashboard

[Lighthouse](https://developer.chrome.com/docs/lighthouse) 13.9 on the built dashboard, one run per
page. Accessibility and best practices score 100 on every page. The phone runs simulate a slow
connection and a slow processor.

| Page | Performance, desktop | Performance, phone | Layout shift, phone |
|---|---|---|---|
| Overview | 100 | 97 | 0.026 |
| Forecast | 100 | 99 | 0 |
| Backtest | 100 | 98 | 0.009 |
| Leaderboard | 100 | 100 | 0.003 |
| What if | 100 | 99 | 0.018 |
| Data checks | 100 | 99 | 0.002 |

The chart library is the largest file (173 kB compressed). It loads after the text of the page.

## Containers

| Image | Size | Build without a cache |
|---|---|---|
| Application, processor only | 1.25 GB | 6 minutes |
| Training, with PyTorch and CUDA | 11.3 GB | 16 minutes |

The first `docker compose up --build` takes about 15 minutes: 6 for the image, and 7 to download the
sample and train its two models. A later start takes 6 seconds.

The full download, from an empty folder, takes 2 hours and 28 minutes and stores 289 MB. The time
includes a pause of 19 minutes at the hourly limit of the free weather service. The processor backtest
after it takes 1 hour and 37 minutes in a container that may use 7 GB of memory.

## What perfect weather would be worth

On the morning before, nobody knows tomorrow's temperature. Replaying the year with measured weather
instead of the forecasts of that morning shows what this shortcut would hide. The model is the linear
start (LightGBM on top of a linear model), and the numbers are the mean absolute percentage error:

| System | Weather as forecast | Weather as measured |
|---|---|---|
| Spain | 1.71 % | 1.67 % |
| Peninsula | 1.78 % | 1.75 % |
| Balearic Islands | 2.27 % | 2.11 % |
| Canary Islands | 1.32 % | 1.24 % |
| Gran Canaria | 1.81 % | 1.75 % |
| Tenerife | 1.71 % | 1.63 % |
| Lanzarote-Fuerteventura | 1.79 % | 1.73 % |
| La Palma | 3.83 % | 3.65 % |
| La Gomera | 4.06 % | 4.05 % |
| El Hierro | 5.27 % | 5.28 % |
| Ceuta | 3.39 % | 3.42 % |
| Melilla | 3.63 % | 3.51 % |

The gain is small: one-day weather forecasts are good, and most of the remaining error has other causes.
Every published number uses the first column. `uv run gridcast perfect-weather` repeats the test.

## A week ahead

One forecast per week for the daily demand of the next seven days:

| System | GridCast | Same day, last known week |
|---|---|---|
| Spain | 1.67 % | 4.33 % |
| Peninsula | 1.76 % | 4.49 % |
| Balearic Islands | 2.89 % | 6.37 % |
| Canary Islands | 1.18 % | 2.46 % |
| Gran Canaria | 1.50 % | 2.84 % |
| Tenerife | 1.50 % | 2.69 % |
| Lanzarote-Fuerteventura | 1.48 % | 2.57 % |
| La Palma | 2.93 % | 3.72 % |
| La Gomera | 3.14 % | 4.35 % |
| El Hierro | 4.97 % | 6.61 % |
| Ceuta | 3.49 % | 5.31 % |
| Melilla | 3.96 % | 5.99 % |

For the seventh day, the same day of last week is not known yet when the forecast is issued, so the
simple guess goes back two weeks. `uv run gridcast week-ahead` repeats the test.
