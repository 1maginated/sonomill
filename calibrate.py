r"""calibrate.py - keep a recommendation list's genre mix close to the listener's long-term taste (roadmap item 12, 9 Dec 2026).

Why: Daily - Radio is seeded by the last 14 days of plays (a play halves in weight every 3 days). A few days of one genre
make that genre the seeds, the seeds fill Radio, Radio gets played, and the loop feeds itself. Measured on the original
server on 9 Dec 2026: phonk was 29% of the library and 43% of 90-day plays, but 48-65% of every Radio list in the last
two weeks, and funk reached 48% on some days (skew-report.py).

How: "calibrated recommendations" (Steck, RecSys 2018): the list's genre shares should match the user's own long-term
shares instead of whatever the top of the ranking happens to be. Kept deliberately simple:
  target share of a genre = PLAY_WEIGHT x its share of the last LONG_DAYS of plays + (1 - PLAY_WEIGHT) x library share
  cap for that genre      = ceil(count x min(1, max(target + SLACK, EXPLORE)))
and the ranked list is walked best first, skipping a song when any of its genres is already at its cap. Genres are read
from the same tags the mixes use (the MP3 Genre field, so activity tags such as Gym count too), and spellings of one
family (Phonk / Drift Phonk / Brazilian Phonk) share one cap. Nothing is
re-scored and nothing is banned: a genre the listener loves keeps most of the list, it just cannot take over beyond
its long-term weight. A genre the listener never played still gets up to EXPLORE of the list (room to explore).

Pure functions; radio.py does the wiring. Switch off with the environment variable RADIO_CALIBRATE=0.
"""
from __future__ import annotations

import math
import os
from collections import Counter

ENABLED = os.environ.get("RADIO_CALIBRATE", "1") != "0"
LONG_DAYS = 90
PLAY_WEIGHT = 0.7
SLACK = 0.05               # head-room over the target for a genre the listener plays
EXPLORE = 0.10             # share a genre they never played may still take (room to explore)
# Spellings of one family are capped together: "Phonk", "Drift Phonk" and "Brazilian Phonk" share one cap, and so do
# "Brazilian Funk" and "Funk Automotivo". Matched as lower-case substrings; the first match wins.
FAMILIES = (("phonk", "phonk"), ("funk", "funk"))


def labels(genres):
    """The cap keys of one song: a family name for family spellings, the genre itself otherwise."""
    out = set()
    for g in genres or ():
        low = str(g).lower()
        out.add(next((fam for key, fam in FAMILIES if key in low), str(g)))
    return out


def shares(ids, genres_of):
    """{genre: fraction of these songs carrying it}; songs without genres are skipped."""
    c, n = Counter(), 0
    for sid in ids:
        gs = genres_of.get(sid)
        if not gs:
            continue
        n += 1
        c.update(labels(gs))
    return {g: v / n for g, v in c.items()} if n else {}


def target(play_ids, library_ids, genres_of, play_weight=PLAY_WEIGHT):
    """Long-term target share per genre: plays (each play counts) blended with the library."""
    p, lib = shares(play_ids, genres_of), shares(library_ids, genres_of)
    if not p:
        return lib
    return {g: play_weight * p.get(g, 0.0) + (1 - play_weight) * lib.get(g, 0.0) for g in set(p) | set(lib)}


def caps(tgt, count, slack=SLACK, explore=EXPLORE):
    """{genre or family: most songs of it in a list of `count`}. A genre the listener played gets target + slack; one
    with little or no history gets at least `explore` (key None is that default)."""
    out = {g: max(1, math.ceil(count * min(1.0, max(s + slack, explore)))) for g, s in tgt.items()}
    out[None] = max(1, math.ceil(count * explore))
    return out


def allowed(sid, genres_of, used, cap):
    """True when adding sid keeps every one of its genres within its cap."""
    return all(used[g] < cap.get(g, cap[None]) for g in labels(genres_of.get(sid)))


def take(sid, genres_of, used):
    for g in labels(genres_of.get(sid)):
        used[g] += 1


def pick(ranked, genres_of, cap, count):
    """Best-first walk of ranked ids under the caps. -> (chosen, skipped ids)."""
    used, chosen, skipped = Counter(), [], []
    for sid in ranked:
        if len(chosen) >= count:
            break
        if allowed(sid, genres_of, used, cap):
            take(sid, genres_of, used)
            chosen.append(sid)
        else:
            skipped.append(sid)
    return chosen, skipped


def order(ranked, genres_of, tgt, block, slack=SLACK, explore=EXPLORE):
    """A whole ranking reordered so every block of `block` songs keeps the target mix (11 Dec 2026, brain.py).

    Each block is filled best first under the caps for a list of `block` songs; songs a cap holds back stay in line for
    the next block, so nothing is dropped and songs of one genre keep their order. When the caps cannot fill a block
    (near the end only one genre may be left), the rest of it takes the best songs left, whatever their genre."""
    left = list(ranked)
    out = []
    cap = caps(tgt, block, slack, explore)
    while left:
        chosen, _ = pick(left, genres_of, cap, block)
        if len(chosen) < block:
            taken = set(chosen)
            chosen += [s for s in left if s not in taken][: block - len(chosen)]
        taken = set(chosen)
        out += [s for s in left if s in taken]   # ranked order inside the block
        left = [s for s in left if s not in taken]
    return out


def library_genres(cache_path):
    """{song id: [genres]} from daily-mixes-cache.json ({relative path: [mtime, size, genres]}); {} when unreadable."""
    import json
    from pathlib import Path
    try:
        raw = json.loads(Path(cache_path).read_text(encoding="utf-8"))
    except Exception:
        return {}
    out = {}
    for rel, v in raw.items():
        sid = str(rel).replace("\\", "/").rsplit("/", 1)[-1]
        sid = sid[:-4] if sid.lower().endswith(".mp3") else sid
        out[sid] = list(v[2]) if isinstance(v, list) and len(v) > 2 else []
    return out
