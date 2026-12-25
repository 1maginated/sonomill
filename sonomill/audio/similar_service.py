r"""Songs like this one, for Navidrome's Instant Mix (roadmap 51 step 1, 18 Dec 2026).

The Sonomill Bridge plugin (navidrome-plugin/) asks its "Sonomill similar-songs URL" whenever a player wants songs like
a song, an album or an artist: Instant Mix and AutoPlay (getSimilarSongs), "similar" and Song Path (getSonicSimilarTracks,
findSonicPath). listen_receiver.py answers that URL on POST /similar with this module.

The answer uses the same sound vectors as similar.py and radio.py (CLAP and MERT, blended when both cover the library,
tempo filter on), so Instant Mix in any player picks what Sonomill's own Radio would. Songs go back by Navidrome song ID,
which Navidrome matches exactly.

    answer(request, snap)   the reply for one request: {"songs": [{"id", "similarity"}, ...]}; an empty list means
                            "no opinion", so Navidrome asks its next agent (Last.fm, Deezer) instead
    Index                   keeps one snapshot (vectors + Navidrome song table) and reloads it in the background every
                            15 minutes, so a request never waits for the load: until the first load is done it answers
                            with an empty list

Who gets what. A request names no listener for sure (Navidrome gives agents no user; the plugin's user_hint is a guess),
so every answer stays inside the Navidrome library the seed song is in. Each listener has their own library, so a song
from one listener's library never reaches another's Instant Mix through Sonomill.

A full answer matters (25 Dec 2026): when fewer songs come back than the player asked for, Navidrome asks Deezer or Last.fm for
similar artists and the top songs of each, which takes seconds and can put the song into its own mix. So songs whose file is gone
are never offered, and a song without sound data gets the songs like its artist's others, another version of it, or its genres.

Reads only: the vector cache, genre-audio.jsonl (tempo) and a read-only snapshot of Navidrome's database.

    python -m sonomill.audio.similar_service <navidrome song id> [-n 10]     print what Instant Mix would get
"""
from __future__ import annotations

import sonomill.audio  # noqa: F401  (puts the app folder on the import path)
import argparse
import sqlite3
import sys
import threading
import time

import numpy as np

from sonomill.audio import similar_parts

KINDS = ("track", "album", "artist", "sonic_similar", "sonic_path")
DEFAULT_COUNT = 20
MAX_COUNT = 500             # as many as Navidrome ever asks for; a path has at most 100
MAX_PATH = 100
MAX_LIKE = 40               # songs that stand in for one without sound data
RELOAD_SEC = 900
ARTIST_SHARE = 0.5          # an artist mix: at most half the songs are by that artist, the rest sound like them


class Snapshot:
    """Everything one answer needs, built once per load.

    keys    [song key] in vector order; mat: the blended, normalised vectors (rows match keys)
    bpm     {song key: tempo}
    songs   {navidrome id: (song key, library id, album id, artist id, title lower, artist lower)}
    by_key  {(library id, song key): navidrome id}
    facts   what the extra parts of similar_parts.py know, by library; None when none is on, or when that can't be read
    genres  {song key: [genre]}, also of songs without a vector
    """

    def __init__(self, keys, mat, bpm=None, songs=None, note="", facts=None, genres=None):
        self.keys = list(keys)
        self.mat = np.asarray(mat, dtype=np.float32) if len(self.keys) else np.zeros((0, 1), dtype=np.float32)
        self.pos = {k: i for i, k in enumerate(self.keys)}
        self.bpm = dict(bpm or {})
        self.songs = dict(songs or {})
        self.by_key = {}
        for nid, row in self.songs.items():
            self.by_key.setdefault((row[1], row[0]), nid)
        self.note, self.facts, self.genres = note, facts, dict(genres or {})
        self.loaded = time.time()


def blend(ids, mats, weights):
    """One matrix from the per-model matrices: each model's share, normalised again so a dot product is a cosine."""
    if not ids:
        return np.zeros((0, 1), dtype=np.float32)
    X = np.concatenate([np.sqrt(max(w, 0.0)) * mats[m] for m, w in weights.items()], axis=1)
    return X / (np.linalg.norm(X, axis=1, keepdims=True) + 1e-9)


