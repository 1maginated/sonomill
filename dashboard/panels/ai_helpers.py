"""Ask box and single-job models (24 Dec 2026, roadmap 78f): two cards on Settings > AI models. The logic lives in
sonomill/settings/helpers.py. A save asks first and logs what changed; a changed address also tells the owner, like the hosted
service's address in panels/ai_services.py.
Actions: save {"changes": {setting: value}}.
"""
import sys as _sys
from pathlib import Path as _P

if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))

ID = "ai_helpers"
TITLE = "Ask box and single-job models"
ORDER = 95
TTL = 60
PAGE, TAB, SLOT, ICON = "settings", "models", "main", "sparkles"


def _allowed(ctx):
    return bool(getattr(ctx, "is_local", False) or getattr(ctx, "is_tailnet", False) or getattr(ctx, "proxied", False))


def get():
    from sonomill.settings import helpers as S
    f = S.settings()
    v = f.values()
    return {"data": {"values": v, "locked": f.locked(), "choices": f.choices()}, "status": "ok",
            "summary": "Ask box %s" % ("on" if v["assistant.enabled"] else "off"), "alerts": []}


def _notify(ctx, what):
    try:
        import admin_alert                                  # dashboard/ is on the path, as for panels/keys.py
        admin_alert.notify(ctx, what)
    except Exception:
        pass


def act(action, body, ctx):
    from sonomill.settings import helpers as S
    if not _allowed(ctx):
        return 403, {"error": "These settings can only be changed from the server, its tailnet or the listener page's Admin tab."}
    if action != "save":
        return 400, {"error": "unknown action"}
    if not isinstance(body.get("changes"), dict):
        return 400, {"error": "Nothing to save."}
    f = S.settings()
    try:
        new = f.clean(body["changes"])
    except ValueError as e:
        return 400, {"error": str(e)}
    if not new:
        return 200, {"ok": True, "message": "Nothing changed.", "data": get()["data"]}
    said, moved = f.describe(new), [k for k in S.ADDRESSES if new.get(k)]
    ctx.need_confirm(body, "Change this? %s.%s" % (said, " What people ask the playlist box, and names of songs, go to that address." if moved else ""))
    f.save(new, "helpers")
    if any(k in new for k in S.ADDRESSES):
        _notify(ctx, "playlist_box.model_url")
    ctx.log("AI helpers: %s" % said)
    return 200, {"ok": True, "message": "Saved. Used from the next question or run.", "data": get()["data"]}
