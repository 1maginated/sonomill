"""Job times (14 Dec 2026, roadmap item 41a): Settings > Schedule. When each timed job runs, switch it on or off, and when
it runs next.

Data and rules live in sonomill/settings/schedule.py, which writes your changes to schedule.json; the scheduler picks them up within
a minute. Saving asks for confirmation first. Heavy jobs may not start within 20 minutes of each other.
28 Dec 2026: where Windows scheduled tasks start the jobs, these times mean nothing. Then `list` says when each task runs
("windows", sonomill/settings/wintasks.py) and the page shows that, with nothing to change.
Actions: list; save {changes: {job: {"enabled": bool, "every"|"daily"|"weekly": value}}}; reset {job}: back to the shipped time.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))

ID = "schedule"
TITLE = "Job times"
ORDER = 17
TTL = 30
PAGE, TAB, SLOT, ICON = "settings", "schedule", "main", "clock"


def _how(kind, value, enabled):
    if not enabled:
        return "off"
    if kind == "every":
        return "every " + value
    if kind == "daily":
        return "daily at " + value
    if kind == "weekly":
        days, t = value.split(" ")
        return "%s at %s" % (days.replace(",", ", "), t)
    return "%s %s" % (kind, value)


def _by_windows(running):
    """Windows scheduled tasks start the jobs here, not Sonomill's own scheduler."""
    import sonopaths
    return sonopaths.SCHEDULER == "windows" and not running


def _windows():
    """{job: [its Windows tasks]}, or None when they can't be read. PowerShell takes some seconds, so an answer is kept a minute."""
    import feedkit as fk
    from sonomill.settings import wintasks
    return fk.bg("schedule.windows", wintasks.read, 60, wait=20)


def get():
    from sonomill.settings import schedule as S
    try:
        rows = S.rows()
        running = S.scheduler_running()
    except Exception as e:
        return {"data": {"jobs": [], "running": False, "error": str(e)[:200]}, "status": "warn",
                "alerts": [{"key": "schedule-broken", "level": "warn", "text": "The job times can't be read: %s" % str(e)[:120],
                            "link": "#/settings/schedule"}]}
    alerts = []
    by_windows = _by_windows(running)
    if any(r["enabled"] for r in rows) and not running and not by_windows:
        alerts.append({"key": "scheduler-not-running", "level": "info", "link": "#/settings/schedule",
                       "text": "Sonomill's scheduler isn't running, so none of these jobs start by themselves."})
    return {"data": {"jobs": rows, "running": running, "by_windows": by_windows, "gap": S.GAP_MIN, "days": list(S.DAYS)},
            "status": "ok", "alerts": alerts}


def act(action, body, ctx):
    from sonomill.settings import schedule as S
    if action == "list":
        data = get()["data"]
        if data.get("by_windows"):
            data["windows"] = _windows()
        return 200, data
    if action == "save":
        changes = body.get("changes")
        if not isinstance(changes, dict) or not changes:
            return 400, {"error": "nothing to change"}
        rows = {r["name"]: r for r in S.rows(status={})}
        _clean, errors = S.validate(changes)
        if errors:
            return 400, {"error": " ".join(errors)}
        lines = []
        for name, c in _clean.items():
            r = rows.get(name) or {}
            kind = next((k for k in S.EDITABLE if k in c), r.get("kind"))
            value = c.get(kind, r.get("value")) if kind in c else r.get("value")
            enabled = c.get("enabled", r.get("enabled", True))
            before = _how(r.get("kind"), r.get("value"), r.get("enabled", True))
            after = _how(kind, value, enabled)
            moved = kind in S.EDITABLE and (kind, value) != (r.get("kind"), r.get("value"))
            if before != after or moved:                       # the time of a job that is off reads the same before and after
                lines.append("%s: %s" % (r.get("title") or name, after if enabled or not moved else
                                         "off, and %s once it is on" % _how(kind, value, True)))
        if not lines:
            return 200, {"ok": True, "message": "Nothing changed.", "data": get()["data"]}
        ctx.need_confirm(body, "Change when these jobs run? %s. The scheduler uses the new times within a minute."
                         % "; ".join(lines))
        errors = S.save(changes)
        if errors:
            return 400, {"error": " ".join(errors)}
        ctx.log("job times: %s" % "; ".join(lines))
        return 200, {"ok": True, "message": "Saved.", "data": get()["data"]}
    if action == "reset":
        name = body.get("job")
        rows = {r["name"]: r for r in S.rows(status={})}
        r = rows.get(name)
        if not r:
            return 400, {"error": "not a job"}
        d = r["default"]
        change = {"enabled": d["enabled"]}
        if d["kind"] in S.EDITABLE:
            change[d["kind"]] = d["value"]
        ctx.need_confirm(body, "Put %s back to its usual time (%s)?" % (r["title"], _how(d["kind"], d["value"], d["enabled"])))
        errors = S.save({name: change})
        if errors:
            return 400, {"error": " ".join(errors)}
        ctx.log("job times: %s back to default" % name)
        return 200, {"ok": True, "message": "Back to the usual time.", "data": get()["data"]}
    return 400, {"error": "unknown action"}
