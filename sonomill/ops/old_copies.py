r"""Old copies of Sonomill's scripts that something still runs (roadmap 74, 22 Dec 2026). Read-only.

Before Sonomill had a scheduler, its playlist job ran from the music folder, with copies of a few scripts beside the songs.
Updates never reach such a copy. On one server the mixes missed eight updates and the taste sources were never read, and
nothing said so. This compares every script in the music folder, and every script a scheduled task runs from another folder,
with the app's own file of the same name.

Not reported: a copy with the same text (line ends and playlist addresses don't count), a short file that only starts the
app's own code, a script of your own whose name Sonomill doesn't use (also when another file of yours with that name lies in the
app folder), sync.ps1 and playlist.ps1 (they hold that server's playlist addresses), and a copy with KEEP in it, for one
you changed on purpose. A copy with every line of the app's file, where only one to three lines read differently (a model
name, a folder), is most likely your own change: it is mentioned, not warned about, until an update adds more.

    python -m sonomill.ops.old_copies        what it finds, with the full paths
"""
import difflib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import sonomill.ops  # noqa: F401  (puts the app folder on the import path)
import sonopaths  # noqa: E402
from sonomill.home import MANIFEST  # noqa: E402
from sonomill.moved import MOVED  # noqa: E402

KEEP = "sonomill: keep this copy"                    # a comment in the copy: "I changed this on purpose"
SMALL = 3                                            # changed lines that still look like the server's own setting
OWN_ADDRESSES = {"sync.ps1", "playlist.ps1"}
STARTS_THE_APP = re.compile(r"run_module\((?:.sonomill\.|(?:\w+\.)*module_for\()")     # old-name.py, and the forms before it
STARTER_LINES = 60                                   # a starter is a few lines; a whole old script can hold such a call too
SCRIPT_PATH = re.compile(r"[A-Za-z]:[\\/][^:\"'<>|?*\r\n]+?\.(?:py|ps1)\b|(?<![\w.])/[^\"'\s]+?\.(?:py|ps1)\b", re.I)


def _text(p):
    t = Path(p).read_bytes().decode("utf-8-sig", "replace").replace("\r\n", "\n")
    t = re.sub(r"list=[\w-]+", "list=PLAYLIST_ID", t)
    return "\n".join(line.rstrip() for line in t.split("\n")).strip()


def _starts_the_app(t):
    return t.count("\n") < STARTER_LINES and bool(STARTS_THE_APP.search(t))


def _changed_lines(copy, mine):
    """How many lines read differently when nothing was added or left out, else None (an old copy, or a real rewrite)."""
    a, b = copy.split("\n"), mine.split("\n")
    if len(a) != len(b):
        return None
    ops = [o for o in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if o[0] != "equal"]
    if any(tag != "replace" or i2 - i1 != j2 - j1 for tag, i1, i2, j1, j2 in ops):
        return None
    return sum(i2 - i1 for _tag, i1, i2, _j1, _j2 in ops)


def app_scripts(app=None):
    """{file name in lower case: path} of the app's scripts. One whose code moved into the package is known by its old name."""
    app = Path(app or sonopaths.NAV)
    out = {old.lower(): app / (mod.replace(".", "/") + ".py") for old, mod in MOVED.items()}
    out = {old: p for old, p in out.items() if p.is_file()}
    out.update((p.name.lower(), p) for pat in ("*.py", "*.ps1") for p in app.glob(pat) if p.name.lower() not in out)
    return out


def shipped(app):
    """The names, in lower case, of the files directly in the app folder that came with Sonomill: from the install's own list, or from
    git on a server that is a checkout. None when neither can say.
    30 Dec 2026: a server's own docker-watchdog.ps1, run by a task from its "local" folder, was called an old copy for weeks, because
    an older file of the same name lay in the app folder. Sonomill never had such a script, so no update was missing there."""
    try:
        files = json.loads((app / MANIFEST).read_text(encoding="utf-8"))["files"]
        return {str(f).lower() for f in files if "/" not in str(f)}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if not (app / ".git").exists():
        return None
    try:
        p = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "--", ":(glob)*.py", ":(glob)*.ps1"], cwd=str(app), capture_output=True,
                           timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    names = {n.lower() for n in p.stdout.decode("utf-8", "replace").split("\n") if n}
    return names if p.returncode == 0 and names else None


