"""Sound data (24 Dec 2026, roadmap 85): the switch on Settings > AI models and how far it is. The work is
sonomill/audio/sound_data.py, which the scheduler runs every hour while the switch is on.

Actions: switch {on: true | false}. Only from the server, its tailnet or the listener page's Admin tab.
"""
import sys as _sys
from pathlib import Path as _P
_ROOT = str(_P(__file__).resolve().parents[2])
if _ROOT not in _sys.path:
    _sys.path.append(_ROOT)

ID = "sound_data"
TITLE = "Sound data"
ORDER = 97
TTL = 20
PAGE, TAB, SLOT, ICON = "settings", "models", "main", "audio-lines"


def _allowed(ctx):
    return bool(getattr(ctx, "is_local", False) or getattr(ctx, "is_tailnet", False) or getattr(ctx, "proxied", False))


def get():
    from sonomill.audio import sound_data
    import sonopaths
    s = dict(sound_data.status(), windows_tasks=sonopaths.SCHEDULER != "builtin")
    last = s["last"]
    alerts = [{"level": "warn", "text": "Sound data: " + last["state"]}] if s["on"] and last.get("problem") else []
    return {"status": "warn" if alerts else "ok", "alerts": alerts, "blocks": [], "data": s,
            "summary": ("on" if s["on"] else "off") + ", %d songs" % s["have"]}


def act(action, body, ctx):
    from sonomill.audio import sound_data
    if not _allowed(ctx):
        return 403, {"error": "This can only be changed from the server, its tailnet or the listener page's Admin tab."}
    if action != "switch" or not isinstance((body or {}).get("on"), bool):
        return 400, {"error": "unknown action"}
    on = body["on"]
    sound_data.switch(on)
    ctx.log("sound data switched %s" % ("on" if on else "off"))
    return 200, {"ok": True, "data": get()["data"],
                 "message": "Switched on." if on else "Switched off. What is made already stays in use."}
