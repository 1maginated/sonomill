"""Settings > Startup (20 Dec 2026, roadmap 64 step 2): does Sonomill start by itself when this PC starts?

Reads sonomill/ops/startup.py: a pipx install can switch "Start Sonomill with this PC" on or off here (the same steps as
`sonomill service install|remove`: a Windows scheduled task that runs at sign-in, or a systemd user service). Docker
and the original server's own scheduled tasks start Sonomill already, so for them this page only says how it starts.
On Windows a pipx install can also put a Sonomill icon on the desktop and in the Start menu (23 Dec 2026,
sonomill/ops/background.py). The switch asks first. Only from the server, its tailnet or the listener page's Admin tab, as Settings > Updates.
"""
import sys as _sys
from pathlib import Path as _P
_ROOT = str(_P(__file__).resolve().parents[2])
if _ROOT not in _sys.path:
    _sys.path.append(_ROOT)

import common as c

ID = "startup"
TITLE = "Startup"
ORDER = 96
TTL = 60
PAGE, TAB, SLOT, ICON = "settings", "startup", "main", "power"


def _st():
    from sonomill.ops import startup
    return startup


def _bg():
    from sonomill.ops import background
    return background


def _allowed(ctx):
    return bool(getattr(ctx, "is_local", False) or getattr(ctx, "is_tailnet", False) or getattr(ctx, "proxied", False))


def get():
    try:
        s = _st().status(c.NAV)
    except Exception as e:
        return {"status": "info", "summary": "Can't tell how Sonomill starts",
                "data": {"how": "unknown", "can_switch": False, "on": None, "error": type(e).__name__},
                "blocks": [{"type": "text", "text": "Can't tell how Sonomill starts on this computer."}]}
    if s.get("how") == "windows":
        try:
            s["shortcuts"] = _bg().has_shortcuts()
        except Exception:
            s["shortcuts"] = None
    status = "ok" if s.get("on") or not s.get("can_switch") else "info"
    return {"status": status, "summary": s["title"], "data": s, "blocks": [{"type": "text", "text": s["sentence"]}]}


def act(action, body, ctx):
    """set {on: true|false}: install or remove the start (pipx installs only). Asks first.
    shortcuts {on: true|false}: the icons on the desktop and in the Start menu of this Windows account."""
    body = body if isinstance(body, dict) else {}
    if action not in ("set", "shortcuts"):
        return 404, {"error": "unknown action"}
    if not _allowed(ctx):
        return 403, {"error": "Change this from the server, your tailnet or the listener page's Admin tab."}
    on = body.get("on")
    if not isinstance(on, bool):
        return 400, {"error": "Say on or off."}
    st = _st()
    s = st.status(c.NAV)
    if action == "shortcuts":
        if s.get("how") != "windows":
            return 400, {"error": "Shortcuts are for Sonomill installed with pipx on Windows."}
        ok, text = _bg().shortcuts(c.NAV, on)
        ctx.log("startup: shortcuts %s (%s)" % ("made" if on else "removed", "ok" if ok else "failed"))
        return (200, {"ok": True, "message": text}) if ok else (500, {"error": text})
    if not s.get("can_switch"):
        return 400, {"error": s["sentence"]}
    if bool(s.get("on")) == on:
        return 200, {"ok": True, "changed": False, "message": s["sentence"]}
    if on:
        ctx.need_confirm(body, "Start Sonomill by itself from now on? %s" % (
            "A scheduled task named Sonomill runs it when you sign in to Windows, without a window. System > Machines has the "
            "button to stop it." if s["how"] == "windows" else
            "A systemd user service runs it when you sign in. It starts now as well, so close any `sonomill run` "
            "window you have open first."))
    else:
        ctx.need_confirm(body, "Stop Sonomill starting by itself? %s" % (
            "The Sonomill scheduled task is removed; Sonomill keeps running until this PC restarts." if s["how"] == "windows"
            else "The systemd user service is switched off and stopped, so Sonomill stops now, this page included."))
    ok, out = st.switch(c.NAV, on)
    ctx.log("startup: %s (%s)" % ("switched on" if on else "switched off", "ok" if ok else "failed"))
    if not ok:
        return 500, {"error": "It didn't work: %s" % (out.splitlines()[-1] if out else "no answer")}
    after = st.status(c.NAV)
    return 200, {"ok": True, "changed": True, "on": after.get("on"), "message": after["sentence"]}
