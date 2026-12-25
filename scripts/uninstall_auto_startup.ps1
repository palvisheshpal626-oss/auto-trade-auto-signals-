<#
.SYNOPSIS
Stops the managed MT5 Auto Launcher and removes its Windows Task Scheduler entry.
Does NOT kill unrelated Python, Node.js, or MT5 processes.
#>
$ErrorActionPreference = "Stop"

$TaskName = "AIAutonomousTrading_MT5Launcher"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PidFile = Join-Path $ProjectRoot "logs\mt5_launcher.pid"

$Existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($Existing) {
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "Unregistered Scheduled Task '$TaskName'."
} else {
    Write-Host "Scheduled Task '$TaskName' is not registered."
}

if (Test-Path $PidFile) {
    $LauncherPid = (Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1).Trim()
    if ($LauncherPid -match '^\d+$') {
        $Proc = Get-Process -Id ([int]$LauncherPid) -ErrorAction SilentlyContinue
        if ($Proc) {
            Stop-Process -Id $Proc.Id -Force -ErrorAction SilentlyContinue
            Write-Host "Stopped launcher process PID $LauncherPid."
        }
    }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
}
