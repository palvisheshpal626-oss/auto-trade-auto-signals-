# Optional User-Level Windows Logon Task Installer for shadow_supervisor.py (No Admin Required)
$Action = New-ScheduledTaskAction -Execute "E:\AI tool for tr\backend\.venv\Scripts\python.exe" -Argument "`"E:\AI tool for tr\scripts\shadow_supervisor.py`"" -WorkingDirectory "E:\AI tool for tr"
$Trigger = New-ScheduledTaskTrigger -AtLogOn
$Settings = New-ScheduledTaskSettingsSet -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName "AITradingTerminal_ShadowSupervisor" -Action $Action -Trigger $Trigger -Settings $Settings -Description "Read-only DATA_ONLY SHADOW supervisor (no broker orders)." -Force
