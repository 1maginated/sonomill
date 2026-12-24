r"""shared_collections.py (17 Dec 2026, roadmap item 48d step 1): an admin shares a music collection with chosen listeners.

Every listener has a Navidrome library of their own (listener_library.py), so nobody sees anyone else's music. A shared
collection is one more Navidrome library, D:\Music\listeners\_shared\<slug>\ (inside the /listeners mount, at
/listeners/_shared/<slug>), granted only to the people whose switch is on. They find its songs in Albums, Artists and
Songs in their player; everyone else never sees it.

The admin picks a folder they already have. Sonomill mirrors it into _shared\<slug>\ with hard links (a copy when the
folder sits on another drive), keeping the folder tree, lyrics sidecars and cover images, and drops mirrored files whose
original is gone. The admin's own folder is never written to. A folder that holds listeners' things (the whole library,
library\_store, _playlists, _trials or the listeners folder) is refused, so a collection can never leak someone's songs.

Mixes (step 2): each collection has a mix choice, and the admin can give one person a different one:
  never   (the default) the songs are in the person's player, never in their mixes, stats or recommendations;
  played  only the collection songs this person played or liked count, like songs of their own;
  like    every song of the collection counts as if it were in their own library.
ndread.lib_sql widens each person's library by their choices (mix_choices), and Daily Mixes reads the mirrored files of
the same collections (mix_files). Anything unreadable falls back to the person's own library only.

Playlist (step 3): a collection can also put one playlist of all its songs in each person's library (off by default),
and one person can have it on or off whatever the collection says. The list is written inside the collection's own
mirror, _shared\<slug>\_playlists\<uid>\<name>.m3u, so every line points at a song of the same library, and
nd_admin.py claim hands it to that person (it matches _playlists/<uid>/ in the path) after Navidrome's scan. A list
nobody should have any more is deleted, and so is its Navidrome playlist (prune_playlists). A top-level folder called
_playlists in the admin's own folder is not mirrored, because Sonomill keeps these lists there.

Saved in shared-collections.json next to users.json (SONO_COLLECTIONS points elsewhere):
  {"version": 1, "collections": [{"id", "name", "source", "slug", "listeners": [uid], "decided": [uid],
                                  "new_listeners": false, "mix": "never", "mixes": {uid: mode},
                                  "playlist": false, "playlists": {uid: true|false}, "created": unix time}]}
"decided" names everyone whose switch already has a value. A listener added later is settled once, when their library is
set up (listener_library.setup): on if the collection's "New listeners get it" switch is on, otherwise off.

    python -m sonomill.accounts.shared list
    python -m sonomill.accounts.shared sync [--apply]      mirror each collection's folder, make its Navidrome library, set grants
    python -m sonomill.accounts.shared grant [--apply]     give every person exactly their own library plus their collections
    python -m sonomill.accounts.shared lists [--apply]     write each person's collection playlists, drop the ones nobody should have
    python -m sonomill.accounts.shared remove <id> [--apply]   stop sharing: grants, its Navidrome library and the mirror go
"""
import sonomill.accounts  # noqa: F401,E402  (puts the app folder on the import path)
import argparse, json, os, re, sys, time
from pathlib import Path

from sonomill.core import durable
import sonopaths
from sonomill.core import users
from sonomill.core.durable import replace_retry  # noqa: E402

SHARED = "_shared"                       # under the listeners folder; never a listener uid (users.UID_RE needs a letter first)
AUDIO = {".mp3", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".mp4", ".aac", ".wav", ".aiff", ".aif", ".wma", ".webm",
         ".ape", ".wv", ".dsf", ".dff", ".mpc"}
IMAGES = {".jpg", ".jpeg", ".png", ".webp"}
MAX_NAME = 60
MODES = ("never", "played", "like")      # how a collection reaches a person's mixes (step 2); "never" is the default
LISTS_DIR = "_playlists"                 # step 3: inside a collection's mirror, _playlists/<uid>/<name>.m3u


class Refused(ValueError):
    """A request this module will not carry out; the text says why in plain words."""


# ------------------------------------------------------------------------------------------------------------ the file
def store():
    """Next to users.json, wherever that is (a Docker install keeps it in sonomill-home)."""
    return Path(os.environ.get("SONO_COLLECTIONS") or Path(users.CONFIG).parent / "shared-collections.json")


