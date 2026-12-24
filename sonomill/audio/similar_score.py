r"""How good are the songs Instant Mix picks? A score from your own listening (roadmap 76 step 1, 24 Dec 2026). Reads only.

Instant Mix puts the whole library in an order for the song you start from (similar_service.py). This looks at what you really
played after a song you finished, and where those songs stand in that order:

    next songs    the songs you finished right after it, in the same sitting. 100 = always at the very top of the order,
                  50 = no better than chance.
    in the first  how many of those next songs are among the first 20 picks, beside what chance would give.
    over skips    when you finished one song and skipped another after the same song: how often the finished one stands higher.
                  50 = no better than chance.

Each score has a range: 9 times out of 10 it would land in there if the days had been drawn again. The same scores for "most
played first" show what an order without any sound would get. A change to the picks is only kept when its score is higher and
the comparison is sure of it (compare()).

Left out: pairs that stood together in one of Sonomill's own mixes that day or the day before. Sonomill put those side by side,
by sound, so they would praise the picks for the picks.

    python -m sonomill.audio.similar_score [--days 30] [--uid u2] [--json]
"""
import sonomill.audio  # noqa: F401  (puts the app folder on the import path)
import argparse
import bisect
import json
import sys
import time
from collections import Counter, defaultdict
from datetime import date, timedelta

import numpy as np

from sonomill.audio import similar_service as service

DAY = 86400
SITTING = 30 * 60           # a longer pause than this ends a sitting
AFTER = 5                   # the next songs that count for a song
TOP = 20                    # what a player asks for
DRAWS = 2000
ENOUGH = 200                # fewer pairs than this and the score is only a hint


def pairs(events, start, made=()):
    """[(day number, song, next song, finished it)] from judged starts (skipdata.events), oldest first. made: [(date, {songs})],
    Sonomill's own mixes. -> (pairs, how many were left out because of a mix)"""
    lists = defaultdict(list)
    for d, songs in made:
        for later in (0, 1):
            lists[d + timedelta(days=later)].append(songs)
    ev = [e for e in sorted(events, key=lambda e: e["t"]) if e["outcome"] in ("completed", "skipped")]
    out, left, seen = [], 0, set()
    for i, e in enumerate(ev):
        if e["outcome"] != "completed" or e["t"] < start:
            continue
        day, last = date.fromtimestamp(e["t"]), e["t"]
        for x in ev[i + 1:i + 1 + AFTER]:
            if x["t"] - last > SITTING:
                break
            last = x["t"]
            key = (day, e["id"], x["id"])
            if x["id"] == e["id"] or key in seen:
                continue
            seen.add(key)
            if any(e["id"] in s and x["id"] in s for s in lists[day]):
                left += 1
                continue
            out.append((day.toordinal(), e["id"], x["id"], x["outcome"] == "completed"))
    return out, left


def places(found, order_of, size):
    """[(day, song, place of the next song, finished it)]: place 0 = top of the order, 1 = the end. order_of(song, day) -> {song:
    position} (or None), over `size` songs."""
    out, orders = [], {}
    for day, a, b, done in found:
        if (a, day) not in orders:
            orders[(a, day)] = order_of(a, day)
        pos = orders[(a, day)]
        if pos and b in pos:
            out.append((day, a, pos[b] / max(1, size - 2), done))
    return out


def _by_day(rows, size):
    """{day: [sum of (1 - place), next songs, in the first TOP, finished over skipped, comparisons]}"""
    acc, groups = defaultdict(lambda: np.zeros(5)), defaultdict(lambda: ([], []))
    top = (TOP - 0.5) / max(1, size - 2)
    for day, a, p, done in rows:
        groups[(day, a)][0 if done else 1].append(p)
        if done:
            acc[day] += (1 - p, 1, p < top, 0, 0)
    for (day, _a), (fin, skip) in groups.items():
        for p in fin:
            for q in skip:
                acc[day] += (0, 0, 0, 1.0 if p < q else 0.5 if p == q else 0.0, 1)
    return acc


def _rates(t):
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.stack([t[..., 0] / t[..., 1], t[..., 2] / t[..., 1], t[..., 3] / t[..., 4]], axis=-1) * 100


def score(rows, size, seed=76):
    """{"next", "top", "skips"}: each (score, low, high), or None without data; "pairs", "comparisons", "days", "chance_top"."""
    acc = _by_day(rows, size)
    out = {"next": None, "top": None, "skips": None, "pairs": 0, "comparisons": 0, "days": len(acc), "chance_top": 100.0 * min(1, TOP / max(1, size - 1))}
    if not acc:
        return out
    m = np.stack([acc[d] for d in sorted(acc)])
    total = m.sum(0)
    out.update(pairs=int(total[1]), comparisons=int(total[4]))
    rng = np.random.default_rng(seed)
    drawn = _rates(m[rng.integers(0, len(m), (DRAWS, len(m)))].sum(1))
    real = _rates(total)
    for i, k in enumerate(("next", "top", "skips")):
        if np.isfinite(real[i]):
            low, high = np.nanpercentile(drawn[:, i], [5, 95])
            out[k] = (round(float(real[i]), 1), round(float(low), 1), round(float(high), 1))
    return out


