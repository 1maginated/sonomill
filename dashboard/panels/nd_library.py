"""Navidrome's libraries, its scan and missing files (24 Dec 2026, roadmap 78h). Settings > Library and Library > File check draw it.
The logic lives in sonomill/settings/ndlibrary.py. Actions, all but the quick scan ask first:
scan {"full": bool}; library {"id", "name", "default"}; add {"name", "path"}; missing {"id"} or {"all": true}.
"""
import sys as _sys
from pathlib import Path as _P

if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))

ID = "nd_library"
TITLE = "Navidrome's libraries"
ORDER = 18
TTL = 5
PAGE, TAB, SLOT, ICON = "settings", "library", "main", "folder"


def get(fresh=False):
    from sonomill.settings import ndlibrary as S
    d = {"libraries": [], "scan": None, "error": "", "missing": None}
    try:
        api = S._api()
        d["libraries"], d["scan"] = S.libraries(api), S.scan(api)
    except S.Refused as e:
        d["error"] = str(e)
    except Exception as e:
        d["error"] = "Navidrome didn't answer (%s). Try again in a minute." % type(e).__name__
    try:
        d["missing"] = S.missing(fresh)
    except Exception:
        pass                                                          # no snapshot of Navidrome's database yet
    n = len(d["libraries"])
    return {"data": d, "status": "info" if d["error"] else "ok", "summary": d["error"] or "%d librar%s" % (n, "y" if n == 1 else "ies"), "alerts": []}


def act(action, body, ctx):
    from sonomill.settings import ndlibrary as S
    try:
        return _act(S, action, body, ctx)
    except S.Refused as e:
        return 400, {"error": str(e)}
    except RuntimeError as e:
        return 502, {"error": "Navidrome refused it (%s)." % e}
    except OSError as e:
        return 502, {"error": "Navidrome didn't answer (%s)." % type(e).__name__}


def _act(S, action, body, ctx):
    if action == "scan":
        full = body.get("full") is True
        if full:
            ctx.need_confirm(body, "Read every file again? Navidrome normally only looks at what changed. This takes a while with many songs, and music keeps playing.")
        S.start(full)
        ctx.log("Navidrome: %s scan started" % ("full" if full else "quick"))
        return 200, {"ok": True, "message": "Navidrome is looking.", "data": get()["data"]}
    if action == "library":
        said, do = S.change(body.get("id"), body.get("name"), body.get("default"))
        if not do:
            return 200, {"ok": True, "message": "Nothing changed.", "data": get()["data"]}
        ctx.need_confirm(body, "Change the library %s?" % said)
        do()
        ctx.log("Navidrome library %s" % said)
        return 200, {"ok": True, "message": "Saved.", "data": get()["data"]}
    if action == "add":
        do = S.add(body.get("name"), body.get("path"))
        ctx.need_confirm(body, "Add the folder %s to Navidrome as %s? Only admins see it until you give people access." % (str(body["path"]).strip(), str(body["name"]).strip()))
        do()
        ctx.log("Navidrome library added: %s" % str(body["name"]).strip())
        return 200, {"ok": True, "message": "Added. Navidrome is looking through it.", "data": get()["data"]}
    if action == "missing":
        one = body.get("id")
        if not (isinstance(one, str) and one) and body.get("all") is not True:
            return 400, {"error": "Nothing picked."}
        ids = S.picked(None if body.get("all") is True else one)
        ctx.need_confirm(body, "Forget %s? Stars, ratings and play counts in Navidrome go too, and this can't be undone. If you only moved or renamed files, "
                               "let Navidrome read every file again first." % ("this song" if len(ids) == 1 else "these %d songs" % len(ids)))
        S.forget(ids)
        ctx.log("Navidrome: %d missing file(s) forgotten" % len(ids))
        return 200, {"ok": True, "message": "Forgotten.", "data": get(True)["data"]}
    return 400, {"error": "unknown action"}
