r"""listener_library.py (21 Nov 2026): give every listener except the owner a Navidrome library of their own, so nothing of
one person's music shows up for another: songs, artists, albums, genres, years, folders, playlists and play data.

Why: Navidrome 0.64 shows a user everything in the libraries they are granted, and before this every listener shared the
owner's one library (/music = D:\Music\library). Navidrome cannot hide folders inside a library, and libraries cannot nest,
so each listener gets D:\Music\listeners\<uid>\ (mounted read-only at /listeners in docker-compose.yml) as library
"<uid>", and only that library is granted to them. Tested on a throwaway Navidrome 0.64.2 the same day.

The download pipeline is unchanged: a listener's songs still download into library\_store (or sit in FULL PLAYLIST V2 when
the owner has them too) and their lists are still written to library\_playlists\<uid>\. This script mirrors that into their
library:
  - every song a list names is HARD-LINKED into listeners\<uid>\songs\ when both paths share a filesystem, with a
    staged copy fallback across filesystem boundaries; the library-relative folder tree and lyrics sidecars are kept;
  - every list is copied to listeners\<uid>\_playlists\<uid>\ with its paths pointing at those links, so nd_admin.py claim
    still hands it to the user (it matches _playlists/<uid>/ in the path).
library\.ndignore lists _store, _trials and _playlists, so the owner's library never indexes a listener's songs, trials
or lists (verified on 0.64.2: a root .ndignore with folder names skips those folders).
A link that no longer points at the library file (a tag writer replaced the file) is re-linked. Songs no list names any
more are only counted, never deleted.

Every script that reads Navidrome's song table names the user's own library (ndread.lib_sql), checked by tools/lint-userid.py,
so the brain, curator, Discovery, radio and song identity of one person never see another person's songs or plays.

    python listener_library.py sync [--apply] [--uid u2]      mirror lists and songs (dry run by default)
    python listener_library.py setup <uid> [--apply]          create library <uid> in Navidrome and grant the user only it
    python listener_library.py check                          isolation audit (read-only); exit 1 when something leaks
    python listener_library.py status                         what each listener's library holds
"""
import sonomill.accounts  # noqa: F401,E402  (puts the app folder on the import path)
import argparse, errno, json, os, shutil, sys, tempfile
from pathlib import Path
import sonopaths
from sonomill.core import users
from sonomill.core.durable import replace_retry  # noqa: E402

LISTENERS = sonopaths.MUSIC / "listeners"     # host side of the /listeners mount
CONTAINER_ROOT = "/listeners"
SIDECARS = (".lrc", ".elrc", ".txt", ".ttml", ".yaml", ".yml", ".srt")   # ND_LYRICSPRIORITY in docker-compose.yml
LISTS = (".m3u8", ".m3u", ".nsp")
IGNORED = ("_store", "_trials", "_playlists")  # library folders that hold only listeners' things: never in the owner's library
NDIGNORE = sonopaths.LIB / ".ndignore"


def others():
    return [u for u in users.all() if u.get("uid") != users.OWNER_UID and u.get("enabled", True)]


def registered():
    """Every listener in users.json, enabled or not and whatever the multi-user switch says (22 Nov 2026, multi-user
    readiness). A paused or disabled listener keeps their Navidrome account and can still sign in, so check() audits them
    too; sync() still serves only others()."""
    return [u for u in users._records() if u.get("uid") != users.OWNER_UID]


def _same(a, b):
    try:
        if os.path.samefile(a, b):
            return True
    except OSError:
        pass
    try:
        left, right = os.stat(a), os.stat(b)
        left_mtime = getattr(left, "st_mtime_ns", int(left.st_mtime * 1_000_000_000))
        right_mtime = getattr(right, "st_mtime_ns", int(right.st_mtime * 1_000_000_000))
        return left.st_size == right.st_size and left_mtime == right_mtime
    except OSError:
        return False


def _shared_roots(uid):
    """{mirror folder (resolved): slug} of the shared collections this listener is in and whose songs may reach their
    mixes (shared_collections.mix_choices). {} on any problem: such lines are then dropped like any outside path."""
    try:
        from sonomill.accounts import shared as sc
        return {sc.folder(c).resolve(): c["slug"] for c, _m in sc.mix_choices(uid)}
    except Exception:
        return {}


