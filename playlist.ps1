param([switch]$Force)   # -Force: write even when the new list is much shorter than the current one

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

# 30 Nov 2026: the owner can remove the main or Gym playlist on My music or the admin Listeners page (it drops it from users.json).
# sources.py owner-roles prints "roles: main gym" for the ones still listed; anything else (python missing, an error) keeps both,
# so a broken read never stops the sync.
$RolesOut = @(& (Join-Path $PyDir 'python.exe') (Join-Path $Nav 'sources.py') owner-roles 2>$null) | Where-Object { $_ -like 'roles:*' } | Select-Object -Last 1
$OwnerRoles = if ($RolesOut) { @(($RolesOut -replace '^roles:\s*', '') -split '\s+' | Where-Object { $_ }) } else { @('main', 'gym') }
if ($OwnerRoles -notcontains 'main') { Write-Host "The main playlist was removed in Sonomill; $MainName.m3u8 left as it is."; exit 0 }
$url = "https://youtube.com/playlist?list=PLAYLIST_ID"
$name = $MainName
$lib = "$Music\library"

# playlist order straight from YouTube
$ids = @(yt-dlp --flat-playlist --print id $url | Where-Object { $_ -match '^[A-Za-z0-9_-]{11}$' })
$ytExit = $LASTEXITCODE

# 21 Nov 2026 guard: a failed or empty yt-dlp read used to write an empty playlist (header only) over the real one.
# Callers (sync.ps1, prune-removed.py) ignore the exit code, so a refusal leaves the old file in place untouched.
if ($ids.Count -eq 0) {
    Write-Host "STOP: yt-dlp returned no video ids (exit $ytExit). $name.m3u8 left unchanged."
    exit 2
}
if ($ytExit -ne 0) { Write-Host "Warning: yt-dlp exited $ytExit but returned $($ids.Count) ids; continuing." }

# filenames are now just the video id
$have = @{}
Get-ChildItem "$lib\$name" -Filter *.mp3 | ForEach-Object { $have[$_.BaseName] = "$name/$($_.Name)" }
# If a song is in the owner's playlist but still lives in Discovery Trial, reference that same file.
# This preserves its Navidrome media id, stars and play history; no second copy is created.
Get-ChildItem "$lib\Discovery Trial" -Filter *.mp3 -ErrorAction SilentlyContinue | ForEach-Object {
    if (-not $have.ContainsKey($_.BaseName)) { $have[$_.BaseName] = "Discovery Trial/$($_.Name)" }
}

# write the playlist in YouTube's order, skipping songs not downloaded
$lines = @("#EXTM3U")
foreach ($id in $ids) {
    if ($have.ContainsKey($id)) { $lines += $have[$id] }
}
$newCount = $lines.Count - 1
$target = "$lib\$name.m3u8"
if ((Test-Path $target) -and -not $Force) {
    $oldCount = @(Get-Content $target -Encoding UTF8 | Where-Object { $_ -and -not $_.StartsWith('#') }).Count
    # prune-removed.py already caps removals at about 2% of the library, so a drop of 20% and more than 25 tracks is a bad read.
    if ($oldCount -gt 0 -and $newCount -lt [math]::Floor($oldCount * 0.8) -and ($oldCount - $newCount) -gt 25) {
        Write-Host "STOP: new list has $newCount tracks, the current one $oldCount. $name.m3u8 left unchanged; rerun with -Force if this is right."
        exit 3
    }
}
[System.IO.File]::WriteAllLines($target, $lines, (New-Object System.Text.UTF8Encoding $false))
Write-Host "Wrote $newCount tracks"
