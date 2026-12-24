"""Music sources (24 Dec 2026, roadmap 78e): Settings > Music sources. Where songs come from besides playlists: SoundCloud,
Bandcamp, their format, and what happens to a new song. The logic lives in sonomill/settings/sources.py; the sign-ins on the page
are the cookie settings of panels/keys.py. A save asks first and logs what changed.
Action: save {"changes": {setting: value}}.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))

ID = "music_sources"
TITLE = "Music sources"
ORDER = 18
TTL = 60
PAGE, TAB, SLOT, ICON = "settings", "sources", "main", "disc-3"


def get():
    from sonomill.settings import sources as S
    d = S.current()
    v = d["values"]
    on = ["YouTube"] + [n for k, n in (("soundcloud", "SoundCloud"), ("bandcamp", "Bandcamp")) if v[k]]
    return {"data": d, "status": "ok", "summary": ", ".join(on), "alerts": []}


def act(action, body, ctx):
    from sonomill.settings import sources as S
    if action != "save":
        return 400, {"error": "unknown action"}
    if not isinstance(body.get("changes"), dict):
        return 400, {"error": "Nothing to save."}
    try:
        new = S.clean(body["changes"])
    except ValueError as e:
        return 400, {"error": str(e)}
    if not new:
        return 200, {"ok": True, "message": "Nothing changed.", "data": S.current()}
    said = S.describe(new)
    ctx.need_confirm(body, "Change your music sources? %s. Songs you already have stay as they are." % said)
    S.save(new)
    ctx.log("music sources: %s" % said)
    return 200, {"ok": True, "message": "Saved. Used from the next run.", "data": S.current()}
