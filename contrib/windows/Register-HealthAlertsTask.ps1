# Registers the Task Scheduler task "Sonomill Health Alerts" (24 Dec 2026): runs `python -m sonomill.ops.health_alerts` every
# 10 minutes, hidden (pythonw), like the built-in scheduler's "health-alerts" job. It calls your check-in address and sends what
# broke to your phone (ntfy) or webhook; the addresses come from Settings > Services and keys. Details: docs\HEALTH.md.
# Only for servers that run Sonomill with Windows tasks. Its own task, so it still speaks up when the dashboard is down.
# Re-running this script replaces the task. Remove it with: Unregister-ScheduledTask -TaskName 'Sonomill Health Alerts' -Confirm:$false
$Nav = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path   # the app folder (this script lives in contrib\windows)
$PyCmd = Get-Command python -ErrorAction SilentlyContinue
$PyDir = if ($PyCmd) { Split-Path -Parent $PyCmd.Source } else { Write-Warning 'python.exe was not found on PATH'; '' }
$pyw = Join-Path $PyDir 'pythonw.exe'
$action    = New-ScheduledTaskAction -Execute $pyw -Argument '-m sonomill.ops.health_alerts' -WorkingDirectory $Nav
$trigger   = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 10)
$settings  = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'Sonomill Health Alerts' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Tells your phone when something in Sonomill breaks. python -m sonomill.ops.health_alerts' -Force | Out-Null
Get-ScheduledTask -TaskName 'Sonomill Health Alerts' | Select-Object TaskName, State
