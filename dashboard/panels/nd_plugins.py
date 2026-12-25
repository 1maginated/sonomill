"""Navidrome's other plugins (25 Dec 2026, roadmap 78l). Settings > Navidrome draws them (pages/otherplugins.js). The logic lives in
sonomill/settings/ndplugins.py. Actions: look {}; switch {"id", "on"} asks before it switches one on; scope {"id", "people", "libs",
"write"} asks when the plugin would go off or may change music files.
"""
import sys as _sys
from pathlib import Path as _P

if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))

ID = "nd_plugins"
TITLE = "Other plugins"
ORDER = 98
TTL = 30
PAGE, TAB, SLOT, ICON = "settings", "navidrome", "main", "puzzle"


def get():
    from sonomill.settings import ndplugins as S, ndserver
    d = {"on": False, "plugins": [], "people": [], "libs": [], "folder": "", "place": None, "error": ""}
    try:
        d.update(S.plugins(S._api()))
        d.update(folder=S.folder(), place=ndserver.place())
    except S.Refused as e:
        d["error"] = str(e)
    except Exception as e:
        d["error"] = "Navidrome didn't answer (%s). Try again in a minute." % type(e).__name__
    bad = [p["name"] for p in d["plugins"] if p["error"]]
    n = len(d["plugins"])
    return {"data": d, "status": "warn" if bad else "info" if d["error"] else "ok", "alerts": [],
            "summary": d["error"] or ("%s: Navidrome reports an error" % ", ".join(bad) if bad else "%d other plugin%s" % (n, "" if n == 1 else "s") if d["on"] else "Plugins are off in Navidrome")}


def act(action, body, ctx):
    from sonomill.settings import ndplugins as S
    try:
        if action == "look":
            S.look()
            return 200, {"ok": True, "message": "Navidrome looked again.", "data": get()["data"]}
        if action == "switch":
            if not isinstance(body.get("on"), bool):
                return 400, {"error": "On or off?"}
            question, do = S.switch(body.get("id"), body["on"])
            if question:
                ctx.need_confirm(body, question)
            said = do() if do else "Nothing changed."
            if do:
                ctx.log("Navidrome plugin %s: %s" % (body["id"], "on" if body["on"] else "off"))
            return 200, {"ok": True, "message": said, "data": get()["data"]}
        if action == "scope":
            question, do = S.scope(body.get("id"), body.get("people"), body.get("libs"), body.get("write"))
            if not do:
                return 200, {"ok": True, "message": "Nothing changed.", "data": get()["data"]}
            if question:
                ctx.need_confirm(body, question)
            do()
            ctx.log("Navidrome plugin %s: who and what it is for changed" % body["id"])
            return 200, {"ok": True, "message": "Saved.", "data": get()["data"]}
    except S.Refused as e:
        return 400, {"error": str(e)}
    except RuntimeError as e:
        return 502, {"error": "Navidrome refused it (%s)." % e}
    except OSError as e:
        return 502, {"error": "Navidrome didn't answer (%s)." % type(e).__name__}
    return 400, {"error": "unknown action"}