def _tempo_fits(a, b):
    """Which tempos in the array b go with the tempo a: the same, double or half, within 12%. 0 = not known, which goes with any."""
    r = b / a
    return (b == 0) | np.any([np.abs(r - t) / t <= 0.12 for t in (1.0, 2.0, 0.5)], axis=0)


def _count(req):
    try:
        n = int(req.get("count") or DEFAULT_COUNT)
    except (TypeError, ValueError):
        n = DEFAULT_COUNT
    return max(1, min(n, MAX_COUNT))


def _find(snap, ref):
    """Navidrome ids of a song reference: by id, else by name and artist (lower case, exact)."""
    if not isinstance(ref, dict):
        return []
    nid = str(ref.get("id") or "")
    if nid in snap.songs:
        return [nid]
    name, artist = str(ref.get("name") or "").strip().lower(), str(ref.get("artist") or "").strip().lower()
    if not name:
        return []
    return [i for i, r in snap.songs.items() if r[4] == name and (not artist or r[5] == artist)][:1]


def _seeds(snap, kind, seed):
    """(navidrome ids the mix starts from, library id) for one request; ([], None) when Sonomill doesn't know it."""
    if kind == "album":
        aid = str((seed or {}).get("id") or "")
        ids = [i for i, r in snap.songs.items() if aid and r[2] == aid]
    elif kind == "artist":
        aid = str((seed or {}).get("id") or "")
        ids = [i for i, r in snap.songs.items() if aid and r[3] == aid]
    else:
        ids = _find(snap, seed)
    if not ids:
        return [], None
    lib = snap.songs[ids[0]][1]
    return [i for i in ids if snap.songs[i][1] == lib], lib


def _vec(snap, nids):
    rows = [snap.pos[snap.songs[i][0]] for i in nids if snap.songs[i][0] in snap.pos]
    if not rows:
        return None
    v = snap.mat[rows].mean(0)
    return v / (np.linalg.norm(v) + 1e-9)


def _stand_in(snap, nids, rows):
    """For songs without sound data: songs of the same library that have it and are closest to them by what is known. The artist's
    other songs, else other versions of the song, else the songs that share most of its genres. [navidrome ids], [] = nothing."""
    there, mine = sorted(rows.values()), [snap.songs[i] for i in nids]
    artists = {r[3] for r in mine if r[3]}
    found = [i for i in there if snap.songs[i][3] in artists]
    if found:
        return found[:MAX_LIKE]
    from sonomill.mixes import calibrate
    from sonomill.tags import songid
    core = lambda r: tuple(songid.core(songid.fold(r[4])))  # noqa: E731
    names = {c for c in map(core, mine) if len(c) > 1}
    found = [i for i in there if core(snap.songs[i]) in names] if names else []
    if found:
        return found[:MAX_LIKE]
    want = set().union(*(calibrate.labels(snap.genres.get(r[0])) for r in mine))
    best, found = 0.0, []
    for i in there if want else ():
        has = set(calibrate.labels(snap.genres.get(snap.songs[i][0])))
        both = len(has & want) / len(has | want)
        if both > best:
            best, found = both, []
        if both and both == best:
            found.append(i)
    return found[:MAX_LIKE]


def _in_library(snap, lib):
    """{vector row: navidrome id} for the songs of one library that have a vector."""
    out = {}
    for k, i in snap.pos.items():
        nid = snap.by_key.get((lib, k))
        if nid is not None:
            out[i] = nid
    return out


def _score(s):
    return round(float(min(1.0, max(0.01, s))), 4)


def _order(snap, v, rows, skip, n, tempo=None, use=None):
    """(sound score of every vector row, [rows nearest to v first]) among rows, leaving out skip. The songs with another tempo
    are dropped when at least n have a matching one. use: the extra parts (similar_parts.Use), None = sound and tempo alone."""
    s = snap.mat @ v
    keep = np.zeros(len(snap.keys), dtype=bool)
    keep[list(rows)] = True
    for nid in skip:
        r = snap.pos.get(snap.songs[nid][0]) if nid in snap.songs else None
        if r is not None and rows.get(r) == nid:
            keep[r] = False
    order = np.argsort(-(use.lift(s) if use else s))
    order = order[keep[order]]
    if tempo:
        ok = order[_tempo_fits(tempo, np.array([snap.bpm.get(k) or 0.0 for k in snap.keys]))[order]]
        if len(ok) >= n:
            order = ok
    return s, use.arrange(order, n) if use else order.tolist()


