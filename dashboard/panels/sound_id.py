"""Library > Recognise (19 Dec 2026, roadmap 48e step 2): songs recognised by their sound, and their tags written on
your word (pages/recognise.js).

Reads digest/sound-id.json, which `python -m sonomill.tags.soundid scan` writes: for songs whose title or artist is
missing or a placeholder, the title, artist and album AcoustID and MusicBrainz suggest from the audio itself. Scan now
runs that scan in the background (it sends fingerprints to AcoustID and writes no song). Write tags asks first, then
writes the accepted suggestions through sonomill.tags.soundid.apply, only into songs the 48c switch lets Sonomill write
and only when a file hasn't changed since the scan; Undo puts the old tags back. Dismiss keeps a suggestion off the list.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import os
import subprocess
import time

import common as c

ID = "sound_id"
TITLE = "Recognise songs"
ORDER = 35
TTL = 15
PAGE, TAB, SLOT, ICON = "library", "recognise", "main", "headphones"

LIST_MAX = 400
NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_job = {"p": None, "t": 0.0}


def _sid():
    from sonomill.tags import soundid
    return soundid


def _switch_on():
    try:
        from sonomill.tags import ownership
        return ownership.write_others()
    except Exception:
        return False


def _digest():
    return _P(c.DIGEST)


def log_file():
    return _digest() / "sound-id.log"


def running() -> bool:
    p = _job["p"]
    return bool(p and p.poll() is None)


def _tail(n=6):
    try:
        lines = log_file().read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return [line for line in lines if line.strip()][-n:]


def get():
    sid = _sid()
    rep = c.read_json(sid.report_path(_digest()), None)
    try:
        recent = sid.recent(_digest(), 10)
    except Exception:
        recent = []
    data = {"scanned": isinstance(rep, dict), "running": running(), "log": _tail() if running() or _job["t"] else [],
            "write_others": _switch_on(), "recent": recent}
    if not isinstance(rep, dict):
        data.update(items=[], problem="", at=None, checked=0, skipped={}, more=0)
        return {"status": "info", "summary": "No scan yet", "data": data,
                "blocks": [{"type": "text", "text": "No sound scan yet. Scan now on Library > Recognise."}]}
    items = [i for i in rep.get("items") or [] if isinstance(i, dict)]
    data.update(items=items[:LIST_MAX], more=max(0, len(items) - LIST_MAX), problem=rep.get("problem") or "",
                at=rep.get("at"), checked=rep.get("checked", 0), skipped=rep.get("skipped") or {})
    if data["problem"]:
        return {"status": "warn", "summary": data["problem"], "data": data, "blocks": []}
    summary = "Nothing to recognise" if not items else "%d song%s recognised by their sound" % (
        len(items), "" if len(items) == 1 else "s")
    return {"status": "ok", "summary": summary, "data": data,
            "blocks": [{"type": "stats", "items": [c.stat("Recognised", len(items))]}]}


def _start(ctx):
    lf = log_file()
    lf.parent.mkdir(parents=True, exist_ok=True)
    with open(lf, "a", encoding="utf-8") as log:
        log.write("\n[%s] scan started\n" % time.strftime("%Y-%m-%d %H:%M"))
        log.flush()
        _job.update(p=subprocess.Popen([_sys.executable, "-m", "sonomill.tags.soundid", "scan"], cwd=str(c.NAV),
                                       stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NO_WIN,
                                       env=dict(os.environ, PYTHONIOENCODING="utf-8")),
                    t=time.time())
    ctx.log("recognise: scan started")


def _plural(n, one, many):
    return one if n == 1 else many


def act(action, body, ctx):
    """scan: the scan in the background (fingerprints go to AcoustID; no song is written). write {paths}: write the
    suggested tags into those songs, after asking. undo {run}: put the old tags back, after asking. dismiss {path}:
    keep a suggestion off the list (no song changes, so no question)."""
    body = body if isinstance(body, dict) else {}
    sid = _sid()
    if action == "scan":
        if running():
            return 409, {"error": "A scan is already running."}
        _start(ctx)
        return 200, {"ok": True, "running": True,
                     "message": "Listening to songs with missing tags. No song is changed; the list updates when it ends."}
    if action == "write":
        paths = body.get("paths")
        if not isinstance(paths, list) or not paths or len(paths) > 500 or not all(isinstance(p, str) and p for p in paths):
            return 400, {"error": "Pick the songs to write first."}
        n = len(paths)
        ctx.need_confirm(body, "Write the found title, artist and album into %d %s? Undo on this page puts the old "
                         "tags back." % (n, _plural(n, "song", "songs")))
        try:
            res = sid.apply(c.LIB, _digest(), paths)
        except Exception as e:
            return 500, {"error": "Tags couldn't be written (%s). No undo was needed for the songs not reached." % type(e).__name__}
        bits = ["Wrote tags into %d %s." % (len(res["written"]), _plural(len(res["written"]), "song", "songs"))]
        if res["left_alone"]:
            bits.append("%d left as %s: Sonomill didn't add %s, and Library > Tagging \"Write tags into songs Sonomill "
                        "didn't add\" is off." % (len(res["left_alone"]), _plural(len(res["left_alone"]), "it is", "they are"),
                                                    _plural(len(res["left_alone"]), "it", "them")))
        if res["changed"]:
            bits.append("%d changed since the scan, so left alone; scan again to check %s." % (
                len(res["changed"]), _plural(len(res["changed"]), "it", "them")))
        if res["missing"]:
            bits.append("%d no longer on the list or in the library." % len(res["missing"]))
        ctx.log("recognise: %s wrote %d, left %d, changed %d" % (res["run"], len(res["written"]), len(res["left_alone"]),
                                                               len(res["changed"])))
        return 200, dict(res, ok=True, message=" ".join(bits))
    if action == "undo":
        run = str(body.get("run") or "")
        fix = next((r for r in sid.recent(_digest(), 50) if r["run"] == run), None)
        if not fix:
            return 404, {"error": "That change isn't on record."}
        ctx.need_confirm(body, "Put back the tags these %d %s had before? A song edited since keeps its new tags." % (
            fix["songs"], _plural(fix["songs"], "song", "songs")))
        try:
            res = sid.undo(c.LIB, _digest(), run)
        except sid.Refused as e:
            return 400, {"error": str(e)}
        ctx.log("recognise: undid %s, %d back" % (run, len(res["restored"])))
        msg = "Put back the old tags of %d %s." % (len(res["restored"]), _plural(len(res["restored"]), "song", "songs"))
        if res["changed"]:
            msg += " %d had been edited since and kept their tags." % len(res["changed"])
        return 200, dict(res, ok=True, message=msg)
    if action == "dismiss":
        path = body.get("path")
        if not isinstance(path, str) or not path or len(path) > 2000:
            return 400, {"error": "Pick a song from the list."}
        gone = sid.dismiss(_digest(), path)
        return 200, {"ok": True, "changed": gone, "message": "Off the list." if gone else "Already off the list."}
    return 404, {"error": "unknown action"}
