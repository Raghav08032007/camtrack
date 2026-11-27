# CamTrack One-Command Edge Agent Installer (Windows / Edge Box)
param(
    [string]$ApiKey = "",
    [string]$BackendUrl = "http://localhost:5050"
)

$ErrorActionPreference = "Stop"
Write-Host "=== CamTrack Edge Box Installer ===" -ForegroundColor Cyan

if (-not (Test-Path ".venv")) {
    python -m venv .venv
}

.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -r edge-agent\requirements.txt

if (-not (Test-Path "edge-agent\config.yaml")) {
    Copy-Item "edge-agent\config.yaml.example" "edge-agent\config.yaml"
}

if ($ApiKey) {
    (Get-Content "edge-agent\config.yaml") -replace "api_key:.*", "api_key: `"$ApiKey`"" | Set-Content "edge-agent\config.yaml"
}
if ($BackendUrl) {
    (Get-Content "edge-agent\config.yaml") -replace "backend_url:.*", "backend_url: `"$BackendUrl`"" | Set-Content "edge-agent\config.yaml"
}

Write-Host "Ready! Start the Edge Agent with:" -ForegroundColor Green
Write-Host "  .\.venv\Scripts\python.exe edge-agent\agent.py --config edge-agent\config.yaml"
