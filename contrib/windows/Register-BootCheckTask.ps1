# Registers the Task Scheduler task "Boot Check": runs boot-check.ps1 two minutes after logon, so a restart or power cut heals itself
# (starts Navidrome / FreeLLMAPI / the dashboard if down, resumes the inset pass if work is left, writes digest\boot-check.json).
# Same style as the other hidden tasks: run-hidden.vbs, current user, interactive, runs on battery, a start missed while the PC was off
# runs when it is back, one instance at a time, 20 minute limit. Re-running this script replaces the task.
# Remove it with: Unregister-ScheduledTask -TaskName 'Boot Check' -Confirm:$false
# release prep 30 Nov 2026: folders and Python come from where this script lives and from PATH (no personal paths).
$Nav = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path   # the app folder (this script lives in contrib\windows)
$PyCmd = Get-Command python -ErrorAction SilentlyContinue
$PyDir = if ($PyCmd) { Split-Path -Parent $PyCmd.Source } else { Write-Warning 'python.exe was not found on PATH'; '' }
$action    = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument ('//B //Nologo ' + $Nav + '\run-hidden.vbs powershell.exe -NoProfile -ExecutionPolicy Bypass -File ' + $Nav + '\boot-check.ps1')
$trigger   = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$trigger.Delay = 'PT2M'
$settings  = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 20)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'Boot Check' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description ('After logon: waits for Navidrome, FreeLLMAPI and the dashboard, starts what is down, resumes the inset pass (' + $Nav + '\boot-check.ps1).') -Force | Out-Null
Get-ScheduledTask -TaskName 'Boot Check' | Select-Object TaskName, State
