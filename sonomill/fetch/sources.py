r"""sources.py (21 Nov 2026, multi-user slice 5, docs/MULTI_USER_PLAN.md 5.3): where each listener's songs come from.

One file per video id for everyone (archive.txt), many sources per user. The owner's songs are in library\FULL PLAYLIST V2
(as before); songs only other listeners hold are in library\_store, and move into FULL PLAYLIST V2 when the owner adds them
(sync.ps1; Navidrome keeps their id and history across a move, verified on 0.64.2).
This module owns the per-user side:
  * a pluggable source interface (PLATFORMS): YouTube playlists, and since 18 Dec 2026 Deezer playlists, whose songs are
    found on YouTube Music (sonomill/ops/playlist_sync.py)
  * membership: the last ACCEPTED read of each source, D:\Music\sources\<uid>\<source id>.ids (order kept, placeholders kept)
  * the read guard: a read under 95% of the last accepted one is held back until the same short count repeats
  * refs(): which users still reference each video id (memberships + Discovery trials and keeps), for prune-removed.py
  * sync for users other than the owner (the owner's sync stays D:\Music\sync.ps1, unchanged), plus, since 25 Nov 2026,
    the owner's EXTRA playlists added on the dashboard (role "extra"). The owner's main and Gym (OWNER_SYNC_PS1_ROLES) are
    still read only by sync.ps1 and prune-removed.py; extras are read here with the owner's cookies, download into
    FULL PLAYLIST V2, and become a list file in the library root ("YouTube - <name>.m3u8"), which nd_admin.py claim gives
    to the owner. refs(include_owner_sources=False) keeps extras in, so prune-removed.py keeps their songs.
  * 22 Dec 2026 (roadmap 73, the owner: "a playlist is a playlist"): that split only holds on the original server's Windows
    tasks (by_role()). Everywhere else the owner's playlists are all alike: sync.py reads every one of them through the
    read guard above, downloads from each in turn and writes each as its own list, and prune goes by those memberships.

    python sources.py status                         per-user sources, last accepted read, counts (no links printed)
    python sources.py refresh --uid u2 [--dry-run]   read and (unless --dry-run) accept that user's sources
    python sources.py sync [--dry-run]               task-wrapper step: one user per run (round robin; the owner
                                                     only while they have extra playlists),
                                                     refresh, then download up to the user's budget; with
                                                     multi-user off only the owner's extra playlists; holds downloads
                                                     back below the storage guard's library floor
                                                     (diskguard.py; 10 GB by default)
    python sources.py refs                           reference counts summary (read-only)

Rules: yt-dlp always gets --encoding utf-8. Other users' playlists are read and downloaded WITHOUT the owner's Firefox
cookies (plan 7 q2) unless that source says "cookies": true and belongs to the owner. Nothing here deletes a file.
"""
import argparse, hashlib, json, os, re, subprocess, sys, time
from pathlib import Path

import sonomill.fetch  # noqa: F401,E402  (puts the app folder, where sonopaths.py lives, on the import path)
import sonopaths
from sonomill.core import users
from sonomill.core.durable import replace_retry  # noqa: E402
from sonomill.fetch import ytwait  # noqa: E402

SOURCES_DIR = Path(os.environ.get("SONO_SOURCES_DIR") or sonopaths.MUSIC / "sources")
STORE = sonopaths.MAIN_DIR         # the owner's songs (and songs the owner shares with others)
OTHER_STORE = sonopaths.LIB / "_store"              # songs only other listeners hold (users.store_dir)
STORES = (STORE, OTHER_STORE)
ARCHIVE = sonopaths.MUSIC / "archive.txt"
ID_LOCK_DIR = sonopaths.LIB / ".id-download-locks"
ID_LOCK_TTL = 2 * 3600
ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
PLACEHOLDER = re.compile(r"\|\[(Private|Deleted) video\]$")
ACCEPT_RATIO = 0.95
STALE_HOURS = 24                    # prune refuses to run while an enabled source has no accepted read this recent
SYNC_BUDGET_S = 170                 # task-wrapper gives this step 180 s
# 21 Nov 2026 (handoff item 4): optional first-days ramp. users.json "new_listener_ramp": true (or {"days": 3,
# "downloads_per_run": 3}) caps a new listener's downloads per run for their first days, so their first big playlist
# does not crowd the night jobs (ReplayGain, embeddings, genres, artist lookups) in one go. Off when absent or false.
RAMP_DEFAULT = {"days": 3, "downloads_per_run": 3}
# 23 Nov 2026 (readiness item 14 groundwork): optional free-space floor. users.json top-level "min_free_gb": <number> holds
# listener downloads back while the library drive has less free space than that. OFF when the setting is absent (no check,
# no status file: nothing changes until the owner sets a number). Each sync run with the floor on writes SPACE_STATUS, which
# feedhealth.py shows as a row (warn when downloads were held back).
SPACE_STATUS = SOURCES_DIR / "space-status.json"
GIVE_UP_AFTER = 3                   # failed downloads of one id before sync stops trying it
# 25 Nov 2026: the owner's sources that D:\Music\sync.ps1 reads (hard-coded there). Every other owner source is an extra
# added on the dashboard and is read by this module. OWNER_EXTRA_PER_RUN matches sync.ps1's $GymCap.
OWNER_SYNC_PS1_ROLES = ("main", "gym")
OWNER_EXTRA_PER_RUN = 6


def by_role():
    """True on the original server's Windows tasks, where sync.ps1 reads the owner's main and Gym from its own links. False on
    every other install: there no playlist of the owner's is special (22 Dec 2026, roadmap 73)."""
    return sonopaths.SCHEDULER == "windows"


def managed(uid, src):
    """True when the source goes by its accepted reads (membership): everyone's, except the owner's main and Gym where
    sync.ps1 reads those."""
    return not (by_role() and uid == users.OWNER_UID and src.get("role") in OWNER_SYNC_PS1_ROLES)


def owner_sync_roles():
    """30 Nov 2026: which of the owner's sync.ps1 playlists (main, Gym) are still listed in users.json. Removing one on My music
    or the admin Listeners page drops it here, and sync.ps1, playlist.ps1 and prune-removed.py stop reading it from their next
    run (python sources.py owner-roles prints "roles: main gym"). If users.json cannot be read, users.py falls back to the
    built-in owner record, which has both, so a broken file never stops the owner's sync. Empty where sync.ps1 isn't used:
    every playlist goes by its accepted reads there."""
    return [] if not by_role() else [r for r in OWNER_SYNC_PS1_ROLES if any(s.get("role") == r for s in users.owner().get("sources", []))]