def ranking(snap, nid, rows, n=DEFAULT_COUNT, use=None):
    """Every song of the library in the order Instant Mix would pick them for one song: [vector row]. Songs the tempo filter
    drops come last. [] when the song has no vector. For similar_score.py, which measures the order."""
    v = _vec(snap, [nid])
    if v is None:
        return []
    _s, order = _order(snap, v, rows, {nid}, n, snap.bpm.get(snap.songs[nid][0]), use)
    if len(order) < len(rows) - 1:
        have = set(order)
        order += [r for r in _order(snap, v, rows, {nid}, n, use=use)[1] if r not in have]
    return order


def _nearest(snap, v, rows, skip, n, tempo=None, cap=None, use=None):
    """[(navidrome id, score)] nearest to v among rows, leaving out skip; tempo filter when enough songs pass it;
    cap = (set of ids, most of them) limits how many come from one set."""
    s, order = _order(snap, v, rows, skip, n, tempo, use)
    out, capped, top = [], 0, 1.0
    for r in order:
        nid = rows[r]
        if cap and nid in cap[0]:
            if capped >= cap[1]:
                continue
            capped += 1
        top = min(top, _score(s[r])) if use else _score(s[r])       # a player may sort by it: never higher than the song before
        out.append((nid, top))
        if len(out) >= n:
            break
    return out


def _path(snap, a, b, rows, skip, n):
    """n songs that walk from vector a to vector b, each the nearest unused song to its point on the way."""
    out, used = [], set(skip)
    for step in range(1, n + 1):
        t = step / (n + 1)
        v = (1 - t) * a + t * b
        v = v / (np.linalg.norm(v) + 1e-9)
        best = _nearest(snap, v, rows, used, 1)
        if not best:
            break
        out.append(best[0])
        used.add(best[0][0])
    return out


def answer(req, snap):
    """The reply for one plugin request. Never raises for a bad request: it answers "no opinion" instead."""
    if snap is None or not isinstance(req, dict) or not snap.keys:
        return {"songs": []}
    kind = req.get("kind")
    if kind not in KINDS:
        return {"songs": []}
    n = _count(req)
    seeds, lib = _seeds(snap, kind, req.get("seed"))
    if not seeds:
        return {"songs": []}
    v, rows, like = _vec(snap, seeds), _in_library(snap, lib), seeds
    if v is None:
        like = _stand_in(snap, seeds, rows)
        v = _vec(snap, like)
    if v is None:
        return {"songs": []}
    use = None
    if snap.facts and similar_parts.ON:
        starts = [snap.pos[snap.songs[i][0]] for i in like if snap.songs[i][0] in snap.pos]
        use = similar_parts.Use(snap.facts(lib, rows), similar_parts.ON, starts, own=kind == "artist")
    tempo = snap.bpm.get(snap.songs[seeds[0]][0]) if kind in ("track", "sonic_similar") else None
    if kind == "sonic_path":
        ends, end_lib = _seeds(snap, "track", req.get("end"))
        if not ends or end_lib != lib:
            return {"songs": []}
        w = _vec(snap, ends)
        if w is None:
            return {"songs": []}
        found = _path(snap, v, w, rows, set(seeds) | set(ends), min(n, MAX_PATH))
    elif kind == "artist":
        found = _nearest(snap, v, rows, set(), n, cap=(set(seeds), max(1, int(n * ARTIST_SHARE))), use=use)
    else:
        found = _nearest(snap, v, rows, set(seeds), n, tempo=tempo, use=use)
    return {"songs": [{"id": nid, "similarity": s} for nid, s in found]}


