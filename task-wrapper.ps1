
# release prep 30 Nov 2026: no personal paths. The project folder is SONO_NAV, else this folder when sonopaths.py is here,
# else the path in sonomill-home.txt next to this script; the music folder comes from sonopaths.py (config.json / SONO_MUSIC).
$Nav = $env:SONO_NAV
if (-not $Nav -and (Test-Path (Join-Path $PSScriptRoot 'sonopaths.py'))) { $Nav = $PSScriptRoot }
if (-not $Nav -and (Test-Path (Join-Path $PSScriptRoot 'sonomill-home.txt'))) { $Nav = (Get-Content (Join-Path $PSScriptRoot 'sonomill-home.txt') -TotalCount 1).Trim() }
if (-not $Nav) { $Nav = $PSScriptRoot }
$PyCmd = Get-Command python -ErrorAction SilentlyContinue
$PyDir = if ($PyCmd) { Split-Path -Parent $PyCmd.Source } else { Write-Warning 'python.exe was not found on PATH'; '' }
$Music = @(& (Join-Path $PyDir 'python.exe') -c "import sys; sys.path.insert(0, sys.argv[1]); import sonopaths; print(sonopaths.MUSIC)" $Nav 2>$null) | Select-Object -Last 1
if (-not $Music) { $Music = $PSScriptRoot }
$log = "$Music\task-out.txt"
# Keep the log small: past 1 MB, move it to task-out.old.txt (replacing the previous one), same idea as sync.ps1.
if ((Test-Path $log) -and (Get-Item $log).Length -gt 1MB) { Move-Item $log ($Music + '\task-out.old.txt') -Force }
"=== $(Get-Date -Format s) start | user=$env:USERNAME | cwd=$PWD" | Out-File $log -Append -Encoding utf8
foreach ($c in "yt-dlp","ffmpeg","ffprobe") {
  $g = Get-Command $c -ErrorAction SilentlyContinue
  "$c -> " + $(if ($g) { $g.Source } else { "NOT FOUND" }) | Out-File $log -Append -Encoding utf8
}

# Exit code of the last native command; a missing code (step never launched) counts as failure (1).
function Get-StepExit { if ($null -ne $global:LASTEXITCODE) { [int]$global:LASTEXITCODE } else { 1 } }

# Runs one step with a hard time limit and returns its exit code. A stalled web request once held the lyrics step
# for over an hour and blocked every later run. On timeout the whole process tree is stopped, the step's lock files
# are cleared (so the next run is not skipped as "already in progress"), a line is logged, and the step counts as
# failed with exit code 124. The step's output is appended to $log, as before.
function Invoke-Step {
  param([string]$Name, [string]$Exe, [string[]]$ArgList, [int]$TimeoutSec, [string[]]$Locks = @())
  $tmpOut = Join-Path $env:TEMP "step-$Name-out.txt"
  $tmpErr = Join-Path $env:TEMP "step-$Name-err.txt"
  $quoted = @($ArgList | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } })
  $p = Start-Process -FilePath $Exe -ArgumentList $quoted -PassThru -WindowStyle Hidden -RedirectStandardOutput $tmpOut -RedirectStandardError $tmpErr
  $null = $p.Handle
  if ($p.WaitForExit($TimeoutSec * 1000)) {
    $code = [int]$p.ExitCode
  } else {
    & taskkill.exe /PID $p.Id /T /F *> $null
    foreach ($l in $Locks) { Remove-Item $l -Force -ErrorAction SilentlyContinue }
    "=== $(Get-Date -Format s) $Name ran over $TimeoutSec s and was stopped (stalled); lock cleared" | Out-File $log -Append -Encoding utf8
    $code = 124
  }
  foreach ($f in $tmpOut, $tmpErr) {
    if (Test-Path $f) { Get-Content $f -ErrorAction SilentlyContinue | Out-File $log -Append -Encoding utf8; Remove-Item $f -Force -ErrorAction SilentlyContinue }
  }
  return $code
}

$py = Join-Path $PyDir 'python.exe'

# Step 1: sync (limit 600 s: the slowest of 500 earlier runs took 96 s; the rest is room for a big download backlog)
$syncExit = Invoke-Step -Name 'sync.ps1' -Exe 'powershell.exe' -TimeoutSec 600 -ArgList @('-NoProfile','-ExecutionPolicy','Bypass','-File',($Music + '\sync.ps1'))
"=== $(Get-Date -Format s) sync.ps1 exit code: $syncExit" | Out-File $log -Append -Encoding utf8

# Step 1b (21 Nov 2026, multi-user slice 5, C:\navidrome\docs\MULTI_USER_PLAN.md 5.6): other listeners' YouTube sources, one user
# per run (round robin), into the same shared store. Runs only while C:\navidrome\users.json says "multiuser": true, so the
# owner's runs and this log are unchanged until then. Limit 180 s; sources.py keeps its own budget under that.
$multiUser = $false
try { $multiUser = [bool]((Get-Content ($Nav + '\users.json') -Raw -Encoding UTF8 | ConvertFrom-Json).multiuser) } catch { $multiUser = $false }
if ($multiUser) {
  $sourcesExit = Invoke-Step -Name 'sources.py' -Exe $py -TimeoutSec 180 -ArgList @(($Nav + '\sources.py'),'sync')
  "=== $(Get-Date -Format s) sources.py sync exit code: $sourcesExit" | Out-File $log -Append -Encoding utf8
}

