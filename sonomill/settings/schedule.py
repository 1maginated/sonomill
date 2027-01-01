r"""sonomill/settings/schedule.py, was schedule_settings.py (14 Dec 2026, roadmap item 41a): read and change when Sonomill's jobs run, for Settings > Schedule.

The jobs come from schedule.default.json (shipped, replaced on upgrade) with your changes from schedule.json merged in, the
same way scheduler.py merges them. This module only edits schedule.json's "jobs" overrides for the trigger and the on/off
switch; step overrides and "extra_jobs" you wrote by hand are kept. scheduler.py notices the change within a minute.

Editable per timed job: on or off, and one of
    every   "15m" or "2h"      (5 minutes to 24 hours)
    daily   "03:30"            (this computer's local time; TZ in Docker)
    weekly  "mon,thu 03:05"
Jobs with a "cron" line show it and can only be switched on or off here. Services (the dashboard, the listener page) and
one-time start jobs are not listed: they are not timed.

Heavy jobs (the ones that fill the library or data drives, plus the nightly digest, AI covers and the backup) may not
start within 20 minutes of each other on the same day, so a change that stacks them is refused with both names.

Standard library only (no APScheduler needed to check a change).
"""
from pathlib import Path as _P
import copy, datetime as _dt, json, os, re

import sonomill.settings   # puts the app folder (schedule.default.json, schedule.json) on the import path
from sonomill.core.durable import replace_retry

HERE = sonomill.settings.app_folder()
DEFAULT_FILE = HERE / "schedule.default.json"
USER_FILE = _P(os.environ.get("SONO_SCHEDULE") or (HERE / "schedule.json"))
TRIGGERS = ("every", "daily", "weekly", "cron", "service", "at_start")
EDITABLE = ("every", "daily", "weekly")
HEAVY = {"nightly-digest", "cover-ai", "discovery-weekly", "tempo-tiers", "backup"}
GAP_MIN = 20
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_EVERY = re.compile(r"^(\d{1,4})([mh])$")


