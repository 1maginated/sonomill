#!/usr/bin/env python3
r"""skew-report.py - how much each recommendation surface leans toward a few genres (roadmap item 12, TODO-04, 9 Dec 2026).

Read-only. It compares the genre share of the whole library with the share in:
  * plays          what the listener actually played (last 30 and 90 days, Navidrome + YouTube listens)
  * brain          the nightly brain weights (digest\brain-scores.json) as the odds a weighted draw would give each genre
  * mixes          the last 7 days of Daily mixes (daily-mixes-state.json history), split into genre-named mixes, the
                   open ones (Hype, Steady, Calm, Wild Card) where a skew would leak in uninvited, and Radio
  * box (--box)    20 fixed, genre-neutral playlist-box prompts (needs the local model; about 20 x 20 s)

A "lift" is share / library share: 1.0 = the surface matches the library, 2.0 = twice as much as the library has.
Families group spellings: phonk = any genre containing "phonk", funk = containing "funk", gym = "Gym".

Run:  python -m sonomill.mixes.skew_report                  (writes digest\skew-report.md and .json, prints the summary)
      python -m sonomill.mixes.skew_report --box            (also runs the 20 playlist-box prompts)
      python -m sonomill.mixes.skew_report --user u2        (a listener's own view)
Nothing here writes a tag, playlist, mix or Navidrome row.
"""
import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

import sonomill.mixes  # noqa: F401,E402  (puts the app folder, where sonopaths.py lives, on the import path)

FAMILIES = {"phonk": ("phonk",), "funk": ("funk",), "gym": ("gym",)}

# Twenty requests that name no genre. A fair box spreads these over the library; a skewed one keeps answering phonk.
BOX_PROMPTS = [
    "music for a rainy late-night drive",
    "something calm to study to",
    "songs for cooking dinner with friends",
    "a 30-minute morning run",
    "sad songs after a breakup",
    "a sunny beach day",
    "focus music for coding",
    "falling asleep",
    "road trip sing-alongs",
    "a house party that gets louder",
    "Sunday morning coffee",
    "walking home in the snow",
    "feel-good songs for cleaning the house",
    "epic music for a boss fight",
    "chill background music for reading",
    "songs that feel like summer nights",
    "a dinner date",
    "pump-up songs before an exam",
    "nostalgic songs from childhood",
    "slow dance at a wedding",
]


def stem(song):
    """'FULL PLAYLIST V2/abc.mp3', 'abc.mp3' or 'abc' -> 'abc' (same rule as brain.py and freshness.py)."""
    from sonomill.core import songkey   # 17 Dec 2026 (48a): one key rule for every format
    return songkey.of(song)


def families_of(genres):
    low = [str(g).lower() for g in genres or ()]
    return {f for f, keys in FAMILIES.items() if any(k in g for g in low for k in keys)}


def shares(items, genre_of, weight=None):
    """Weighted genre and family shares of a list of song ids.
    items: song ids; genre_of: {id: [genres]}; weight: {id: w} or None (each song counts 1).
    A song with three genres counts fully toward each (shares are 'fraction of songs carrying this genre')."""
    g_tot, f_tot, total = Counter(), Counter(), 0.0
    for sid in items:
        gs = genre_of.get(sid)
        if gs is None:
            continue
        w = 1.0 if weight is None else float(weight.get(sid, 1.0))
        total += w
        for g in {str(x) for x in gs}:
            g_tot[g] += w
        for f in families_of(gs):
            f_tot[f] += w
    if not total:
        return {"n": 0, "genres": {}, "families": {}}
    return {"n": len(items), "genres": {g: v / total for g, v in g_tot.items()},
            "families": {f: f_tot.get(f, 0.0) / total for f in FAMILIES}}


def lift(part, base, key, name):
    b = base[key].get(name, 0.0)
    return round(part[key].get(name, 0.0) / b, 2) if b else None


def library_genres(cache_path):
    """{stem: [genres]} from daily-mixes-cache.json ({rel: [mtime, size, genres]})."""
    raw = json.loads(Path(cache_path).read_text(encoding="utf-8"))
    return {stem(rel): list(v[2] if len(v) > 2 else []) for rel, v in raw.items()}


