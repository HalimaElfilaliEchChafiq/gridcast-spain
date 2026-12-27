# GridCast Spain

**Tomorrow's electricity demand for every Spanish system, hour by hour, with an honest measure of
uncertainty.**

[![CI](https://github.com/HalimaElfilaliEchChafiq/gridcast-spain/actions/workflows/ci.yml/badge.svg)](https://github.com/HalimaElfilaliEchChafiq/gridcast-spain/actions/workflows/ci.yml)
![Coverage 95 %](https://img.shields.io/badge/coverage-95%25-156339)
[![License: MIT](https://img.shields.io/badge/license-MIT-1555b0)](LICENSE)
![Docker Compose](https://img.shields.io/badge/docker-compose-1555b0)

[![Forecast and actual demand of one day, with the uncertainty band](docs/screenshots/zone-forecast.png)](https://halima-elfilali-portfolio.netlify.app/projects/gridcast)

Watch the three-minute video on the
[project page](https://halima-elfilali-portfolio.netlify.app/projects/gridcast).

## Results at a glance

<!-- RESULTS -->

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

<!-- START_TIMES -->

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
<!-- DATA_TIMES -->

**Full option.** Run the download, then the backtest, then start the application:

```sh
docker compose --profile full run --rm data
docker compose --profile full run --rm backtest
docker compose up
```

The download prints one line per system and per city, and ends with `Data ready.`. The backtest prints
one line per model and week, and ends with `Ready.`. Both can be interrupted: run the same command
again and they continue where they stopped.

**If a download fails.** Every request is repeated several times, and raw answers are kept, so nothing
is downloaded twice. Run the same command again. If one day keeps failing, the source has a gap: the
day is flagged and the rest works. If every request fails, check that a browser on your computer can
open <https://demanda.ree.es> and <https://open-meteo.com>; some company networks block them.

**Sources and licenses**

| Source | What | Terms |
|---|---|---|
| [Red Eléctrica de España](https://www.ree.es/en) | demand every five minutes, and the operator's own forecast | [legal notice](https://www.ree.es/en/legal-notice); reuse with attribution |
| [Open-Meteo](https://open-meteo.com) | weather forecasts as issued, and reanalysis | [CC BY 4.0](https://open-meteo.com/en/licence); free for non-commercial use |
| [`holidays`](https://pypi.org/project/holidays/) | national and regional public holidays | MIT |
| [Instituto Geográfico Nacional](https://www.ign.es) | map outlines, through [`es-atlas`](https://www.npmjs.com/package/es-atlas) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |

This project is independent and has no link with Red Eléctrica.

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

Open <http://127.0.0.1:8410>. `uv run gridcast --help` lists every command.

## Reproduce the results

<!-- REPRODUCE -->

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

<!-- LIMITS -->

## Team

GridCast Spain started as a group project at ENSAM Meknès by Halima Elfilali Ech-Chafiq, Marc Thierry
Nankouli and Abdoulaye. Halima Elfilali Ech-Chafiq designed and developed this platform from it.
Portions Copyright (c) 2025 Marc1T, MIT License.

## License

[MIT](LICENSE)