def own_sources(uid):
    """The sources of one user that this module reads (see managed())."""
    return [s for s in users.get(uid).get("sources", []) if managed(uid, s)]


def owner_extras():
    """The owner's playlists that "sources.py sync" downloads: the extras beside sync.ps1's two, and none where sync.py reads
    all of the owner's playlists itself."""
    return own_sources(users.OWNER_UID) if by_role() else []


def space_floor_gb():
    """The free-space floor in GB (GiB, as Windows shows it): the storage guard's library stop floor (diskguard.py, 13 Dec
    2026, roadmap item 20), 10 GB unless users.json "storage_guard" or the older "min_free_gb" says otherwise. None only
    while the guard is switched off ("storage_guard": {"enabled": false})."""
    from sonomill.ops import diskguard
    return diskguard.stop_floor("library", users.setting)


def free_gb(path=None):
    """Free space on the drive holding `path` (default: the library), in GB (GiB)."""
    import shutil
    return shutil.disk_usage(str(path or sonopaths.LIB)).free / float(1024 ** 3)


def start_time(uid):
    """When this listener started: users.json "added" (YYYY-MM-DD), else their first accepted source read, else None."""
    rec = users.get(uid)
    try:
        if rec.get("added"):
            return time.mktime(time.strptime(str(rec["added"])[:10], "%Y-%m-%d"))
    except ValueError:
        pass
    firsts = [meta(uid, s["id"]).get("first_accepted") or meta(uid, s["id"]).get("accepted") for s in rec.get("sources", [])]
    firsts = [f for f in firsts if f]
    return min(firsts) if firsts else None


def ramp_cap(uid, cap, now=None):
    """-> (downloads this run, note or None). The ramp only ever lowers the cap; a listener with no start yet is new."""
    r = users.setting("new_listener_ramp")
    if not r:
        return cap, None
    r = dict(RAMP_DEFAULT, **(r if isinstance(r, dict) else {}))
    start = start_time(uid)
    now = now or time.time()
    day = 0 if start is None else int((now - start) // 86400)
    if day >= int(r["days"]):
        return cap, None
    per = min(cap, int(r["downloads_per_run"]))
    return per, "first-days ramp: day %d of %d, %d per run" % (day + 1, int(r["days"]), per)
YTDLP = os.environ.get("SONO_YTDLP", "yt-dlp")   # a .py path here runs that stub instead (sandbox checks)


def _cmd(args):
    return ([sys.executable, YTDLP] if YTDLP.endswith(".py") else [YTDLP]) + args


# 21 Dec 2026 (onboarding testing, 2): yt-dlp's own words when it can't read a browser's cookies. Matched loosely, and only
# used to decide whether one more try without cookies is worth it.
_COOKIE_RE = re.compile(r"(could not find \w+ cookies database|cookies? database|failed to (?:decrypt|load|read) (?:\w+ )?cookies?|"
                        r"failed to decrypt with dpapi|"
                        r"could not copy \w+ cookie|cookies-from-browser|unsupported browser|no such browser)", re.I)
COOKIE_NOTE = None    # set to sonopaths.MUSIC / "cookies-status.json" on first use


def cookie_trouble(err):
    """A short reason when yt-dlp's error text says the browser's cookies couldn't be read, else "". YouTube's sign-in check
    is not that, though its text names --cookies-from-browser too."""
    m = None if ytwait.is_bot_check(err) else _COOKIE_RE.search(err or "")
    return m.group(0) if m else ""


def first_error(err):
    m = re.search(r"ERROR:[^\r\n]*", err or "")
    return m.group(0)[:200] if m else ""


def note_cookies(err):
    """Remember that the browser's cookies couldn't be read, for Get started and Health (sonomill/settings/admin_setup.py reads it)."""
    p = COOKIE_NOTE or sonopaths.MUSIC / "cookies-status.json"
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"t": int(time.time()), "setting": sonopaths.YTDLP_COOKIES,
                                 "error": (first_error(err) or cookie_trouble(err))[:200]}), encoding="utf-8")
    except OSError:
        pass