def plays_since(uid, now, days):
    from sonomill.listening import digest
    db = digest.load_db(uid)
    out = [digest.vid_of(p) for t, p in db["plays"] if now - float(t) <= days * 86400]
    try:
        from sonomill.listening import ytlistens
        out += [sid for t, sid in ytlistens.plays(now, uid=uid) if now - float(t) <= days * 86400]
    except Exception:
        pass
    return out


def mix_lists(state_path, days=0, today=None):
    """{mix name: [song ids]}: today's lists, or (days > 0) every list drawn in the last `days` days from the state's
    30-day history (so a week of mixes is measured, not one lucky or unlucky day)."""
    st = json.loads(Path(state_path).read_text(encoding="utf-8"))
    if not days:
        return {name: [stem(t) for t in m.get("tracks", [])] for name, m in (st.get("mixes") or {}).items()}
    from datetime import date
    today = today or date.today()
    out = {}
    for name, hist in (st.get("history") or {}).items():
        for d, tracks in (hist or {}).items():
            try:
                age = (today - date.fromisoformat(d)).days
            except ValueError:
                continue
            if 0 <= age < days:
                out.setdefault(name, []).extend(stem(t) for t in tracks)
    return out


OPEN_MIXES = ("Daily - Hype", "Daily - Steady", "Daily - Calm", "Daily - Wild Card", "Daily - Radio", "Daily - Discovery")


def nd_stems(ids, con):
    """{Navidrome song id: file name without .mp3} for the ids Navidrome still has. The genre cache is keyed by file name."""
    ids, out = list(dict.fromkeys(ids)), {}
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        rows = con.execute("select id, path from media_file where id in (%s)" % ",".join("?" * len(part)), part)
        out.update({r[0]: stem(r[1]) for r in rows})
    return out


def run_box(uid, log, con=None):
    """16 Dec 2026: the box returns Navidrome song ids. They are turned into file names here, because the genre cache is
    keyed by file name; before, the ids were read as file names and the "box songs" row always showed 0 songs."""
    from sonomill.mixes import playlistbox
    own = con is None
    if own:
        from sonomill.core import ndread
        con = ndread.connect(row_factory=None)
    rows = []
    try:
        for p in BOX_PROMPTS:
            t0 = time.time()
            try:
                res = playlistbox.plan(p, uid, "server", None, log=lambda s: None)
                ids = [s["id"] for s in res["songs"]]
                names = nd_stems(ids, con)
                rows.append({"prompt": p, "genres": res["intent"].get("genres", []), "source": res["intent"].get("source"),
                             "sound": res["intent"].get("sound_descriptions", []),
                             "songs": [names[i] for i in ids if i in names], "took": round(time.time() - t0, 1)})
            except Exception as e:
                rows.append({"prompt": p, "error": "%s: %s" % (type(e).__name__, e), "songs": [], "genres": []})
            log("box %d/%d %s" % (len(rows), len(BOX_PROMPTS), p))
    finally:
        if own:
            con.close()
    return rows


