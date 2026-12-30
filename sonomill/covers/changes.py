r"""sonomill/covers/changes.py (24 Dec 2026, roadmap 89): every cover Sonomill put into a song, on one list, each with an Undo.

The owner, 24 Dec 2026: covers may go into the songs by themselves, but "the admin should still have a place to see all the
generated covers or tweaked covers". Before this, only AI covers were listed; crops, fills and official art left no trace.

    write(vid, mp3, jpeg, how, ...)   the one way a cover gets into a song: keep the old picture, embed the new one, note it
    items(covers)                     the list behind Library > Cover review > In songs
    undo(vid), again(vid)             take one out, put it back
    plain_crop(vid)                   for a cover whose old picture is gone: the centre of the kept thumbnail

Files, in the covers folder:
    changes.jsonl      one line for each write: {"id", "how": ai | crop | fill | official, "method", "t", "sha"}; "bare" when the
                       song had no picture, "undone" when it was taken out again. The newest line of a song counts.
    backup\<id>.jpg    the picture the song had before Sonomill's first change (router._backup_cover). Undo puts that one back.
    undone\<id>.jpg    a crop, fill or official cover that was taken out, for "Use it again". AI covers are still in ai-out.

The old pictures of crops, fills and official art take at most KEEP_BYTES; the oldest go first. One that an AI cover replaced
is never deleted. Covers put in by "Find a cover" (sonomill/ops/cover_lookup.py) have their own record and their own undo,
and join the list here.
"""
import hashlib
import io
import json
import os
import threading
import time
from pathlib import Path

from sonomill.covers import router as R
from sonomill.core.config_lock import lock_config
from sonomill.core.durable import append_line, replace_retry

FILE = "changes.jsonl"
KEEP_BYTES = 500 * 1024 * 1024
MB = 1024 * 1024
FILLS = ("blur_fill", "mirror_fill", "panel_blur", "panel_mirror")
GROUPS = {"ai": ("ai",), "cropped": ("crop", "fill"), "official": ("official",), "found": ("found",)}      # the page's filters
CHANGED = "The song's picture has changed since, so it was left as it is."
GONE = "The song wasn't found in the library."

_lock = threading.Lock()
_read = {"key": None, "rows": {}}
_names = {"t": 0.0, "rel": {}, "stem": {}, "ids": None, "tried": 0.0, "why": ""}      # see _load_names()
_tags = {}                                    # (path, time) -> (title, artist), for songs Navidrome's database doesn't name
_writes = [0]


def _covers(covers):
    return R.orig_dir(covers).parent


def how_of(method):
    return "official" if method == "official_art" else "fill" if method in FILLS else "crop"


# ------------------------------------------------------------------------------------------------- the record
def load(covers=None):
    """{id: its newest line}. A line that can't be read is skipped."""
    p = _covers(covers) / FILE
    try:
        st = p.stat()
    except OSError:
        return {}
    key = (str(p), st.st_mtime_ns, st.st_size)
    with _lock:
        if _read["key"] == key:
            return dict(_read["rows"])
    rows = {}
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict) and isinstance(r.get("id"), str) and R._SAFE_ID.match(r["id"]) and r.get("how"):
                    rows.pop(r["id"], None)
                    rows[r["id"]] = r
    except OSError:
        return {}
    with _lock:
        _read.update(key=key, rows=rows)
    return dict(rows)


def _note(covers, row):
    """One more line. Every time the file has grown by a megabyte, only the newest line of each song is kept."""
    p = covers / FILE
    covers.mkdir(parents=True, exist_ok=True)
    with lock_config(p):                                        # the night job, a Redo and the dashboard can write together
        was = p.stat().st_size if p.exists() else 0
        append_line(str(p), json.dumps(row))
        rows = load(covers) if p.stat().st_size // MB > was // MB else {}
        if rows:                                                # none: it couldn't be read just now, so it stays as it is
            tmp = p.with_name(p.name + ".tmp")
            tmp.write_text("".join(json.dumps(r) + "\n" for r in rows.values()), encoding="utf-8")
            replace_retry(tmp, p)


def write(vid, mp3, jpeg, how, method=None, covers=None):
    """Put a cover into its song. The old picture is kept first, so there is always a way back, and the line is written last,
    so the list never names a cover that isn't in the song."""
    covers = _covers(covers)
    bak = covers / "backup" / (vid + ".jpg")
    first = not bak.exists()
    had = R._backup_cover(vid, mp3, covers)
    from sonomill.fetch import extsources
    try:
        extsources.embed_cover(mp3, jpeg)
    except Exception:
        if first and bak.exists():                              # nothing changed, so nothing should look changed
            bak.unlink()
        raise
    row = {"id": vid, "how": how, "method": method, "t": int(time.time()), "sha": hashlib.sha1(jpeg).hexdigest()}
    if had is False:
        row["bare"] = True
    try:
        _note(covers, row)
    except OSError:                                             # the cover is in and the old one is kept: it is listed as "earlier"
        pass
    if how != "ai":
        _ai_cover_replaced(vid, covers)
        _writes[0] += 1
        if _writes[0] % 50 == 1:
            trim(covers)


