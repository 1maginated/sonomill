# Nightly listening-profile digest (Task Scheduler task "Library Digest", daily 3:30 AM; registered by Register-DigestTask.ps1).
# Runs digest.py, which is READ-ONLY for the library (it reads a copy of navidrome.db and the caches and writes only C:\navidrome\digest\).
# Each run adds one snapshot to digest\history so drift can be seen later. One retry after 5 minutes if the first attempt fails
# (for example the database copy was locked). Log (UTF-8): C:\navidrome\digest\digest-run.log
# release prep 30 Nov 2026: folders and Python come from where this script lives and from PATH (no personal paths).
$Nav = $PSScriptRoot
$PyCmd = Get-Command python -ErrorAction SilentlyContinue
$PyDir = if ($PyCmd) { Split-Path -Parent $PyCmd.Source } else { Write-Warning 'python.exe was not found on PATH'; '' }
$py = Join-Path $PyDir 'python.exe'
Set-Location -LiteralPath $Nav   # 24 Dec 2026: every step runs as a module (python -m sonomill...), which Python looks up from this folder
$log  = ($Nav + '\digest\digest-run.log')
$utf8 = New-Object System.Text.UTF8Encoding($false)
# 17 Dec 2026: the night's time. The "Library Digest" task stops this script after 60 minutes (Register-DigestTask.ps1). On 16 Dec
# the run took 70 minutes because the lyrics writing and lyrics matching steps were switched on, so the task showed as stopped
# (0x41306). The three lyrics steps now share what is left of 55 minutes, keeping 15 minutes for the steps after them
# (the playlists and the other listeners). A lyrics step with too little time left is skipped and carries on the next night.
$RunClock = [System.Diagnostics.Stopwatch]::StartNew()
$NightLimitSec = 3300
$AfterLyricsSec = 900
$env:PYTHONIOENCODING = 'utf-8'   # 25 Nov 2026: every step's output is read back as UTF-8 (see Invoke-Extra)
# 11 Dec 2026 (cleanup stage 4): runlog moved into the sonomill package; it runs as a module from this folder.
function RunLog([string[]]$a) { Push-Location $Nav; try { & $py -m sonomill.ops.runlog @a 2>$null | Out-Null } catch { } finally { Pop-Location } }
function Log([string]$m) { try { [System.IO.File]::AppendAllText($log, ("[{0}] {1}`r`n" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m), $utf8) } catch { } }
New-Item -ItemType Directory -Force ($Nav + '\digest') | Out-Null
# Added 23 Oct: copy Navidrome's "Now Playing" log lines (one per track start, skipped tracks included) into digest\nowplaying.jsonl
# BEFORE digest.py runs, because digest.py compares those starts with the scrobbles to count skips. A failure is logged and never stops the digest.
try {
  $npOut = & $py -m sonomill.listening.nowplaying_capture 2>&1 | Out-String
  $npLine = (($npOut -split "`r?`n") | Where-Object { $_.Trim() } | Select-Object -Last 2) -join ' | '
  Log ("nowplaying-capture: exit {0}: {1}" -f $LASTEXITCODE, $npLine)
} catch { Log ("nowplaying-capture: failed: " + $_.Exception.Message) }
if ((Test-Path $log) -and (Get-Item $log).Length -gt 200KB) { Move-Item $log ($Nav + '\digest\digest-run.old.log') -Force }
$code = 1
for ($try = 1; $try -le 2; $try++) {
  $sw = [System.Diagnostics.Stopwatch]::StartNew()
  try { $out = & $py -m sonomill.listening.digest 2>&1 | Out-String; $code = $LASTEXITCODE } catch { $out = $_.Exception.Message; $code = 1 }
  $line = (($out -split "`r?`n") | Where-Object { $_.Trim() } | Select-Object -Last 3) -join ' | '
  Log ("try {0}: exit {1} in {2:n0}s: {3}" -f $try, $code, $sw.Elapsed.TotalSeconds, $line)
  if ($code -eq 0) { break }
  if ($try -eq 1) { Start-Sleep -Seconds 300 }
}
RunLog @('record', '--name', 'nightly digest', '--exit', "$code", '--msg', $line.Substring(0, [Math]::Min(300, $line.Length)))

