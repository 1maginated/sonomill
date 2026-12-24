"""Settings > Navidrome, the Sonomill plugin (21 Dec 2026, roadmap 51 step 2): the Sonomill Bridge, put into Navidrome and connected.

Reads sonomill/ops/bridge.py. Connect copies navidrome-plugin/dist/sonomill.ndp into Navidrome's plugins folder, asks
Navidrome to look again, points the plugin at the receiver with its own token and switches it on, all through Navidrome's
admin interface (no restart). It asks first. Only from the server, its tailnet or the listener page's Admin tab, as
Settings > Startup. The token is never sent to the browser.
"""
import sys as _sys
from pathlib import Path as _P
_ROOT = str(_P(__file__).resolve().parents[2])
if _ROOT not in _sys.path:
    _sys.path.append(_ROOT)

import common as c  # noqa: F401  (sets up the app folder for sonopaths)

ID = "bridge"
TITLE = "Navidrome plugin"
ORDER = 97
TTL = 60
PAGE, TAB, SLOT, ICON = "settings", "navidrome", "main", "puzzle"
SAFE = ("state", "title", "sentence", "docker", "shipped", "copied", "listed", "enabled", "connected", "all_users",
        "events_on", "outdated", "plugins_folder", "instant_mix", "version", "event_url", "similar_url")


def _br():
    from sonomill.ops import bridge
    return bridge


def _allowed(ctx):
    return bool(getattr(ctx, "is_local", False) or getattr(ctx, "is_tailnet", False) or getattr(ctx, "proxied", False))


def get():
    try:
        s = _br().status()
    except Exception as e:
        return {"status": "info", "summary": "Can't tell whether the plugin is set up",
                "data": {"state": "unknown", "error": type(e).__name__},
                "blocks": [{"type": "text", "text": "Can't tell whether the Navidrome plugin is set up."}]}
    data = {k: s.get(k) for k in SAFE}
    status = "ok" if s["state"] == "on" else "info"
    return {"status": status, "summary": s["title"], "data": data, "blocks": [{"type": "text", "text": s["sentence"]}]}


def act(action, body, ctx):
    """connect {}: copy, rescan, configure and switch the plugin on. Asks first."""
    body = body if isinstance(body, dict) else {}
    if action != "connect":
        return 404, {"error": "unknown action"}
    if not _allowed(ctx):
        return 403, {"error": "Change this from the server, your tailnet or the listener page's Admin tab."}
    br = _br()
    s = br.status()
    if s["state"] in ("missing", "no_login", "too_old", "plugins_off", "unreachable"):
        return 400, {"error": s["sentence"]}
    ctx.need_confirm(body, ("Navidrome already has an older Sonomill plugin. Replace it with the one from this Sonomill, save its "
                            "address and switch it on? " if s.get("outdated") else
                            "Put the Sonomill plugin into Navidrome, save its address and switch it on? ") + "Navidrome then sends every player's "
                           "plays and skips to Sonomill, for every listener unless you already ticked some in Navidrome. "
                           "You can switch it off any time on Navidrome's Plugins page.")
    ok, msg = br.connect(log=ctx.log)
    ctx.log("bridge: connect %s" % ("ok" if ok else "failed"))
    if not ok:
        return 500, {"error": msg}
    after = br.status()
    return 200, {"ok": True, "state": after["state"], "message": msg}
