# release prep 30 Nov 2026: folders and Python come from where this script lives and from PATH (no personal paths).
$Nav = $PSScriptRoot
$PyCmd = Get-Command python -ErrorAction SilentlyContinue
$PyDir = if ($PyCmd) { Split-Path -Parent $PyCmd.Source } else { Write-Warning 'python.exe was not found on PATH'; '' }
$py = Join-Path $PyDir 'python.exe'
$dir = ($Nav)
Set-Location -LiteralPath $Nav
$log = ($Nav + '\digest\discovery\run.log')
$flag = ($Nav + '\digest\discovery\judge-apply.flag')
New-Item -ItemType Directory -Force ($Nav + '\digest\discovery') | Out-Null
if ((Test-Path $log) -and (Get-Item $log).Length -gt 300KB) { Remove-Item $log -Force }
$env:PYTHONIOENCODING = 'utf-8'
# 24 Nov 2026 (DSC-03 c): Python writes UTF-8 but `& $py ... | Out-String` decoded it with the console code page, so non-Latin
# titles were garbled in run.log ([Console]::OutputEncoding cannot be set without a console, as in the scheduled task).
# Invoke-Py reads stdout+stderr as UTF-8 and sets $LASTEXITCODE like `&` does.
# 27 Nov 2026 (MU-05 item 11 B, owner OK): -TimeoutSec ends the step (and its yt-dlp children) after that many seconds, exit 124.
function Invoke-Py([string[]]$argList, [int]$TimeoutSec = 0) {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $py
    $psi.Arguments = (($argList | ForEach-Object { '"' + ($_ -replace '"', '\"') + '"' }) -join ' ')
    $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
    $psi.WorkingDirectory = $dir   # 24 Dec 2026: the steps run as modules (python -m sonomill...), looked up from the app folder
    $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = New-Object System.Text.UTF8Encoding($false)
    $psi.StandardErrorEncoding = New-Object System.Text.UTF8Encoding($false)
    $p = [System.Diagnostics.Process]::Start($psi)
    $errTask = $p.StandardError.ReadToEndAsync()
    $outTask = $p.StandardOutput.ReadToEndAsync()
    $timedOut = $false
    if ($TimeoutSec -gt 0) {
        if (-not $p.WaitForExit($TimeoutSec * 1000)) {
            $timedOut = $true
            & taskkill.exe /PID $p.Id /T /F 2>&1 | Out-Null
            $p.WaitForExit()
        }
    } else { $p.WaitForExit() }
    $global:LASTEXITCODE = if ($timedOut) { 124 } else { $p.ExitCode }
    $note = if ($timedOut) { "[time box: stopped after $TimeoutSec s; the rest of this week's picks wait for next week]" } else { '' }
    return ($outTask.Result + $errTask.Result + $note)
}
# 23 Nov 2026: the sound check may unload LM Studio's idle 17 GB model (lmroom.py); keep it unloaded across listeners, restore once at the end.
$env:DISCOVERY_KEEP_ROOM = '1'
# 30 Dec 2026: a sound check waits for a busy computer (engine.LISTEN_WAIT_S), but not once this run is 35 minutes old: the task ends at 1 h.
$env:DISCOVERY_WAIT_UNTIL = [string]([DateTimeOffset]::UtcNow.ToUnixTimeSeconds() + 2100)
function Step($name, $argList, [int]$TimeoutSec = 0) {
    $o = Invoke-Py (@('-m', 'sonomill.discovery.engine') + $argList) $TimeoutSec
    [System.IO.File]::AppendAllText($log, ('[{0}] {1} exit {2}: {3}{4}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $name, $LASTEXITCODE, $o.Trim(), [Environment]::NewLine), (New-Object System.Text.UTF8Encoding($false)))
}
if (Test-Path ($Nav + '\digest\discovery\STOP')) { Step 'stopped' @('status'); exit 0 }
# judge first so rolled-off songs leave before new ones arrive
if (Test-Path $flag) { Step 'judge --apply' @('judge', '--apply') } else { Step 'judge (dry run)' @('judge') }
$ytOut = Invoke-Py @('-m', 'sonomill.listening.ytlistens')
$ytCode = $LASTEXITCODE
[System.IO.File]::AppendAllText($log, ('[{0}] YouTube listens refresh exit {1}: {2}{3}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $ytCode, $ytOut.Trim(), [Environment]::NewLine), (New-Object System.Text.UTF8Encoding($false)))
# 23 Nov 2026 (Discovery v2, eng review R3): plain `plan` only previews now, so the weekly run asks for --apply.
Step 'plan --apply' @('plan', '--apply')
Step 'fetch --apply' @('fetch', '--apply')
Step 'status' @('status')

# --- Other listeners (21 Nov 2026, multi-user slice 6, docs\MULTI_USER_PLAN.md 5.6): the same steps once per enabled user with
# Discovery on, after the owner's, with SONO_UID set (state, plan, trial folder and budget are that user's; users.py). The list is
# empty while users.json has "multiuser": false, so this loop does nothing until then. The judge-apply flag and STOP stay global.
$others = @(& $py -m sonomill.core.users others discovery 2>$null | Where-Object { $_ -match '^[a-z][a-z0-9]{0,15}$' })
# 27 Nov 2026 (MU-05 item 11 C, owner OK): start from a different listener each week, so nobody is always the one cut by the
# task's 1 h limit. Each listener's fetch is also boxed at 6 min (item 11 B); picks not fetched stay planned for next week.
$ListenerFetchSec = 360
if ($others.Count -gt 1) {
  $wk = [System.Globalization.CultureInfo]::InvariantCulture.Calendar.GetWeekOfYear((Get-Date), [System.Globalization.CalendarWeekRule]::FirstFourDayWeek, [DayOfWeek]::Monday)
  $k = $wk % $others.Count
  $others = @($others[$k..($others.Count - 1)]) + @(if ($k -gt 0) { $others[0..($k - 1)] })
}
foreach ($uid in $others) {
  $env:SONO_UID = $uid
  try {
    $log = "$Nav\digest\users\$uid\discovery\run.log"
    New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
    if (Test-Path $flag) { Step 'judge --apply' @('judge', '--apply') } else { Step 'judge (dry run)' @('judge') }
    $ytOut = Invoke-Py @('-m', 'sonomill.listening.ytlistens')
    [System.IO.File]::AppendAllText($log, ('[{0}] YouTube listens refresh exit {1}: {2}{3}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $LASTEXITCODE, $ytOut.Trim(), [Environment]::NewLine), (New-Object System.Text.UTF8Encoding($false)))
    Step 'plan --apply' @('plan', '--apply')
    Step 'fetch --apply' @('fetch', '--apply') $ListenerFetchSec
    Step 'status' @('status')
  } finally { Remove-Item Env:SONO_UID -ErrorAction SilentlyContinue }
}

# Put back any LM Studio model the sound checks unloaded (same identifier, context, TTL; digest\lm-room.log).
$log = ($Nav + '\digest\discovery\run.log')
$lmOut = & $py -m sonomill.models.lmroom restore 2>&1 | Out-String
[System.IO.File]::AppendAllText($log, ('[{0}] LM Studio restore exit {1}: {2}{3}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $LASTEXITCODE, $lmOut.Trim(), [Environment]::NewLine), (New-Object System.Text.UTF8Encoding($false)))
