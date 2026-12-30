r"""ndread (21 Nov 2026, review item 4): read Navidrome's database safely, without each script copying the whole file.

    from sonomill.core import ndread
    con = ndread.connect()                 # read-only connection to a consistent snapshot no older than 5 minutes
    con = ndread.connect(max_age=0)        # force a fresh snapshot (e.g. right after a write you want to see)
    path = ndread.snapshot_path()          # the snapshot file itself, for code that wants its own sqlite3.connect(..., mode=ro)

How: dbsnap.snapshot() (SQLite backup API, fails closed) writes a private temp file, which then atomically replaces the shared
snapshot in %LOCALAPPDATA%\sonomill\nd-snapshot.db. Concurrent scripts therefore never see a half-written copy. If the shared file
cannot be replaced because another process still has it open (Windows), this process keeps its private copy instead (correct, just
not shared). Connections are opened read-only (mode=ro), so a bug can never write to the snapshot, let alone to the live DB.

22 Nov 2026 (NEXT10 item 1, OPS-09): those private copies were never deleted. With a long-running reader holding the shared file
(the dashboard checks every 60 s with max_age=0), 1,079 copies (27.7 GB) piled up on C: from 21 Nov 04:27. Now each process
deletes its own earlier private copies before making a new one and at exit, and sweep() removes any process's leftover copy
older than SWEEP_AGE that nobody has open (Windows refuses to delete an open file, so a copy in use is never touched).

30 Dec 2026 (server check of 0.5.0): the dashboard reads from many threads at once. Two of them could delete the same old copy, and
the second one's read then failed with "ValueError: list.remove(x)" (the check that keeps listeners apart, 9 times in a day); and
each thread made its own copy, 45 of them right after a restart. Now one thread makes a copy and the others use it.
  python ndread.py sweep            dry run: how many leaked copies, how many MB
  python ndread.py sweep --apply    delete them (never nd-snapshot.db)
"""
import atexit, os, re, sqlite3, sys, tempfile, threading, time
from datetime import datetime
from pathlib import Path

from sonomill.core import dbsnap  # (puts the app folder, where sonopaths.py lives, on the import path)
import sonopaths

CACHE_DIR = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "sonomill"
SHARED = CACHE_DIR / "nd-snapshot.db"
DEFAULT_MAX_AGE = 300
SWEEP_AGE = 600          # a private copy older than this that no process has open is garbage
SWEEP_EVERY = 300        # a long-running process sweeps at most this often
_COPY_RE = re.compile(r"nd-[a-z0-9_]{8}\.db(-wal|-shm|-journal)?")     # tempfile.mkstemp(prefix="nd-", suffix=".db") names
_PRIVATE = {}            # this process's own private copies (shared replace failed), deleted once closed: {path: keep until (monotonic)}
_OPENING = {}            # {path: threads that were given this copy and haven't opened it yet}
_GUARD = threading.Lock()                # around those two and every delete of an own copy
_MAKING = threading.Lock()               # one thread makes a snapshot; the others wait for it and use the same one
_LATEST = {"path": None, "began": 0.0}   # this process's newest snapshot and when its copying began (perf_counter)
HELD_S = 60              # a path given out by snapshot_path() stays at least this long: its caller still has to open it
_BUSY = [0.0]            # when the shared snapshot last couldn't be replaced (monotonic)
BUSY_S = 120             # after that, the next ones don't wait 7.5 s again for whoever has it open
_LAST_SWEEP = [0.0]


def _age(p):
    try:
        return time.time() - p.stat().st_mtime
    except OSError:
        return None


def _remove_copy(p):
    """Delete one private copy and its SQLite sidecars. False while some process still has it open (Windows)."""
    try:
        os.remove(p)
    except FileNotFoundError:
        pass
    except OSError:
        return False
    for ext in ("-wal", "-shm", "-journal"):
        try:
            os.remove(str(p) + ext)
        except OSError:
            pass
    return True


