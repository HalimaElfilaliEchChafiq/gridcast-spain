# GridCast Spain

**Tomorrow's electricity demand for every Spanish system, hour by hour, with an honest measure of
uncertainty.**

[![CI](https://github.com/HalimaElfilaliEchChafiq/gridcast-spain/actions/workflows/ci.yml/badge.svg)](https://github.com/HalimaElfilaliEchChafiq/gridcast-spain/actions/workflows/ci.yml)
![Coverage 96 %](https://img.shields.io/badge/coverage-96%25-156339)
[![License: MIT](https://img.shields.io/badge/license-MIT-1555b0)](LICENSE)
![Docker Compose](https://img.shields.io/badge/docker-compose-1555b0)

![Forecast and actual demand of one day, with the uncertainty band](docs/screenshots/zone-forecast.png)

## Results at a glance

One day-ahead forecast for every day from 26 December 2025 to 25 December 2026. The number is the mean
absolute percentage error (MAPE) over all hours. MASE divides the error by what repeating last week
cost in the year before, so 0.5 means half that error.

| System | GridCast | Same hour last week | Grid operator | MASE | 80 % range holds |
|---|---|---|---|---|---|
| Peninsula | **1.49 %** | 4.51 % | 0.87 % | 0.31 | 79.4 % |
| Spain | **1.42 %** | 4.35 % | 0.84 % | 0.30 | 79.6 % |
| Balearic Islands | **1.88 %** | 6.49 % | 0.76 % | 0.28 | 80.6 % |
| Canary Islands | **1.16 %** | 2.78 % | 0.78 % | 0.44 | 80.2 % |
| Gran Canaria | **1.66 %** | 3.32 % | 1.07 % | 0.51 | 80.7 % |
| Tenerife | **1.42 %** | 3.05 % | 1.01 % | 0.51 | 79.5 % |
| Lanzarote-Fuerteventura | **1.60 %** | 3.13 % | 1.19 % | 0.56 | 80.0 % |
| La Palma | **3.64 %** | 5.60 % | 2.65 % | 0.64 | 78.8 % |
| La Gomera | **3.73 %** | 5.76 % | 2.50 % | 0.67 | 78.2 % |
| El Hierro | **5.03 %** | 8.08 % | 3.28 % | 0.66 | 78.1 % |
| Ceuta | **2.93 %** | 5.72 % | not published | 0.61 | 81.1 % |
| Melilla | **3.07 %** | 6.62 % | not published | 0.58 | 79.6 % |

- On the peninsula the error is 67 % lower than repeating last week. The best of the 19 models alone reaches 1.60 %, and
  the version for computers without a graphics card 1.73 %. Every model followed the same rules.
- The 95 % range holds 92.7 to 95.0 % of the hours, depending on the system.
- The grid operator's curve stays more accurate. It is revised during the day it describes, while
  GridCast is fixed at 10:00 the day before ([ADR 0004](docs/adr/0004-operator-comparison.md)).
- A week ahead, the daily demand of the peninsula is forecast with an error of 1.76 %, against 4.49 % for
  the same day of the week before.

`uv run gridcast scores` prints this table for every model after a full backtest.

## What it does and why

Supply must match demand on a power grid at every moment, so a planner needs tomorrow's demand today
and needs to know how sure the number is. GridCast Spain forecasts it at 10:00 every morning for
twelve series: Spain, the peninsula, the Balearic Islands, the Canary Islands and six of their
systems, Ceuta and Melilla. It then checks itself: every number on this page comes from replaying a
whole year, one day at a time, with only the data that existed on each morning.

- **No peeking.** Each input carries the time it became known. Automated tests fail when a feature
  uses anything published after the forecast is issued, including measured weather.
- **Checked data.** Every local day must have 23, 24 or 25 hours. Gaps are flagged and never filled
  with zeros. Abnormal days, such as the blackout of 28 April 2025, are kept out of training.
- **A fair contest.** Repeating last week, statistical models, linear models, boosted trees, neural
  networks and pretrained models follow the same rules, and significance tests compare them.
- **Calibrated intervals.** The 50, 80 and 95 % bands are adjusted with recent errors, and their real
  coverage is published.
- **Every system.** Small islands get their own model, their own time zone and their own score.
- **What if.** Change the temperature or turn a day into a public holiday, and see the curve move.
- **Runs by itself.** A scheduler downloads new data and publishes a new forecast every morning.

| Overview | Leaderboard |
|---|---|
| ![Map of Spain with the next day compared with a normal day](docs/screenshots/overview.png) | ![Models ranked by error for one system](docs/screenshots/leaderboard.png) |

## Architecture

![Components, from the public data sources to the grid planner](docs/images/architecture.png)

| Step | Technology | What it does there |
|---|---|---|
| Collect | APScheduler, HTTPX | Starts the daily refresh; downloads demand and weather forecasts, with retries |
| Clean | Polars | Turns the raw series into hourly values in local days |
| Check | Pandera | Verifies that every day has its 23, 24 or 25 hours |
| Store | Parquet, DuckDB | Keeps one file per system and year; answers SQL questions on them |
| Prepare | Polars, `holidays` | Builds the lags, weather and calendar known at the issue time |
| Forecast | scikit-learn, Chronos-2 | Give a linear and a pretrained forecast to the trees |
| Forecast | LightGBM, PyTorch | Boosted trees, the main model; the N-HiTS neural network |
| Combine | SciPy, NumPy | Learn the weights from past errors and calibrate the ranges |
| Serve | FastAPI, Uvicorn | Send forecasts and scenarios as JSON |
| Show | React, TypeScript, ECharts | The dashboard and its charts |
| Run and test | Docker Compose, GitHub Actions | Start everything with one command; test every change |

CatBoost, StatsForecast, TimesFM 2.5, TiRex-2, TFT and GRU also run in the backtest, as competitors.

The orange zone is the most important rule: nothing published after the issue time gets in. Read more
in [ARCHITECTURE.md](docs/ARCHITECTURE.md), or go straight to the decisions:

- [When a forecast is issued and what it may know](docs/adr/0001-issue-time.md)
- [Weather is always a forecast, never a measurement](docs/adr/0002-weather-as-forecast.md)
- [How the models are combined and the intervals calibrated](docs/adr/0006-combination-and-intervals.md)
- [Trees on top of a linear and a pretrained model](docs/adr/0009-stacked-model.md)

## Quick start with Docker

You need no account, no API key and no graphics card.

### 1. Prerequisites

- [Git](https://git-scm.com/downloads)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) for Windows or macOS, or
  [Docker Engine](https://docs.docker.com/engine/install/) with the Compose plugin for Linux.
  Compose 2.24 or later.
- 8 GB of memory and 5 GB of free disk space.

Start Docker Desktop and wait until it says that the engine is running.

### 2. Get the code

```sh
git clone https://github.com/HalimaElfilaliEchChafiq/gridcast-spain.git
cd gridcast-spain
```

### 3. Start

```sh
docker compose up --build
```

The first start takes about 15 minutes, and later starts take a few seconds. It needs under 50 MB
for the data and 1.3 GB for the image.

The first start does three things: it builds the image, downloads the latest 100 days of public
data, and trains two small models. When it is finished you see these lines:

```text
sample-1     | Ready. Open the dashboard to see tomorrow's forecast.
app-1        | INFO:     Uvicorn running on http://0.0.0.0:8410 (Press CTRL+C to quit)
```

The address in the log is the one inside the container. Open the one in the next step.

### 4. Open the dashboard

Go to <http://127.0.0.1:8410>. A five-step tour:

1. **Overview:** the map shows which systems expect more or less demand than normal. Click one.
2. **Forecast:** the line is the forecast and the bands are the uncertainty. Move the pointer over
   the chart, and use the arrows to go back to past days with their actual demand.
3. **Backtest:** pick a model and see at which hours and weekdays it struggles.
4. **Leaderboard:** compare every model with last week's value and with the grid operator.
5. **What if:** drag the temperature, or make tomorrow a holiday.

The sample learns from 100 days only, so its errors are larger than the results above.

### 5. Stop or start again

```sh
docker compose down        # stop and keep the data
docker compose down -v     # stop and delete the data
```

## The data

The data is not stored in this repository. One command downloads it from the official sources, checks
it and prepares it.

| | Quick option | Full option |
|---|---|---|
| Command | `docker compose up --build` | `docker compose --profile full run --rm data` |
| Content | latest 100 days, all systems | everything since 1 January 2018 |
| Download time | about 7 minutes | about 2.5 hours |
| Disk space | under 50 MB | about 300 MB |
| Then | trains two small models by itself | the backtest takes about 1 hour 40 minutes on a processor |
| You see at the end | `Ready. Open the dashboard to see tomorrow's forecast.` | `Data ready.` |

**Full option.** Stop the application, run the download, then the backtest, and start again:

```sh
docker compose down
docker compose --profile full run --rm data
docker compose --profile full run --rm backtest
docker compose up
```

The download prints one line per system and per city, and ends with `Data ready.`. The backtest prints
one line per model and week, and ends with `Ready.`. Both can be interrupted: run the same command
again and they continue where they stopped.

The free weather service limits the requests per hour. When the download reaches the limit, it prints
`weather_waiting` and goes on by itself, usually within an hour. The time above includes such a pause.

**If a download fails.** Every request is repeated several times, and raw answers are kept, so nothing
is downloaded twice. Run the same command again. If one day keeps failing, the source has a gap: the
day is flagged and the rest works. If a source cannot be reached at all, the command stops with its
address: check that a browser on your computer can open <https://demanda.ree.es> and
<https://open-meteo.com>, because some company networks block them.

**Sources and licenses**

| Source | What | Terms |
|---|---|---|
| [Red Eléctrica de España](https://www.ree.es/en) | demand every five minutes, and the operator's own forecast | [legal notice](https://www.ree.es/en/legal-notice-privacy-policy): information and academic use, not commercial, naming the source and its date |
| [Open-Meteo](https://open-meteo.com) | weather forecasts as issued, and reanalysis | [CC BY 4.0](https://open-meteo.com/en/licence); free for non-commercial use |
| [`holidays`](https://pypi.org/project/holidays/) | national and regional public holidays | MIT |
| [Instituto Geográfico Nacional](https://www.ign.es) | map outlines, through the package `es-atlas` | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |

The MIT license covers the code of this project, not the data. This project is independent and has no
link with Red Eléctrica.

**Settings.** Everything has a default. To change the port or the log level, copy the example file and
edit it: `cp .env.example .env`, or `Copy-Item .env.example .env` in PowerShell.

## Optional: graphics card

The neural and pretrained models need an NVIDIA card with 8 GB of memory, a current
[driver](https://www.nvidia.com/en-us/drivers/) and, on Linux, the
[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html).
On Windows, Docker Desktop passes the card to containers through WSL 2.

```sh
docker compose --profile full run --rm data
docker compose --profile gpu run --rm --build train
docker compose --profile full run --rm backtest
```

The training image takes 11.3 GB of disk space. The first `train` takes about 11 hours and the backtest after it about 5; later runs continue from there.
When the pretrained forecasts reach tomorrow, the backtest uses the best ensemble without any setting.
The daily refresh runs on the processor. To publish the best ensemble every day, run `train` and
`backtest` after the download each morning.
[PERFORMANCE.md](docs/PERFORMANCE.md) compares the card with the processor.

## Optional: development without Docker

You need [uv](https://docs.astral.sh/uv/getting-started/installation/),
[Node.js 24](https://nodejs.org/en/download) and [pnpm](https://pnpm.io/installation).

Windows PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup.ps1
uv run gridcast sample
uv run gridcast serve
```

macOS or Linux (macOS also needs `brew install libomp`):

```sh
make setup
uv run gridcast sample
uv run gridcast serve
```

Open <http://127.0.0.1:8410>. `uv run gridcast --help` lists every command. To host the dashboard without
a server, see [ARCHITECTURE.md](docs/ARCHITECTURE.md#hosting-without-a-server).

## Reproduce the results

With the full history and a graphics card, one command downloads the data, trains every model and prints
the scores:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/reproduce.ps1
```

On a computer without a graphics card, add `-Cpu`. This gives the processor-only results, 1.73 % on the
peninsula; the table at the top needs the card. macOS and Linux use `make reproduce` or
`make reproduce-cpu`. Every finished part is saved, so the command can be stopped and started again.

| Part | Processor only | With the graphics card |
|---|---|---|
| Download | 2.5 hours | 2.5 hours |
| Neural and pretrained models, and the reference models | left out | 12 hours |
| Backtest of the ensemble | 1 hour 40 minutes | 5 hours |
| Week-ahead test | 3 hours | 3 hours |

The download and the processor backtest were timed from start to end. The other times add up the logged
time of every fold. Some folds ran next to other work, so a quiet
computer can be faster. Measured on an Intel Core i7-13620H with 32 GB of memory and an RTX 5060 Laptop card.

## Troubleshooting

| Problem | What to do |
|---|---|
| `port is already allocated` | Put `GRIDCAST_PORT=8411` in `.env`, start again and open that port. |
| `Cannot connect to the Docker daemon` | Start Docker Desktop and wait until the engine is running. |
| Docker Desktop asks for WSL 2 | Run `wsl --install` in PowerShell as administrator, then restart Windows. |
| The build or the backtest is killed | Give Docker at least 8 GB: Docker Desktop, Settings, Resources. With WSL 2, set `memory=8GB` in `.wslconfig`. |
| The page does not open during the first start | The application starts after the sample. Follow it with `docker compose logs -f sample`. |
| `sample` stops with an error | Usually a download failed. Run `docker compose up` again; it continues where it stopped. |
| The download is slow | The sources limit the number of requests. Leave it running, or stop it and continue later. |
| An antivirus blocks the native setup | Use the Docker path, or allow the project folder. |
| `libomp.dylib` is missing on macOS | Run `brew install libomp`. |

## Testing and quality

```sh
powershell -ExecutionPolicy Bypass -File scripts/test.ps1     # Windows
make test                             # macOS or Linux
```

The coverage figure leaves out four modules that need PyTorch or statsforecast; `tests/training` checks
the scaling of the neural networks in the training environment.

This runs the formatter, the linters, strict type checks, the security scan and every test. The CI adds
a scan of the containers, a scan of the whole history for secrets, and user journeys in a browser with
accessibility checks. [CONTRIBUTING.md](CONTRIBUTING.md) explains the rules.

## Project structure

```text
src/gridcast/
  data/        downloads, checks and storage
  features/    one table of inputs with the issue-time cutoff
  models/      baselines, linear, trees, neural, pretrained, ensemble, intervals
  backtest/    rolling replays, scores and significance tests
  serving/     API and published tables
web/           dashboard in React and TypeScript
notebooks/     what drives demand: seasons, temperature, holidays, abnormal days
tests/         unit, integration, training and load tests
docs/          architecture, decisions, models, performance and security
```

## Known limitations

- **The grid operator is closer.** Its public curve is updated during the day, so the comparison is a
  reference and not a race.
- **Days without a precedent are hard.** The worst day of the test year is 11 November 2026, a
  nationwide general strike: 6.52 % on the peninsula. Public holidays average 2.59 %, workdays 1.44 %.
- **La Palma** had an island-wide blackout on 2 November 2026. The day stays in the scores and adds to
  the error of that island.
- **Ceuta and Melilla** have gaps at the source: 2,766 of 2,787 and 2,525 of 2,787 days are
  complete. In 205 hours since 2018 their meter repeats one value. These hours are left empty and not
  scored, although the models have seen them.
- **Weather before 2024 is measured.** No archive of old forecasts exists for those years, so they are
  used for training only ([ADR 0002](docs/adr/0002-weather-as-forecast.md)).
- **The daily refresh runs on the processor.** The best ensemble needs a graphics card.
- **Scenarios have no range.** The what-if page shows what the models learned from past weather and
  holidays, not a guarantee.

## Team

GridCast Spain started as a group project at ENSAM Meknès by Halima Elfilali Ech-Chafiq, Marc Thierry
Nankouli and Abdoulaye. Halima Elfilali Ech-Chafiq designed and developed this platform from it.
Portions Copyright (c) 2025 Marc1T, MIT License.

## License

[MIT](LICENSE)
