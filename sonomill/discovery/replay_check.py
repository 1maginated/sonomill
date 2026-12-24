r"""Would Discovery's recipe have found the songs you took up? (roadmap 79a step 5, 24 Dec 2026)

The recipe has to prove itself on listening that already happened before a listening test (docs/designs/browser-player-79.md)
is worth anyone's time. This hides the last weeks, chooses seeds from what came before, and looks where the songs you started
playing in the hidden weeks end up in four orders of the same candidates:

  recipe      what the weekly plan uses: places in the Mixes, added up over seeds from every taste (newsongs.mix_points)
  mix order   YouTube's own order, the best place in any one Mix
  popular     most viewed on YouTube first
  random      what chance alone gives

If the recipe can't beat the Mix's own order, the Mix's own order should be used: set DISCOVERY_RANK=mix. It also checks the
sound part against chance, for songs in the library: do songs you took up sound closer to your tastes than ones you didn't?

Two things to know when reading it. The Mix lists are read today, so they may already know some of the hidden weeks. And a few
weeks hold few new songs: under MIN_FOUND of them it says so instead of naming a winner. The sound bonus isn't in the recipe
row, because songs outside the library would have to be downloaded to be heard.

Reads your plays and, for the seeds, YouTube's public Mix lists (as the weekly plan does). Changes nothing; --out writes the
report. Song names are never printed.

  python -m sonomill.discovery.replay_check                    this run's listener, the last 4 weeks hidden
  python -m sonomill.discovery.replay_check --weeks 6 --out digest/discovery/replay-check.md
"""
import argparse
import sys
import time
from pathlib import Path

import sonomill.discovery  # noqa: F401  (puts the app folder on the import path)
from sonomill.discovery import engine, newsongs

DAY = 86400
TOPS = (20, 50)
MIN_FOUND = 10           # fewer hidden songs among the candidates than this can't tell two orders apart


def taken_up(plays, cutoff):
    """(songs first played before the cutoff, songs first played after it and played again since). One play can be a Mix
    running on by itself; a second one is a choice."""
    first, times = {}, {}
    for t, sid in plays:
        first[sid] = min(t, first.get(sid, t))
        times[sid] = times.get(sid, 0) + 1
    return ({s for s, t in first.items() if t < cutoff}, {s for s, t in first.items() if t >= cutoff and times[s] >= 2})


def placed(order, wanted):
    """{"found", "top20", "top50", "mean"}: how many wanted songs are in the order at all and in its top, and their average
    place from 0 (first) to 1 (last)."""
    at = [i for i, v in enumerate(order) if v in wanted]
    r = {"found": len(at), "mean": round(sum(at) / len(at) / max(1, len(order) - 1), 3) if at else None}
    r.update({"top%d" % k: sum(1 for i in at if i < k) for k in TOPS})
    return r


def chance(n, found):
    """The same numbers when the order is random: worked out, not drawn."""
    r = {"found": found, "mean": 0.5 if found else None}
    r.update({"top%d" % k: round(found * min(k, n) / n, 1) if n else 0 for k in TOPS})
    return r


def orders(rows):
    """{name: [video ids, best first]} for the candidates. rows: {vid: {"places": {seed: place}, "views": n}}, with weights
    already turned into "points" (the recipe's total)."""
    best = {v: min(r["places"].values()) for v, r in rows.items()}
    return {"recipe": sorted(rows, key=lambda v: (-rows[v]["points"], best[v])),
            "mix order": sorted(rows, key=lambda v: (best[v], -max(rows[v]["weights"].values()))),
            "popular": sorted(rows, key=lambda v: -(rows[v]["views"] or 0))}


