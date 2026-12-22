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
# 9 Dec 2026: the main playlist's name is config.json "main_playlist" (sonopaths.MAIN_NAME); an install that already has
# library\FULL PLAYLIST V2 keeps that name. Python missing: the old folder if it is there, else the new default.
$MainName = @(& (Join-Path $PyDir 'python.exe') -c "import sys; sys.path.insert(0, sys.argv[1]); import sonopaths; print(sonopaths.MAIN_NAME)" $Nav 2>$null) | Select-Object -Last 1
if (-not $MainName) { $MainName = if (Test-Path "$Music\library\FULL PLAYLIST V2") { 'FULL PLAYLIST V2' } else { 'Main Playlist' } }
$Playlist = 'https://www.youtube.com/playlist?list=PLAYLIST_ID'
$GymPlaylist = 'https://www.youtube.com/playlist?list=PLAYLIST_ID'
$GymCap   = 6   # Gym-only songs fetched per run
$Music    = ($Music)
$Folder   = "$Music\library\$MainName"
$Archive  = "$Music\archive.txt"
$FailFile = "$Music\sync-failures.json"
$Log      = "$Music\sync.log"
$MaxTries = 3
$DiscoveryScript = ($Nav + '\discovery.py')
$TrialFolder = "$Music\library\Discovery Trial"
$IdLockDir = "$Music\library\.id-download-locks"

function Log($m) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $m" | Add-Content $Log }

# 30 Nov 2026: the owner can remove the main or Gym playlist on My music or the admin Listeners page (it drops it from users.json).
# sources.py owner-roles prints "roles: main gym" for the ones still listed; anything else (python missing, an error) keeps both,
# so a broken read never stops the sync. A removed playlist is simply not read; its list file and songs stay as they are.
$RolesOut = @(& (Join-Path $PyDir 'python.exe') (Join-Path $Nav 'sources.py') owner-roles 2>$null) | Where-Object { $_ -like 'roles:*' } | Select-Object -Last 1
$OwnerRoles = if ($RolesOut) { @(($RolesOut -replace '^roles:\s*', '') -split '\s+' | Where-Object { $_ }) } else { @('main', 'gym') }

if ((Test-Path $Log) -and (Get-Item $Log).Length -gt 1MB) { Move-Item $Log "$Music\sync.old.log" -Force }

function Test-IdLock($id) {
  $path = Join-Path $IdLockDir ($id + '.lock')
  if (Test-Path -LiteralPath $path) {
    if (((Get-Date) - (Get-Item -LiteralPath $path).LastWriteTime).TotalHours -gt 2) {
      Remove-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
    }
  }
  return (Test-Path -LiteralPath $path)
}

function Enter-IdLock($id) {
  if (Test-IdLock $id) { return $null }
  New-Item -ItemType Directory -Path $IdLockDir -Force | Out-Null
  $path = Join-Path $IdLockDir ($id + '.lock')
  try {
    $stream = [System.IO.File]::Open($path, [System.IO.FileMode]::CreateNew,
      [System.IO.FileAccess]::Write, [System.IO.FileShare]::None)
    $bytes = [System.Text.Encoding]::ASCII.GetBytes([string]$PID)
    $stream.Write($bytes, 0, $bytes.Length)
    $stream.Dispose()
    return $path
  } catch { return $null }
}

function Exit-IdLock($path) {
  if ($path -and (Test-Path -LiteralPath $path)) { Remove-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue }
}

function Invoke-DiscoveryPromote($id) {
  $out = & python $DiscoveryScript promote $id 2>&1 | Out-String
  $code = $LASTEXITCODE
  if ($code -ne 0) { Log "Discovery promotion failed for $id (exit $code)."; return $false }
  $target = Join-Path $Folder ($id + '.mp3')
  $trial = Join-Path $TrialFolder ($id + '.mp3')
  if (-not (Test-Path -LiteralPath $target) -and -not (Test-Path -LiteralPath $trial)) { return $false }
  if (-not $have.ContainsKey($id)) { Add-Content -LiteralPath $Archive -Value ("youtube " + $id) -Encoding ASCII }
  $have[$id] = $true
  if ($out.Trim()) { Log ($out.Trim() -replace '[\r\n]+', ' ') }
  return $true
}

