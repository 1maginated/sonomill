"""Tell the owner when a security setting changes from somewhere other than this PC (13 Dec 2026, roadmap item 18).

Admins are owners (owner's decision, 13 Dec: no permission tiers), so these changes are allowed. This makes them visible:
a push to the alert targets in Settings > Services and keys (ntfy, webhook). Best effort, in the background, never blocks
the save, and never carries a value (no key, cookie path or password), only who, which setting and from where."""
import os
import threading
from pathlib import Path

TITLE = "Sonomill security setting changed"
# Settings that decide who gets in or hold a login (13 Dec 2026, item 18). Changing them is allowed for every admin; the owner
# just hears about it. One list for every screen that edits them (roadmap 66 A1, 20 Dec 2026): Settings > Server config and
# Settings > Connections.
GUARD = ("admin_web", "listener_web.blocked_logins", "listener_web.trusted_proxies", "ytdlp_cookies")


def is_guard(name):
    """True for a dotted config name that is, holds or sits inside one of GUARD."""
    return any(name == g or name.startswith(g + ".") or g.startswith(name + ".") for g in GUARD)


def _send(title, text, targets=None):
    """targets: the alert targets to use, {"ntfy", "webhook"}; None reads the current ones. -> "sent", "failed" or "none" (no
    phone alerts are set up), for callers that show it (a password reset request)."""
    try:
        from sonomill.ops import health_alerts
        t = targets if targets is not None else health_alerts.targets()
        if not (t.get("ntfy") or t.get("webhook")):
            return "none"
        return "sent" if health_alerts.send(t, title, text, "warn") else "failed"
    except Exception:                                          # offline, or an older health_alerts: never fail a save
        return "failed"


def notify(ctx, what):
    """what: the names of the settings that changed, e.g. "listener_web.blocked_logins". Returns True when an alert went out.
    Changes made on this PC itself send nothing: the owner is the one sitting there."""
    if getattr(ctx, "is_local", False):
        return False
    who = getattr(ctx, "user", None) or "owner"
    where = "the listener page" if getattr(ctx, "proxied", False) else "a tailnet device"
    text = "%s changed %s from %s. If you didn't expect this, check Settings and who is an admin." % (who, what, where)
    threading.Thread(target=_send, args=(TITLE, text), daemon=True).start()
    return True


# 20 Dec 2026 (roadmap 66, finding A2): the alert targets themselves. A change to them must reach the phone that was getting
# alerts before it, or one change silences every later alert, this one included.
ALERT_KEYS = ("ntfy_url", "alert_webhook_url", "heartbeat_url")


def current_targets():
    """The alert targets as they are now ({"ntfy", "webhook"}), or {} when they can't be read. Read before a change."""
    try:
        from sonomill.ops import health_alerts
        t = health_alerts.targets()
        return {"ntfy": t.get("ntfy"), "webhook": t.get("webhook")}
    except Exception:
        return {}


def notify_old_targets(ctx, what, old):
    """Like notify(), but to the targets as they were before the change (old, from current_targets()). Sends nothing from
    this PC or when there were no targets; the caller sends only when the value really changed. Never carries a value.
    Returns True when it went out."""
    if getattr(ctx, "is_local", False) or not old or not (old.get("ntfy") or old.get("webhook")):
        return False
    who = getattr(ctx, "user", None) or "owner"
    where = "the listener page" if getattr(ctx, "proxied", False) else "a tailnet device"
    text = ("%s changed %s from %s. Alerts may stop reaching this phone. If you didn't expect this, check Settings, "
            "Services and keys, and who is an admin." % (who, what, where))
    threading.Thread(target=_send, args=(TITLE, text, dict(old)), daemon=True).start()
    return True


COOKIE_HINT = ("From anywhere but the server PC, a cookies setting must be a browser name (firefox, chrome, edge ...) or a "
               ".txt file inside Sonomill's own folder.")


def cookie_value_ok(value, home):
    """True when a cookies setting saved from anywhere but the server PC is safe: empty, "none", a browser name, or a .txt file
    that resolves inside Sonomill's folder (home). yt-dlp writes its cookie jar back to the file it is given, so a path
    anywhere else would let an admin overwrite any file the server can write (13 Dec 2026, follow-up to item 18)."""
    v = str(value or "").strip()
    if not v or v.lower() == "none":
        return True
    is_path = v.lower().endswith(".txt") or "/" in v or "\\" in v
    if not is_path:
        return True                                           # a browser name, as sonopaths.ytdlp_cookie_args reads it
    if not v.lower().endswith(".txt"):
        return False
    try:
        root = Path(os.path.realpath(str(home)))
        f = Path(v.replace("\\", "/")) if os.sep == "/" else Path(v)
        f = Path(os.path.realpath(str(f if f.is_absolute() else root / f)))
        return root in f.parents
    except (OSError, ValueError):
        return False