# Step 1c (15 Dec 2026, roadmap 42a): taste sources a listener connected themselves (taste_sources.py). Reads only what is due
# (a listener's "Update now" or a week old) and does nothing when no one connected one. Its exit code is logged, not summed.
$tasteExit = Invoke-Step -Name 'taste_sources.py' -Exe $py -TimeoutSec 180 -ArgList @(($Nav + '\taste_sources.py'),'update','--due')
"=== $(Get-Date -Format s) taste_sources.py exit code: $tasteExit" | Out-File $log -Append -Encoding utf8

# Step 2: lyrics (limit 180 s: the slowest of 161 earlier runs took 75 s)
$lyricsExit = Invoke-Step -Name 'lyrics-sync.py' -Exe $py -TimeoutSec 180 -Locks @(($Nav + '\lyrics-sync.lock')) -ArgList @(($Nav + '\lyrics-sync.py'),'--limit','25')
"=== $(Get-Date -Format s) lyrics-sync.py exit code: $lyricsExit" | Out-File $log -Append -Encoding utf8

# Step 2b: daily mixes (prints nothing when nothing changed)
$global:LASTEXITCODE = $null
& $py "$Music\daily-mixes.py" *>> "$Music\daily-mixes.log"
$mixExit = Get-StepExit
"=== $(Get-Date -Format s) daily-mixes.py exit code: $mixExit" | Out-File $log -Append -Encoding utf8
# Step 2c (21 Nov 2026, multi-user slice 6): the same for each other listener with mixes on (SONO_UID set; their pool and lists
# are theirs, see daily-mixes.py user_scope). Only while "multiuser" is true (step 1b); their exit codes are logged, not summed.
if ($multiUser) {
  foreach ($uid in @(& $py ($Nav + '\users.py') others mixes 2>$null | Where-Object { $_ -match '^[a-z][a-z0-9]{0,15}$' })) {
    $env:SONO_UID = $uid
    try {
      $global:LASTEXITCODE = $null
      & $py "$Music\daily-mixes.py" *>> "$Music\daily-mixes-$uid.log"
      "=== $(Get-Date -Format s) daily-mixes.py [$uid] exit code: $(Get-StepExit)" | Out-File $log -Append -Encoding utf8
    } finally { Remove-Item Env:SONO_UID -ErrorAction SilentlyContinue }
  }
  # 21 Nov 2026: mirror each listener's lists and songs (hard links) into their own library D:\Music\listeners\<uid>\, the only
  # library they can see (C:\navidrome\listener_library.py). library\_playlists\ itself is hidden from Navidrome by .ndignore.
  $libExit = Invoke-Step -Name 'listener_library.py' -Exe $py -TimeoutSec 120 -ArgList @(($Nav + '\listener_library.py'),'sync','--apply')
  "=== $(Get-Date -Format s) listener_library.py sync exit code: $libExit" | Out-File $log -Append -Encoding utf8
  # Slice 7: playlist files under library\_playlists\<uid>\ are imported by Navidrome as the admin's; give each to its user.
  $claimExit = Invoke-Step -Name 'nd_admin.py' -Exe $py -TimeoutSec 60 -ArgList @(($Nav + '\nd_admin.py'),'claim','--apply','--if-login')
  "=== $(Get-Date -Format s) nd_admin.py claim exit code: $claimExit" | Out-File $log -Append -Encoding utf8
}

# Step 3: genres (limit 480 s: the slowest of 112 earlier runs took 352 s)
"=== $(Get-Date -Format s) genre-tagger start" | Out-File $log -Append -Encoding utf8
$genreExit = Invoke-Step -Name 'genre-tagger.py' -Exe $py -TimeoutSec 480 -Locks @(($Nav + '\genre-tagger.lock')) -ArgList @(($Nav + '\genre-tagger.py'),'--seed-file',($Nav + '\Gym Seed.m3u'),'--threshold','0.72','--apply','--upgrade','--limit','12','--model','qwen3.6-35b-a3b')
"=== $(Get-Date -Format s) genre-tagger.py exit code: $genreExit" | Out-File $log -Append -Encoding utf8

# Step 4: real artist tags for new songs (artist-new.py, added 19 Oct). Idle runs take well under a second; it rebuilds the evidence and writes tags only for songs
# the writer has not processed yet, in the tiers listed in C:\navidrome\artist-write-tiers.txt. Limit 420 s (a rebuild takes about 25 s).
$artistExit = Invoke-Step -Name 'artist-new.py' -Exe $py -TimeoutSec 420 -Locks @(($Nav + '\artist-tagger.lock')) -ArgList @(($Nav + '\artist-new.py'))
"=== $(Get-Date -Format s) artist-new.py exit code: $artistExit" | Out-File $log -Append -Encoding utf8

# One summary line; exit with the first failing step's code so Task Scheduler shows it.
$steps  = [ordered]@{ sync = $syncExit; lyrics = $lyricsExit; mixes = $mixExit; genre = $genreExit; artists = $artistExit }
$failed = @($steps.GetEnumerator() | Where-Object { $_.Value -ne 0 })
$codes  = ($steps.GetEnumerator() | ForEach-Object { "$($_.Key)=$($_.Value)" }) -join ' '
$status = if ($failed.Count -eq 0) { 'OK' } else { 'FAILED: ' + (($failed | ForEach-Object { $_.Key }) -join ', ') }
"=== $(Get-Date -Format s) summary | $codes | $status" | Out-File $log -Append -Encoding utf8
if ($failed.Count -gt 0) { exit $failed[0].Value }
exit 0
