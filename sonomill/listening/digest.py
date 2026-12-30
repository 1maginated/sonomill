#!/usr/bin/env python3
"""sonomill/listening/digest.py, was digest.py - listening-profile digest (step 1 of the "library brain" plan, 19 Oct 2026).

READ-ONLY with respect to the library: it never writes to a music file, tag, playlist, Navidrome's
database or any scheduled task. It reads a COPY of navidrome.db (the WAL is copied too, as radio.py does),
the genre / artist / audio caches and the CLAP + MERT vectors, and writes only its own outputs in
C:\\navidrome\\digest\\ :

    digest-report.md   the readable listening profile (start here)
    digest.json        the same numbers, compact, for later model passes
    history\\digest-YYYYMMDD-HHMM.json   one snapshot per run (last 365 kept) so drift can be seen later

No model call, no web request. Run it from the app folder:
python -m sonomill.listening.digest   (add --k 8 to change the cluster count)

Everything is descriptive. Where the history is thin the report says so; a number is only called a signal
when it is large compared with what chance alone would give (|z| >= 3, a deliberately strict bar because
plays are not independent: repeats and sessions make the plain z-score look better than it is).
"""
import sonomill.listening  # noqa: F401,E402  (puts the app folder on the import path)
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import argparse
import json
import math
import os
import shutil
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

HERE = sonomill.listening.app_folder()

NDB = Path(str(_sp.NDB))
TMP = Path(str(_sp.AI / r"tmp"))
OUT = HERE / "digest"
HIST = OUT / "history"
NOWPLAYING = OUT / "nowplaying.jsonl"      # written by nowplaying-capture.py (one line per track start)
FULL_M3U = Path(str(_sp.MAIN_M3U))
RESULTS = HERE / "genre-results.jsonl"
AUDIO = HERE / "genre-audio.jsonl"
META = HERE / "genre-meta.jsonl"
EVIDENCE = HERE / "artist-evidence.jsonl"
MODELS = ("clap_general", "mert95m")

TZ = _sp.TZ                               # 10 Dec 2026: config "timezone" (was a fixed UTC-4, Trinidad)
SESSION_GAP = 30 * 60                     # seconds of silence that end a listening session
READY = {"plays": 500, "active_days": 21, "distinct_songs": 250}   # "enough for a first model pass"
SIGNAL_Z = 3.0
BROWSER_DUP_S = 10 * 60   # 30 Nov 2026: a browser play this close to a Navidrome scrobble of the same song is that same play
Z_CAP = 3          # a song counts at most this many times in a z-score
LIBDIR = Path(str(_sp.MAIN_DIR))
DAYPARTS = (("night 00-05", 0, 6), ("morning 06-11", 6, 12), ("afternoon 12-17", 12, 18), ("evening 18-23", 18, 24))
TEMPO_BINS = ((0, 90), (90, 110), (110, 130), (130, 150), (150, 170), (170, 999))
HISTORY_KEEP = 365                        # one snapshot per night, so about a year of drift history


def vid_of(path):
    from sonomill.core import songkey   # 17 Dec 2026 (48a): the file name without .mp3 for every MP3, as before; see songkey.py
    return songkey.of(path)


def read_last(path):
    """{id: last record} from a .jsonl file (later lines win)."""
    out = {}
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return out
    for line in text.splitlines():
        try:
            o = json.loads(line)
        except Exception:
            continue
        if isinstance(o, dict) and "id" in o:
            out[o["id"]] = o
    return out


def short(s, n=48):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "\u2026"


def pct(x, d=1):
    return "%.*f%%" % (d, 100.0 * x)


def table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for r in rows:
        out.append("| " + " | ".join(str(c).replace("|", "/") for c in r) + " |")
    return out


def zscore(obs, n, p):
    """Binomial z of `obs` plays out of `n` when a share `p` was expected."""
    if n <= 0 or p <= 0 or p >= 1:
        return 0.0
    return (obs - n * p) / math.sqrt(n * p * (1 - p))


def cap_plays(plays, cap):
    """Plays for significance tests only: each song counts at most `cap` times (repeats are not independent evidence)."""
    seen, out = Counter(), []
    for t, v in plays:
        seen[v] += 1
        if seen[v] <= cap:
            out.append((t, v))
    return out


def merge_browser_plays(server, browser, S, window=BROWSER_DUP_S):
    """30 Nov 2026 (known issue 9): Navidrome scrobbles plus the browser plays (ytlistens.plays(), Web Scrobbler) matched to a
    library song. A browser play of a song Navidrome also scrobbled within `window` seconds is taken to be the same listen
    (Web Scrobbler can also scrobble Navidrome's own web player) and is not counted again. -> (plays sorted by time, browser plays added)."""
    near = defaultdict(list)
    for t, v in server:
        near[v].append(t)
    extra = [(float(t), v) for t, v in browser if v in S and not any(abs(float(t) - x) <= window for x in near[v])]
    return sorted(list(server) + extra), len(extra)


def atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    for attempt in range(6):          # Windows refuses the swap while another program (viewer, indexer, antivirus) holds the file
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.5 * (attempt + 1))
    with open(path, "w", encoding="utf-8", newline="\n") as f:   # last resort: write in place
        f.write(text)
    try:
        tmp.unlink()
    except OSError:
        pass


# --------------------------------------------------------------------------------------------- loading
def load_db(uid=None):
    """Read what is needed from a COPY of navidrome.db; the copy is deleted again.
    uid (users.py; None = the owner): plays, stars and playlists are that user's only (multi-user slice 2)."""
    from sonomill.core import ndread   # 26 Nov 2026 (OPS-08): ndread's shared snapshot, not a fixed TMP\digest-nd.db that two runs could share
    con = ndread.connect(row_factory=None)
    try:
        me = ndread.user_id(uid, con)
        lib, lib_args = ndread.lib_sql("", uid, con)      # 21 Nov 2026: only this user's own library (listener isolation)
        db = {}
        db["songs"] = con.execute(
            "select id, path, title, artist, duration, coalesce(lyrics,'') from media_file where missing = 0 and" + lib,
            lib_args).fetchall()
        db["genres"] = _file_genres(con, lib, lib_args)
        db["plays"] = con.execute(
            "select s.submission_time, m.path from scrobbles s join media_file m on m.id = s.media_file_id "
            "where s.user_id = ? order by s.submission_time", (me,)).fetchall()
        db["ann"] = con.execute(
            "select item_id, play_count, starred, rating from annotation where item_type = 'media_file' and user_id = ?",
            (me,)).fetchall()
        db["playlists"] = con.execute("select id, name, path, coalesce(rules,''), song_count from playlist "
                                      "where owner_id = ?", (me,)).fetchall()
        db["tracks"] = con.execute("select playlist_id, media_file_id from playlist_tracks where playlist_id in "
                                   "(select id from playlist where owner_id = ?)", (me,)).fetchall()
    finally:
        con.close()
    return db