# ---------------------------------------------------------------------------------------------------- platforms
class YouTubePlaylist:
    platform = "youtube"
    cut_short = False                              # the last read ended with an error after some songs

    def __init__(self, url, cookies=False):
        self.url, self.cookies = url, cookies

    def read(self, timeout=240):
        """-> (all ids in order incl. private/deleted placeholders, playable ids, note). ([], [], why) on failure.
        21 Dec 2026 (onboarding testing, 2): when the browser's cookies can't be read (a new Windows PC without Firefox, or a
        profile yt-dlp can't open), the read is tried once more without cookies, so a public playlist still works."""
        args = ["--encoding", "utf-8", "--flat-playlist", "--print", "%(id)s|%(title)s", self.url]
        ck = sonopaths.ytdlp_cookie_args() if self.cookies else []
        res, err = self._read(ck + args, timeout)
        if ck and not res[0] and cookie_trouble(err):
            res, err2 = self._read(args, timeout)
            note_cookies(err)
            if res[0]:
                return res[0], res[1], "ok, without cookies (%s)" % cookie_trouble(err)
            err = err2 or err
        if res[0]:
            return res[0], res[1], "ok"
        return [], [], res[2] + (": " + first_error(err) if first_error(err) else "")

    def _read(self, args, timeout):
        try:
            r = subprocess.run(_cmd(args), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as e:
            return ([], [], "read failed: %s" % type(e).__name__), ""
        all_ids, playable = [], []
        for line in r.stdout.splitlines():
            i = line.split("|", 1)[0].strip()
            if ID_RE.match(i):
                all_ids.append(i)
                if not PLACEHOLDER.search(line):
                    playable.append(i)
        self.cut_short = bool(all_ids) and r.returncode != 0          # YouTube stopped answering part of the way (accept)
        return (all_ids, playable, "ok" if all_ids else "no ids (exit %s)" % r.returncode), (r.stderr or "")

    def hidden(self, timeout=20):
        """26 Dec 2026 (roadmap 84a): asked once while a listener adds a playlist. "" when YouTube shows it to this server or
        when that can't be told (YouTube slow or refusing), else why not, in plain words. Only its first song is read."""
        if ytwait.left(False):
            return ""
        _res, err = self._read(["--encoding", "utf-8", "--flat-playlist", "--playlist-items", "1", "--print",
                                "%(id)s|%(title)s", self.url], timeout)
        return HIDDEN if not _res[0] and is_hidden(first_error(err)) else ""

    def download(self, vid, dest_dir, timeout=300, album=None):
        """Same audio and cover settings as sync.ps1. -> (ok, error text). album: {"title", "artist", "track"} when the song was
        asked for from an album (tagclean.name_album).

        10 Dec 2026 (borrowed from musikat): yt-dlp, the tag clean-up and the cover all work on a copy in a hidden staging
        folder (staging_dir), and only the finished file is moved into dest_dir, in one step. Before, Navidrome could scan
        a half-written mp3 or catch the raw "(Official Video)" tags between the steps. The id goes into archive.txt only once the song is in the library (publish), so a crash
        between download and move never marks a song as done that is not there."""
        ck = sonopaths.ytdlp_cookie_args() if self.cookies else []   # 30 Nov 2026: config "ytdlp_cookies"
        if ytwait.left(bool(ck)):                  # 22 Dec 2026: YouTube asked this connection to sign in a while ago
            return False, ytwait.WAITING
        dest_dir = Path(dest_dir)
        stage = staging_dir(dest_dir)
        staged, final = stage / (vid + ".mp3"), dest_dir / (vid + ".mp3")
        try:                                       # a copy left by a killed run may be half written: start again
            staged.unlink()
        except FileNotFoundError:
            pass
        except OSError as e:
            return False, "staging copy in use: %s" % type(e).__name__
        args = ["--encoding", "utf-8", "-x", "--audio-format", "mp3", "--audio-quality", "0",
                "--embed-metadata", "--embed-thumbnail", "--convert-thumbnails", "jpg",
                "--ppa", "ThumbnailsConvertor+FFmpeg_o:-c:v mjpeg -vf crop=ih:ih", "--sleep-requests", "1.5",
                "--parse-metadata", "title:%(album)s", "--parse-metadata", "uploader:%(artist)s",
                "-o", str(stage / "%(id)s.%(ext)s"), "https://www.youtube.com/watch?v=" + vid]
        try:
            r = subprocess.run(_cmd(ck + args), capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=timeout)
            if ck and not staged.exists() and cookie_trouble(r.stderr):   # 21 Dec 2026: unreadable browser cookies
                note_cookies(r.stderr)
                r = subprocess.run(_cmd(args), capture_output=True, text=True, encoding="utf-8", errors="replace",
                                   timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as e:
            try:
                staged.unlink()                    # never finish a copy whose download was cut off
            except OSError:
                pass
            return False, type(e).__name__
        if staged.exists():
            try:                                   # 9 Dec 2026: "Artist - Song (Official Video)" by a channel -> Artist / Song
                from sonomill.tags import tagclean
                tagclean.clean_youtube_tags(staged)
                tagclean.name_album(staged, album)
            except Exception:
                pass
            try:                                   # 2 Dec 2026: keep the original thumbnail, then the admin's cover settings
                from sonomill.covers import router as cover_router
                cover_router.apply_new_cover(vid, staged, log=lambda *_: None)
            except Exception:
                pass
            ytwait.clear(bool(ck))
            return publish(staged, final)
        errs = re.findall(r"ERROR:[^\r\n]*", r.stdout + r.stderr)   # 30 Nov 2026: every ERROR line, so sync.py's "dead" check sees all
        if ytwait.is_bot_check(" ".join(errs)):
            ytwait.note(" ".join(errs), bool(ck))
        return False, " | ".join(errs) if errs else "no file (exit %s)" % r.returncode


STAGING = ".sonomill-staging"
STAGING_KEEP_S = 2 * 86400
NDIGNORE = "# Sonomill: songs still being downloaded and tagged. Navidrome skips this folder.\n*\n"


def staging_dir(dest_dir):
    """The hidden folder inside dest_dir where a song is downloaded and tagged before it joins the library. Inside dest_dir so
    the last move is one os.replace on the same drive; a dot name plus a .ndignore file so Navidrome never lists it.
    Leftovers older than STAGING_KEEP_S (a crash, a song later dropped from the playlist) are cleared; they were never put
    in archive.txt, so a song that is still wanted is simply downloaded again."""
    d = Path(dest_dir) / STAGING
    d.mkdir(parents=True, exist_ok=True)
    old = time.time() - STAGING_KEEP_S
    for f in d.iterdir():
        try:
            if f.is_file() and f.name != ".ndignore" and f.stat().st_mtime < old:
                f.unlink()
        except OSError:
            pass
    ign = d / ".ndignore"
    if not ign.exists():
        try:
            ign.write_text(NDIGNORE, encoding="utf-8")
        except OSError:
            pass
    return d


def publish(staged, final):
    """Move a finished song from staging into the library in one step, then clear what yt-dlp left beside it.
    Never overwrites a song already there. -> (ok, error text)."""
    from sonomill.core import durable
    staged, final = Path(staged), Path(final)
    try:
        if final.exists():
            staged.unlink()
        else:
            durable.move_into_place(staged, final)
    except OSError as e:
        return False, "could not move into the library: %s" % type(e).__name__
    for left in staged.parent.glob(staged.stem + ".*"):    # thumbnails or .part files of this song only
        try:
            left.unlink()
        except OSError:
            pass
    archive_add(final.stem)
    return True, ""


def archive_add(vid):
    """Record a finished song in archive.txt, the same "youtube <id>" line yt-dlp writes, once."""
    if vid in _have():
        return
    try:
        with open(ARCHIVE, "a", encoding="ascii") as f:
            f.write("youtube %s\n" % vid)
    except OSError:
        pass


class ServicePlaylist:
    """18 Dec 2026 (roadmap item 52): a playlist on another music service (Deezer today). Only its track list is read;
    each song is found on YouTube Music (sonomill/ops/playlist_sync.py, matches cached in MATCH_CACHE) and downloaded
    exactly like a YouTube playlist's song, so everything after the read is the same."""
    platform = "deezer"
    cut_short = False                              # YouTubePlaylist's; a service's read that fails gives no songs at all

    def __init__(self, url, cookies=False):
        self.url, self.cookies = url, cookies

    def read(self, timeout=240):
        from sonomill.ops import playlist_sync
        ids, note = playlist_sync.read_playlist(self.url, MATCH_CACHE or SOURCES_DIR / "service-matches.json")
        return ids, list(ids), note if ids else (note or "no songs found")

    def download(self, vid, dest_dir, timeout=300):
        return YouTubePlaylist("", cookies=self.cookies).download(vid, dest_dir, timeout=timeout)


class FilePlaylist(ServicePlaylist):
    """23 Dec 2026 (roadmap item 52): a playlist the listener brought in as a file (Spotify's data download or a CSV,
    sonoweb/playlistfile.py). Its "link" is file:<uid>/<source id>; the song names are in tracks_file()."""
    platform = "file"

    def read(self, timeout=240):
        from sonomill.ops import playlist_sync
        m = re.match(r"^file:([a-z0-9]+)/([a-z0-9]+)$", self.url or "")
        if not m:
            return [], [], "no file"
        ids, note = playlist_sync.read_file_list(tracks_file(*m.groups()), MATCH_CACHE or SOURCES_DIR / "service-matches.json")
        return ids, list(ids), note


def tracks_file(uid, sid):
    return SOURCES_DIR / users.dir(uid).name / (sid + ".tracks.json")


MATCH_CACHE = None   # default SOURCES_DIR\service-matches.json, shared by every listener: a song found once is never searched again
PLATFORMS = {"youtube": YouTubePlaylist, "deezer": ServicePlaylist, "file": FilePlaylist}   # a new platform adds a class with read() and download()


def source_obj(uid, src):
    """The platform object for one source record, or None when its link is missing or the platform is unknown."""
    cls = PLATFORMS.get(src.get("platform"))
    url = users.source_url(uid, src.get("id"))
    if not cls or not url:
        return None
    cookies = bool(src.get("cookies")) and uid == users.OWNER_UID      # never the owner's cookies for someone else
    return cls(url, cookies=cookies)


# --------------------------------------------------------------------------------------------------- membership
def _paths(uid, sid):
    d = SOURCES_DIR / users.dir(uid).name
    return d / (sid + ".ids"), d / (sid + ".meta.json")


def membership(uid, sid):
    """Last accepted ids of one source ([] if never accepted)."""
    ids, _m = _paths(uid, sid)
    try:
        return [l.strip() for l in ids.read_text(encoding="ascii").splitlines() if ID_RE.match(l.strip())]
    except OSError:
        return []


def meta(uid, sid):
    _i, m = _paths(uid, sid)
    try:
        return json.loads(m.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


CUT_HOLD_S = 86400


def accept(uid, sid, ids, dry=False, playable=None, cut=False):
    """Apply the read guard. -> (accepted, note). A read under ACCEPT_RATIO of the last accepted count is held back
    until a later read returns the same songs again (the Gym rule of sync.ps1, per source; 1 Jan 2027: the same songs, where
    it was the same number of any songs).
    cut (1 Jan 2027): the read ended with an error after these songs. When it misses a song the last accepted one had, it is
    held back for CUT_HOLD_S, as YouTube can stop at the same place for hours; a whole read in between ends the wait.
    13 Dec 2026 (roadmap item 21, bug 1): "count" is the number of songs a listener can play (`playable`, private and
    deleted placeholders left out), the one number every card shows; "count_all" keeps the full read. The membership
    file still holds every id, placeholders included, so a hidden video never looks removed."""
    if not ids:
        return False, "empty read; membership kept"
    old = membership(uid, sid)
    m = meta(uid, sid)
    missing = len(set(old) - set(ids)) if cut else 0
    short = len(ids) < int(ACCEPT_RATIO * len(old))
    if old and (short or missing):
        key, held = hashlib.sha256("\n".join(sorted(ids)).encode("ascii", "replace")).hexdigest()[:16], m.get("held") or {}
        if held.get("songs") != key:
            held = m["held"] = {"songs": key, "at": int(time.time())}
            if not dry:
                _write(uid, sid, None, m)
            if not missing:
                return False, "read of %d is under %d%% of the accepted %d; held back until it repeats" % (len(ids), ACCEPT_RATIO * 100, len(old))
        if missing and time.time() - held["at"] < CUT_HOLD_S:
            return False, "the read stopped with an error after %d songs, without %d of the accepted %d; held back" % (len(ids), missing, len(old))
        note = "short read of %d repeated; accepted" % len(ids)
    else:
        note = "accepted %d ids (was %d)" % (len(ids), len(old))
    m.pop("held", None)
    m.pop("short_count", None)                         # before 1 Jan 2027
    m.pop("problem", None)
    m.update(accepted=int(time.time()), count=len(ids) if playable is None else int(playable), count_all=len(ids))
    m.setdefault("first_accepted", m["accepted"])      # 21 Nov 2026: the listener's start, for the first-days ramp
    if not dry:
        _write(uid, sid, ids, m)
    return True, note


def _write(uid, sid, ids, m):
    p_ids, p_meta = _paths(uid, sid)
    p_ids.parent.mkdir(parents=True, exist_ok=True)
    if ids is not None:
        tmp = p_ids.with_suffix(".ids.tmp")
        tmp.write_text("\n".join(ids) + "\n", encoding="ascii")
        replace_retry(tmp, p_ids)
    tmp = p_meta.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(m), encoding="utf-8")
    replace_retry(tmp, p_meta)


def note_problem(uid, sid, why, dry=False):
    """23 Dec 2026 (roadmap 52): keep why a read failed ("problem" in the source's meta), so the playlist's card can say it
    instead of "waiting" for good. The next accepted read clears it (accept)."""
    if dry:
        return
    m = meta(uid, sid)
    m["problem"] = {"at": int(time.time()), "why": re.sub(r"\b[A-Z]{2}[A-Za-z0-9_-]{10,}", "(playlist)", str(why or ""))[:200]}   # links stay in users.secrets.json
    try:
        _write(uid, sid, None, m)
    except OSError:
        pass


HIDDEN = "YouTube doesn't show this playlist to others."
WHERE_UNLISTED = "In YouTube Music, open the playlist, press Edit, then the arrow under its name."   # Google's own help, 25 Dec 2026


def is_hidden(why):
    """True when yt-dlp's words say that YouTube keeps this playlist to its owner (or that it's gone), not that a read failed."""
    low = str(why or "").lower()
    return not ytwait.is_bot_check(why) and any(w in low for w in ("does not exist", "private", "unviewable"))


def problem_text(why):
    """A failed read in plain words, for the person whose playlist it is."""
    w = str(why or "")
    low = w.lower()
    if low.startswith("deezer "):                  # playlist_sync's own reasons are plain already
        return w
    if ytwait.is_bot_check(w):
        return "YouTube is refusing this server right now. It's tried again by itself."
    if is_hidden(w):
        return HIDDEN + " Set it to Unlisted or Public in YouTube Music, and it's read within a few minutes."
    if low.startswith("no ids") and "error" not in low:
        return "The playlist is empty so far. It's read again every few minutes."
    return "The last read failed. It's tried again every few minutes."


def refresh(uid, dry=False, log=print):
    """Read and accept every source of one user that goes by its accepted reads (own_sources).
    -> {source id: (accepted, playable ids, note)}."""
    out = {}
    for src in own_sources(uid):
        sid = src.get("id")
        obj = source_obj(uid, src)
        if obj is None:
            out[sid] = (False, [], "no link or unknown platform"); log("  %s/%s: no link or unknown platform" % (uid, sid)); continue
        all_ids, playable, why = obj.read()
        cut = {"cut": True} if getattr(obj, "cut_short", False) else {}
        ok, note = accept(uid, sid, all_ids, dry=dry, playable=len(playable), **cut) if all_ids else (False, why)
        if not all_ids:
            note_problem(uid, sid, why, dry=dry)
        out[sid] = (ok, playable, note)
        log("  %s/%s: %s" % (uid, sid, note))
    return out


# ------------------------------------------------------------------------------------------------- references
def _discovery_refs(uid):
    """Video ids a user's Discovery still holds: planned, on trial, or kept (judged keeps live in the shared store
    without being in any playlist, so they must count, or a prune would remove them)."""
    p = users.state_dir(uid) / "discovery" / "state.json"
    try:
        tracks = json.loads(p.read_text(encoding="utf-8")).get("tracks") or {}
    except (OSError, ValueError):
        return set()
    return {v for v, t in tracks.items() if (t or {}).get("status") in ("planned", "trial", "kept")}


def refs(include_owner_sources=True):
    """{video id: set of (uid, reason)} over EVERY registered user, enabled or not and whatever the multi-user switch
    says: accepted memberships plus Discovery holds. Turning multi-user off or disabling someone must never make their
    songs look removed; their last membership stays frozen until the owner deletes the user from users.json.
    With include_owner_sources=False the owner's main and Gym memberships are left out (prune-removed.py reads those live);
    the owner's extras stay in (25 Nov 2026), so their songs count as the owner's and are never prune candidates."""
    out = {}
    for u in users._records():
        uid = u["uid"]
        for src in u.get("sources", []):
            if not include_owner_sources and not managed(uid, src):
                continue
            for v in membership(uid, src["id"]):
                out.setdefault(v, set()).add((uid, src["id"]))
        for v in _discovery_refs(uid):
            out.setdefault(v, set()).add((uid, "discovery"))
    return out


def stale_sources(skip_owner=True):
    """[(uid, source id, hours since accepted or None)] for enabled sources whose membership is not fresh enough to
    trust for a prune. The owner's main and Gym are skipped by default because prune-removed.py reads them live; the
    owner's extras are checked like anyone's (25 Nov 2026)."""
    bad = []
    for u in users.all():
        for src in u.get("sources", []):
            if skip_owner and not managed(u["uid"], src):
                continue
            t = meta(u["uid"], src["id"]).get("accepted")
            if not t and not users.source_url(u["uid"], src["id"]):
                continue                   # an empty slot: no link and never read, so no song can be missing because of it
            age = (time.time() - t) / 3600 if t else None
            if age is None or age > STALE_HOURS:
                bad.append((u["uid"], src["id"], age))
    return bad


# ------------------------------------------------------------------------------------------ talk sources (PL-03)
# 25 Nov 2026 (docs/designs/talk-vs-music.md, "Source signal", eng review Section 1 #2): a source marked "kind": "talk" in
# users.json holds podcasts or essay videos. A file it holds is talk only when no other user holds it. This is the one copy
# of that rule: mixlist.stems() (the live set) and the nightly classifier both call talk_held(). Read-only; numpy-free.
OWNER_MAIN_IDS = sonopaths.MUSIC / "playlist-ids.txt"       # prune-removed.py's last accepted read of the owner's main list
OWNER_GYM_IDS = sonopaths.MUSIC / "gym-playlist-ids.txt"    # sync.ps1's last accepted read of the owner's Gym list
# 26 Nov 2026: OWNER_MAIN_IDS only exists after a prune-removed.py run, so the owner's own folder counts too: every song the
# owner holds (main, Gym, extras) is <id>.mp3 in FULL PLAYLIST V2; songs only listeners hold are in _store.
OWNER_LIBRARY = STORE


def is_talk(src):
    return isinstance(src, dict) and src.get("kind") == "talk"


def talk_sources():
    """[(uid, source)] of every registered user's sources marked "kind": "talk" (enabled or not, like refs())."""
    return [(u["uid"], s) for u in users._records() for s in u.get("sources", []) if is_talk(s)]


def _id_file(path):
    try:
        text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return []
    return [l.strip() for l in text.splitlines() if ID_RE.match(l.strip())]


def _mp3_ids(folder):
    try:
        with os.scandir(folder) as it:
            return [e.name[:-4] for e in it if e.name.endswith(".mp3") and ID_RE.match(e.name[:-4])]
    except OSError:
        return []


def holdings():
    """{video id: set of uids holding it}: refs() (accepted memberships and Discovery holds) plus the owner's main and Gym
    lists, which sync.ps1 and prune-removed.py read instead of this module (design "Holdings"), plus every song in the
    owner's own folder (OWNER_LIBRARY)."""
    out = {}
    for v, rs in refs().items():
        out.setdefault(v, set()).update(uid for uid, _why in rs)
    for v in _id_file(OWNER_MAIN_IDS) + _id_file(OWNER_GYM_IDS) + _mp3_ids(OWNER_LIBRARY):
        out.setdefault(v, set()).add(users.OWNER_UID)
    return out


def talk_held(uid=None):
    """Video ids (= file stems) in a user's marked talk sources that no other user holds: {uid: set} for everyone, or the
    set for one uid. Empty when no source is marked."""
    marked = talk_sources()
    if not marked:
        return {} if uid is None else set()
    hold = holdings()
    out = {}
    for u, src in marked:
        for v in membership(u, src["id"]):
            if hold.get(v, set()) <= {u}:
                out.setdefault(u, set()).add(v)
    return out if uid is None else out.get(uid, set())


def talk_inputs():
    """The files talk_held() reads, for callers that cache on file signatures (mixlist.stems()). [] when nothing is marked."""
    if not talk_sources():
        return []
    paths = [OWNER_MAIN_IDS, OWNER_GYM_IDS, OWNER_LIBRARY]      # a folder's mtime changes when a file is added or removed
    for u in users._records():
        for src in u.get("sources", []):
            paths.append(_paths(u["uid"], src["id"])[0])
        paths.append(users.state_dir(u["uid"]) / "discovery" / "state.json")
    return paths


# -------------------------------------------------------------------------------------------- non-owner sync
def _have():
    have = set()
    try:
        for line in ARCHIVE.read_text(encoding="ascii", errors="replace").splitlines():
            p = line.split(" ")
            if len(p) >= 2:
                have.add(p[1].strip())
    except OSError:
        pass
    return have


# 13 Dec 2026 (roadmap item 21, bug 1): on the original server the owner's main and Gym are read by sync.ps1, not through
# the read guard, so they had no count and the listener page showed 0. sync.ps1 writes this file after every read (elsewhere
# each playlist's count is in its own .meta.json, roadmap 73):
#   {"main": {"read": unix time, "count": playable songs, "downloaded": of those, in the archive}, "gym": {...}}
# A role that was never read is missing, and the page says "not read yet" instead of 0.
OWNER_COUNTS = sonopaths.MUSIC / "owner-playlist-counts.json"


def save_owner_counts(reads, have, path=None):
    """reads: {role: playable ids of a successful read}; have: ids in the archive. Merges into OWNER_COUNTS (a role that
    was not read this run keeps its last numbers). Returns the merged dict."""
    path = Path(path or OWNER_COUNTS)
    out = owner_counts(path)
    now = int(time.time())
    for role, ids in reads.items():
        ids = [i for i in dict.fromkeys(ids) if ID_RE.match(i)]
        if ids:
            out[role] = {"read": now, "count": len(ids), "downloaded": sum(1 for i in ids if i in have)}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(out), encoding="utf-8")
    replace_retry(tmp, path)
    return out


def owner_counts(path=None):
    """{role: {"read", "count", "downloaded"}} from the main sync's last reads; {} when it never ran."""
    try:
        d = json.loads(Path(path or OWNER_COUNTS).read_text(encoding="utf-8-sig"))   # sync.ps1 writes a BOM
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in d.items() if isinstance(v, dict) and isinstance(v.get("count"), int)} if isinstance(d, dict) else {}


