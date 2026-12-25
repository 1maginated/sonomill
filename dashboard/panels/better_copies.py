"""Library > File check, the card "Better copies by themselves" (25 Dec 2026, roadmap 55 step 3; pages/bettercopies.js).

The switch, how many songs a night, the list of what it would do, and the nights it worked with an Undo for each song and for the
whole night. The work is sonomill/ops/better_night.py; this panel starts its list in the background and never swaps by itself.
The switch goes on only from a list the owner could look at: with none from the last week, pressing it makes the list first.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import os
import subprocess
import threading
import time

import common as c

ID = "better_copies"
TITLE = "Better copies by themselves"
ORDER = 35
TTL = 10
PAGE, TAB, SLOT, ICON = "library", "health", "main", "layers"

NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LIST_MAX = 200
_job = {"p": None}
_undo = {"t": None, "night": None, "note": ""}


def _bn():
    from sonomill.ops import better_night
    return better_night


def _digest():
    return _P(c.DIGEST)


def _log_file():
    return _digest() / "better-copies.log"


def looking() -> bool:
    p = _job["p"]
    return bool(p and p.poll() is None)


def undoing():
    t = _undo["t"]
    return _undo["night"] if t and t.is_alive() else None


def get():
    B = _bn()
    s, st = B.settings(), B.state(_digest())
    rows = [r for r in st.get("rows") or [] if isinstance(r, dict)]
    count = {v: sum(1 for r in rows if r.get("verdict") == v) for v in ("same", "doubt", "unsure", "different", "blocked")}
    running = st.get("running") if looking() and isinstance(st.get("running"), dict) else None
    data = {"on": s["on"], "per_night": s["per_night"], "most": B.MOST, "at": st.get("at"), "left": st.get("left") or 0,
            "note": st.get("note") or "", "fresh": B.fresh(st), "looking": looking(), "running": running, "counts": count,
            "rows": [{k: r.get(k) for k in ("id", "old", "new", "title", "artist", "from", "better", "to", "verdict", "why")}
                     for v in ("same", "doubt", "unsure", "blocked", "different") for r in rows if r.get("verdict") == v][:LIST_MAX],
            "total": len(rows), "nights": B.nights(_digest(), 10), "undoing": undoing(), "undo_note": _undo["note"],
            "failed": bool(_job["p"] is not None and not looking() and _job["p"].poll() not in (0, None))}
    return {"status": "ok", "summary": "%s, %d ready" % ("on" if s["on"] else "off", count["same"]), "data": data, "blocks": []}


def _look(ctx):
    f = _log_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "a", encoding="utf-8") as log:
        log.write("\n[%s] list started\n" % time.strftime("%Y-%m-%d %H:%M"))
        log.flush()
        _job["p"] = subprocess.Popen([_sys.executable, "-m", "sonomill.ops.better_night", "--preview"], cwd=str(c.NAV), stdout=log,
                                     stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NO_WIN,
                                     env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    ctx.log("better copies: list started")


def _switch(body, ctx):
    B, on = _bn(), body.get("on")
    if not isinstance(on, bool):
        return 400, {"error": "Say on or off."}
    s = B.settings()
    if on and not s["on"]:
        st = B.state(_digest())
        if looking():
            return 409, {"error": "The list is still being made. Look through it, then switch this on."}
        if not B.fresh(st):
            _look(ctx)
            return 200, {"ok": True, "started": True, "message": "First, the list of what it would do. Nothing is changed. Switch this on once you have looked through it."}
        n = len(B.ready(st))
        what = "%d %s ready now." % (n, "song is" if n == 1 else "songs are") if n else "No song is ready now; it waits for new albums."
        ctx.need_confirm(body, "Let Sonomill use better copies by itself? %s Each night it replaces up to %d songs it added with the same "
                         "recording from your albums. Plays, likes and playlists stay, your own files aren't changed, and the old "
                         "files wait in the duplicates quarantine, so it takes some space. Undo is on this page." % (what, s["per_night"]))
    B.save(on=on)
    ctx.log("better copies switched %s" % ("on" if on else "off"))
    return 200, {"ok": True, "message": "On. The first songs are swapped tonight." if on else "Off. Songs swapped before stay as they are."}


def _run_undo(night, log):
    try:
        r = _bn().undo_night(night, c.LIB, _digest())
        _undo["note"] = "%d old %s back." % (r["back"], "file is" if r["back"] == 1 else "files are") + \
            (" Left as they are: %s" % "; ".join(r["left"][:3]) if r["left"] else "")
        log("better copies: undid %d of the night %s" % (r["back"], night))
    except Exception as e:
        _undo["note"] = "It stopped early (%s). What was put back so far stays." % type(e).__name__


def _undo_night(body, ctx):
    night = body.get("night")
    g = next((n for n in _bn().nights(_digest(), 10) if n["night"] == night), None)
    if not g or not g["swapped"]:
        return 404, {"error": "There is nothing left to undo for that night."}
    if undoing():
        return 409, {"error": "Another night is being undone. Wait until that ends."}
    ctx.need_confirm(body, "Put the old files of %d %s back? Plays, likes and playlists stay, and %s swapped again by %s."
                     % ((g["swapped"],) + (("song", "it isn't", "itself") if g["swapped"] == 1 else ("songs", "they aren't", "themselves"))))
    _undo.update(night=night, note="", t=threading.Thread(target=_run_undo, args=(night, ctx.log), daemon=True))
    _undo["t"].start()
    return 200, {"ok": True, "started": True, "message": "Putting the old files back."}


def _undo_song(body, ctx):
    run = body.get("run")
    s = next((x for n in _bn().nights(_digest(), 10) for x in n["songs"] if x["run"] == run and x["status"] == "done"), None)
    if not s:
        return 404, {"error": "That swap isn't on record, or was undone already."}
    ctx.need_confirm(body, "Put the old file of %s back in its place? The song keeps its plays, likes and playlists, and isn't swapped "
                     "again by itself." % s["old"])
    from sonomill.ops import health_fix
    try:
        res = health_fix.undo(run, c.LIB, _digest())
    except ValueError as e:
        return 400, {"error": str(e)}
    ctx.log("better copies: undid %s" % run)
    return (200 if res["ok"] else 400), dict(res, error=None if res["ok"] else res["message"])


def act(action, body, ctx):
    """look: make the list in the background; it only reads. switch {on}: on asks first and needs a recent list. limit {n}: songs a
    night. undo {run}: one song's old file back; undo_night {night}: all of one night's. Both ask first."""
    body = body if isinstance(body, dict) else {}
    if action == "look":
        if looking():
            return 409, {"error": "The list is being made already."}
        _look(ctx)
        return 200, {"ok": True, "message": "Listening to the songs you have twice. Nothing is changed."}
    if action == "switch":
        return _switch(body, ctx)
    if action == "limit":
        try:
            s = _bn().save(per_night=body.get("n") if body.get("n") is not None else 0)
        except ValueError as e:
            return 400, {"error": str(e)}
        ctx.log("better copies: up to %d a night" % s["per_night"])
        return 200, {"ok": True, "message": "Up to %d a night." % s["per_night"]}
    if action == "undo":
        return _undo_song(body, ctx)
    if action == "undo_night":
        return _undo_night(body, ctx)
    return 404, {"error": "unknown action"}