def load():
    STORE = store()
    if not STORE.exists():
        return {"version": 1, "collections": []}
    data = json.loads(STORE.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("collections"), list):
        raise ValueError("%s is not a collections file" % STORE)
    for c in data["collections"]:
        c.setdefault("listeners", [])
        c.setdefault("decided", list(c["listeners"]))
        c.setdefault("new_listeners", False)
        if c.get("mix") not in MODES:
            c["mix"] = "never"
        if not isinstance(c.get("mixes"), dict):
            c["mixes"] = {}
        c["playlist"] = bool(c.get("playlist", False))
        if not isinstance(c.get("playlists"), dict):
            c["playlists"] = {}
    return data


def save(data):
    STORE = store()
    STORE.parent.mkdir(parents=True, exist_ok=True)
    durable.atomic_write_json(str(STORE), data, ensure_ascii=False)


def collections():
    return load()["collections"]


def find(data, cid):
    for c in data["collections"]:
        if c.get("id") == cid:
            return c
    raise Refused("There is no collection %r." % cid)


def listeners_root():
    from sonomill.accounts import library as listener_library
    return Path(listener_library.LISTENERS)


def folder(c):
    """Where Sonomill keeps the collection's mirror (host side)."""
    return listeners_root() / SHARED / c["slug"]


def nd_path(c):
    """The collection's library path as Navidrome names it (inside the container, or the host folder without Docker)."""
    from sonomill.core import ndread
    return ndread.join(ndread.roots()[1], SHARED, c["slug"])


def is_shared_path(path):
    from sonomill.core import ndread
    return bool(path) and ndread.under(path, ndread.join(ndread.roots()[1], SHARED))


def everyone():
    """Every registered person, the owner first."""
    return [users.OWNER_UID] + [u["uid"] for u in users._records() if u.get("uid") != users.OWNER_UID]


def member_of(uid, data=None):
    data = data or load()
    return [c for c in data["collections"] if uid in c.get("listeners", [])]


def wanted_ids(uid, libs, data=None):
    """Library ids of the collections this person is in, among libs ({path: id}); collections without a library yet are left out."""
    out = []
    for c in member_of(uid, data):
        lid = libs.get(nd_path(c))
        if lid is not None:
            out.append(int(lid))
    return out


def wanted_paths(uid, data=None):
    return [nd_path(c) for c in member_of(uid, data)]


def mix_mode(c, uid):
    """This person's mix choice for the collection: their own setting, else the collection's."""
    m = (c.get("mixes") or {}).get(uid)
    return m if m in MODES else (c.get("mix") if c.get("mix") in MODES else "never")


def mix_choices(uid, data=None):
    """[(collection, "played" or "like")] for the collections this person is in that reach their mixes."""
    out = []
    for c in member_of(uid, data):
        m = mix_mode(c, uid)
        if m != "never":
            out.append((c, m))
    return out


def mix_files(uid, played=None, data=None):
    """{mirrored song path (host): collection} for Daily Mixes. played is the set of the collection songs this person
    played or liked, as Navidrome library paths ("/listeners/_shared/<slug>/<file>"); needed for "played" collections,
    which give nothing without it."""
    out = {}
    for c, m in mix_choices(uid, data):
        root = folder(c)
        if not root.is_dir():
            continue
        from sonomill.core import ndread
        base = ndread._slash(nd_path(c))                        # compared with collection_played_paths' forward slashes
        for d, dirs, files in os.walk(root):
            dirs[:] = sorted(x for x in dirs if not x.startswith(".") and not (Path(d) == root and x == LISTS_DIR))
            for f in sorted(files):
                if f.startswith(".") or os.path.splitext(f)[1].lower() not in AUDIO:
                    continue
                p = Path(d) / f
                if m == "played" and "%s/%s" % (base, p.relative_to(root).as_posix()) not in (played or ()):
                    continue
                out[p] = c
    return out


def playlist_on(c, uid):
    """Whether this person gets the collection's playlist: their own setting, else the collection's."""
    own = (c.get("playlists") or {}).get(uid)
    return own if isinstance(own, bool) else bool(c.get("playlist"))


def songs_of(c):
    """The collection's mirrored songs, relative to its mirror folder, in folder order (the lists folder left out)."""
    root = folder(c)
    out = []
    if not root.is_dir():
        return out
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if not x.startswith(".") and not (Path(d) == root and x == LISTS_DIR))
        for f in sorted(files):
            if not f.startswith(".") and os.path.splitext(f)[1].lower() in AUDIO:
                out.append((Path(d) / f).relative_to(root).as_posix())
    return out


