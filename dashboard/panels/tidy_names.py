"""Library > Tidy names (18 Dec 2026, roadmap 48g step 3): rename the songs the owner brought with them, from their tags.

Page: pages/tidynames.js. Design: docs/designs/rename-48g.md.
  preview {template}   runs `python -m sonomill.ops.rename_plan --template ...` in the background (read only, no question)
  rename {}            runs `python -m sonomill.ops.rename_apply --apply`: asks first, and refuses while the 48c switch
                       ("Write tags into songs Sonomill didn't add") is off, while another job here runs, or when the preview is over a day old
  undo {}              runs `python -m sonomill.ops.rename_apply --undo` for the newest rename not undone yet: asks first
Every rename keeps digest/rename-undo-<time>.json and pins each song's key (songkey), so plays, tags and mixes stay.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import json
import os
import re
import subprocess
import time

import common as c

ID = "tidy_names"
TITLE = "Tidy names"
ORDER = 35
TTL = 15
PAGE, TAB, SLOT, ICON = "library", "names", "main", "folder"

FIELDS = ("artist", "albumartist", "album", "title", "track", "disc", "year")
TEMPLATE = "{albumartist}/{album}/{disc}{track} {title}"
ROWS_MAX = 300
PREVIEW_MAX_AGE = 86400
NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_job = {"p": None, "what": "", "t": 0.0}
JOBS = {"preview": "Making the preview", "rename": "Renaming", "undo": "Putting names back"}


def _digest():
    return _P(c.DIGEST)


def preview_file():
    return _digest() / "rename-preview.json"


def log_file():
    return _digest() / "rename.log"


def switch_on() -> bool:
    try:
        from sonomill.tags import ownership
        return ownership.write_others()
    except Exception:
        return False


def running() -> bool:
    p = _job["p"]
    return bool(p and p.poll() is None)


def last_rename():
    """The newest undo file: {"name", "at", "status", "moved", "undone"} or None."""
    files = sorted(_digest().glob("rename-undo-*.json"), key=lambda p: p.name, reverse=True) if _digest().is_dir() else []
    for f in files:
        d = c.read_json(f, None)
        if isinstance(d, dict):
            return {"name": f.name, "at": d.get("at"), "status": d.get("status"), "moved": d.get("moved", 0),
                    "undone": d.get("undone", 0)}
    return None


def valid_template(t) -> bool:
    if not isinstance(t, str) or not t.strip() or len(t) > 200 or "{title}" not in t:
        return False
    if any(ch in t for ch in '\\:*?"<>|') or ".." in t or t.startswith("/"):
        return False
    return all(f in FIELDS for f in re.findall(r"\{(\w*)\}", t)) and t.count("{") == t.count("}")


def _tail(n=8):
    try:
        lines = log_file().read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return [l for l in lines if l.strip()][-n:]


def get():
    rep = c.read_json(preview_file(), None)
    data = {"running": running(), "job": JOBS.get(_job["what"], "") if running() else "", "switch": switch_on(),
            "log": _tail() if running() or _job["t"] else [], "last": last_rename(), "fields": list(FIELDS),
            "default_template": TEMPLATE, "preview": None}
    if isinstance(rep, dict) and isinstance(rep.get("counts"), dict):
        rows = [r for r in rep.get("rows") or [] if isinstance(r, dict) and r.get("status") != "same"]
        age = time.time() - (rep.get("at") or 0)
        data["preview"] = {"at": rep.get("at"), "template": rep.get("template") or TEMPLATE, "files": rep.get("files", 0),
                           "counts": rep["counts"], "rows": rows[:ROWS_MAX], "more": max(0, len(rows) - ROWS_MAX),
                           "stale": age > PREVIEW_MAX_AGE}
    moves = (data["preview"] or {}).get("counts", {}).get("move", 0)
    summary = "No preview yet" if not data["preview"] else ("%d songs would move" % moves if moves else "Every name already fits")
    return {"status": "info", "summary": summary, "data": data,
            "blocks": [{"type": "text", "text": summary + ". Library > Tidy names shows the preview."}]}


def _start(what, args, ctx):
    f = log_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "a", encoding="utf-8") as log:
        log.write("\n[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M"), JOBS[what].lower()))
        log.flush()
        _job.update(p=subprocess.Popen([_sys.executable, "-m"] + args, cwd=str(c.NAV), stdout=log, stderr=subprocess.STDOUT,
                                       stdin=subprocess.DEVNULL, creationflags=NO_WIN,
                                       env=dict(os.environ, PYTHONIOENCODING="utf-8")),
                    what=what, t=time.time())
    ctx.log("tidy names: %s" % JOBS[what].lower())


def act(action, body, ctx):
    body = body if isinstance(body, dict) else {}
    if action not in JOBS:
        return 404, {"error": "unknown action"}
    if running():
        return 409, {"error": "%s already. Wait for it to finish." % JOBS[_job["what"]]}
    if action == "preview":
        t = body.get("template") or TEMPLATE
        if not valid_template(t):
            return 400, {"error": "The layout needs {title} and can use " + ", ".join("{%s}" % f for f in FIELDS) + ", with / between folders."}
        _start("preview", ["sonomill.ops.rename_plan", "--template", t], ctx)
        return 200, {"ok": True, "running": True, "message": "Making the preview. Nothing moves."}
    if action == "rename":
        if not switch_on():
            return 400, {"error": "Renaming touches songs Sonomill didn't add. Turn on \"Write tags into songs Sonomill didn't add\" on Library > Overview first."}
        rep = c.read_json(preview_file(), None)
        moves = (rep or {}).get("counts", {}).get("move", 0) if isinstance(rep, dict) else 0
        if not moves:
            return 400, {"error": "The preview has nothing to rename. Make a preview first."}
        if time.time() - (rep.get("at") or 0) > PREVIEW_MAX_AGE:
            return 400, {"error": "The preview is more than a day old. Make a fresh one first."}
        ctx.need_confirm(body, "Rename %d %s you brought with you, from their tags, into %s? Each song keeps its plays, tags "
                         "and mixes, nothing is written into the files, and Undo last rename puts every name back."
                         % (moves, "song" if moves == 1 else "songs", rep.get("template") or TEMPLATE))
        _start("rename", ["sonomill.ops.rename_apply", "--apply"], ctx)
        return 200, {"ok": True, "running": True, "message": "Renaming. Navidrome picks up the new names on its next scan."}
    last = last_rename()
    if not last or last["status"] == "undone":
        return 400, {"error": "There is no rename to undo."}
    ctx.need_confirm(body, "Put back the names from the last rename (%d %s)? Each song keeps its plays, tags and mixes."
                     % (last["moved"] or 0, "song" if last["moved"] == 1 else "songs"))
    _start("undo", ["sonomill.ops.rename_apply", "--undo"], ctx)
    return 200, {"ok": True, "running": True, "message": "Putting the old names back."}
