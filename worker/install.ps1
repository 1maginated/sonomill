# Sonomill Worker installer (was the laptop helper until 7 Dec 2026). Run on the second computer. docs/WORKER-SETUP.md.
param(
    [Parameter(Mandatory = $true)] [string] $BindAddress,
    [Parameter(Mandatory = $true)] [string] $TokenFile,
    [string] $InstallDir = (Join-Path $env:LOCALAPPDATA 'SonomillWorker'),
    [ValidateRange(1024, 65535)] [int] $Port = 8189,
    [ValidateSet('laptop', 'desktop', '')] [string] $WorkerProfile = '',
    [string] $GitPullScript = '',                              # optional: the .ps1 the server's "Pull now" runs here (with -Force)
    [switch] $RegisterTask
)

$ErrorActionPreference = 'Stop'

function Fail([string] $Message) { throw "Sonomill Worker: $Message" }

$taskName = 'Sonomill Worker'
$oldTaskName = 'Sonomill Laptop Agent'                       # before the rename; replaced below when it is ours
$oldInstallDir = Join-Path $env:LOCALAPPDATA 'SonomillLaptopAgent'

# Laptop or always-on desktop: picks the default rules on the server (Settings > Worker). Asked once; a battery suggests laptop.
if (-not $WorkerProfile) {
    $hasBattery = @(Get-CimInstance -ClassName Win32_Battery -ErrorAction SilentlyContinue).Count -gt 0
    $suggest = if ($hasBattery) { 'laptop' } else { 'desktop' }
    $answer = Read-Host "Is this a laptop you also use, or an always-on desktop? [laptop/desktop] (Enter = $suggest)"
    $picked = if ($answer) { $answer.Trim().ToLower() } else { $suggest }
    if ($picked -notin @('laptop', 'desktop')) { Fail 'Answer laptop or desktop, or pass -WorkerProfile.' }
    $WorkerProfile = $picked
}

# The old helper's task may hold this port: stop it first so the port check below sees the port free. It is removed once the
# new task is registered, and only when its action points at the old helper folder (never someone else's task).
$oldTask = Get-ScheduledTask -TaskName $oldTaskName -ErrorAction SilentlyContinue
$oldIsOurs = $oldTask -and (@($oldTask.Actions | Where-Object { $_.Arguments -and $_.Arguments.Contains($oldInstallDir) }).Count -gt 0)
if ($RegisterTask -and $oldIsOurs) { Stop-ScheduledTask -TaskName $oldTaskName -ErrorAction SilentlyContinue; Start-Sleep -Seconds 2 }
# Reinstall: our own running Worker holds the port, so stop it before the port check (8 Dec). Only when the task is ours;
# -RegisterTask starts it again at the end, and its 5-minute trigger restarts it if a later step fails.
$ownTask = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($RegisterTask -and $ownTask -and (@($ownTask.Actions | Where-Object { $_.Arguments -and $_.Arguments.Contains($InstallDir) }).Count -gt 0)) {
    Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
}

try { $ip = [System.Net.IPAddress]::Parse($BindAddress) } catch { Fail 'BindAddress must be an IPv4 address assigned to this laptop.' }
if ($ip.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork -or
    [System.Net.IPAddress]::Any.Equals($ip) -or [System.Net.IPAddress]::Loopback.Equals($ip) -or
    $ip.GetAddressBytes()[0] -ge 224) {
    Fail 'BindAddress must be a specific private LAN or Tailscale IPv4 address (not 0.0.0.0).'
}
$octets = $ip.GetAddressBytes()
$isPrivate = ($octets[0] -eq 10) -or
    ($octets[0] -eq 172 -and $octets[1] -ge 16 -and $octets[1] -le 31) -or
    ($octets[0] -eq 192 -and $octets[1] -eq 168) -or
    ($octets[0] -eq 100 -and $octets[1] -ge 64 -and $octets[1] -le 127)