def read_mix(seed):
    """[(video id, duration, channel, title, views)] of a seed's public Mix, or None. Without cookies, like the plan's."""
    code, out = engine.run_ytdlp(["--flat-playlist", "--playlist-end", str(engine.MIX_DEPTH), "--print",
                                  "%(id)s|%(duration)s|%(view_count)s|%(channel)s|%(title)s",
                                  f"https://www.youtube.com/watch?v={seed}&list=RD{seed}"])
    if code != 0:
        return None

    def num(x):
        try:
            return float(x)
        except ValueError:
            return None
    rows = [line.split("|", 4) for line in out.splitlines()]
    return [(r[0], num(r[1]), "" if r[3] == "NA" else r[3], r[4], num(r[2])) for r in rows
            if len(r) == 5 and engine.YT_ID.fullmatch(r[0]) and r[0] != seed]


def candidates(seeds, who, read=read_mix):
    """{song id: {"places", "weights", "views", "points"}} of the seeds' Mixes with the plan's length rule, and how many Mixes
    couldn't be read. who(vid, channel, title): the id to know the song by, None for one that was known already."""
    weights, rows, failed = {s: w for s, w, _r in seeds}, {}, 0
    for seed in weights:
        got = read(seed)
        if got is None:
            failed += 1
            continue
        for place, (vid, dur, ch, title, views) in enumerate(got):
            vid = who(vid, ch, title) if dur is not None and 90 <= dur <= 600 else None
            if vid is None:
                continue
            r = rows.setdefault(vid, {"places": {}, "views": views})
            r["places"].setdefault(seed, place)
    for r in rows.values():
        r["weights"] = {s: weights[s] for s in r["places"]}
        r["points"] = agreement(r["places"], weights)
    return rows, failed


def agreement(places, weights):
    """The recipe's points, also while DISCOVERY_RANK=mix has the plan use the other order: this is where they are compared."""
    was, newsongs.RANK = newsongs.RANK, "agreement"
    try:
        return newsongs.mix_points(places, weights)[1]
    finally:
        newsongs.RANK = was


def sound_check(seeds, wanted, others, groups, vectors=None):
    """How close the songs taken up sound to the closest taste, against library songs that weren't: the mean place of `wanted`
    among both, 0 to 1, once for the closest taste and once for the average of all seeds (the rule before 24 Dec 2026). Chance
    is 0.5. None without sound data."""
    try:
        import numpy as np
        if vectors is None:
            from sonomill.discovery import recommend
            _ids, index, matrix, _w, _note = recommend.vector_data()
        else:
            index, matrix = vectors
        seed_w = [(s, w) for s, w, _r in seeds if s in index]
        wanted, others = [s for s in wanted if s in index], [s for s in others if s in index]
        if not seed_w or not wanted or not others:
            return None
        S = np.asarray(matrix)[[index[s] for s, _w in seed_w]]
        X = np.asarray(matrix)[[index[s] for s in wanted + others]]
        near = S @ X.T
        W = np.array([w for _s, w in seed_w], dtype=np.float64)
        taste = [groups.get(s) or s for s, _w in seed_w]
        per = []
        for g in dict.fromkeys(taste):
            k = [i for i, t in enumerate(taste) if t == g]
            per.append((W[k] / W[k].sum()) @ near[k])
        out = {"songs": len(wanted), "others": len(others)}
        for name, v in (("closest", np.max(per, axis=0)), ("average", (W / W.sum()) @ near)):
            a, b = v[:len(wanted)], v[len(wanted):]
            out[name] = round(float(np.mean([(np.sum(b > x) + 0.5 * np.sum(b == x)) / len(b) for x in a])), 3)
        return out
    except Exception as e:
        print(f"Sound not checked ({type(e).__name__}: {e})")
        return None


def verdict(res):
    """One plain sentence on which order to use."""
    r, m = res["recipe"], res["mix order"]
    if r["found"] < MIN_FOUND:
        return ("Too few to tell: only %d of the songs you took up are among the candidates (%d are needed). Try more --weeks."
                % (r["found"], MIN_FOUND))
    a, b = (r["top50"], -r["mean"]), (m["top50"], -m["mean"])
    if a > b:
        return "Keep the recipe: it puts the songs you took up higher than the Mix's own order does."
    return "Use the Mix's own order (DISCOVERY_RANK=mix): the recipe doesn't beat it."


