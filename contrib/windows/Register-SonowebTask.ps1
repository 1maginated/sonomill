# Register-SonowebTask.ps1 (30 Nov 2026): start the Sonomill listener page (sonoweb) at logon, hidden, like the dashboard.
# Run once in PowerShell:  powershell -ExecutionPolicy Bypass -File .\contrib\windows\Register-SonowebTask.ps1
# Remove it again:          Unregister-ScheduledTask -TaskName 'Sonomill Listener Page' -Confirm:$false
$ErrorActionPreference = 'Stop'
$here = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path   # the app folder (this script lives in contrib\windows)
$pyw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pyw) { $pyw = (Join-Path (Split-Path (Get-Command python.exe).Source) 'pythonw.exe') }
$action = New-ScheduledTaskAction -Execute $pyw -Argument '-m sonoweb.server' -WorkingDirectory $here
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) `
  -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName 'Sonomill Listener Page' -Action $action -Trigger $trigger -Settings $settings `
  -Description 'Sonomill listener page: onboarding, search and song requests (sonoweb). Port from dashboard\config.json listener_web.' -Force | Out-Null
Start-ScheduledTask -TaskName 'Sonomill Listener Page'
Write-Host 'Registered and started: Sonomill Listener Page'
