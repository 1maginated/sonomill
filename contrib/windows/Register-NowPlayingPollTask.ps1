# Register-NowPlayingPollTask.ps1 - logon task for nowplaying_poll.py (20 Nov 2026, docs/BACKLOG.md LST-02).
# Same pattern as 'YouTube Listen Receiver': hidden through run-hidden.vbs, starts at logon (1 min delay so Docker and
# Navidrome are up), runs until logoff, restarts 3 times on failure. The poller itself also retries with back-off.
# Read-only on Navidrome; writes only digest\nowplaying-api.jsonl. Stop it for good: create digest\nowplaying-api.STOP
# or disable the task. Re-running this script replaces the task.
# release prep 30 Nov 2026: folders and Python come from where this script lives and from PATH (no personal paths).
$Nav = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path   # the app folder (this script lives in contrib\windows)
$PyCmd = Get-Command python -ErrorAction SilentlyContinue
$PyDir = if ($PyCmd) { Split-Path -Parent $PyCmd.Source } else { Write-Warning 'python.exe was not found on PATH'; '' }
$name = 'Navidrome Now Playing Poll'
$py = Join-Path $PyDir 'python.exe'
$args = ('//B //Nologo "' + $Nav + '\run-hidden.vbs" "') + $py + ('" "' + $Nav + '\nowplaying_poll.py" --watch --seconds 10')
$action   = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument $args -WorkingDirectory ($Nav)
$trigger  = New-ScheduledTaskTrigger -AtLogOn -User "$env:COMPUTERNAME\$env:USERNAME"
$trigger.Delay = 'PT1M'
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
            -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Principal $principal `
    -Description ('Records track starts from Navidrome getNowPlaying (AmpSonic no longer logs Now Playing). ' + $Nav + '\nowplaying_poll.py') -Force | Out-Null
Get-ScheduledTask -TaskName $name | Select-Object TaskName, State
