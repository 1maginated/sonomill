r"""diskguard.py (13 Dec 2026, roadmap item 20): the storage guard for every job that writes to disk.

Two areas are watched: "library" (the music folder, sonopaths.LIB) and "data" (Sonomill's own folder, sonopaths.NAV:
databases, covers, digests, backups, models). Each has two floors in GB (GiB, as Windows shows them):

    warn   the dashboard shows the drive as low (this replaces the old hard-coded LOW_GB in dashboard/serverdata.py)
    stop   jobs that write there are held back; the owner gets an ntfy/webhook alert
    resume once held, jobs stay held until free space is back above this (stop + 5 GB by default), so a drive hovering
           at the floor doesn't flip jobs on and off

Defaults: library warn 50, stop 10, resume 15; data warn 15, stop 5, resume 10. users.json can change them, or switch the
guard off:

    "storage_guard": {"enabled": true, "library": {"warn": 50, "stop": 10, "resume": 15}, "data": {"warn": 15, "stop": 5}}

The older users.json "min_free_gb" (23 Nov) still sets the library's stop floor when "storage_guard" doesn't. A drive that
can't be read counts as below the floor (fail closed). The guard never deletes anything: it only holds jobs back, and they
run again by themselves at their next time once there is room.

    gate(job, areas)          -> None to go ahead, or the reason the job is held
    check(area)               -> {"area", "path", "free_gb", "warn", "stop", "level": "ok" | "warn" | "stop" | "off"}
    letter_warn_floors()      -> {"C": 15.0, "D": 50.0}: warn floors by drive letter, for the dashboard

The scheduler calls gate() before any job or step that has "writes": ["library", "data"] in schedule.default.json.
Every gate() updates digest/storage-guard.json. Standard library only.
"""
import json, os, shutil, sys, threading, time
from pathlib import Path

import sonomill.ops  # noqa: F401,E402  (puts the app folder on the import path for sonopaths)
import sonopaths
from sonomill.core.durable import replace_retry  # noqa: E402

AREAS = ("library", "data")
DEFAULTS = {"library": {"warn": 50.0, "stop": 10.0}, "data": {"warn": 15.0, "stop": 5.0}}
RESUME_GB = 5.0                        # default resume level = stop + this
REMIND_S = 6 * 3600                    # while a drive stays below its stop floor, one alert per area every 6 hours
STATUS = sonopaths.DIGEST / "storage-guard.json"
_lock = threading.Lock()


def _users_setting(name, default=None):
    try:
        from sonomill.core import users
        return users.setting(name, default)
    except Exception:
        return default


def _num(v):
    """A positive number, or None (bools, strings, zero and below don't count)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
        return None
    return float(v)


def settings(setting=None):
    """{"enabled": bool, "library": {"warn", "stop"}, "data": {"warn", "stop"}} with defaults filled in."""
    setting = setting or _users_setting
    raw = setting("storage_guard", None)
    raw = raw if isinstance(raw, dict) else {}
    out = {"enabled": raw.get("enabled", True) is not False}
    for area in AREAS:
        given = raw.get(area) if isinstance(raw.get(area), dict) else {}
        stop = _num(given.get("stop"))
        if stop is None and area == "library":
            stop = _num(setting("min_free_gb", None))
        stop = stop if stop is not None else DEFAULTS[area]["stop"]
        warn = _num(given.get("warn"))
        warn = warn if warn is not None else DEFAULTS[area]["warn"]
        resume = _num(given.get("resume"))
        resume = resume if resume is not None else stop + RESUME_GB
        out[area] = {"warn": max(warn, stop), "stop": stop, "resume": max(resume, stop)}
    return out


def stop_floor(area, setting=None):
    """The stop floor of one area in GB, or None while the guard is switched off."""
    s = settings(setting)
    return s[area]["stop"] if s["enabled"] else None


def path_of(area):
    return {"library": sonopaths.LIB, "data": sonopaths.NAV}.get(area)


def free_gb(path):
    """Free space on the drive holding `path`, in GB (GiB). Raises OSError when the drive can't be read."""
    return shutil.disk_usage(str(path)).free / float(1024 ** 3)


def _free_for(area):
    return free_gb(path_of(area))


