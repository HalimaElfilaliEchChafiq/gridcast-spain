# Installs everything for development without Docker. Needs uv, Node.js 24 and pnpm.
param([switch]$Train)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)
uv sync --frozen
if ($LASTEXITCODE) { exit $LASTEXITCODE }
if ($Train) {
    $env:UV_PROJECT_ENVIRONMENT = ".venv-train"
    uv sync --frozen --group train
    Remove-Item Env:UV_PROJECT_ENVIRONMENT
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
}
Set-Location web
pnpm install --frozen-lockfile
if ($LASTEXITCODE) { exit $LASTEXITCODE }
pnpm build
exit $LASTEXITCODE
