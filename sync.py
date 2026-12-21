r"""sync.py (30 Nov 2026, packaging): the owner's playlist sync in Python, so it runs in Docker and on Linux as well as Windows.

A line-by-line port of sync.ps1 plus playlist.ps1 (both kept for the original Windows server until it switches over).
The scheduler (scheduler.py, job "library-sync") runs it every 8 minutes, like the old YT Playlist Sync task. What one run does:

  1. reads the owner's main playlist and the Gym playlist (ids and titles only; links come from users.secrets.json,
     sources "main" and "gym"); a failed main read stops the run (exit 1) and changes nothing
  1b. keeps music/gym-playlist-ids.txt, with the same 95% short-read guard as before
  2. promotes Discovery trials that are now in a playlist, moves songs from library/_store, repairs archive.txt,
     reconciles digest/discovery/state.json
  3. downloads what is new, one song at a time with a per-id lock (3 tries, then gives up; "dead" videos at once),
     at most GYM_CAP Gym-only songs per run, and stops cleanly when the time budget is used up
  3b. saves the song counts of both reads in music/owner-playlist-counts.json (the listener page's main and Gym cards)
  4. rewrites "FULL PLAYLIST V2.m3u8" in YouTube's order when anything arrived (refusing a list 20% and 25+ tracks shorter)

    python sync.py [--dry-run] [--budget SECONDS]

Cookies: config "ytdlp_cookies" (sonopaths.ytdlp_cookie_args). Log: music/sync.log, like sync.ps1. Nothing here deletes a song.
SONO_SYNC_WAIT=0 turns the pauses between downloads off (tests).
"""
import argparse, json, os, random, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sonopaths
import sources
import users

MUSIC = sonopaths.MUSIC
LIB = sonopaths.LIB
FOLDER = sonopaths.MAIN_DIR
TRIAL = LIB / "Discovery Trial"
ARCHIVE = sources.ARCHIVE
FAIL_FILE = MUSIC / "sync-failures.json"
LOG = MUSIC / "sync.log"
GYM_FILE = MUSIC / "gym-playlist-ids.txt"
GYM_SHORT = MUSIC / "gym-short-read.txt"
STATE_FILE = sonopaths.DIGEST / "discovery" / "state.json"
PLAYLIST_NAME = sonopaths.MAIN_NAME
MAX_TRIES = 3
GYM_CAP = 6
BUDGET_S = 570                     # the scheduler gives this job 600 s
DEAD = ("Video unavailable", "Private video", "has been removed", "terminated", "not available in your country",
        "blocked it", "copyright")


def log(msg):
    try:
        MUSIC.mkdir(parents=True, exist_ok=True)
        if LOG.exists() and LOG.stat().st_size > 1_000_000:
            LOG.replace(MUSIC / "sync.old.log")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "  " + msg + "\n")
    except OSError:
        pass
    print(msg, flush=True)


def _wait(lo, hi):
    if os.environ.get("SONO_SYNC_WAIT") == "0":
        return
    time.sleep(random.uniform(lo, hi))


def _id_locked(vid):
    p = sources.ID_LOCK_DIR / (vid + ".lock")
    try:
        if p.exists() and time.time() - p.stat().st_mtime > sources.ID_LOCK_TTL:
            p.unlink()
    except OSError:
        pass
    return p.exists()


def _unlock(p):
    if p:
        try:
            p.unlink()
        except OSError:
            pass


def _archive_add(vid, have):
    if vid not in have:
        with open(ARCHIVE, "a", encoding="ascii") as f:
            f.write("youtube " + vid + "\n")
    have.add(vid)


def discovery_promote(vid, have):
    """discovery.py promote <id>; True when the song now sits in the playlist folder or the trial folder."""
    try:
        r = subprocess.run([sys.executable, "-m", "sonomill.discovery.engine", "promote", vid], cwd=str(sonopaths.NAV), capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=120)   # a local move; keeps a run inside 600 s
        code, out = r.returncode, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        code, out = 1, type(e).__name__
    if code != 0:
        log("Discovery promotion failed for %s (exit %s)." % (vid, code))
        return False
    if not (FOLDER / (vid + ".mp3")).exists() and not (TRIAL / (vid + ".mp3")).exists():
        return False
    _archive_add(vid, have)
    if out:
        log(" ".join(out.split()))
    return True