# 1. Read the playlist (IDs + titles only, no downloading)
$ids = @()
if ($OwnerRoles -contains 'main') {
  $lines = & yt-dlp --cookies-from-browser firefox --flat-playlist --print '%(id)s|%(title)s' $Playlist 2>$null
  if (-not $lines) { Log 'Could not read playlist (network or Firefox cookies?). Skipping.'; exit 1 }
  $ids = @($lines | Where-Object { $_ -notmatch '\|\[(Private|Deleted) video\]$' } | ForEach-Object { ($_ -split '\|')[0] })
}
if ($OwnerRoles -notcontains 'main' -and $OwnerRoles -notcontains 'gym') { exit 0 }   # both removed in Sonomill: nothing to read

# 1b. Songs that are only in the Gym playlist also go into the library (a few per run, so a run stays short)
$gymLines = if ($OwnerRoles -contains 'gym') { & yt-dlp --cookies-from-browser firefox --flat-playlist --print '%(id)s|%(title)s' $GymPlaylist 2>$null } else { $null }
$gymIds = @()
if ($gymLines) { $gymIds = @($gymLines | Where-Object { $_ -notmatch '\|\[(Private|Deleted) video\]$' } | ForEach-Object { ($_ -split '\|')[0] }) }
if ($gymIds.Count -ge 50) {   # genre-tagger.py and gym-classify.py read this list
  # Guard (26 Oct): a read under 95% of the saved list is kept out unless the next run returns the same count again
  $gymFile = "$Music\gym-playlist-ids.txt"; $gymShort = "$Music\gym-short-read.txt"
  $oldCount = 0
  if (Test-Path $gymFile) { $oldCount = @(Get-Content $gymFile | Where-Object { $_.Trim() }).Count }
  $accept = $true
  if ($oldCount -gt 0 -and $gymIds.Count -lt [math]::Floor(0.95 * $oldCount)) {
    $prevShort = 0
    if (Test-Path $gymShort) { $prevShort = [int](Get-Content $gymShort -TotalCount 1) }
    if ($prevShort -eq $gymIds.Count) { Log "Gym playlist read of $($gymIds.Count) songs (saved list $oldCount) repeated, accepting."; Remove-Item $gymShort -Force }
    else { $accept = $false; $gymIds.Count | Set-Content $gymShort; Log "Gym playlist read of $($gymIds.Count) songs is under 95% of the saved $oldCount. Kept the old list; a repeat of the same count next run will be accepted." }
  } elseif (Test-Path $gymShort) { Remove-Item $gymShort -Force }
  if ($accept) {
    $gymIds | Set-Content "$Music\gym-playlist-ids.tmp" -Encoding ASCII
    Move-Item "$Music\gym-playlist-ids.tmp" $gymFile -Force
  }
}

# 2. Work out what is new
$have = @{}
if (Test-Path $Archive) {
  Get-Content $Archive | ForEach-Object { $p = $_ -split ' '; if ($p.Count -ge 2) { $have[$p[1]] = $true } }
}
$wanted = @{}
foreach ($i in @($ids) + @($gymIds)) { if ($i -match '^[A-Za-z0-9_-]{11}$') { $wanted[$i] = $true } }
$promotedCount = 0

# A playlist add is an explicit keep signal. Keep the existing Discovery path and reference it in the playlist.
if (Test-Path -LiteralPath $TrialFolder) {
  Get-ChildItem -LiteralPath $TrialFolder -Filter '*.mp3' -File | ForEach-Object {
    $id = $_.BaseName
    if ($wanted.ContainsKey($id)) {
      if (Test-IdLock $id) { Log "Discovery is still handling $id; promotion deferred to the next sync." }
      elseif (Invoke-DiscoveryPromote $id) { $promotedCount++ }
      else { Log "Discovery item $id is in a playlist but could not be promoted; download deferred." }
    }
  }
}