# --- Extra read-only digests (added 22 Oct): run after digest.py, each with its own time limit; a failure is logged and does not stop the others.
# 14 Dec 2026 (owner's decision): the Immich life-context step and the MyAnimeList anime and manga imports (with the AnimeThemes
# matching) were removed; they were the original server's own and their scripts were never in this repo. Outputs go to C:\navidrome\digest\.
function Invoke-Extra([string]$name, [string]$script, [int]$limitSec, [string]$extraArgs = '') {
  # 22 Nov 2026 (multi-user readiness): a listener step is named like "digest[u2]", and PowerShell reads [ ] in a path as a
  # wildcard, so Start-Process could not open the redirect file and every listener step failed in 0 s with no output
  # (digest-run.log, 22 Nov 03:34). The file name keeps only safe characters; the logged name is unchanged.
  $tmp = Join-Path $env:TEMP ("digest-extra-{0}.txt" -f ($name -replace '[^A-Za-z0-9._-]', '_'))
  $sw = [System.Diagnostics.Stopwatch]::StartNew()
  $c = 1
  $startErr = $null
  try {
    $pr = Start-Process -FilePath $py -ArgumentList ('"{0}" {1}' -f $script, $extraArgs) -WindowStyle Hidden -PassThru -RedirectStandardOutput $tmp -RedirectStandardError ($tmp + '.err')
    $null = $pr.Handle
    if ($pr.WaitForExit($limitSec * 1000)) { $c = $pr.ExitCode }
    else { & taskkill.exe /PID $pr.Id /T /F | Out-Null; $c = 124 }
  } catch { $c = 1; $startErr = $_.Exception.Message }
  $o = ''
  # 25 Nov 2026: Python writes UTF-8 here (PYTHONIOENCODING below); reading it as the ANSI code page turned song titles into mojibake.
  foreach ($f in @($tmp, ($tmp + '.err'))) { if (Test-Path -LiteralPath $f) { $o += (Get-Content -LiteralPath $f -Raw -Encoding UTF8 -ErrorAction SilentlyContinue) } }
  $l = (($o -split "`r?`n") | Where-Object { $_.Trim() } | Select-Object -Last 2) -join ' | '
  if ($c -eq 124) { $l = "stopped after $limitSec s (time limit). $l" }
  # 24 Nov 2026 (top-20 item 17): a step that could not start logged "exit 1 in 0s:" with nothing after it (22 Nov, u2), because the
  # error went to a file that could not be written either. The start error is now logged directly, and an empty output says so.
  if ($startErr) { $l = "could not start: $startErr $l" }
  elseif ($c -ne 0 -and -not $l.Trim()) { $l = '(no output)' }
  Log ("{0}: exit {1} in {2:n0}s: {3}" -f $name, $c, $sw.Elapsed.TotalSeconds, $l)
  # 24 Nov 2026 (top-20 item 16): one runlog row per nightly step, so digest\runs.jsonl and `python -m sonomill.ops.runlog last` show them.
  RunLog @('record', '--name', ("nightly " + $name), '--exit', "$c", '--msg', $l.Substring(0, [Math]::Min(300, $l.Length)))
  return $c
}
# 17 Dec 2026: a lyrics step gets the smaller of its own budget and the night's time left, plus $graceSec to load its model.
# $argFmt holds {0} for the budget in seconds. The step's own result is still not part of the digest's exit code.
function Invoke-Lyrics([string]$name, [string]$script, [int]$ownSec, [int]$graceSec, [string]$argFmt) {
  $left = [int]($NightLimitSec - $AfterLyricsSec - $RunClock.Elapsed.TotalSeconds) - $graceSec
  if ($left -lt 60) {
    $m = ("skipped: no time left tonight ({0:n0} min into the run); it carries on the next night" -f $RunClock.Elapsed.TotalMinutes)
    Log ("{0}: exit 0 in 0s: {1}" -f $name, $m)
    RunLog @('record', '--name', ("nightly " + $name), '--exit', '0', '--msg', $m)
    return 0
  }
  $b = [Math]::Min($ownSec, $left)
  return (Invoke-Extra $name $script ($b + $graceSec) ($argFmt -f $b))
}
$extraFail = 0
& {
  # Added 15 Nov: listening gap notice (read-only; writes digest\gap-notice.json and .md). Its result is NOT part of the digest's exit code.
  $null = Invoke-Extra 'gap-notice' '-m' 60 'sonomill.ops.gap_notice'
  # 19 Dec 2026 (roadmap 53 step 2): new releases from followed artists (Library > Following). Reads MusicBrainz only, a
  # second per artist; does nothing while no one is followed. Run as a module from the app folder.
  $null = Invoke-Extra 'follow' '-m' 180 'sonomill.ops.follow check'
  # 25 Dec 2026 (roadmap 55 step 3): better copies by themselves. Ends at once while its switch (Library > File check) is off. Before
  # ReplayGain, so the new files' loudness is measured in the same night; not part of the exit code.
  $null = Invoke-Extra 'better-copies' '-m' 900 'sonomill.ops.better_night'
  # Added 24 Oct: ReplayGain for songs that arrived since the last run (writes REPLAYGAIN tags into new mp3 files), plus the repair pass
  # for silent or unreadable songs (repair-bad-audio.py: fresh download, up to 3 tries on different nights; the old file is kept in
  # D:\Music\bad-audio-quarantine). A song that stays bad is marked gave_up in replaygain-bad.json and logged.
  $c4 = Invoke-Extra 'replaygain' '-m' 600 'sonomill.audio.replaygain_scan --nightly'
  # Added 30 Nov (section B): the per-user taste layer (taste.py; short + long fading memories, New in your rotation). It runs
  # before the brain, which reads its profile. Does nothing while dashboard\config.json "taste" "enabled" is false; not part of the exit code.
  $null = Invoke-Extra 'taste' '-m' 180 'sonomill.listening.taste'
  # 15 Dec 2026: Slowed / Sped Up / Nightcore (tempo_tags.py) and the admin's activity tags (activity_tags.py) in the Genre field.
  # The built-in scheduler runs both here (schedule.default.json); this Windows script never did, so the server's library kept
  # the old AI guesses. --nightly is a dry run (the preview in Admin > Library > Activity tags) until the owner makes the first
  # write by hand once (python -m sonomill.audio.tempo_tags --apply); from then on each night writes. Not part of the digest's exit code.
  $null = Invoke-Extra 'tempo-tags' '-m' 300 'sonomill.audio.tempo_tags --nightly'
  $null = Invoke-Extra 'activity-tags' '-m' 300 'sonomill.tags.activity_tags --nightly'
  # Added 30 Nov (listener page): nightly "growing your library": a few new songs per listener who finished onboarding, from their
  # top artists, as requests into their "New for you" playlist (sonoweb\grow.py). Quiet while requests.grow_enabled is false; not part of the exit code.
  $null = Invoke-Extra 'grow' ($Nav + '\sonoweb\grow.py') 300
  # 25 Dec 2026 (roadmap 82): Release Radar, each listener's playlist of new songs by the artists they play. Quiet while
  # requests.radar_enabled is false; not part of the exit code.
  $null = Invoke-Extra 'radar' ($Nav + '\sonoweb\radar.py') 600
  # 1 Jan 2027 (roadmap 79): photos of artists for the listener page. Quiet while listener_dashboard.artist_photos is false; not
  # part of the exit code.
  $null = Invoke-Extra 'photos' ($Nav + '\sonoweb\photos.py') 420
  # Added 30 Nov (section A): the owner's SoundCloud / Bandcamp lists and every user's "All my music" list across platforms
  # (extsources.py playlists; writes list files only, never a song). Not part of the digest's exit code.
  # 1 Dec 2026: the nightly promote step for SoundCloud / Bandcamp songs (extsources.py promote auto). Moves nothing while
  # "sources" "auto_promote" is "off" (the default); "matched" or "all" after auto_promote_hours. Before merged-lists so new songs show up.
  $null = Invoke-Extra 'source-promote' '-m' 180 'sonomill.fetch.extsources promote auto --apply'
  $null = Invoke-Extra 'merged-lists' '-m' 120 'sonomill.fetch.extsources playlists'
  # 30 Nov 2026 (section A tuning): second look for SoundCloud / Bandcamp songs with a small, avatar or missing cover
  # (Cover Art Archive after a fresh MusicBrainz lookup; square art is never cropped). Quiet when every cover is fine.
  $null = Invoke-Extra 'source-covers' '-m' 180 'sonomill.fetch.extsources covers all --apply'
  # Added 31 Oct: the library brain scores every song (brain.py --build) so the 4 AM Daily mixes can lean to what fits you now.
  $c5 = Invoke-Extra 'brain' '-m' 300 'sonomill.mixes.brain --build'
  # Added 20 Nov (PL-02): re-detect long video mixes and loops and rebuild digest\mix-exclude.json, which keeps them out of the brain's
  # lists, Radio and the 4 AM Daily mixes (mixlist.py). Read-only on the library; a failure leaves the previous list in place.
  $c5b = Invoke-Extra 'mix-detect' '-m' 120 'sonomill.audio.mix_detect'
  if ($c5b -eq 0) { $c5c = Invoke-Extra 'mixlist' '-m' 120 'sonomill.mixes.video_mixes --build' } else { $c5c = 0 }
  # Added 1 Dec 2026 (PL-03, docs/designs/talk-vs-music.md T4/T10): sort talk (podcasts, essay videos) from songs and write
  # digest\talk.json, which keeps talk out of the lists mixlist.stems() serves and fills the dashboard's Library > Talk tab.
  # numpy only, no model; writes nothing but talk.json and keeps the last good one on any read failure. Not counted as a digest failure.
  $null = Invoke-Extra 'talk' '-m' 300 'sonomill.audio.talkclass --build'
  # Added 20 Nov (lyrics-source): second lyrics source for songs LRCLIB did not find (lyrics.ovh, plain .txt sidecars only, never
  # an MP3). Time-boxed to 4 minutes a night; misses are retried after 30 days. Its exit code is not counted as a digest failure.
  $null = Invoke-Extra 'lyrics-second' '-m' 300 'sonomill.lyrics.second --budget 240'
  # Added 9 Dec 2026 (roadmap item 4): moves synced lyrics to where the singing starts in our own file (stable-ts, CPU).
  # Does nothing unless config.json "extras": {"lyrics_align": true}; originals kept, --undo restores. Not counted as a digest failure.
  $null = Invoke-Lyrics 'lyrics-align' '-m' 900 300 'sonomill.lyrics.align --budget {0}'
  # Added 9 Dec 2026 (roadmap 16): a lyrics vector per song for the lyrics similarity signal. Does nothing unless switched on.
  # 17 Dec 2026: it saves as it goes and stops starting new songs at its budget (780 s unless the night has less left). It now
  # runs before lyrics writing, so a long writing night can't take all its time; new AI lyrics get their vector the next night.
  $null = Invoke-Lyrics 'lyrics-embed' '-m' 780 120 'sonomill.lyrics.embed --budget {0}'
  # Added 9 Dec 2026 (roadmap 16): lyrics for songs that have none, from the singing (Qwen3-ASR / Whisper), marked as AI, never over
  # real lyrics. Does nothing unless switched on in Admin > Settings > Lyrics; the time per night is a setting there (at most
  # 2100 s), and --cap lowers it to the night's time left.
  $null = Invoke-Lyrics 'lyrics-transcribe' '-m' 2100 300 'sonomill.lyrics.transcribe --cap {0}'
  # Added 31 Oct (brain stage 3, phase 0): the shadow slate of playlists the brain would make today. READ-ONLY: writes only digest\brain-slate.* and digest\brain-slate-history\.
  $c6 = Invoke-Extra 'curator' '-m' 300 'sonomill.discovery.curator'
# Added 31 Oct (brain stage 3, phase 4): turns the slate into real Navidrome playlists. Exits quietly (nothing written) until set-nd-login.ps1 has been run; since 20 Nov it uses every brain slot the cap leaves.
$c7 = Invoke-Extra 'curator-apply' '-m' 300 'sonomill.discovery.curator_apply --apply --if-login'
  foreach ($x in @($c4, $c5, $c5b, $c5c, $c6, $c7)) { if ($x -ne 0 -and $extraFail -eq 0) { $extraFail = $x } }
}
if ($code -eq 0 -and $extraFail -ne 0) { $code = $extraFail }

