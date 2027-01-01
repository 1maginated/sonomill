r"""sync.py (30 Nov 2026, packaging): the owner's playlist sync in Python, so it runs in Docker and on Linux as well as Windows.

First a line-by-line port of sync.ps1 plus playlist.ps1 (both kept for the original Windows server until it switches over).
Since 22 Dec 2026 (roadmap 73, the owner: "a playlist is a playlist") every playlist of the owner's is treated the same.
The scheduler (scheduler.py, job "library-sync") runs it every 8 minutes, like the old YT Playlist Sync task. What one run does:

  1. reads every playlist the owner added (ids and titles only; links come from users.secrets.json), each through the read
     guard: one that comes back under 95% of its last size is held until the same count repeats. A playlist that can't be
     read keeps its last read; when none can be read the run stops (exit 1) and changes nothing
  1b. keeps music/gym-playlist-ids.txt from the playlist marked "gym", with the same 95% short-read guard as before
  2. promotes Discovery trials that are now in a playlist, moves songs from library/_store, repairs archive.txt,
     reconciles digest/discovery/state.json
  3. downloads what is new, taking one song from each playlist in turn, with a per-id lock (3 tries, then gives up; "dead"
     videos at once), and stops cleanly when the time budget is used up
  4. writes each playlist as its own list file in its own order (sources.write_mirror; refusing a list 20% and 25+ tracks
     shorter). All songs share one folder, so a song in two playlists is one file

    python -m sonomill.fetch.sync [--dry-run] [--budget SECONDS]

Cookies: config "ytdlp_cookies" (sonopaths.ytdlp_cookie_args). Log: music/sync.log, like sync.ps1. Nothing here deletes a song.
SONO_SYNC_WAIT=0 turns the pauses between downloads off (tests).
"""
import argparse, json, os, random, subprocess, sys, time
from pathlib import Path

import sonomill.fetch  # noqa: F401,E402  (puts the app folder, where sonopaths.py lives, on the import path)
import sonopaths
from sonomill.fetch import sources, ytwait
from sonomill.core import durable, users  # noqa: E402
from sonomill.core.durable import replace_retry  # noqa: E402

MUSIC = sonopaths.MUSIC
LIB = sonopaths.LIB
FOLDER = sonopaths.MAIN_DIR
TRIAL = LIB / "Discovery Trial"
ARCHIVE = sources.ARCHIVE
FAIL_FILE = MUSIC / "sync-failures.json"
LOG = MUSIC / "sync.log"
STATUS_FILE = MUSIC / "sync-status.json"     # what the last run did, for Get started: write_status()
GYM_FILE = MUSIC / "gym-playlist-ids.txt"
GYM_SHORT = MUSIC / "gym-short-read.txt"
STATE_FILE = sonopaths.DIGEST / "discovery" / "state.json"
MAX_TRIES = 3
BUDGET_S = 570                     # the scheduler gives this job 600 s
DEAD = ("Video unavailable", "Private video", "has been removed", "terminated", "not available in your country",
        "blocked it", "copyright")


def log(msg):
    msg = msg.replace("\u2019", "'")   # yt-dlp's curly apostrophe turns into three odd characters in Windows PowerShell 5.1
    try:
        MUSIC.mkdir(parents=True, exist_ok=True)
        if LOG.exists() and LOG.stat().st_size > 1_000_000:
            LOG.replace(MUSIC / "sync.old.log")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "  " + msg + "\n")
    except OSError:
        pass
    print(msg, flush=True)


def write_status(state, **kw):
    """{"t", "state": "reading" | "downloading" | "done", "total", "ok", "failed", "given_up", "error"} for Get started
    (22 Dec 2026, from the fresh-install test: two failed downloads showed as "No songs downloaded yet"). Only a help."""
    try:
        tmp = STATUS_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(dict(kw, t=int(time.time()), state=state)), encoding="utf-8")
        replace_retry(tmp, STATUS_FILE)
    except OSError:
        pass


def last_status():
    try:
        d = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def try_again():
    """Get started's "Start it now": songs given up on get one more try, and YouTube's wait ends for one try."""
    ytwait.press()
    try:
        fails = {k: min(int(v), MAX_TRIES - 1) for k, v in json.loads(FAIL_FILE.read_text(encoding="utf-8")).items()}
        FAIL_FILE.write_text(json.dumps(fails, indent=1), encoding="utf-8")
    except (OSError, ValueError, AttributeError):
        pass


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