def _on_disk(vid):
    """True when the song already exists in either store or in any user's trial folder (never a second copy)."""
    if any((d / (vid + ".mp3")).exists() for d in STORES):
        return True
    for u in users.all():
        if (users.trial_dir(u["uid"]) / (vid + ".mp3")).exists():
            return True
    return False


_NAMES = {}              # folder -> (its change time, when it was listed, the .mp3 names in it)
NAMES_TTL = 60           # a listing is trusted this long at most, for disks whose folders keep no change time


def _names(folder):
    """The .mp3 file names in one folder, listed once and kept until the folder changes. 22 Dec 2026 (roadmap 69): Home asked
    the disk about every song on its own, twice, which took 9.6 s for 2,700 songs where one look costs 1 ms."""
    folder = Path(folder)
    try:
        changed = os.stat(folder).st_mtime_ns
        now = time.time()
        hit = _NAMES.get(folder)
        # listed within 2 s of the folder's last change: another song may have landed in the same clock tick, so list again
        if hit and hit[0] == changed and now - hit[1] < NAMES_TTL and hit[1] - changed / 1e9 > 2:
            return hit[2]
        with os.scandir(folder) as it:
            names = frozenset(e.name for e in it if e.name.endswith(".mp3"))
    except OSError:
        return frozenset()
    _NAMES[folder] = (changed, now, names)
    return names


