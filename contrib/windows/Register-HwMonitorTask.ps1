# Run ONCE from an ADMINISTRATOR PowerShell. Registers the task "Navidrome HW Monitor": starts LibreHardwareMonitor at logon with
# highest privileges (it needs admin to read CPU power and to open its local web port). It listens on 127.0.0.1:8085 only
# (settings in tools\LibreHardwareMonitor\LibreHardwareMonitor.config). The dashboard panel panels\server_power.py reads
# http://127.0.0.1:8085/data.json. Nothing is written to your music or project files.
# Re-running replaces the task. Remove with: Unregister-ScheduledTask -TaskName 'Navidrome HW Monitor' -Confirm:$false
# release prep 30 Nov 2026: folders and Python come from where this script lives and from PATH (no personal paths).
$Nav = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path   # the app folder (this script lives in contrib\windows)
$PyCmd = Get-Command python -ErrorAction SilentlyContinue
$PyDir = if ($PyCmd) { Split-Path -Parent $PyCmd.Source } else { Write-Warning 'python.exe was not found on PATH'; '' }
$exe = ($Nav + '\tools\LibreHardwareMonitor\LibreHardwareMonitor.exe')
$action    = New-ScheduledTaskAction -Execute $exe -WorkingDirectory (Split-Path $exe)
$trigger   = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings  = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest
Register-ScheduledTask -TaskName 'Navidrome HW Monitor' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'LibreHardwareMonitor, web server on 127.0.0.1:8085, for the dashboard power panel' -Force | Out-Null
# It is already running if you started it by hand; the task only takes effect at the next logon.
Get-ScheduledTask -TaskName 'Navidrome HW Monitor' | Select-Object TaskName, State