def already_kept(have):
    """Discovery songs whose playlist add was recorded on an earlier run. Their file stays in the trial folder, so that
    Navidrome keeps their plays, and until 22 Dec 2026 every run started Discovery for each of them again."""
    try:
        tracks = json.loads(durable.read_text_retry(STATE_FILE)).get("tracks") or {}
        return {i for i, t in tracks.items() if t.get("status") == "kept" and t.get("owner_playlist") and i in have}
    except (OSError, ValueError, AttributeError):
        return set()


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
        replace_retry(tmp, GYM_FILE)


def owner_playlists():
    """The owner's playlists that have a link, in the order they are listed. None of them is special (roadmap 73)."""
    return [s for s in users.owner().get("sources") or [] if users.source_url(users.OWNER_UID, s.get("id"))]


def read_all(srcs, dry=False, yt=None, budget_s=BUDGET_S):
    """Read each playlist and put it through the read guard (sources.accept). -> ({source id: playable ids} of the accepted
    reads, how many couldn't be read). The one read longest ago goes first and reading stops at half the time budget, so many
    playlists never leave a run without time to download, and none is left out for good."""
    t0, got, bad = time.time(), {}, 0
    for src in sorted(srcs, key=lambda s: sources.meta(users.OWNER_UID, s["id"]).get("accepted") or 0):
        sid, left = src["id"], budget_s / 2 - (time.time() - t0)
        if got and left < 20:
            log("The other playlists wait for the next run (reading took %d s)." % (time.time() - t0))
            break
        cls = yt or sources.PLATFORMS.get(src.get("platform") or "youtube")
        if cls is None:
            log("Skipped %s: %s playlists can't be read here." % (sid, src.get("platform")))
            continue
        obj = cls(users.source_url(users.OWNER_UID, sid), cookies=bool(src.get("cookies", True)))
        order, ids, note = obj.read()
        if not order:
            log("Could not read playlist %s (%s; network or cookies?). Kept as it was." % (src.get("name") or sid, note))
            sources.note_problem(users.OWNER_UID, sid, note, dry=dry)
            bad += 1
            continue
        cut = {"cut": True} if getattr(obj, "cut_short", False) else {}
        ok, note = sources.accept(users.OWNER_UID, sid, order, dry=dry, playable=len(ids), **cut)
        if ok:
            got[sid] = ids
        else:
            log("Playlist %s: %s" % (src.get("name") or sid, note))
    return got, bad


def in_turn(lists):
    """One song from each playlist, then the next from each, every song once: a long playlist never holds the others up."""
    lists = [list(x) for x in lists]
    return list(dict.fromkeys(l[n] for n in range(max(map(len, lists), default=0)) for l in lists if n < len(l)))


def write_lists(srcs, force=False):
    """Each playlist as its own list file, in its own order (sources.write_mirror, with its guard against a sudden much
    shorter list). A playlist never read yet has none."""
    for src in srcs:
        ids = sources.membership(users.OWNER_UID, src["id"])
        if ids:
            sources.write_mirror(users.OWNER_UID, src, ids, log=log, force=force)


