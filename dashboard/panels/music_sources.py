"""Music sources (24 Dec 2026, roadmap 78e): Settings > Music sources. Where songs come from besides playlists: SoundCloud,
Bandcamp, their format, and what happens to a new song. The logic lives in sonomill/settings/sources.py; the sign-ins on the page
are the cookie settings of panels/keys.py. A save asks first and logs what changed.
Actions: save {"changes": {setting: value}}; purchases {} starts the download of the albums bought on Bandcamp (extsources
purchases) in the background, one at a time.
"""
import os
import subprocess
import sys as _sys
import time
from pathlib import Path as _P

import common as c
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))

ID = "music_sources"
TITLE = "Music sources"
ORDER = 18
TTL = 60
PAGE, TAB, SLOT, ICON = "settings", "sources", "main", "disc-3"
NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_job = {"p": None, "t": 0.0}


def log_file():
    return _P(c.DIGEST) / "bandcamp-purchases.log"


def running() -> bool:
    return bool(_job["p"] and _job["p"].poll() is None)


def _bought(d):
    """What the page says about the download: running, and how the last one ended since this dashboard started."""
    out = dict(d["purchases"], running=running(), done=None, last="")
    if _job["p"] and not out["running"]:
        out["done"] = _job["p"].returncode == 0
        try:
            lines = [x.strip() for x in log_file().read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
            out["last"] = lines[-1][:200] if lines else ""
        except OSError:
            pass
    return out


def get():
    from sonomill.settings import sources as S
    d = S.current()
    d["purchases"] = _bought(d)
    v = d["values"]
    on = ["YouTube"] + [n for k, n in (("soundcloud", "SoundCloud"), ("bandcamp", "Bandcamp")) if v[k]]
    return {"data": d, "status": "ok", "summary": ", ".join(on), "alerts": []}


def _start(ctx):
    f = log_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "w", encoding="utf-8") as log:
        _job.update(p=subprocess.Popen([_sys.executable, "-m", "sonomill.fetch.extsources", "purchases"], cwd=str(c.NAV), stdout=log,
                                       stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NO_WIN,
                                       env=dict(os.environ, PYTHONIOENCODING="utf-8")), t=time.time())
    ctx.log("music sources: downloading the albums bought on Bandcamp")


def act(action, body, ctx):
    from sonomill.settings import sources as S
    if action == "purchases":
        d = S.current()
        if running():
            return 409, {"error": "Your albums are downloading already."}
        if not d["values"]["bandcamp_purchases"]:
            return 400, {"error": "Switch on Albums you bought first, and save."}
        if not (d["purchases"]["program"] and d["purchases"]["sign_in"]):
            return 400, {"error": "Bought albums need the bandcampsync program and a Bandcamp sign-in first."}
        ctx.need_confirm(body, "Download the albums you bought on Bandcamp? They go to %s. The first time can take hours and a lot of disk space; "
                               "albums it already has are skipped." % d["purchases"]["folder"])
        _start(ctx)
        return 200, {"ok": True, "message": "Downloading your albums.", "data": get()["data"]}
    if action != "save":
        return 400, {"error": "unknown action"}
    if not isinstance(body.get("changes"), dict):
        return 400, {"error": "Nothing to save."}
    try:
        new = S.clean(body["changes"])
    except ValueError as e:
        return 400, {"error": str(e)}
    if not new:
        return 200, {"ok": True, "message": "Nothing changed.", "data": get()["data"]}
    said = S.describe(new)
    ctx.need_confirm(body, "Change your music sources? %s. Songs you already have stay as they are." % said)
    S.save(new)
    ctx.log("music sources: %s" % said)
    return 200, {"ok": True, "message": "Saved. Used from the next run.", "data": get()["data"]}