# ------------------------------------------------------------------------------------------------ loading
def load_snapshot():
    """Read the vectors and Navidrome's song table. Slow (seconds on a big library); runs in a background thread."""
    from sonomill.core import ndread
    from sonomill.discovery import similar
    from sonomill.core import songkey
    weights, note = similar.pick_models("auto", 0.5)
    ids, mats = similar.build(list(weights))
    mat = blend(ids, mats, weights)
    bpm = {}
    for i, o in similar.read_jsonl(similar.AUDIO).items():
        try:
            if o.get("bpm"):
                bpm[i] = float(o["bpm"])
        except (TypeError, ValueError):
            continue
    con = ndread.connect(row_factory=None)
    try:
        # all-libraries: song identity only; answer() keeps every reply inside the seed song's own library_id
        # A song whose file is gone keeps its row, marked missing. Navidrome drops it from an answer, which is then too short.
        try:
            con.execute("select missing from media_file limit 1")
            there = " where coalesce(missing, 0) = 0"
        except sqlite3.OperationalError:                        # a Navidrome from before 0.55
            there = ""
        rows = con.execute("select id, path, library_id, album_id, artist_id, title, artist from media_file" + there).fetchall()
    finally:
        con.close()
    songs = {}
    for nid, path, lib, alb, art, title, artist in rows:
        songs[str(nid)] = (songkey.of(path or ""), lib, str(alb or ""), str(art or ""), (title or "").strip().lower(),
                           (artist or "").strip().lower())
    snap = Snapshot(ids, mat, bpm, songs, note)
    try:
        snap.genres = similar_parts.known_genres({r[0] for r in songs.values()})
    except Exception:                                           # only for songs without sound data
        pass
    if similar_parts.ON:
        try:
            facts = similar_parts.load(snap, similar_parts.ON)
            for lib in {lib for lib, _key in snap.by_key}:
                facts(lib, _in_library(snap, lib))              # made here, in the background, so that no request waits for it
            snap.facts = facts
        except Exception as e:                                  # sound and tempo alone is still a good answer
            snap.note += "; without genres (%s)" % type(e).__name__
    return snap


class Index:
    """One snapshot, reloaded in the background. get() never waits for a load."""

    def __init__(self, load=load_snapshot, reload_sec=RELOAD_SEC):
        self._load, self._every = load, reload_sec
        self._snap, self._busy, self._error = None, False, ""
        self._lock = threading.Lock()

    def _run(self):
        try:
            snap = self._load()
            with self._lock:
                self._snap, self._error = snap, ""
        except Exception as e:                    # a missing cache or a locked database: try again next time
            with self._lock:
                self._error = "%s: %s" % (type(e).__name__, e)
                if self._snap is not None:
                    self._snap.loaded = time.time()   # keep the old one and wait a full period before retrying
        finally:
            with self._lock:
                self._busy = False

    def refresh(self, wait=False):
        with self._lock:
            if self._busy:
                return False
            self._busy = True
        if wait:
            self._run()
        else:
            threading.Thread(target=self._run, name="similar-index", daemon=True).start()
        return True

    def get(self):
        with self._lock:
            snap = self._snap
            due = snap is None or time.time() - snap.loaded > self._every
        if due:
            self.refresh()
        return snap

    def status(self):
        with self._lock:
            s = self._snap
            return {"ready": s is not None, "songs": len(s.keys) if s else 0, "loading": self._busy,
                    "error": self._error, "vectors": s.note if s else ""}


def main(argv=None):
    ap = argparse.ArgumentParser(description="What Instant Mix would get from Sonomill for one Navidrome song")
    ap.add_argument("song_id")
    ap.add_argument("-n", type=int, default=10)
    ap.add_argument("--kind", default="track", choices=KINDS[:4])
    a = ap.parse_args(argv)
    snap = load_snapshot()
    print(snap.note)
    out = answer({"kind": a.kind, "count": a.n, "seed": {"id": a.song_id}}, snap)
    for s in out["songs"]:
        r = snap.songs.get(s["id"])
        print("%.3f  %s  %s" % (s["similarity"], s["id"], r[4] if r else ""))
    if not out["songs"]:
        print("no answer: the song has no vector yet, or Sonomill doesn't know this id")
    return 0


if __name__ == "__main__":
    sys.exit(main())