def _shared_line(src, shared):
    """The list line for a song inside one of those mirrors, relative to listeners/<uid>/_playlists/<uid>/; None otherwise."""
    for root, slug in shared.items():
        try:
            rel = src.relative_to(root)
        except ValueError:
            continue
        return "../../../_shared/%s/%s" % (slug, rel.as_posix()) if src.is_file() else None
    return None


def plan_user(uid):
    """What the listener's library should hold: {link path: source path}, {list path: text}, skipped entries."""
    src_dir = sonopaths.LIB / "_playlists" / uid
    root = LISTENERS / uid
    songs, lists, missing = {}, {}, 0
    if not src_dir.is_dir():
        return songs, lists, missing
    shared = _shared_roots(uid)
    for f in sorted(src_dir.iterdir()):
        if f.suffix.lower() not in LISTS or not f.is_file():
            continue
        if f.suffix.lower() == ".nsp":                  # smart lists hold rules, not paths: copy as they are
            lists[root / "_playlists" / uid / f.name] = f.read_text(encoding="utf-8-sig")
            continue
        out = []
        for line in f.read_text(encoding="utf-8-sig").splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                out.append(line)
                continue
            src = (src_dir / s.replace("\\", "/")).resolve()
            line = _shared_line(src, shared)            # 48d step 2: a shared collection's song the admin let into mixes
            if line:
                out.append(line)
                continue
            try:
                src.relative_to(sonopaths.LIB.resolve())
            except ValueError:
                missing += 1                            # never link anything from outside the library
                continue
            if not src.is_file():
                missing += 1
                continue
            try:
                rel = src.relative_to(sonopaths.LIB.resolve())
            except ValueError:
                missing += 1
                continue
            songs[root / "songs" / rel] = src
            for ext in SIDECARS:
                side = src.with_suffix(ext)
                if side.is_file():
                    songs[root / "songs" / side.relative_to(sonopaths.LIB.resolve())] = side
            out.append("../../songs/" + rel.as_posix())
        lists[root / "_playlists" / uid / f.name] = "\n".join(out) + "\n"
    return songs, lists, missing


def ensure_ndignore(apply, log):
    have = set(NDIGNORE.read_text(encoding="utf-8").split()) if NDIGNORE.exists() else set()
    want = [x for x in IGNORED if x not in have]
    if not want:
        return
    log(("add " if apply else "would add ") + ", ".join(want) + " to " + str(NDIGNORE))
    if apply:
        lines = (NDIGNORE.read_text(encoding="utf-8").splitlines() if NDIGNORE.exists() else []) + want
        NDIGNORE.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def _cross_device_link_error(exc):
    return exc.errno == errno.EXDEV or getattr(exc, "winerror", None) == 17