def gym_list(gym_ids):
    """Step 1b: keep gym-playlist-ids.txt (genre-tagger.py and gym-classify.py read it), with the short-read guard."""
    if len(gym_ids) < 50:
        return
    old = 0
    if GYM_FILE.exists():
        old = sum(1 for l in GYM_FILE.read_text(encoding="ascii", errors="replace").splitlines() if l.strip())
    accept = True
    if old > 0 and len(gym_ids) < int(0.95 * old):
        prev = 0
        try:
            prev = int(GYM_SHORT.read_text(encoding="ascii").split()[0])
        except (OSError, ValueError, IndexError):
            pass
        if prev == len(gym_ids):
            log("Gym playlist read of %d songs (saved list %d) repeated, accepting." % (len(gym_ids), old))
            GYM_SHORT.unlink()
        else:
            accept = False
            GYM_SHORT.write_text(str(len(gym_ids)) + "\n", encoding="ascii")
            log("Gym playlist read of %d songs is under 95%% of the saved %d. Kept the old list; a repeat of the same count "
                "next run will be accepted." % (len(gym_ids), old))
    elif GYM_SHORT.exists():
        GYM_SHORT.unlink()
    if accept:
        tmp = GYM_FILE.with_suffix(".tmp")
        tmp.write_text("\n".join(gym_ids) + "\n", encoding="ascii")
        tmp.replace(GYM_FILE)


def write_playlist(order, force=False):
    """playlist.ps1: FULL PLAYLIST V2.m3u8 in YouTube's order, songs not downloaded left out, trial files referenced in place."""
    have = {}
    for d in (FOLDER, TRIAL):
        if d.exists():
            for f in d.glob("*.mp3"):
                have.setdefault(f.stem, "%s/%s" % (d.name, f.name))
    lines = [have[i] for i in order if i in have]
    target = LIB / (PLAYLIST_NAME + ".m3u8")
    if not order:
        log("playlist: STOP, no video ids; %s.m3u8 left unchanged." % PLAYLIST_NAME)
        return 2
    if target.exists() and not force:
        old = [l for l in target.read_text(encoding="utf-8-sig").splitlines() if l and not l.startswith("#")]
        if old and len(lines) < int(len(old) * 0.8) and len(old) - len(lines) > 25:
            log("playlist: STOP, new list has %d tracks, the current one %d. Left unchanged." % (len(lines), len(old)))
            return 3
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text("#EXTM3U\n" + "".join(l + "\n" for l in lines), encoding="utf-8", newline="\n")
    tmp.replace(target)
    log("playlist: wrote %d tracks" % len(lines))
    return 0


