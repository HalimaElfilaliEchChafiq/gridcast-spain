# Shortcuts for Linux and macOS. On Windows, use the scripts/*.ps1 files.
LAST_DAY ?= 2026-12-25
PORT ?= 8410

.PHONY: setup setup-train test bench reproduce reproduce-cpu

setup:
	uv sync --frozen
	cd web && pnpm install --frozen-lockfile && pnpm build

setup-train:
	UV_PROJECT_ENVIRONMENT=.venv-train uv sync --frozen --group train

test:
	uv run ruff format --check && uv run ruff check && uv run mypy
	uv run bandit --quiet --recursive src
	uv run python scripts/check_tracked_files.py
	uv run python scripts/check_no_emoji.py
	uv run python scripts/check_copy.py
	uv run pytest --cov --cov-report=term --ignore tests/training
	cd web && pnpm format && pnpm lint && pnpm test && pnpm build

bench:
	docker run --rm --add-host=host.docker.internal:host-gateway \
	  -e BASE_URL=http://host.docker.internal:$(PORT) \
	  -v "$(CURDIR)/tests/perf:/perf:ro" grafana/k6:2.4.0 run /perf/api.js

reproduce:
	uv run gridcast data
	.venv-train/bin/python -m gridcast.cli train --last-day $(LAST_DAY)
	.venv-train/bin/python -m gridcast.cli compare --last-day $(LAST_DAY)
	uv run gridcast backtest --last-day $(LAST_DAY)
	uv run gridcast scores --metric mape
	uv run gridcast scores --metric mase
	uv run gridcast week-ahead --last-day $(LAST_DAY)

# Without a graphics card: leaves out the neural and pretrained models.
reproduce-cpu:
	uv run gridcast data
	uv run gridcast backtest --last-day $(LAST_DAY)
	uv run gridcast scores --metric mape
	uv run gridcast scores --metric mase
	uv run gridcast week-ahead --last-day $(LAST_DAY)
