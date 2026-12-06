# Start the CostTwin API on http://127.0.0.1:8000 (interactive docs at /docs).
# Uses the virtual environment in .\venv or .\ven if there is one. Press Ctrl+C to stop.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
foreach ($dir in @("venv", "ven", ".venv")) {
    $activate = Join-Path $PSScriptRoot "$dir\Scripts\Activate.ps1"
    if (Test-Path $activate) { . $activate; break }
}
if (-not (Test-Path "data\raw\olist\olist_orders_dataset.csv")) {
    Write-Host "The Olist data is missing. Put the nine CSV files in data\raw\olist\ (see README.md)." -ForegroundColor Yellow
    exit 1
}
python scripts\run_api.py
