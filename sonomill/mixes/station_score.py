r"""Which rule should the station pick songs by? A score from the listener's own plays (roadmap 79d, 30 Dec 2026).

Walks through the sittings of the last weeks as they were. Before each song it puts everything the station could have played at that
moment in order, by every rule of station.py, and looks where the song really played stands:

    songs you finished    100 = always at the very top of the order, 50 = no better than chance.
    in the first          how many of them are among the first 20, beside what chance would give.
    over skips            a song you finished against one you skipped in the same sitting: how often the finished one stands higher.

The hard rules (rest, versions, artist and album gaps) are the same for every rule, so only the order is judged. "in pools" means
familiar and less played songs are dealt out 3 to 1.

A rule is changed only for a sure gain. "near, in pools" stays unless another simple rule beats it, and the recipe is used only
when it beats the best simple rule both in the songs you finished and over skips. With --save the answer is kept for that listener
and the station uses it.

Left out: songs from one of Sonomill's mixes that day or the day before, and songs that follow another one of the same album. A list
of the listener's own played in order can't be told apart, and flatters whichever rule is like that list. The score can't see songs
the listener was never offered.

    python -m sonomill.mixes.station_score [--days 60] [--uid u2] [--save] [--json]
"""
import sonomill.mixes  # noqa: F401  (puts the app folder on the import path)
import argparse
import json
import sys
import time
from collections import defaultdict
from datetime import date, timedelta

from sonomill.audio import similar_score as S
from sonomill.mixes import station

SIMPLE = (("near", True), ("near", False), ("often", False), ("recent", False), ("random", False))
TRIES = SIMPLE + (("recipe", True), ("recipe", False))
NAMES = {"near": "like the last finished song", "often": "most played in 90 days", "recent": "played last", "random": "chance", "recipe": "the recipe"}
AS_PLAY = {0: (5, 240), 1: (20, 240), 2: (60, 240), 3: (150, 240)}      # skipdata's bins as seconds listened, of how many
FILE = "station-rule.json"


def name_of(rule):
    return NAMES[rule[0]] + (", in pools" if rule[1] else "")


def as_play(e):
    """A judged start (skipdata.events) as the station reads a play."""
    if e["outcome"] == "completed":
        return {"id": e["id"], "end": "finished"}
    listened, length = AS_PLAY[e.get("bin") or 0]
    return {"id": e["id"], "end": "next", "listened": listened, "length": length}


def sittings(events):
    """The judged starts, cut where nothing was played for half an hour."""
    out = []
    for e in sorted((e for e in events if e["outcome"] in ("completed", "skipped")), key=lambda e: e["t"]):
        if not out or e["t"] - out[-1][-1]["t"] > S.SITTING:
            out.append([])
        out[-1].append(e)
    return out


def replay(songs, plays, events, days=60, now=None, made=(), newness=None, blocked=(), tries=TRIES, tell=lambda _s: None):
    """-> ({rule: rows for similar_score.score}, what was left out)"""
    now = now or time.time()
    lists = defaultdict(set)
    for d, ids in made:
        for later in (0, 1):
            lists[d + timedelta(days=later)] |= ids
    history = station.History(songs, plays, events)
    rows, left = {r: [] for r in tries}, {"mix": 0, "album": 0, "rested": 0}
    todo = [s for s in sittings(e for e in events if e["id"] in songs.pos) if s[0]["t"] >= now - days * S.DAY]
    for number, sitting in enumerate(todo):
        if number % 20 == 0:
            tell("sitting %d of %d" % (number + 1, len(todo)))
        start = [sitting[0]["id"]] if sitting[0]["outcome"] == "completed" else []
        for n, e in enumerate(sitting):
            i, day = songs.pos[e["id"]], date.fromtimestamp(e["t"])
            if e["id"] in lists.get(day, ()):
                left["mix"] += 1
                continue
            if n and songs.albums[i] >= 0 and songs.albums[i] == songs.albums[songs.pos[sitting[n - 1]["id"]]]:
                left["album"] += 1
                continue
            session = station.Session(songs, [as_play(x) for x in sitting[max(0, n - 40):n]], start if n else ())
            taste = history.at(e["t"], newness)
            ok = station.allowed(songs, taste, session, blocked)
            if not ok[i] or ok.sum() < 2 * S.TOP:
                left["rested"] += 1
                continue
            size = int(ok.sum())
            for r in tries:
                p = station.order(songs, taste, session, ok, *r)[i]
                share = p / (size - 1)
                # kept as if there were always the whole library to choose from, so "in the first 20" is 20 each time
                rows[r].append((day.toordinal(), number, (min(p, S.TOP - 1) if p < S.TOP - 0.5 else max(S.TOP, share * (len(songs.keys) - 2)))
                                / max(1, len(songs.keys) - 2), e["outcome"] == "completed"))
    return rows, left


