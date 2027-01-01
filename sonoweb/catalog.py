r"""What the server holds, for onboarding and the Starter Mix (30 Nov 2026).

Reads a snapshot of navidrome.db (ndread, never the live file) plus Sonomill's own genre and artist results
(digest\genre-results.jsonl, artist-evidence.jsonl). Pool "own" = the listener's own Navidrome library; pool "shared" =
the owner's library plus the listener's own (see settings.ONB_DEFAULTS["pool"]). Only totals of plays are ever read
across users ("Popular on this server"), never who played what.

The pure helpers (genre_tiles, artists_for, spread_pick, starter_mix) take plain song dicts so tests need no database.
Song dict: {"nd_id", "sid", "rel", "file", "lib", "title", "artist", "genres", "duration", "plays"}.
"""
import random, re, threading, time
from collections import Counter, defaultdict
from pathlib import Path

_CACHE = {}
_LOCK = threading.Lock()
TTL = 600


def _fold(s):
    """A name to compare: lower case, without accents and punctuation. Letters of every script stay (1 Jan 2027): with only a to z
    kept, every Japanese or Cyrillic name was the same empty one."""
    from sonomill.ops import follow
    return follow.fold(s)


# ------------------------------------------------------------------------------------------------- loading
def host_root(lib_path):
    """Host folder of a Navidrome library path ("/music" -> library, "/listeners/u2" -> listeners\\u2)."""
    import sonopaths
    if lib_path == "/music":
        return sonopaths.LIB
    if lib_path.startswith("/listeners/"):
        return sonopaths.MUSIC / "listeners" / lib_path.split("/", 2)[2]
    from sonomill.core import ndread                                      # 21 Dec 2026: without Docker, Navidrome's paths are the host's
    if ndread.roots()[0] != ndread.OWNER_LIBRARY_PATH:
        if ndread.same(lib_path, ndread.owner_path()):
            return sonopaths.LIB
        if ndread.under(lib_path, ndread.roots()[1]):
            from pathlib import Path
            return Path(lib_path)
    return None


def library_paths(uid, pool):
    """Navidrome library paths whose songs onboarding may offer this user."""
    from sonomill.core import ndread
    own = ndread.library_path(uid) if uid else ndread.owner_path()
    if pool == "shared":                  # owner's call, 30 Nov 2026: the whole machine (every library, one copy per song)
        return [own, ndread.owner_path(), "*"]
    return [own]


def load(uid, pool):
    """[song dict] for the pool, cached for TTL seconds. Never raises: an unreadable snapshot gives []."""
    key = (uid, pool)
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and time.time() - hit[0] < TTL:
            return hit[1]
    try:
        songs = _load(library_paths(uid, pool))
    except Exception:
        songs = []
    with _LOCK:
        _CACHE[key] = (time.time(), songs)
    return songs


def clear():
    with _LOCK:
        _CACHE.clear()


def _load(paths):
    from sonomill.core import ndread
    from sonomill.listening import digest
    res, ev = digest.read_last(digest.RESULTS), digest.read_last(digest.EVIDENCE)
    con = ndread.connect(row_factory=None)
    try:
        libs = {p: i for i, p in con.execute("select id, path from library")}
        ids = [libs[p] for p in paths if p in libs]
        if "*" in paths:
            ids += [i for i in libs.values() if i not in ids]
        if not ids:
            return []
        rows = con.execute("select m.id, m.path, m.title, m.artist, m.duration, coalesce(m.genre,''), m.library_id, "
                           "coalesce((select sum(a.play_count) from annotation a where a.item_type = 'media_file' "
                           "and a.item_id = m.id), 0) from media_file m where m.missing = 0 and m.library_id in (%s)"
                           % ",".join("?" * len(ids)), ids).fetchall()
    finally:
        con.close()
    by_id = {i: p for p, i in libs.items()}
    out, seen = [], set()
    for nd_id, rel, title, artist, dur, genre, lib, plays in rows:
        sid = digest.vid_of(rel)
        if sid in seen:                      # a listener's hard link of an owner song: keep one
            continue
        seen.add(sid)
        r, e = res.get(sid, {}), ev.get(sid, {})
        resolved = e.get("tier") in ("verified", "likely2") and e.get("primary")
        genres = list(r.get("genres") or []) or [g.strip() for g in re.split(r"[;/,]", genre) if g.strip()]
        root = host_root(by_id.get(lib, ""))
        out.append({"nd_id": nd_id, "sid": sid, "rel": rel, "lib": by_id.get(lib, ""),
                    "file": str(root / rel) if root else "", "title": r.get("title") or title or sid,
                    "artist": e["primary"] if resolved else (artist or ""), "genres": genres,
                    "duration": float(dur or 0), "plays": int(plays or 0)})
    return out