def _ai_cover_replaced(vid, covers):
    """A Redo put a crop over an AI cover: the AI cover isn't in the song any more, so it must not be listed as if it were."""
    from sonomill.covers import ai as A
    s = A.load_state(covers).get(vid) or {}
    if s.get("status") == "applied":
        A.update_state(covers, {vid: dict(s, status="replaced", t=int(time.time()))})


def trim(covers=None, limit=None):
    """Delete the oldest kept pictures of crops, fills and official art above the limit. -> how many. Never one of a song the
    AI queue knows, and never one that nothing on record explains."""
    from sonomill.covers import ai as A
    covers = _covers(covers)
    limit = KEEP_BYTES if limit is None else limit
    rows, st, olds = load(covers), A.load_state(covers), []
    for vid, (at, size) in _files(covers / "backup").items():
        if vid in rows and rows[vid]["how"] != "ai" and vid not in st:
            olds.append((at, size, vid))
    total, n = sum(o[1] for o in olds), 0
    for _at, size, vid in sorted(olds):
        if total <= limit:
            break
        try:
            (covers / "backup" / (vid + ".jpg")).unlink()
        except OSError:
            continue
        total, n = total - size, n + 1
    return n


def _files(folder):
    """{stem: (time, size)} of a folder's files."""
    out = {}
    try:
        with os.scandir(folder) as it:
            for e in it:
                try:
                    s = e.stat()
                except OSError:
                    continue
                if not e.name.endswith(".tmp"):
                    out[os.path.splitext(e.name)[0]] = (s.st_mtime, s.st_size)
    except OSError:
        pass
    return out


# ------------------------------------------------------------------------------------------------- names
NAMES_TTL = 300
NAMES_RETRY = 30


def _load_names():
    """Title and artist of every song, from Navidrome's database: by path in the library ("rel"), and by file name without ending
    ("stem"). "t" is when they were last read well.
    "ids": the file names, without ending, of every song Navidrome has a file for, in everyone's libraries; None when the last try
    didn't read them all, so nobody takes a song for gone because of it (30 Dec 2026: 54 covers of listeners' songs were hidden).
    After a bad read the names from before stay, "why" says what went wrong, and it is tried again after NAMES_RETRY seconds."""
    now = time.time()
    if now - _names["t"] < NAMES_TTL and _names["ids"] is not None or now - _names["tried"] < NAMES_RETRY:
        return _names
    rel, stem, ids = {}, {}, set()
    try:
        from sonomill.core import ndread, users
        try:
            raw = json.loads(Path(users.CONFIG).read_text(encoding="utf-8-sig"))
            hide = isinstance(raw, dict) and raw.get("hide_listener_titles") is True
        except (OSError, ValueError):
            hide = False
        con = ndread.connect(row_factory=None)
        try:
            # 67: admins see every song by name, unless "Hide listeners' song titles from admins" is on. That switch hides the
            # names of listeners' songs, never that the songs are there.
            only, args = ndread.lib_sql("", None, con) if hide else (" 1 = 1", [])
            for path, title, artist, shown in con.execute(
                    "select path, title, artist, (" + only + ") from media_file where missing = 0", args):       # all-libraries: is it there
                path = str(path).replace("\\", "/")
                name = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
                ids.add(name)
                if shown:
                    rel[path.lower()] = stem[name] = (str(title or ""), str(artist or ""))
        finally:
            con.close()
        if not ids:
            raise ValueError("Navidrome's database has no song in it")
    except Exception as e:                                      # the page shows the file's own tags where there is no name
        _names.update(ids=None, tried=time.time(), why="%s: %s" % (type(e).__name__, str(e)[:200]))
        return _names
    _names.update(t=time.time(), rel=rel, stem=stem, ids=ids, tried=0.0, why="")
    return _names


def _own_tags(path):
    try:
        key = (str(path), os.stat(path).st_mtime_ns)
        if key not in _tags:
            from sonomill.tags import formats
            t = formats.read_names(path)
            _tags[key] = (t["title"], t["artist"])
        return _tags[key]
    except Exception:
        return "", ""


# ------------------------------------------------------------------------------------------------- the list
def _digest():
    import sonopaths
    return sonopaths.DIGEST


def _lib(lib=None):
    if lib is None:
        import sonopaths
        lib = sonopaths.LIB
    return Path(lib)