def sweep(max_age=SWEEP_AGE, dry_run=False, folder=None):
    """Delete leaked private copies (nd-XXXXXXXX.db plus sidecars, never nd-snapshot.db) older than max_age seconds.
    Returns counts: found, removed, in_use (still open, kept), freed_mb."""
    folder = Path(folder or CACHE_DIR)
    out = {"found": 0, "removed": 0, "in_use": 0, "freed_mb": 0.0, "dry_run": dry_run}
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return out
    names = {e.name for e in entries}
    now, freed = time.time(), 0
    for e in entries:
        m = _COPY_RE.fullmatch(e.name)
        base = e.name[:-len(m.group(1))] if m and m.group(1) else e.name
        if not m or base == SHARED.name or not e.is_file():
            continue
        if m.group(1) and base in names:
            continue                                # a sidecar goes with its database file
        try:
            st = e.stat()
        except OSError:
            continue
        if now - st.st_mtime < max_age:
            continue
        if m.group(1):                              # orphan sidecar (its database is already gone)
            if not dry_run:
                try:
                    os.remove(e.path)
                except OSError:
                    pass
            continue
        out["found"] += 1
        if dry_run:
            freed += st.st_size
        elif _remove_copy(e.path):
            out["removed"] += 1
            freed += st.st_size
        else:
            out["in_use"] += 1
    out["freed_mb"] = round(freed / 1e6, 1)
    return out


def _drop_private(everything=False):
    """Delete this process's private copies that nobody is about to open. One that is still open stays (Windows) for the next time."""
    with _GUARD:
        now = time.monotonic()
        for p, keep_until in list(_PRIVATE.items()):
            if (everything or (now >= keep_until and not _OPENING.get(p))) and _remove_copy(p):
                _PRIVATE.pop(p, None)


def _housekeep():
    """Before a new private copy: drop this process's earlier ones (closed ones go at once) and now and then sweep everyone's."""
    _drop_private()
    if time.time() - _LAST_SWEEP[0] >= SWEEP_EVERY:
        _LAST_SWEEP[0] = time.time()
        try:
            sweep()
        except Exception:
            pass                                    # housekeeping must never stop a read


@atexit.register
def _drop_own_copies():
    _drop_private(everything=True)                  # a copy still open here is left for the next sweep


class NoDatabase(RuntimeError):
    """15 Dec 2026 (roadmap 44d): Navidrome hasn't made its database yet (a new install before Navidrome's first start). Panels
    showed dbsnap's "SQLite backup failed after 3 attempts; refusing an unsafe sidecar copy: unable to open database file"."""


_REFRESHING = threading.Lock()
SMALL_DB = 60_000_000    # copying a database this size takes well under a second
SMALL_MAX_AGE, SMALL_WAIT_S = 45, 1.5


def _refresh_in_background(max_age):
    """21 Dec 2026 (roadmap 69): make a fresh shared snapshot on another thread, one at a time per process."""
    if not _REFRESHING.acquire(blocking=False):
        return None
    def run():
        try:
            snapshot_path(max_age)
        except Exception:
            pass                                    # the next read tries again
        finally:
            _REFRESHING.release()
    t = threading.Thread(target=run, name="ndread-refresh", daemon=True)
    t.start()
    return t


def snapshot_age():
    """Seconds since the shared snapshot was made, None when there is none: for "counted 3 min ago" on a page."""
    return _age(SHARED)


def snapshot_path(max_age=DEFAULT_MAX_AGE, src=None, wait=True):
    """Path of a consistent snapshot of the live navidrome.db no older than max_age seconds.

    wait=False (21 Dec 2026, roadmap 69, for web pages): when the shared snapshot exists but is older than max_age, return
    it at once and refresh it on another thread, so a page never waits on copying the database, or on the up to 7.5 s
    of retries when another reader holds the old snapshot open on Windows. Only a missing snapshot is made right away.
    23 Dec 2026 (fresh-install test): with a small database, such as a new install's, the page's copy is renewed after 45 s,
    and the page gives that 1.5 s, so the first song shows up in "songs in your library" at once and not minutes later."""
    p = _snapshot(max_age, src, wait)
    _given(p, HELD_S)
    return p


def _given(p, hold=0.0):
    """The caller of _snapshot() has opened the file, or takes it along to open it within `hold` seconds."""
    key = str(p)
    with _GUARD:
        n = _OPENING.pop(key, 0) - 1
        if n > 0:
            _OPENING[key] = n
        if key in _PRIVATE:
            _PRIVATE[key] = max(_PRIVATE[key], time.monotonic() + hold if hold else 0.0)


def _take(p):
    """Give a private copy to one more thread: it isn't deleted before that thread calls _given(). None when it is gone."""
    key = str(p)
    with _GUARD:
        if key not in _PRIVATE or not os.path.exists(key):
            return None
        _OPENING[key] = _OPENING.get(key, 0) + 1
        return Path(key)


