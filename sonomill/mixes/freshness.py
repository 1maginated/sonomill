r"""freshness.py - which songs the daily mixes and Radio lean towards: replayed songs, or newer songs.

Every song gets a weight, and the mixes draw songs in proportion to it (a weighted draw, so nothing is
excluded; a song is only more or less likely).

  newness weight   0.60 to 1.00 from the song's place in your Full playlist (FULL PLAYLIST V2.m3u8 is newest
                   first): 0.60 + 0.40 * 0.5 ** (position / 600). The newest song is 1.00, 600 places down 0.80,
                   the oldest about 0.64. Songs only in your Gym playlist (not in the Full list) borrow a place
                   from their neighbours in the Gym playlist; a song with no place gets 0.75.
  replay weight    1.00 for a song played once or never, then +0.75 for every extra play, capped at 4.00
                   (played twice 1.75, three times 2.50, five times or more 4.00). Plays combine Navidrome
                   scrobbles, offline recovery and matched laptop YouTube listens; the database is read from a
                   copy once per draw, never the live file.

Two modes, chosen per mix in MIX_MODE (anything not listed uses DEFAULT_MODE):
  "replay"  the mix is about what you like: weight = newness * replay. A song replayed once already beats a
            brand-new song you never replayed, newness is only the tie-breaker.
  "fresh"   the mix is meant to be a genuine mix of songs: weight = newness only, replays are ignored.
Mixes here: the genre mixes (Gym, Phonk, Hip Hop, Anime, Pop, Brazilian Funk, Rock, Lo-fi, Nightcore) lean to
replays; the cross-genre ones (Wild Card, Hype, Steady, Calm) and Radio lean to newness.

Used by D:\Music\daily-mixes.py (weighted draw instead of a plain shuffle) and C:\navidrome\radio.py (score times
weight). Switch it all off with the environment variable MIX_FRESHNESS=0 or ENABLED = False; a missing file or any
error means weight 1.0 for everyone (the old behaviour); an unreadable play history means replay weights of 1.0.

Skips (added 23 Oct): the draw in shuffle() also multiplies a song's weight by skipdata.factor(), 0.10 to 1.0, so a
song you skipped lately is less likely to be drawn (skipdata.py explains the numbers; MIX_SKIPS=0 switches it off).

Look at the numbers:  python -m sonomill.mixes.freshness
"""
import sonomill.mixes   # first: puts the app folder on the import path
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import os
import random
import shutil
import sqlite3
import tempfile
from pathlib import Path

from sonomill.tags.formats import EXTS

ENABLED = os.environ.get("MIX_FRESHNESS", "1") != "0"

# newness
FLOOR = 0.60          # weight of a very old song (1.0 = newest)
HALF_LIFE = 600.0     # places down the list for the extra weight above FLOOR to halve
NEUTRAL = 0.75        # songs whose age cannot be told

# replays
REPLAY_STEP = 0.75    # extra weight per play beyond the first
REPLAY_CAP = 4        # extra plays that count (so the replay weight tops out at 1 + 0.75 * 4 = 4.0)

DEFAULT_MODE = "replay"
MIX_MODE = {
    "Daily - Wild Card": "fresh",
    "Daily - Hype": "fresh",
    "Daily - Steady": "fresh",
    "Daily - Calm": "fresh",
    "Daily - Radio": "fresh",
}

FULL = Path(str(_sp.MAIN_M3U))
GYM = Path(str(_sp.MUSIC / r"gym-playlist-ids.txt"))
NDB = Path(str(_sp.NDB))
TMP = Path(str(_sp.AI / r"tmp"))

_cache = {"key": None, "pos": {}}
_plays = {"counts": {}}   # per user (multi-user slice 2): {uid: {song id: plays}}; uid None = the owner


def _stem(song):
    """'FULL PLAYLIST V2/abc.mp3' or 'abc.mp3' or 'abc' -> 'abc'."""
    from sonomill.core import songkey   # 17 Dec 2026 (48a): one key rule for every format
    return songkey.of(song)


def mode_of(mix):
    return MIX_MODE.get(mix, DEFAULT_MODE)


# --------------------------------------------------------------------------- newness
def _lists():
    """The owner's playlist files, newest song first in each: every playlist alike (22 Dec 2026, roadmap 73), or only the
    main list where sync.ps1 writes that one (sources.owner_lists)."""
    try:
        from sonomill.fetch import sources
        found = sources.owner_lists()
    except Exception:
        found = []
    return found or ([FULL] if FULL.exists() else [])


