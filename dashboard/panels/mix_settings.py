"""Mixes and Discovery (24 Dec 2026, roadmap 78f): Settings > Mixes and Discovery. Daily mixes, taste, where Discovery looks, and how
plays are noticed. The logic lives in sonomill/settings/mixes.py. A save asks first and logs what changed.
Actions: save {"changes": {setting: value}}.
"""
import sys as _sys
from pathlib import Path as _P

if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))

ID = "mix_settings"
TITLE = "Mixes and Discovery"
ORDER = 19
TTL = 60
PAGE, TAB, SLOT, ICON = "settings", "mixes", "main", "sparkles"


def get():
    from sonomill.settings import mixes as S
    d = S.current()
    v = d["values"]
    n = v["mixes.auto_genre_mixes"]
    said = "a fixed list of genre mixes" if d["fixed_list"] else "%d genre mix%s" % (n, "" if n == 1 else "es")
    return {"data": d, "status": "ok", "summary": "%s, taste %s" % (said, "on" if v["taste.enabled"] else "off"), "alerts": []}


def act(action, body, ctx):
    from sonomill.settings import mixes as S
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
    ctx.need_confirm(body, "Change mixes and Discovery for everyone on this server? %s." % said)
    S.save(new)
    ctx.log("mixes and Discovery: %s" % said)
    return 200, {"ok": True, "message": "Saved. Used from the next run.", "data": get()["data"]}
