r"""skipdata.py - what you skip, for the daily mixes, Radio and the digest.

A player reports a "Now Playing" ping when a track starts and a scrobble only when it passes the reporting
threshold. nowplaying-capture.py saves the pings that Navidrome logs (digest\nowplaying.jsonl); since 20 Nov 2026
nowplaying_poll.py also records starts from the getNowPlaying API (digest\nowplaying-api.jsonl), because AmpSonic's
pings stopped appearing in the log after 30 Oct. read_starts() merges the two. Here each start is judged against
the scrobbles:

  completed  a scrobble for that song falls between this start and the next start (same user and player)
  skipped    no scrobble, and the next start came before the song could have finished
  open       the latest start, no scrobble yet (may still be playing)
  unknown    no scrobble and a long gap (paused, walked away, app closed), or a play in Sonomill's own player that ended with an
             error or a closed page: not called a skip

Dislike weight of a song (what the mixes use):
  every skip counts 1.0 if you left within 10 s, 0.8 within 30 s, 0.5 up to half the song, 0.3 after that;
  every skip and every finished play fades with a 14-day half-life (60 days at most);
  finishing the song again cancels 0.7 of a skip.  net = skips - 0.7 * finished plays, never below 0.
  factor = 0.5 ** net (one fresh quick skip halves the song's chance, two quarter it), never below 0.10.

Used by C:\navidrome\freshness.py (the weighted draw of the daily mixes), C:\navidrome\radio.py (score factor and
"negative seeds": songs that sound like recent skips are pushed down too) and C:\navidrome\digest.py (the report).
Switch it all off with the environment variable MIX_SKIPS=0 or ENABLED = False. No capture file, no starts or
any error means factor 1.0 for every song, which is exactly how the mixes behaved before.

Look at the numbers:  python -m sonomill.listening.skipdata
"""
import sonomill.listening  # noqa: F401,E402  (puts the app folder on the import path)
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
from bisect import bisect_left
from collections import Counter, defaultdict
from pathlib import Path

ENABLED = os.environ.get("MIX_SKIPS", "1") != "0"
NOWPLAYING = Path(os.environ.get("SKIPDATA_STARTS", str(_sp.NAV / "digest/nowplaying.jsonl")))
# 20 Nov 2026: AmpSonic no longer produces Now Playing log lines (last one 30 Oct), so its starts come from
# nowplaying_poll.py, which polls getNowPlaying. Both files are merged; a start seen in both is kept once.
# The stream log (streams.jsonl) is NOT used as starts: AmpSonic prefetches and plays from its offline cache, so a
# stream line is neither a start nor a sign of one (19 Nov check: 98 of 250 streams came under 10 s apart).
API_STARTS = Path(os.environ.get("SKIPDATA_API_STARTS", str(_sp.NAV / "digest/nowplaying-api.jsonl")))
# 30 Nov 2026 (section C): the Navidrome plugin's exact starts (listen_receiver.py /plugin) come first; the poll then only fills
# in what the plugin missed (plugin off, Navidrome restarting). Stream log lines count as starts only for the Navidrome users
# named in the "stream_start_users" player switch (players that stream every play: browser, Feishin), never by default.
PLUGIN_STARTS = Path(os.environ.get("SKIPDATA_PLUGIN_STARTS", str(_sp.NAV / "digest/nowplaying-plugin.jsonl")))
STREAMS = Path(os.environ.get("SKIPDATA_STREAMS", str(_sp.NAV / "digest/streams.jsonl")))
SAME_START_SEC = 90               # a log row and an API row for the same song within this window are one start
NDB = Path(str(_sp.NDB))
TMP = Path(str(_sp.AI / r"tmp"))

WINDOW_DAYS = 60
HALF_LIFE = 14.0                  # days
DEPTH = (1.0, 0.8, 0.5, 0.3)      # weight of a skip by how long you listened (bins in classify)
COMPLETE_OFFSET = 0.7             # a finished play cancels this much of a skip
FACTOR_FLOOR = 0.10
NEG_MIN = 0.3                     # radio: a song needs this much net dislike to act as a negative seed
NEIGHBOUR_STRENGTH = 1.0          # radio: a negative seed counts like one average seed, pointing the other way

_cache = {"events": {}, "net": {}}   # per user (multi-user slice 2): {uid: value}; uid None = the owner


def _stem(song):
    from sonomill.core import songkey   # 17 Dec 2026 (48a): one key rule for every format
    return songkey.of(song)


