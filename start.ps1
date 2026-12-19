# One command to start the whole service and open the reviewer website.
#   .\start.ps1 -Offline  -> offline demo: no API keys, no internet; preset requests on frozen data
#   .\start.ps1           -> live mode with your API keys in .env (any request, live SEC/FRED data)
#   add -Local to run without Docker (conda env "credit-agent"); .\start.ps1 -Stop stops the Docker services
param([switch]$Local, [switch]$Stop, [switch]$Offline)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    if (-not $Offline) {
        Write-Host "Created .env from .env.example - fill in your keys, or run .\start.ps1 -Offline." -ForegroundColor Yellow
        exit 1
    }
}
$env:OFFLINE_DEMO = if ($Offline) { "on" } else { "off" }

if ($Stop) { docker compose down; exit 0 }

function Wait-Url([string]$url, [int]$seconds) {
    $deadline = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $deadline) {
        try { if ((Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 3).StatusCode -eq 200) { return $true } } catch {}
        Start-Sleep -Seconds 2
    }
    return $false
}

if ($Local) {
    $py = (Get-Command python).Source
    New-Item -ItemType Directory -Force var | Out-Null
    Start-Process -WindowStyle Minimized $py -ArgumentList "-m", "uvicorn", "los.main:app", "--port", "8001"
    Start-Process -WindowStyle Minimized $py -ArgumentList "-m", "uvicorn", "app.main:app", "--port", "8000", "--workers", "1"
    Start-Process -WindowStyle Minimized $py -ArgumentList "-m", "streamlit", "run", "ui/app.py", "--server.port", "8501", "--server.headless", "true"
} else {
    docker compose up -d --build
}

Write-Host "Waiting for the API..." -NoNewline
if (-not (Wait-Url "http://localhost:8000/healthz" 180)) { Write-Host " API did not start; check 'docker compose logs api'." -ForegroundColor Red; exit 1 }
Write-Host " ok. Waiting for the website..." -NoNewline
if (-not (Wait-Url "http://localhost:8501" 120)) { Write-Host " website did not start; check 'docker compose logs ui'." -ForegroundColor Red; exit 1 }
Write-Host " ok."
Write-Host "Reviewer website: http://localhost:8501   API docs: http://localhost:8000/docs   Readiness: http://localhost:8000/readyz" -ForegroundColor Green
Start-Process "http://localhost:8501"
