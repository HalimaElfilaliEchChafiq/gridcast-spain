# Runs the checks of the CI, without audits of dependencies, links, stories and containers.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)
$steps = @(
    { uv run ruff format --check },
    { uv run ruff check },
    { uv run mypy },
    { uv run bandit --quiet --recursive src },
    { uv run python scripts/check_tracked_files.py },
    { uv run python scripts/check_no_emoji.py },
    { uv run python scripts/check_copy.py },
    { uv run pytest --cov --cov-report=term --ignore tests/training },
    { pnpm --dir web format },
    { pnpm --dir web lint },
    { pnpm --dir web test },
    { pnpm --dir web build }
)
foreach ($step in $steps) {
    & $step
    if ($LASTEXITCODE) { Write-Error "Failed: $step" }
}