def _file_genres(con, lib, lib_args):
    """{Navidrome id: [genre]} as the files themselves say, for songs Sonomill hasn't named a genre for (25 Dec 2026, roadmap
    86f: somebody who brought their own music saw one bar, "(no genre)"). YouTube's categories ("Music") are no genre."""
    from sonomill.tags.genre_tagger import JUNK_GENRES
    out = {}
    try:
        for i, tags in con.execute("select id, tags from media_file where missing = 0 and" + lib, lib_args):
            try:
                found = [str(g.get("value") or "").strip() for g in (json.loads(tags or "{}").get("genre") or [])]
            except (ValueError, AttributeError, TypeError):
                continue
            found = [g for g in dict.fromkeys(found) if g.casefold() not in JUNK_GENRES]
            if found:
                out[i] = found
    except Exception as e:                 # a Navidrome without this column: the genres Sonomill gave still count
        print("digest: the files' own genres could not be read (%s: %s)" % (type(e).__name__, e))
    return out


def full_positions():
    """{video id: 0..1} place in the owner's playlists (0 = newest, each file is newest first)."""
    try:                                   # 22 Dec 2026 (roadmap 73): every playlist of the owner's counts, not only the first
        from sonomill.fetch import sources
        files = sources.owner_lists() or [FULL_M3U]
    except Exception:
        files = [FULL_M3U]
    out = {}
    for f in files:
        try:
            lines = [line.strip() for line in f.read_text(encoding="utf-8", errors="replace").splitlines()]
        except FileNotFoundError:
            continue
        ids = list(dict.fromkeys(vid_of(line) for line in lines if line and not line.startswith("#") and line.lower().endswith(".mp3")))
        n = max(1, len(ids) - 1)
        for p, i in enumerate(ids):
            out[i] = min(out.get(i, 1.0), p / n)
    return out


def build_songs(db):
    res, audio, meta, ev = read_last(RESULTS), read_last(AUDIO), read_last(META), read_last(EVIDENCE)
    pos = full_positions()
    S, nd2vid = {}, {}
    of_file = db.get("genres") or {}
    spelled = {g.casefold(): g for r in res.values() for g in (r.get("genres") or [])}     # "Phonk" in a file is Sonomill's "phonk"
    for nd_id, path, title, artist, dur, lyr in db["songs"]:
        v = vid_of(path)
        artist = "" if artist == "[Unknown Artist]" else artist           # Navidrome's name for a file with no artist tag
        nd2vid[nd_id] = v
        r, a, m, e = res.get(v, {}), audio.get(v, {}), meta.get(v, {}), ev.get(v, {})
        resolved = bool(e.get("tier") in ("verified", "likely2") and e.get("primary"))
        S[v] = {
            "title": m.get("title") or title or v,
            "artist": e["primary"] if resolved else (artist or ""),
            "resolved": resolved,
            "tag": (artist or "", title or ""),      # as Navidrome shows it: what other services call the song
            "genres": list(r.get("genres") or [spelled.get(g.casefold(), g) for g in of_file.get(nd_id, [])]),
            "gym": bool(r.get("gym")),
            "bpm": a.get("bpm") if a.get("ok", True) else None,
            "rms": a.get("rms_db") if a.get("ok", True) else None,
            "bass": a.get("bass") if a.get("ok", True) else None,
            "bright": a.get("centroid") if a.get("ok", True) else None,
            "onset": a.get("onset") if a.get("ok", True) else None,
            "duration": dur or 0,
            "lyrics": lyr not in ("", "[]", "null"),
            "pos": pos.get(v),
        }
    return S, nd2vid


