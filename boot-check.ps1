# boot-check.ps1 (26 Oct 2026). Runs 2 minutes after logon (task "Boot Check"), so a restart or power cut heals itself.
# Waits for the services the project needs, starts what is down, resumes the inset pass if it has work left, and writes digest\boot-check.json.
# It never touches music files, tags, covers, settings or other scheduled tasks. Safe to run by hand any time.
# release prep 30 Nov 2026: folders and Python come from where this script lives and from PATH (no personal paths).
$Nav = $PSScriptRoot
$PyCmd = Get-Command python -ErrorAction SilentlyContinue
$PyDir = if ($PyCmd) { Split-Path -Parent $PyCmd.Source } else { Write-Warning 'python.exe was not found on PATH'; '' }
$ErrorActionPreference = 'Continue'
$Nav = ($Nav); $log = "$Nav\digest\boot-check.log"; $json = "$Nav\digest\boot-check.json"
$py = Join-Path $PyDir 'python.exe'
$free = Join-Path $env:LOCALAPPDATA 'Programs\freellmapi-desktop\FreeLLMAPI.exe'
# the tailnet address and the music folder come from sonopaths.py (config.json / SONO_* env vars)
$spOut = @(& $py -c "import sys; sys.path.insert(0, sys.argv[1]); import sonopaths as s; print(s.TAILSCALE_IP); print(s.MUSIC)" $Nav 2>$null)
$TsIp = if ($spOut.Count -ge 2) { $spOut[0] } else { '127.0.0.1' }; $Music = if ($spOut.Count -ge 2) { $spOut[1] } else { '' }
$actions = New-Object System.Collections.ArrayList
function L($m) { Add-Content -Path $log -Value ("{0} {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m) }
function Up($port) {
  $c = New-Object Net.Sockets.TcpClient
  try { $r = $c.BeginConnect('127.0.0.1', $port, $null, $null); $ok = $r.AsyncWaitHandle.WaitOne(800) -and $c.Connected } catch { $ok = $false }
  $c.Close(); return [bool]$ok
}
function WaitPort($port, $sec) { $t = Get-Date; while (((Get-Date) - $t).TotalSeconds -lt $sec) { if (Up $port) { return $true }; Start-Sleep 5 }; return (Up $port) }

$boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
L "boot check start (boot at $boot)"

# 1. Navidrome (Docker Desktop starts at logon, containers have restart policies)
$navUp = WaitPort 4533 300
if (-not $navUp) { docker start navidrome 2>&1 | Out-Null; [void]$actions.Add('docker start navidrome'); $navUp = WaitPort 4533 90 }
# 1b. Boot race (20 Nov 2026): docker-compose.yml (Navidrome) and C:\immich-app\docker-compose.yml (Immich) bind 127.0.0.1 AND the
#     Tailscale address. If Docker starts a container before Tailscale has its address, the Tailscale bind fails ("cannot assign
#     requested address"), Docker drops the localhost forward too, and the container stays "Up" with no port. 'docker start' does
#     nothing to a running container, so: check over HTTP, wait for the Tailscale address (up to 3 min), then recreate it once.
#     After a recreate the old forward can still hold the port for a moment (seen twice on 20 Nov), so one extra start follows.
function HttpOk($url) { try { (Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 5).StatusCode -eq 200 } catch { $false } }
function Heal($name, $url, $port, $dir, $service) {
  if (WaitPort $port 180) {                       # port open: give the app up to 2 min to answer (Immich starts slowly)
    $t0 = Get-Date; while (((Get-Date) - $t0).TotalSeconds -lt 120) { if (HttpOk $url) { return $true }; Start-Sleep 5 }
  }
  $tsIp = $TsIp; $t = Get-Date
  while (((Get-Date) - $t).TotalSeconds -lt 180 -and -not (Get-NetIPAddress -IPAddress $tsIp -ErrorAction SilentlyContinue)) { Start-Sleep 5 }
  if (-not (Get-NetIPAddress -IPAddress $tsIp -ErrorAction SilentlyContinue)) { [void]$actions.Add("Tailscale address missing after 3 min: $name not recreated"); return $false }
  Push-Location $dir; docker compose up -d --force-recreate $service 2>&1 | Out-Null; Pop-Location
  [void]$actions.Add("recreated $name (Tailscale address present)")
  if (-not (WaitPort $port 120)) { Start-Sleep 10; docker start $name 2>&1 | Out-Null; [void]$actions.Add("docker start $name after recreate"); [void](WaitPort $port 60) }
  return (HttpOk $url)
}
$navUp = Heal 'navidrome' 'http://127.0.0.1:4533/ping' 4533 $Nav 'navidrome'
$immich = Heal 'immich_server' 'http://127.0.0.1:2283/api/server/ping' 2283 'C:\immich-app' 'immich-server'
# 2. FreeLLMAPI (the free model proxy; it has no login item of its own)
$llm = Up 31415
if (-not $llm -and (Test-Path $free)) { Start-Process -FilePath $free -WindowStyle Minimized; [void]$actions.Add('started FreeLLMAPI'); $llm = WaitPort 31415 150 }
# 3. Dashboard
$dash = Up 4540
if (-not $dash) { Start-ScheduledTask -TaskName 'Navidrome Dashboard' -ErrorAction SilentlyContinue; [void]$actions.Add('started Navidrome Dashboard task'); $dash = WaitPort 4540 60 }
# 3b. YouTube Listen Receiver (21 Nov 2026): binds the Tailscale address only, so it is checked over HTTP there. It was down
#     20 Nov 12:11 to 21 Nov 00:38 after a boot race; listen_receiver.py now waits for the address itself, this is the backstop.
$rcvUrl = "http://$($TsIp):8766/health"
$rcv = HttpOk $rcvUrl
if (-not $rcv) {
  Start-ScheduledTask -TaskName 'YouTube Listen Receiver' -ErrorAction SilentlyContinue; [void]$actions.Add('started YouTube Listen Receiver task')
  $t = Get-Date; while (((Get-Date) - $t).TotalSeconds -lt 240 -and -not $rcv) { Start-Sleep 10; $rcv = HttpOk $rcvUrl }
}
# 3c. Google Drive for Desktop (24 Nov 2026, top-20 item 8, owner OK): the 4 AM cloud backup only leaves this PC while Drive runs,
#     and after the 24 Nov 13:57 crash it did not come back by itself. Give its own login item 2 min, then start the newest
#     installed GoogleDriveFS.exe (not launch.bat: that one waits on `pause` when it fails).
$drive = [bool](Get-Process GoogleDriveFS -ErrorAction SilentlyContinue)
if (-not $drive) {
  $t = Get-Date; while (((Get-Date) - $t).TotalSeconds -lt 120 -and -not $drive) { Start-Sleep 10; $drive = [bool](Get-Process GoogleDriveFS -ErrorAction SilentlyContinue) }
}
if (-not $drive) {
  $dexe = Get-ChildItem 'C:\Program Files\Google\Drive File Stream\*\GoogleDriveFS.exe' -ErrorAction SilentlyContinue | Sort-Object { $_.Directory.CreationTime } -Descending | Select-Object -First 1
  if ($dexe) { Start-Process -FilePath $dexe.FullName; [void]$actions.Add('started Google Drive'); Start-Sleep 15; $drive = [bool](Get-Process GoogleDriveFS -ErrorAction SilentlyContinue) }
  else { [void]$actions.Add('Google Drive not running and GoogleDriveFS.exe not found') }
}
# 4. LM Studio (starts at logon as a service) and Tailscale (a Windows service): checked, started only if possible
$lms = Up 1234
$ts = (Get-Service Tailscale -ErrorAction SilentlyContinue).Status
if ($ts -and $ts -ne 'Running') { Start-Service Tailscale -ErrorAction SilentlyContinue; [void]$actions.Add('start Tailscale service'); $ts = (Get-Service Tailscale).Status }
# 4b. Public Navidrome link (21 Nov 2026, handoff item 5): Tailscale Funnel must still publish only / -> 127.0.0.1:4533, and
#     Navidrome must answer on 127.0.0.1:4533 (step 1 checks that address). Read-only: turning Funnel on is the owner's call.
$funnel = 'unknown'
try {
  $fj = (& $py "$Nav\funnelstat.py" --json 2>$null | Select-Object -Last 1) | ConvertFrom-Json
  $funnel = if (-not $fj.funnel_on) { 'off' } elseif (-not $fj.only_navidrome) { 'MORE-THAN-NAVIDROME' } elseif (-not $fj.nd_local) { 'on-but-4533-down' } else { 'ok' }
} catch { }

# 5. Inset pass: resume only if work is left, the proxy is up and it is not already running
$remaining = $null; $resumed = $false
try { $remaining = [int](& $py "$Nav\inset-remaining.py" 2>$null) } catch { }
$running = [bool](Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'covers-inset-vlm\.py' })
if ($remaining -gt 0 -and $llm -and -not $running) {
  Start-Process -FilePath powershell.exe -WindowStyle Hidden -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command',
    "Set-Location $Nav; & '$py' covers-inset-vlm.py *>> $Nav\inset-vlm-run.log"
  [void]$actions.Add("resumed the inset pass ($remaining left)"); $resumed = $true
}

# 6. Stale lock files (a cut can leave them; the apply scripts ignore locks older than 20 minutes)
$locks = @(Get-ChildItem (@($Nav, $Music) | Where-Object { $_ }) -Filter *.lock -File -ErrorAction SilentlyContinue | ForEach-Object { "$($_.FullName) ($([int]((Get-Date) - $_.LastWriteTime).TotalMinutes) min old)" })

# 7. Stability (20 Nov 2026, report section 7 issue 23): was this boot after an unclean stop, and how many unclean stops, blue
#    screens and SATA resets in the last 7 days. Read-only (event log). The dashboard's Server health card raises a warning from it.
$since = (Get-Date).AddDays(-7)
$stab = [ordered]@{
  after_unclean_stop = [bool](Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-Kernel-Power'; Id=41; StartTime=$boot.AddMinutes(-2)} -MaxEvents 1 -ErrorAction SilentlyContinue)
  unclean_7d   = @(Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-Kernel-Power'; Id=41; StartTime=$since} -ErrorAction SilentlyContinue).Count
  bluescreen_7d = @(Get-WinEvent -FilterHashtable @{LogName='System'; Id=1001; StartTime=$since} -ErrorAction SilentlyContinue | Where-Object { $_.ProviderName -match 'WER-SystemErrorReporting|BugCheck' }).Count
  sata_reset_7d = @(Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='storahci'; Id=129; StartTime=$since} -ErrorAction SilentlyContinue).Count
}

$res = [ordered]@{
  checked = (Get-Date).ToString('s'); boot = $boot.ToString('s'); stability = $stab
  navidrome_4533 = $navUp; immich_2283 = $immich; freellmapi_31415 = $llm; dashboard_4540 = $dash; listen_receiver_8766 = $rcv; google_drive = $drive; lmstudio_1234 = $lms; tailscale = [string]$ts; public_link = $funnel
  inset_remaining = $remaining; inset_running = ($running -or $resumed); actions = @($actions); lock_files = $locks
  ok = [bool]($navUp -and $llm -and $dash)
}
$res | ConvertTo-Json -Depth 3 | Set-Content -Path "$json.tmp" -Encoding UTF8
Move-Item -Path "$json.tmp" -Destination $json -Force
L ("done: ok={0} nav={1} immich={9} llm={2} dash={3} rcv=$rcv lms={4} ts={5} funnel=$funnel inset_left={6} actions=[{7}] locks={8}" -f $res.ok, $navUp, $llm, $dash, $lms, $ts, $remaining, ($actions -join '; '), $locks.Count, $immich)
