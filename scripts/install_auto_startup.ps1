<#
.SYNOPSIS
One-time setup to register the windowless MT5 Auto Launcher in Windows Task Scheduler.
#>
$ErrorActionPreference = "Stop"

$TaskName = "AIAutonomousTrading_MT5Launcher"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PythonW = Join-Path $ProjectRoot "backend\.venv\Scripts\pythonw.exe"
$LauncherPy = Join-Path $PSScriptRoot "mt5_auto_launcher.py"
$ConfigPath = Join-Path $PSScriptRoot "launcher_config.json"

if (-not (Test-Path $PythonW)) {
    throw "pythonw.exe not found at $PythonW"
}
if (-not (Test-Path $LauncherPy)) {
    throw "mt5_auto_launcher.py not found at $LauncherPy"
}

# Detect MT5 terminal path (running process or standard install location)
$Mt5Path = "C:\Program Files\MetaTrader 5\terminal64.exe"
$RunningMt5 = Get-Process -Name "terminal64" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($RunningMt5 -and $RunningMt5.Path) {
    $Mt5Path = $RunningMt5.Path
} elseif (-not (Test-Path $Mt5Path)) {
    $AltPath = "C:\Program Files (x86)\MetaTrader 5\terminal64.exe"
    if (Test-Path $AltPath) { $Mt5Path = $AltPath }
}

$Config = [ordered]@{
    project_root      = $ProjectRoot
    backend_url       = "http://127.0.0.1:8000"
    frontend_url      = "http://127.0.0.1:3000"
    mt5_process_name  = "terminal64.exe"
    mt5_terminal_path = $Mt5Path
    auto_open_browser = $true
    poll_interval_sec = 3.0
}
$Config | ConvertTo-Json -Depth 3 | Set-Content -Path $ConfigPath -Encoding UTF8

$Action = New-ScheduledTaskAction -Execute $PythonW -Argument "`"$LauncherPy`"" -WorkingDirectory $ProjectRoot
$Trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -MultipleInstances IgnoreNew `
    -StartWhenAvailable

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "Windowless MT5 monitor that auto-starts AI Autonomous Trading System backend, frontend, and dashboard when MetaTrader 5 opens." `
    -Force | Out-Null

Write-Host "Registered Windows Scheduled Task '$TaskName' for user '$env:USERNAME'."
Write-Host "Saved configuration to '$ConfigPath' (MT5: $Mt5Path)."

Start-ScheduledTask -TaskName $TaskName
Write-Host "Started '$TaskName' in background."
