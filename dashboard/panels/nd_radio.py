"""Radio stations (25 Dec 2026, roadmap 78k). Settings > Music sources draws them (pages/radiostations.js). The logic lives in
sonomill/settings/ndradio.py. Actions: find {"words"}; add {"name", "stream", "home"} and change {"id", "name", "stream", "home"} ask
only when the stream didn't play; remove {"id"} asks first.
"""
import sys as _sys
from pathlib import Path as _P

if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))

ID = "nd_radio"
TITLE = "Radio stations"
ORDER = 19
TTL = 30
PAGE, TAB, SLOT, ICON = "settings", "sources", "main", "radio"


def get():
    from sonomill.settings import ndradio as S
    d = {"stations": [], "error": ""}
    try:
        d["stations"] = S.stations(S._api())
    except S.Refused as e:
        d["error"] = str(e)
    except Exception as e:
        d["error"] = "Navidrome didn't answer (%s). Try again in a minute." % type(e).__name__
    n = len(d["stations"])
    return {"data": d, "status": "info" if d["error"] else "ok", "summary": d["error"] or "%d station%s" % (n, "" if n == 1 else "s"), "alerts": []}


def act(action, body, ctx):
    from sonomill.settings import ndradio as S
    try:
        if action == "find":
            return 200, {"ok": True, "message": "", "found": S.find(body.get("words"))}
        if action in ("add", "change"):
            sure = body.get("confirmed") is True
            args = (body.get("name"), body.get("stream"), body.get("home"), sure)
            doubt, do = S.add(*args) if action == "add" else S.change(body.get("id"), *args)
            if not do:
                return 200, {"ok": True, "message": "Nothing changed.", "data": get()["data"]}
            if doubt:
                ctx.need_confirm(body, "%s Save it anyway?" % doubt)
            name = do()
            ctx.log("Radio station %s: %s" % ("added" if action == "add" else "changed", name))
            return 200, {"ok": True, "message": "%s is %s." % (name, "added" if action == "add" else "saved"), "data": get()["data"]}
        if action == "remove":
            name, do = S.remove(body.get("id"))
            ctx.need_confirm(body, "Remove %s from everyone's radio list?" % name)
            do()
            ctx.log("Radio station removed: %s" % name)
            return 200, {"ok": True, "message": "Removed.", "data": get()["data"]}
    except S.Refused as e:
        return 400, {"error": str(e)}
    except RuntimeError as e:
        return 502, {"error": "Navidrome refused it (%s)." % e}
    except OSError as e:
        return 502, {"error": "Navidrome didn't answer (%s)." % type(e).__name__}
    return 400, {"error": "unknown action"}
