"""Tell the owner when a security setting changes from somewhere other than this PC (13 Dec 2026, roadmap item 18).

Admins are owners (owner's decision, 13 Dec: no permission tiers), so these changes are allowed. This makes them visible:
a push to the alert targets in Settings > Services and keys (ntfy, webhook). Best effort, in the background, never blocks
the save, and never carries a value (no key, cookie path or password), only who, which setting and from where."""
import threading

TITLE = "Sonomill security setting changed"


def _send(title, text):
    try:
        import health_alerts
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
