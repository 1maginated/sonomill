r"""songkey - the one key Sonomill knows a song by (roadmap 48a, 17 Dec 2026). Standard library only.

Plays, mixes, tags and taste data are all kept per song key. Until now every script took the file name without ".mp3",
which works for the songs Sonomill adds (named by their YouTube id, or sc-/bc-/bcp- for SoundCloud and Bandcamp) but
not for a library someone brings along: "01 Intro.flac" sits in many album folders, and other formats kept their
extension in the key.

    of(path)   the key of one song, from a library-relative path ("FULL PLAYLIST V2/abc.mp3", the form Navidrome
               stores), an absolute path under the library, or a bare key ("abc")

  * Every MP3 keeps the key it had (the file name without ".mp3"), so no play, like or mix history moves.
  * Any other audio file named by a Sonomill id (YouTube id, sc-/bc-/bcp- key) gets that id, like its MP3 would.
  * Any other audio file gets "f-" and 16 hex characters of a hash of its path inside the library (forward slashes,
    lower case), so two "01 Intro.flac" files in different folders are two songs. Moving or renaming such a file
    starts its history in Sonomill over (the owner's choice, 17 Dec 2026).
  * Anything else (no extension, or not audio) is returned as its file name, as before.
  * A song Sonomill renamed itself keeps the key it had (roadmap 48g step 2, 18 Dec 2026): the renamer pins the old
    key to the new path, and of() answers a pinned path with that key before any rule above. Plays, vectors, tag undo
    files, mixes and every other store keyed by song keep working without being rewritten. A song moved by hand is
    not pinned. The pins live in one file, nav/song-key-pins.json ({"pins": {library path in lower case: key}}):

    pin({old path: new path})   records the moves; returns {new path: key}
    unpin(paths)                forgets pins, for songs that are gone; returns how many went
    (the renamer's undo pins the reverse moves, so a song renamed twice and undone once keeps its key)
    pins()                      {path: key}, read again when the file changes
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from sonomill.core.durable import replace_retry

AUDIO = {".mp3", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".mp4", ".aac", ".wav", ".aiff", ".aif", ".wma", ".webm"}
YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
SOURCE_KEY = re.compile(r"^(sc|bc|bcp)-[A-Za-z0-9_-]{1,64}$")
_DRIVE = re.compile(r"^[A-Za-z]:/")


def is_sonomill_id(stem) -> bool:
    s = str(stem or "")
    return bool(YOUTUBE_ID.match(s) or SOURCE_KEY.match(s))


def _library_root():
    try:
        import sonopaths
        return str(sonopaths.LIB)
    except Exception:
        return ""


def relative(path, root=None) -> str:
    """The path inside the library, with forward slashes and in lower case."""
    p = str(path).replace("\\", "/")
    if _DRIVE.match(p) or p.startswith("/"):
        base = str(root if root is not None else _library_root()).replace("\\", "/").rstrip("/")
        if base and p.lower().startswith(base.lower() + "/"):
            p = p[len(base) + 1:]
    while p.startswith("./"):
        p = p[2:]
    return p.lstrip("/").lower()


def _pins_file():
    env = os.environ.get("SONO_KEY_PINS")
    if env:
        return env
    try:
        import sonopaths
        return os.path.join(str(sonopaths.NAV), "song-key-pins.json")
    except Exception:
        return ""


_cache = {"file": None, "stamp": None, "checked": 0.0, "pins": {}}
_lock = threading.Lock()
RECHECK = 2.0   # seconds between looks at the pin file's size and time


def _stamp(f):
    try:
        st = os.stat(f)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _read_pins(f) -> dict:
    try:
        with open(f, encoding="utf-8-sig") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return {}
    got = d.get("pins") if isinstance(d, dict) else None
    if not isinstance(got, dict):
        return {}
    return {str(k).lower(): str(v) for k, v in got.items() if str(k).strip() and str(v).strip()}


def pins(force=False) -> dict:
    """{library path in lower case: key} of every song Sonomill renamed."""
    f = _pins_file()
    now = time.monotonic()
    c = _cache
    if not force and c["file"] == f and now - c["checked"] < RECHECK:
        return c["pins"]
    stamp = _stamp(f) if f else None
    if force or c["file"] != f or stamp != c["stamp"]:
        c["pins"] = _read_pins(f) if stamp else {}
        c["file"], c["stamp"] = f, stamp
    c["checked"] = now
    return c["pins"]


def _save(f, table) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(f)), exist_ok=True)
    tmp = f + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"version": 1, "pins": dict(sorted(table.items()))}, fh, indent=1)
    replace_retry(tmp, f)
    pins(force=True)


def pin(moves, root=None) -> dict:
    """Record {old path: new path} moves made by Sonomill, so each song keeps its key. Call it before the files move:
    the key is worked out from the old path, pins included, so a song renamed twice keeps its first key. A move back
    to a path that already gives the same key drops the pin instead."""
    f = _pins_file()
    if not f:
        raise RuntimeError("no place to keep song key pins (sonopaths.NAV is not set)")
    with _lock:
        table = dict(pins(force=True))
        out = {}
        for old, new in dict(moves).items():
            key = of(old, root)
            new_rel = relative(new, root)
            table.pop(relative(old, root), None)
            table.pop(new_rel, None)
            if _plain(new, root) != key:
                table[new_rel] = key
            out[new_rel] = key
        _save(f, table)
        return out


def unpin(paths, root=None) -> int:
    f = _pins_file()
    if not f:
        return 0
    with _lock:
        table = dict(pins(force=True))
        gone = sum(1 for p in paths if table.pop(relative(p, root), None) is not None)
        if gone:
            _save(f, table)
        return gone


def of(path, root=None) -> str:
    name = str(path).replace("\\", "/").rsplit("/", 1)[-1]
    table = pins()
    if table and os.path.splitext(name)[1].lower() in AUDIO:
        key = table.get(relative(path, root))
        if key:
            return key
    return _plain(path, root)


def _plain(path, root=None) -> str:
    """The key from the path alone, without pins."""
    name = str(path).replace("\\", "/").rsplit("/", 1)[-1]
    stem, ext = os.path.splitext(name)
    ext = ext.lower()
    if ext == ".mp3":
        return stem
    if ext not in AUDIO:
        return name
    if is_sonomill_id(stem):
        return stem
    return "f-" + hashlib.sha1(relative(path, root).encode("utf-8")).hexdigest()[:16]



def _listed(p) -> bool:
    return p.suffix.lower() in AUDIO and not p.name.startswith(".") and p.is_file()


def songs_for_vectors(main_dir, root=None) -> dict:
    """{key: path} of every song the vector jobs (audio.embed_songs, audio.embed_opening) and discovery.similar work on, in order:
    Sonomill's own songs first (the main playlist folder and _store, then Sources), then every other song in the library
    (roadmap 48a, 18 Dec 2026), in any audio format. Sonomill's other folders (_trials, _quarantine, Discovery Trial,
    _playlists) are left out, as before. A key already taken keeps its first path."""
    from pathlib import Path
    main = Path(main_dir)
    lib = Path(root or _library_root() or main.parent)
    out = {}
    for d in (lib / "_store", main):
        if d.is_dir():
            for p in sorted(d.iterdir()):
                if _listed(p):
                    out.setdefault(of(p, str(lib)), p)
    src = lib / "Sources"
    if src.is_dir():
        for p in sorted(src.rglob("*")):
            if _listed(p):
                out.setdefault(of(p, str(lib)), p)
    try:
        from sonomill.tags import ownership
        own = ownership.folders()
    except Exception:
        own = {main.name.lower(), "_store", "_playlists", "_trials", "_quarantine", "discovery trial", "sources"}
    if lib.is_dir():
        for p in sorted(lib.rglob("*")):
            rel = p.relative_to(lib).parts
            if (len(rel) > 1 and rel[0].lower() in own) or any(x.startswith(".") for x in rel[:-1]):
                continue
            if _listed(p):
                out.setdefault(of(p, str(lib)), p)
    return out

if __name__ == "__main__":
    import sys
    for a in sys.argv[1:]:
        print("%s\t%s" % (of(a), a))
