"""Updates (14 Dec 2026, roadmap item 29): is a newer Sonomill out? Data from updatecheck.py; shown on Settings > Updates,
with an "Update available" row on System > Health and a once-per-version popup (static/app/js/updatepopup.js).

Actions: check (ask GitHub now), save {changes: {check, channel, auto, window, allow_minor}}, install (ask updater.py to
install the newest release, roadmap item 30; since 15 Dec it also starts the Sonomill Updater task at once on Windows, and
data.updater.progress says whether it is queued or installing; this panel never installs anything itself), cancel. All only from
the server, its tailnet or the listener page's Admin tab.
"""
import sys as _sys
from pathlib import Path as _P
_ROOT = str(_P(__file__).resolve().parents[2])
if _ROOT not in _sys.path:
    _sys.path.append(_ROOT)
import time
import updatecheck
import updater

ID = "updates"
TITLE = "Updates"
ORDER = 95
TTL = 300
PAGE, TAB, SLOT, ICON = "settings", "updates", "main", "refresh-cw"


def _allowed(ctx):
    return bool(getattr(ctx, "is_local", False) or getattr(ctx, "is_tailnet", False) or getattr(ctx, "proxied", False))


SEEN_S = 3600      # a tick runs every 15 minutes; an hour without one means the updater is not set up (or stopped)


def _updater(s):
    st = updater.load()
    seen = st.get("seen_at")
    lay = st.get("layout") or updater.layout()
    ok, why = (False, "")
    if s["latest"]:
        ok, why = updatecheck.allowed(s["installed"], s["latest"]["version"], s["channel"], manual=True)
    return {"layout": lay, "seen_at": seen, "running": bool(seen and time.time() - seen < SEEN_S),
            "restart": _restart(), "last": st.get("last"), "request": updater.pending(), "progress": updater.progress(), "can_install": ok,
            "why_not": why, "held": _held(s, st)}


def _held(s, st):
    """The updater's warning about the newest release (24 Dec 2026): jobs on this computer need files it removes. A sentence or None."""
    h = st.get("held")
    return h["text"] if s["newer"] and isinstance(h, dict) and h.get("text") and h.get("tag") == s["latest"]["tag"] else None


def _restart():
    """This file is read again when it changes, updater.py only when the dashboard starts. So right after the update that brings
    restart_needed(), the old updater.py is still the one in memory, and that alone says a restart is due."""
    if hasattr(updater, "restart_needed"):
        return updater.restart_needed()
    last = updater.load().get("last") or {}
    if last.get("result") == "done" and last.get("layout") == "git":
        return {"version": last.get("to_version"), "running": last.get("from_version")}
    return None


def _lower(text):
    """For the middle of a sentence; "GitHub" keeps its capital."""
    return text if text.startswith("GitHub") else text[:1].lower() + text[1:]


def again(at, now=None):
    m = int(((at or 0) - (time.time() if now is None else now)) / 60 + 0.5)
    if m < 2:
        return "Sonomill tries again shortly."
    return "Sonomill tries again in about %s." % ("%d minutes" % m if m < 90 else "%d hours" % int(m / 60 + 0.5))


