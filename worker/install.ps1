# Sonomill Worker installer (was the laptop helper until 7 Dec 2026). Run on the second computer. docs/WORKER-SETUP.md.
# 14 Dec 2026 (roadmap 37): pair with a code instead of copying the token. Run with -Server <the address you open the dashboard
# with>; the installer asks for the code from Settings > Worker, picks this computer's address on the way to the server, gets
# the token and adds a firewall rule for the server only (when run as administrator). -TokenFile still works as before.
param(
    [string] $BindAddress = '',
    [string] $TokenFile = '',
    [string] $Server = '',
    [string] $PairCode = '',
    [switch] $NoFirewall,
    [string] $InstallDir = (Join-Path $env:LOCALAPPDATA 'SonomillWorker'),
    [ValidateRange(1024, 65535)] [int] $Port = 8189,
    [ValidateSet('laptop', 'desktop', '')] [string] $WorkerProfile = '',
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

if (-not $Server -and -not $TokenFile) { Fail 'Pass -Server <the Sonomill server address> to pair with a code, or -TokenFile with a copied token.' }
$serverIp = $null; $serverPort = 4540; $serverHost = ''; $pairUrl = ''; $base = ''
if ($Server) {
    # 16 Dec 2026: -Server takes the address the Sonomill page opens with, such as https://your-pc.your-tailnet.ts.net/sonomill
    # (Settings > Worker shows it). Then the pairing goes through the listener page, which reaches the dashboard even when
    # the dashboard listens on the server PC only. A bare host:port still pairs with the dashboard directly, as before.
    $raw = $Server.Trim() -replace '#.*$', '' -replace '\?.*$', ''
    $serverHost = $raw -replace '^https?://', '' -replace '/.*$', ''
    if ($serverHost -match '^(.+):(\d+)$') { $serverHost = $Matches[1]; $serverPort = [int]$Matches[2] }
    if ($raw -match '^https?://') {
        $base = ($raw -replace '/admin(/.*)?$', '').TrimEnd('/')
        $pairUrl = $base + '/api/worker/pair'
    } else {
        $pairUrl = 'http://{0}:{1}/api/worker/pair' -f $serverHost, $serverPort
    }
    try {
        $serverIp = @([System.Net.Dns]::GetHostAddresses($serverHost) | Where-Object { $_.AddressFamily -eq [System.Net.Sockets.AddressFamily]::InterNetwork })[0]
    } catch { $serverIp = $null }
    if (-not $serverIp) { Fail "Can't find the server '$serverHost'. Use the address you open the Sonomill dashboard with." }
    if (-not $BindAddress) {
        # This computer's own address on the way to the server (its Tailscale or LAN address).
        $route = @(Find-NetRoute -RemoteIPAddress $serverIp.ToString() -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress } | Select-Object -First 1)
        if (-not $route) { Fail "This computer has no route to $serverIp. Check that both are on the same network or Tailscale." }
        $BindAddress = $route[0].IPAddress
        Write-Output "Using this computer's address $BindAddress (the one it uses to reach the server)."
    }
}
if (-not $BindAddress) { Fail 'Pass -BindAddress with this computer''s private LAN or Tailscale address.' }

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
# 16 Dec 2026 (owner's real run): a reinstall over an older Worker failed with "port 8189 is unavailable", because that
# Worker still ran (its task was not recognised as ours, or it ran outside the task). Whatever holds the port is looked at:
# our own Worker (worker-agent.py, or laptop-agent.py before the rename) is stopped, anything else is named.
$holders = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -Unique)
foreach ($holder in $holders) {
    $proc = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $holder" -ErrorAction SilentlyContinue
    $cmdLine = if ($proc) { [string]$proc.CommandLine } else { '' }
    if ($cmdLine -match '(worker-agent|laptop-agent)\.py') {
        Stop-Process -Id $holder -Force -ErrorAction SilentlyContinue
        Write-Output "Stopped the Sonomill Worker that was already running (process $holder), so the new one can use port $Port."
        Start-Sleep -Seconds 2
    } elseif ($proc) {
        Fail ("TCP port $Port is used by $($proc.Name) (process $holder), which is not a Sonomill Worker. Close that " +
              "program, or choose another port with -Port.")
    }
}
$portProbe = $null
try {
    $portProbe = [System.Net.Sockets.TcpListener]::new($ip, $Port)
    $portProbe.Start()
} catch {
    Fail ("TCP port $Port is unavailable on $BindAddress. If an older Sonomill Worker is still running, stop it with " +
          "Stop-Process -Id (Get-NetTCPConnection -LocalPort $Port -State Listen).OwningProcess and run this again, " +
          "or choose another port with -Port.")
} finally {
    if ($portProbe) { $portProbe.Stop() }
}
$sourceDir = $PSScriptRoot
if (-not (Test-Path -LiteralPath (Join-Path $sourceDir 'worker-agent.py'))) { Fail 'Keep install.ps1 beside worker-agent.py.' }
if ($Server -and -not $TokenFile) {
    if (-not $PairCode) { $PairCode = Read-Host 'Pairing code from Settings > AI and Worker on the server (such as K7QM-3XRD)' }
    if (-not $PairCode.Trim()) { Fail 'No pairing code. Press "Pair a Worker" in Settings > AI and Worker on the server, then run this again.' }
    $pairBody = @{ code = $PairCode.Trim(); port = $Port; address = $BindAddress; name = $env:COMPUTERNAME; profile = $WorkerProfile } | ConvertTo-Json
    # 16 Dec 2026 (owner's run on beta.13): a bare host:4540 times out when the dashboard listens on the server PC only.
    # With no https:// given, try the address the Sonomill page usually opens with (Tailscale Serve: https://<host>/sonomill)
    # before giving up. Only "no answer at all" moves on; an answer from Sonomill (a wrong code) stops at once.
    $tries = @(@{ url = $pairUrl; base = $base })
    if (-not $base) { $tries += @{ url = ('https://{0}/sonomill/api/worker/pair' -f $serverHost); base = ('https://{0}/sonomill' -f $serverHost) } }
    $paired = $null; $unreached = @()
    foreach ($t in $tries) {
        try {
            $paired = Invoke-RestMethod -Method Post -Uri $t.url -Body $pairBody -ContentType 'application/json' -TimeoutSec 20 `
                -Headers @{ 'X-Sonomill' = '1' }
            if ($t.base -and $t.base -ne $base) { Write-Output "Reached the server through $($t.base), the address the Sonomill page opens with." }
            $base = $t.base; $pairUrl = $t.url
            break
        } catch {
            $err = $_
            $why = $err.ErrorDetails.Message
            $fromSonomill = $false
            try { $why = ($why | ConvertFrom-Json).error; $fromSonomill = [bool]$why } catch { }
            if (-not $err.Exception.Response -or ($t.url -ne $tries[0].url -and -not $fromSonomill)) {
                # no answer (timed out or refused), or the fallback reached something that isn't Sonomill
                $unreached += "$($t.url) ($($err.Exception.Message))"
                continue
            }
            if (-not $why) { $why = $err.Exception.Message }
            Fail "Pairing didn't work: $why"
        }
    }
    if (-not $paired) {
        Fail ("Couldn't reach the Sonomill server at " + ($unreached -join ' or ') + ". Copy the command from " +
              "Settings > AI and Worker again, which shows the address that page opens with, and check that the page opens in a " +
              "browser on this computer (with Tailscale on, if you use it).")
    }
    $token = [string]$paired.token
    if ($token.Length -lt 40) { Fail 'The server sent no usable token. Make a new pairing code and try again.' }
    Write-Output "Paired with the Sonomill server at $serverHost. It will reach this Worker at $BindAddress`:$Port."
} else {
    if (-not (Test-Path -LiteralPath $TokenFile -PathType Leaf)) { Fail 'TokenFile does not exist.' }
    $token = (Get-Content -LiteralPath $TokenFile -Raw).Trim()
    if ($token.Length -lt 40) { Fail 'Token file looks too short; generate a new token on the Sonomill server.' }
}

New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
$agentPath = Join-Path $InstallDir 'worker-agent.py'
$tokenDest = Join-Path $InstallDir 'worker.token'
$configPath = Join-Path $InstallDir 'agent.json'
$servicesPath = Join-Path $InstallDir 'services.json'
Copy-Item -LiteralPath (Join-Path $sourceDir 'worker-agent.py') -Destination $agentPath -Force
$windowPath = Join-Path $InstallDir 'worker-window.pyw'
Copy-Item -LiteralPath (Join-Path $sourceDir 'worker-window.pyw') -Destination $windowPath -Force
$restartPath = Join-Path $InstallDir 'restart.ps1'
Copy-Item -LiteralPath (Join-Path $sourceDir 'restart.ps1') -Destination $restartPath -Force
[System.IO.File]::WriteAllText($tokenDest, $token + "`n")          # written, never printed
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
# 14 Dec 2026 (roadmap 37): ComfyUI found in its usual folders (portable build or a git install with a venv). It listens on
# this computer and on the Worker's address so the server can reach it; Stop ends only the program on ComfyUI's port.
$comfyFound = $null
if ($services.comfy -and -not $services.comfy.start) {
    $roots = @("$env:USERPROFILE\ComfyUI_windows_portable", "$env:USERPROFILE\Desktop\ComfyUI_windows_portable",
        "$env:USERPROFILE\Downloads\ComfyUI_windows_portable", 'C:\ComfyUI_windows_portable', 'D:\ComfyUI_windows_portable',
        "$env:USERPROFILE\ComfyUI", "$env:USERPROFILE\Documents\ComfyUI", 'C:\ComfyUI', 'D:\ComfyUI')
    foreach ($r in $roots) {
        $portablePy = Join-Path $r 'python_embeded\python.exe'
        if ((Test-Path -LiteralPath $portablePy) -and (Test-Path -LiteralPath (Join-Path $r 'ComfyUI\main.py'))) {
            $comfyFound = $r
            $services.comfy.start = @($portablePy, '-s', 'ComfyUI\main.py', '--windows-standalone-build', '--listen', "127.0.0.1,$BindAddress", '--port', '8188')
            break
        }
        foreach ($venv in @('venv', '.venv')) {
            $venvPy = Join-Path $r "$venv\Scripts\python.exe"
            if ((Test-Path -LiteralPath $venvPy) -and (Test-Path -LiteralPath (Join-Path $r 'main.py'))) {
                $comfyFound = $r
                $services.comfy.start = @($venvPy, 'main.py', '--listen', "127.0.0.1,$BindAddress", '--port', '8188')
                break
            }
        }
        if ($comfyFound) { break }
    }
    if ($comfyFound) {
        $services.comfy.cwd = $comfyFound
        if (-not $services.comfy.stop) {
            $services.comfy.stop = @('powershell.exe', '-NoProfile', '-Command',
                'Get-NetTCPConnection -LocalPort 8188 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { Stop-Process -Id $_ }')
        }
        $services | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $servicesPath -Encoding utf8
    }
}

$config = [ordered]@{ bind_address = $BindAddress; port = $Port; token_file = $tokenDest; services_file = $servicesPath; profile = $WorkerProfile }
# 15 Dec 2026 (roadmap 37b): the Sonomill version these files came from, so the server can show it (Settings > Worker).
$initFile = Join-Path (Split-Path $sourceDir -Parent) 'sonomill\__init__.py'
if (Test-Path -LiteralPath $initFile) {
    $verMatch = [regex]::Match((Get-Content -LiteralPath $initFile -Raw), '__version__\s*=\s*["'']([^"'']+)["'']')
    if ($verMatch.Success) { $config.version = $verMatch.Groups[1].Value }
}
# 14 Dec 2026 (roadmap 41e): the server's address, for the Worker window (worker-window.pyw) to ask how it stands.
# 16 Dec 2026: with the page's https address (Tailscale Serve), the window asks there too (the listener page passes it on).
if ($base) { $config.server = $base } elseif ($serverHost) { $config.server = 'http://{0}:{1}' -f $serverHost, $serverPort }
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
    # 14 Dec 2026 (roadmap 41e): the Worker window in the Start menu: status, pause or resume, open Settings on the server.
    $programs = [Environment]::GetFolderPath('Programs')
    if ($programs -and $serverHost) {
        $shell = New-Object -ComObject WScript.Shell
        $win = $shell.CreateShortcut((Join-Path $programs 'Sonomill Worker.lnk'))
        $win.TargetPath = $taskPython
        $win.Arguments = '"{0}"' -f $windowPath
        $win.WorkingDirectory = $InstallDir
        $win.Description = 'Sonomill Worker: status, pause or resume'
        $win.Save()
        Write-Output "Added 'Sonomill Worker' to the Start menu: it shows whether the server may send jobs here, and pauses or resumes it."
    }
}

# 14 Dec 2026 (roadmap 37): the firewall rule, for the server's address only. Needs an administrator window; otherwise the
# exact command is printed. Skipped with -NoFirewall or when installing from a copied token file.
if ($serverIp -and -not $NoFirewall) {
    $ruleName = 'Sonomill Worker from server'
    $isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    $sb = $serverIp.GetAddressBytes()
    $fwProfile = if ($sb[0] -eq 100 -and $sb[1] -ge 64 -and $sb[1] -le 127) { 'Any' } else { 'Private' }
    $fwCmd = "New-NetFirewallRule -DisplayName '$ruleName' -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port -RemoteAddress $serverIp -Profile $fwProfile"
    if ($isAdmin) {
        Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule
        New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port -RemoteAddress $serverIp.ToString() -Profile $fwProfile | Out-Null
        Write-Output "Added the firewall rule '$ruleName': port $Port, from $serverIp only."
    } else {
        Write-Output "To let the server in, run this once in a PowerShell window opened as administrator:"
        Write-Output "  $fwCmd"
    }
}

Write-Output "Installed the Sonomill Worker ($WorkerProfile profile) in $InstallDir"
Write-Output "It is bound only to $BindAddress`:$Port. Review services.json before using start/stop controls."
if ($lms) { Write-Output 'LM Studio commands were found and added to services.json.' }
else { Write-Output 'LM Studio was not found on PATH; configure its command in services.json if you want service controls.' }
if ($comfyFound) { Write-Output "ComfyUI was found in $comfyFound and added to services.json." }
elseif ($services.comfy -and -not $services.comfy.start) { Write-Output 'ComfyUI was not found in its usual folders; Sonomill leaves it off. Add its commands to services.json to use it.' }
if (-not $Server) { Write-Output "On the Sonomill server, set laptop_ip to $BindAddress (Settings > System > Configuration file)." }
Write-Output "On the Sonomill server, open Settings > AI and Worker and choose '$(if ($WorkerProfile -eq 'desktop') { 'Always-on desktop' } else { 'Laptop' })' (or run: python -m sonomill.worker.settings set profile=$WorkerProfile)."
if ($oldTask -and -not $oldIsOurs) { Write-Output "A task named '$oldTaskName' that is not this helper's was left unchanged." }
if (-not $RegisterTask) {
    Write-Output "Start it with: `"$python`" `"$agentPath`" --config `"$configPath`""
    Write-Output "Re-run install.ps1 with -RegisterTask only if you want it to start at sign-in."
}
