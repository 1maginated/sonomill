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
    import skipdata as S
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


def build(now=None):
    now = now or time.time()
    rows = S.read_starts()
    try:   # the dashboard is the owner's: only the owner's starts (multi-user slice 2; no-op with one account)
        import users
        rows = [r for r in rows if users.feed_filter()(r)]
    except Exception:
        pass
    if not rows:
        return None
    cand, dur, by_v, info = _library()
    events, _cnt = S.classify(rows, cand, dur, by_v, now)
    by_t = {round(float(r["t"]), 1): r for r in rows}
    today = _day(now)
    since = now - DAYS * 86400

    def row_of(e):
        r = by_t.get(round(float(e["t"]), 1), {})
        t, a, d = info.get(e["id"], (r.get("title", ""), r.get("artist", ""), 0.0))
        return {"t": e["t"], "title": t or r.get("title", ""), "artist": a or r.get("artist", ""), "player": r.get("player", ""),
                "outcome": e["outcome"], "listened": e.get("listened"), "duration": d, "id": e["id"]}

    # now playing: the newest start, still within its song's length (+ 60 s), from any player
    last = rows[-1]
    lt = float(last["t"])
    ev_last = next((e for e in reversed(events) if abs(e["t"] - lt) < 1), None)
    d_last = info.get(ev_last["id"], ("", "", 0.0))[2] if ev_last else 0.0
    playing = ev_last is not None and ev_last["outcome"] == "open" and now - lt < (d_last or 300) + 60
    first_seen = {}
    for e in events:
        first_seen.setdefault(e["id"], e["t"])
    np = {"title": last.get("title", ""), "artist": last.get("artist", ""), "player": last.get("player", ""), "started": lt,
          "elapsed": round(now - lt), "duration": round(d_last), "state": "playing" if playing else "idle", "src": last.get("src", "log")}
    if ev_last:
        sid = ev_last["id"]
        np["plays_today"] = sum(1 for e in events if e["id"] == sid and _day(e["t"]) == today and e["outcome"] in ("completed", "open"))
        sk = [e["t"] for e in events if e["id"] == sid and e["outcome"] == "skipped"]
        np["last_skip_days"] = int((now - max(sk)) // 86400) if sk else None

    # today
    td = [e for e in events if _day(e["t"]) == today]
    done = sum(1 for e in td if e["outcome"] == "completed")
    skipped = sum(1 for e in td if e["outcome"] == "skipped")
    judged = done + skipped
    listened = sum(info.get(e["id"], ("", "", 0.0))[2] for e in td if e["outcome"] == "completed") + \
        sum(e["listened"] or 0 for e in td if e["outcome"] == "skipped")
    firsts = sum(1 for sid, t in first_seen.items() if _day(t) == today)

    # last DAYS days
    per = defaultdict(Counter)
    for e in events:
        if e["t"] >= since:
            per[_day(e["t"]).isoformat()][e["outcome"]] += 1
    days = []
    for i in range(DAYS - 1, -1, -1):
        k = (today - timedelta(days=i)).isoformat()
        p = per.get(k, Counter())
        days.append({"day": k, "played": p["completed"], "skipped": p["skipped"], "starts": sum(p.values())})

    # skipped a lot: LOT+ skips in the window and never finished in it
    sk, fin = Counter(), Counter()
    for e in events:
        if e["t"] >= since:
            if e["outcome"] == "skipped": sk[e["id"]] += 1
            elif e["outcome"] == "completed": fin[e["id"]] += 1
    lot = [{"title": info.get(s, ("?",))[0], "artist": info.get(s, ("", ""))[1], "skips": n}
           for s, n in sk.most_common() if n >= LOT and not fin[s]][:6]

    recent = [row_of(e) for e in events[-8:]][::-1]
    api_rows = sum(1 for r in rows if r.get("src") == "api")
    return {"now": np,
            "today": {"plays": done, "skipped": skipped, "skip_rate": round(skipped / judged, 3) if judged else None,
                      "starts": len(td), "listened_s": round(listened), "first_listens": firsts},
            "days": days, "skipped_lot": lot, "recent": recent,
            "capture": {"starts": len(rows), "from_poll": api_rows, "first": rows[0]["t"], "judged_at": _cache["t"]}}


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
    blocks = [{"type": "stats", "items": [c.stat("Plays today", t["plays"]), c.stat("Skip rate today", rate, "%d of %d judged starts" % (t["skipped"], t["plays"] + t["skipped"])),
                                          c.stat("First listens", t["first_listens"])]},
              {"type": "table", "title": "Recent starts", "cols": ["When", "Artist", "Title", "Outcome"],
               "rows": [[datetime.fromtimestamp(r["t"]).strftime("%a %H:%M"), r["artist"][:30], r["title"][:50], r["outcome"]] for r in data["recent"]]}]
    return {"status": "warn" if alerts else "ok", "summary": summary, "alerts": alerts, "blocks": blocks, "data": data}
