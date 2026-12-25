# Registers the Task Scheduler task "Sonomill Updater" (roadmap item 30, 14 Dec 2026): runs `python updater.py tick` every
# 15 minutes, hidden (pythonw). A tick installs what you asked for with Admin > Settings > Updates > Install now, or, with
# "Install by itself" on, the newest allowed update inside your maintenance window. It takes a backup first, checks the
# dashboard and listener page afterwards and goes back by itself when they stop answering. Details: docs\UPDATING.md.
# The updater stops and starts the 'Navidrome Dashboard' and 'Sonomill Listener Page' tasks, and restarts the 'YouTube Listen
# Receiver' and 'Navidrome Now Playing Poll' tasks when they run, so it runs as its own task,
# as the same user, never inside the dashboard. One instance at a time; a run may take up to an hour.
# Re-running this script replaces the task. Remove it with: Unregister-ScheduledTask -TaskName 'Sonomill Updater' -Confirm:$false
$Nav = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path   # the app folder (this script lives in contrib\windows)
$PyCmd = Get-Command python -ErrorAction SilentlyContinue
$PyDir = if ($PyCmd) { Split-Path -Parent $PyCmd.Source } else { Write-Warning 'python.exe was not found on PATH'; '' }
$pyw = Join-Path $PyDir 'pythonw.exe'
$action    = New-ScheduledTaskAction -Execute $pyw -Argument 'updater.py tick' -WorkingDirectory $Nav
$trigger   = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 15)
$settings  = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'Sonomill Updater' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Installs Sonomill updates you asked for, with a backup, a health check and automatic rollback. updater.py tick' -Force | Out-Null
Get-ScheduledTask -TaskName 'Sonomill Updater' | Select-Object TaskName, State