# 21 Nov 2026 (multi-user, C:\navidrome\docs\MULTI_USER_PLAN.md 5.3): a song another listener downloaded first lives in
# library\_store. Once it is in the owner's playlist it moves into FULL PLAYLIST V2 with its sidecars; Navidrome keeps its
# id, plays and stars across a move (checked on 0.64.2). Nothing happens while library\_store does not exist.
$Store = "$Music\library\_store"
if (Test-Path -LiteralPath $Store) {
  foreach ($id in @($wanted.Keys)) {
    $src = Join-Path $Store ($id + '.mp3')
    if ((Test-Path -LiteralPath $src) -and -not (Test-Path -LiteralPath (Join-Path $Folder ($id + '.mp3'))) -and -not (Test-IdLock $id)) {
      try {
        Get-ChildItem -LiteralPath $Store -File | Where-Object { $_.Name.StartsWith($id + '.') } |
          ForEach-Object { Move-Item -LiteralPath $_.FullName -Destination (Join-Path $Folder $_.Name) -ErrorAction Stop }
        Log "Moved $id from the shared store into $MainName (now in the owner's playlist)."
      } catch { Log "Could not move $id from the shared store: $($_.Exception.Message)" }
    }
  }
}

# Repair archive entries for playlist songs whose library file already exists. Then reconcile any pending Discovery state.
foreach ($id in $wanted.Keys) {
  if (Test-Path -LiteralPath (Join-Path $Folder ($id + '.mp3'))) {
    if (-not $have.ContainsKey($id)) { Add-Content -LiteralPath $Archive -Value ("youtube " + $id) -Encoding ASCII }
    $have[$id] = $true
  }
}
$stateFile = ($Nav + '\digest\discovery\state.json')
if (Test-Path -LiteralPath $stateFile) {
  try {
    $state = Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json
    foreach ($property in $state.tracks.PSObject.Properties) {
      $id = $property.Name
      if ($wanted.ContainsKey($id) -and $property.Value.status -in @('planned', 'trial') -and
          (Test-Path -LiteralPath (Join-Path $Folder ($id + '.mp3')))) {
        if (Test-IdLock $id) { Log "Discovery is still handling $id; state reconciliation deferred." }
        elseif (Invoke-DiscoveryPromote $id) { $promotedCount++ }
      }
    }
  } catch { Log 'Could not reconcile Discovery state during playlist sync.' }
}
$fails = @{}
if ((Test-Path $FailFile) -and (Get-Item $FailFile).Length -gt 2) {
  (Get-Content $FailFile -Raw | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $fails[$_.Name] = [int]$_.Value }
}
$todo = @($ids | Where-Object { -not $have.ContainsKey($_) -and ($fails[$_] -lt $MaxTries) })
$idSet = @{}; foreach ($i in $ids) { $idSet[$i] = $true }
$todoGym = @($gymIds | Where-Object { -not $idSet.ContainsKey($_) -and -not $have.ContainsKey($_) -and ($fails[$_] -lt $MaxTries) } | Select-Object -Unique -First $GymCap)
$todo = @($todo) + @($todoGym)

# 13 Dec 2026 (roadmap item 21): song counts of both reads for the listener page's main and Gym cards (they showed 0).
# sources.owner_counts() reads this file; a role not read this run keeps its last numbers.
# 22 Dec 2026: also written when a read finds nothing new. It ran only after a download, so the cards said "Last read 16 h ago".
function Save-Counts {
  $CountFile = "$Music\owner-playlist-counts.json"
  $counts = [ordered]@{}
  if (Test-Path $CountFile) {
    try { $old = Get-Content $CountFile -Raw | ConvertFrom-Json; foreach ($p in $old.PSObject.Properties) { $counts[$p.Name] = $p.Value } } catch { }
  }
  $haveNow = @{}
  if (Test-Path $Archive) { Get-Content $Archive | ForEach-Object { $p = $_ -split ' '; if ($p.Count -ge 2) { $haveNow[$p[1].Trim()] = $true } } }
  if (Test-Path -LiteralPath $Folder) { Get-ChildItem -LiteralPath $Folder -Filter '*.mp3' -File | ForEach-Object { $haveNow[$_.BaseName] = $true } }
  $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
  $reads = [ordered]@{ main = $ids; gym = $gymIds }
  foreach ($role in @($reads.Keys)) {
    $u = @($reads[$role] | Where-Object { $_ -match '^[A-Za-z0-9_-]{11}$' } | Select-Object -Unique)
    if ($u.Count -gt 0) { $counts[$role] = [ordered]@{ read = $now; count = $u.Count; downloaded = @($u | Where-Object { $haveNow.ContainsKey($_) }).Count } }
  }
  $counts | ConvertTo-Json -Depth 3 | Set-Content "$CountFile.tmp" -Encoding UTF8
  Move-Item "$CountFile.tmp" $CountFile -Force
}