# ------------------------------------------------------------------------------------------ judging
def _read_rows(path):
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(r, dict) and "t" in r and "title" in r:
                        r.setdefault("artist", "")
                        r.setdefault("user", "")
                        r.setdefault("player", "")
                        rows.append(r)
    except FileNotFoundError:
        return []
    return rows


def read_events(path):
    """The Sonomill Bridge plugin's events (listen_receiver.py, digest\\playback-events.jsonl), oldest first. They carry
    "received", not the "t" a start row has, so _read_rows() would drop every one."""
    rows = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict):
                    rows.append(r)
    except OSError:
        return []
    return rows


def _same_artist(a, b):
    """False when two sources plainly name two artists for one title ("Intro"). They may spell one artist differently or leave it out."""
    a, b = (set(re.findall(r"\w+", str(x or "").lower())) - {"the", "and", "feat", "ft", "x"} for x in (a, b))
    return not a or not b or bool(a & b)


def merge_tiers(tiers, window=SAME_START_SEC):
    """Rows from several start sources, best first: a row is kept unless a better source already has a start for the
    same user and song within `window` s (whatever the player is called). Oldest first."""
    by_key = defaultdict(list)
    out = []
    for rows in tiers:
        keep = []
        for r in rows:
            ts = by_key.get((r.get("user", ""), r["title"]), [])
            if any(abs(float(r["t"]) - t) <= window and _same_artist(r.get("artist"), a) for t, a in ts):
                continue
            keep.append(r)
        for r in keep:                   # rows of one source never hide each other (a quick replay is two starts)
            by_key[(r.get("user", ""), r["title"])].append((float(r["t"]), r.get("artist")))
        out += keep
    out.sort(key=lambda r: float(r["t"]))
    return out


def merge_starts(log_rows, api_rows, window=SAME_START_SEC):
    """Log rows plus the API rows that the log does not already have (same user and title within `window` s,
    whatever the player is called). Log rows win because their time is exact. Oldest first."""
    return merge_tiers([log_rows, api_rows], window)


def stream_starts(rows, users_on):
    """Stream log rows of the named Navidrome users as start rows (player "stream"); [] when nobody is named."""
    want = {str(u) for u in users_on or []}
    if not want:
        return []
    out = []
    for r in rows:
        if r.get("user") in want:
            out.append(dict(r, player=r.get("player") or "stream", src="stream"))
    return out


def _stream_users():
    try:
        return _sp.player_switch("stream_start_users")
    except Exception:
        return []


def read_starts(path=None, api_path=None, plugin_path=None, streams_path=None, stream_users=None):
    """Track starts, oldest first: the plugin's exact starts, the Now Playing log capture, the getNowPlaying poll and
    (for users in "stream_start_users") stream log lines, merged best first ([] when no file exists). Passing `path` alone reads only that file (old behaviour, for tests)."""
    log_rows = _read_rows(path or NOWPLAYING)
    if path is not None and api_path is None:
        log_rows.sort(key=lambda r: float(r["t"]))
        return log_rows
    explicit = path is not None or api_path is not None     # a caller (a test) naming files gets only the files it names
    plug = _read_rows(plugin_path) if plugin_path else ([] if explicit else _read_rows(PLUGIN_STARTS))
    users_on = stream_users if stream_users is not None else ([] if explicit else _stream_users())
    streams = stream_starts(_read_rows(streams_path or STREAMS), users_on) if users_on else []
    return merge_tiers([plug, log_rows, _read_rows(api_path or API_STARTS), streams])


def mark_faults(rows, faults, window=SAME_START_SEC):
    """30 Dec 2026 (roadmap 79d): the rows, with "fault" on each start that Sonomill's own player says ended with an error or a closed
    page (playweb.faults: [(time, title)]). Each fault marks one start at most, the nearest."""
    rows = list(rows)
    for t, title in faults:
        near = [i for i, r in enumerate(rows) if r["title"] == title and abs(float(r["t"]) - t) <= window and not r.get("fault")]
        if near:
            i = min(near, key=lambda i: abs(float(rows[i]["t"]) - t))
            rows[i] = dict(rows[i], fault=True)
    return rows


def player_faults(uid=None):
    """The faults Sonomill's own player noted for one listener (None = the one this run is for), for mark_faults()."""
    try:
        from sonomill.core import users
        from sonoweb import playweb
        return playweb.faults(uid or users.current(), time.time() - WINDOW_DAYS * 86400)
    except Exception:
        return []


