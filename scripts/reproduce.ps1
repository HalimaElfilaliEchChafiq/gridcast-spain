# Computes every published number again: download, pretrained and neural models, backtest, scores.
# -Cpu leaves out the models that need a graphics card. Finished parts are kept between runs.
param([switch]$Cpu, [string]$LastDay = "2026-12-25")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)
$steps = @({ uv run gridcast data })
if (-not $Cpu) {
    $steps += { .venv-train/Scripts/python.exe -m gridcast.cli train --last-day $LastDay }
    $steps += { .venv-train/Scripts/python.exe -m gridcast.cli compare --last-day $LastDay }
}
$steps += @(
    { uv run gridcast backtest --last-day $LastDay },
    { uv run gridcast scores --metric mape },
    { uv run gridcast scores --metric mase },
    { uv run gridcast week-ahead --last-day $LastDay }
)
foreach ($step in $steps) {
    & $step
    if ($LASTEXITCODE) { Write-Error "Failed: $step" }
}
