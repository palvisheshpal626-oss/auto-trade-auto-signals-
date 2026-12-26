# Optional User-Level Windows Logon Task Installer for shadow_supervisor.py (No Admin Required)
$ErrorActionPreference = "Stop"

$PyExe = "E:\AI tool for tr\backend\.venv\Scripts\python.exe"
$SupScript = "E:\AI tool for tr\scripts\shadow_supervisor.py"
$WorkDir = "E:\AI tool for tr"
$TaskName = "AITradingTerminal_ShadowSupervisor"

if (-not (Test-Path $PyExe)) {
    throw "Python executable not found: $PyExe"
}
if (-not (Test-Path $SupScript)) {
    throw "Supervisor script not found: $SupScript"
}

$Action = New-ScheduledTaskAction `
    -Execute $PyExe `
    -Argument "`"$SupScript`"" `
    -WorkingDirectory $WorkDir

$Trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME

$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero)

$Principal = New-ScheduledTaskPrincipal `
    -UserId "$env:USERDOMAIN\$env:USERNAME" `
    -LogonType Interactive `
    -RunLevel Limited

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Principal $Principal `
    -Description "Read-only DATA_ONLY SHADOW supervisor (no broker orders, no real/DEMO execution)." `
    -Force | Out-Null

Get-ScheduledTask -TaskName $TaskName | Select-Object TaskName, State, @{N="Execute";E={$_.Actions.Execute}}, @{N="Arguments";E={$_.Actions.Arguments}}, @{N="WorkingDirectory";E={$_.Actions.WorkingDirectory}} | Format-List
Get-ScheduledTaskInfo -TaskName $TaskName | Select-Object LastRunTime, LastTaskResult, NextRunTime | Format-List