def lookups(songs, scrobbles):
    """songs [(id, title, artist, duration)], scrobbles [(time, id)] -> (cand, dur, by_v) for classify."""
    cand, dur = defaultdict(set), {}
    for sid, title, artist, d in songs:
        cand[(title or "", artist or "")].add(sid)
        dur[sid] = float(d or 0)
    by_v = defaultdict(list)
    for t, sid in sorted(scrobbles):
        by_v[sid].append(t)
    return cand, dur, by_v


def classify(rows, cand, dur, by_v, now):
    """-> (events, counts). events: [{"t", "id", "outcome", "listened", "bin"}] for starts that match exactly one
    library song (bin 0-3 only for skips: under 10 s, 10-30 s, 30 s to half the song, more than half).
    counts: starts, unmatched, ambiguous, completed, skipped, open, unknown."""
    streams = defaultdict(list)          # (user, player) -> [(time, song id or None, title, ended by a fault, artist)]
    cnt = Counter()
    for r in rows:
        vs = cand.get((r["title"], r["artist"]), set())
        v = next(iter(vs)) if len(vs) == 1 else None
        s = streams[(r["user"], r["player"])]
        if s and s[-1][2] == r["title"] and r["t"] - s[-1][0] < 5 and _same_artist(r["artist"], s[-1][4]):
            continue                     # the same ping twice (a seek or reconnect), not a new start
        if v is None:
            cnt["unmatched" if not vs else "ambiguous"] += 1
        s.append((r["t"], v, r["title"], bool(r.get("fault")), r["artist"]))
    events = []
    for s in streams.values():
        for i, (t, v, _title, fault, _artist) in enumerate(s):
            cnt["starts"] += 1
            if v is None:
                continue
            d = dur.get(v, 0.0)
            nxt = s[i + 1][0] if i + 1 < len(s) else None
            lst = by_v.get(v, [])
            hi = nxt + 5 if nxt is not None else t + d + 600
            j = bisect_left(lst, t - 15)
            ev = {"t": t, "id": v, "outcome": "", "listened": None, "bin": None}
            if j < len(lst) and lst[j] <= hi:
                ev["outcome"] = "completed"
            elif nxt is None:
                ev["outcome"] = "open" if now - t < d + 180 else "unknown"
            else:
                gap = nxt - t
                if gap <= (d + 30 if d else 600) and not fault:
                    half = d / 2 if d else 120
                    ev.update(outcome="skipped", listened=gap, bin=0 if gap < 10 else 1 if gap < 30 else 2 if gap < half else 3)
                else:
                    ev["outcome"] = "unknown"
            cnt[ev["outcome"]] += 1
            events.append(ev)
    events.sort(key=lambda e: e["t"])
    return events, cnt


# ------------------------------------------------------------------------------------- the database
def _read_db(uid=None):
    """(songs [(id, title, artist, duration)], scrobbles [(time, id)]) from a COPY of Navidrome's database.
    Scrobbles are one user's (users.py uid; None = the owner)."""
    TMP.mkdir(parents=True, exist_ok=True)
    d = Path(tempfile.mkdtemp(prefix="skips-", dir=str(TMP)))
    try:
        from sonomill.core import ndread   # 21 Nov 2026: shared recent snapshot (review item 4); fails closed like dbsnap
        con = ndread.connect(src=NDB, row_factory=None)
        try:
            lib, lib_args = ndread.lib_sql("", uid, con)   # 21 Nov 2026: this user's own library only (listener isolation)
            songs = con.execute("select path, title, artist, duration from media_file where missing = 0 and" + lib, lib_args).fetchall()
            scr = con.execute("select s.submission_time, m.path from scrobbles s "
                              "join media_file m on m.id = s.media_file_id where s.user_id = ?",
                              (ndread.user_id(uid, con),)).fetchall()
        finally:
            con.close()
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return [(_stem(p), t, a, dd) for p, t, a, dd in songs], [(float(t), _stem(p)) for t, p in scr]


