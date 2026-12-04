param(
    [Parameter(Mandatory = $true)] [string] $BindAddress,
    [Parameter(Mandatory = $true)] [string] $TokenFile,
    [string] $InstallDir = (Join-Path $env:LOCALAPPDATA 'SonomillLaptopAgent'),
    [ValidateRange(1024, 65535)] [int] $Port = 8189,
    [switch] $RegisterTask
)

$ErrorActionPreference = 'Stop'

function Fail([string] $Message) { throw "Sonomill laptop agent: $Message" }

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
if (-not (Test-Path -LiteralPath (Join-Path $sourceDir 'laptop-agent.py'))) { Fail 'Keep install.ps1 beside laptop-agent.py.' }
New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
$agentPath = Join-Path $InstallDir 'laptop-agent.py'
$tokenDest = Join-Path $InstallDir 'laptop-agent.token'
$configPath = Join-Path $InstallDir 'agent.json'
$servicesPath = Join-Path $InstallDir 'services.json'
Copy-Item -LiteralPath (Join-Path $sourceDir 'laptop-agent.py') -Destination $agentPath -Force
Copy-Item -LiteralPath $TokenFile -Destination $tokenDest -Force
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
$config = [ordered]@{ bind_address = $BindAddress; port = $Port; token_file = $tokenDest; services_file = $servicesPath }
$config | ConvertTo-Json | Set-Content -LiteralPath $configPath -Encoding utf8

# Restrict the token file to the current Windows account.
& icacls.exe $tokenDest /inheritance:r /grant:r "$($env:USERDOMAIN)\$($env:USERNAME):(R,W)" | Out-Null
if ($LASTEXITCODE -ne 0) { Fail 'Could not restrict token-file permissions. Remove the copied token and fix its ACL before starting the agent.' }

$python = (Get-Command python.exe -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if (-not $python) { $python = (Get-Command py.exe -ErrorAction SilentlyContinue | Select-Object -First 1).Source }
if (-not $python) { Fail 'Python 3 is not on PATH. Install Python 3.11 or newer, reopen PowerShell, and retry.' }

if ($RegisterTask) {
    $taskName = 'Sonomill Laptop Agent'
    $taskPython = (Get-Command pythonw.exe -ErrorAction SilentlyContinue | Select-Object -First 1).Source
    if (-not $taskPython) { $taskPython = $python }
    $arguments = '"{0}" --config "{1}"' -f $agentPath, $configPath
    $action = New-ScheduledTaskAction -Execute $taskPython -Argument $arguments -WorkingDirectory $InstallDir
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User "$($env:USERDOMAIN)\$($env:USERNAME)"
    $principal = New-ScheduledTaskPrincipal -UserId "$($env:USERDOMAIN)\$($env:USERNAME)" -LogonType Interactive -RunLevel Limited
    $existingTask = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if ($existingTask) {
        $isOurs = @($existingTask.Actions | Where-Object { $_.Arguments -and $_.Arguments.Contains($InstallDir) }).Count -gt 0
        if (-not $isOurs) { Fail "A different scheduled task already uses '$taskName'; it was left unchanged." }
        Set-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal | Out-Null
    } else {
        Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Description 'Optional Sonomill laptop status and service agent' | Out-Null
    }
    Start-ScheduledTask -TaskName $taskName
}

Write-Output "Installed Sonomill laptop agent in $InstallDir"
Write-Output "It is bound only to $BindAddress`:$Port. Review services.json before using start/stop controls."
if ($lms) { Write-Output 'LM Studio commands were found and added to services.json.' }
else { Write-Output 'LM Studio was not found on PATH; configure its command in services.json if you want service controls.' }
if (-not $RegisterTask) {
    Write-Output "Start it with: `"$python`" `"$agentPath`" --config `"$configPath`""
    Write-Output "Re-run install.ps1 with -RegisterTask only if you want it to start at sign-in."
}
