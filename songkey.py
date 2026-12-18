r"""songkey.py - the one key Sonomill knows a song by (roadmap 48a, 17 Dec 2026). Standard library only.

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
"""
from __future__ import annotations

import hashlib
import os
import re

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


def of(path, root=None) -> str:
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
    """{key: path} of every song the vector jobs (embed-songs.py, embed-opening.py) and similar.py work on, in order:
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
