#!/usr/bin/env pwsh
# Starts backend + frontend in development mode with hot-reload.
#
# Usage:
#   .\scripts\dev.ps1           — opens backend + browser tab (http://localhost:5173)
#   .\scripts\dev.ps1 -Tauri   — opens backend + Tauri desktop window

param([switch]$Tauri)

$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent

function Start-Backend {
    $venv = Join-Path $Root "backend\.venv\Scripts\Activate.ps1"
    if (-not (Test-Path $venv)) {
        Write-Error "Backend venv not found. Run: cd backend && python -m venv .venv && pip install -e '.[phase3-core,phase3-vision]'"
    }
    Write-Host "==> Starting Python backend (gRPC :50051  HTTP :8080) ..."
    Start-Process powershell -ArgumentList "-NoExit", "-Command", @"
Set-Location '$Root\backend'
`$env:HF_HUB_OFFLINE = '1'
`$env:TRANSFORMERS_OFFLINE = '1'
.\.venv\Scripts\Activate.ps1
python main.py
"@ -WindowStyle Normal
}

function Start-Frontend {
    $nm = Join-Path $Root "frontend\node_modules"
    if (-not (Test-Path $nm)) {
        Write-Error "Frontend deps not installed. Run: cd frontend && npm install"
    }
    if ($Tauri) {
        Write-Host "==> Starting Tauri desktop window (npm run dev) ..."
        # `tauri dev` shells out to `cargo`, which must be on PATH. Rustup installs
        # it to ~/.cargo/bin, which is not always on a fresh shell's PATH.
        Start-Process powershell -ArgumentList "-NoExit", "-Command", @"
`$env:PATH = (Join-Path `$env:USERPROFILE '.cargo\bin') + ';' + `$env:PATH
Set-Location '$Root\frontend'
npm run dev
"@ -WindowStyle Normal
    } else {
        Write-Host "==> Starting browser frontend on http://localhost:5173 ..."
        Start-Process powershell -ArgumentList "-NoExit", "-Command",
            "Set-Location '$Root\frontend'; npm run dev:web" `
            -WindowStyle Normal
    }
}

Start-Backend
# Give backend a few seconds to bind ports before the frontend starts
Start-Sleep -Seconds 4
Start-Frontend

Write-Host ""
Write-Host "Both processes started in separate windows."
Write-Host "  Backend  ->  gRPC 127.0.0.1:50051   HTTP 127.0.0.1:8080"
if ($Tauri) {
    Write-Host "  Frontend ->  Tauri desktop window"
} else {
    Write-Host "  Frontend ->  http://localhost:5173  (browser)"
}
Write-Host ""
Write-Host "Close their windows to stop."
