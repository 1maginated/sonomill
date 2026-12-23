"""Playlist files follow a song that moved (22 Dec 2026, roadmap 48g and 55).

Navidrome keeps a moved song in a playlist made in an app, but a playlist file (.m3u, .m3u8) in the library names its
songs by path, and Navidrome reads the file again: a line with the old path drops the song from that playlist (seen on
Navidrome 0.65). So whatever moves songs (rename_apply.py, better_copy.py) points those lines at the new path.

    repoint(lib, {old: new})   library-relative paths; rewrites only files with such a line, whole or not at all, and
                               keeps every other line, the encoding, the line ends, and whether a line was relative,
                               absolute or written with backslashes. Returns how many files changed.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from sonomill.core.durable import replace_retry

LISTS = (".m3u", ".m3u8")
_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")


def _norm(p) -> str:
    return os.path.normpath(str(p).replace("\\", "/")).replace("\\", "/").lower()


def _decode(raw):
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig"), "utf-8-sig"
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("latin-1"), "latin-1"


def _files(lib):
    for folder, dirs, names in os.walk(str(lib)):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for n in names:
            if n.lower().endswith(LISTS) and not n.startswith("."):
                yield Path(folder) / n


def _line(text, folder, lib, table):
    """The line with its song's new path, or None when it names no moved song."""
    s = text.strip()
    if not s or s.startswith("#") or "://" in s:
        return None
    absolute = s.startswith(("/", "\\")) or bool(_DRIVE.match(s))
    new = table.get(_norm(s if absolute else str(folder) + "/" + s))
    if new is None:
        return None
    out = str(Path(lib) / new) if absolute else os.path.relpath(str(Path(lib) / new), str(folder))
    out = out.replace("\\", "/")
    return out.replace("/", "\\") if "\\" in s and "/" not in s else out


def repoint(lib, moves) -> int:
    lib = Path(lib)
    table = {_norm(lib / old): new for old, new in dict(moves).items() if old != new}
    if not table or not lib.is_dir():
        return 0
    changed = 0
    for f in _files(lib):
        try:
            text, enc = _decode(f.read_bytes())
            hit, out = False, []
            for ln in text.splitlines(keepends=True):
                body = ln.rstrip("\r\n")
                new = _line(body, f.parent, lib, table)
                hit = hit or new is not None
                out.append(ln if new is None else new + ln[len(body):])
            if not hit:
                continue
            tmp = f.with_name("." + f.name + ".tmp")
            tmp.write_bytes("".join(out).encode(enc))
            replace_retry(tmp, f)
            changed += 1
        except (OSError, UnicodeEncodeError) as e:      # one unreadable list must not stop a rename that is done
            print("playlist %s not updated (%s)" % (f.name, type(e).__name__))
    return changed


def mirrors_follow(lib, moves) -> int:
    """After repoint: the listeners' own libraries and the shared collections hold links to the same files, so they
    follow too (accounts/library.py follow). moves also names a song whose file changed at the same path. Never raises."""
    try:
        from sonomill.accounts import library
        return library.follow(lib, moves)
    except Exception as e:
        print("listener libraries follow at the next sync (%s)" % type(e).__name__)
        return 0