if ($todo.Count -eq 0) {
  Save-Counts
  if ($promotedCount -gt 0 -and (Test-Path "$Music\playlist.ps1")) {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$Music\playlist.ps1" | Out-Null
    Log "No new downloads; refreshed playlist after $promotedCount Discovery promotion(s)."
  }
  exit 0
}
Log "Found $($todo.Count) new song(s) ($($todoGym.Count) Gym-only)."

# 3. Download them one by one
$ok = 0
foreach ($id in $todo) {
  $lockPath = Enter-IdLock $id
  if (-not $lockPath) { Log "Deferred $id because another task is handling this video."; continue }
  try {
  $trialPath = Join-Path $TrialFolder ($id + '.mp3')
  $targetPath = Join-Path $Folder ($id + '.mp3')
  if (Test-Path -LiteralPath $trialPath) {
    if (Invoke-DiscoveryPromote $id) { $promotedCount++; Log "Reused the existing Discovery path for playlist song $id." }
    else { Log "Could not promote Discovery file for $id; download deferred." }
    continue
  }
  if (Test-Path -LiteralPath $targetPath) {
    if (-not $have.ContainsKey($id)) { Add-Content -LiteralPath $Archive -Value ("youtube " + $id) -Encoding ASCII }
    $have[$id] = $true
    $null = Invoke-DiscoveryPromote $id
    continue
  }
  $out = & yt-dlp --cookies-from-browser firefox -x --audio-format mp3 --audio-quality 0 `
    --embed-metadata --embed-thumbnail --convert-thumbnails jpg --ppa "ThumbnailsConvertor+FFmpeg_o:-c:v mjpeg -vf crop=ih:ih" --sleep-requests 1.5 `
    --download-archive $Archive `
    --parse-metadata 'title:%(album)s' --parse-metadata 'uploader:%(artist)s' `
    -o "$Folder\%(id)s.%(ext)s" "https://www.youtube.com/watch?v=$id" 2>&1 | Out-String
  if (Test-Path "$Folder\$id.mp3") {
    $ok++; $fails.Remove($id)
    $null = Invoke-DiscoveryPromote $id
    $wait = Get-Random -Minimum 5 -Maximum 15
  } else {
    $err = [regex]::Match($out, 'ERROR:[^\r\n]*').Value
    if ($out -match 'Video unavailable|Private video|has been removed|terminated|not available in your country|blocked it|copyright') {
      $fails[$id] = $MaxTries; $kind = 'dead'; $wait = 2
    } else {
      $fails[$id] = 1 + [int]$fails[$id]; $kind = "try $($fails[$id])"; $wait = 10
    }
    Log "Failed ($kind): $id  $err"
  }
  $fails | ConvertTo-Json | Set-Content $FailFile
  Start-Sleep -Seconds $wait
  } finally {
    Exit-IdLock $lockPath
  }
}
Log "Downloaded $ok of $($todo.Count)."

# 3b. The counts again, with the songs that just arrived
Save-Counts

# 4. Refresh the ordered playlist file if anything new arrived
if (($ok -gt 0 -or $promotedCount -gt 0) -and (Test-Path "$Music\playlist.ps1")) {
  & powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$Music\playlist.ps1" | Out-Null
  Log "playlist.ps1 ran ($ok download(s), $promotedCount Discovery promotion(s))."
}
