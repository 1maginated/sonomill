r"""Would Daily - Radio pick better songs if shared genres counted, as they do in Instant Mix? A score from your own listening
(roadmap 76, 25 Dec 2026). Reads only.

For every past day this puts the library in the order Radio would have had that morning: the seeds come from the plays before it,
and the songs Radio leaves out (the seeds, songs of the last days, video mixes) are left out here too. Then it looks where the
songs stand that you really finished that day:

    songs you finished    100 = always at the very top of the order, 50 = no better than chance.
    in the first          how many of them are among the first 20, beside what chance would give.
    over skips            a song you finished against one you skipped that day: how often the finished one stands higher.

The order is Radio's own: sound and tempo, at most a quarter of the list from one seed, and the genre balance. Shared genres are
tried in two strengths beside it. The ranges and the comparison are those of the Instant Mix score (sonomill/audio/similar_score.py).

Left out: songs that stood in one of Sonomill's own mixes that day or the day before, since it was Sonomill that put them there.
Not replayed, on either side: what skips, a song's age and the taste scores (brain.py) do to Radio, and one version per song. The
taste profile that weights the seeds is today's.

    python -m sonomill.mixes.radio_score [--days 30] [--uid u2] [--json]

To hear the difference: python -m sonomill.mixes.radio --genre 0, and again with --genre 1.5. Both only print a list.
"""
import sonomill.mixes  # noqa: F401  (puts the app folder on the import path)
import argparse
import bisect
import json
import sys
import time
from datetime import date, datetime, timedelta

from sonomill.audio import similar_score as S, similar_parts
from sonomill.mixes import radio

COUNT = 40                  # as long as Daily - Radio
START_HOUR = 4              # Radio is made at 4 AM (daily.py)
STRENGTHS = (similar_parts.SOME, similar_parts.MORE)


class Library:
    """What Radio knows about the songs."""

    def __init__(self, ids, weights, mats, bpm, genres_of, videos=(), note=""):
        self.ids, self.weights, self.mats, self.bpm, self.genres_of = ids, weights, mats, bpm, genres_of
        self.has, self.videos, self.note = set(ids), set(videos), note
        self.shared = radio.shared_genres(ids, genres_of)


def load():
    from sonomill.discovery import similar
    from sonomill.mixes import video_mixes
    weights, note = similar.pick_models("auto", 0.5)
    ids, mats = similar.build(list(weights))
    bpm = {i: float(o["bpm"]) for i, o in similar.read_jsonl(similar.AUDIO).items() if o.get("bpm")}
    return Library(ids, weights, mats, bpm, radio.known_genres(ids, similar.read_jsonl(similar.RESULTS)), video_mixes.stems(), note)


def order(lib, plays, seeds, skip, now, genre):
    """{song: its place} in Radio's order on one morning, 0 = first. The songs Radio has no opinion about share the middle of the rest."""
    from sonomill.mixes import calibrate
    score, by_seed = radio.likeness(seeds, lib.ids, lib.weights, lib.mats, lib.bpm, skip, lib.shared, genre)
    ranked = sorted(score, key=lambda c: (-score[c], c))
    caps = radio.genre_caps(plays, now, lib.ids, lib.genres_of, COUNT) if calibrate.ENABLED else None
    first = radio.shortlist(ranked, by_seed, COUNT, lib.genres_of, caps)[0]
    have = set(first)
    out = {c: n for n, c in enumerate(first + [c for c in ranked if c not in have])}
    rest = [c for c in lib.ids if c not in out and c not in skip]
    return dict(out, **dict.fromkeys(rest, len(out) + (len(rest) - 1) / 2))


def days_of(events, days, now, made=()):
    """[(that morning, {song: finished it})] of the last `days` days with something played, without the songs that stood in one of
    Sonomill's mixes that day or the day before. -> (days, how many songs were left out)"""
    lists, by_day, left = {}, {}, 0
    for d, songs in made:
        for later in (0, 1):
            lists.setdefault(d + timedelta(days=later), set()).update(songs)
    for e in events:
        if e["outcome"] in ("completed", "skipped") and now - days * S.DAY <= e["t"] <= now:
            got = by_day.setdefault(date.fromtimestamp(e["t"] - START_HOUR * 3600), {})
            got[e["id"]] = got.get(e["id"], False) or e["outcome"] == "completed"
    out = []
    for d in sorted(by_day):
        songs = {s: done for s, done in by_day[d].items() if s not in lists.get(d, ())}
        left += len(by_day[d]) - len(songs)
        out.append((datetime(d.year, d.month, d.day, START_HOUR).timestamp(), songs))
    return out, left