def events(uid=None, fresh=False):
    """One user's judged starts (users.py uid; None = the owner), cached for the life of the process; fresh reads them again, for
    the player's station in the listener page's server, which runs for weeks.
    [] when nothing was captured or on any problem."""
    for k in ("events", "net"):              # recommend_backtest.py resets both to None
        if _cache[k] is None:
            _cache[k] = {}
    if uid in _cache["events"] and not fresh:
        return _cache["events"][uid]
    ev = []
    try:
        from sonomill.core import users
        mine = users.feed_filter(uid)
        rows = [r for r in read_starts() if mine(r)]
        if rows:
            songs, scr = _read_db(uid)
            cand, dur, by_v = lookups(songs, scr)
            ev, _ = classify(mark_faults(rows, player_faults(uid)), cand, dur, by_v, time.time())
    except Exception:
        ev = []
    _cache["events"][uid] = ev
    _cache["net"].pop(uid, None)             # worked out from the events read before
    return ev


# ----------------------------------------------------------------------------------------- weights
def net_dislikes(judged, now):
    """{song id: net dislike} from judged starts (events()), as of `now`. Pure."""
    skip_w, like_w = defaultdict(float), defaultdict(float)
    for e in judged:
        age = max(0.0, (now - e["t"]) / 86400.0)
        if age > WINDOW_DAYS:
            continue
        fade = 0.5 ** (age / HALF_LIFE)
        if e["outcome"] == "skipped":
            skip_w[e["id"]] += DEPTH[e["bin"]] * fade
        elif e["outcome"] == "completed":
            like_w[e["id"]] += fade
    net = {}
    for sid, s in skip_w.items():
        n = s - COMPLETE_OFFSET * like_w.get(sid, 0.0)
        if n > 0.01:
            net[sid] = n
    return net


def dislikes(now=None, uid=None):
    """{song id: net dislike} for songs one user skipped lately and did not finish since (cached unless `now` is given)."""
    if _cache["net"] is None:
        _cache["net"] = {}
    if now is None and uid in _cache["net"]:
        return _cache["net"][uid]
    net = net_dislikes(events(uid), now or time.time())
    if now is None:
        _cache["net"][uid] = net
    return net


def factor(song, uid=None):
    """Multiplier in [FACTOR_FLOOR, 1.0] for a song id, file name or library path (1.0 when switched off)."""
    if not ENABLED:
        return 1.0
    try:
        n = dislikes(uid=uid).get(_stem(song), 0.0)
    except Exception:
        return 1.0
    return max(FACTOR_FLOOR, 0.5 ** n) if n else 1.0


def top(n=10, min_net=0.0, uid=None):
    """[(song id, net dislike)] strongest first."""
    if not ENABLED:
        return []
    try:
        return sorted(((s, w) for s, w in dislikes(uid=uid).items() if w >= min_net), key=lambda kv: -kv[1])[:n]
    except Exception:
        return []


def note(tracks, reference, uid=None):
    """' (skips: 12 of 600 pool songs down-weighted, 0 in this mix)' for the log line of a new mix; '' when none."""
    if not ENABLED:
        return ""
    try:
        net = dislikes(uid=uid)
        if not net:
            return ""
        ref = [_stem(s) for s in reference]
        down = sum(1 for s in ref if s in net)
        if not down:
            return ""
        picked = sum(1 for s in tracks if _stem(s) in net)
        return " (skips: %d of %d pool songs down-weighted, %d in this mix)" % (down, len(ref), picked)
    except Exception:
        return ""


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    rows = read_starts()
    n_api = sum(1 for r in rows if r.get("src") == "api")
    print("enabled=%s | starts: %d (%d from %s, %d from %s)" % (ENABLED, len(rows), len(rows) - n_api, NOWPLAYING.name,
                                                                 n_api, API_STARTS.name))
    if not rows:
        print("nothing captured yet: every song gets factor 1.0 (mixes behave as before)")
        return
    songs, scr = _read_db()
    title = {sid: (t or sid) for sid, t, _a, _d in songs}
    cand, dur, by_v = lookups(songs, scr)
    ev, cnt = classify(mark_faults(rows, player_faults()), cand, dur, by_v, time.time())
    print("completed %d, skipped %d, open %d, unknown %d, not matched to one song %d" % (
        cnt["completed"], cnt["skipped"], cnt["open"], cnt["unknown"], cnt["unmatched"] + cnt["ambiguous"]))
    net = dislikes()
    print("%d songs carry a skip penalty (half-life %.0f days, finished play cancels %.1f of a skip)" % (len(net), HALF_LIFE, COMPLETE_OFFSET))
    for sid, w in top(15):
        print("  net %.2f  factor %.2f  %s" % (w, factor(sid), title.get(sid, sid)[:70]))


if __name__ == "__main__":
    main()