def _read(path):
    try:
        d = json.loads(_P(path).read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _trigger(j):
    for k in TRIGGERS:
        if j.get(k) not in (None, False, ""):
            return k, j[k]
    return None, None


def merged(default=None, user=None):
    """The jobs as scheduler.py sees them: [(job, default job)], with the admin's own ones ("extra_jobs") after the shipped ones."""
    base = _read(default or DEFAULT_FILE)
    usr = _read(user or USER_FILE)
    over = usr.get("jobs") if isinstance(usr.get("jobs"), dict) else {}
    out = []
    own = usr.get("extra_jobs") if isinstance(usr.get("extra_jobs"), list) else []
    for d in (base.get("jobs") or []) + [x for x in own if isinstance(x, dict) and x.get("name")]:
        j = copy.deepcopy(d)
        o = over.get(d.get("name")) or {}
        if isinstance(o, dict):
            if any(k in o for k in TRIGGERS):
                for k in TRIGGERS:
                    j.pop(k, None)
            for k, v in o.items():
                if k != "steps":
                    j[k] = v
        out.append((j, d))
    return out


# ---- checking ----------------------------------------------------------------------------------------------------------
def check_value(kind, value):
    """-> cleaned value, or raises ValueError with a sentence for the admin."""
    v = str(value or "").strip().lower().replace(" ", "") if kind != "weekly" else re.sub(r"\s+", " ", str(value or "").strip().lower())
    if kind == "every":
        m = _EVERY.match(v)
        if not m:
            raise ValueError("write how often as minutes or hours, such as 15m or 2h")
        mins = int(m.group(1)) * (60 if m.group(2) == "h" else 1)
        if not 5 <= mins <= 1440:
            raise ValueError("every must be between 5 minutes and 24 hours")
        return v
    if kind == "daily":
        if not _HHMM.match(v):
            raise ValueError("write the time as HH:MM, 24-hour, such as 03:30")
        return v
    if kind == "weekly":
        parts = v.split(" ")
        if len(parts) != 2 or not _HHMM.match(parts[1]):
            raise ValueError("weekly needs days and a time, such as mon,thu 03:05")
        days = [d[:3] for d in parts[0].split(",") if d]
        if not days or any(d not in DAYS for d in days) or len(set(days)) != len(days):
            raise ValueError("weekly days are mon, tue, wed, thu, fri, sat, sun")
        return "%s %s" % (",".join(sorted(days, key=DAYS.index)), parts[1])
    raise ValueError("how often is every, daily or weekly")


def _starts(j):
    """(days, minute of day) for a daily or weekly job, else None."""
    k, v = _trigger(j)
    if k == "daily":
        h, m = v.split(":")
        return set(DAYS), int(h) * 60 + int(m)
    if k == "weekly":
        days, t = v.split(" ")
        h, m = t.split(":")
        return {d[:3] for d in days.split(",")}, int(h) * 60 + int(m)
    return None


def _heavy(j):
    return j.get("name") in HEAVY or bool(j.get("writes"))


def clashes(jobs):
    """Pairs of switched-on heavy jobs that start less than GAP_MIN minutes apart in the week (Sunday night wraps to
    Monday morning). -> [(title a, title b, minutes apart)]"""
    times = []
    for j in jobs:
        s = _starts(j) if _heavy(j) and j.get("enabled", True) is not False else None
        if s:
            times.append((j.get("title") or j["name"], [DAYS.index(d) * 1440 + s[1] for d in s[0]]))
    week = 7 * 1440
    out = []
    for i, (a, ta) in enumerate(times):
        for b, tb in times[i + 1:]:
            gap = min(min(abs(x - y), week - abs(x - y)) for x in ta for y in tb)
            if gap < GAP_MIN:
                out.append((a, b, gap))
    return out


def validate(changes, pairs=None):
    """changes: {job name: {"enabled": bool, and at most one of every/daily/weekly}}. -> (clean, [errors])."""
    pairs = merged() if pairs is None else pairs
    by = {j["name"]: (j, d) for j, d in pairs}
    clean, errors = {}, []
    if not isinstance(changes, dict) or not changes:
        return {}, ["nothing to change"]
    for name, ch in changes.items():
        if name not in by or not isinstance(ch, dict):
            errors.append("%s is not a job" % str(name)[:40])
            continue
        j, _d = by[name]
        kind, _v = _trigger(j)
        if kind in ("service", "at_start"):
            errors.append("%s is not a timed job" % (j.get("title") or name))
            continue
        c = {}
        for k, v in ch.items():
            if k == "enabled":
                if not isinstance(v, bool):
                    errors.append("%s: on or off" % name)
                c[k] = v
            elif k in EDITABLE:
                if kind == "cron":
                    errors.append("%s runs on a cron line; change it in schedule.json" % (j.get("title") or name))
                    continue
                try:
                    c[k] = check_value(k, v)
                except ValueError as e:
                    errors.append("%s: %s" % (j.get("title") or name, e))
            else:
                errors.append("%s: %s can't be changed here" % (name, str(k)[:30]))
        if sum(1 for k in c if k in EDITABLE) > 1:
            errors.append("%s: one of every, daily or weekly" % name)
        clean[name] = c
    if errors:
        return {}, errors
    after = []
    for j, _d in pairs:
        j = copy.deepcopy(j)
        c = clean.get(j["name"]) or {}
        if any(k in c for k in EDITABLE):
            for k in TRIGGERS:
                j.pop(k, None)
        j.update(c)
        after.append(j)
    before = {(a, b): gap for a, b, gap in clashes([j for j, _d in pairs])}
    for a, b, gap in clashes(after):
        if gap < before.get((a, b), GAP_MIN):                  # two that clash already may stay, but not get closer
            errors.append("%s and %s would start %d minutes apart. Heavy jobs need %d minutes between them."
                          % (a, b, gap, GAP_MIN))
    return (clean, []) if not errors else ({}, errors)


# ---- reading and saving ------------------------------------------------------------------------------------------------
def _status():
    try:
        from sonomill.ops import scheduler
        return scheduler.read_status() or {}
    except Exception:
        return {}


def rows(now=None, status=None):
    """What Settings > Schedule shows."""
    st = _status() if status is None else status
    jobs = st.get("jobs") or {}
    out = []
    for j, d in merged():
        kind, val = _trigger(j)
        if kind in ("service", "at_start", None):
            continue
        dk, dv = _trigger(d)
        s = jobs.get(j["name"]) or {}
        out.append({"name": j["name"], "title": j.get("title") or j["name"], "kind": kind, "value": val,
                    "enabled": j.get("enabled", True) is not False, "heavy": _heavy(j),
                    "default": {"kind": dk, "value": dv, "enabled": d.get("enabled", True) is not False},
                    "next_run": s.get("next_run"), "last_end": s.get("last_end"), "last_exit": s.get("last_exit")})
    return out


def scheduler_running(status=None, now=None):
    st = _status() if status is None else status
    beat = ((st.get("jobs") or {}).get("_scheduler") or {}).get("heartbeat") or st.get("updated")
    try:
        age = ((_dt.datetime.now() if now is None else now) - _dt.datetime.fromisoformat(beat)).total_seconds()
    except Exception:
        return False
    return age < 300


def save(changes, path=None):
    """Write the changes to schedule.json. -> [errors] (nothing written when there are any)."""
    path = _P(path or USER_FILE)
    pairs = merged(user=path)
    clean, errors = validate(changes, pairs)
    if errors:
        return errors
    defaults = {d["name"]: d for _j, d in pairs}
    try:
        from sonomill.core.config_lock import lock_config
    except Exception:
        lock_config = None
    import contextlib
    with (lock_config(path) if lock_config else contextlib.nullcontext()):
        raw = _read(path)
        over = dict(raw.get("jobs")) if isinstance(raw.get("jobs"), dict) else {}
        for name, c in clean.items():
            o = dict(over.get(name)) if isinstance(over.get(name), dict) else {}
            d = defaults[name]
            if "enabled" in c:
                if c["enabled"] == (d.get("enabled", True) is not False):
                    o.pop("enabled", None)
                else:
                    o["enabled"] = c["enabled"]
            new = [k for k in EDITABLE if k in c]
            if new:
                for k in TRIGGERS:
                    o.pop(k, None)
                dk, dv = _trigger(d)
                if (new[0], c[new[0]]) != (dk, dv):
                    o[new[0]] = c[new[0]]
            if o:
                over[name] = o
            else:
                over.pop(name, None)
        raw["jobs"] = over
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        replace_retry(tmp, path)
    return []