def _materialize(src, dst):
    """Install a hard link, falling back to a staged copy across filesystems."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".sonomill-link-", dir=dst.parent) as td:
        staged = Path(td) / dst.name
        try:
            os.link(src, staged)
        except OSError as exc:
            if not _cross_device_link_error(exc):
                raise
            shutil.copy2(src, staged)
        replace_retry(staged, dst)


def sync(apply=False, only=None, log=print):
    total = {"linked": 0, "relinked": 0, "lists": 0, "stale": 0, "missing": 0, "migrated": 0}
    ensure_ndignore(apply, log)
    if not only:                                # 48d step 3: shared collections' playlists, before nd_admin.py claim runs
        try:
            from sonomill.accounts import shared as sc
            sc.write_lists(apply, log)
        except Exception as e:
            log("shared collection playlists skipped (%s)" % type(e).__name__)
    for u in others():
        uid = u["uid"]
        if only and uid != only:
            continue
        songs, lists, missing = plan_user(uid)
        total["missing"] += missing
        root = LISTENERS / uid
        for dst, src in songs.items():
            again = dst.exists()
            if again and _same(dst, src):
                continue
            if apply:
                try:
                    _materialize(src, dst)
                except FileNotFoundError:       # renamed or swapped since the plan was made: the next run has its new path
                    total["missing"] += 1
                    continue
            total["relinked" if again else "linked"] += 1
        for dst, text in lists.items():
            cur = dst.read_text(encoding="utf-8") if dst.exists() else None
            if cur == text:
                continue
            total["lists"] += 1
            if apply:
                dst.parent.mkdir(parents=True, exist_ok=True)
                tmp = dst.with_name("%s.%d.tmp" % (dst.name, os.getpid()))          # follow() may run beside the sync
                tmp.write_text(text, encoding="utf-8", newline="\n")
                replace_retry(tmp, dst)
        sd = root / "songs"
        if sd.is_dir():
            moved = _flat_leftovers(sd, songs)
            total["migrated"] += len(moved)
            if apply:
                for p in moved:
                    p.unlink()                  # only a top-level copy/link of a file now linked in its library folder
            total["stale"] += sum(1 for p in sd.rglob("*") if p.is_file() and p not in songs and p not in moved)
    log("listener_library sync%s: %d new links, %d re-linked, %d lists written, %d old flat links %s, %d unreferenced (kept), "
        "%d entries skipped"
        % ("" if apply else " (dry run)", total["linked"], total["relinked"], total["lists"], total["migrated"],
           "removed" if apply else "to remove", total["stale"], total["missing"]))
    return total


def _follow_in(root, pairs):
    """Bring the mirrored files under root to their songs' new places. pairs: [(old path under root, new path under root,
    the file in the main library now)]. Only files the mirror already holds follow; the old name goes once the new one is
    there, so Navidrome sees a move and not a second song. -> how many files"""
    held = [(root / old, root / new, src) for old, new, src in pairs if (root / old).is_file() and src.is_file()]
    one_case = root.with_name(root.name.swapcase()).exists()        # Windows: "Song" and "song" are one file
    for old, new, src in held:
        if not (new.is_file() and _same(new, src)):
            _materialize(src, new)
    wanted = {new for _old, new, _src in held}
    for old, new, _src in held:
        if one_case and str(old).casefold() == str(new).casefold():
            replace_retry(old, new)                # at most a change of letter case
            continue
        if old in wanted:
            continue
        old.unlink(missing_ok=True)
        for d in old.parents:                   # a folder left empty goes too, never the mirror itself
            if d == root:
                break
            try:
                d.rmdir()
            except OSError:
                break
    return len(held)


def follow(lib, moves, log=print):
    """Files in the main library were moved or replaced (a better copy, a rename, or the Undo of either): bring every
    listener's library and shared collection that holds them along now, not at the next sync (roadmap 55).
    moves: {old: new} library-relative, the same path twice when only the file changed. The playlist files in the main
    library must already name the new paths (sonomill/ops/list_paths.py). Never raises: what fails here is put right by
    the next library sync. Returns how many mirrored files changed."""
    moves = {str(a).replace("\\", "/"): str(b).replace("\\", "/") for a, b in dict(moves).items()}
    changed = 0
    try:
        lib = Path(lib)
        if not moves or not users.multiuser() or lib.resolve() != Path(sonopaths.LIB).resolve():
            return 0
        pairs = [(a, b, lib / b) for a, b in moves.items()]
    except Exception as e:
        log("listener libraries follow at the next sync (%s)" % type(e).__name__)
        return 0
    for u in others():
        try:
            n = _follow_in(LISTENERS / u["uid"] / "songs", pairs)
            if n:
                changed += n
                sync(True, u["uid"], log=lambda _line: None)        # their lists, with the new paths
        except Exception as e:
            log("%s's library follows at the next sync (%s)" % (u["uid"], type(e).__name__))
    try:
        from sonomill.accounts import shared as sc
        mine = 0
        for c in sc.collections():
            source = Path(c["source"]).resolve()
            here = [(lib.resolve() / a, lib.resolve() / b, src) for a, b, src in pairs]
            mine += _follow_in(sc.folder(c), [(old.relative_to(source), new.relative_to(source), src) for old, new, src in here
                                              if source in old.parents and source in new.parents])
        if mine:
            changed += mine
            sc.write_lists(True, lambda _line: None)
    except Exception as e:
        log("shared collections follow at the next sync (%s)" % type(e).__name__)
    return changed


def _flat_leftovers(songs_dir, songs):
    """Top-level files in songs/ left by the old flat layout (before 4 Dec 2026) whose song is now linked at its
    library-relative path. Removing them in the same run lets Navidrome see a move (same track PID), so stars and play
    counts follow the song instead of staying on a duplicate. Anything not matched to a planned song is left alone."""
    by_name = {}
    for dst, src in songs.items():
        if dst.parent != songs_dir:
            by_name.setdefault(dst.name.casefold(), []).append(src)
    out = []
    for p in songs_dir.iterdir():
        if not p.is_file() or p in songs:
            continue
        if any(_same(p, src) for src in by_name.get(p.name.casefold(), ())):
            out.append(p)
    return out


def setup(uid, apply=False, log=print):
    from sonomill.accounts import navidrome as nd_admin
    try:
        rec = users.get(uid)
    except KeyError:   # 22 Nov 2026 (DX review): was a raw traceback
        raise SystemExit("setup: no listener %r in users.json (NO_SUCH_LISTENER); add them first with "
                         "python -m sonomill.accounts.admin add --uid %s ... --apply, or check the uid with python users.py" % (uid, uid))
    nd = rec.get("nd_user_id")
    if uid == users.OWNER_UID or not nd:
        raise SystemExit("setup is for a registered listener with a Navidrome account, not the owner")
    from sonomill.core import ndread
    path = ndread.listener_path(uid)            # 21 Dec 2026: the host folder when Navidrome runs without Docker
    from sonomill.accounts import shared as sc
    given = sc.settle(uid, apply)               # 17 Dec 2026 (item 48d): a new listener gets the collections that say so
    if given:
        log("shared collections for %s: %s%s" % (uid, ", ".join(given), "" if apply else " (dry run)"))
    if apply:
        (LISTENERS / uid / "songs").mkdir(parents=True, exist_ok=True)
    api = nd_admin.connect()
    lib = next((l for l in api._raw("GET", "/api/library") if l.get("path") == path), None)
    log("library %s: %s" % (path, "exists (id %s)" % lib["id"] if lib else ("would create" if not apply else "creating")))
    if not lib and apply:
        made = api._raw("POST", "/api/library", {"name": uid, "path": path})
        lib = {"id": int(made["id"])}
    cur = api._raw("GET", "/api/user/%s" % nd)
    have = sorted(int(l["id"]) for l in (cur.get("libraries") or []))
    libs = {l.get("path"): int(l["id"]) for l in api._raw("GET", "/api/library")}
    extra = sc.wanted_ids(uid, libs)            # their own library plus the shared collections they are in
    want = sorted([int(lib["id"])] + extra) if lib else ["<new>"]
    log("user %s libraries: %s -> %s" % (uid, have, want))
    if apply and lib and have != want:
        api._raw("PUT", "/api/user/%s/library" % nd, {"libraryIds": want})
        log("granted library %s%s" % (lib["id"], (" and shared collection(s) %s" % extra) if extra else " only"))
    # the owner (a normal user since MU-02) keeps only the owner's library, whatever Navidrome granted with the new one
    from sonomill.core import ndread
    me = users.nd_user_id(users.OWNER_UID)
    acc = next((x for x in api.users() if x["id"] == me), {})
    own = next((l["id"] for l in api._raw("GET", "/api/library") if ndread.same(l.get("path"), ndread.owner_path())), None)
    if acc and not acc.get("isAdmin") and own is not None:
        mine = sorted(int(l["id"]) for l in (api._raw("GET", "/api/user/%s" % me).get("libraries") or []))
        keep = sorted({int(own)} | set(sc.wanted_ids(users.OWNER_UID, libs)))
        if mine != keep:
            log("owner libraries: %s -> %s%s" % (mine, keep, "" if apply else " (dry run)"))
            if apply:
                api._raw("PUT", "/api/user/%s/library" % me, {"libraryIds": keep})


class Row(tuple):
    """One audit row. Unpacks as (level, text) like before; `.code` is a stable id for --json (22 Nov 2026, DX review)."""
    def __new__(cls, level, text, code):
        r = tuple.__new__(cls, (level, text))
        r.code = code
        return r


def check(api=None, con=None):
    """Isolation audit: [Row(level, text, code)], level ok | warn | bad. Read-only (Navidrome's native API and a DB snapshot).
    Codes: LOGIN_FAILED, LISTENER_NO_ACCOUNT, LISTENER_IS_ADMIN, LISTENER_NO_LIBRARY, LISTENER_EXTRA_GRANTS,
    LISTENER_OWN_LIBRARY, UNREGISTERED_ACCOUNTS, ORPHAN_LIBRARIES, OWNER_LIBRARY_LEAK, PUBLIC_PLAYLISTS,
    CROSS_LIBRARY_TRACKS, DEFAULT_NEW_USERS, OWNER_IS_ADMIN, OWNER_GRANTS, SHARED_COLLECTIONS.
    17 Dec 2026 (item 48d): a person may also hold the shared collections switched on for them (shared_collections.py)."""
    from sonomill.core import ndread
    rows = []
    con = con or ndread.connect(max_age=0, row_factory=None)
    nd_of = {}
    try:
        from sonomill.accounts import navidrome as nd_admin
        api = api or nd_admin.connect()
        accounts = {u["id"]: u for u in api.users()}
        # library ids from the API like the grants below: a library made seconds ago can still sit in the container's WAL,
        # which the snapshot misses (review fix, 22 Nov 2026). Song and playlist counts still come from the snapshot.
        api_libs = api._raw("GET", "/api/library")
        libs = {l.get("path"): int(l["id"]) for l in api_libs}
    except Exception as e:
        return [Row("warn", "isolation check could not log in to Navidrome (%s): check navidrome-service.key "
                            "(python -m sonomill.accounts.set_login --service) and that Navidrome answers" % type(e).__name__, "LOGIN_FAILED")]
    owner_lib = next((i for p, i in libs.items() if ndread.same(p, ndread.owner_path())), None)
    lib_of = lambda uid: next((i for p, i in libs.items() if ndread.same(p, ndread.listener_path(uid))), None)
    from sonomill.accounts import shared as sc
    try:
        shared = sc.load()
    except Exception as e:                          # a broken collections file: audit as if nobody had a collection
        shared = {"collections": []}
        rows.append(Row("warn", "shared collections file could not be read (%s)" % type(e).__name__, "SHARED_COLLECTIONS"))
    extra_of = lambda uid: sc.wanted_ids(uid, libs, shared)
    # 1. each listener: own library exists, holds songs, and is the ONLY library they are granted (every registered
    #    listener, also while paused: their account still works)
    for u in registered():
        uid, nd = u["uid"], u.get("nd_user_id")
        nd_of[uid] = nd
        lid = lib_of(uid)
        acc = accounts.get(nd)
        if not acc:
            rows.append(Row("warn", "%s: no Navidrome account found" % uid, "LISTENER_NO_ACCOUNT")); continue
        if acc.get("isAdmin"):
            # 24 Dec 2026 (78i): an admin gives this right on their card, which says what it opens; so it is said here, not alarmed about
            rows.append(Row("ok", "%s is an admin and sees every library" % uid, "LISTENER_IS_ADMIN")); continue
        granted = sorted(int(l["id"]) for l in (api._raw("GET", "/api/user/%s" % nd).get("libraries") or []))
        if lid is None:
            rows.append(Row("bad", "%s has no library of their own yet: press Set up their library on their card under Listeners" % uid, "LISTENER_NO_LIBRARY"))
        elif granted != sorted([lid] + extra_of(uid)):
            want = sorted([lid] + extra_of(uid))
            rows.append(Row("bad", "%s is granted libraries %s, should be %s: press Set up their library on their card under Listeners"
                            % (uid, granted, want if len(want) > 1 else "only %s" % lid), "LISTENER_EXTRA_GRANTS"))
        else:
            n = con.execute("select count(*) from media_file where missing = 0 and library_id = ?", (lid,)).fetchone()[0]
            k = len(extra_of(uid))
            rows.append(Row("ok", "%s sees only their own library (%d songs)%s" % (
                uid, n, (" and %d shared collection(s)" % k) if k else ""), "LISTENER_OWN_LIBRARY"))
    # 1b. (22 Nov 2026, multi-user readiness) a Navidrome account nobody registered, or a /listeners/<uid> library left
    #     after users-admin.py remove, is outside every per-listener check above: name them by count/uid, never a login
    try:
        known = {u.get("nd_user_id") for u in users._records()} | {users.nd_user_id(users.OWNER_UID, con)}
        loose = 0
        for nd_id, acc in accounts.items():
            if nd_id in known or acc.get("isAdmin"):
                continue
            if api._raw("GET", "/api/user/%s" % nd_id).get("libraries"):
                loose += 1
        rows.append(Row("warn" if loose else "ok", "%d Navidrome account(s) outside users.json can see a library%s" % (
            loose, " (register them with users-admin.py add, or remove their library grants in Navidrome)" if loose else ""),
            "UNREGISTERED_ACCOUNTS"))
        uids = {u["uid"] for u in users._records()}
        lroot = ndread.roots()[1]
        orphan = sorted(ndread._slash(p).rsplit("/", 1)[-1] for p in libs if p and ndread.under(p, lroot)
                        and not sc.is_shared_path(p) and ndread._slash(p).rsplit("/", 1)[-1] not in uids)
        rows.append(Row("warn" if orphan else "ok", "%d listener librar%s with no registered listener%s" % (
            len(orphan), "y" if len(orphan) == 1 else "ies", (": " + ", ".join(orphan)) if orphan else ""), "ORPHAN_LIBRARIES"))
        # 17 Dec 2026 (item 48d): a shared library with no collection behind it, or a collection whose library isn't made
        known_shared = {sc.nd_path(c) for c in shared["collections"]}
        loose_shared = sorted(p.rsplit("/", 1)[-1] for p in libs if sc.is_shared_path(p) and p not in known_shared)
        unmade = sorted(c["name"] for c in shared["collections"] if sc.nd_path(c) not in libs)
        if loose_shared or unmade:
            rows.append(Row("warn", "shared collections: %s" % "; ".join(
                x for x in (("%d library(ies) with no collection: %s" % (len(loose_shared), ", ".join(loose_shared))) if loose_shared else "",
                            ("not in Navidrome yet: %s (run shared_collections.py sync --apply)" % ", ".join(unmade)) if unmade else "") if x),
                "SHARED_COLLECTIONS"))
        elif shared["collections"]:
            rows.append(Row("ok", "%d shared collection(s), each shared only with the people switched on" % len(shared["collections"]),
                            "SHARED_COLLECTIONS"))
    except Exception as e:
        rows.append(Row("warn", "could not check for unregistered accounts (%s)" % type(e).__name__, "UNREGISTERED_ACCOUNTS"))
    # 2. the owner's library holds none of the listeners' folders
    if owner_lib is not None:
        leak = con.execute("select count(*) from media_file where missing = 0 and library_id = ? and (" +
                           " or ".join("path like ?" for _ in IGNORED) + ")",
                           [owner_lib] + [x + "/%" for x in IGNORED]).fetchone()[0]
        rows.append(Row("bad" if leak else "ok", "owner library: %d listener song(s) indexed" % leak, "OWNER_LIBRARY_LEAK"))
    # 3. playlists: no public list another person could see; every list's tracks sit in its owner's library
    lib_of_owner = {nd: lib_of(uid) for uid, nd in nd_of.items()}
    lib_of_owner[users.nd_user_id(users.OWNER_UID, con)] = owner_lib
    uid_of_nd = {nd: uid for uid, nd in nd_of.items()}
    uid_of_nd[users.nd_user_id(users.OWNER_UID, con)] = users.OWNER_UID
    pub = [r[0] for r in con.execute("select name from playlist where public = 1")]
    rows.append(Row("bad" if pub else "ok", "%d public playlist(s)%s" % (len(pub), " (visible to every listener)" if pub else ""),
                    "PUBLIC_PLAYLISTS"))
    cross = 0
    for nd, lid in lib_of_owner.items():
        if lid is None or nd is None:
            continue
        ok_ids = [lid] + extra_of(uid_of_nd.get(nd))      # their own library and the collections shared with them
        cross += con.execute("select count(*) from playlist_tracks t join playlist p on p.id = t.playlist_id "
                             "join media_file m on m.id = t.media_file_id where p.owner_id = ? and m.library_id not in (%s)"
                             % ",".join("?" * len(ok_ids)), [nd] + ok_ids).fetchone()[0]
    rows.append(Row("bad" if cross else "ok", "%d playlist track(s) from another person's library" % cross, "CROSS_LIBRARY_TRACKS"))
    # 3b. Navidrome hands a library marked "default for new users" to every new account: every library here belongs to one
    #     person (the owner's or a listener's), so none may be (review fix, 21 Nov 2026: a listener's was not flagged)
    try:
        dflt = sorted(str(l.get("path") or l.get("name") or l.get("id")) for l in api_libs if l.get("defaultNewUsers"))
        rows.append(Row("bad" if dflt else "ok",
                        "new Navidrome accounts get %s" % (("%s (turn 'default for new users' off on each)" % ", ".join(dflt))
                                                          if dflt else "no library until setup"), "DEFAULT_NEW_USERS"))
    except Exception as e:
        rows.append(Row("warn", "could not read the library defaults (%s)" % type(e).__name__, "DEFAULT_NEW_USERS"))
    # 4. the owner's own account: an admin sees every library in a player app (MU-02 makes it a normal user), and a normal
    #    user must be granted only the owner's library (Navidrome grants a new library to admins, and the grant stays)
    me_id = users.nd_user_id(users.OWNER_UID, con)
    me = accounts.get(me_id) or {}
    if me.get("isAdmin") and others():
        rows.append(Row("warn", "owner account is admin, so the owner's app also lists listeners' libraries (MU-02)", "OWNER_IS_ADMIN"))
    elif me:
        granted = sorted(int(l["id"]) for l in (api._raw("GET", "/api/user/%s" % me_id).get("libraries") or []))
        want = sorted({owner_lib} | set(extra_of(users.OWNER_UID))) if owner_lib is not None else [owner_lib]
        rows.append(Row("bad" if granted != want else "ok",
                        "owner is granted libraries %s%s" % (granted, "" if granted == want else ", should be %s" % want),
                        "OWNER_GRANTS"))
    return rows


def status(log=print):
    for u in others():
        root = LISTENERS / u["uid"]
        n = sum(1 for _ in (root / "songs").glob("*.mp3")) if (root / "songs").is_dir() else 0
        m = sum(1 for _ in (root / "_playlists" / u["uid"]).glob("*")) if (root / "_playlists" / u["uid"]).is_dir() else 0
        log("%s: %d songs, %d lists in %s" % (u["uid"], n, m, root))


def health_row():
    """One feedhealth.py row for the isolation audit."""
    rows = check()
    bad = [t for lvl, t in rows if lvl == "bad"]
    warn = [t for lvl, t in rows if lvl == "warn"]
    level = "bad" if bad else "warn" if warn else "ok"
    text = "; ".join(bad or warn) if (bad or warn) else "no song, list or play shared between listeners (%d checks)" % len(rows)
    return {"key": "users:isolation", "name": "listener isolation", "level": level, "text": text[:300]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("sync"); s.add_argument("--apply", action="store_true"); s.add_argument("--uid")
    t = sub.add_parser("setup"); t.add_argument("uid"); t.add_argument("--apply", action="store_true")
    c = sub.add_parser("check"); c.add_argument("--json", action="store_true", help="rows as JSON with a stable 'code' each")
    sub.add_parser("status")
    # 22 Nov 2026 (DX review): name an unknown flag instead of argparse's "the following arguments are required: cmd"
    a, extra = ap.parse_known_args(argv)
    if extra:
        ap.error("unrecognized arguments: %s" % " ".join(extra))
    if not a.cmd:
        ap.error("choose a command: sync, setup, check or status")
    if a.cmd == "sync":
        if not users.multiuser():
            print("multiuser is off: nothing to do"); return 0
        sync(a.apply, a.uid)
    elif a.cmd == "setup":
        setup(a.uid, a.apply)
    elif a.cmd == "check":
        rows = check()
        if a.json:
            print(json.dumps([{"level": lvl, "code": getattr(r, "code", None), "text": text}
                              for r in rows for lvl, text in [r]], ensure_ascii=False, indent=1))
        else:
            for lvl, text in rows:
                print("%-4s %s" % (lvl, text))
        return 1 if any(lvl == "bad" for lvl, _ in rows) else 0
    else:
        status()
    return 0


if __name__ == "__main__":
    sys.exit(main())