def found_covers(digest=None):
    """{run: record} of the covers "Find a cover" put in: the newest one of each song."""
    from sonomill.ops import cover_lookup as CL
    try:
        runs = CL.applied(digest or _digest())
    except Exception:
        return {}
    newest = {}
    for r in runs:
        if r.get("rel") and R._SAFE_ID.match(str(r["run"])):
            newest[r.get("key")] = r
    return {r["run"]: r for r in newest.values()}


def _older_than(row, s):
    """Is an AI cover's "applied" state newer than what the record says about the song? (written before there was a record)"""
    return not row or ((row["how"] != "ai" or bool(row.get("undone"))) and (s.get("t") or 0) > (row.get("t") or 0))


def items(covers=None, lib=None, digest=None, only=None):
    """Every cover Sonomill put into a song that is still in the library, and those taken out again, newest first.
    how: ai | crop | fill | official | found | earlier (written before there was a record; only its old picture tells).
    act: what the page offers: undo | again | crop (the old picture is gone, but the thumbnail is there) | "".
    only: one id, for the answer to an undo."""
    from sonomill.covers import ai as A
    from sonomill.covers import ai_review as V
    covers, lib = _covers(covers), _lib(lib)
    rows, st, songs = load(covers), A.load_state(covers), V.mp3_index(lib)
    if any(vid not in songs and (r.get("t") or 0) > V._MP3["t"] for vid, r in rows.items()):
        songs = V.mp3_index(lib, fresh=True)                    # a song that was downloaded since the last look
    olds, origs, outs, ais = (_files(covers / d) for d in ("backup", "orig", "undone", "ai-out"))
    seen = {}
    for vid, r in rows.items():
        seen[vid] = {"id": vid, "how": r["how"], "method": r.get("method"), "t": r.get("t") or 0,
                     "undone": bool(r.get("undone")), "bare": bool(r.get("bare"))}
    for vid, s in st.items():                                   # AI covers written before there was a record
        if s.get("status") == "applied" and R._SAFE_ID.match(vid) and _older_than(rows.get(vid), s):
            seen[vid] = {"id": vid, "how": "ai", "method": s.get("method"), "t": s.get("t") or 0, "undone": False, "bare": False}
    for vid, (at, _size) in olds.items():
        if vid not in seen and vid not in st and R._SAFE_ID.match(vid):
            seen[vid] = {"id": vid, "how": "earlier", "method": None, "t": int(at), "undone": False, "bare": False}
    out, names = [], _load_names()
    for vid, it in seen.items():
        if (only and vid != only) or (songs and vid not in songs):       # an empty index: the library drive isn't there
            continue
        old, how = vid in olds, it["how"]
        if it["undone"]:
            it["act"] = "again" if vid in (ais if how == "ai" else outs) else ""
        else:
            it["act"] = "undo" if old or it["bare"] else "crop" if vid in origs else ""
        it["old"] = old
        it["title"], it["artist"] = names["stem"].get(vid) or ("", "")
        out.append(it)
    from sonomill.ops import cover_lookup as CL
    for run, r in found_covers(digest).items():
        mine = seen.get(Path(r["rel"]).stem)
        if (only and run != only) or (mine and not mine["undone"] and mine["t"] > (r.get("at") or 0)):
            continue
        if CL.song_path(lib, r["rel"]) is None:
            continue
        undone = bool(r.get("undone"))
        if undone and CL.state(digest or _digest(), r["key"]).get("status") != "found":
            continue
        title, artist = names["rel"].get(str(r["rel"]).replace("\\", "/").lower()) or ("", "")
        out.append({"id": run, "how": "found", "method": None, "t": r.get("undone") or r.get("at") or 0, "undone": undone,
                    "bare": True, "old": False, "act": "again" if undone else "undo", "title": title, "artist": artist,
                    "rel": r["rel"]})
    out.sort(key=lambda i: i["t"], reverse=True)
    return out


def select(all_items, how="", order="new", q=""):
    kinds, q = GROUPS.get(how), " ".join(str(q or "").lower().split())
    res = [i for i in all_items if (not kinds or i["how"] in kinds)
           and (not q or q in ("%s %s %s" % (i["title"], i["artist"], i["id"])).lower())]
    return res[::-1] if order == "old" else res


def counts(all_items):
    by = {g: sum(1 for i in all_items if i["how"] in hows) for g, hows in GROUPS.items()}
    undone = sum(1 for i in all_items if i["undone"])
    return {"in": len(all_items) - undone, "undone": undone, "by": by}


def named(page, lib=None):
    """These covers with the song file's own tags where Navidrome's database had no name. For one page, or before a search."""
    from sonomill.covers import ai_review as V
    lib, out = _lib(lib), []
    for it in page:
        it = dict(it)
        rel = it.get("rel")
        if not it["title"]:
            path = lib / rel if rel else V.mp3_index(lib).get(it["id"])
            if path:
                it["title"], it["artist"] = _own_tags(path)
        out.append(it)
    return out


