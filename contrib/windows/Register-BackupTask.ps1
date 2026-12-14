# Registers the Task Scheduler task "Sonomill Backup" (roadmap item 36a, 14 Dec 2026): runs `python -m sonomill.ops.backup run` every night at
# 2:30 AM, hidden (pythonw). Where the backup goes, how many snapshots stay and what is in it: docs\BACKUPS.md.
# 2:30 AM is after Navidrome's own 2:00 AM database backup and before the 3:30 AM digest. Current user, runs on battery, a start
# missed while the PC was off runs when it is back, one instance at a time, 3 hour limit.
# Only for servers that use Windows scheduled tasks: the built-in scheduler already runs the backup job.
# Re-running this script replaces the task. Remove it with: Unregister-ScheduledTask -TaskName 'Sonomill Backup' -Confirm:$false
$Nav = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path   # the app folder (this script lives in contrib\windows)
$PyCmd = Get-Command python -ErrorAction SilentlyContinue
$PyDir = if ($PyCmd) { Split-Path -Parent $PyCmd.Source } else { Write-Warning 'python.exe was not found on PATH'; '' }
$pyw = Join-Path $PyDir 'pythonw.exe'
$action    = New-ScheduledTaskAction -Execute $pyw -Argument '-m sonomill.ops.backup run' -WorkingDirectory $Nav
$trigger   = New-ScheduledTaskTrigger -Daily -At 2:30AM
$settings  = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 3)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'Sonomill Backup' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Nightly backup of the Sonomill settings, logins, Navidrome database and covers. sonomill.ops.backup run' -Force | Out-Null
Get-ScheduledTask -TaskName 'Sonomill Backup' | Select-Object TaskName, State
