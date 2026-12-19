"""Library > Following (19 Dec 2026, roadmap 53 step 2): follow artists and see their new releases (pages/following.js).

Data: digest/follows.json and digest/new-releases.json, kept by sonomill/ops/follow.py (docs/designs/follow-artists-53.md).
The nightly run looks for new releases (run-digest.ps1 and the scheduler's nightly-digest job, step "follow"); Check now
does the same in the background. Following and unfollowing only change the follow list, and Clear only takes releases off
the list (they stay seen, so they never come back), so none of these asks first. Nothing here downloads: getting a
release is step 3.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import os
import re
import subprocess
import time

import common as c

ID = "follow_artists"
TITLE = "Following"
ORDER = 36
TTL = 15
PAGE, TAB, SLOT, ICON = "library", "follow", "main", "users"

LIST_MAX = 300
NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_job = {"p": None, "t": 0.0}


def _f():
    from sonomill.ops import follow
    return follow


def _digest():
    return _P(c.DIGEST)


def log_file():
    return _digest() / "follow-check.log"


def running() -> bool:
    p = _job["p"]
    return bool(p and p.poll() is None)


def _tail(n=4):
    try:
        lines = log_file().read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return [line for line in lines if line.strip()][-n:]


def get():
    f = _f()
    artists = f.load(_digest()).get("artists") or []
    rep = f.load_report(_digest())
    items = [i for i in rep.get("items") or [] if isinstance(i, dict)]
    out = [i for i in items if not i.get("upcoming")]
    data = {"artists": [{"id": a.get("id"), "name": a.get("name"), "about": a.get("about") or "", "since": a.get("since")}
                        for a in artists],
            "items": items[:LIST_MAX], "more": max(0, len(items) - LIST_MAX), "at": rep.get("at"),
            "failed": rep.get("failed") or [], "running": running(), "log": _tail() if running() or _job["t"] else []}
    if not artists:
        return {"status": "info", "summary": "Not following anyone yet", "data": data,
                "blocks": [{"type": "text", "text": "Follow an artist on Library > Following to hear about new releases."}]}
    summary = "%d new release%s from %d followed artist%s" % (len(out), "" if len(out) == 1 else "s", len(artists),
                                                             "" if len(artists) == 1 else "s")
    return {"status": "warn" if data["failed"] else "ok", "summary": summary, "data": data,
            "blocks": [{"type": "stats", "items": [c.stat("Following", len(artists)), c.stat("New releases", len(out))]}]}


def _start(ctx):
    lf = log_file()
    lf.parent.mkdir(parents=True, exist_ok=True)
    with open(lf, "a", encoding="utf-8") as log:
        log.write("\n[%s] check started\n" % time.strftime("%Y-%m-%d %H:%M"))
        log.flush()
        _job.update(p=subprocess.Popen([_sys.executable, "-m", "sonomill.ops.follow", "check"], cwd=str(c.NAV),
                                       stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NO_WIN,
                                       env=dict(os.environ, PYTHONIOENCODING="utf-8")),
                    t=time.time())
    ctx.log("following: check started")


def _name(body):
    v = str(body.get("name") or "").strip()
    if not v or len(v) > 200 or re.search(r"[\x00-\x1f\x7f]", v):
        raise ValueError("Type an artist's name.")
    return v


def act(action, body, ctx):
    """find {name}: MusicBrainz artists with that name (namesakes told apart by MusicBrainz's own note).
    follow {id, name}: follow that artist from today. unfollow {id}. check: look for new releases now, in the background.
    clear {rg}: take one release off the list; clear_all: take them all off. None of these downloads or asks first."""
    body = body if isinstance(body, dict) else {}
    f = _f()
    try:
        if action == "find":
            hits = f.find(_name(body))
            return 200, {"ok": True, "artists": hits,
                         "message": "" if hits else "MusicBrainz found no artist by that name, or didn't answer. Check the spelling and try again."}
        if action == "follow":
            mbid = str(body.get("id") or "")
            if not f.MBID_RE.match(mbid):
                return 400, {"error": "Pick the artist from the list."}
            e = f.add(name=str(body.get("name") or "")[:200], mbid=mbid, digest=_digest())
            ctx.log("following: %s" % e["name"][:120])
            return 200, {"ok": True, "artist": e, "message": "Following %s. Releases from today on show up here." % e["name"]}
        if action == "unfollow":
            mbid = str(body.get("id") or "")
            if not f.MBID_RE.match(mbid):
                return 400, {"error": "Pick the artist from the list."}
            if not f.remove(mbid, _digest()):
                return 404, {"error": "Not following that artist."}
            ctx.log("following: stopped %s" % mbid)
            return 200, {"ok": True, "message": "Stopped following. Their releases already on the list stay until you clear them."}
        if action == "check":
            if running():
                return 409, {"error": "A check is already running."}
            if not f.load(_digest()).get("artists"):
                return 400, {"error": "Follow an artist first."}
            _start(ctx)
            return 200, {"ok": True, "running": True, "message": "Looking for new releases. The list updates when it ends."}
        if action == "clear":
            rg = str(body.get("rg") or "")
            if not f.MBID_RE.match(rg):
                return 400, {"error": "Pick a release from the list."}
            n = f.clear([rg], _digest())
            return 200, {"ok": True, "changed": bool(n), "message": "Cleared." if n else "Already gone."}
        if action == "clear_all":
            n = f.clear(None, _digest())
            ctx.log("following: cleared %d" % n)
            return 200, {"ok": True, "message": "Cleared %d release%s." % (n, "" if n == 1 else "s")}
    except ValueError as e:
        return 400, {"error": str(e)[:300]}
    except Exception as e:                    # MusicBrainz unreachable and the like
        return 502, {"error": "MusicBrainz couldn't be asked just now (%s). Try again in a minute." % type(e).__name__}
    return 404, {"error": "unknown action"}
