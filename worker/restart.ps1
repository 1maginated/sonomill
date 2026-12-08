# Restart the Sonomill Worker on this computer. install.ps1 -RegisterTask puts a "Restart Sonomill Worker" shortcut on
# the desktop that runs this. The task also restarts itself on failure and re-checks every 5 minutes (docs/WORKER-SETUP.md).
$ErrorActionPreference = 'Stop'
if (-not (Get-ScheduledTask -TaskName 'Sonomill Worker' -ErrorAction SilentlyContinue)) {
    Write-Output 'The Sonomill Worker task is not installed. Run install.ps1 -RegisterTask first (docs/WORKER-SETUP.md).'
    Start-Sleep -Seconds 8
    exit 1
}
Stop-ScheduledTask -TaskName 'Sonomill Worker' -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
Start-ScheduledTask -TaskName 'Sonomill Worker'
Start-Sleep -Seconds 3
$state = (Get-ScheduledTask -TaskName 'Sonomill Worker').State
Write-Output "Sonomill Worker restarted (task state: $state)."
Start-Sleep -Seconds 4
