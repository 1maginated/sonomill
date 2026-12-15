# Registers the Task Scheduler task "Sonomill Tempo Tiers" (15 Dec 2026): every Wednesday at 4:10 AM, hidden (pythonw), it measures
# how slowed or sped up each edit is (speed-tiers.py, against the original in the library or a 30 second store preview), then
# turns those speeds into tiers (songid.py --tiers, digest\song-tiers.json). The nightly tempo tags step in run-digest.ps1 reads
# that file to add "Slowed (Heavy)" and the like. This is the built-in scheduler's weekly "tempo-tiers" job (schedule.default.json);
# the original server never had it, so its speed report stayed at 20 Nov. Writes only digest\ files, never a song.
# Current user, runs on battery, a start missed while the PC was off runs when it is back, one instance at a time, 40 minute limit.
# Only for servers that use Windows scheduled tasks: the built-in scheduler already runs this job.
# Re-running this script replaces the task. Remove it with: Unregister-ScheduledTask -TaskName 'Sonomill Tempo Tiers' -Confirm:$false
$Nav = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path   # the app folder (this script lives in contrib\windows)
$PyCmd = Get-Command python -ErrorAction SilentlyContinue
$PyDir = if ($PyCmd) { Split-Path -Parent $PyCmd.Source } else { Write-Warning 'python.exe was not found on PATH'; '' }
$pyw = Join-Path $PyDir 'pythonw.exe'
# Two actions run one after the other: the speeds first, then the tiers built from them.
$actions = @(
  (New-ScheduledTaskAction -Execute $pyw -Argument 'speed-tiers.py --budget 1200 --previews' -WorkingDirectory $Nav),
  (New-ScheduledTaskAction -Execute $pyw -Argument 'songid.py --tiers --new-only --budget 300' -WorkingDirectory $Nav)
)
$trigger   = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Wednesday -At 4:10AM
$settings  = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 40)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'Sonomill Tempo Tiers' -Action $actions -Trigger $trigger -Settings $settings -Principal $principal -Description 'Weekly: measure the speed of slowed and sped-up edits (speed-tiers.py) and update their tiers (songid.py --tiers).' -Force | Out-Null
Get-ScheduledTask -TaskName 'Sonomill Tempo Tiers' | Select-Object TaskName, State