def get():
    s = updatecheck.status()
    s["settings"] = updatecheck.settings()
    s["updater"] = _updater(s)
    alerts = []
    prog, restart = s["updater"]["progress"], s["updater"]["restart"]
    if restart and not prog["state"]:
        alerts.append({"key": "update-restart", "level": "info", "tier": "attention", "link": "#/settings/updates",
                       "text": "Sonomill %s is installed, but %s still runs. Restart Sonomill." % (restart["version"], restart["running"])})
    if s["newer"] and prog["state"]:
        alerts.append({"key": "update-available", "level": "info", "tier": "attention", "link": "#/settings/updates",
                       "text": ("Installing Sonomill %s." if prog["state"] == "installing" else
                                "Sonomill %s is queued to install.") % prog["version"]})
    elif s["updater"]["held"]:
        alerts.append({"key": "update-held", "level": "warn", "tier": "attention", "link": "#/settings/updates",
                       "text": "Sonomill %s waits for you: it removes files that jobs on this computer use." % s["latest"]["version"]})
    elif s["newer"]:
        alerts.append({"key": "update-available", "level": "info", "tier": "attention", "link": "#/settings/updates",
                       "text": "Sonomill %s is out (you have %s)." % (s["latest"]["version"], s["installed"])})
    if s["error"] and s["enabled"] and s["failing"]:
        alerts.append({"key": "update-check-failing", "level": "warn", "tier": "attention", "link": "#/settings/updates",
                       "text": "Sonomill can't check for updates: %s." % _lower(s["error"])})
    if prog["state"]:
        summary = "installing %s" % prog["version"] if prog["state"] == "installing" else "%s queued" % prog["version"]
    elif restart:
        summary = "restart to use %s" % restart["version"]
    elif not s["enabled"]:
        summary = "update check off"
    elif s["newer"]:
        summary = "%s %s" % (s["latest"]["version"], "waits for you" if s["updater"]["held"] else "is out")
    elif s["error"]:
        summary = "couldn't check for updates"
    elif s["checked_at"]:
        summary = "up to date (%s)" % s["installed"]
    else:
        summary = "not checked yet"
    return {"status": "ok", "summary": summary, "alerts": alerts, "blocks": [], "data": s}


def act(action, body, ctx):
    if not _allowed(ctx):
        return 403, {"error": "Update settings can only be changed from the server, its tailnet or the listener page's Admin tab."}
    if action == "check":
        updatecheck.check(force=True, log=ctx.log)
        s = get()["data"]
        if not s["enabled"]:
            return 200, {"ok": True, "message": "The update check is off.", "data": s}
        if s["error"]:
            return 200, {"ok": False, "message": "%s. %s" % (s["error"], again(s["retry_at"])), "data": s}
        msg = ("Sonomill %s is out." % s["latest"]["version"]) if s["newer"] else "You have the newest version."
        return 200, {"ok": True, "message": msg, "data": s}
    if action == "install":
        s = updatecheck.status()
        tag = str((body or {}).get("tag") or "")
        if not s["latest"] or tag != s["latest"]["tag"]:
            return 400, {"error": "That isn't the newest release any more. Reload the page."}
        ok, why = updatecheck.allowed(s["installed"], s["latest"]["version"], s["channel"], manual=True)
        if not ok:
            return 400, {"error": "Not installing %s: %s." % (tag, why)}
        held = _held(s, updater.load())
        ctx.need_confirm(body, "%sInstall Sonomill %s%s? The updater backs up first, then stops the dashboard and the listener "
                               "page for a few minutes, and goes back by itself if they don't come back." % (
                                   "These jobs stop working until you change them. %s " % held if held else "", s["latest"]["version"], " anyway" if held else ""))
        err = updater.request(tag, by=getattr(ctx, "user", "") or "")
        if err:
            return 400, {"error": err}
        started = updater.start_now()                 # 15 Dec 2026: starts the Sonomill Updater task now (Windows)
        ctx.log("update %s requested%s" % (tag, ", updater started" if started else ""))
        if started:
            return 200, {"ok": True, "message": "Installing %s now. The dashboard goes away for a few minutes and comes "
                                                "back by itself." % s["latest"]["version"]}
        return 200, {"ok": True, "message": "Asked the updater to install %s. It starts at its next run, within 15 minutes."
                                            % s["latest"]["version"]}
    if action == "cancel":
        updater.cancel()
        return 200, {"ok": True, "message": "Cancelled."}
    if action == "save":
        settings, err = updatecheck.save((body or {}).get("changes"))
        if err:
            return 400, {"error": err}
        ctx.log("update settings: %s" % ", ".join("%s=%s" % kv for kv in sorted(settings.items())))
        return 200, {"ok": True, "message": "Saved.", "data": get()["data"]}
    return 400, {"error": "unknown action"}
