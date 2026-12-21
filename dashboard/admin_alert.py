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


def _send(title, text):
    try:
        from sonomill.ops import health_alerts
        health_alerts.send(health_alerts.targets(), title, text, "warn")
    except Exception:                                          # no targets, offline, or an older health_alerts: never fail a save
        pass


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
