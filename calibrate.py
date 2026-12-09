r"""calibrate.py - keep a recommendation list's genre mix close to the listener's long-term taste (roadmap item 12, 9 Dec 2026).

Why: Daily - Radio is seeded by the last 14 days of plays (a play halves in weight every 3 days). A few days of one genre
make that genre the seeds, the seeds fill Radio, Radio gets played, and the loop feeds itself. Measured on the original
server on 9 Dec 2026: phonk was 29% of the library and 43% of 90-day plays, but 48-65% of every Radio list in the last
two weeks, and funk reached 48% on some days (skew-report.py).

How: "calibrated recommendations" (Steck, RecSys 2018): the list's genre shares should match the user's own long-term
shares instead of whatever the top of the ranking happens to be. Kept deliberately simple:
  target share of a genre = PLAY_WEIGHT x its share of the last LONG_DAYS of plays + (1 - PLAY_WEIGHT) x library share
  cap for that genre      = ceil(count x min(1, target + SLACK))
and the ranked list is walked best first, skipping a song when any of its genres is already at its cap. Nothing is
re-scored and nothing is banned: a genre the listener loves keeps most of the list, it just cannot take over beyond
its long-term weight. A genre the listener never played still gets up to SLACK of the list (room to explore).

Pure functions; radio.py does the wiring. Switch off with the environment variable RADIO_CALIBRATE=0.
"""
from __future__ import annotations

import math
import os
from collections import Counter

ENABLED = os.environ.get("RADIO_CALIBRATE", "1") != "0"
LONG_DAYS = 90
PLAY_WEIGHT = 0.7
SLACK = 0.10


def shares(ids, genres_of):
    """{genre: fraction of these songs carrying it}; songs without genres are skipped."""
    c, n = Counter(), 0
    for sid in ids:
        gs = genres_of.get(sid)
        if not gs:
            continue
        n += 1
        c.update(set(gs))
    return {g: v / n for g, v in c.items()} if n else {}


def target(play_ids, library_ids, genres_of, play_weight=PLAY_WEIGHT):
    """Long-term target share per genre: plays (each play counts) blended with the library."""
    p, lib = shares(play_ids, genres_of), shares(library_ids, genres_of)
    if not p:
        return lib
    return {g: play_weight * p.get(g, 0.0) + (1 - play_weight) * lib.get(g, 0.0) for g in set(p) | set(lib)}


def caps(tgt, count, slack=SLACK):
    """{genre: most songs of that genre in a list of `count`}; genres not in tgt get the default (slack only)."""
    out = {g: max(1, math.ceil(count * min(1.0, s + slack))) for g, s in tgt.items()}
    out[None] = max(1, math.ceil(count * slack))
    return out


def allowed(sid, genres_of, used, cap):
    """True when adding sid keeps every one of its genres within its cap."""
    return all(used[g] < cap.get(g, cap[None]) for g in set(genres_of.get(sid) or ()))


def take(sid, genres_of, used):
    for g in set(genres_of.get(sid) or ()):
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