# --- Other listeners (21 Nov 2026, multi-user slice 6, docs\MULTI_USER_PLAN.md 5.6): the per-user steps once per enabled user,
# after the owner's, with SONO_UID set, so each reads only that user's plays and writes only digest\users\<uid>\. Owner-only steps
# (gap notice) and song-level steps (ReplayGain, mix detection, lyrics) are not repeated. The lists are empty
# while users.json has "multiuser": false. Their results are logged but do not change the owner's exit code.
foreach ($uid in @(& $py -m sonomill.core.users others digest 2>$null | Where-Object { $_ -match '^[a-z][a-z0-9]{0,15}$' })) {
  $env:SONO_UID = $uid
  try { $null = Invoke-Extra "digest[$uid]" '-m' 300 'sonomill.listening.digest' } finally { Remove-Item Env:SONO_UID -ErrorAction SilentlyContinue }
}
foreach ($uid in @(& $py -m sonomill.core.users others brain 2>$null | Where-Object { $_ -match '^[a-z][a-z0-9]{0,15}$' })) {
  $env:SONO_UID = $uid
  try {
    $null = Invoke-Extra "taste[$uid]" '-m' 180 'sonomill.listening.taste'
    $null = Invoke-Extra "brain[$uid]" '-m' 300 'sonomill.mixes.brain --build'
    $null = Invoke-Extra "curator[$uid]" '-m' 300 'sonomill.discovery.curator'
    $null = Invoke-Extra "curator-apply[$uid]" '-m' 300 'sonomill.discovery.curator_apply --apply --if-login'
  } finally { Remove-Item Env:SONO_UID -ErrorAction SilentlyContinue }
}
exit $code
