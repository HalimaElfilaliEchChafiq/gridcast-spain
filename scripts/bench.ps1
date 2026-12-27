# Load test of the running stack with k6 in a container: 20 readers and 2 planners for one minute.
param([int]$Port = 8410)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)
docker run --rm -e "BASE_URL=http://host.docker.internal:$Port" -v "${PWD}/tests/perf:/perf:ro" `
    grafana/k6:2.4.0 run /perf/api.js
exit $LASTEXITCODE