def compare(new, old, size, seed=76):
    """Is `new` better than `old` (rows from places(), over the same pairs)? {"next", "top", "skips"}: (points gained, chance in
    percent that it is a gain and not luck), or None."""
    a, b = _by_day(new, size), _by_day(old, size)
    days = sorted(set(a) & set(b))
    out = {"next": None, "top": None, "skips": None}
    if not days:
        return out
    A, B = np.stack([a[d] for d in days]), np.stack([b[d] for d in days])
    pick = np.random.default_rng(seed).integers(0, len(days), (DRAWS, len(days)))
    gain, drawn = _rates(A.sum(0)) - _rates(B.sum(0)), _rates(A[pick].sum(1)) - _rates(B[pick].sum(1))
    for i, k in enumerate(out):
        if np.isfinite(gain[i]):
            d = drawn[:, i][np.isfinite(drawn[:, i])]
            out[k] = (round(float(gain[i]), 1), round(100 * float((d > 0).mean() + (d == 0).mean() / 2)))
    return out


# ------------------------------------------------------------------------------------------------ this server
def home(snap, songs):
    """The Navidrome library most of these songs are in, as {vector row: navidrome id}."""
    libs = Counter(lib for (lib, k) in snap.by_key if k in songs)
    return service._in_library(snap, libs.most_common(1)[0][0]) if libs else {}


def picks(snap, rows):
    """order_of for places(): the order Instant Mix uses today."""
    of = {snap.keys[r]: nid for r, nid in rows.items()}

    def order_of(song, _day):
        nid = of.get(song)
        return {snap.keys[r]: n for n, r in enumerate(service.ranking(snap, nid, rows))} if nid else None
    return order_of


def most_played(events, snap, rows):
    """order_of for places(): the songs finished most often before that day, first."""
    keys, days = [snap.keys[r] for r in rows], defaultdict(list)
    for e in events:
        if e["outcome"] == "completed":
            days[e["id"]].append(date.fromtimestamp(e["t"]).toordinal())
    for v in days.values():
        v.sort()
    done = {}

    def order_of(song, day):
        if day not in done:
            n = np.array([bisect.bisect_left(days.get(k, []), day) for k in keys])
            order = np.argsort(-n, kind="stable")
            place = np.empty(len(keys))
            for c in np.unique(n):                      # songs with the same count share their middle place
                same = np.flatnonzero(n[order] == c)
                place[order[same]] = same.mean()
            done[day] = dict(zip(keys, place.tolist()))
        return done[day] if song in done[day] else None
    return order_of


def own_mixes(uid=None):
    """[(date, {songs})] of the mixes Sonomill made, as far back as it keeps them."""
    import sonopaths
    from sonomill.core import songkey, users
    try:
        p = users.state_path("daily-mixes-state.json", uid, legacy=str(sonopaths.MUSIC / "daily-mixes-state.json"))
        history = json.loads(p.read_text(encoding="utf-8")).get("history") or {}
    except (OSError, ValueError, AttributeError):
        return []
    out = []
    for by_day in history.values():
        for d, tracks in (by_day or {}).items():
            try:
                out.append((date.fromisoformat(d), {songkey.of(t) for t in tracks or ()}))
            except ValueError:
                continue
    return out


def measure(events, snap, days=30, now=None, made=()):
    found, left = pairs(events, (now or time.time()) - days * DAY, made)
    rows = home(snap, {e["id"] for e in events})
    size = len(rows)
    today = places(found, picks(snap, rows), size)
    plays = places(found, most_played(events, snap, rows), size)
    known = min((d for d, _s in made), default=None)
    return {"mixes_since": known and known.isoformat(), "days": days, "library": size, "vectors": snap.note, "left_out": left, "picks": score(today, size), "most_played": score(plays, size)}


def words(r):
    p, m = r["picks"], r["most_played"]
    if not p["pairs"]:
        return "Nothing to score: no two songs of the library, both with sound data, were finished in one sitting in the last %d days." % r["days"]
    show = lambda x: "    -             " if x is None else "%5.1f (%.0f to %.0f)" % x  # noqa: E731
    out = ["%d pairs of songs on %d days, library of %d songs. %d pairs left out: they stood together in one of Sonomill's mixes." % (
               p["pairs"], p["days"], r["library"], r["left_out"]),
           "The mixes are known back to %s; older pairs can still come from one, which flatters the picks. Try --days with fewer days too." % (
               r["mixes_since"]) if r["mixes_since"] else "No list of Sonomill's mixes was found, so pairs from one can still be in here, which flatters the picks.",
           r["vectors"], "",
           "%-34s %-20s %-20s %s" % ("", "Instant Mix today", "most played first", "chance"),
           "%-34s %-20s %-20s %s" % ("next songs", show(p["next"]), show(m["next"]), "50"),
           "%-34s %-20s %-20s %.1f" % ("next songs in the first %d, %%" % TOP, show(p["top"]), show(m["top"]), p["chance_top"]),
           "%-34s %-20s %-20s %s" % ("finished over skipped", show(p["skips"]), show(m["skips"]), "50 (%d comparisons)" % p["comparisons"])]
    if min(p["pairs"], p["comparisons"]) < ENOUGH:
        out += ["", "Fewer than %d pairs or comparisons: take it as a hint." % ENOUGH]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=30, help="how far back (default 30, as long as Sonomill remembers its own mixes)")
    ap.add_argument("--uid", default=None, help="a listener's id (default: the owner)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from sonomill.listening import skipdata
    r = measure(skipdata.events(a.uid), service.load_snapshot(), a.days, made=own_mixes(a.uid))
    print(json.dumps(r, indent=1) if a.json else words(r))
    return 0 if r["picks"]["pairs"] else 1


if __name__ == "__main__":
    sys.exit(main())
