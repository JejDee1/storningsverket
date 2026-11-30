# Start Störningsverket (Pejl m/26) on Windows (Python 3.11+). Run from anywhere.
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "Python is not on PATH. Install Python 3.11+ from https://www.python.org/downloads/ and tick 'Add python.exe to PATH'."
}

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    python -m venv .venv
}
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -e .

if (-not (Test-Path ".\config.yaml")) {
    Copy-Item ".\config.example.yaml" ".\config.yaml"
}
New-Item -ItemType Directory -Force -Path ".\data" | Out-Null

Write-Host "Dashboard: http://127.0.0.1:8000"
Write-Host "Stop with Ctrl+C or scripts\stop.ps1"
& .\.venv\Scripts\python.exe -m storningsverket serve
