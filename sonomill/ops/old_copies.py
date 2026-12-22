r"""Old copies of Sonomill's scripts that something still runs (roadmap 74, 22 Dec 2026). Read-only.

Before Sonomill had a scheduler, its playlist job ran from the music folder, with copies of a few scripts beside the songs.
Updates never reach such a copy. On one server the mixes missed eight updates and the taste sources were never read, and
nothing said so. This compares every script in the music folder, and every script a scheduled task runs from another folder,
with the app's own file of the same name.

Not reported: a copy with the same text (line ends and playlist addresses don't count), a short file that only starts the
app's own code, sync.ps1 and playlist.ps1 (they hold that server's playlist addresses), and a copy with KEEP in it, for one
you changed on purpose.

    python -m sonomill.ops.old_copies        what it finds, with the full paths
"""
import re
import sys
import time
from pathlib import Path

import sonomill.ops  # noqa: F401  (puts the app folder on the import path)
import sonopaths  # noqa: E402

KEEP = "sonomill: keep this copy"                    # a comment in the copy: "I changed this on purpose"
OWN_ADDRESSES = {"sync.ps1", "playlist.ps1"}
STARTS_THE_APP = re.compile(r"run_module\(.sonomill\.")
SCRIPT_PATH = re.compile(r"[A-Za-z]:[\\/][^:\"'<>|?*\r\n]+?\.(?:py|ps1)\b|(?<![\w.])/[^\"'\s]+?\.(?:py|ps1)\b", re.I)


def _text(p):
    t = Path(p).read_bytes().decode("utf-8-sig", "replace").replace("\r\n", "\n")
    t = re.sub(r"list=[\w-]+", "list=PLAYLIST_ID", t)
    return "\n".join(line.rstrip() for line in t.split("\n")).strip()


def app_scripts(app=None):
    """{file name in lower case: path} of the scripts in the app folder."""
    app = Path(app or sonopaths.NAV)
    return {p.name.lower(): p for pat in ("*.py", "*.ps1") for p in app.glob(pat)}


def paths_in(commands):
    """The scripts named in task command lines."""
    return [m.group(0) for c in commands for m in SCRIPT_PATH.finditer(str(c or ""))]


def find(app=None, music=None, commands=()):
    """[{"name", "path", "where": "music" | "task", "changed": unix time}], one per old copy."""
    app = Path(app or sonopaths.NAV)
    music = Path(music or sonopaths.MUSIC)
    own = app_scripts(app)
    look = [(p, "music") for p in sorted(music.iterdir()) if p.suffix.lower() in (".py", ".ps1")] if music.is_dir() else []
    look += [(Path(p), "task") for p in paths_in(commands)]
    out, seen = [], set()
    for p, where in look:
        mine = own.get(p.name.lower())
        try:
            if not mine or p.name.lower() in OWN_ADDRESSES or p.resolve() in seen or p.resolve().parent == app.resolve():
                continue
            seen.add(p.resolve())
            t = _text(p)
            if KEEP in t or STARTS_THE_APP.search(t) or t == _text(mine):
                continue
            out.append({"name": p.name, "path": str(p), "where": where, "changed": p.stat().st_mtime})
        except OSError:                              # gone, or another account's file
            continue
    return out


def health_row(commands=(), app=None, music=None, now=None):
    """The health check, or None when there is no old copy. File names only: alerts go through a push service."""
    rows = find(app, music, commands)
    if not rows:
        return None
    now = now or time.time()

    def one(r):
        days = int((now - r["changed"]) // 86400)
        return "%s (%s, last changed %s)" % (r["name"], "in the music folder" if r["where"] == "music" else "run by a scheduled task",
                                             "today" if days < 1 else "%d day%s ago" % (days, "" if days == 1 else "s"))
    return {"key": "feed:old-copies", "name": "old script copies", "level": "warn", "sig": ",".join(sorted(r["name"] for r in rows)),
            "text": "Updates don't reach %s: %s. docs/UPDATING.md says what to do (\"Old copies of Sonomill's scripts\")." % (
                "this old copy of a Sonomill script" if len(rows) == 1 else "these old copies of Sonomill scripts",
                ", ".join(one(r) for r in rows[:5]) + (" and %d more" % (len(rows) - 5) if len(rows) > 5 else ""))}


def main():
    rows = find()
    for r in rows:
        print("%s  (last changed %s)" % (r["path"], time.strftime("%Y-%m-%d", time.localtime(r["changed"]))))
    print("%d old cop%s in the music folder." % (len(rows), "y" if len(rows) == 1 else "ies"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
