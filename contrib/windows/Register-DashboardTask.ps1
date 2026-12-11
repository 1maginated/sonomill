# Registers the Task Scheduler task "Navidrome Dashboard": starts dashboard\server.py at logon, hidden (pythonw), keeps it running.
# Same style as the other tasks: current user, interactive, runs on battery, one instance, no time limit, restarts up to 3 times
# (1 minute apart) if the server crashes. The server only READS project files; it accepts no commands.
# Re-running this script replaces the task. Remove it with: Unregister-ScheduledTask -TaskName 'Navidrome Dashboard' -Confirm:$false
# release prep 30 Nov 2026: folders and Python come from where this script lives and from PATH (no personal paths).
$Nav = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path   # the app folder (this script lives in contrib\windows)
$PyCmd = Get-Command python -ErrorAction SilentlyContinue
$PyDir = if ($PyCmd) { Split-Path -Parent $PyCmd.Source } else { Write-Warning 'python.exe was not found on PATH'; '' }
$pyw = Join-Path $PyDir 'pythonw.exe'
$action    = New-ScheduledTaskAction -Execute $pyw -Argument 'server.py' -WorkingDirectory ($Nav + '\dashboard')
$trigger   = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings  = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'Navidrome Dashboard' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Read-only project status page on port 4540 (localhost and Tailscale). dashboard\server.py' -Force | Out-Null
Get-ScheduledTask -TaskName 'Navidrome Dashboard' | Select-Object TaskName, State