def list_name(c):
    """The playlist's file name: the collection's name without characters Windows refuses in a file name."""
    return (" ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", c["name"]).split()).strip(" .") or c["slug"]) + ".m3u"


def plan_lists(data=None):
    """{list path (host): text} for every person who should have a collection's playlist, plus the set of list files
    found that nobody should have any more. A collection that is not mirrored yet gets no list."""
    data = data or load()
    known = set(everyone())
    want, stale = {}, set()
    for c in data["collections"]:
        root = folder(c)
        if not root.is_dir():
            continue
        songs = songs_of(c)
        for uid in c.get("listeners", []):
            if uid not in known or not playlist_on(c, uid) or not songs:
                continue
            text = "#EXTM3U\n#PLAYLIST:%s\n" % c["name"] + "".join("../../%s\n" % s for s in songs)
            want[root / LISTS_DIR / uid / list_name(c)] = text
        lists = root / LISTS_DIR
        if lists.is_dir():
            stale |= {p for p in lists.rglob("*") if p.is_file() and p not in want}
    return want, stale


def write_lists(apply=False, log=print, data=None):
    """Write the playlists plan_lists asks for and delete the stale ones. Returns (written, removed)."""
    want, stale = plan_lists(data)
    written = 0
    for dst, text in sorted(want.items()):
        cur = dst.read_text(encoding="utf-8") if dst.is_file() else None
        if cur == text:
            continue
        written += 1
        if apply:
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.name + ".tmp")
            tmp.write_text(text, encoding="utf-8", newline="\n")
            replace_retry(tmp, dst)
    for p in sorted(stale):
        if apply:
            p.unlink()
            try:
                p.parent.rmdir()                 # the person's folder, once it is empty
            except OSError:
                pass
    if written or stale:
        log("shared collection playlists: %d written, %d removed%s" % (written, len(stale), "" if apply else " (dry run)"))
    return written, len(stale)


def prune_playlists(api, con=None, apply=False, log=print, keep=None):
    """Delete the Navidrome playlists imported from a collection's lists folder whose file is gone (or, with keep, every
    one under a collection being removed: keep is then the set of collection slugs that stay). Returns the count."""
    from sonomill.core import ndread
    from sonomill.accounts import library as listener_library
    con = con or ndread.connect(row_factory=None)
    base = ndread._slash(ndread.join(ndread.roots()[1], SHARED)) + "/"
    slugs = None if keep is None else set(keep)
    gone = []
    for pid, path in con.execute("select id, path from playlist where path != ''"):
        if not ndread.under(path, base):
            continue
        rel = ndread._slash(path)[len(base):].split("/")
        if len(rel) < 4 or rel[1] != LISTS_DIR:
            continue
        if slugs is not None:
            if rel[0] not in slugs:
                gone.append(pid)
            continue
        host = listeners_root() / SHARED / Path(*rel)
        if not host.is_file():
            gone.append(pid)
    for pid in gone:
        log("Navidrome playlist %s: %s (its list is gone)" % (pid, "deleting" if apply else "would delete"))
        if apply:
            api._raw("DELETE", "/api/playlist/%s" % pid)
    return len(gone)


# ------------------------------------------------------------------------------------------------------------ changes
def _slug(name, taken):
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40].strip("-") or "collection"
    slug, n = base, 2
    while slug in taken:
        slug, n = "%s-%d" % (base, n), n + 1
    return slug


def _inside(child, parent):
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def check_source(source):
    """The folder an admin wants to share, resolved; Refused when it is missing or holds listeners' own things."""
    raw = str(source or "").strip().strip('"')
    if not raw:
        raise Refused("Type the folder that holds the collection, like E:\\Music\\Old country.")
    p = Path(raw).expanduser()
    if not p.is_absolute():
        raise Refused("Type the full folder path, starting with the drive, like E:\\Music\\Old country.")
    if not p.is_dir():
        raise Refused("%s isn't a folder this computer can see." % p)
    p = p.resolve()
    lib = Path(sonopaths.LIB).resolve()
    private = [lib / "_store", lib / "_playlists", lib / "_trials", listeners_root().resolve()]
    for q in private:
        if _inside(p, q) or _inside(q, p):
            raise Refused("%s holds listeners' own songs or lists, so it can't be shared. Pick a folder outside the "
                          "listeners folder and outside library\\_store, _playlists and _trials." % p)
    return p


