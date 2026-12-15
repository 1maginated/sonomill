# Sonomill Worker uninstaller. -Legacy removes the pre-rename "Sonomill Laptop Agent" install instead.
param(
    [string] $InstallDir = '',
    [switch] $Legacy,
    [switch] $RemoveFiles
)

$ErrorActionPreference = 'Stop'
$defaultDir = if ($Legacy) { Join-Path $env:LOCALAPPDATA 'SonomillLaptopAgent' } else { Join-Path $env:LOCALAPPDATA 'SonomillWorker' }
if (-not $InstallDir) { $InstallDir = $defaultDir }
$taskName = if ($Legacy) { 'Sonomill Laptop Agent' } else { 'Sonomill Worker' }
$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
$taskIsOurs = $false
if ($task) {
    $taskIsOurs = @($task.Actions | Where-Object { $_.Arguments -and $_.Arguments.Contains($InstallDir) }).Count -gt 0
    if ($taskIsOurs) {
        Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
        Write-Output "Removed the $taskName logon task."
        $lnk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Restart Sonomill Worker.lnk'
        if (-not $Legacy -and (Test-Path -LiteralPath $lnk)) { Remove-Item -LiteralPath $lnk -Force; Write-Output 'Removed the Restart Sonomill Worker shortcut.' }
        $win = Join-Path ([Environment]::GetFolderPath('Programs')) 'Sonomill Worker.lnk'
        if (-not $Legacy -and (Test-Path -LiteralPath $win)) { Remove-Item -LiteralPath $win -Force; Write-Output 'Removed the Sonomill Worker window from the Start menu.' }
    } else {
        Write-Output "A different task named $taskName was left unchanged."
    }
}
if ($RemoveFiles) {
    if ($task -and -not $taskIsOurs) { throw 'Refusing to remove files while a different scheduled task has the helper task name.' }
    if (-not (Test-Path -LiteralPath $InstallDir -PathType Container)) { throw "Install folder does not exist: $InstallDir" }
    $resolved = (Resolve-Path -LiteralPath $InstallDir).Path
    $expected = [System.IO.Path]::GetFullPath($defaultDir)
    if ($resolved -ne $expected) { throw "Refusing to remove files outside the default folder $expected." }
    Remove-Item -LiteralPath $resolved -Recurse -Force
    Write-Output 'Removed the Worker files and copied token. Rotate the server token if another copy may exist.'
} elseif ($task) {
    Write-Output "Files and token remain in $InstallDir. Pass -RemoveFiles to delete them after checking the folder."
} else {
    Write-Output 'No task was registered. Worker files were left in place.'
}
