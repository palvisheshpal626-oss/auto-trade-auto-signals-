# Administrator-Assisted Task Scheduler Registration (runs worker as LIMITED interactive user)
# If you are NOT running as Administrator, use -FallbackStartupShortcut or run elevated PowerShell.
param(
    [switch]$FallbackStartupShortcut
)

$ErrorActionPreference = "Stop"

$PyExe = "E:\AI tool for tr\backend\.venv\Scripts\python.exe"
$SupScript = "E:\AI tool for tr\scripts\shadow_supervisor.py"
$WorkDir = "E:\AI tool for tr"
$TaskName = "AITradingTerminal_ShadowSupervisor"

if (-not (Test-Path $PyExe)) { throw "Python executable not found: $PyExe" }
if (-not (Test-Path $SupScript)) { throw "Supervisor script not found: $SupScript" }

function Install-UserStartupShortcut {
    $StartupDir = [Environment]::GetFolderPath("Startup")
    $LnkPath = Join-Path $StartupDir "AITradingTerminal_ShadowSupervisor.lnk"
    $Wsh = New-Object -ComObject WScript.Shell
    $Shortcut = $Wsh.CreateShortcut($LnkPath)
    $Shortcut.TargetPath = $PyExe
    $Shortcut.Arguments = "`"$SupScript`""
    $Shortcut.WorkingDirectory = $WorkDir
    $Shortcut.WindowStyle = 7  # Minimized/hidden helper
    $Shortcut.Description = "Read-only DATA_ONLY SHADOW supervisor (no broker orders)."
    $Shortcut.Save()
    Write-Output "STARTUP_SHORTCUT_CREATED=$LnkPath"
}

if ($FallbackStartupShortcut) {
    Install-UserStartupShortcut
    exit 0
}

$IsAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $IsAdmin) {
    Write-Warning "Not running as Administrator. Windows Task Scheduler AtLogOn registration requires elevation (HRESULT 0x80070005)."
    Write-Output "Option A (Recommended - Task Scheduler, runs worker as LIMITED user):"
    Write-Output "  Open PowerShell 'Run as Administrator', then run:"
    Write-Output "    powershell -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    Write-Output "    Start-ScheduledTask -TaskName `"$TaskName`""
    Write-Output "Option B (Zero-Admin - User Startup folder shortcut):"
    Write-Output "    powershell -ExecutionPolicy Bypass -File `"$PSCommandPath`" -FallbackStartupShortcut"
    exit 5
}

$TargetUser = "$env:USERDOMAIN\$env:USERNAME"
$Action = New-ScheduledTaskAction -Execute $PyExe -Argument "`"$SupScript`"" -WorkingDirectory $WorkDir
$Trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero)
# Worker ALWAYS runs with Limited (non-elevated) privileges under interactive user
$Principal = New-ScheduledTaskPrincipal -UserId $TargetUser -LogonType Interactive -RunLevel Limited

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Principal $Principal `
    -Description "Read-only DATA_ONLY SHADOW supervisor (no broker orders, no real/DEMO execution)." `
    -Force | Out-Null

# Verify registration succeeded
$Task = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
$Info = Get-ScheduledTaskInfo -TaskName $TaskName -ErrorAction Stop
Write-Output "TASK_REGISTERED=OK"
$Task | Select-Object TaskName, State, @{N="RunLevel";E={$_.Principal.RunLevel}}, @{N="Execute";E={$_.Actions.Execute}}, @{N="Arguments";E={$_.Actions.Arguments}} | Format-List
$Info | Select-Object LastRunTime, LastTaskResult, NextRunTime | Format-List