def _made_already(max_age, asked):
    """A snapshot that is new enough for a read that began at `asked` (perf_counter), or None: this process's newest one when its
    copying began after that (so it holds everything written before the read), or one no older than max_age."""
    age = _age(SHARED)
    if age is not None and age <= max_age:
        return SHARED
    p = _LATEST["path"]
    if p is None:
        return None
    age = _age(Path(p))
    if age is None or not (_LATEST["began"] > asked or age <= min(max_age, SWEEP_AGE / 2)):      # older ones may be swept any moment
        return None
    return SHARED if Path(p) == SHARED else _take(p)


def _snapshot(max_age, src, wait):
    """snapshot_path() without the hold: call _given() with the result once it is open."""
    src = Path(src or sonopaths.NDB)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    age = _age(SHARED)
    small = False
    if not wait and src == sonopaths.NDB:
        try:
            small = src.stat().st_size < SMALL_DB
        except OSError:
            pass
        max_age = min(max_age, SMALL_MAX_AGE) if small else max_age
    if age is not None and age <= max_age and src == sonopaths.NDB:
        return SHARED
    if not wait and age is not None and src == sonopaths.NDB:
        t = _refresh_in_background(max_age)
        if t and small:
            t.join(SMALL_WAIT_S)
        return SHARED
    if not src.exists():
        raise NoDatabase("Navidrome hasn't made its database yet (%s). It appears once Navidrome has started; on a new install "
                         "that takes a minute." % src.name)
    if src != sonopaths.NDB:                        # a test or one-off source: never sweeps the real cache folder, and does not
        fd, tmp = tempfile.mkstemp(prefix="nd-", suffix=".db", dir=str(CACHE_DIR))      # overwrite the shared snapshot
        os.close(fd)
        dbsnap.snapshot(src, tmp)
        return Path(tmp)
    asked = time.perf_counter()
    with _MAKING:
        return _made_already(max_age, asked) or _make()


def _make():
    """Copy the live database and make that the shared snapshot, or keep it as a private copy. Only under _MAKING."""
    _housekeep()
    fd, tmp = tempfile.mkstemp(prefix="nd-", suffix=".db", dir=str(CACHE_DIR))
    os.close(fd)
    began = time.perf_counter()
    dbsnap.snapshot(sonopaths.NDB, tmp)             # raises on failure: never fall back to a raw file copy
    tries = 2 if _BUSY[0] and time.monotonic() - _BUSY[0] < BUSY_S else 6
    for i in range(tries):
        try:
            os.replace(tmp, SHARED)
            _BUSY[0] = 0.0
            _LATEST.update(path=str(SHARED), began=began)
            return SHARED
        except PermissionError:                     # a reader has the old snapshot open
            if i + 1 < tries:
                time.sleep(0.5 * (i + 1))
    _BUSY[0] = time.monotonic()
    with _GUARD:
        _PRIVATE[tmp] = 0.0                         # deleted by the next snapshot or at exit, once closed
        _OPENING[tmp] = 1
    _LATEST.update(path=tmp, began=began)
    return Path(tmp)


def connect(max_age=DEFAULT_MAX_AGE, src=None, row_factory=sqlite3.Row, wait=True):
    """Read-only sqlite3 connection to a recent snapshot (wait: see snapshot_path)."""
    p = _snapshot(max_age, src, wait)
    try:
        con = sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
    finally:
        _given(p)
    if row_factory is not None:
        con.row_factory = row_factory
    return con


_ND_TIME = re.compile(r"^(\d{4}-\d\d-\d\d)[ T](\d\d:\d\d:\d\d)(?:\.\d+)?\s*(Z|[+-]\d\d:?\d\d)?")


def nd_time(s):
    """A time as Navidrome stores it -> unix seconds, None if unreadable. It carries its own offset: "+00:00" or "Z" on some
    installs, the computer's own ("2026-12-22T23:33:00.12-04:00") on others; without one it is UTC. (22 Dec 2026, from the
    fresh-install test: the offset was dropped, so a login showed 4 hours early.)"""
    m = _ND_TIME.match(str(s or "").strip())
    if not m:
        return None
    off = "+0000" if m.group(3) in (None, "Z") else m.group(3).replace(":", "")
    try:
        return datetime.strptime("%s %s %s" % (m.group(1), m.group(2), off), "%Y-%m-%d %H:%M:%S %z").timestamp()
    except (ValueError, OverflowError):
        return None


