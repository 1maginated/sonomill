"""Listening now (UI-01, 20 Nov 2026): the data behind the hand-built Listening page (static/app/js/pages/listening.js).

It owns no rule of its own: track starts come from skipdata.read_starts() (the Now Playing log capture merged with the
getNowPlaying poll, nowplaying_poll.py) and every start is judged by skipdata.classify() against the scrobbles in a copy of
Navidrome's database, exactly as the mixes and the digest see them. This panel only groups the result for display.
Read-only. The database copy (skipdata._read_db, via dbsnap) is taken at most every REJUDGE seconds; the start files are
re-read on every call, so "now playing" is as fresh as the poller (10 s).

get() returns the usual {status, summary, alerts, blocks} (blocks for the classic page and Settings) plus "data", which the
Listening page draws. PAGE "listening" is a hand-built page, so this card is not stacked anywhere by itself.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta

import common as c

if str(c.NAV) not in sys.path:
    sys.path.append(str(c.NAV))
try:
    from sonomill.listening import skipdata as S
except Exception:            # the panel must still draw if skipdata is broken
    S = None

ID = "listening_now"
TITLE = "Listening now"
ORDER = 39
TTL = 20
PAGE, TAB, SLOT, ICON = "listening", None, "main", "headphones"

REJUDGE = 120                 # seconds between database copies
DAYS = 14
LOT = 3                       # "skipped a lot": at least this many skips in DAYS days and no finished play
_cache = {"t": 0.0, "songs": None, "by_v": None}


def _library():
    """(cand, dur, by_v, info) from one database copy, reused for REJUDGE seconds."""
    if _cache["songs"] is None or time.time() - _cache["t"] > REJUDGE:
        songs, scr = S._read_db()
        cand, dur, by_v = S.lookups(songs, scr)
        _cache.update(t=time.time(), songs=songs, cand=cand, dur=dur, by_v=by_v,
                      info={sid: (t or "", a or "", float(d or 0)) for sid, t, a, d in songs})
    return _cache["cand"], _cache["dur"], _cache["by_v"], _cache["info"]


def _day(ts):
    return datetime.fromtimestamp(ts).date()


BROWSER_DUP_S = 600          # a browser listen this close to a player start of the same title is that start (Web Scrobbler on Navidrome's web player)


def browser_plays(since, now, rows=(), listens=None):
    """1 Dec 2026: the owner's browser plays (Web Scrobbler -> listen_receiver.py -> digest/youtube-listens.jsonl) since `since`.
    They never reach a Navidrome player, so before this the Today card, the 14-day bars and Recent starts showed 0 on days
    the owner only listened on YouTube. Web Scrobbler sends a listen once half the song (or 4 min) has played, so each one is
    a play; there is no skip to judge. A listen of the same title as a captured player start within BROWSER_DUP_S is dropped.
    listens: rows to use instead of the file (tests). -> [{t, title, artist, duration, player}] oldest first."""
    try:
        from sonomill.listening import ytlistens
        norm = ytlistens.norm
        if listens is None:
            if not ytlistens.ENABLED:
                return []
            from sonomill.core import users
            listens = ytlistens.read_listens(uid=users.current())
    except Exception:
        return []
    starts = defaultdict(list)
    for r in rows:
        starts[norm(r.get("title", ""))].append(float(r["t"]))
    out = []
    for r in listens:
        try:
            t = float(r["listened_at"])
        except (KeyError, TypeError, ValueError):
            continue
        if not since <= t <= now + 60:
            continue
        if any(abs(t - x) <= BROWSER_DUP_S for x in starts.get(norm(r.get("title", "")), ())):
            continue
        out.append({"t": t, "title": r.get("title", ""), "artist": r.get("artist", ""),
                    "duration": float(r.get("duration_ms") or 0) / 1000.0,
                    "player": "%s in the browser" % (r.get("music_service") or "YouTube")})
    out.sort(key=lambda b: b["t"])
    return out


PING_IDLE_S = 600            # a "playing now" ping with no song length counts as playing for 10 minutes


def browser_ping(now, playing=None):
    """15 Dec 2026 (roadmap 43): the song the owner's browser started last (Web Scrobbler's "playing now" ping, which
    listen_receiver.py keeps in digest/browser-nowplaying.json), while it can still be playing: within its length + 60 s,
    or PING_IDLE_S without a length. The listen itself only arrives about halfway through the song, so without this a
    browser song showed up under Now playing late. playing: the ping to use instead of the file (tests; False = none).
    -> {t, title, artist, duration, player} or None."""
    if playing is None:
        try:
            from sonomill.listening import ytlistens
            if not ytlistens.ENABLED:
                return None
            from sonomill.core import users
            playing = ytlistens.now_playing(users.current())
        except Exception:
            return None
    if not isinstance(playing, dict) or not playing.get("title"):
        return None
    try:
        t = float(playing["at"])
        dur = float(playing.get("duration_ms") or 0) / 1000.0
    except (KeyError, TypeError, ValueError):
        return None
    if not t - 60 <= now < t + ((dur + 60) if dur else PING_IDLE_S):
        return None
    return {"t": t, "title": playing["title"], "artist": playing.get("artist", ""), "duration": dur,
            "player": "%s in the browser" % (playing.get("music_service") or "YouTube")}


def build(now=None, listens=None, playing=None):
    now = now or time.time()
    rows = S.read_starts()
    try:   # the dashboard is the owner's: only the owner's starts (multi-user slice 2; no-op with one account)
        from sonomill.core import users
        rows = [r for r in rows if users.feed_filter()(r)]
    except Exception:
        pass
    browser = browser_plays(now - DAYS * 86400, now, rows, listens)
    ping = browser_ping(now, playing)
    if not rows and not browser and not ping:
        return None
    if rows:
        cand, dur, by_v, info = _library()
        events, _cnt = S.classify(rows, cand, dur, by_v, now)
    else:
        info, events = {}, []
    by_t = {round(float(r["t"]), 1): r for r in rows}
    today = _day(now)
    since = now - DAYS * 86400

    def row_of(e):
        r = by_t.get(round(float(e["t"]), 1), {})
        t, a, d = info.get(e["id"], (r.get("title", ""), r.get("artist", ""), 0.0))
        return {"t": e["t"], "title": t or r.get("title", ""), "artist": a or r.get("artist", ""), "player": r.get("player", ""),
                "outcome": e["outcome"], "listened": e.get("listened"), "duration": d, "id": e["id"]}

    # now playing: the newest start, still within its song's length (+ 60 s), from any player
    last = rows[-1] if rows else {}
    lt = float(last["t"]) if rows else 0.0
    ev_last = next((e for e in reversed(events) if abs(e["t"] - lt) < 1), None)
    d_last = info.get(ev_last["id"], ("", "", 0.0))[2] if ev_last else 0.0
    playing = ev_last is not None and ev_last["outcome"] == "open" and now - lt < (d_last or 300) + 60
    first_seen = {}
    for e in events:
        first_seen.setdefault(e["id"], e["t"])
    np = {"title": last.get("title", ""), "artist": last.get("artist", ""), "player": last.get("player", ""), "started": lt,
          "elapsed": round(now - lt), "duration": round(d_last), "state": "playing" if playing else "idle", "src": last.get("src", "log")}
    if browser and browser[-1]["t"] > lt and not playing:   # 1 Dec 2026: a newer browser play is the last thing played
        b = browser[-1]
        on = now - b["t"] < (b["duration"] or 300) + 60
        np = {"title": b["title"], "artist": b["artist"], "player": b["player"], "started": b["t"], "elapsed": round(now - b["t"]),
              "duration": round(b["duration"]), "state": "playing" if on else "idle", "src": "browser",
              "plays_today": sum(1 for x in browser if x["title"] == b["title"] and _day(x["t"]) == today)}
        ev_last = None
    # 15 Dec 2026 (roadmap 43): a browser song that just started wins over anything older; its listen comes later
    if ping and ping["t"] >= lt and ping["t"] >= (browser[-1]["t"] if browser else 0):
        np = {"title": ping["title"], "artist": ping["artist"], "player": ping["player"], "started": ping["t"],
              "elapsed": max(0, round(now - ping["t"])), "duration": round(ping["duration"]), "state": "playing", "src": "browser",
              "plays_today": sum(1 for x in browser if x["title"] == ping["title"] and _day(x["t"]) == today)}
        ev_last = None
    if ev_last:
        sid = ev_last["id"]
        np["plays_today"] = sum(1 for e in events if e["id"] == sid and _day(e["t"]) == today and e["outcome"] in ("completed", "open"))
        sk = [e["t"] for e in events if e["id"] == sid and e["outcome"] == "skipped"]
        np["last_skip_days"] = int((now - max(sk)) // 86400) if sk else None

    # today (player starts judged by skipdata, plus browser plays, which are always plays)
    td = [e for e in events if _day(e["t"]) == today]
    bt = [b for b in browser if _day(b["t"]) == today]
    done = sum(1 for e in td if e["outcome"] == "completed")
    skipped = sum(1 for e in td if e["outcome"] == "skipped")
    judged = done + skipped
    listened = sum(info.get(e["id"], ("", "", 0.0))[2] for e in td if e["outcome"] == "completed") + \
        sum(e["listened"] or 0 for e in td if e["outcome"] == "skipped") + sum(b["duration"] for b in bt)
    firsts = sum(1 for sid, t in first_seen.items() if _day(t) == today)

    # last DAYS days
    per = defaultdict(Counter)
    for e in events:
        if e["t"] >= since:
            per[_day(e["t"]).isoformat()][e["outcome"]] += 1
    for b in browser:
        per[_day(b["t"]).isoformat()]["browser"] += 1
    days = []
    for i in range(DAYS - 1, -1, -1):
        k = (today - timedelta(days=i)).isoformat()
        p = per.get(k, Counter())
        days.append({"day": k, "played": p["completed"] + p["browser"], "skipped": p["skipped"], "starts": sum(p.values()),
                     "browser": p["browser"]})

    # skipped a lot: LOT+ skips in the window and never finished in it
    sk, fin = Counter(), Counter()
    for e in events:
        if e["t"] >= since:
            if e["outcome"] == "skipped": sk[e["id"]] += 1
            elif e["outcome"] == "completed": fin[e["id"]] += 1
    lot = [{"title": info.get(s, ("?",))[0], "artist": info.get(s, ("", ""))[1], "skips": n}
           for s, n in sk.most_common() if n >= LOT and not fin[s]][:6]

    recent = [row_of(e) for e in events[-8:]] + [
        {"t": b["t"], "title": b["title"], "artist": b["artist"], "player": b["player"], "outcome": "completed", "listened": None,
         "duration": b["duration"], "id": ""} for b in browser[-8:]]
    if ping and not any(abs(b["t"] - ping["t"]) <= BROWSER_DUP_S and b["title"] == ping["title"] for b in browser):
        recent.append({"t": ping["t"], "title": ping["title"], "artist": ping["artist"], "player": ping["player"],
                       "outcome": "open", "listened": None, "duration": ping["duration"], "id": ""})
    recent = sorted(recent, key=lambda r: r["t"])[-8:][::-1]
    api_rows = sum(1 for r in rows if r.get("src") == "api")
    return {"now": np,
            "today": {"plays": done + len(bt), "skipped": skipped, "skip_rate": round(skipped / judged, 3) if judged else None,
                      "judged": judged, "starts": len(td), "browser": len(bt), "listened_s": round(listened), "first_listens": firsts},
            "days": days, "skipped_lot": lot, "recent": recent,
            "capture": {"starts": len(rows), "from_poll": api_rows, "browser": len(browser),
                        "first": rows[0]["t"] if rows else (browser[0]["t"] if browser else ping["t"]), "judged_at": _cache["t"]}}


def get():
    if S is None:
        return {"status": "bad", "summary": "skipdata.py did not load", "alerts": [],
                "blocks": [{"type": "text", "tone": "bad", "text": str(_sp.NAV / r"skipdata.py could not be imported.")}]}
    data = build()
    if not data:
        return {"status": "warn", "summary": "no track starts captured yet", "alerts": [], "data": None,
                "blocks": [{"type": "text", "tone": "warn", "text": "No starts in digest\\nowplaying.jsonl or digest\\nowplaying-api.jsonl yet."}]}
    n, t = data["now"], data["today"]
    alerts = []
    poll_age = c.file_age(c.DIGEST / "nowplaying-api.jsonl")
    try:   # 30 Nov 2026 (section C): no poll warning when the poll is switched off on purpose (the plugin replaces it)
        poll_on, label = _sp.player_switch("nowplaying_poll"), _sp.player_switch("player_label")
    except Exception:
        poll_on, label = True, "AmpSonic"
    if poll_age is None and poll_on:
        alerts.append({"level": "warn", "text": "The getNowPlaying poller has written nothing yet: %s plays are not captured (nowplaying_poll.py)" % label})
    rate = "n/a" if t["skip_rate"] is None else "%d%%" % round(100 * t["skip_rate"])
    summary = ("%s - %s on %s" % (n["artist"], n["title"], n["player"]) if n["state"] == "playing" else "nothing playing") + \
        " · today %d plays, %s skipped" % (t["plays"], rate)
    blocks = [{"type": "stats", "items": [c.stat("Plays today", t["plays"]), c.stat("Skip rate today", rate, "%d of %d judged starts" % (t["skipped"], t["judged"])),
                                          c.stat("First listens", t["first_listens"])]},
              {"type": "table", "title": "Recent starts", "cols": ["When", "Artist", "Title", "Outcome"],
               "rows": [[datetime.fromtimestamp(r["t"]).strftime("%a %H:%M"), r["artist"][:30], r["title"][:50], r["outcome"]] for r in data["recent"]]}]
    return {"status": "warn" if alerts else "ok", "summary": summary, "alerts": alerts, "blocks": blocks, "data": data}
