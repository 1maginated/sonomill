r"""Refresh now, for one Daily mix (15 Dec 2026, roadmap item 28c).

Daily mixes are one fixed list per day on purpose (daily-mixes.py, the day flips at 4 AM). "Refresh now" on the listener
page asks for a new draw of one of them today:

  1. The listener page (sonoweb/playlistweb.py) adds a request to the listener's own mix-refresh.json
     (users.state_path, so the owner's sits in digest\ and anyone else's in digest\users\<uid>\).
  2. daily-mixes.py, which the scheduler runs every 8 minutes for each listener, sees a request newer than the last one
     it handled for that mix, draws the mix again with songs left out that are in today's list, and notes the request
     as handled in its own state (daily-mixes-state.json "refreshed"). The two files have one writer each, so neither
     can lose the other's change.
  3. Navidrome picks the changed playlist file up as it always does; the playlist keeps its id, so the listener's link
     to it keeps working.

LIMIT refreshes per listener per day, counted from the requests themselves. Radio and Discovery have draws of their own
(radio.py, discovery.py) and are not refreshed here.
"""
import json
import os
import time
from datetime import datetime, timedelta
from sonomill.core.durable import replace_retry

LIMIT = 3                     # refreshes per listener per day
DAY_START_HOUR = 4            # as daily-mixes.py: the day flips at 4 AM
KEEP_S = 2 * 86400            # requests older than two days are dropped when the file is written
FILE = "mix-refresh.json"
NOT_REFRESHED = ("daily - radio", "daily - discovery")


def refreshable(name):
    """Is this one of the Daily mixes daily-mixes.py draws with pick_tracks (genre, mood, Wild Card)?"""
    n = str(name or "").strip().lower()
    return n.startswith("daily - ") and n not in NOT_REFRESHED


def day_of(t):
    return (datetime.fromtimestamp(t) - timedelta(hours=DAY_START_HOUR)).date().isoformat()


def path(uid):
    from sonomill.core import users
    return users.state_path(FILE, uid=uid)


def _read(p):
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        reqs = d.get("requests") if isinstance(d, dict) else None
        return [r for r in reqs if isinstance(r, dict) and r.get("name") and isinstance(r.get("at"), (int, float))] \
            if isinstance(reqs, list) else []
    except (OSError, ValueError):
        return []


def requests(uid=None, p=None):
    return _read(str(p or path(uid)))


def left(uid=None, now=None, p=None):
    """Refreshes this listener has left today."""
    now = time.time() if now is None else now
    today = day_of(now)
    return max(0, LIMIT - sum(1 for r in requests(uid, p) if day_of(r["at"]) == today))


def pending(uid=None, handled=None, p=None):
    """{mix name: newest request time} for requests newer than the one daily-mixes.py last handled for that mix.
    handled: {mix name: request time} from daily-mixes-state.json "refreshed"."""
    handled = handled or {}
    out = {}
    for r in requests(uid, p):
        n = str(r["name"])
        if r["at"] > float(handled.get(n) or 0) and r["at"] > out.get(n, 0):
            out[n] = r["at"]
    return out


def request(uid, name, now=None, p=None, handled=None):
    """Ask for a new draw of mix `name` today. -> (ok, message, left today)."""
    now = time.time() if now is None else now
    p = str(p or path(uid))
    if not refreshable(name):
        return False, "Only the Daily mixes can be refreshed.", left(uid, now, p)
    if name in pending(uid, handled, p):
        return False, "%s is already being refreshed. The new list is ready within about 10 minutes." % name, left(uid, now, p)
    n = left(uid, now, p)
    if n <= 0:
        return False, "You've refreshed %d mixes today. You can refresh again after 4 AM." % LIMIT, 0
    reqs = [r for r in _read(p) if now - r["at"] < KEEP_S] + [{"name": str(name)[:120], "at": now}]
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"requests": reqs}, f, indent=1)
    replace_retry(tmp, p)
    return True, "Refreshing %s. The new list is ready within about 10 minutes." % name, n - 1


def handled(uid=None):
    """{mix name: request time} daily-mixes.py has handled for this listener (its state's "refreshed")."""
    from sonomill.core import users
    import sonopaths
    st = users.state_path("daily-mixes-state.json", uid=uid, legacy=str(sonopaths.MUSIC / "daily-mixes-state.json"))
    try:
        with open(st, encoding="utf-8") as f:
            d = json.load(f).get("refreshed")
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}
