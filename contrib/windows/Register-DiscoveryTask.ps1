# Registers the Task Scheduler task "Discovery Weekly": every Monday at 3:05 AM runs run-discovery.ps1, which does
#   judge (dry run unless digest\discovery\judge-apply.flag exists) -> refresh YouTube listens/candidates -> plan -> fetch --apply -> status
# so each ISO week up to 20 new trial songs are chosen (from YouTube Mixes of the listener's own songs, then Last.fm) and downloaded to D:\Music\library\Discovery Trial,
# tagged with cover art. The 4 AM daily-mixes run picks them up. Output goes to digest\discovery\run.log (cut at 300 KB).
# Stop it any time: create digest\discovery\STOP, or Disable-ScheduledTask -TaskName 'Discovery Weekly'. Re-running this script replaces the task.
# release prep 30 Nov 2026: folders and Python come from where this script lives and from PATH (no personal paths).
$Nav = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path   # the app folder (this script lives in contrib\windows)
$PyCmd = Get-Command python -ErrorAction SilentlyContinue
$PyDir = if ($PyCmd) { Split-Path -Parent $PyCmd.Source } else { Write-Warning 'python.exe was not found on PATH'; '' }
$action    = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $Nav + '\run-discovery.ps1"')
$trigger   = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At 3:05AM
$settings  = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 1)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'Discovery Weekly' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Weekly discovery: judge, plan and fetch up to 20 trial songs (discovery.py).' -Force | Out-Null
Get-ScheduledTask -TaskName 'Discovery Weekly' | Select-Object TaskName, State