def positions():
    """{song id: position in the Full list, 0 = newest}; Gym-only songs get an interpolated position."""
    try:
        full = _lists()
        if not full:
            return {}
        key = (tuple((str(p), p.stat().st_mtime) for p in full), GYM.stat().st_mtime if GYM.exists() else 0)
    except OSError:
        return {}
    if _cache["key"] == key:
        return _cache["pos"]
    pos = {}
    for p in full:                          # a song in two playlists takes its newest place
        n = 0
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line.startswith("#") and os.path.splitext(line)[1].lower() in EXTS:
                stem = _stem(line)
                pos[stem] = min(pos.get(stem, float(n)), float(n))
                n += 1
    if GYM.exists():
        gym = []
        for line in GYM.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line and line not in gym:
                gym.append(line)
        anchors = [(i, pos[g]) for i, g in enumerate(gym) if g in pos]
        if anchors:
            for i, g in enumerate(gym):
                if g in pos:
                    continue
                before = [p for j, p in anchors if j < i]
                after = [p for j, p in anchors if j > i]
                near = ([before[-1]] if before else []) + ([after[0]] if after else [])
                pos[g] = sum(near) / len(near)
    _cache["key"], _cache["pos"] = key, pos
    return pos


def newness(song):
    """Newness weight in [FLOOR, 1.0]."""
    try:
        p = positions().get(_stem(song))
    except Exception:
        return 1.0
    if p is None:
        return NEUTRAL
    return FLOOR + (1.0 - FLOOR) * 0.5 ** (p / HALF_LIFE)


# --------------------------------------------------------------------------- replays
def play_counts(uid=None):
    """{song id: number of plays} of one user (users.py uid; None = the owner) from Navidrome's scrobbles
    (read from a copy of the database; {} on any problem)."""
    if _plays["counts"] is None:
        _plays["counts"] = {}
    if uid in _plays["counts"]:
        return _plays["counts"][uid]
    counts = {}
    try:
        TMP.mkdir(parents=True, exist_ok=True)
        d = Path(tempfile.mkdtemp(prefix="fresh-", dir=str(TMP)))
        try:
            if Path(NDB).exists():
                from sonomill.core import dbsnap
                dbsnap.snapshot(NDB, d / "n.db")  # audit: dbsnap
            con = sqlite3.connect(str(d / "n.db"))
            try:
                from sonomill.core import ndread
                rows = con.execute("select m.path, count(*) from scrobbles s "
                                   "join media_file m on m.id = s.media_file_id where s.user_id = ? group by m.id",
                                   (ndread.user_id(uid, con),)).fetchall()
            finally:
                con.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)
        for path, n in rows:
            sid = _stem(path)
            counts[sid] = counts.get(sid, 0) + int(n)
        try:  # plays from the days the server was off (gapplays.py)
            from sonomill.listening import gapplays
            for sid, n in gapplays.counts(uid=uid).items():
                counts[sid] = counts.get(sid, 0) + n
        except Exception:
            pass
        try:  # completed laptop YouTube listens matched to existing library files
            from sonomill.listening import ytlistens
            for _t, sid in ytlistens.plays(now=None, uid=uid):
                counts[sid] = counts.get(sid, 0) + 1
        except Exception:
            pass
        try:  # 22 Dec 2026 (roadmap 48i step 3): the songs heard inside video mixes
            from sonomill.listening import mixsongs
            for _t, sid in mixsongs.plays(now=None, uid=uid):
                counts[sid] = counts.get(sid, 0) + 1
        except Exception:
            pass
    except Exception:
        counts = {}
    _plays["counts"][uid] = counts
    return counts


def replay(song, uid=None):
    """Replay weight in [1.0, 1 + REPLAY_STEP * REPLAY_CAP]."""
    extra = max(0, play_counts(uid).get(_stem(song), 0) - 1)
    return 1.0 + REPLAY_STEP * min(extra, REPLAY_CAP)


def replayed(song, uid=None):
    return play_counts(uid).get(_stem(song), 0) >= 2