def count_on_disk(vids):
    """How many of these songs exist in either store or in any user's trial folder: _on_disk for a whole list at once, for
    pages. A download still asks _on_disk about its one song."""
    want = {v + ".mp3" for v in vids}
    for d in [*STORES, *(users.trial_dir(u["uid"]) for u in users.all())]:
        if not want:
            break
        want -= _names(d)
    return len(set(vids)) - len(want)


def _lock(vid):
    ID_LOCK_DIR.mkdir(parents=True, exist_ok=True)
    p = ID_LOCK_DIR / (vid + ".lock")
    try:
        if p.exists() and time.time() - p.stat().st_mtime > ID_LOCK_TTL:
            p.unlink()
        fd = os.open(str(p), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except OSError:
        return None
    os.write(fd, str(os.getpid()).encode("ascii")); os.close(fd)
    return p


def _next_user(state_file, multi=True):
    """Round robin over the enabled non-owner users, one per wrapper run (plan 5.6). The owner joins the rotation only
    while they have extra playlists (25 Nov 2026); with none, the rotation is exactly as before. With multi-user off
    (multi=False) only the owner's extra playlists are read (21 Dec 2026, onboarding testing B: a single-user install's
    second playlist used to never download)."""
    others = [u["uid"] for u in users.all() if (u["uid"] != users.OWNER_UID and multi) or
              (u["uid"] == users.OWNER_UID and owner_extras())]
    if not others:
        return None
    try:
        last = json.loads(state_file.read_text(encoding="utf-8")).get("last")
    except (OSError, ValueError):
        last = None
    i = (others.index(last) + 1) % len(others) if last in others else 0
    return others[i]


def sync(dry=False, log=print, budget_s=SYNC_BUDGET_S):
    rr = SOURCES_DIR / "round-robin.json"
    uid = _next_user(rr, users.multiuser())        # multi-user off: only the owner's extra playlists
    if uid is None:
        return 0
    t0 = time.time()
    log("sources sync: %s%s" % (uid, " (dry run)" if dry else ""))
    # 22 Nov 2026 (multi-user readiness): move the cursor BEFORE reading. It was written after refresh(), so a listener whose
    # reads outlast the wrapper's 180 s limit (the step is killed) was picked again on every run, and nobody after them in
    # the rotation was ever read again.
    if not dry:
        rr.parent.mkdir(parents=True, exist_ok=True)
        rr.write_text(json.dumps({"last": uid, "t": int(time.time())}), encoding="utf-8")
    res = refresh(uid, dry=dry, log=log)
    owner = uid == users.OWNER_UID
    cap = users.get(uid)["budgets"].get("downloads_per_run") or (OWNER_EXTRA_PER_RUN if owner else 0)
    ramp_note = None
    if not owner:                                   # the first-days ramp is for new listeners
        cap, ramp_note = ramp_cap(uid, cap)
    if ramp_note:
        log("  " + ramp_note)
    max_songs = users.get(uid)["budgets"].get("max_songs")
    have = _have()
    wanted = []
    for sid, (ok, playable, _n) in res.items():
        ids = playable if ok else []
        wanted += [v for v in ids if v not in wanted]
    mine = {v for sid in res for v in membership(uid, sid)}
    if max_songs and len(mine) > max_songs:
        log("  %s holds %d songs, over the budget of %d; no new downloads" % (uid, len(mine), max_songs)); return 0
    fails_p = SOURCES_DIR / users.dir(uid).name / "fails.json"
    try:
        fails = json.loads(fails_p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        fails = {}
    if not dry and ytwait.second_chance(uid, fails, GIVE_UP_AFTER):
        log("  songs given up on earlier get one more try")
    if owner:
        _promote(wanted, dry=dry, log=log)
    # 23 Nov 2026: ids given up after GIVE_UP_AFTER failures leave BEFORE the cap. They used to be skipped inside the loop,
    # after taking a slot, so 3 "Video unavailable" ids cost u2 3 of their 6 downloads on every run (task-out.txt, 21 to
    # 22 Nov: "3 new to fetch ... downloaded 0 of 3"); enough of them at the top of a list would have stopped it for good.
    missing = [v for v in wanted if v not in have and not _on_disk(v)]
    given_up = sum(1 for v in missing if fails.get(v, 0) >= GIVE_UP_AFTER)
    todo = [v for v in missing if fails.get(v, 0) < GIVE_UP_AFTER][:cap]
    log("  %d wanted, %d new to fetch this run (cap %d)%s" % (len(wanted), len(todo), cap,
        "; %d given up after %d failed tries" % (given_up, GIVE_UP_AFTER) if given_up else ""))
    floor = space_floor_gb()               # None (off) unless users.json sets "min_free_gb"

    def _space_left():
        try:
            return free_gb()
        except OSError:
            return None                    # drive not readable: treated as below the floor (fail closed)

    held = 0
    if floor is not None and dry and todo:
        f = _space_left()
        if f is None or f < floor:
            log("  would hold back %d download(s): %s free, floor %g GB (users.json min_free_gb)" % (
                len(todo), "unknown" if f is None else "%.1f GB" % f, floor))
    got = 0
    for i, v in enumerate(todo):
        if dry or time.time() - t0 > budget_s:
            continue
        if floor is not None:
            f = _space_left()
            if f is None or f < floor:
                held = len(todo) - i
                log("  held back %d download(s): the library drive has %s free, under the floor of %g GB "
                    "(users.json min_free_gb)" % (held, "unknown space" if f is None else "%.1f GB" % f, floor))
                break
        lk = _lock(v)
        if lk is None:
            log("  %s: another task holds it; next run" % v); continue
        try:
            obj = YouTubePlaylist("", cookies=owner)    # downloads by id; the owner's cookies only for the owner's extras
            dest = users.store_dir(uid)                  # library\_store for anyone but the owner (FULL PLAYLIST V2)
            dest.mkdir(parents=True, exist_ok=True)
            ok, err = obj.download(v, dest, timeout=max(30, int(budget_s - (time.time() - t0))))
            if ok:
                got += 1; fails.pop(v, None)
            elif ytwait.is_waiting(err):             # about the connection, not this song: no try used, and no more asking now
                log("  YouTube wants this connection to sign in; downloads wait (%s)" % ytwait.WAITING)
                break
            else:
                fails[v] = fails.get(v, 0) + 1; log("  %s failed: %s" % (v, err[:120]))
        finally:
            try:
                lk.unlink()
            except OSError:
                pass
    if not dry:
        fails_p.parent.mkdir(parents=True, exist_ok=True)
        fails_p.write_text(json.dumps(fails), encoding="utf-8")
    if floor is not None and not dry:      # only while the floor is on; feedhealth.py reads it (row "users:space")
        f = _space_left()
        try:
            SPACE_STATUS.parent.mkdir(parents=True, exist_ok=True)
            SPACE_STATUS.write_text(json.dumps({"t": int(time.time()), "uid": uid, "floor_gb": floor,
                                                "free_gb": None if f is None else round(f, 1), "held": held}),
                                    encoding="utf-8")
        except OSError:
            pass
    log("  downloaded %d of %d" % (got, len(todo)))
    if (owner or users.get(uid).get("delivery") == "files") and not dry:
        for src in own_sources(uid):
            write_mirror(uid, src, membership(uid, src["id"]), log=log)
    return 0


def _promote(ids, dry=False, log=print):
    """The owner's extras, like sync.ps1 for the main playlist: a song another listener downloaded first sits in
    library\\_store; once the owner holds it, it moves (with its sidecars) into FULL PLAYLIST V2. Navidrome keeps its id,
    plays and stars across a move (verified on 0.64.2). Moves only, never deletes; skips an id another task has locked."""
    for v in ids:
        if not (OTHER_STORE / (v + ".mp3")).exists() or (STORE / (v + ".mp3")).exists():
            continue
        if dry:
            log("  would move %s from the shared store into %s" % (v, sonopaths.MAIN_NAME)); continue
        lk = _lock(v)
        if lk is None:
            continue
        try:
            for f in list(OTHER_STORE.glob(v + ".*")):
                if not (STORE / f.name).exists():      # never overwrite a file already in the owner's folder
                    f.replace(STORE / f.name)
            log("  moved %s from the shared store into %s (now in the owner's playlist)" % (v, sonopaths.MAIN_NAME))
        except OSError as e:
            log("  could not move %s from the shared store: %s" % (v, e))
        finally:
            try:
                lk.unlink()
            except OSError:
                pass


def _rel_on_disk(vid):
    """Library-relative path of a song (the stores first, then any trial folder), or None when it is not downloaded."""
    for d in STORES:
        if (d / (vid + ".mp3")).exists():
            return "%s/%s.mp3" % (d.name, vid)
    for u in users._records():
        p = users.trial_dir(u["uid"]) / (vid + ".mp3")
        if p.exists():
            return p.relative_to(sonopaths.LIB).as_posix()
    return None


def _mirror_base(uid, name):
    name = re.sub(r'[\\/:*?"<>|]', "_", str(name))
    if uid == users.OWNER_UID and not name.lower().startswith("youtube - "):
        name = "YouTube - " + name
    name = name.rstrip(" .") or "_"
    reserved = {"CON", "PRN", "AUX", "NUL"} | {"COM%d" % n for n in range(1, 10)} | {"LPT%d" % n for n in range(1, 10)}
    if name.split(".", 1)[0].upper() in reserved:
        name = "_" + name
    return name


def _list_dir(uid):
    """The folder of a user's list files: the library root for the owner (list_name), else library/_playlists/<uid>."""
    return sonopaths.LIB if uid == users.OWNER_UID else sonopaths.LIB / "_playlists" / users.dir(uid).name


def mirror_name(uid, name, source_id=None):
    """The list file's name (no extension) for a source name. 25 Nov 2026: the owner's extras are list files in the library
    root, next to FULL PLAYLIST V2.m3u8 and the Daily mixes (the owner's library ignores _playlists); the "YouTube - "
    prefix keeps them apart from the files other scripts write there. When two configured sources normalize to the same
    Windows filename, their filenames get a stable source-id suffix."""
    name = str(name)
    base = _mirror_base(uid, name)
    if source_id is None:
        return base
    key = base.rstrip(" .").casefold()
    collides = False
    # BUG-09 (7 Dec 2026): only a source listed AFTER a same-named one gets the suffix, so adding a new source never renames
    # the list file of one that already exists (which would leave its old .m3u8 behind as a duplicate playlist).
    for other in users.get(uid).get("sources", []):
        if str(other.get("id")) == str(source_id):
            break
        other_name = other.get("name") or ("YouTube - %s" % other["id"])
        if _mirror_base(uid, other_name).rstrip(" .").casefold() == key:
            collides = True
            break
    suffix = hashlib.sha256((str(uid) + "\0" + str(source_id) + "\0" + name).encode("utf-8")).hexdigest()[:8]
    own = base + " ~" + suffix
    # 1 Jan 2027: a list that got the suffix keeps it when the source before it is removed. Without it, this source wrote its
    # songs into the removed one's playlist, which was promised to stay as it is.
    return own if collides or (_list_dir(uid) / (own + ".m3u8")).exists() else base


def list_name(uid, src):
    """The name of a source's list file (no extension), and of the playlist in the app. The owner's first playlist keeps the
    list it already has (sonopaths.MAIN_NAME) on an install that made one; everywhere else a list is named after its
    playlist (22 Dec 2026, roadmap 73)."""
    name = src.get("name")
    if uid == users.OWNER_UID and src.get("role") == "main" and (
            by_role() or not name or (sonopaths.LIB / (sonopaths.MAIN_NAME + ".m3u8")).exists()):
        return sonopaths.MAIN_NAME
    return mirror_name(uid, name or ("Gym" if src.get("role") == "gym" else "YouTube - %s" % src["id"]), src["id"])


def owner_lists():
    """The owner's playlist files that exist, first playlist first: where a song's place in "newest first" comes from
    (freshness.py, digest.py). On sync.ps1's server only the main list, as before."""
    if by_role():
        return [p for p in (sonopaths.MAIN_M3U,) if p.exists()]
    paths = [sonopaths.LIB / (list_name(users.OWNER_UID, s) + ".m3u8") for s in users.get(users.OWNER_UID).get("sources", [])]
    return [p for p in dict.fromkeys(paths) if p.exists()]


def write_mirror(uid, src, ids, log=print, force=False):
    """The user's source as their own playlist: library\\_playlists\\<uid>\\<name>.m3u8 in the source's order (plan 5.4; the
    owner's equivalent is playlist.ps1's FULL PLAYLIST V2.m3u8). Same guards as playlist.ps1, in this function: nothing is
    written for an empty list, or when it would shrink by 20% and more than 25 tracks. nd_admin.py claim gives it to them.
    The owner's go to the library root instead (list_name), listing only songs in the owner's folders. force: write even a
    much shorter list."""
    name = list_name(uid, src)
    owner = uid == users.OWNER_UID
    if owner:
        prefix, target = "", _list_dir(uid) / (name + ".m3u8")
    else:
        prefix, target = "../../", _list_dir(uid) / (name + ".m3u8")
    lines = {}
    for v in ids:
        rel = _rel_on_disk(v)
        if owner and rel and not rel.startswith(users.OWNER_FOLDERS):
            rel = None                     # _store and listener trials are outside the owner's library
        if rel:
            lines[prefix + rel] = True
    if not lines:
        log("  mirror %s/%s: STOP, no downloaded songs; left unchanged" % (uid, src["id"])); return False
    old = []
    if target.exists():
        old = [l for l in target.read_text(encoding="utf-8-sig").splitlines() if l and not l.startswith("#")]
    if old and not force and len(lines) < int(len(old) * 0.8) and len(old) - len(lines) > 25:
        log("  mirror %s/%s: STOP, %d tracks would replace %d; left unchanged" % (uid, src["id"], len(lines), len(old))); return False
    text = "#EXTM3U\n#PLAYLIST:" + name + "\n" + "\n".join(lines) + "\n"
    if target.exists() and target.read_text(encoding="utf-8") == text:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    replace_retry(tmp, target)
    log("  mirror %s/%s: %d tracks" % (uid, src["id"], len(lines)))
    return True


# ------------------------------------------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["status", "refresh", "sync", "refs", "owner-roles"])
    ap.add_argument("--uid")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "owner-roles":            # read by sync.ps1, playlist.ps1 and prune-removed.py (D:\\Music)
        print("roles: " + " ".join(owner_sync_roles()))
        return 0
    if a.cmd == "sync":
        return sync(dry=a.dry_run)
    if a.cmd == "refresh":
        if not a.uid:
            print("--uid is required"); return 2
        refresh(a.uid, dry=a.dry_run); return 0
    if a.cmd == "refs":
        r = refs()
        multi = sum(1 for v in r.values() if len({u for u, _ in v}) > 1)
        print("%d referenced video ids; %d referenced by more than one user; stale non-owner sources: %s" % (
            len(r), multi, stale_sources() or "none"))
        return 0
    print("multi-user: %s | sources dir %s" % ("on" if users.multiuser() else "off", SOURCES_DIR))
    for u in users.all():
        for src in u.get("sources", []):
            m = meta(u["uid"], src["id"])
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(m["accepted"])) if m.get("accepted") else "never"
            print("  %-4s %-8s %-8s link %-3s cookies %-3s accepted %s (%s ids)" % (
                u["uid"], src.get("platform"), src["id"], "yes" if users.source_url(u["uid"], src["id"]) else "NO",
                "yes" if (src.get("cookies") and u["uid"] == users.OWNER_UID) else "no", when, m.get("count", 0)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
