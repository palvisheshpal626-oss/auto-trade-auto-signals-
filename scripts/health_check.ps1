$ErrorActionPreference = "SilentlyContinue"
$sys = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/system/status" -TimeoutSec 5
$fm = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/fund-manager/overview" -TimeoutSec 5
$sc = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/scanner/overview" -TimeoutSec 5
$lrn = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/learning/overview" -TimeoutSec 5

Write-Host "=== AITS Health Check ==="
Write-Host "Backend: $($sys.status) | MT5: $($sys.services.mt5.status)"
Write-Host "FundManager: $($fm.state) | Auto: $($fm.auto_enabled) | Cycles: $($fm.cycles_completed)"
Write-Host "Scanner: Batch #$($sc.batch_number) | Unique: $($sc.unique_scanned_count)/$($sc.total_discovered)"
Write-Host "M21 Learning: Paused=$($lrn.learning_paused) | RiverSamples=$($lrn.river_online.samples_learned) | Shadow=$($lrn.shadow_observations_count)"
