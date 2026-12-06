# Start the CostTwin web app on http://localhost:5173. Start the API first (.\start-api.ps1).
# Installs the web packages on the first run. Press Ctrl+C to stop.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "web")
if (-not (Test-Path "node_modules")) { npm install }
npm run dev
