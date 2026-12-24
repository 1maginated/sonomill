"""Alerts (14 Dec 2026, roadmap item 39): Settings > Alerts. Which health checks reach the phone, from which level, how often a
problem is repeated, and a button that sends a test message to every alert target.

Choices live in config.json "alerts" (health_alerts.py reads them every run, so a change applies within 10 minutes). The
addresses themselves (ntfy topic, webhook, check-in) stay in Settings > Services & keys; this panel only says whether each is
set and never returns them. Security changes and password reset requests always reach the owner and are not listed here.
Actions: list; save {changes: {"enabled", "min_level", "repeat_hours", "checks": {key: "off"|"warn"|"bad"|"default"}}};
test: send one test message now; watch_add {name, host, port, level} and watch_remove {name, host, port}: the other services System,
Health looks after (24 Dec 2026, roadmap 78f; sonomill/settings/watch.py).
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))

ID = "alert_settings"
TITLE = "Alerts"
ORDER = 18
TTL = 30
PAGE, TAB, SLOT, ICON = "settings", "alerts", "main", "bell"

WORDS = {"off": "off", "warn": "warnings and problems", "bad": "problems only"}


def _targets():
    from sonomill.ops import health_alerts as H
    try:
        t = H.targets()
    except Exception:
        t = {}
    return {k: bool(t.get(k)) for k in ("ntfy", "webhook", "heartbeat")}


def _last_state():
    from sonomill.ops import health_alerts as H
    try:
        return H._load_state()
    except Exception:
        return {}


NAMES = {"ntfy": "ntfy", "webhook": "the webhook", "heartbeat": "the check-in address"}


def _delivery(t):
    """What happened to the last message each configured target was sent (15 Dec 2026). Times and a short reason only."""
    from sonomill.ops import health_alerts as H
    try:
        d = H.delivery()
    except Exception:
        d = {}
    out = {}
    for k in ("ntfy", "webhook", "heartbeat"):
        r = d.get(k) if isinstance(d.get(k), dict) else {}
        if t.get(k) and r:
            out[k] = {"ok_at": r.get("ok_at"), "fail_at": r.get("fail_at"), "why": r.get("why")}
    return out


def delivery_alerts(t=None, d=None):
    """One warning per configured target whose last message failed. Shared with admin_setup's alerts step."""
    from sonomill.ops import health_alerts as H
    try:
        bad = H.failing(d, t)
    except Exception:
        return []
    out = []
    for kind, _at, why in bad:
        what = "check-in" if kind == "heartbeat" else "alert"
        out.append({"key": "alerts-not-delivered-" + kind, "level": "warn", "link": "#/settings/alerts",
                    "text": "The last %s didn't reach %s: %s. Check the address in Settings > Services and keys, then send a "
                            "test from Settings > Notifications." % (what, NAMES[kind], why)})
    return out


def _watch():
    from sonomill.settings import watch
    return watch.load()


def get():
    from sonomill.ops import health_alerts as H
    cfg = H.settings()
    own = cfg.get("checks") if isinstance(cfg.get("checks"), dict) else {}
    quiet = set(cfg.get("quiet") or [])
    state = _last_state()
    rows = []
    for key, name, what in H.CATALOG:
        chosen = own.get(key) if own.get(key) in H.CHOICES else ("off" if key in quiet else "default")
        alerted = state.get(key) if not key.endswith("*") else None
        rows.append({"key": key, "name": name, "what": what, "choice": chosen, "now": H.choice(key, cfg),
                     "last_sent": (alerted or {}).get("sent")})
    t = _targets()
    alerts = delivery_alerts()
    idle = H.not_running()
    if idle:
        alerts.insert(0, {"key": "alerts-not-running", "level": "warn", "link": "#/settings/alerts", "text": idle})
    if not (t["ntfy"] or t["webhook"]):
        alerts.append({"key": "alerts-no-target", "level": "info", "link": "#/settings/alerts",
                       "text": "No phone alerts are set up yet, so problems only show here. Settings > Notifications explains how."})
    data = {"enabled": bool(cfg.get("enabled", True)), "min_level": cfg.get("min_level") if cfg.get("min_level") in ("warn", "bad") else "warn",
            "repeat_hours": cfg.get("repeat_hours") or 24, "checks": rows, "targets": t,
            "delivery": _delivery(t), "watch": _watch()}
    status = "warn" if any(a["level"] == "warn" for a in alerts) else ("ok" if (t["ntfy"] or t["webhook"]) else "info")
    return {"data": data, "status": status, "alerts": alerts}