# --------------------------------------------------------------------------- combined
def weight(song, mix=None):
    """Weight for a song id, file name or library path in the given mix (1.0 when switched off)."""
    if not ENABLED:
        return 1.0
    w = newness(song)
    if mode_of(mix) == "replay":
        w *= replay(song)
    try:  # the library brain's say (brain.py, 31 Oct 2026); any problem or MIX_BRAIN=0 means 1.0
        from sonomill.mixes import brain
        w *= brain.weight(song, mix)
    except Exception:
        pass
    return w


def shuffle(items, rng, mix=None):
    """Random order of items where heavier songs tend to come first (a plain rng.shuffle when switched off).
    Weighted draw without replacement: each item gets the key u ** (1 / w) and they are sorted by it."""
    items = list(items)
    try:
        from sonomill.listening import skipdata  # songs you skipped lately sink in the draw (C:\navidrome\skipdata.py)
        skipping = skipdata.ENABLED and bool(skipdata.dislikes())
    except Exception:
        skipdata, skipping = None, False
    if not ENABLED and not skipping:
        rng.shuffle(items)
        return items
    keyed = []
    for it in items:
        w = weight(it, mix)
        if skipping:
            w *= skipdata.factor(it)
        w = max(w, 1e-6)
        keyed.append((rng.random() ** (1.0 / w), it))
    keyed.sort(key=lambda kv: -kv[0])
    return [it for _, it in keyed]


def average(songs, mix=None):
    """Mean weight of a list of songs."""
    songs = list(songs)
    return sum(weight(s, mix) for s in songs) / len(songs) if songs else 0.0


def summary(tracks, reference, mix=None):
    """' (replay-led: newness 0.80 vs 0.75, replayed 6 of 40 vs 5% of pool)' for the log line of a new mix."""
    tracks, reference = list(tracks), list(reference)
    if not ENABLED or not tracks or not reference:
        return ""
    nw = sum(newness(s) for s in tracks) / len(tracks)
    nw_ref = sum(newness(s) for s in reference) / len(reference)
    r = sum(1 for s in tracks if replayed(s))
    r_ref = sum(1 for s in reference if replayed(s)) / len(reference)
    lead = "replay-led" if mode_of(mix) == "replay" else "newness-led"
    out = " (%s: newness %.2f vs %.2f, replayed %d of %d vs %.0f%% of pool)" % (
        lead, nw, nw_ref, r, len(tracks), 100.0 * r_ref)
    try:
        from sonomill.listening import skipdata
        out += skipdata.note(tracks, reference)
    except Exception:
        pass
    return out


def main():
    pos = positions()
    counts = play_counts()
    n = len(pos)
    print("enabled=%s | newness floor=%.2f half_life=%.0f neutral=%.2f | replay step=%.2f cap=%d" % (
        ENABLED, FLOOR, HALF_LIFE, NEUTRAL, REPLAY_STEP, REPLAY_CAP))
    print("%d songs with a position, %d songs with plays, %d replayed (2 or more plays)" % (
        n, sum(1 for c in counts.values() if c >= 1), sum(1 for c in counts.values() if c >= 2)))
    if not n:
        return
    base = list(pos)
    n_rep = sum(1 for s in base if replayed(s))
    print("modes: " + ", ".join("%s=%s" % (k, v) for k, v in MIX_MODE.items()) + ", everything else=" + DEFAULT_MODE)
    for mix in ("Daily - Phonk", "Daily - Wild Card"):
        rng = random.Random(1)
        rep_n = new_n = 0
        for _ in range(300):
            for s in shuffle(base, rng, mix)[:40]:
                rep_n += 1 if replayed(s) else 0
                new_n += 1 if pos[s] < n / 4 else 0
        print("  %-18s (%s): of a 40-song draw %.1f%% replayed songs (they are %.1f%% of the library), "
              "%.1f%% from the newest quarter (25%% for a plain shuffle)" % (
                  mix, mode_of(mix), 100.0 * rep_n / 12000, 100.0 * n_rep / n, 100.0 * new_n / 12000))
    old_replayed = [s for s in base if replayed(s)]
    if old_replayed:
        w = sorted((weight(s, "Daily - Phonk"), s) for s in old_replayed)
        print("  replay-led weights of replayed songs: min %.2f, median %.2f, max %.2f (newest unplayed song: %.2f)" % (
            w[0][0], w[len(w) // 2][0], w[-1][0], max(newness(s) for s in base)))


if __name__ == "__main__":
    main()