def decide(rows, size):
    """The strength worth switching on (0 = none), and what the choice gains on days it wasn't made from: with a few weeks of
    plays one of the tries can look good by luck, so it is picked on every other day and has to hold up on the rest as well."""
    pick = lambda days=None: dict(S.choose({("genre", g): rows[g] for g in STRENGTHS}, rows[0], size, days)).get("genre", 0)  # noqa: E731
    days, held_up = sorted({r[0] for r in rows[0]}), []
    for half, other in ((days[::2], days[1::2]), (days[1::2], days[::2])):
        g = pick(set(other))
        held_up += [r for r in rows[g] if r[0] in set(half)]
    check, best = S.compare(held_up, rows[0], size), pick()
    return (best if S.helps(check, S.FAIR) else 0), check


def measure(plays, events, lib, days=30, now=None, made=(), uid=None, tell=lambda _s: None):
    now = now or time.time()
    plays = sorted(plays)
    times = [t for t, _s in plays]
    asked, left = days_of(events, days, now, made)
    rows, used = {g: [] for g in (0,) + STRENGTHS}, 0
    for n, (morning, songs) in enumerate(asked, 1):
        before = plays[:bisect.bisect_left(times, morning)]
        seeds, recent = radio.pick_seeds(before, morning, uid=uid)[:2]
        seeds = [(s, w) for s, w in seeds if s in lib.has]
        skip = {s for s, _w in seeds} | set(recent) | lib.videos
        there = {s: done for s, done in songs.items() if s in lib.has and s not in skip}
        if len(seeds) < radio.MIN_SEEDS or not there:
            continue
        used += 1
        tell("day %d of %d" % (n, len(asked)))
        day, size = date.fromtimestamp(morning).toordinal(), sum(1 for s in lib.ids if s not in skip)
        for g in rows:
            at = order(lib, before, seeds, skip, morning, g)
            # places are kept as if every day had the same number of songs, so "in the first 20" means 20 on each of them
            rows[g] += [(day, "radio", at[s] if at[s] < S.TOP else max(S.TOP, at[s] / max(1, size - 1) * (len(lib.ids) - 2)), done)
                        for s, done in there.items()]
    size = len(lib.ids)
    rows = {g: [(d, a, p / max(1, size - 2), done) for d, a, p, done in r] for g, r in rows.items()}
    tries = [dict(strength=g, score=S.score(rows[g], size), **S.compare(rows[g], rows[0], size)) for g in STRENGTHS]
    best, check = decide(rows, size) if rows[0] else (0, None)
    return {"days": days, "days_used": used, "library": size, "vectors": lib.note, "left_out": left, "on": radio.GENRE,
            "with_genre": int((lib.shared.how_many > 0).sum()), "today": S.score(rows[0], size), "tries": tries,
            "best": best, "check": check}


def words(r):
    t = r["today"]
    if not t["pairs"]:
        return "Nothing to score: no song with sound data that Radio could have picked was finished in the last %d days." % r["days"]
    show = lambda x: "%-20s" % ("    -" if x is None else "%5.1f (%.0f to %.0f)" % x)  # noqa: E731
    gain = lambda x: "%-20s" % ("    -" if x is None else "%+5.1f (%d%%)" % x)  # noqa: E731
    keys = ("next", "top", "skips")
    out = ["%d songs finished on %d days, library of %d songs with sound data, %d of them with a genre. %d songs left out: they were in one of Sonomill's mixes." % (
               t["pairs"], r["days_used"], r["library"], r["with_genre"], r["left_out"]), r["vectors"], "",
           "%-30s %-20s %-20s %s" % ("", "songs you finished", "in the first %d, %%" % S.TOP, "over skips"),
           ("%-30s " % "sound and tempo" + " ".join(show(t[k]) for k in keys)).rstrip(),
           "%-30s %-20s %-20s 50 (%d comparisons)" % ("chance", "   50", "  %.1f" % t["chance_top"], t["comparisons"]), "",
           "With shared genres: points gained, and how likely it is a real gain (50% = no difference)."]
    for x in r["tries"]:
        name = "genre, %s" % ("strong, as Instant Mix" if x["strength"] == similar_parts.MORE else "light")
        out.append(("%-30s " % name + " ".join(gain(x[k]) for k in keys)).rstrip())
    out += ["", "Worth switching on: GENRE = %s in sonomill/mixes/radio.py." % r["best"] if r["best"] else
            "Not worth switching on: no gain is %d%% sure, something else gets worse, or it doesn't hold up on days it wasn't picked from." % S.SURE]
    if t["pairs"] < S.ENOUGH:
        out.append("Fewer than %d songs: take it as a hint." % S.ENOUGH)
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=30, help="how far back (default 30, as long as Sonomill remembers its own mixes)")
    ap.add_argument("--uid", default=None, help="a listener's id (default: the owner)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from sonomill.listening import skipdata
    r = measure(radio.read_plays({}, uid=a.uid), skipdata.events(a.uid), load(), a.days, made=S.own_mixes(a.uid), uid=a.uid,
                tell=lambda s: print("  " + s, file=sys.stderr, flush=True))
    print(json.dumps(r, indent=1) if a.json else words(r))
    return 0 if r["today"]["pairs"] else 1


if __name__ == "__main__":
    sys.exit(main())
