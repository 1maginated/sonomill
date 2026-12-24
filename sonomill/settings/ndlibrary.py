r"""sonomill/settings/ndlibrary.py - Navidrome's libraries, its scan and the files it misses (24 Dec 2026, roadmap 78h).

Settings > Library shows the first two, Library > File check the third. Everything goes through the interface Navidrome's own website
and apps use, with Sonomill's admin login. A library Sonomill made (a listener's, a shared collection's) is shown but can't be
changed here, because Sonomill keeps it right. Where a library is on the disk, and removing one, stay in Navidrome.
"""
import sonomill.settings  # noqa: F401  (puts the app folder on the import path)
import sonopaths

SHOW_MISSING = 200                                                    # most file names on the page
AT_ONCE = 50                                                          # ids in one request, so the address stays short


class Refused(ValueError):
    """What was asked can't be done; the message says why in plain words."""


def _api():
    from sonomill.accounts import navidrome as nd_admin
    try:
        return nd_admin.connect(sonopaths.NAVIDROME_URL)
    except Exception:
        raise Refused("Sonomill can't sign in to Navidrome as an admin. Finish \"This is me\" in Get started, or check that Navidrome is running.") from None


def kind(path):
    """"main", "listener", "shared" or "other"."""
    from sonomill.accounts import shared
    from sonomill.core import ndread
    if ndread.same(path, ndread.owner_path()):
        return "main"
    if shared.is_shared_path(path):
        return "shared"
    return "listener" if ndread.under(path, ndread.roots()[1]) else "other"


def _when(v):
    v = str(v or "")
    return "" if v.startswith("0001-") else v                         # Go's "never"


def libraries(api):
    rows = api.libraries()
    out = []
    for r in rows if isinstance(rows, list) else []:
        k = kind(r.get("path") or "")
        out.append({"id": int(r["id"]), "name": str(r.get("name") or ""), "path": str(r.get("path") or ""), "kind": k, "own": k in ("main", "other"),
                    "default": bool(r.get("defaultNewUsers")), "songs": int(r.get("totalSongs") or 0), "albums": int(r.get("totalAlbums") or 0), "scanned": _when(r.get("lastScanAt"))})
    order = ("main", "other", "shared", "listener")
    return sorted(out, key=lambda x: (order.index(x["kind"]), x["name"].lower()))


def scan(api):
    s = api.subsonic("getScanStatus").get("scanStatus") or {}
    return {"running": bool(s.get("scanning")), "count": int(s.get("count") or 0), "last": _when(s.get("lastScan")), "error": str(s.get("error") or "")[:300]}


def start(full=False, api=None):
    api = api or _api()
    if scan(api)["running"]:
        raise Refused("Navidrome is already looking for songs.")
    api.subsonic("startScan", fullScan="true" if full else "false")


def _name(v):
    v = str(v or "").strip()
    if not v or len(v) > 60 or any(ord(c) < 32 or c in "<>" for c in v):
        raise Refused("Give it a name of up to 60 ordinary characters.")
    return v


def change(lib_id, name=None, default=None, api=None):
    """-> (what changes in words, a function that does it). Nothing to do gives ("", None)."""
    api = api or _api()
    cur = next((r for r in api.libraries() if str(r.get("id")) == str(lib_id)), None)
    if not cur:
        raise Refused("Navidrome has no such library any more. Reload the page.")
    if kind(cur.get("path") or "") not in ("main", "other"):
        raise Refused("Sonomill made this library and looks after it, so it can't be changed here.")
    new, said = dict(cur), []
    if name is not None and _name(name) != cur.get("name"):
        new["name"] = _name(name)
        said.append("call it %s" % new["name"])
    if isinstance(default, bool) and default != bool(cur.get("defaultNewUsers")):
        new["defaultNewUsers"] = default
        said.append("%s to every new account" % ("give it" if default else "don't give it"))
    return ("%s: %s" % (cur.get("name"), " and ".join(said)), lambda: api.save_library(int(cur["id"]), new)) if said else ("", None)


def add(name, path, api=None):
    """-> a function that adds it. Navidrome checks that the folder is there and looks through it by itself."""
    from sonomill.core import ndread
    name, path = _name(name), str(path or "").strip().strip('"')
    if not path or len(path) > 400 or any(ord(c) < 32 for c in path):
        raise Refused("Type the folder as Navidrome sees it.")
    if not path.strip("/\\"):
        raise Refused("Pick one folder, not the whole disk.")
    if not (path.startswith("/") or path[1:3] in (":\\", ":/")):
        raise Refused("Use the whole path, like /more-music or D:\\More music.")
    api = api or _api()
    for r in api.libraries():
        p = str(r.get("path") or "")
        if ndread.same(p, path) or ndread.under(path, p) or ndread.under(p, path):
            raise Refused("That folder is part of the library %s already, so its songs would be there twice." % r.get("name"))
        if str(r.get("name") or "").lower() == name.lower():
            raise Refused("There is a library with that name already.")

    def do():
        try:
            return api.add_library({"name": name, "path": path, "defaultNewUsers": False})
        except RuntimeError as e:
            if "HTTP 4" in str(e):
                raise Refused("Navidrome didn't take it. It has to see that folder itself; in Docker, mount it into the navidrome container first.") from None
            raise
    return do


# ---- files that are gone -------------------------------------------------------------------------------------------------
def _rows(fresh=False):
    from sonomill.core import ndread
    con = ndread.connect(row_factory=None, **({"max_age": 0} if fresh else {}))
    try:
        gone = con.execute("select m.id, m.path, l.path from media_file m left join library l on l.id = m.library_id where m.missing = 1 order by m.path").fetchall()
        return gone, con.execute("select count(*) from media_file where missing = 0").fetchone()[0]
    finally:
        con.close()


def _why_not(gone, have):
    """A drive that is unplugged makes every song look gone, and removing them then would lose what people starred and played."""
    try:
        empty = not any(sonopaths.LIB.iterdir())
    except OSError:
        empty = True
    if empty:
        return "Sonomill can't see the music folder now. If its drive is unplugged, the songs come back when it is there again."
    if gone > have:
        return "More songs are missing than are there, which looks like a drive or folder that isn't connected. Check that first; if they are really gone, remove them in Navidrome."
    return ""


def missing(fresh=False):
    """{"count", "files": names in the libraries that aren't a listener's own, "listeners": how many are, "blocked": why nothing can be removed now}"""
    gone, have = _rows(fresh)
    files = [{"id": i, "path": p} for i, p, lib in gone if kind(lib or "") != "listener"]
    return {"count": len(gone), "files": files[:SHOW_MISSING], "more": max(0, len(files) - SHOW_MISSING), "listeners": len(gone) - len(files),
            "blocked": _why_not(len(gone), have) if gone else ""}


def picked(one=None):
    """The ids to forget: one file, or all that are missing now. Read fresh, so a file that came back is left alone."""
    gone, have = _rows(fresh=True)
    ids = [i for i, _p, _l in gone if one is None or i == one]
    if not ids:
        raise Refused("Nothing is missing any more." if one is None else "That file isn't missing any more.")
    why = _why_not(len(gone), have)
    if why:
        raise Refused(why)
    return ids


def forget(ids, api=None):
    api = api or _api()
    for i in range(0, len(ids), AT_ONCE):
        api.forget_missing(ids[i:i + AT_ONCE])