def add(name, source, listeners=(), new_listeners=False, mix="never", playlist=False):
    """A new collection (nothing in Navidrome yet: sync() does that). Returns the saved record."""
    name = " ".join(str(name or "").split())
    if not name:
        raise Refused("Give the collection a name, like Old country.")
    if len(name) > MAX_NAME:
        raise Refused("Keep the name under %d characters." % MAX_NAME)
    if mix not in MODES:
        raise Refused("Pick never, played or like.")
    src = check_source(source)
    data = load()
    if any(c["name"].casefold() == name.casefold() for c in data["collections"]):
        raise Refused("There is already a collection called %s." % name)
    if any(Path(c["source"]) == src for c in data["collections"]):
        raise Refused("That folder is already shared as another collection.")
    people = everyone()
    unknown = [u for u in listeners if u not in people]
    if unknown:
        raise Refused("No listener %s." % ", ".join(unknown))
    slug = _slug(name, {c["slug"] for c in data["collections"]})
    rec = {"id": slug, "name": name, "source": str(src), "slug": slug,
           "listeners": [u for u in people if u in listeners], "decided": people,
           "new_listeners": bool(new_listeners), "mix": mix, "mixes": {}, "playlist": bool(playlist), "playlists": {},
           "created": int(time.time())}
    data["collections"].append(rec)
    save(data)
    return rec


def set_member(cid, uid, on):
    if uid not in everyone():
        raise Refused("No listener %s." % uid)
    data = load()
    c = find(data, cid)
    if on and uid not in c["listeners"]:
        c["listeners"].append(uid)
    if not on and uid in c["listeners"]:
        c["listeners"].remove(uid)
    if uid not in c["decided"]:
        c["decided"].append(uid)
    save(data)
    return c


def set_new_listeners(cid, on):
    data = load()
    c = find(data, cid)
    c["new_listeners"] = bool(on)
    save(data)
    return c


def set_mix(cid, mode, uid=None):
    """The collection's mix choice (uid None), or one person's ("same" drops their own setting)."""
    data = load()
    c = find(data, cid)
    if uid is None:
        if mode not in MODES:
            raise Refused("Pick never, played or like.")
        c["mix"] = mode
    else:
        if uid not in everyone():
            raise Refused("There is no person %r." % uid)
        if mode == "same":
            c["mixes"].pop(uid, None)
        elif mode in MODES:
            c["mixes"][uid] = mode
        else:
            raise Refused("Pick same, never, played or like.")
    save(data)
    return c


def set_playlist(cid, value, uid=None):
    """The collection's playlist switch (uid None, value True or False), or one person's (True, False, or "same" to
    follow the collection)."""
    data = load()
    c = find(data, cid)
    if uid is None:
        if not isinstance(value, bool):
            raise Refused("Pick on or off.")
        c["playlist"] = value
    else:
        if uid not in everyone():
            raise Refused("There is no person %r." % uid)
        if value == "same":
            c["playlists"].pop(uid, None)
        elif isinstance(value, bool):
            c["playlists"][uid] = value
        else:
            raise Refused("Pick same, on or off.")
    save(data)
    return c


def forget(cid):
    data = load()
    c = find(data, cid)
    data["collections"].remove(c)
    save(data)
    return c


def settle(uid, apply=True):
    """A person no collection has decided on yet (a new listener): on where "New listeners get it" is on, off elsewhere.
    Returns the names of the collections they were given. Dry run (apply False) says the same and saves nothing."""
    data = load()
    given, changed = [], False
    for c in data["collections"]:
        if uid in c["decided"]:
            continue
        c["decided"].append(uid)
        changed = True
        if c["new_listeners"]:
            c["listeners"].append(uid)
            given.append(c["name"])
    if apply and changed:
        save(data)
    return given


# ------------------------------------------------------------------------------------------------------------ the mirror
def _wanted_file(name):
    from sonomill.accounts import library as listener_library
    ext = os.path.splitext(name)[1].lower()
    return ext in AUDIO or ext in IMAGES or ext in listener_library.SIDECARS


def plan_mirror(c):
    """{mirror path: original path} for every song, lyrics sidecar and cover image under the collection's folder."""
    src = Path(c["source"])
    root = folder(c)
    out = {}
    for d, dirs, files in os.walk(src):
        dirs[:] = sorted(x for x in dirs if not x.startswith(".") and not (Path(d) == src and x.casefold() == LISTS_DIR))
        for f in sorted(files):
            if f.startswith(".") or not _wanted_file(f):
                continue
            p = Path(d) / f
            out[root / p.relative_to(src)] = p
    return out