def run(dry=False, budget_s=BUDGET_S, yt=None):
    t0 = time.time()
    srcs = owner_playlists()
    if not srcs:
        # A new install before its first playlist: nothing to do, not a failure (the dashboard would turn red every 8 min).
        print("No playlist link for %s in users.secrets.json yet; add one to start syncing." % users.OWNER_UID)
        return 0
    before = last_status()
    if not dry and MUSIC.is_dir():
        write_status("reading", **{k: before[k] for k in ("total", "ok", "failed", "given_up", "error") if k in before})
    reads, bad = read_all(srcs, dry=dry, yt=yt, budget_s=budget_s)
    if not reads and not dry and MUSIC.is_dir():
        write_status("done")
    if not reads:
        return 1 if bad else 0                   # nothing readable is a failure (Get started shows why); a held read isn't
    have = sources._have()
    wanted = in_turn([i for i in reads.get(s["id"], []) if sources.ID_RE.match(i)] for s in srcs)
    if dry:
        new = [i for i in wanted if i not in have and not (FOLDER / (i + ".mp3")).exists()]
        print("dry run: %d playlist(s) read, %d songs, %d new; nothing changed." % (len(reads), len(wanted), len(new)))
        return 0
    for d in (FOLDER, MUSIC):
        d.mkdir(parents=True, exist_ok=True)
    for src in srcs:                             # the genre tagger's Gym songs come from the playlist marked as Gym
        if src.get("role") == "gym" and src["id"] in reads:
            gym_list(reads[src["id"]])
    wanted_set = set(wanted)

    # 2. A playlist add is a keep signal for a Discovery trial.
    if TRIAL.exists():
        kept = already_kept(have)
        for f in sorted(TRIAL.glob("*.mp3")):
            if f.stem in wanted_set and f.stem not in kept:
                if _id_locked(f.stem):
                    log("Discovery is still handling %s; promotion deferred to the next sync." % f.stem)
                elif not discovery_promote(f.stem, have):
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
                else:
                    discovery_promote(i, have)
    except FileNotFoundError:
        pass
    except (OSError, ValueError, AttributeError):
        log("Could not reconcile Discovery state during playlist sync.")

    fails = {}
    try:
        fails = {k: int(v) for k, v in json.loads(FAIL_FILE.read_text(encoding="utf-8")).items()}
    except (OSError, ValueError, AttributeError):
        pass
    if ytwait.second_chance(users.OWNER_UID, fails, MAX_TRIES):
        log("Songs given up on earlier get one more try.")
        FAIL_FILE.write_text(json.dumps(fails, indent=1), encoding="utf-8")
    missing = [i for i in wanted if i not in have]
    todo = [i for i in missing if fails.get(i, 0) < MAX_TRIES]
    left_out = len(missing) - len(todo)
    if not todo or ytwait.left(bool(sonopaths.ytdlp_cookie_args())):       # nothing new, or YouTube's wait isn't over yet
        write_lists(srcs)
        write_status("done", total=len(todo), ok=0, failed=0, given_up=left_out,
                     error=(before.get("error") or "") if missing else "")
        return 0
    log("Found %d new song(s) in %d playlist(s)." % (len(todo), len(reads)))

    ok, bad_songs, last_err = 0, 0, ""
    for i in todo:
        write_status("downloading", total=len(todo), ok=ok, failed=bad_songs, given_up=left_out, error=last_err)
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
                    log("Reused the existing Discovery path for playlist song %s." % i)
                else:
                    log("Could not promote Discovery file for %s; download deferred." % i)
                continue
            if (FOLDER / (i + ".mp3")).exists():
                _archive_add(i, have)
                discovery_promote(i, have)
                continue
            good, err = (yt or sources.PLATFORMS["youtube"])(None, cookies=True).download(i, FOLDER, timeout=int(min(300, left - 30)))
            if good:
                ok += 1
                fails.pop(i, None)
                discovery_promote(i, have)
                lo, hi = 5, 15
            elif ytwait.is_waiting(err):         # YouTube's check is about this connection: no song loses a try, and the run stops
                last_err = err
                rest = ytwait.left(bool(sonopaths.ytdlp_cookie_args()))
                log("YouTube wants this connection to sign in, so downloads stop here and no song loses a try.%s See Settings, "
                    "Music sources, YouTube." % (" Next try after %s." % time.strftime("%H:%M", time.localtime(
                        time.time() + rest)) if rest else ""))
                break
            else:
                bad_songs, last_err = bad_songs + 1, err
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
    write_lists(srcs)
    given = sum(1 for i in missing if i not in have and fails.get(i, 0) >= MAX_TRIES)
    write_status("done", total=len(todo), ok=ok, failed=bad_songs, given_up=given, error=last_err)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="read the playlists and report; change nothing")
    ap.add_argument("--budget", type=int, default=BUDGET_S, help="stop starting downloads after this many seconds")
    ap.add_argument("--playlist-only", action="store_true", help="only read the playlists and rewrite their .m3u8 files")
    ap.add_argument("--force", action="store_true", help="with --playlist-only: write even a much shorter list")
    a = ap.parse_args(argv)
    if a.playlist_only:
        srcs = owner_playlists()
        read_all(srcs)
        write_lists(srcs, force=a.force)
        return 0
    return run(dry=a.dry_run, budget_s=a.budget)


if __name__ == "__main__":
    sys.exit(main())
