# Builds the dashboard as plain files with the published forecasts in them, for any free static host.
# The result is in web/dist-static. -Days sets how many days can be opened.
param([int]$Days = 90)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path (Split-Path $PSScriptRoot) "web")
$env:VITE_STATIC = "true"
try { pnpm exec vite build --outDir dist-static } finally { Remove-Item Env:VITE_STATIC }
if ($LASTEXITCODE) { exit $LASTEXITCODE }
# A static host answers an unknown address with 404.html, so every page address works.
Copy-Item dist-static/index.html dist-static/404.html
Set-Content -Encoding ascii dist-static/_redirects "/* /index.html 200"
Set-Location ..
uv run gridcast export web/dist-static/static --days $Days
if ($LASTEXITCODE) { exit $LASTEXITCODE }
Write-Output "Ready: upload the folder web/dist-static."
