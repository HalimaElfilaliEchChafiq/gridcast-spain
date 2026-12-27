# Contributing

## Set up

You need Git, [uv](https://docs.astral.sh/uv/) and, for the dashboard, Node.js 24 with pnpm 11.

```sh
uv sync
uv run pre-commit install
cd web
pnpm install
```

## Before you commit

```sh
uv run ruff format
uv run ruff check
uv run mypy
uv run pytest --ignore tests/training
cd web
pnpm lint
pnpm test
```

The tests of the neural and statistical models need the training environment, so CI leaves them out.
Run them after a change to those models:

```sh
UV_PROJECT_ENVIRONMENT=.venv-train uv sync --group train
.venv-train/bin/python -m pytest tests/training
```

On Windows, use `$env:UV_PROJECT_ENVIRONMENT = ".venv-train"` and `.venv-train/Scripts/python.exe`.

The commit hooks run the fast checks. CI runs all of them, builds the containers and opens the
dashboard in a browser.

## Rules that keep the results honest

1. A feature may only use what was published at the issue time. Add it in `gridcast/features/build.py`;
   the leakage tests then cover it without further work.
2. Choose models and parameters on the validation year. The test year is for the final report.
3. Missing data stays missing. Never write a zero for an unknown hour.
4. Every published number needs the command that reproduces it.

## Commits

Use [Conventional Commits](https://www.conventionalcommits.org), one logical change each, and say why
in the body.