def build(uid=None, now=None, box=False, log=print):
    import sonopaths as sp
    from sonomill.core import users
    now = float(now or time.time())
    genre_of = library_genres(sp.MUSIC / "daily-mixes-cache.json")
    lib = shares(list(genre_of), genre_of)
    report = {"generated": int(now), "uid": uid or users.current(), "library": lib, "surfaces": {}}

    def add(name, part, note=""):
        part = dict(part, note=note,
                    lift={f: lift(part, lib, "families", f) for f in FAMILIES})
        report["surfaces"][name] = part

    for days in (30, 90):
        try:
            add("plays %dd" % days, shares(plays_since(uid, now, days), genre_of), "every play counted")
        except Exception as e:
            report["surfaces"]["plays %dd" % days] = {"error": str(e)}
    try:
        scores = json.loads((users.state_dir(uid) / "brain-scores.json").read_text(encoding="utf-8"))
        w = scores.get("weights", {})
        add("brain odds", shares(list(w), genre_of, w), "share a brain-weighted draw over the whole library gives")
        top = sorted(w, key=lambda k: -w[k])[: max(1, len(w) // 10)]
        add("brain top 10%", shares(top, genre_of), "the songs the brain likes most")
    except Exception as e:
        report["surfaces"]["brain odds"] = {"error": str(e)}
    try:
        legacy = str(sp.MUSIC / "daily-mixes-state.json")
        spath = users.state_path("daily-mixes-state.json", uid, legacy=legacy)
        mixes = mix_lists(spath, days=7)
        named = [t for n, ts in mixes.items() if n not in OPEN_MIXES for t in ts]
        open_ = [t for n, ts in mixes.items() if n in OPEN_MIXES and n != "Daily - Radio" for t in ts]
        add("mixes 7d all", shares(named + open_, genre_of), "%d mixes, last 7 days" % len(mixes))
        add("mixes 7d genre-named", shares(named, genre_of), "mixes named after a genre or tag")
        add("mixes 7d open", shares(open_, genre_of), "Hype, Steady, Calm, Wild Card: no genre asked for")
        if mixes.get("Daily - Radio"):
            add("radio 7d", shares(mixes["Daily - Radio"], genre_of), "Daily - Radio only")
        report["mix_names"] = sorted(mixes)
    except Exception as e:
        report["surfaces"]["mixes all"] = {"error": str(e)}
    if box:
        rows = run_box(uid, log)
        report["box"] = rows
        add("box songs", shares([s for r in rows for s in r["songs"]], genre_of), "20 genre-neutral prompts")
        asked = Counter(g for r in rows for g in r["genres"])
        report["box_intent_genres"] = asked.most_common(25)
        report["box_intent_phonk"] = sum(1 for r in rows if families_of(r["genres"]) & {"phonk", "funk"})
    return report


def render(rep):
    lib = rep["library"]
    out = ["# Genre skew report", "", "User: %s. Library: %d songs. Lift = share / library share (1.0 = fair)." % (rep["uid"], lib["n"]), "",
           "| Surface | Songs | Phonk | Funk | Gym | Note |", "|---|---:|---:|---:|---:|---|",
           "| library | %d | %.1f%% | %.1f%% | %.1f%% | |" % (lib["n"], *(100 * lib["families"][f] for f in FAMILIES))]
    for name, s in rep["surfaces"].items():
        if "error" in s:
            out.append("| %s | - | - | - | - | %s |" % (name, s["error"]))
            continue
        cells = ["%.1f%% (x%s)" % (100 * s["families"].get(f, 0), s["lift"].get(f)) for f in FAMILIES]
        out.append("| %s | %d | %s | %s |" % (name, s["n"], " | ".join(cells), s.get("note", "")))
    out += ["", "## Top genres by surface", ""]
    top_lib = sorted(lib["genres"], key=lambda g: -lib["genres"][g])[:15]
    names = [n for n, s in rep["surfaces"].items() if "error" not in s]
    out.append("| Genre | library | " + " | ".join(names) + " |")
    out.append("|---|---:|" + "---:|" * len(names))
    for g in top_lib:
        out.append("| %s | %.1f%% | %s |" % (g, 100 * lib["genres"][g],
                                            " | ".join("%.1f%%" % (100 * rep["surfaces"][n]["genres"].get(g, 0)) for n in names)))
    if rep.get("box"):
        out += ["", "## Playlist box, 20 genre-neutral prompts", "",
                "Prompts whose recipe asked for a phonk or funk genre: %d of %d." % (rep["box_intent_phonk"], len(rep["box"])), "",
                "| Prompt | Recipe genres | Sound |", "|---|---|---|"]
        for r in rep["box"]:
            out.append("| %s | %s | %s |" % (r["prompt"], ", ".join(r["genres"]) or r.get("error", "-"), " / ".join(r.get("sound", []))))
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--user")
    ap.add_argument("--box", action="store_true", help="also run the 20 playlist-box prompts (needs the local model)")
    ap.add_argument("--out", help="report folder (default: the user's digest folder)")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    from sonomill.core import users
    rep = build(a.user, box=a.box, log=lambda s: print("  ..", s, file=sys.stderr))
    folder = Path(a.out) if a.out else users.state_dir(a.user)
    folder.mkdir(parents=True, exist_ok=True)
    md = render(rep)
    (folder / "skew-report.md").write_text(md, encoding="utf-8")
    (folder / "skew-report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