# -------------------------------------------------------------------------------------------- analysis
def sec_history(plays, now):
    ts = [t for t, _ in plays]
    n = len(ts)
    out = {"plays": n}
    if not n:
        out.update(active_days=0, distinct_songs=0, ready=False, checks={})
        return out
    day_of = [datetime.fromtimestamp(t, TZ).date() for t in ts]
    days = Counter(day_of)
    first, last = min(day_of), max(day_of)
    span = (last - first).days + 1
    distinct = len({v for _, v in plays})
    r7 = sum(1 for t in ts if t >= now - 7 * 86400)
    sess, cur = [], [ts[0]]
    for a, b in zip(ts, ts[1:]):
        if b - a > SESSION_GAP:
            sess.append(cur)
            cur = [b]
        else:
            cur.append(b)
    sess.append(cur)
    sizes = sorted(len(s) for s in sess)
    active = sorted(days)
    longest_gap = max([(b - a).days - 1 for a, b in zip(active, active[1:])] or [0])
    rate = r7 / 7.0 if r7 else n / max(1, span)
    checks = {"plays": (n, READY["plays"]), "active_days": (len(days), READY["active_days"]),
              "distinct_songs": (distinct, READY["distinct_songs"])}
    ready = all(v >= need for v, need in checks.values())
    eta = None
    if not ready and rate > 0:
        eta = max(max(0, READY["plays"] - n) / rate,
                  max(0, READY["active_days"] - len(days)) * (span / max(1, len(days))),
                  max(0, READY["distinct_songs"] - distinct) / max(rate * (distinct / n), 1e-9))
    out.update(first=str(first), last=str(last), span_days=span, active_days=len(days), distinct_songs=distinct,
               plays_last_7d=r7, plays_per_active_day=round(n / len(days), 2), sessions=len(sess),
               session_median=sizes[len(sizes) // 2], session_max=sizes[-1], longest_gap_days=longest_gap,
               checks={k: list(v) for k, v in checks.items()}, ready=ready,
               eta_days=None if eta is None else round(eta),
               plays_by_day={str(d): c for d, c in sorted(days.items())})
    hours = Counter(datetime.fromtimestamp(t, TZ).hour for t in ts)
    out["by_hour"] = [hours.get(h, 0) for h in range(24)]
    out["by_weekday"] = [sum(1 for d in day_of if d.weekday() == w) for w in range(7)]
    # 10 Dec 2026 (ideas from navidrome-stat): weekday x hour grid (Monday first) and listening streaks
    grid = [[0] * 24 for _ in range(7)]
    for t in ts:
        dt = datetime.fromtimestamp(t, TZ)
        grid[dt.weekday()][dt.hour] += 1
    out["by_weekday_hour"] = grid
    out.update(streaks(days, datetime.fromtimestamp(now, TZ).date()))
    return out


def streaks(days, today):
    """Days in a row with at least one play. The current streak still counts when today has no play yet (it runs to
    yesterday), so it does not read 0 every morning. -> {streak_current, streak_longest, streak_longest_end}"""
    active = sorted(set(days))
    longest, end, run = 0, None, 0
    for i, d in enumerate(active):
        run = run + 1 if i and (d - active[i - 1]).days == 1 else 1
        if run > longest:
            longest, end = run, d
    current, d = 0, today if today in days else today - timedelta(days=1)
    have = set(active)
    while d in have:
        current += 1
        d -= timedelta(days=1)
    return {"streak_current": current, "streak_longest": longest, "streak_longest_end": str(end) if end else None}


COMEBACK_DAYS = 90       # navidrome-stat's "recorded again after a gap of at least 90 days"


def _month_start(d, back=0):
    y, m = d.year, d.month - back
    while m < 1:
        y, m = y - 1, m + 12
    return d.replace(year=y, month=m, day=1)


def sec_review(plays, S, now, keep=5):
    """10 Dec 2026 (idea from navidrome-stat's Listening Review): this month so far against last month. Plays and listening
    minutes for both; songs played for the first time this month; songs back after COMEBACK_DAYS or more; the artist among
    this month's top 10 whose plays grew most against the same days of last month. Minutes use each song's length (a skipped play counts in full)."""
    today = datetime.fromtimestamp(now, TZ).date()
    m0, m1 = _month_start(today), _month_start(today, 1)
    first, last_seen = {}, {}
    cur, prev, prev_same = [], [], []
    new, back = [], []
    for t, v in plays:
        d = datetime.fromtimestamp(t, TZ).date()
        if d >= m0:
            cur.append(v)
            if v not in first:
                new.append(v)
            elif v not in back and (d - last_seen[v]).days >= COMEBACK_DAYS:
                back.append(v)
        elif d >= m1:
            prev.append(v)
            if d.day <= today.day:
                prev_same.append(v)
        first.setdefault(v, d)
        last_seen[v] = d

    def mins(vs):
        return int(round(sum(S[v]["duration"] or 0 for v in vs) / 60.0))

    def song(v):
        return {"id": v, "title": short(S[v]["title"], 60), "artist": short(S[v]["artist"], 30)}
    a_cur = Counter(S[v]["artist"] or "" for v in cur)
    a_prev = Counter(S[v]["artist"] or "" for v in prev_same)   # the same days of last month, so it is fair mid-month
    climb = None
    for a, k in a_cur.most_common(10):
        gain = k - a_prev.get(a, 0)
        if a and gain > 0 and (climb is None or gain > climb["gain"]):
            climb = {"artist": a, "plays": k, "before": a_prev.get(a, 0), "gain": gain}
    new_set = set(new)
    plays_new = Counter(v for v in cur if v in new_set)
    return {"month": m0.strftime("%Y-%m"), "prev_month": m1.strftime("%Y-%m"), "day": today.day,
            "plays": len(cur), "prev_plays": len(prev), "minutes": mins(cur), "prev_minutes": mins(prev),
            "new_songs": len(new), "new_top": [dict(song(v), plays=plays_new[v]) for v in sorted(new, key=lambda v: -plays_new[v])[:keep]],
            "comebacks": len(back), "comeback_top": [song(v) for v in back[:keep]],
            "climber": climb}


def sec_repeats(plays, S, annot):
    counts = Counter(v for _, v in plays)
    n = len(plays)
    seen, new_flags = set(), []
    for _, v in plays:
        new_flags.append(v not in seen)
        seen.add(v)
    top = [{"id": v, "plays": c, "title": short(S[v]["title"], 60), "artist": short(S[v]["artist"], 30)}
           for v, c in counts.most_common(12) if c >= 2]
    pos_plays = [S[v]["pos"] for _, v in plays if S[v]["pos"] is not None]
    quarter = sum(1 for p in pos_plays if p < 0.25)
    nd_counts = {S_id: c for S_id, c in annot.items()}
    return {"distinct": len(counts), "replayed_songs": sum(1 for c in counts.values() if c >= 2),
            "first_time_play_share": round(sum(new_flags) / n, 3) if n else None,
            "top_replayed": top,
            "newest_quarter_play_share": round(quarter / len(pos_plays), 3) if pos_plays else None,
            "positioned_plays": len(pos_plays), "starred": sum(1 for a in nd_counts.values() if a.get("starred")),
            "rated": sum(1 for a in nd_counts.values() if a.get("rating"))}


def sec_genres(plays, S, cp):
    n = len(plays)
    lib = Counter()
    for v, s in S.items():
        for g in (s["genres"] or ["(no genre)"]):
            lib[g] += 1
    pl = Counter()
    for _, v in plays:
        for g in (S[v]["genres"] or ["(no genre)"]):
            pl[g] += 1
    plc = Counter()
    for _, v in cp:
        for g in (S[v]["genres"] or ["(no genre)"]):
            plc[g] += 1
    psongs = Counter()                      # different songs played per genre (a song on repeat counts once)
    for v in {v for _, v in plays}:
        for g in (S[v]["genres"] or ["(no genre)"]):
            psongs[g] += 1
    rows = []
    for g, c in lib.items():
        p = c / len(S)
        z = zscore(plc.get(g, 0), len(cp), p)
        rows.append({"genre": g, "library_songs": c, "library_share": round(p, 3), "songs_played": psongs.get(g, 0), "plays": pl.get(g, 0),
                     "play_share": round(pl.get(g, 0) / n, 3) if n else 0,
                     "lift": round((pl.get(g, 0) / n) / p, 2) if n and p else 0, "z": round(z, 1)})
    rows.sort(key=lambda r: -r["library_songs"])
    gym_lib = sum(1 for s in S.values() if s["gym"]) / len(S)
    gym_pl = sum(1 for _, v in plays if S[v]["gym"]) / n if n else 0
    return {"genres": rows, "gym": {"library_share": round(gym_lib, 3), "play_share": round(gym_pl, 3),
                                    "z": round(zscore(sum(1 for _, v in cp if S[v]["gym"]), len(cp), gym_lib), 1)}}


def sec_artists(plays, S):
    n = len(plays)
    c = Counter(S[v]["artist"] or "(unknown)" for _, v in plays)
    songs = defaultdict(set)
    for _, v in plays:
        songs[S[v]["artist"] or "(unknown)"].add(v)
    lib = Counter(s["artist"] or "(unknown)" for s in S.values())
    resolved_plays = sum(1 for _, v in plays if S[v]["resolved"])
    rows = [{"artist": a, "plays": k, "songs_played": len(songs[a]), "library_songs": lib.get(a, 0)}
            for a, k in c.most_common(15)]
    top3 = sum(k for _, k in c.most_common(3))
    return {"distinct_artists_played": len(c), "artists_with_2plus": sum(1 for k in c.values() if k >= 2),
            "top3_share": round(top3 / n, 3) if n else None,
            "resolved_play_share": round(resolved_plays / n, 3) if n else None,
            "library_resolved_share": round(sum(1 for s in S.values() if s["resolved"]) / len(S), 3),
            "top": rows}


def sec_audio(plays, S, cp):
    n = len(plays)
    out = {}
    # tempo
    tempo_rows, lib_b = [], [s["bpm"] for s in S.values() if s["bpm"]]
    pl_b = [S[v]["bpm"] for _, v in plays if S[v]["bpm"]]
    for lo, hi in TEMPO_BINS:
        ls = sum(1 for b in lib_b if lo <= b < hi) / max(1, len(lib_b))
        k = sum(1 for b in pl_b if lo <= b < hi)
        tempo_rows.append({"bin": "%d-%d" % (lo, hi) if hi < 999 else "%d+" % lo, "library_share": round(ls, 3),
                           "plays": k, "play_share": round(k / max(1, len(pl_b)), 3),
                           "z": round(zscore(sum(1 for _, v in cp if S[v]["bpm"] and lo <= S[v]["bpm"] < hi),
                                             sum(1 for _, v in cp if S[v]["bpm"]), ls), 1)})
    out["tempo"] = tempo_rows
    out["median_bpm"] = {"library": round(float(np.median(lib_b)), 1) if lib_b else None,
                         "played": round(float(np.median(pl_b)), 1) if pl_b else None}
    # quartiles of the other numbers (quartile edges come from the whole library)
    feats = {}
    for key, label in (("rms", "loudness (rms dB)"), ("bass", "bass share"), ("bright", "brightness"),
                       ("onset", "punchiness (onset)")):
        vals = np.array([s[key] for s in S.values() if s[key] is not None], dtype=float)
        pv = np.array([S[v][key] for _, v in plays if S[v][key] is not None], dtype=float)
        if len(vals) < 20 or not len(pv):
            continue
        edges = np.quantile(vals, [0.25, 0.5, 0.75])
        bins = np.searchsorted(edges, pv, side="right")
        shares = [float((bins == q).sum()) / len(pv) for q in range(4)]
        pvc = np.array([S[v][key] for _, v in cp if S[v][key] is not None], dtype=float)
        binsc = np.searchsorted(edges, pvc, side="right")
        feats[label] = {"play_share_by_quartile": [round(x, 3) for x in shares],
                        "z": [round(zscore(float((binsc == q).sum()), len(pvc), 0.25), 1) for q in range(4)],
                        "edges": [round(float(e), 3) for e in edges]}
    out["quartiles"] = feats
    return out


def sec_lyrics(plays, S, cp):
    lib = sum(1 for s in S.values() if s["lyrics"]) / len(S)
    pl = sum(1 for _, v in plays if S[v]["lyrics"]) / len(plays) if plays else 0
    return {"library_share": round(lib, 3), "play_share": round(pl, 3),
            "z": round(zscore(sum(1 for _, v in cp if S[v]["lyrics"]), len(cp), lib), 1)}


def sec_playlists(db, nd2vid, plays, S):
    played = Counter(v for _, v in plays)
    members = defaultdict(set)
    for pid, mid in db["tracks"]:
        v = nd2vid.get(mid)
        if v:
            members[pid].add(v)
    n = len(plays)
    rows = []
    for pid, name, path, rules, count in db["playlists"]:
        if name in (_sp.MAIN_NAME, "Gym Seed"):
            continue
        m = members.get(pid, set())
        if not m:
            continue
        hit = sum(1 for v in m if v in played)
        pp = sum(played[v] for v in m)
        rtxt = rules.decode("utf-8", "replace") if isinstance(rules, (bytes, bytearray)) else str(rules or "")
        if any(w in rtxt for w in ("lastPlayed", "playCount", "loved", "dateLoved")):
            kind = "from your plays"
        else:
            kind = "smart" if rtxt else ("daily" if name.startswith("Daily") else "list")
        rows.append({"playlist": name, "kind": kind, "songs": len(m), "songs_played": hit,
                     "hit_rate": round(hit / len(m), 3), "plays": pp,
                     "play_share": round(pp / n, 3) if n else 0,
                     "library_share": round(len(m) / len(S), 3)})
    rows.sort(key=lambda r: -r["play_share"])
    return rows


# ------------------------------------------------------------------------------------------ clusters
def spherical_kmeans(X, k, seed=0, iters=60, restarts=8):
    rng = np.random.default_rng(seed)
    best = None
    for _ in range(restarts):
        C = [X[rng.integers(len(X))]]
        for _ in range(k - 1):
            d = np.clip(1.0 - np.max(X @ np.array(C).T, axis=1), 1e-9, None) ** 2
            C.append(X[rng.choice(len(X), p=d / d.sum())])
        C = np.array(C)
        for _ in range(iters):
            lab = np.argmax(X @ C.T, axis=1)
            newC = np.array([X[lab == j].mean(0) if (lab == j).any() else C[j] for j in range(k)])
            newC /= np.linalg.norm(newC, axis=1, keepdims=True) + 1e-9
            done = np.allclose(newC, C, atol=1e-6)
            C = newC
            if done:
                break
        sim = X @ C.T
        inertia = float((1.0 - sim.max(1)).sum())
        if best is None or inertia < best[0]:
            best = (inertia, sim.argmax(1), C)
    return best[1], best[2]


def sec_clusters(plays, S, k, now, cp):
    from sonomill.discovery import similar  # vectors, centring (same blend as radio.py: 50/50 CLAP + MERT, or the one there is)
    try:
        weights = similar.pick_models("auto", 0.5)[0]
    except OSError:                          # the music folder can't be listed right now
        weights = {m: 0.5 for m in MODELS}
    ids, mats = similar.build(list(weights))
    if not ids:
        return {"error": "no song has sound data yet"}, None
    if len(ids) < 100:
        return {"error": "vectors cover only %d songs" % len(ids)}, None
    X = np.hstack([math.sqrt(w) * mats[m] for m, w in weights.items()]).astype(np.float32)
    X /= np.linalg.norm(X, axis=1, keepdims=True) + 1e-9
    idx = {v: i for i, v in enumerate(ids)}
    lab, C = spherical_kmeans(X, k)
    order = np.argsort(-np.bincount(lab, minlength=k))          # biggest cluster = C1
    remap = {int(old): new for new, old in enumerate(order)}
    lab = np.array([remap[int(x)] for x in lab])
    C = C[order]
    n = len(plays)
    in_idx = [(t, v) for t, v in plays if v in idx]
    cp_idx = [(t, v) for t, v in cp if v in idx]
    cl_of = lambda v: int(lab[idx[v]])
    played = Counter(v for _, v in in_idx)
    mid = np.median([t for t, _ in in_idx]) if in_idx else now
    rows = []
    for j in range(k):
        members = [ids[i] for i in np.where(lab == j)[0]]
        mset = set(members)
        gen = Counter(g for v in members for g in (S[v]["genres"] if v in S else []))
        art = Counter(S[v]["artist"] for v in members if v in S and S[v]["resolved"])
        bpms = [S[v]["bpm"] for v in members if v in S and S[v]["bpm"]]
        pl = [(t, v) for t, v in in_idx if v in mset]
        sims = X[[idx[v] for v in members]] @ C[j]
        # 20 Nov 2026: the vector cache keeps songs moved out of the library (duplicates, AMV edits); a representative
        # must still be a library song, or the S[v] lookup below fails and takes Brain Radio and the digest down with it.
        reps = [members[i] for i in np.argsort(-sims) if members[i] in S][:3]
        share = len(members) / len(ids)
        top_g = [g for g, _ in gen.most_common(3)]
        med = float(np.median(bpms)) if bpms else 0
        rows.append({
            "cluster": "C%d" % (j + 1), "songs": len(members), "song_share": round(share, 3),
            "plays": len(pl), "play_share": round(len(pl) / max(1, len(in_idx)), 3),
            "lift": round((len(pl) / max(1, len(in_idx))) / share, 2) if share else 0,
            "z": round(zscore(sum(1 for _, v in cp_idx if v in mset), len(cp_idx), share), 1),
            "songs_played": len({v for _, v in pl}), "plays_last_half": sum(1 for t, _ in pl if t >= mid),
            "plays_first_half": sum(1 for t, _ in pl if t < mid),
            "top_genres": [(g, round(gen[g] / len(members), 2)) for g in top_g],
            "median_bpm": round(med), "gym_share": round(sum(1 for v in members if S.get(v, {}).get("gym")) / len(members), 2),
            "top_artists": [a for a, _ in art.most_common(3)],
            "hint": "%s ~%d BPM" % (" / ".join(top_g[:2]) or "no genre", round(med)) if med else " / ".join(top_g[:2]),
            "representatives": [short(S[v]["title"], 42) + " \u2014 " + short(S[v]["artist"], 20) for v in reps],
            "by_daypart": [sum(1 for t, _ in pl if lo <= datetime.fromtimestamp(t, TZ).hour < hi) for _, lo, hi in DAYPARTS],
        })
    extra = {"k": k, "vector_songs": len(ids), "plays_in_vectors": len(in_idx)}
    # taste tightness and drift, against what random draws of the same size would give
    if len(in_idx) >= 30:
        rng = np.random.default_rng(1)
        pv = np.array([idx[v] for _, v in in_idx])
        cent = X[pv].mean(0)
        cent /= np.linalg.norm(cent) + 1e-9
        tight = float((X[pv] @ cent).mean())
        distinct = np.array(sorted(set(pv.tolist())))
        null = []
        for _ in range(300):
            s = rng.choice(len(X), size=len(distinct), replace=False)
            c = X[s].mean(0)
            c /= np.linalg.norm(c) + 1e-9
            null.append(float((X[s] @ c).mean()))
        # tightness over DISTINCT songs so repeat plays do not flatter it
        c2 = X[distinct].mean(0)
        c2 /= np.linalg.norm(c2) + 1e-9
        tight_d = float((X[distinct] @ c2).mean())
        extra["tightness"] = {"played_songs": len(distinct), "mean_cos_to_centroid": round(tight_d, 4),
                              "random_mean": round(float(np.mean(null)), 4),
                              "percentile_vs_random": round(100.0 * float(np.mean([tight_d > x for x in null])), 1)}
        half = len(pv) // 2
        a, b = X[pv[:half]].mean(0), X[pv[half:]].mean(0)
        cos = float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
        shuf = []
        for _ in range(300):
            p = rng.permutation(len(pv))
            a2, b2 = X[pv[p[:half]]].mean(0), X[pv[p[half:]]].mean(0)
            shuf.append(float(a2 @ b2 / (np.linalg.norm(a2) * np.linalg.norm(b2) + 1e-9)))
        extra["drift"] = {"first_half_vs_second_half_cos": round(cos, 4), "shuffled_mean_cos": round(float(np.mean(shuf)), 4),
                          "more_different_than_pct_of_shuffles": round(100.0 * float(np.mean([cos < x for x in shuf])), 1)}
    return {"clusters": rows, **extra}, (ids, lab)


# --------------------------------------------------------------------------------------------- report
def sec_skips(db, nd2vid, S, plays, np_path, now):
    """Skips, from the Now Playing starts that nowplaying-capture.py saved. The judging rules (completed, skipped,
    open, unknown) live in skipdata.py so the daily mixes, Radio and this report all mean the same thing by 'skip'."""
    from sonomill.listening import skipdata
    rows = skipdata.read_starts(np_path, skipdata.API_STARTS, plugin_path=skipdata.PLUGIN_STARTS, stream_users=skipdata._stream_users())   # 20 Nov 2026: plus the getNowPlaying poll
    from sonomill.core import users
    mine = users.feed_filter()          # this run's user only (multi-user slice 3)
    rows = [r for r in rows if mine(r)]
    if not rows:
        return {"starts": 0}
    lib = [(nd2vid[nd_id], title, artist, d) for nd_id, _path, title, artist, d, _lyr in db["songs"]]
    cand, dur, by_v = skipdata.lookups(lib, plays)
    events, cnt = skipdata.classify(skipdata.mark_faults(rows, skipdata.player_faults()), cand, dur, by_v, now)
    by_song = defaultdict(lambda: [0, 0])    # song id -> [completed, skipped]
    bins = Counter()
    for e in events:
        if e["outcome"] == "completed":
            by_song[e["id"]][0] += 1
        elif e["outcome"] == "skipped":
            by_song[e["id"]][1] += 1
            bins[e["bin"]] += 1
    done, skipped = cnt["completed"], cnt["skipped"]
    songs = [{"title": S[v]["title"], "artist": S[v]["artist"], "skipped": k, "completed": c}
             for v, (c, k) in by_song.items() if k]
    songs.sort(key=lambda r: (-r["skipped"], r["completed"]))
    art = defaultdict(lambda: [0, 0])
    for v, (c, k) in by_song.items():
        a = S[v]["artist"] or "(unknown)"
        art[a][0] += c
        art[a][1] += k
    artists = [{"artist": a, "completed": c, "skipped": k, "skip_rate": k / (c + k)}
               for a, (c, k) in art.items() if c + k >= 3 and k]
    artists.sort(key=lambda r: (-r["skip_rate"], -r["skipped"]))
    return {
        "starts": cnt["starts"], "completed": done, "skipped": skipped, "open": cnt["open"], "unknown": cnt["unknown"],
        "unmatched": cnt["unmatched"], "ambiguous": cnt["ambiguous"],
        "first": datetime.fromtimestamp(rows[0]["t"], TZ).strftime("%Y-%m-%d"),
        "last": datetime.fromtimestamp(rows[-1]["t"], TZ).strftime("%Y-%m-%d"),
        "skip_rate": skipped / (done + skipped) if done + skipped else None,
        "bins": [bins[i] for i in range(4)],
        "top_skipped": songs[:10], "artists_skipped": artists[:8],
        "by_song": {v: [c, k] for v, (c, k) in by_song.items() if k},
    }


def collect_signals(D):
    """Findings whose z-score clears SIGNAL_Z, strongest first (strings for the report)."""
    out = []

    def add(label, obs, exp, z, extra=""):
        if abs(z) >= SIGNAL_Z:
            out.append((abs(z), "%s: %s of plays against %s expected from the library (z %+.1f)%s" % (label, obs, exp, z, extra)))

    g = D["genres"]
    for r in g["genres"]:
        if r["plays"] >= 8:
            add("genre %s" % r["genre"], pct(r["play_share"], 0), pct(r["library_share"], 0), r["z"])
    add("Gym songs", pct(g["gym"]["play_share"], 0), pct(g["gym"]["library_share"], 0), g["gym"]["z"])
    for r in D["audio"]["tempo"]:
        add("tempo %s BPM" % r["bin"], pct(r["play_share"], 0), pct(r["library_share"], 0), r["z"])
    names = ("lowest quarter", "second quarter", "third quarter", "highest quarter")
    for label, f in D["audio"]["quartiles"].items():
        for q in range(4):
            add("%s, %s of the library" % (label, names[q]), pct(f["play_share_by_quartile"][q], 0), "25%", f["z"][q])
    add("songs with lyrics", pct(D["lyrics"]["play_share"], 0), pct(D["lyrics"]["library_share"], 0), D["lyrics"]["z"])
    for c in D.get("clusters", {}).get("clusters", []):
        add("cluster %s (%s)" % (c["cluster"], c["hint"]), pct(c["play_share"], 0), pct(c["song_share"], 0), c["z"])
    return [s for _, s in sorted(out, reverse=True)]


def render(D):
    h, L = D["history"], []
    gen = datetime.fromtimestamp(D["generated"], TZ).strftime("%a %d %b %Y, %H:%M")
    L += ["# Listening profile digest", "", "Generated %s (this server's time). Read-only: built from a copy of Navidrome's database "
          "and the existing caches; no model, no web request, no file changed." % gen, ""]
    # ---- how much to trust it
    L += ["## 1. How much history there is", ""]
    if not h["plays"]:
        L += ["No plays found in Navidrome's scrobbles yet; nothing to profile."]
        return "\n".join(L) + "\n"
    c = h["checks"]
    rows = [["plays (scrobbles)", c["plays"][0], c["plays"][1], "yes" if c["plays"][0] >= c["plays"][1] else "not yet"],
            ["days with at least one play", c["active_days"][0], c["active_days"][1], "yes" if c["active_days"][0] >= c["active_days"][1] else "not yet"],
            ["different songs played", c["distinct_songs"][0], c["distinct_songs"][1], "yes" if c["distinct_songs"][0] >= c["distinct_songs"][1] else "not yet"]]
    L += ["%d plays of %d different songs between %s and %s (%d days, %d with plays); %d plays in the last 7 days. "
          "%d listening sessions (a pause of 30 minutes ends one): typical %d plays, longest %d. Longest stretch without a play: %d days."
          % (h["plays"], h["distinct_songs"], h["first"], h["last"], h["span_days"], h["active_days"], h["plays_last_7d"],
             h["sessions"], h["session_median"], h["session_max"], h["longest_gap_days"]), ""]
    L += table(["measure", "now", "wanted for a first model pass", "reached"], rows) + [""]
    if h["ready"]:
        L += ["**Verdict: enough history for a first model pass.** The thresholds are a judgement, not a rule; they can be raised.", ""]
    else:
        eta = ("about %d days at the current rate (estimate)" % h["eta_days"]) if h["eta_days"] is not None else "unknown"
        L += ["**Verdict: still thin.** The descriptive numbers below are fine to read, but conclusions about taste rest on few "
              "independent plays (%d plays are only %d different songs). A model pass now would mostly describe the library, not the listener. "
              "All three thresholds are met in %s." % (h["plays"], h["distinct_songs"], eta), ""]
    if h.get("plays_browser"):
        L += ["Of the %d plays, %d are Navidrome scrobbles and %d are browser plays (Web Scrobbler) matched to a library song; "
              "a browser play within 10 minutes of a Navidrome scrobble of the same song is counted once." % (h["plays"], h.get("plays_navidrome", 0), h["plays_browser"]), ""]
    L += ["What this history cannot show: **skips from the scrobbles alone** (Navidrome records only plays that completed; skips are counted separately from the Now Playing starts, see section 11), "
          "**which playlist a play came from**, and **how many times the same song was left on repeat inside one play**. "
          "Loves and ratings are %s." % ("empty (starred %d, rated %d)" % (D["repeats"]["starred"], D["repeats"]["rated"])
                                          if not (D["repeats"]["starred"] or D["repeats"]["rated"]) else
                                          "starred %d, rated %d" % (D["repeats"]["starred"], D["repeats"]["rated"])), ""]
    # ---- signals
    L += ["## 2. What already stands out", ""]
    sig = D["signals"]
    if sig:
        L += ["Only differences that clear a strict bar are listed (|z| >= %g, with each song counted at most %d times so a song on repeat cannot fake a signal; the shares shown are still the real ones):" % (SIGNAL_Z, Z_CAP), ""]
        L += ["- " + s for s in sig[:15]]
    else:
        L += ["Nothing clears the bar yet: every genre, tempo, sound and cluster share is within what chance would give from this many plays."]
    L += [""]
    # ---- when
    L += ["## 3. When you listen", ""]
    hr = h["by_hour"]
    dp = [sum(hr[lo:hi]) for _, lo, hi in DAYPARTS]
    L += table(["daypart", "plays", "share"], [[nm, k, pct(k / h["plays"], 0)] for (nm, _, _), k in zip(DAYPARTS, dp)]) + [""]
    wd = h["by_weekday"]
    L += ["By weekday (Mon to Sun): " + ", ".join("%s %d" % (d, k) for d, k in zip("Mon Tue Wed Thu Fri Sat Sun".split(), wd)) + ".",
          "By hour, 00 to 23: " + " ".join(str(x) for x in hr) + ".", ""]
    # ---- repeats
    rp = D["repeats"]
    L += ["## 4. Repeats and newness", ""]
    L += ["%d of the %d songs played were played at least twice. %s of plays were the first time that song appears in this history "
          "(the history starts on %s, so early on nearly everything is 'first')." %
          (rp["replayed_songs"], rp["distinct"], pct(rp["first_time_play_share"] or 0, 0), h["first"])]
    if rp["newest_quarter_play_share"] is not None:
        L += ["%s of plays were of songs in the newest quarter of the Full playlist (a plain random pick would give 25%%; the daily mixes lean "
              "to newer songs by design, so some of this is built in)." % pct(rp["newest_quarter_play_share"], 0)]
    L += [""]
    if rp["top_replayed"]:
        L += table(["plays", "song", "artist"], [[r["plays"], r["title"], r["artist"]] for r in rp["top_replayed"]]) + [""]
    # ---- genres
    L += ["## 5. Genres", "", "Share of songs in the library carrying the genre against the share of plays on such songs "
          "(a song can carry up to three genres, so shares add to more than 100%). `thin` means under 8 plays.", ""]
    rows = []
    for r in D["genres"]["genres"][:16]:
        rows.append([r["genre"], r["library_songs"], pct(r["library_share"], 0), r["songs_played"], r["plays"], pct(r["play_share"], 0),
                     "%.2f" % r["lift"], "%+.1f" % r["z"], "thin" if r["plays"] < 8 else ""])
    L += table(["genre", "library songs", "library share", "different songs played", "plays", "play share", "lift", "z", ""], rows) + [""]
    gy = D["genres"]["gym"]
    L += ["Gym-tagged songs are %s of the library and %s of plays." % (pct(gy["library_share"], 0), pct(gy["play_share"], 0)), ""]
    # ---- artists
    ar = D["artists"]
    L += ["## 6. Artists", "",
          "%d different artists played; %d of them at least twice; the top three account for %s of plays. Real (verified or likely) artists are "
          "known for %s of the library and for %s of plays; the rest show the uploader."
          % (ar["distinct_artists_played"], ar["artists_with_2plus"], pct(ar["top3_share"] or 0, 0),
             pct(ar["library_resolved_share"], 0), pct(ar["resolved_play_share"] or 0, 0)), ""]
    L += table(["artist", "plays", "songs played", "songs in library"],
               [[r["artist"], r["plays"], r["songs_played"], r["library_songs"]] for r in ar["top"][:12]]) + [""]
    # ---- sound
    au = D["audio"]
    L += ["## 7. How the music sounds", "",
          "Median tempo: library %s BPM, played %s BPM. Tempo uses the saved librosa numbers, which can be off by a factor of two on some songs." %
          (au["median_bpm"]["library"], au["median_bpm"]["played"]), ""]
    L += table(["tempo (BPM)", "library share", "plays", "play share", "z"],
               [[r["bin"], pct(r["library_share"], 0), r["plays"], pct(r["play_share"], 0), "%+.1f" % r["z"]] for r in au["tempo"]]) + [""]
    L += ["Share of plays by quarter of the library (lowest to highest value; 25% each would mean no preference):", ""]
    L += table(["measure", "lowest", "second", "third", "highest"],
               [[k] + [pct(x, 0) for x in f["play_share_by_quartile"]] for k, f in au["quartiles"].items()]) + [""]
    ly = D["lyrics"]
    L += ["Songs with lyrics are %s of the library and %s of plays." % (pct(ly["library_share"], 0), pct(ly["play_share"], 0)), ""]
    # ---- clusters
    cl = D["clusters"]
    L += ["## 8. Sound clusters", ""]
    if "error" in cl:
        L += ["Skipped: " + cl["error"], ""]
    else:
        L += ["The library split into %d groups by how it sounds (50/50 CLAP and MERT, the same blend as Radio). The groups are descriptive "
              "labels, not moods, and a different seed or k would draw the borders differently. `unplayed` is the share of the group's songs "
              "never played." % cl["k"], ""]
        rows = []
        for c in cl["clusters"]:
            rows.append([c["cluster"], c["hint"], c["songs"], pct(c["song_share"], 0), c["plays"], pct(c["play_share"], 0), "%.2f" % c["lift"],
                         "%+.1f" % c["z"], pct(1 - c["songs_played"] / c["songs"], 0), pct(c["gym_share"], 0)])
        L += table(["cluster", "what it is", "songs", "of library", "plays", "of plays", "lift", "z", "unplayed", "Gym"], rows) + [""]
        for c in cl["clusters"]:
            L += ["- **%s** (%s): artists %s. Typical songs: %s." % (c["cluster"], c["hint"], ", ".join(c["top_artists"]) or "mostly unresolved",
                                                                       "; ".join(c["representatives"]))]
        L += [""]
        if "tightness" in cl:
            t, d = cl["tightness"], cl["drift"]
            L += ["**How focused is the taste?** The %d different songs played sit closer together (mean similarity to their centre %.3f) than "
                  "%.1f%% of random picks of the same size (%.3f on average)." % (t["played_songs"], t["mean_cos_to_centroid"], t["percentile_vs_random"], t["random_mean"]),
                  "**Has it moved?** The first and second half of the history have a similarity of %.3f; the same plays shuffled into two random halves "
                  "would give %.3f on average. The real halves are more different than %.1f%% of the shuffles (about 50%% means no change beyond chance; "
                  "near 100%% means the taste has moved). Early on this mostly reflects a short history." % (d["first_half_vs_second_half_cos"], d["shuffled_mean_cos"],
                                                                                         d["more_different_than_pct_of_shuffles"]), ""]
        L += ["Plays by daypart (night / morning / afternoon / evening):", ""]
        L += table(["cluster", "what it is"] + [n for n, _, _ in DAYPARTS],
                   [[c["cluster"], c["hint"]] + c["by_daypart"] for c in cl["clusters"] if c["plays"]]) + [""]
    # ---- playlists
    L += ["## 9. Playlists against what was played", "",
          "A play is counted for a playlist when the song is in that playlist **today**. Daily mixes change every day and Navidrome does not record "
          "which list a play came from, so this is a rough guide, not a hit rate. `library share` is what a random playlist of that size would give. "
          "Lists marked *from your plays* are built from the play history itself (Top 100, Recently Played, Heavy Rotation and the like), so a high hit rate there is circular and says nothing.", ""]
    L += table(["playlist", "kind", "songs", "played", "hit rate", "plays", "of plays", "library share"],
               [[r["playlist"], r["kind"], r["songs"], r["songs_played"], pct(r["hit_rate"], 0), r["plays"], pct(r["play_share"], 0),
                 pct(r["library_share"], 1)] for r in D["playlists"][:24]]) + [""]
    L += ["## 10. Library coverage", "",
          "%d songs in the library, %d never played (%s). That is the room a recommender has to surface things you already own."
          % (D["library"]["songs"], D["library"]["never_played"], pct(D["library"]["never_played"] / D["library"]["songs"], 0)), ""]
    # ---- skips
    sk = D.get("skips") or {}
    L += ["## 11. Skips", ""]
    if sk.get("error"):
        L += ["Skip counting failed this run (%s); the rest of the report is unaffected." % sk["error"], ""]
    elif not sk.get("starts"):
        L += ["No track starts captured yet, so skips cannot be counted. nowplaying-capture.py copies Navidrome's Now Playing log lines into "
              "digest\\nowplaying.jsonl each night before this report is built; skips appear after the first night with listening.", ""]
    else:
        n = sk["completed"] + sk["skipped"]
        L += ["From %s to %s, %d track starts were captured (Navidrome's Now Playing log, plus the getNowPlaying poll nowplaying_poll.py since 20 Nov 2026, because AmpSonic stopped logging Now Playing after 30 Oct). "
              "Played to the scrobble point: %d. Skipped (no scrobble, and the next track began before the song could have finished): %d. "
              "Could not be judged (paused or left for a long time, or still playing): %d. Not matched to a single library song: %d." %
              (sk["first"], sk["last"], sk["starts"], sk["completed"], sk["skipped"], sk["open"] + sk["unknown"], sk["unmatched"] + sk["ambiguous"]), ""]
        if sk["skip_rate"] is not None:
            L += ["Skip rate: %s of the %d judged starts.%s" % (pct(sk["skip_rate"], 0), n,
                  " That is too few to read as taste yet (a few hundred judged starts are needed), so treat the lists below as anecdotes." if n < 200 else ""), ""]
        b = sk["bins"]
        if sk["skipped"]:
            L += ["How long the skipped songs were listened to:", ""]
            L += table(["listened", "skips"], [["under 10 s", b[0]], ["10 to 30 s", b[1]], ["30 s to half the song", b[2]],
                                               ["more than half, no scrobble", b[3]]]) + [""]
        if sk["top_skipped"]:
            L += ["Most skipped songs:", ""]
            L += table(["song", "artist", "skips", "played through"],
                       [[r["title"], r["artist"], r["skipped"], r["completed"]] for r in sk["top_skipped"]]) + [""]
        if sk["artists_skipped"]:
            L += ["Artists with the highest skip rate (at least 3 judged starts):", ""]
            L += table(["artist", "skip rate", "skips", "played through"],
                       [[r["artist"], pct(r["skip_rate"], 0), r["skipped"], r["completed"]] for r in sk["artists_skipped"]]) + [""]
        L += ["A skip here also covers songs stopped on purpose, so on its own it is a weak 'dislike' signal. Quick skips under 10 s are the clearest, "
              "and a song skipped again and again without ever being finished is the strongest. Starts are only known from %s onward; log lines are "
              "lost if the Navidrome container is recreated before the nightly copy runs." % sk["first"], ""]
    L += ["---", "Data notes: plays outside the library (%d) were ignored; genres are the latest saved verdicts; artists are the evidence file's "
          "primary artist where verified or likely, else the tag in Navidrome; times are in this server's time zone (Settings > System > Time zone). Source files are read, never written." % D["library"]["plays_outside_library"]]
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description="Read-only listening-profile digest.")
    ap.add_argument("--k", type=int, default=12, help="number of sound clusters (default 12)")
    ap.add_argument("--no-clusters", action="store_true", help="skip the vector clustering")
    from sonomill.core import users   # multi-user slice 3: the owner's default stays digest; another user (SONO_UID) writes digest\users\<uid>
    ap.add_argument("--out", default=str(users.state_dir()), help="output folder (default C:\\navidrome\\digest)")
    ap.add_argument("--print", action="store_true", help="also print the report")
    ap.add_argument("--nowplaying", default=str(NOWPLAYING), help="Now Playing starts file (default digest\\nowplaying.jsonl)")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    now = time.time()
    db = load_db()
    S, nd2vid = build_songs(db)
    raw = [(float(t), vid_of(p)) for t, p in db["plays"]]
    server_plays = [(t, v) for t, v in raw if v in S]
    outside = len(raw) - len(server_plays)
    browser = []
    try:   # 30 Nov 2026 (known issue 9): matched browser plays count too (switch off with YT_PLAYS=0, as for the recommender)
        from sonomill.listening import ytlistens
        browser = ytlistens.plays(now=now)
    except Exception:
        browser = []
    plays, n_browser = merge_browser_plays(server_plays, browser, S)
    annot = {}
    for item, pc, starred, rating in db["ann"]:
        if item in nd2vid:
            annot[nd2vid[item]] = {"plays": pc, "starred": bool(starred), "rating": rating}
    lyric_ids = {f.stem for d in (LIBDIR, LIBDIR.parent / "_store") if d.exists()   # _store: other listeners' songs (multi-user)
                 for ext in ("*.lrc", "*.txt") for f in d.glob(ext)}
    if (LIBDIR.parent / "Sources").is_dir():   # 30 Nov 2026: the owner's SoundCloud / Bandcamp songs (library\Sources\<platform>)
        lyric_ids |= {f.stem for ext in ("*.lrc", "*.txt") for f in (LIBDIR.parent / "Sources").rglob(ext)}
    for v in S:
        S[v]["lyrics"] = v in lyric_ids
    cp = cap_plays(plays, Z_CAP)
    D = {"generated": now, "script": "digest.py v1", "z_cap": Z_CAP}
    D["history"] = sec_history(plays, now)
    D["history"]["plays_navidrome"], D["history"]["plays_browser"] = len(server_plays), n_browser
    D["library"] = {"songs": len(S), "never_played": len(set(S) - {v for _, v in plays}), "plays_outside_library": outside}
    try:
        D["skips"] = sec_skips(db, nd2vid, S, server_plays, a.nowplaying, now)   # skips stay Navidrome-only: the browser sends completed listens only
    except Exception as e:        # skip counting must never stop the rest of the digest
        D["skips"] = {"starts": 0, "error": str(e)}
    if plays:
        D["repeats"] = sec_repeats(plays, S, annot)
        D["review"] = sec_review(plays, S, now)
        D["genres"] = sec_genres(plays, S, cp)
        D["artists"] = sec_artists(plays, S)
        D["audio"] = sec_audio(plays, S, cp)
        D["lyrics"] = sec_lyrics(plays, S, cp)
        D["playlists"] = sec_playlists(db, nd2vid, plays, S)
        if a.no_clusters:
            D["clusters"] = {"error": "skipped (--no-clusters)"}
        else:
            D["clusters"], _ = sec_clusters(plays, S, a.k, now, cp)
        D["signals"] = collect_signals(D)
    try:   # 25 Dec 2026 (roadmap 83): keep the plays for the listener's look back at their month and year
        from sonomill.listening import lookback
        kept = lookback.nightly(a.out, plays, S, nd2vid, now)
    except Exception as e:        # it must never stop the digest
        kept = "failed: %s" % e
    report = render(D)
    out = Path(a.out)
    atomic_write(out / "digest-report.md", report)
    atomic_write(out / "digest.json", json.dumps(D, ensure_ascii=False, indent=1))
    snap = out / "history" / ("digest-%s.json" % datetime.fromtimestamp(now, TZ).strftime("%Y%m%d-%H%M"))
    atomic_write(snap, json.dumps({k: v for k, v in D.items() if k not in ("playlists",)}, ensure_ascii=False))
    snaps = sorted((out / "history").glob("digest-*.json"))
    for old in snaps[:-HISTORY_KEEP]:
        old.unlink()
    print("digest: %d plays, %d songs played, %d in library; look back: %s; report %s" % (len(plays), D["history"].get("distinct_songs", 0), len(S), kept, out / "digest-report.md"))
    if a.print:
        print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
