"""Share links (25 Dec 2026, roadmap 78k). Settings > People draws them (pages/sharelinks.js). The
logic lives in sonomill/settings/ndshare.py. Actions: save {"ref", "note", "until", "download"}; remove {"ref"} asks first.
"""
import sys as _sys
from pathlib import Path as _P

if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))

ID = "nd_shares"
TITLE = "Share links"
ORDER = 20
TTL = 30
PAGE, TAB, SLOT, ICON = "settings", "people", "main", "link"


def get():
    from sonomill.settings import ndserver, ndshare as S
    d = {"on": False, "links": [], "base": "", "place": None, "error": ""}
    try:
        got = S.links(S._api())
        if got is not None:
            d.update(on=True, links=got, base=S.base(), place=ndserver.place())
    except S.Refused as e:
        d["error"] = str(e)
    except Exception as e:
        d["error"] = "Navidrome didn't answer (%s). Try again in a minute." % type(e).__name__
    n = len(d["links"])
    return {"data": d, "status": "info" if d["error"] else "ok", "summary": d["error"] or ("%d share link%s" % (n, "" if n == 1 else "s") if d["on"] else "Sharing is off in Navidrome"), "alerts": []}


def act(action, body, ctx):
    from sonomill.settings import ndshare as S
    try:
        if action == "save":
            did = S.change(body.get("ref"), body.get("note"), body.get("until"), body.get("download"))
            if did:
                ctx.log("Share link changed")
            return 200, {"ok": True, "message": "Saved." if did else "Nothing changed.", "data": get()["data"]}
        if action == "remove":
            by, do = S.remove(body.get("ref"))
            ctx.need_confirm(body, "Remove this link from %s? It stops working at once, for everyone who has it." % by)
            do()
            ctx.log("Share link removed (%s)" % by)
            return 200, {"ok": True, "message": "Removed.", "data": get()["data"]}
    except S.Refused as e:
        return 400, {"error": str(e)}
    except RuntimeError as e:
        return 502, {"error": "Navidrome refused it (%s)." % e}
    except OSError as e:
        return 502, {"error": "Navidrome didn't answer (%s)." % type(e).__name__}
    return 400, {"error": "unknown action"}