def run(dry=False, budget_s=BUDGET_S, yt=None):
    t0 = time.time()
    owner = users.OWNER_UID
    cookies = True                      # the owner's own playlists use the owner's cookies, as sync.ps1 did
    yt = yt or sources.PLATFORMS["youtube"]
    main_url, gym_url = users.source_url(owner, "main"), users.source_url(owner, "gym")
    if not main_url:
        # A new install before its first playlist: nothing to do, not a failure (the dashboard would turn red every 8 min).
        print("No playlist link for %s/main in users.secrets.json yet; add one to start syncing." % owner)
        return 0
    order, ids, note = yt(main_url, cookies=cookies).read()
    if not ids:
        log("Could not read playlist (%s; network or cookies?). Skipping." % note)
        return 1
    gym_ids = []
    if gym_url:
        _, gym_ids, _ = yt(gym_url, cookies=cookies).read()
    have = sources._have()
    if dry:
        new = [i for i in ids if i not in have and not (FOLDER / (i + ".mp3")).exists()]
        print("dry run: %d in the playlist, %d Gym, %d new; nothing changed." % (len(ids), len(gym_ids), len(new)))
        return 0
    for d in (FOLDER, MUSIC):
        d.mkdir(parents=True, exist_ok=True)
    gym_list(gym_ids)
    wanted = [i for i in dict.fromkeys(ids + gym_ids) if sources.ID_RE.match(i)]
    wanted_set = set(wanted)
    promoted = 0

    # 2. A playlist add is a keep signal for a Discovery trial.
    if TRIAL.exists():
        for f in sorted(TRIAL.glob("*.mp3")):
            if f.stem in wanted_set:
                if _id_locked(f.stem):
                    log("Discovery is still handling %s; promotion deferred to the next sync." % f.stem)
                elif discovery_promote(f.stem, have):
                    promoted += 1
                else:
                    log("Discovery item %s is in a playlist but could not be promoted; download deferred." % f.stem)
    sources._promote(wanted, log=log)            # songs another listener downloaded first (library/_store)
    for i in wanted:                             # repair archive entries for files that already exist
        if (FOLDER / (i + ".mp3")).exists():
            _archive_add(i, have)
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        for i, t in (state.get("tracks") or {}).items():
            if i in wanted_set and (t or {}).get("status") in ("planned", "trial") and (FOLDER / (i + ".mp3")).exists():
                if _id_locked(i):
                    log("Discovery is still handling %s; state reconciliation deferred." % i)
                elif discovery_promote(i, have):
                    promoted += 1
    except FileNotFoundError:
        pass
    except (OSError, ValueError, AttributeError):
        log("Could not reconcile Discovery state during playlist sync.")

    fails = {}
    try:
        fails = {k: int(v) for k, v in json.loads(FAIL_FILE.read_text(encoding="utf-8")).items()}
    except (OSError, ValueError, AttributeError):
        pass
    todo = [i for i in ids if i not in have and fails.get(i, 0) < MAX_TRIES]
    main_set = set(ids)
    todo_gym = [i for i in dict.fromkeys(gym_ids) if i not in main_set and i not in have and fails.get(i, 0) < MAX_TRIES][:GYM_CAP]
    todo += todo_gym
    if not todo:
        if promoted:
            write_playlist(order)
            log("No new downloads; refreshed playlist after %d Discovery promotion(s)." % promoted)
        return 0
    log("Found %d new song(s) (%d Gym-only)." % (len(todo), len(todo_gym)))

    ok = 0
    for i in todo:
        left = budget_s - (time.time() - t0)
        if left < 60:                    # a download needs room; the scheduler stops the whole run at 600 s
            log("Time budget of %d s used; the rest waits for the next run." % budget_s)
            break
        lk = sources._lock(i)
        if lk is None:
            log("Deferred %s because another task is handling this video." % i)
            continue
        try:
            if (TRIAL / (i + ".mp3")).exists():
                if discovery_promote(i, have):
                    promoted += 1
                    log("Reused the existing Discovery path for playlist song %s." % i)
                else:
                    log("Could not promote Discovery file for %s; download deferred." % i)
                continue
            if (FOLDER / (i + ".mp3")).exists():
                _archive_add(i, have)
                discovery_promote(i, have)
                continue
            good, err = yt(None, cookies=cookies).download(i, FOLDER, timeout=int(min(300, left - 30)))
            if good:
                ok += 1
                fails.pop(i, None)
                discovery_promote(i, have)
                lo, hi = 5, 15
            else:
                if any(w in err for w in DEAD):
                    fails[i], kind, lo, hi = MAX_TRIES, "dead", 2, 2
                else:
                    fails[i] = fails.get(i, 0) + 1
                    kind, lo, hi = "try %d" % fails[i], 10, 10
                log("Failed (%s): %s  %s" % (kind, i, err))
            FAIL_FILE.write_text(json.dumps(fails, indent=1), encoding="utf-8")
            _wait(lo, hi)
        finally:
            _unlock(lk)
    log("Downloaded %d of %d." % (ok, len(todo)))
    # 13 Dec 2026 (roadmap item 21): the listener page's count for the owner's main and Gym cards (it showed 0 before)
    # "downloaded" = in the archive (yt-dlp writes it) or already an .mp3 in the folder
    got = sources._have() | have | {f.stem for f in FOLDER.glob("*.mp3")}
    sources.save_owner_counts({"main": ids, "gym": gym_ids}, got, MUSIC / sources.OWNER_COUNTS.name)
    if ok or promoted:
        write_playlist(order)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="read the playlists and report; change nothing")
    ap.add_argument("--budget", type=int, default=BUDGET_S, help="stop starting downloads after this many seconds")
    ap.add_argument("--playlist-only", action="store_true", help="only rewrite the .m3u8 from the current playlist order")
    ap.add_argument("--force", action="store_true", help="with --playlist-only: write even a much shorter list")
    a = ap.parse_args(argv)
    if a.playlist_only:
        url = users.source_url(users.OWNER_UID, "main")
        order = sources.PLATFORMS["youtube"](url, cookies=True).read()[0] if url else []
        return write_playlist(order, force=a.force)
    return run(dry=a.dry_run, budget_s=a.budget)


if __name__ == "__main__":
    sys.exit(main())
