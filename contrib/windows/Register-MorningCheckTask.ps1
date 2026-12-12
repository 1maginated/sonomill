# Registers the Task Scheduler task "Morning Check": runs the morning check (sonomill.ops.morning_check) every morning at 6:30 AM (after the 3:30 digest, the
# 4 AM mixes, the 4 AM cloud backup and the 5:40 doc check). Written 24 Nov 2026 (top-20 item 11, owner OK): the report had not
# been refreshed since 22 Nov because nothing ran it.
# The morning check is READ-ONLY: it writes only digest\morning-check.md.
# Same style as the other hidden tasks. Re-running replaces the task. Remove: Unregister-ScheduledTask -TaskName 'Morning Check' -Confirm:$false
# release prep 30 Nov 2026: folders and Python come from where this script lives and from PATH (no personal paths).
$Nav = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path   # the app folder (this script lives in contrib\windows)
$PyCmd = Get-Command python -ErrorAction SilentlyContinue
$PyDir = if ($PyCmd) { Split-Path -Parent $PyCmd.Source } else { Write-Warning 'python.exe was not found on PATH'; '' }
$py = Join-Path $PyDir 'python.exe'
$action    = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "//B //Nologo $Nav\run-hidden.vbs $py -m sonomill.ops.morning_check" -WorkingDirectory ($Nav)
$trigger   = New-ScheduledTaskTrigger -Daily -At '06:30'
$settings  = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'Morning Check' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Read-only morning check of last night''s runs (sonomill.ops.morning_check): writes digest\morning-check.md.' -Force | Out-Null
Get-ScheduledTask -TaskName 'Morning Check' | Select-Object TaskName, State