def _describe(changes, cfg):
    from sonomill.ops import health_alerts as H
    names = {k: n for k, n, _w in H.CATALOG}
    out = []
    if "enabled" in changes and bool(changes["enabled"]) != bool(cfg.get("enabled", True)):
        out.append("alerts %s" % ("on" if changes["enabled"] else "off"))
    if "min_level" in changes and changes["min_level"] != cfg.get("min_level"):
        out.append("usual level: %s" % WORDS.get(changes["min_level"], changes["min_level"]))
    if "repeat_hours" in changes and str(changes["repeat_hours"]) != str(cfg.get("repeat_hours")):
        out.append("reminder every %s hours" % changes["repeat_hours"])
    own = cfg.get("checks") if isinstance(cfg.get("checks"), dict) else {}
    for k, v in (changes.get("checks") or {}).items():
        before = own.get(k) or ("off" if k in set(cfg.get("quiet") or []) else "default")
        if v != before:
            out.append("%s: %s" % (names.get(k, k), "the usual level" if v == "default" else WORDS.get(v, v)))
    return out


def act(action, body, ctx):
    from sonomill.ops import health_alerts as H
    if action == "list":
        return 200, get()["data"]
    if action == "save":
        changes = body.get("changes")
        if not isinstance(changes, dict) or not changes:
            return 400, {"error": "nothing to change"}
        lines = _describe(changes, H.settings())
        if not lines:
            return 200, {"ok": True, "message": "Nothing changed.", "data": get()["data"]}
        _c, _k, errors = H.check_choices(changes)
        if errors:
            return 400, {"error": " ".join(errors)}
        ctx.need_confirm(body, "Change your alerts? %s. The next check, within 10 minutes, uses them." % "; ".join(lines))
        errors = H.save_choices(changes)
        if errors:
            return 400, {"error": " ".join(errors)}
        ctx.log("alerts: %s" % "; ".join(lines))
        return 200, {"ok": True, "message": "Saved.", "data": get()["data"]}
    if action in ("watch_add", "watch_remove"):
        from sonomill.settings import watch
        try:
            row = watch.clean(dict(body, level=body.get("level") if action == "watch_add" else ""))
            at = "%s, port %d%s" % (row["name"], row["port"], "" if row["host"] == watch.HOME else " on " + row["host"])
            if action == "watch_add":
                ctx.need_confirm(body, "Look after %s? System, Health tries that port every few seconds. When it doesn't answer: %s."
                                 % (at, watch.LEVELS[row["level"]]))
                watch.add(row)
            else:
                ctx.need_confirm(body, "Stop looking after %s? The service itself is left alone." % at)
                if not watch.remove(row["name"], row["host"], row["port"]):
                    return 404, {"error": "It isn't on the list any more."}
        except ValueError as e:
            return 400, {"error": str(e)}
        ctx.log("health services: %s %s" % (at, "added" if action == "watch_add" else "taken out"))
        return 200, {"ok": True, "message": "Added." if action == "watch_add" else "Taken out.", "data": get()["data"]}
    if action == "test":
        t = H.targets()
        if not (t.get("ntfy") or t.get("webhook")):
            return 400, {"error": "No alert address is set. Add your ntfy topic in Settings > Services and keys first."}
        n = H.send(t, "Sonomill: test alert", "If you can read this, Sonomill's alerts reach you.", "ok")
        ctx.log("alerts: test sent to %d target(s)" % n)
        if not n:
            return 502, {"error": "The test didn't go through. Check the ntfy topic or webhook address in Services & keys."}
        return 200, {"ok": True, "message": "Test sent to %d place%s. It should be on your phone in a few seconds." % (n, "" if n == 1 else "s"),
                     "data": get()["data"]}
    return 400, {"error": "unknown action"}

