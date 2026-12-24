"""Settings > Navidrome (24 Dec 2026, roadmap 78g): the address people's browsers use, links to the pages that are still only in
Navidrome, and its server settings as a list, with a warning for each one that stops something in Sonomill. The logic lives in
sonomill/settings/ndserver.py. The Sonomill plugin on the same page is panels/bridge.py.
Actions: address {"address": text} (asks first; empty = work it out again).
"""
import sys as _sys
from pathlib import Path as _P

if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))

ID = "navidrome_settings"
TITLE = "Navidrome settings"
ORDER = 97
TTL = 60
PAGE, TAB, SLOT, ICON = "settings", "navidrome", "main", "puzzle"


def _data(fresh=False):
    from sonomill.settings import ndserver as S
    server = S.server(fresh=fresh)
    return {"place": S.place(), "links": S.links(server.pop("pages")), "server": server}


def get():
    d = _data(fresh=True)
    s = d["server"]
    n = len(s["warnings"])
    if s["state"] != "ok":
        return {"data": d, "status": "info", "summary": "Navidrome's settings can't be read", "alerts": []}
    return {"data": d, "status": "warn" if n else "ok", "alerts": [],
            "summary": "%d Navidrome setting%s stop%s something" % (n, "" if n == 1 else "s", "s" if n == 1 else "") if n else "Navidrome's settings fit"}


def act(action, body, ctx):
    from sonomill.settings import ndserver as S
    if action != "address":
        return 400, {"error": "unknown action"}
    try:
        new = S.SETTINGS.clean({S.KEY: body.get("address")})
    except ValueError as e:
        return 400, {"error": str(e)}
    if not new:
        return 200, {"ok": True, "message": "Nothing changed.", "data": _data()}
    to = new[S.KEY]
    ctx.need_confirm(body, "Open Navidrome at %s from now on?" % to if to else "Forget this address, and let Sonomill work it out?")
    S.SETTINGS.save(new, "navidrome")
    ctx.log("Navidrome's address: %s" % (to or "worked out"))
    return 200, {"ok": True, "message": "Saved.", "data": _data()}
