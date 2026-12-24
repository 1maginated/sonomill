r"""sonomill/lyrics/evaluate.py, was lyrics-eval.py - does the lyrics signal predict what you play next? (roadmap 16, 9 Dec 2026)

Replays the last --days days of real plays. For each day, the songs played that day are the seeds (as recommend.py uses
recent plays) and the NEW songs played the next day are the targets. Every song with a sound vector is ranked by affinity to
the seeds, once with sound alone and once per lyrics weight, and the report says:
  hit_rate   share of the next day's new songs that land in the top --k
  mean_rank  where they land on average (0 = top of the library, 1 = bottom)
A weight helps when hit_rate goes up and mean_rank goes down. The PR for roadmap 16 quotes these numbers, and Settings > Lyrics
weight should only be raised to a value that helped. Reads only; prints, and with --out writes a Markdown report.

  python -m sonomill.lyrics.evaluate                      the owner, last 28 days, weights 0 / 0.1 / 0.2 / 0.3
  python -m sonomill.lyrics.evaluate --days 56 --k 100 --out digest/lyrics-eval.md
"""
import argparse
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

import sonomill.lyrics  # noqa: F401,E402  (puts the app folder, where sonopaths lives, on the import path)
from sonomill.lyrics import similarity as lyrics_signal  # noqa: E402

DAY = 86400


def split_days(plays, start, days):
    """[(time, song id)] -> [(seeds [(id, plays that day)], next-day new songs set)] for each day from start."""
    by_day = [Counter() for _ in range(days)]
    for t, sid in plays:
        d = int((float(t) - start) // DAY)
        if 0 <= d < days:
            by_day[d][sid] += 1
    out = []
    for d in range(days - 1):
        seeds = sorted((sid, float(n)) for sid, n in by_day[d].items())
        out.append((seeds, set(by_day[d + 1]) - set(by_day[d])))
    return out


def _sound_affinity(seeds, index, matrix):
    rows = [(index[s], w) for s, w in seeds if s in index]
    if not rows:
        return {}
    k = np.array([r for r, _w in rows])
    w = np.array([w for _r, w in rows], dtype=np.float32)
    w /= w.sum()
    s = matrix @ (matrix[k].T @ w)
    return {sid: (float(s[r]) + 1.0) / 2.0 for sid, r in index.items()}


def evaluate(days, sound, lyrics, weights=(0.0, 0.1, 0.2, 0.3), k=50):
    """-> {weight: {"hit_rate", "mean_rank", "days"}}, and the same under "random" for chance alone, over the days that have seeds and targets with sound vectors."""
    s_index, s_matrix = sound
    l_index, l_matrix = lyrics
    acc = {w: {"hits": [], "ranks": []} for w in weights}
    chance = []
    for seeds, targets in days:
        base = _sound_affinity(seeds, s_index, s_matrix)
        targets = {t for t in targets if t in base}
        if not base or not targets:
            continue
        seed_ids = {s for s, _w in seeds}
        lyric = lyrics_signal.affinity(seeds, l_index, l_matrix)
        for w in weights:
            aff = lyrics_signal.blend(base, lyric, w)
            order = [sid for sid in sorted(aff, key=lambda x: -aff[x]) if sid not in seed_ids]
            pos = {sid: n for n, sid in enumerate(order)}
            top = set(order[:k])
            if w == weights[0]:
                chance.append(min(1.0, k / max(1, len(order))))
            acc[w]["hits"].append(len(targets & top) / len(targets))
            acc[w]["ranks"].append(float(np.mean([pos[t] / max(len(order) - 1, 1) for t in targets if t in pos])))
    out = {w: {"hit_rate": round(float(np.mean(v["hits"])), 4) if v["hits"] else 0.0,
                "mean_rank": round(float(np.mean(v["ranks"])), 4) if v["ranks"] else 1.0,
                "days": len(v["hits"])} for w, v in acc.items()}
    if chance:                                    # 24 Dec 2026 (roadmap 79a): what a random order gives, to read the others against
        out["random"] = {"hit_rate": round(float(np.mean(chance)), 4), "mean_rank": 0.5, "days": len(chance)}
    return out


def real_data(uid, days, now):
    """(day pairs, sound (index, matrix), lyrics (index, matrix)) from this install's plays and vector caches."""
    from sonomill.listening import digest
    from sonomill.discovery import recommend
    db = digest.load_db(uid)
    songs, _nd2vid = digest.build_songs(db)
    plays = [(float(t), digest.vid_of(p)) for t, p in db["plays"]]
    plays = [(t, s) for t, s in plays if s in songs]
    ids, index, matrix, _w, note = recommend.vector_data()
    start = now - days * DAY
    return split_days(plays, start, days), (index, matrix), lyrics_signal.load(), note


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--days", type=int, default=28)
    p.add_argument("--k", type=int, default=50)
    p.add_argument("--weights", default="0,0.1,0.2,0.3")
    p.add_argument("--uid", default=None, help="a listener's id (default: the owner)")
    p.add_argument("--out", default="", help="also write a Markdown report here")
    a = p.parse_args(argv)
    weights = tuple(float(x) for x in a.weights.split(","))
    pairs, sound, lyrics, note = real_data(a.uid, a.days, time.time())
    r = evaluate(pairs, sound, lyrics, weights, a.k)
    lines = ["# Lyrics signal replay (%s)" % time.strftime("%Y-%m-%d %H:%M"), "",
             "Last %d days, top %d; %s; lyrics vectors for %d songs." % (a.days, a.k, note, len(lyrics[0])), "",
             "| lyrics weight | hit rate @%d | mean rank (0 = top) | days |" % a.k, "|---|---|---|---|"]
    lines += ["| %s | %.1f%% | %.3f | %d |" % ("random order" if w == "random" else "%.2f" % w, 100 * v["hit_rate"], v["mean_rank"], v["days"]) for w, v in r.items()]
    text = "\n".join(lines) + "\n"
    print(text)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
