"""Change Navidrome's own settings (25 Dec 2026, roadmap 78m). Settings > Navidrome draws it (pages/navidromechange.js). The logic, and the
way back when Navidrome doesn't start, lives in sonomill/settings/ndchange.py.
Action: save {"changes": {setting: value}}. What Sonomill can change itself asks first, because Navidrome restarts; for the rest the answer
holds the lines to paste ("hand").
"""
import sys as _sys
from pathlib import Path as _P

if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))

ID = "nd_change"
TITLE = "Change Navidrome's settings"
ORDER = 98
TTL = 30
PAGE, TAB, SLOT, ICON = "settings", "navidrome", "main", "settings"


def _allowed(ctx):
    return bool(getattr(ctx, "is_local", False) or getattr(ctx, "is_tailnet", False) or getattr(ctx, "proxied", False))


def get():
    from sonomill.settings import ndchange as S
    d = S.view(fresh=True)
    last = d.get("last") or {}
    if d["state"] == "running":
        return {"data": d, "status": "info", "summary": "Navidrome is restarting with new settings", "alerts": []}
    if last.get("state") == "down":
        return {"data": d, "status": "bad" if d["state"] != "ok" else "ok", "summary": last["message"] if d["state"] != "ok" else "Navidrome answers", "alerts": []}
    return {"data": d, "status": "ok" if d["state"] == "ok" else "info", "summary": "" if d["state"] == "ok" else "Navidrome's settings can't be read", "alerts": []}


def act(action, body, ctx):
    from sonomill.settings import ndchange as S, ndserver
    if action != "save":
        return 400, {"error": "unknown action"}
    if not _allowed(ctx):
        return 403, {"error": "Navidrome's settings can only be changed from the server, its tailnet or the listener page's Admin tab."}
    if S.running():
        return 409, {"error": "A change is on its way already. Wait until it's done."}
    read = ndserver._read(fresh=True)
    if read["state"] != "ok":
        return 502, {"error": read["sentence"]}
    try:
        new = S.clean(body.get("changes"), read["cfg"])
        if not new:
            return 200, {"ok": True, "message": "Nothing changed.", "hand": [], "data": S.view()}
        way = S.route(read)
        own, hand = S.split(new, way)
        lines = S.by_hand(hand, way, read["cfg"])
        if not own:
            return 200, {"ok": True, "message": "Here is what to change by hand.", "hand": lines}
        go = S.prepare(own, way=way)
        ctx.need_confirm(body, S.question(own, S.listening()))
        go(by=getattr(ctx, "user", "") or "")
    except ValueError as e:                                           # Refused too
        return 400, {"error": str(e)}
    ctx.log("Navidrome's settings: %s" % S.words(own))
    try:
        import admin_alert
        admin_alert.notify(ctx, "Navidrome's settings (%s)" % S.words(own))
    except Exception:                                                 # never in the way of the change
        pass
    return 200, {"ok": True, "message": "Navidrome is restarting.", "hand": lines, "data": S.view()}
