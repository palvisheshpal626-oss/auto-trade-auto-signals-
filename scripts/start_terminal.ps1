param(
    [switch]$AutoTrade = $false
)

$ErrorActionPreference = "Stop"
$Root = "E:\AI tool for tr"

Write-Host "Starting AI Autonomous Trading System (FastAPI :8000 + Next.js :3000)..."
Start-Process -FilePath "$Root\backend\.venv\Scripts\python.exe" `
    -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8000" `
    -WorkingDirectory "$Root\backend" -WindowStyle Minimized

Start-Process -FilePath "cmd.exe" `
    -ArgumentList "/c npm run start" `
    -WorkingDirectory "$Root\frontend" -WindowStyle Minimized

$ready = $false
for ($i = 0; $i -lt 25; $i++) {
    try {
        $resp = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/system/status" -TimeoutSec 5
        if ($resp.status) { $ready = $true; break }
    } catch {
        Start-Sleep -Seconds 1
    }
}

if (-not $ready) {
    Write-Warning "Backend did not respond within 25s. Check logs."
    exit 1
}

Write-Host "Backend & Frontend ready. MT5 status: $($resp.services.mt5.status)"

if ($AutoTrade) {
    $body = @{ action = "start"; mode = "AUTONOMOUS_DEMO" } | ConvertTo-Json
    $fm = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/fund-manager/control" -Method Post -ContentType "application/json" -Body $body
    Write-Host "FundManager started in AUTONOMOUS_DEMO: $($fm.state)"
}
