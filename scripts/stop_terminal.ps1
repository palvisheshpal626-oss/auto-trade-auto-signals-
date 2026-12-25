$ErrorActionPreference = "SilentlyContinue"
Write-Host "Stopping FundManager gracefully..."
try {
    $body = @{ action = "stop" } | ConvertTo-Json
    Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/fund-manager/control" -Method Post -ContentType "application/json" -Body $body -TimeoutSec 5 | Out-Null
} catch {}

foreach ($port in @(8000, 3000)) {
    Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue | ForEach-Object {
        if ($_.OwningProcess -gt 0) {
            Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue
        }
    }
}
Write-Host "AI Autonomous Trading System stopped."