# ------------------------------------------------------------------------------------------------- undo
def _sha(data):
    return hashlib.sha1(data).hexdigest() if data else None


def _song(vid, lib):
    from sonomill.covers import ai_review as V
    mp3 = V._mp3(vid, lib)
    if mp3 is None:
        raise ValueError(GONE)
    return mp3, V._now_cover(mp3)


def undo(vid, covers=None, lib=None, digest=None):
    """Put the song's old picture back. Raises ValueError with a sentence for the page when that can't be done.
    A picture that someone else put in since is never overwritten. -> what to say"""
    from sonomill.covers import ai as A
    covers = _covers(covers)
    if vid in found_covers(digest):
        from sonomill.ops import cover_lookup as CL
        CL.undo(vid, _lib(lib), digest or _digest())
        return "The cover is out of the song again."
    row, s = load(covers).get(vid) or {}, A.load_state(covers).get(vid) or {}
    if s.get("status") == "applied" and _older_than(row, s):
        row = {"how": "ai", "method": s.get("method")}
    bak = covers / "backup" / (vid + ".jpg")
    if not row and not s and bak.exists():
        row = {"how": "earlier"}
    if not row or row.get("undone"):
        raise ValueError("That cover has no decision to undo.")
    mp3, now = _song(vid, lib)
    if row.get("sha") and _sha(now) != row["sha"]:
        raise ValueError(CHANGED)
    if not bak.exists() and not row.get("bare"):
        raise ValueError("There is no backup of the old cover, so it can't be put back.")
    if row["how"] != "ai" and now:
        keep = covers / "undone" / (vid + ".jpg")
        keep.parent.mkdir(parents=True, exist_ok=True)
        tmp = keep.with_name(keep.name + ".tmp")
        tmp.write_bytes(now)
        replace_retry(tmp, keep)
    old = bak.read_bytes() if bak.exists() else None
    if old:
        from sonomill.fetch import extsources
        extsources.embed_cover(mp3, old)
    else:
        from sonomill.ops import cover_lookup as CL
        CL._remove_picture(mp3)
    t = int(time.time())
    new = {"id": vid, "how": row["how"], "method": row.get("method"), "t": t, "sha": _sha(old), "undone": True}
    if row.get("bare"):
        new["bare"] = True
    _note(covers, new)
    if row["how"] == "ai":                                      # finished as far as the night job knows: it isn't painted again
        A.update_state(covers, {vid: dict(s, status="review", t=t, undone=t)})
    return "The old cover is back in the song."


def again(vid, covers=None, lib=None, digest=None):
    """Put a cover that was taken out back into its song. Raises ValueError like undo()."""
    from sonomill.covers import ai as A
    covers = _covers(covers)
    rec = found_covers(digest).get(vid)
    if rec:
        from sonomill.ops import cover_lookup as CL
        return CL.use(rec["key"], rec["rel"], _lib(lib), digest or _digest())["run"]
    row = load(covers).get(vid) or {}
    if not row.get("undone"):
        raise ValueError("That cover is in the song already.")
    mp3, now = _song(vid, lib)
    if _sha(now) != row.get("sha"):
        raise ValueError(CHANGED)
    if row["how"] == "ai":
        if not A.apply_one(vid, covers, lib, mp3=mp3):
            raise ValueError("The AI cover isn't there any more. Redo covers can paint a new one.")
        s = {k: v for k, v in (A.load_state(covers).get(vid) or {}).items() if k != "undone"}
        A.update_state(covers, {vid: dict(s, status="applied", t=int(time.time()))})
        return vid
    keep = covers / "undone" / (vid + ".jpg")
    try:
        data = keep.read_bytes()
    except OSError:
        raise ValueError("That cover isn't there any more. Redo covers can make a new one.")
    write(vid, mp3, data, row["how"], row.get("method"), covers)
    try:
        keep.unlink()
    except OSError:
        pass
    return vid


def plain_crop(vid, covers=None, lib=None):
    """For a cover whose old picture isn't kept any more: the middle of the original thumbnail. Undo then goes back to the
    cover that is in the song now."""
    covers = _covers(covers)
    src = R.original_path(vid, covers)
    if src is None:
        raise ValueError("The original thumbnail isn't there any more.")
    mp3, now = _song(vid, lib)
    row = load(covers).get(vid) or {}
    if row.get("sha") and _sha(now) != row["sha"]:
        raise ValueError(CHANGED)
    im = R._rgb(src)
    b = io.BytesIO()
    R.make_cpu_cover(im, "centre_crop", R.classify(im)[1]).save(b, "JPEG", quality=92)
    write(vid, mp3, b.getvalue(), "crop", "centre_crop", covers)
    return vid