# ------------------------------------------------------------------- per-user scoping (21 Nov 2026, multi-user slice 2)
# Every read of `scrobbles` or `annotation` names one user (docs/MULTI_USER_PLAN.md 5.5); tools/lint-userid.py checks it.
# uid is a Sonomill user id from users.py; None means this process's user (users.current(): env SONO_UID, else the owner).
def user_id(uid=None, con=None):
    """Navidrome user id for a Sonomill uid (None = the owner)."""
    from sonomill.core import users
    return users.nd_user_id(uid or users.current(), con)


def user_name(uid=None, con=None):
    """Navidrome login name for a Sonomill uid (None = the owner). Do not print it in shared output."""
    from sonomill.core import users
    return users.nd_user_name(uid or users.current(), con)


def plays(con, uid=None, since=None):
    """[(submission_time, media_file_id)] of one user, oldest first; `since` is epoch seconds."""
    sql, args = "select submission_time, media_file_id from scrobbles where user_id = ?", [user_id(uid, con)]
    if since is not None:
        sql += " and submission_time >= ?"; args.append(since)
    return [tuple(r) for r in con.execute(sql + " order by submission_time", args)]


def annotations(con, uid=None):
    """[(item_id, play_count, starred, rating)] media_file annotations of one user."""
    return [tuple(r) for r in con.execute("select item_id, play_count, starred, rating from annotation "
                                          "where item_type = 'media_file' and user_id = ?", (user_id(uid, con),))]


# ------------------------------------------------------------------- per-user libraries (21 Nov 2026, listener isolation)
# The owner's songs are Navidrome library "/music"; every other listener has their own library "/listeners/<uid>" (hard
# links built by listener_library.py). A read of `media_file` that feeds one user's lists, scores or stats names that user's
# library, so no song of one user can reach another's pipeline. tools/lint-userid.py checks it.
OWNER_LIBRARY_PATH = "/music"            # the Docker setup's paths (docker-compose.yml); roots() gives this install's
LISTENER_LIBRARY_ROOT = "/listeners"
ROOTS_TTL = 600
_ROOTS = {}


def roots(con=None, refresh=False):
    """(owner library path, listeners root) as Navidrome itself names them. 21 Dec 2026 (onboarding testing, 3): Navidrome
    run without Docker has no /music or /listeners; its owner library is the folder it was given (library 1) and the
    listeners' libraries live in the music folder's "listeners" folder on the same computer. config.json "navidrome_paths":
    {"music": ..., "listeners": ...} sets both by hand. Navidrome's own library list decides otherwise: a /music library
    means the Docker setup. Anything unreadable keeps the Docker paths (as before)."""
    cfg = (getattr(sonopaths, "CFG", None) or {}).get("navidrome_paths") or {}
    if isinstance(cfg, dict) and cfg.get("music") and cfg.get("listeners"):
        return str(cfg["music"]), str(cfg["listeners"])
    hit = _ROOTS.get("v")
    if hit and not refresh and time.time() - hit[0] < ROOTS_TTL:
        return hit[1]
    v = (OWNER_LIBRARY_PATH, LISTENER_LIBRARY_ROOT)
    try:
        own = con is None
        c = con or connect(row_factory=None, wait=False)
        try:
            paths = [str(r[0]) for r in c.execute("select path from library order by id") if r[0]]
        finally:
            if own:
                c.close()
        if paths and OWNER_LIBRARY_PATH not in paths:
            v = (paths[0], str(sonopaths.MUSIC / "listeners"))
    except Exception:
        pass
    _ROOTS["v"] = (time.time(), v)
    return v


def _slash(p):
    return str(p or "").replace("\\", "/").rstrip("/")


def join(root, *parts):
    """A path under a Navidrome root, written the way that root is (backslashes for a Windows path)."""
    sep = "\\" if ("\\" in str(root) or re.match(r"^[A-Za-z]:", str(root))) else "/"
    return sep.join([str(root).rstrip("/\\")] + [str(x).strip("/\\") for x in parts])


def under(path, root):
    """True when a Navidrome path lies inside root (either slash; letter case ignored for a Windows path)."""
    a, b = _slash(path), _slash(root)
    if re.match(r"^[A-Za-z]:", b):
        a, b = a.lower(), b.lower()
    return bool(b) and a.startswith(b + "/")


def same(a, b):
    a, b = _slash(a), _slash(b)
    return a.lower() == b.lower() if re.match(r"^[A-Za-z]:", b) else a == b


def owner_path(con=None):
    return roots(con)[0]


def listener_path(uid, con=None):
    """Navidrome's path for a listener's own library: /listeners/<uid> with Docker, the host folder without."""
    return join(roots(con)[1], uid)


