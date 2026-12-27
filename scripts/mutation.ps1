# Mutation tests of the core arithmetic, in a Linux container because mutmut does not run on Windows.
param([int]$Workers = 4)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)
$steps = @(
    "mkdir /work"
    "cp -r /repo/src /repo/tests /repo/pyproject.toml /repo/uv.lock /repo/README.md /repo/LICENSE /work"
    "cd /work"
    "apt-get update -qq"
    "apt-get install -qq --yes libgomp1 > /dev/null"
    "uv sync --frozen --quiet"
    "uv pip install --quiet mutmut==3.9.0"
    "uv run --no-sync mutmut run --max-children $Workers"
    "uv run --no-sync mutmut results"
) -join " && "
docker run --rm --cpus $Workers -e OMP_NUM_THREADS=1 -e POLARS_MAX_THREADS=1 -v "${PWD}:/repo:ro" ghcr.io/astral-sh/uv:0.13.7-python3.12-trixie-slim sh -c $steps
exit $LASTEXITCODE
