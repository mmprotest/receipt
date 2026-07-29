param([string]$Uv = "uv")

$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Push-Location $root
try {
    & $Uv run --frozen --no-sync python -m benchmarks.demo old-receipt-stale
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