def library_path(uid=None):
    """Navidrome's path of a Sonomill user's own library (None = this process's user)."""
    from sonomill.core import users
    uid = uid or users.current()
    return owner_path() if uid == users.OWNER_UID else listener_path(uid)


def library_ids(uid=None, con=None):
    """[Navidrome library id] of the user's own library; [-1] (matches nothing: fail closed) when it does not exist yet."""
    own = con is None
    con = con or connect(row_factory=None)
    try:
        ids = [r[0] for r in con.execute("select id from library where path = ?", (library_path(uid),))]
    finally:
        if own:
            con.close()
    return ids or [-1]


def collection_libs(uid=None, con=None):
    """({library id}, {library id}) of the shared collections that reach this user's mixes as "like" and as "played"
    (shared_collections.py, roadmap 48d step 2). Empty on any problem: then only the user's own library counts."""
    like, played = set(), set()
    try:
        from sonomill.core import users
        from sonomill.accounts import shared as sc
        choices = sc.mix_choices(uid or users.current())
        if not choices:
            return like, played
        own = con is None
        con = con or connect(row_factory=None)
        try:
            libs = {r[1]: r[0] for r in con.execute("select id, path from library")}
        finally:
            if own:
                con.close()
        for c, mode in choices:
            lid = libs.get(sc.nd_path(c))
            if lid is not None:
                (like if mode == "like" else played).add(int(lid))
    except Exception:
        return set(), set()
    return like, played


def lib_sql(alias="", uid=None, con=None, own_only=False):
    """(sql, params) restricting media_file rows to the user's own library: ' m.library_id in (?) ', [1].
    17 Dec 2026 (48d step 2): plus the shared collections the admin let into this user's mixes: a "like" collection
    counts whole, a "played" one only for the songs this user played or liked. own_only=True: the own library alone."""
    ids = library_ids(uid, con)
    col = (alias + "." if alias else "") + "library_id"
    own = " %s in (%s) " % (col, ",".join("?" * len(ids))), list(ids)
    if own_only:
        return own
    like, played = collection_libs(uid, con)
    if not like and not played:
        return own
    sql, args = "(" + own[0], list(own[1])
    if like:
        sql += " or %s in (%s)" % (col, ",".join("?" * len(like)))
        args += sorted(like)
    if played:
        me = user_id(uid, con)
        idcol = (alias + "." if alias else "") + "id"
        sql += (" or (%s in (%s) and %s in (select media_file_id from scrobbles where user_id = ? union select item_id "
                "from annotation where item_type = 'media_file' and user_id = ? and (play_count > 0 or starred = 1)))"
                % (col, ",".join("?" * len(played)), idcol))
        args += sorted(played) + [me, me]
    return " " + sql + ") ", args


def song_count():
    """(songs, libraries they are in): everything Navidrome has and whose file is there, everyone's libraries together."""
    con = connect(row_factory=None)
    try:
        return tuple(con.execute("select count(*), count(distinct library_id) from media_file where missing = 0").fetchone())
    finally:
        con.close()


def collection_played_paths(uid=None, con=None):
    """{"/listeners/_shared/<slug>/<file>"} of the shared-collection songs this user played or liked, for Daily Mixes."""
    like, played = collection_libs(uid, con)
    if not played:
        return set()
    own = con is None
    con = con or connect(row_factory=None)
    try:
        me = user_id(uid, con)
        base = {r[0]: r[1] for r in con.execute("select id, path from library")}
        q = ("select library_id, path from media_file where library_id in (%s) and id in (select media_file_id from "
             "scrobbles where user_id = ? union select item_id from annotation where item_type = 'media_file' and "
             "user_id = ? and (play_count > 0 or starred = 1))" % ",".join("?" * len(played)))
        out = set()
        for lid, path in con.execute(q, sorted(played) + [me, me]):
            path = str(path).replace("\\", "/")
            root = _slash(base.get(lid, ""))                    # either slash: Navidrome without Docker has host paths
            out.add(path if path.startswith(root + "/") else root + "/" + path.lstrip("/"))
        return out
    finally:
        if own:
            con.close()


if __name__ == "__main__":
    if sys.argv[1:2] == ["sweep"]:
        print(sweep(dry_run="--apply" not in sys.argv[2:]))
        sys.exit(0)
    t = time.time(); c = connect(max_age=0)
    # all-libraries: snapshot self-test count
    n = c.execute("select count(*) from media_file").fetchone()[0]
    print("snapshot %s: %d songs, %.1f s" % (snapshot_path(), n, time.time() - t))