def _same_drive(a, b):
    try:
        return os.stat(a).st_dev == os.stat(b).st_dev
    except OSError:
        return False


def mirror(c, apply=False, log=print):
    """Bring the collection's mirror in line with its folder. Counts: linked, relinked, removed, files, copy_mb."""
    from sonomill.accounts import library as ll
    out = {"linked": 0, "relinked": 0, "removed": 0, "files": 0, "copy_mb": 0.0, "missing_source": False}
    if not Path(c["source"]).is_dir():
        out["missing_source"] = True
        log("%s: the folder %s is gone, so the mirror was left as it is" % (c["name"], c["source"]))
        return out
    plan = plan_mirror(c)
    out["files"] = len(plan)
    root = folder(c)
    base = root if root.exists() else listeners_root()
    copying = not _same_drive(c["source"], base) if base.exists() else False
    for dst, src in plan.items():
        if dst.exists():
            if ll._same(dst, src):
                continue
            out["relinked"] += 1
        else:
            out["linked"] += 1
        if copying:
            try:
                out["copy_mb"] += src.stat().st_size / 1e6
            except OSError:
                pass
        if apply:
            ll._materialize(src, dst)
    if root.is_dir():
        lists = root / LISTS_DIR                    # step 3: the playlists Sonomill writes there are not part of the mirror
        for p in sorted(root.rglob("*"), reverse=True):
            if p == lists or lists in p.parents:
                continue
            if p.is_file() and p not in plan:
                out["removed"] += 1
                if apply:
                    p.unlink()
            elif p.is_dir() and apply and not any(p.iterdir()):
                p.rmdir()
    out["copy_mb"] = round(out["copy_mb"], 1)
    log("%s: %d files, %d new, %d changed, %d gone from the folder%s%s" % (
        c["name"], out["files"], out["linked"], out["relinked"], out["removed"],
        (", %.1f MB copied from another drive" % out["copy_mb"]) if copying and out["copy_mb"] else "",
        "" if apply else " (dry run)"))
    return out


# ------------------------------------------------------------------------------------------------------------ Navidrome
def _libs(api):
    return {l.get("path"): int(l["id"]) for l in api._raw("GET", "/api/library")}


def ensure_library(api, c, apply=False, log=print):
    libs = _libs(api)
    lid = libs.get(nd_path(c))
    if lid is not None:
        return lid
    log("%s: %s Navidrome library %s" % (c["name"], "creating" if apply else "would create", nd_path(c)))
    if not apply:
        return None
    folder(c).mkdir(parents=True, exist_ok=True)
    made = api._raw("POST", "/api/library", {"name": c["name"], "path": nd_path(c)})
    return int(made["id"])


def own_path(uid):
    from sonomill.core import ndread
    return ndread.owner_path() if uid == users.OWNER_UID else ndread.listener_path(uid)


def grant_all(api, apply=False, log=print, data=None):
    """Every registered person with a Navidrome account gets exactly their own library plus the collections they are in.
    A Navidrome admin is skipped (they see every library anyway; listener_library.check flags it). Someone whose own
    library isn't made yet is skipped too: listener_library.setup makes it and grants the same set."""
    data = data or load()
    libs = _libs(api)
    admins = {u["id"] for u in api.users() if u.get("isAdmin")}
    changed = []
    for uid in everyone():
        try:
            nd = users.nd_user_id(uid)
        except Exception:
            nd = None
        if not nd or nd in admins:
            continue
        own = libs.get(own_path(uid))
        if own is None:
            continue
        want = sorted({own} | set(wanted_ids(uid, libs, data)))
        have = sorted(int(l["id"]) for l in (api._raw("GET", "/api/user/%s" % nd).get("libraries") or []))
        if have == want:
            continue
        changed.append(uid)
        log("%s libraries: %s -> %s%s" % (uid, have, want, "" if apply else " (dry run)"))
        if apply:
            api._raw("PUT", "/api/user/%s/library" % nd, {"libraryIds": want})
    return changed


def delete_library(api, c, apply=False, log=print):
    lid = _libs(api).get(nd_path(c))
    if lid is None:
        return False
    log("%s: %s Navidrome library %s" % (c["name"], "removing" if apply else "would remove", nd_path(c)))
    if apply:
        api._raw("DELETE", "/api/library/%s" % lid)
    return True