def check(area, setting=None, free=None, held=False):
    if area not in AREAS:
        raise ValueError("unknown storage area %r (use %s)" % (area, " or ".join(AREAS)))
    s = settings(setting)
    floors = s[area]
    if free is None:
        try:
            free = _free_for(area)
        except OSError:
            free = None
    if not s["enabled"]:
        level = "off"
    elif free is None or free < floors["stop"] or (held and free < floors["resume"]):
        level = "stop"
    elif free < floors["warn"]:
        level = "warn"
    else:
        level = "ok"
    return {"area": area, "path": str(path_of(area)), "free_gb": None if free is None else round(free, 1),
            "warn": floors["warn"], "stop": floors["stop"], "resume": floors["resume"], "level": level}


def _read_status():
    try:
        st = json.loads(STATUS.read_text(encoding="utf-8"))
        return st if isinstance(st, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_status(st):
    try:
        STATUS.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATUS.with_name(STATUS.name + ".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        replace_retry(tmp, STATUS)
    except OSError:
        pass                            # a full disk can't take the status file either; the alert still goes out


def _alert(title, text, level):
    from sonomill.ops import health_alerts
    if not health_alerts.allowed("disk:guard", level):    # Settings > Alerts (roadmap item 39): the owner may switch it off
        return
    health_alerts.send(health_alerts.targets(), title, text, level)


def _why(area, c, held):
    if held and c["free_gb"] is not None and c["free_gb"] >= c["stop"]:
        return "the %s drive has %s free, not yet back above the storage guard's resume level of %g GB" % (
            area, _gb(c["free_gb"]), c["resume"])
    return "the %s drive has %s free, under the storage guard's floor of %g GB" % (area, _gb(c["free_gb"]), c["stop"])


def _gb(v):
    return "%.1f GB" % v if v is not None else "an unknown amount of space"


def gate(job, areas, setting=None, now=None, send=None):
    """None when `job` may write to every area in `areas`; otherwise the reason it is held back (and the owner is told)."""
    now = time.time() if now is None else now
    send = send or _alert
    reasons, msgs = [], []
    with _lock:
        st = _read_status()
        known = st.setdefault("areas", {})
        for area in areas:
            prev = known.get(area, {})
            c = check(area, setting=setting, held=prev.get("level") == "stop")
            rec = dict(c, t=now, held=list(prev.get("held") or []), alerted=prev.get("alerted"))
            if c["level"] == "stop":
                why = _why(area, c, prev.get("level") == "stop")
                reasons.append(why)
                if job not in rec["held"]:
                    rec["held"] = (rec["held"] + [job])[-10:]
                if not prev.get("alerted") or now - float(prev["alerted"]) >= REMIND_S:
                    rec["alerted"] = now
                    msgs.append(("Sonomill: %s drive nearly full" % area,
                                 "%s is held back: %s. Jobs that write there wait and run again by themselves once "
                                 "there is room. Sonomill deletes nothing; free some space on %s." % (job, why, c["path"]),
                                 "warn"))
            else:
                if prev.get("level") == "stop" and prev.get("alerted"):
                    msgs.append(("Sonomill: %s drive back above its floor" % area,
                                 "The %s drive has %s free again, so held jobs run at their next time." % (area, _gb(c["free_gb"])),
                                 "ok"))
                rec["held"], rec["alerted"] = [], None
            known[area] = rec
        st["updated"] = now
        _write_status(st)
    for title, text, level in msgs:
        try:
            send(title, text, level)
        except Exception:
            pass                        # an alert that can't be sent never changes what the guard decides
    return "; ".join(reasons) or None


def would_hold(areas, setting=None):
    """Like gate(), but only looks: no status file, no alert (for dry runs and previews)."""
    out = []
    for area in areas:
        held = _read_status().get("areas", {}).get(area, {}).get("level") == "stop"
        c = check(area, setting=setting, held=held)
        if c["level"] == "stop":
            out.append(_why(area, c, held))
    return "; ".join(out) or None


def _drive(path):
    return os.path.splitdrive(str(path))[0].rstrip(":").upper()


def letter_warn_floors(setting=None):
    """Warn floors by drive letter for the dashboard's disk rows. Without drive letters (Linux, Docker) the old defaults
    (C: 15, D: 50) stay, now taken from the data and library warn floors."""
    s = settings(setting)
    out = {}
    for area in AREAS:
        letter = _drive(path_of(area))
        if letter:
            out[letter] = max(out.get(letter, 0.0), s[area]["warn"])
    return out or {"C": s["data"]["warn"], "D": s["library"]["warn"]}


if __name__ == "__main__":
    for a in AREAS:
        print(json.dumps(check(a)))
