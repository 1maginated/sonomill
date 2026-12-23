r"""Keep or "Not for me" on a Discovery pick, from the listener page (20 Dec 2026, roadmap item 68).

The Discovery card on the listener's Mixes page lists this week's trial songs. Each one can be kept for good or dropped:

  1. The listener page (sonoweb/mydash.py) writes the choice to the listener's own discovery\choices.json, next to
     Discovery's state.json (users.state_dir, so the owner's sits in digest\discovery\ and anyone else's in
     digest\users\<uid>\discovery\). The page writes only this file; Discovery writes only state.json, so neither can
     lose the other's change.
  2. A dropped song leaves the listener's lists at once: the card hides it, and daily-mixes.py (every 8 minutes) leaves
     it out of "Daily - Discovery" and the Daily mixes (dropped()).
  3. The weekly judge (engine.py judge) settles every choice first: Keep -> "kept" (the file moves into the library, as
     when a song is played enough), Not for me -> "removed" with the year-long cooldown. It notes the choice on the track
     ("choice": "keep" / "drop"), and the next week's plan takes it into account: a kept song becomes a seed (more like
     it), a dropped song's seed gives fewer picks and its artist is held back for a while (plan_signals()).

A choice counts only while its song is still on trial; "none" takes a waiting choice back. The card lists the songs they
said "Not for me" to until the weekly run settles them (settles_at()), each with Take back. Nothing here moves a file.
"""
import json
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from sonomill.core.durable import replace_retry

FILE = "choices.json"
CHOICES = ("keep", "drop")
YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
MEMORY_WEEKS = 8            # how long a choice shapes the next weeks' plans
ARTIST_HOLD_WEEKS = 8       # an artist the listener said "Not for me" to is not picked again for this long


def folder(uid=None):
    """The listener's discovery folder (where state.json lives)."""
    from sonomill.core import users
    return Path(str(users.state_dir(uid))) / "discovery"


def _read_json(p, default):
    try:
        with open(p, encoding="utf-8-sig") as f:
            d = json.load(f)
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


def _state_tracks(d):
    return (_read_json(Path(d) / "state.json", {}).get("tracks") or {})


def read(d):
    """{video id: {"choice", "at"}} as written by the page, whatever the songs' state."""
    raw = _read_json(Path(d) / FILE, {}).get("choices") or {}
    return {k: v for k, v in raw.items() if isinstance(v, dict) and v.get("choice") in CHOICES and YT_ID.match(str(k))}


def pending(d, tracks=None):
    """Choices for songs still on trial: {video id: "keep" | "drop"}. The judge settles these."""
    tracks = _state_tracks(d) if tracks is None else tracks
    return {k: v["choice"] for k, v in read(d).items() if (tracks.get(k) or {}).get("status") == "trial"}


def dropped(d):
    """Video ids the listener said "Not for me" to that are still on trial (daily-mixes.py leaves them out)."""
    return {k for k, c in pending(d).items() if c == "drop"}


def _write(d, choices):
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    p = d / FILE
    tmp = p.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"choices": choices}, f, indent=1)
    replace_retry(tmp, p)


def choose(d, vid, choice, now=None):
    """Save the listener's choice for one pick ("keep", "drop", or "none" to take it back). -> message for the page.
    Raises ValueError for a song that isn't one of their trial songs."""
    now = time.time() if now is None else now
    vid = str(vid or "")
    if choice not in CHOICES + ("none",):
        raise ValueError("Choose Keep or Not for me.")
    t = _state_tracks(d).get(vid) if YT_ID.match(vid) else None
    if not t:
        raise ValueError("That song isn't one of your Discovery picks.")
    if t.get("status") != "trial":
        raise ValueError("That song's trial has already ended, so it can't be changed here.")
    tracks = _state_tracks(d)
    keep = {k: v for k, v in read(d).items() if (tracks.get(k) or {}).get("status") == "trial"}   # settled ones drop off
    if choice == "none":
        keep.pop(vid, None)
    else:
        keep[vid] = {"choice": choice, "at": now}
    _write(d, keep)
    title = str(t.get("title") or "This song")
    if choice == "keep":
        return "%s stays in your library for good." % title
    if choice == "drop":
        return "%s is gone from your lists. Discovery will pick fewer songs like it." % title
    return "%s is back on trial." % title


_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _weekly_job():
    """The discovery-weekly job: schedule.default.json with schedule.json's change to it. Read here, not through
    scheduler.load_jobs, which checks every trigger with a package an install on Windows tasks may not have."""
    from sonomill.ops import scheduler
    job = next(j for j in scheduler._read(scheduler.DEFAULT_FILE)["jobs"] if j.get("name") == "discovery-weekly")
    mine = (scheduler._read(scheduler.USER_FILE).get("jobs") or {}).get("discovery-weekly") or {}
    if any(k in mine for k in scheduler.TRIGGER_KEYS):
        job = {k: v for k, v in job.items() if k not in scheduler.TRIGGER_KEYS}
    return dict(job, **mine)


def settles_at(now, job=None):
    """When the weekly run next settles the waiting choices (a datetime in now's zone), from the "weekly" of the
    discovery-weekly job; None when that job is off or has another kind of trigger."""
    try:
        job = _weekly_job() if job is None else job
        if job.get("enabled", True) is False:
            return None
        days, clock = str(job["weekly"]).lower().split()
        hour, minute = (int(x) for x in clock.split(":"))
        runs = [(now + timedelta(days=(_DAYS.index(d[:3]) - now.weekday()) % 7)).replace(hour=hour, minute=minute, second=0, microsecond=0)
                for d in days.split(",")]
        return min(r if r > now else r + timedelta(days=7) for r in runs)
    except Exception:                                      # a schedule this can't read: the page then names no date
        return None


def days_left(track, now, trial_days):
    """Whole days until the judge decides this trial song (the 14-day trial, 7 more after a low-activity rollover)."""
    try:
        added = datetime.fromisoformat(str(track.get("added")))
    except (TypeError, ValueError):
        return None
    if added.tzinfo is None:
        added = added.replace(tzinfo=now.tzinfo)
    limit = int(trial_days) + (7 if track.get("rollover") else 0)
    left = (added.date() + timedelta(days=limit) - now.astimezone(added.tzinfo).date()).days
    return max(0, left)


def plan_signals(tracks, now):
    """What recent choices tell the next plan, from Discovery's own state (choices the judge settled).
    -> {"kept": [video ids, newest first], "seed_drops": {seed: count}, "artists": {normalised artist names}}.
    Only choices decided within MEMORY_WEEKS (artists: ARTIST_HOLD_WEEKS) count."""
    def when(t):
        try:
            d = datetime.fromisoformat(str(t.get("decided")))
            return d if d.tzinfo else d.replace(tzinfo=now.tzinfo)
        except (TypeError, ValueError):
            return None
    kept, seed_drops, artists = [], {}, set()
    for vid, t in tracks.items():
        c, d = t.get("choice"), when(t)
        if c not in CHOICES or d is None:
            continue
        age = now - d
        if c == "keep" and age <= timedelta(weeks=MEMORY_WEEKS) and YT_ID.match(vid):
            kept.append((d, vid))
        if c == "drop":
            if age <= timedelta(weeks=MEMORY_WEEKS) and t.get("seed"):
                seed_drops[t["seed"]] = seed_drops.get(t["seed"], 0) + 1
            if age <= timedelta(weeks=ARTIST_HOLD_WEEKS) and t.get("artist"):
                artists.add(str(t["artist"]))
    return {"kept": [v for _, v in sorted(kept, reverse=True)], "seed_drops": seed_drops, "artists": artists}