def namer(before, wanted, heard, library):
    """who() for candidates(): None for a song known before the cutoff, the listener's own id for one they took up from
    another upload, else the video id. heard: newsongs.heard_before()'s answer; library: songid.load_library() rows."""
    from sonomill.tags import songid
    old = [r for r in library if r[3] in before] + [("h%d" % i, t, a, "h%d" % i, 0, i) for i, (a, t) in enumerate(dict.fromkeys(heard[1]))]
    known, mine = songid.Library(old), songid.Library([r for r in library if r[3] in wanted])
    same = ("same", "ambiguous", "id")

    def who(vid, channel, title):
        if vid in wanted:
            return vid
        if vid in before or vid in heard[0]:
            return None
        artist, name = songid.split_title(title, channel)
        hit = mine.match(name, artist or channel)
        if hit["how"] in same:
            return hit["item"]["stem"]
        return None if known.match(name, artist or channel)["how"] in same else vid
    return who


def run(plays, browser, cutoff, groups, heard, library, read=read_mix, n=engine.MIX_SEEDS, vectors=None):
    """The whole check on given data. plays: (time, song id) of library songs; browser: (time, video id) of others."""
    from sonomill.listening import taste
    early = lambda rows: [x for x in rows if x[0] < cutoff]
    was = taste._override["profile"]
    taste.set_override(False)                      # today's profile knows the hidden weeks: seeds go by the plays alone
    try:
        seeds = [s for s in engine.play_seeds(early(plays), early(browser), cutoff, n, groups) if engine.YT_ID.fullmatch(s[0])]
    finally:
        taste.set_override(was)
    before, wanted = taken_up(list(plays) + list(browser), cutoff)
    rows, failed = candidates(seeds, namer(before, wanted, heard, library), read)
    res = {name: placed(order, wanted) for name, order in orders(rows).items()}
    res["random"] = chance(len(rows), res["recipe"]["found"])
    have = {r[3] for r in library}
    return {"seeds": len(seeds), "failed": failed, "candidates": len(rows), "taken_up": len(wanted), "orders": res, "verdict": verdict(res),
            "sound": sound_check(seeds, sorted(wanted & have), sorted(have - before - wanted), groups, vectors)}


def report(r, weeks):
    L = ["# Would Discovery have found the songs you took up? (%s)" % time.strftime("%Y-%m-%d %H:%M"), "", r["verdict"], "",
         "The last %d weeks hidden; %d seeds, %d Mixes couldn't be read; %d candidates. You took up %d new songs since, and %d of "
         "them are among the candidates." % (weeks, r["seeds"], r["failed"], r["candidates"], r["taken_up"], r["orders"]["recipe"]["found"]), "",
         "| order | in the top 20 | in the top 50 | average place (0 = first, 1 = last) |", "|---|---|---|---|"]
    for name, x in r["orders"].items():
        L.append("| %s | %s | %s | %s |" % (name, x["top20"], x["top50"], "-" if x["mean"] is None else "%.3f" % x["mean"]))
    s = r["sound"]
    L += ["", "Sound: not checked (no sound data, or no new library song to check)." if not s else
          "Sound: %d songs you took up against %d you never played. Average place by the closest taste %.3f, by the average of all "
          "seeds %.3f; chance is 0.5 and lower is better." % (s["songs"], s["others"], s["closest"], s["average"])]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--weeks", type=int, default=4, help="how many of the last weeks to hide")
    ap.add_argument("--out", default="", help="also write the report here")
    a = ap.parse_args(argv)
    from sonomill.core import ndread, users
    from sonomill.listening import ytlistens
    from sonomill.mixes import radio
    from sonomill.tags import songid
    cutoff = time.time() - max(1, a.weeks) * 7 * DAY
    try:
        plays, library = radio.read_plays(uid=None), songid.load_library()
    except ndread.NoDatabase as e:
        sys.exit(str(e))
    r = run(plays, ytlistens.unmatched_plays(), cutoff, engine.taste_groups(), newsongs.heard_before(users.current(), before=cutoff), library)
    text = report(r, a.weeks)
    print(text)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