# ------------------------------------------------------------------------------------------------- pure helpers
def genre_tiles(songs, min_songs=20, limit=24):
    """[{"genre", "count", "covers": [nd_id x4]}] for genres with at least min_songs songs, biggest first."""
    n = Counter(g for s in songs for g in s["genres"])
    covers = defaultdict(list)
    for s in sorted(songs, key=lambda s: -s["plays"]):
        for g in s["genres"]:
            if len(covers[g]) < 4:
                covers[g].append(s["nd_id"])
    return [{"genre": g, "count": c, "covers": covers[g]} for g, c in n.most_common() if c >= min_songs][:limit]


def artists_for(songs, genres, limit=36, min_songs=2):
    """[{"artist", "count", "cover"}]: artists with songs in the chosen genres, most songs (then most played) first."""
    want = set(genres or ())
    n, plays, cover = Counter(), Counter(), {}
    for s in songs:
        a = (s["artist"] or "").strip()
        if not a or (want and not want.intersection(s["genres"])):
            continue
        n[a] += 1
        plays[a] += s["plays"]
        cover.setdefault(a, s["nd_id"])
    ranked = sorted((a for a in n if n[a] >= min_songs), key=lambda a: (-n[a], -plays[a], a.lower()))
    return [{"artist": a, "count": n[a], "cover": cover[a]} for a in ranked[:limit]]


def _matches(s, genres, artists):
    return bool(set(genres).intersection(s["genres"])) or _fold(s["artist"]) in artists


def spread_pick(songs, genres, artists, n, per_artist=1, seed=None, exclude=()):
    """n songs spread across the chosen genres and artists (round robin over genres, one artist at most per_artist times,
    a mild preference for played songs). Deterministic for a seed."""
    rng = random.Random(seed)
    fa = {_fold(a) for a in artists or ()}
    genres = list(genres or [])
    pool = [s for s in songs if s["sid"] not in exclude and _matches(s, genres, fa)]
    rng.shuffle(pool)
    pool.sort(key=lambda s: -min(s["plays"], 20) * rng.random())
    buckets = defaultdict(list)
    keys = genres + ["__artist"]
    for s in pool:
        g = next((g for g in genres if g in s["genres"]), "__artist")
        buckets[g].append(s)
    out, per, used = [], Counter(), set()
    while len(out) < n and any(buckets.values()):
        for g in keys:
            b = buckets.get(g) or []
            while b:
                s = b.pop(0)
                a = _fold(s["artist"])
                if s["sid"] in used or (a and per[a] >= per_artist):
                    continue
                out.append(s); used.add(s["sid"]); per[a] += 1
                break
            if len(out) >= n:
                break
    return out


def starter_mix(songs, genres, artists, kept=(), skipped=(), size=50, per_artist=3, seed=None):
    """The Starter Mix: kept previews first, then artist picks' songs, then a genre spread; skipped previews left out."""
    by_sid = {s["sid"]: s for s in songs}
    out, per, used = [], Counter(), set(skipped)

    def add(s):
        a = _fold(s["artist"])
        if s["sid"] in used or (a and per[a] >= per_artist) or len(out) >= size:
            return
        out.append(s); used.add(s["sid"]); per[a] += 1

    for sid in kept:
        if sid in by_sid:
            add(by_sid[sid])
    fa = {_fold(a) for a in artists or ()}
    for s in sorted((s for s in songs if _fold(s["artist"]) in fa), key=lambda s: -s["plays"]):
        add(s)
    for s in spread_pick(songs, genres, [], size * 2, per_artist=per_artist, seed=seed, exclude=used):
        add(s)
    return out


def popular(songs, n=20):
    return [s for s in sorted(songs, key=lambda s: -s["plays"]) if s["plays"] > 0][:n]


def find_local(songs, artist, title, duration=None, tol=3.0):
    """The song in `songs` that an online result is, the same version of it (samesong.same) and a length within tol s, or None."""
    from sonomill.tags import samesong
    for s in songs:
        if duration and s["duration"] and abs(float(duration) - s["duration"]) > tol:
            continue
        if samesong.same(artist, title, s["artist"], s["title"]):
            return s
    return None
