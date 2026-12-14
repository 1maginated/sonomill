"""Updates (14 Dec 2026, roadmap item 29): is a newer Sonomill out? Data from updatecheck.py; shown on Settings > Updates,
with an "Update available" row on System > Health and a once-per-version popup (static/app/js/updatepopup.js).

Actions: check (ask GitHub now), save {changes: {check, channel}}. Both only from the server, its tailnet or the listener
page's Admin tab.
"""
import sys as _sys
from pathlib import Path as _P
_ROOT = str(_P(__file__).resolve().parents[2])
if _ROOT not in _sys.path:
    _sys.path.append(_ROOT)
import updatecheck

ID = "updates"
TITLE = "Updates"
ORDER = 95
TTL = 300
PAGE, TAB, SLOT, ICON = "settings", "updates", "main", "refresh-cw"


def _allowed(ctx):
    return bool(getattr(ctx, "is_local", False) or getattr(ctx, "is_tailnet", False) or getattr(ctx, "proxied", False))


def get():
    s = updatecheck.status()
    alerts = []
    if s["newer"]:
        alerts.append({"key": "update-available", "level": "info", "tier": "attention", "link": "#/settings/updates",
                       "text": "Sonomill %s is out (you have %s)." % (s["latest"]["version"], s["installed"])})
    if not s["enabled"]:
        summary = "update check off"
    elif s["newer"]:
        summary = "%s is out" % s["latest"]["version"]
    elif s["checked_at"]:
        summary = "up to date (%s)" % s["installed"]
    else:
        summary = "not checked yet"
    return {"status": "ok", "summary": summary, "alerts": alerts, "blocks": [], "data": s}


def act(action, body, ctx):
    if not _allowed(ctx):
        return 403, {"error": "Update settings can only be changed from the server, its tailnet or the listener page's Admin tab."}
    if action == "check":
        s = updatecheck.check(force=True, log=ctx.log)
        if not s["enabled"]:
            return 200, {"ok": True, "message": "The update check is off.", "data": s}
        if s["error"]:
            return 200, {"ok": False, "message": "GitHub did not answer. Try again later.", "data": s}
        msg = ("Sonomill %s is out." % s["latest"]["version"]) if s["newer"] else "You have the newest version."
        return 200, {"ok": True, "message": msg, "data": s}
    if action == "save":
        settings, err = updatecheck.save((body or {}).get("changes"))
        if err:
            return 400, {"error": err}
        ctx.log("update settings: %s" % ", ".join("%s=%s" % kv for kv in sorted(settings.items())))
        return 200, {"ok": True, "message": "Saved.", "data": updatecheck.status()}
    return 400, {"error": "unknown action"}