def sync(apply=False, log=print, api=None):
    """Mirror every collection, make the libraries that are missing, then set everyone's grants."""
    from sonomill.accounts import navidrome as nd_admin
    data = load()
    total = {"collections": len(data["collections"]), "linked": 0, "removed": 0, "copy_mb": 0.0, "granted": []}
    api = api or nd_admin.connect()
    for c in data["collections"]:
        m = mirror(c, apply, log)
        total["linked"] += m["linked"] + m["relinked"]
        total["removed"] += m["removed"]
        total["copy_mb"] += m["copy_mb"]
        ensure_library(api, c, apply, log)
    total["granted"] = grant_all(api, apply, log, data)
    total["lists"], total["lists_removed"] = write_lists(apply, log, data)
    try:
        prune_playlists(api, apply=apply, log=log)
    except Exception as e:                       # no database snapshot yet: the next run tries again
        log("could not check old collection playlists (%s)" % type(e).__name__)
    return total


def remove(cid, apply=False, log=print, api=None):
    """Stop sharing: take it from everyone, remove its Navidrome library, delete Sonomill's mirror. The admin's folder stays."""
    import shutil
    from sonomill.accounts import navidrome as nd_admin
    data = load()
    c = find(data, cid)
    api = api or nd_admin.connect()
    rest = {"version": data.get("version", 1), "collections": [x for x in data["collections"] if x is not c]}
    grant_all(api, apply, log, rest)
    try:
        prune_playlists(api, apply=apply, log=log, keep={x["slug"] for x in rest["collections"]})
    except Exception as e:
        log("could not remove the collection's playlists (%s)" % type(e).__name__)
    delete_library(api, c, apply, log)
    root = folder(c)
    if root.is_dir() and root.resolve().parent == (listeners_root() / SHARED).resolve():
        log("%s: %s the mirror %s" % (c["name"], "deleting" if apply else "would delete", root))
        if apply:
            shutil.rmtree(root)
    if apply:
        save(rest)
    log("%s: %s" % (c["name"], "no longer shared" if apply else "would stop sharing (dry run)"))
    return c


def summary(data=None):
    """For the dashboard: each collection with its people and whether its mirror and folder exist."""
    data = data or load()
    known = set(everyone())                          # someone removed with users-admin.py remove drops out of the count
    out = []
    for c in data["collections"]:
        root = folder(c)
        out.append({"id": c["id"], "name": c["name"], "source": c["source"],
                    "listeners": [u for u in c["listeners"] if u in known],
                    "new_listeners": bool(c["new_listeners"]), "mix": c.get("mix", "never"),
                    "mixes": {u: m for u, m in (c.get("mixes") or {}).items() if u in known},
                    "playlist": bool(c.get("playlist")),
                    "playlists": {u: v for u, v in (c.get("playlists") or {}).items() if u in known}, "source_ok": Path(c["source"]).is_dir(),
                    "mirrored": root.is_dir(), "songs": sum(1 for p in root.rglob("*") if p.suffix.lower() in AUDIO)
                    if root.is_dir() else 0})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("list")
    s = sub.add_parser("sync"); s.add_argument("--apply", action="store_true")
    g = sub.add_parser("grant"); g.add_argument("--apply", action="store_true")
    l = sub.add_parser("lists"); l.add_argument("--apply", action="store_true")
    r = sub.add_parser("remove"); r.add_argument("id"); r.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.error("choose a command: list, sync, grant, lists or remove")
    if a.cmd == "list":
        for c in summary():
            print("%s: %s, %d songs mirrored, shared with %s%s" % (
                c["name"], c["source"], c["songs"], ", ".join(c["listeners"]) or "nobody",
                "; new listeners get it" if c["new_listeners"] else ""))
        return 0
    if a.cmd == "sync":
        sync(a.apply)
        print("done")
        return 0
    if a.cmd == "lists":
        write_lists(a.apply)
        try:
            from sonomill.accounts import navidrome as nd_admin
            prune_playlists(nd_admin.connect(), apply=a.apply)
        except Exception as e:                   # no login or no snapshot: the lists are written, the old ones wait
            print("could not check old collection playlists (%s)" % type(e).__name__)
        return 0
    if a.cmd == "remove":
        try:
            remove(a.id, a.apply)
        except Refused as e:
            print(e)
            return 1
        return 0
    from sonomill.accounts import navidrome as nd_admin
    grant_all(nd_admin.connect(), a.apply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