if (-not $isPrivate) { Fail 'Use an RFC1918 LAN address or a Tailscale 100.64.0.0/10 address.' }
$localAddresses = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop | ForEach-Object { $_.IPAddress })
if ($BindAddress -notin $localAddresses) { Fail 'BindAddress is not assigned to this laptop. Use its Tailscale IPv4 address or a private LAN address.' }
$portProbe = $null
try {
    $portProbe = [System.Net.Sockets.TcpListener]::new($ip, $Port)
    $portProbe.Start()
} catch {
    Fail "TCP port $Port is unavailable on $BindAddress. Choose a free port with -Port before installing."
} finally {
    if ($portProbe) { $portProbe.Stop() }
}
if (-not (Test-Path -LiteralPath $TokenFile -PathType Leaf)) { Fail 'TokenFile does not exist.' }
$token = (Get-Content -LiteralPath $TokenFile -Raw).Trim()
if ($token.Length -lt 40) { Fail 'Token file looks too short; generate a new token on the Sonomill server.' }

$sourceDir = $PSScriptRoot
if (-not (Test-Path -LiteralPath (Join-Path $sourceDir 'worker-agent.py'))) { Fail 'Keep install.ps1 beside worker-agent.py.' }
New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
$agentPath = Join-Path $InstallDir 'worker-agent.py'
$tokenDest = Join-Path $InstallDir 'worker.token'
$configPath = Join-Path $InstallDir 'agent.json'
$servicesPath = Join-Path $InstallDir 'services.json'
Copy-Item -LiteralPath (Join-Path $sourceDir 'worker-agent.py') -Destination $agentPath -Force
$restartPath = Join-Path $InstallDir 'restart.ps1'
Copy-Item -LiteralPath (Join-Path $sourceDir 'restart.ps1') -Destination $restartPath -Force
Copy-Item -LiteralPath $TokenFile -Destination $tokenDest -Force
$oldServices = Join-Path $oldInstallDir 'services.json'
if (-not (Test-Path -LiteralPath $servicesPath) -and (Test-Path -LiteralPath $oldServices)) {
    Copy-Item -LiteralPath $oldServices -Destination $servicesPath       # keep the LM Studio / ComfyUI commands you already set
}
if (-not (Test-Path -LiteralPath $servicesPath)) {
    Copy-Item -LiteralPath (Join-Path $sourceDir 'services.example.json') -Destination $servicesPath
}
$services = Get-Content -LiteralPath $servicesPath -Raw | ConvertFrom-Json
$lms = (Get-Command lms.exe -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if (-not $lms) { $lms = (Get-Command lms -ErrorAction SilentlyContinue | Select-Object -First 1).Source }
if ($lms -and $services.lmstudio) {
    $servicesChanged = $false
    if (-not $services.lmstudio.start) {
        $services.lmstudio.start = @($lms, 'server', 'start', '--port', '1234')
        $servicesChanged = $true
    }
    if (-not $services.lmstudio.stop) {
        $services.lmstudio.stop = @($lms, 'server', 'stop')
        $servicesChanged = $true
    }
    if ($servicesChanged) {
        $services | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $servicesPath -Encoding utf8
    }
}
if ($GitPullScript) {
    if (-not ([System.IO.Path]::IsPathRooted($GitPullScript)) -or -not $GitPullScript.ToLower().EndsWith('.ps1') -or -not (Test-Path -LiteralPath $GitPullScript -PathType Leaf)) {
        Fail 'GitPullScript must be the full path of an existing .ps1 file.'
    }
    $GitPullScript = (Resolve-Path -LiteralPath $GitPullScript).Path
}
$config = [ordered]@{ bind_address = $BindAddress; port = $Port; token_file = $tokenDest; services_file = $servicesPath; profile = $WorkerProfile; git_pull_script = $GitPullScript }
$config | ConvertTo-Json | Set-Content -LiteralPath $configPath -Encoding utf8

# Restrict the token file to the current Windows account.
& icacls.exe $tokenDest /inheritance:r /grant:r "$($env:USERDOMAIN)\$($env:USERNAME):(R,W)" | Out-Null
if ($LASTEXITCODE -ne 0) { Fail 'Could not restrict token-file permissions. Remove the copied token and fix its ACL before starting the agent.' }

$python = (Get-Command python.exe -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if (-not $python) { $python = (Get-Command py.exe -ErrorAction SilentlyContinue | Select-Object -First 1).Source }
if (-not $python) { Fail 'Python 3 is not on PATH. Install Python 3.11 or newer, reopen PowerShell, and retry.' }

if ($RegisterTask) {
    $taskPython = (Get-Command pythonw.exe -ErrorAction SilentlyContinue | Select-Object -First 1).Source
    if (-not $taskPython) { $taskPython = $python }
    $arguments = '"{0}" --config "{1}"' -f $agentPath, $configPath
    $action = New-ScheduledTaskAction -Execute $taskPython -Argument $arguments -WorkingDirectory $InstallDir
    # Start at sign-in, and re-check every 5 minutes so a Worker that was closed comes back by itself (8 Dec).
    $atLogOn = New-ScheduledTaskTrigger -AtLogOn -User "$($env:USERDOMAIN)\$($env:USERNAME)"
    $every5 = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 5)
    $trigger = @($atLogOn, $every5)
    # Windows' defaults stop a task on battery and after 3 days, and never restart it. The server's require_ac rule
    # already decides about battery, so the Worker keeps running and just reports it. IgnoreNew: one copy only.
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) `
        -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew -StartWhenAvailable
    $principal = New-ScheduledTaskPrincipal -UserId "$($env:USERDOMAIN)\$($env:USERNAME)" -LogonType Interactive -RunLevel Limited
    $existingTask = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if ($existingTask) {
        $isOurs = @($existingTask.Actions | Where-Object { $_.Arguments -and $_.Arguments.Contains($InstallDir) }).Count -gt 0
        if (-not $isOurs) { Fail "A different scheduled task already uses '$taskName'; it was left unchanged." }
        Set-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings | Out-Null
    } else {
        Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description 'Sonomill Worker: lets the Sonomill server run heavy jobs on this computer' | Out-Null
    }
    if ($oldIsOurs) {
        Unregister-ScheduledTask -TaskName $oldTaskName -Confirm:$false
        Write-Output "Replaced the old '$oldTaskName' task. Its folder $oldInstallDir is left in place; remove it with uninstall.ps1 -Legacy -RemoveFiles."
    }
    Start-ScheduledTask -TaskName $taskName
    # A desktop shortcut to restart it by hand.
    $desktop = [Environment]::GetFolderPath('Desktop')
    if ($desktop) {
        $shell = New-Object -ComObject WScript.Shell
        $lnk = $shell.CreateShortcut((Join-Path $desktop 'Restart Sonomill Worker.lnk'))
        $lnk.TargetPath = (Get-Command powershell.exe).Source
        $lnk.Arguments = '-NoProfile -ExecutionPolicy Bypass -File "{0}"' -f $restartPath
        $lnk.WorkingDirectory = $InstallDir
        $lnk.Description = 'Restart the Sonomill Worker'
        $lnk.Save()
        Write-Output "Added a 'Restart Sonomill Worker' shortcut to the desktop."
    }
}

Write-Output "Installed the Sonomill Worker ($WorkerProfile profile) in $InstallDir"
Write-Output "It is bound only to $BindAddress`:$Port. Review services.json before using start/stop controls."
if ($lms) { Write-Output 'LM Studio commands were found and added to services.json.' }
else { Write-Output 'LM Studio was not found on PATH; configure its command in services.json if you want service controls.' }
Write-Output "On the Sonomill server, open Settings > Worker and choose '$(if ($WorkerProfile -eq 'desktop') { 'Always-on desktop' } else { 'Laptop' })' (or run: python worker_settings.py set profile=$WorkerProfile)."
if ($oldTask -and -not $oldIsOurs) { Write-Output "A task named '$oldTaskName' that is not this helper's was left unchanged." }
if (-not $RegisterTask) {
    Write-Output "Start it with: `"$python`" `"$agentPath`" --config `"$configPath`""
    Write-Output "Re-run install.ps1 with -RegisterTask only if you want it to start at sign-in."
}