def decide(rows, size):
    """-> (rule, why, [comparison of the recipe with the best simple rule])"""
    best = station.DEFAULT
    if S.score(rows[best], size)["pairs"] < S.ENOUGH:
        return best, "too few songs to tell", None
    gain = lambda a, b: S.compare(rows[a], rows[b], size)  # noqa: E731
    better = [r for r in SIMPLE if r != best and r in rows and S.helps(gain(r, best))]
    if better:
        best = max(better, key=lambda r: gain(r, station.DEFAULT)["next"][0])
    tried = {r: gain(r, best) for r in rows if r[0] == "recipe"}
    good = [r for r, g in tried.items() if g["skips"] and g["next"][0] > 0 and g["skips"][0] > 0 and S.helps(g, S.FAIR)]
    if good:
        return max(good, key=lambda r: tried[r]["next"][0]), "the recipe beats the best simple rule (%s)" % name_of(best), tried
    return best, "the recipe doesn't surely beat it", tried


def measure(songs, plays, events, days=60, now=None, **kw):
    rows, left = replay(songs, plays, events, days, now, **kw)
    size = len(songs.keys)
    rule, why, tried = decide(rows, size)
    return {"rule": list(rule), "why": why, "days": days, "library": size, "sound": int((songs.row >= 0).sum()), "left_out": left,
            "scores": [dict(rule=list(r), **S.score(x, size)) for r, x in rows.items()],
            "recipe": [dict(rule=list(r), **g) for r, g in (tried or {}).items()], "at": now or time.time()}


def words(r):
    first = r["scores"][0]
    if not first["pairs"]:
        return "Nothing to score: no song the station could have picked was finished in the last %d days." % r["days"]
    show = lambda x: "%-20s" % ("    -" if x is None else "%5.1f (%.0f to %.0f)" % tuple(x))  # noqa: E731
    gain = lambda x: "%-20s" % ("    -" if x is None else "%+5.1f (%d%%)" % tuple(x))  # noqa: E731
    keys = ("next", "top", "skips")
    out = ["%d songs finished on %d days, library of %d songs, %d of them with sound data." % (first["pairs"], first["days"], r["library"], r["sound"]),
           "Left out: %(mix)d from one of Sonomill's mixes, %(album)d after another of the same album, %(rested)d the station's hard rules wouldn't play." % r["left_out"], "",
           "%-40s %-20s %-20s %s" % ("", "songs you finished", "in the first %d, %%" % S.TOP, "over skips")]
    out += [("%-40s " % name_of(x["rule"]) + " ".join(show(x[k]) for k in keys)).rstrip() for x in r["scores"]]
    out.append("%-40s %-20s %-20s 50 (%d comparisons)" % ("expected from chance", "   50", "  %.1f" % first["chance_top"], first["comparisons"]))
    if r["recipe"]:
        out += ["", "The recipe beside the best simple rule: points gained, and how likely it is a real gain."]
        out += [("%-40s " % name_of(x["rule"]) + " ".join(gain(x[k]) for k in keys)).rstrip() for x in r["recipe"]]
    return "\n".join(out + ["", "The station's rule: %s. Reason: %s." % (name_of(r["rule"]), r["why"])])


# ------------------------------------------------------------------------------------------------ this server
def _file(uid):
    from sonomill.core import users
    return users.state_path(FILE, uid)


def chosen(uid=None):
    """The rule this listener's own plays decided on, or station.DEFAULT."""
    try:
        rule = tuple(json.loads(_file(uid).read_text(encoding="utf-8"))["rule"])
        return rule if len(rule) == 2 and rule[0] in station.RULES and isinstance(rule[1], bool) else station.DEFAULT
    except (OSError, ValueError, KeyError, TypeError):
        return station.DEFAULT


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--uid", default=None, help="a listener's id (default: the owner)")
    ap.add_argument("--save", action="store_true", help="let this listener's station use the result")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from sonomill.audio import similar_service
    from sonomill.listening import skipdata
    from sonomill.mixes import radio, video_mixes
    snap, events = similar_service.load_snapshot(), skipdata.events(a.uid)
    keys, libs = {e["id"] for e in events}, defaultdict(int)
    for lib, key in snap.by_key:
        libs[lib] += key in keys
    if not any(libs.values()):
        print("Nothing to score: no song of the library was played yet.")
        return 1
    songs = station.Songs.of(snap, max(libs, key=libs.get), video_mixes.stems())
    r = measure(songs, radio.read_plays({}, uid=a.uid), events, a.days, made=S.own_mixes(a.uid),
                tell=lambda s: print("  " + s, file=sys.stderr, flush=True))
    print(json.dumps(r, indent=1) if a.json else words(r))
    if a.save:
        from sonomill.core import durable
        durable.atomic_write_json(_file(a.uid), r)
    return 0 if r["scores"][0]["pairs"] else 1


if __name__ == "__main__":
    sys.exit(main())
