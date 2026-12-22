r"""gapplays.py - plays from the days the server was off (3 to 14 Nov 2026), for Radio, the daily mixes and recommend.py.

Navidrome has no scrobbles for those days. AmpSonic's own statistics screen does know which songs were played
(top 10, with play counts); listening-gap-match.py matched them to library songs (listening-gap-matches.json).
This module turns those matches into (timestamp, song id) pairs shaped like the scrobbles the engines already read.

What is real and what is estimated:
  real       which songs, how many times each (minus what the server already scrobbled on 1 and 2 Nov)
  estimated  WHEN: each song's plays are spread over 3 to 14 Nov in proportion to the estimated plays per day
             (listening-gap-ampsonic-2026-11.json), always at 16:00 UTC (noon in Trinidad). The hour is a
             placeholder, so callers must NOT use these for time-of-day statistics.
Only about 53 of the roughly 440 gap plays are covered (the phone lists no more than the top 10 songs); the rest
cannot be tied to songs and is shown only as a count on the dashboard.

Switch off: environment variable GAP_PLAYS=0 (or ENABLED = False). Any problem returns [] (the old behaviour).
Look at it:  python -m sonomill.listening.gapplays
"""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

ENABLED = os.environ.get("GAP_PLAYS", "1") != "0"
import sonomill.listening  # noqa: F401,E402  (puts the app folder on the import path)
HERE = sonomill.listening.app_folder()
GAP = HERE / "listening-gap-ampsonic-2026-11.json"
MATCHES = HERE / "listening-gap-matches.json"
_cache = {"plays": None}


def _load():
    gap = json.loads(GAP.read_text(encoding="utf-8"))
    matches = json.loads(MATCHES.read_text(encoding="utf-8")).get("matches", [])
    days = [(d, float(v.get("plays_est", 0))) for d, v in sorted((gap.get("gap_days_estimate") or {}).items())
            if float(v.get("plays_est", 0)) > 0]
    total = sum(w for _d, w in days)
    out = []
    if not days or total <= 0:
        return out
    for m in matches:
        n = int(m.get("gap_plays", 0))
        vid = m.get("vid")
        if not vid or n <= 0:
            continue
        for i in range(n):
            q = (i + 0.5) / n * total              # the day that holds this play's quantile of the activity
            acc = 0.0
            for d, w in days:
                acc += w
                if q <= acc:
                    break
            day = datetime.strptime(d, "%Y-%m-%d").replace(hour=16, tzinfo=timezone.utc)
            out.append((day.timestamp(), vid))
    return sorted(out)


def switch_on():
    """30 Nov 2026 (section C): "gap_recovery" player switch (AmpSonic stats screenshots; owner-only, off for public installs)."""
    try:
        import sonopaths
        return bool(sonopaths.player_switch("gap_recovery"))
    except Exception:
        return True


def plays(now=None, uid=None):
    """[(unix time, song id)] of gap plays that already happened ([] when switched off or on any problem).
    These are the owner's AmpSonic plays (Nov 2026 outage); any other user (users.py uid) gets [] (multi-user slice 2)."""
    if not ENABLED or not switch_on():
        return []
    try:
        from sonomill.core import users
        if (uid or users.current()) != users.OWNER_UID:
            return []
    except Exception:
        return []
    try:
        if _cache["plays"] is None:
            _cache["plays"] = _load()
        if now is None:
            now = datetime.now(timezone.utc).timestamp()
        return [(t, sid) for t, sid in _cache["plays"] if t <= now]
    except Exception:
        return []


def counts(uid=None):
    """{song id: gap plays} (the owner's; {} for any other user)."""
    out = {}
    for _t, sid in plays(uid=uid):
        out[sid] = out.get(sid, 0) + 1
    return out


if __name__ == "__main__":
    p = plays()
    print("gap plays: %d for %d songs" % (len(p), len(counts())))
    by_day = {}
    for t, _sid in p:
        d = datetime.fromtimestamp(t, timezone(timedelta(hours=-4))).strftime("%Y-%m-%d")
        by_day[d] = by_day.get(d, 0) + 1
    for d in sorted(by_day):
        print(d, by_day[d])