def paths_in(commands):
    """The scripts named in task command lines."""
    return [m.group(0) for c in commands for m in SCRIPT_PATH.finditer(str(c or ""))]


def find(app=None, music=None, commands=()):
    """[{"name", "path", "where": "music" | "task", "changed": unix time, "lines": n}], one per copy that differs. lines: how
    many lines read differently when that is all (at most SMALL), 0 for an old copy."""
    app = Path(app or sonopaths.NAV)
    music = Path(music or sonopaths.MUSIC)
    own = app_scripts(app)
    look = [(p, "music") for p in sorted(music.iterdir()) if p.suffix.lower() in (".py", ".ps1")] if music.is_dir() else []
    look += [(Path(p), "task") for p in paths_in(commands)]
    out, seen, ours = [], set(), False
    for p, where in look:
        mine = own.get(p.name.lower())
        try:
            if not mine or p.name.lower() in OWN_ADDRESSES or p.resolve() in seen or p.resolve().parent == app.resolve():
                continue
            seen.add(p.resolve())
            t, m = _text(p), _text(mine)
            if KEEP in t or _starts_the_app(t) or t == m:
                continue
            if mine.parent == app:                   # asked only when there is something to warn about
                ours = shipped(app) if ours is False else ours
                if ours is not None and mine.name.lower() not in ours:
                    continue                         # not Sonomill's: both files are this server's own
            n = _changed_lines(t, m)
            few = n if n and n <= SMALL and n * 5 <= len(m.split("\n")) else 0     # of a five-line script, one line is a lot
            out.append({"name": p.name, "path": str(p), "where": where, "changed": p.stat().st_mtime, "lines": few})
        except OSError:                              # gone, or another account's file
            continue
    return out


def health_row(commands=(), app=None, music=None, now=None):
    """The health check, or None when there is no old copy. File names only: alerts go through a push service."""
    every = find(app, music, commands)
    if not every:
        return None
    now = now or time.time()
    rows, few = [r for r in every if not r["lines"]], [r for r in every if r["lines"]]
    small = " ".join("%s differs from the app's in %s: if that is your own change, all is well." % (
        r["name"], "one line" if r["lines"] == 1 else "%d lines" % r["lines"]) for r in few[:5])
    if not rows:
        return {"key": "feed:old-copies", "name": "old script copies", "level": "info", "sig": "",
                "text": small + " Updates don't reach a copy, so this turns into a warning when an update changes more."}

    def one(r):
        days = int((now - r["changed"]) // 86400)
        return "%s (%s, last changed %s)" % (r["name"], "in the music folder" if r["where"] == "music" else "run by a scheduled task",
                                             "today" if days < 1 else "%d day%s ago" % (days, "" if days == 1 else "s"))
    return {"key": "feed:old-copies", "name": "old script copies", "level": "warn", "sig": ",".join(sorted(r["name"] for r in rows)),
            "text": "Updates don't reach %s: %s. docs/UPDATING.md says what to do (\"Old copies of Sonomill's scripts\")." % (
                "this old copy of a Sonomill script" if len(rows) == 1 else "these old copies of Sonomill scripts",
                ", ".join(one(r) for r in rows[:5]) + (" and %d more" % (len(rows) - 5) if len(rows) > 5 else "")) + (" " + small if small else "")}


def main():
    rows = find()
    for r in rows:
        print("%s  (last changed %s%s)" % (r["path"], time.strftime("%Y-%m-%d", time.localtime(r["changed"])),
                                           ", only %d line%s different" % (r["lines"], "" if r["lines"] == 1 else "s") if r["lines"] else ""))
    n = sum(1 for r in rows if not r["lines"])
    print("%d old cop%s in the music folder." % (n, "y" if n == 1 else "ies"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
