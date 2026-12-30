# Registers the Task Scheduler task "Library Digest": runs run-digest.ps1 daily at 3:30 AM (after the 2:00 AM Navidrome backup and the
# any copy of your own at 3:00 AM, before the 4:00 AM mix redraw). Same style as the artist tasks: current user, interactive, hidden window,
# runs on battery, a start missed while the PC was off runs when it is back, one instance at a time, 30 minute limit.
# Re-running this script replaces the task. Remove it with: Unregister-ScheduledTask -TaskName 'Library Digest' -Confirm:$false
# release prep 30 Nov 2026: folders and Python come from where this script lives and from PATH (no personal paths).
$Nav = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path   # the app folder (this script lives in contrib\windows)
$PyCmd = Get-Command python -ErrorAction SilentlyContinue
$PyDir = if ($PyCmd) { Split-Path -Parent $PyCmd.Source } else { Write-Warning 'python.exe was not found on PATH'; '' }
$action    = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ' + $Nav + '\run-digest.ps1')
$trigger   = New-ScheduledTaskTrigger -Daily -At 3:30AM
$settings  = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 60)   # 21 Nov 2026: 30 -> 60 (owner), room for other listeners' runs
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'Library Digest' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description ('Nightly read-only listening-profile digest (' + $Nav + '\digest.py); one snapshot per run in digest\history.') -Force | Out-Null
Get-ScheduledTask -TaskName 'Library Digest' | Select-Object TaskName, State
