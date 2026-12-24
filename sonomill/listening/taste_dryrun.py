#!/usr/bin/env python3
r"""taste_dryrun.py - what the taste layer would change tomorrow, before it is switched on (30 Nov 2026).

Builds tonight's taste profile in memory (nothing saved) and runs today's scoring twice, without and with it:
  * brain scores (recommend.py, the weights that steer the 4 AM Daily mixes): rank agreement, top-of-list overlap, genre mix
    of the top 300, biggest risers and fallers, and how today's Daily mix lists would score
  * Radio / Discovery seeds (radio.pick_seeds)
  * the brain's playlist slate (curator.py, rule names only, no model call)
  * the taste layer's own mixes, and a what-if: a made-up binge of 30 plays yesterday, to show "New in your rotation" appears
Writes only digest\taste-dryrun.md and digest\taste-dryrun.json (this user's state folder). Never a playlist, tag or file.

Run:  python -m sonomill.listening.taste --dry-run      (or python -m sonomill.listening.taste_dryrun)
"""
import sonomill.listening  # noqa: F401,E402  (puts the app folder on the import path)
import json
import time
from collections import Counter

import numpy as np

from sonomill.listening import taste
from taste_layer import Event, run_nightly

TOP = 300
WHAT_IF_PLAYS = 40     # one evening of a new sound: 40 plays of the 10 most typical songs of a genre you hardly play
WHAT_IF_SONGS = 10
WHAT_IF_LIGHT = (60, 15)  # the prototype's bigger "J-pop day" (60 plays of 15 songs), reported too; a looser group of songs
SANE = {"rank_corr_min": 0.6, "genre_shift_max": 0.15, "seed_keep_min": 6}


def _rows():
    from sonomill.discovery import recommend
    return [dict(r) for r in recommend.LAST_ROWS]


def score_lists(now):
    from sonomill.discovery import recommend
    recommend.analyse(now, 20, keep_all=True)
    return _rows()


def ranks(rows):
    order = sorted(rows, key=lambda r: r["score"])
    n = max(1, len(order) - 1)
    return {r["id"]: i / n for i, r in enumerate(order)}


def genre_share(rows, songs, n=TOP):
    top = sorted(rows, key=lambda r: -r["score"])[:n]
    c = Counter(g for r in top for g in (songs.get(r["id"], {}).get("genres") or ["(no genre)"])[:1])
    tot = sum(c.values()) or 1
    return {g: v / tot for g, v in c.items()}


def spearman(a, b):
    common = [k for k in a if k in b]
    if len(common) < 3:
        return 0.0
    x = np.array([a[k] for k in common])
    y = np.array([b[k] for k in common])
    return float(np.corrcoef(x, y)[0, 1])


def todays_mixes(r_old, r_new):
    """How today's Daily mix lists (daily-mixes-state.json) would score under each brain: mean weight 0.45..1.75."""
    try:
        from sonomill.mixes import brain
        state = json.loads(brain.MIX_STATE.read_text(encoding="utf-8"))
    except Exception as e:
        return [], "today's Daily mix lists not readable (%s)" % type(e).__name__
    out = []
    for name, cur in sorted(state.get("mixes", {}).items()):
        ids = [brain._stem(t) for t in cur.get("tracks", [])]
        o = [brain.LOW + brain.SPAN * r_old[i] for i in ids if i in r_old]
        n = [brain.LOW + brain.SPAN * r_new[i] for i in ids if i in r_new]
        if o and n:
            out.append({"mix": name, "songs": len(ids), "old": round(sum(o) / len(o), 3), "new": round(sum(n) / len(n), 3)})
    return out, ""


def what_if_burst(now, prof_state, tracks, extra, events, plays=None, n_songs=10):
    """Add a made-up binge yesterday evening (WHAT_IF_PLAYS full plays of 10 unplayed songs that sound alike) to the real history and
    check that the next morning's run gives that sound a "New in your rotation" mix without taking over."""
    played = {e.track_id for e in events}
    ids, index, M = extra["ids"], extra["index"], extra["matrix"]
    cand = [t for t in tracks if t not in played and t in index]
    if len(cand) < 40:
        return {"ran": False, "why": "not enough unplayed songs with vectors"}
    # Like the prototype's "J-pop day": a genre the user hardly plays, its 10 most typical songs (the ones that sound most
    # like the rest of that genre), played over one evening.
    play_genre = Counter(g for e in events if e.track_id in tracks for g in (tracks[e.track_id].tags or ())[:1])
    total = sum(play_genre.values()) or 1
    by_genre = {}
    for t in cand:
        g = (tracks[t].tags or ("",))[0]
        if g and play_genre.get(g, 0) / total < 0.02:
            by_genre.setdefault(g, []).append(t)
    best = None
    for g, ts in by_genre.items():
        if len(ts) < n_songs:
            continue
        sub = np.asarray([M[index[t]] for t in ts], dtype=np.float32)
        cen = sub.mean(0)
        cen /= np.linalg.norm(cen) + 1e-9
        order = np.argsort(-(sub @ cen))[:n_songs]
        grp = sub[order]
        tight = float(((grp @ grp.T).sum() - n_songs) / (n_songs * (n_songs - 1)))
        if best is None or tight > best[0]:
            best = (tight, g, [ts[j] for j in order])
    if best is None:
        return {"ran": False, "why": "no genre you hardly play has 10 unplayed songs with vectors"}
    spread, genre, group = best
    start = now - 20 * 3600
    plays = plays or WHAT_IF_PLAYS
    fake = [Event(group[k % len(group)], start + k * 240, "play") for k in range(plays)]
    _g, cfg, _p = taste.settings()
    r = run_nightly(list(events) + fake, tracks, now, prof_state, cfg)
    labels = taste.cluster_labels(r.assign, tracks)
    cid = Counter(r.assign.get(t) for t in group).most_common(1)[0][0]
    c = next((x for x in r.clusters if x.cluster_id == cid), None)
    rot = [m for m in r.mixes if m.kind == "rotation"]
    top = r.clusters[0] if r.clusters else None
    return {"ran": True, "plays": plays, "n_songs": len(group), "genre": genre, "group_mean_sim": round(spread, 3), "group_clusters": len({r.assign.get(t) for t in group}), "songs": [tracks[t].artist + " - " + tracks[t].title for t in group[:5]],
            "cluster_label": labels.get(cid, cid), "short_share": c.short_share if c else 0, "long_share": c.long_share if c else 0,
            "blended": c.blended if c else 0, "burst": bool(c and c.is_burst), "reasons": c.burst_reasons if c else [],
            "rotation_mix": bool(rot and rot[0].cluster_id == cid),
            "rotation_tracks": len(rot[0].tracks) if rot else 0,
            "rotation_new": sum(not t.familiar for t in rot[0].tracks) if rot else 0,
            "top_cluster": labels.get(top.cluster_id, top.label) if top else "", "top_blended": top.blended if top else 0}


def slate(now):
    from sonomill.discovery import curator
    try:
        doc = curator.build(now=now, use_llm=False)
        return [{"name": c["name"], "type": c["type"], "songs": len(c["song_rows"])} for c in doc["slate"]], ""
    except Exception as e:
        return [], "%s: %s" % (type(e).__name__, e)


def pct(x):
    return "%.1f%%" % (100 * x)


def main():
    from sonomill.listening import digest
    from sonomill.mixes import radio
    from sonomill.core import users
    t0 = time.time()
    now = time.time()
    prof, new_state, tracks, extra = taste.build(now)
    songs = extra["songs"]
    events, _tr, _counts, _x = taste.collect(now)      # same inputs again for the what-if (cheap; ndread snapshot reused)

    taste.set_override(False)
    try:
        rows_old = score_lists(now)
        seeds_old, _r, _d = radio.pick_seeds(radio.read_plays(), now)
        slate_old, slate_old_err = slate(now)
        taste.set_override(prof)
        rows_new = score_lists(now)
        seeds_new, _r, _d = radio.pick_seeds(radio.read_plays(), now)
        slate_new, slate_new_err = slate(now)
    finally:
        taste.set_override(None)

    r_old, r_new = ranks(rows_old), ranks(rows_new)
    corr = spearman(r_old, r_new)
    top_old = [r["id"] for r in sorted(rows_old, key=lambda r: -r["score"])[:100]]
    top_new = [r["id"] for r in sorted(rows_new, key=lambda r: -r["score"])[:100]]
    overlap100 = len(set(top_old) & set(top_new)) / 100.0
    g_old, g_new = genre_share(rows_old, songs), genre_share(rows_new, songs)
    genres = sorted(set(g_old) | set(g_new), key=lambda g: -(g_new.get(g, 0) + g_old.get(g, 0)))[:10]
    shift = max((abs(g_new.get(g, 0) - g_old.get(g, 0)) for g in genres), default=0.0)
    moves = sorted(((r_new[k] - r_old[k], k) for k in r_old if k in r_new), reverse=True)
    mixes_today, mix_note = todays_mixes(r_old, r_new)
    seed_keep = len({s for s, _ in seeds_old} & {s for s, _ in seeds_new})
    what_if = what_if_burst(now, new_state, tracks, extra, events, WHAT_IF_PLAYS, WHAT_IF_SONGS)
    what_if_light = what_if_burst(now, new_state, tracks, extra, events, *WHAT_IF_LIGHT)

    def name(sid):
        s = songs.get(sid, {})
        return "%s - %s" % (digest.short(s.get("artist", ""), 28), digest.short(s.get("title", sid), 40))

    checks = [
        ("brain scores keep their overall order (rank correlation %.2f, need >= %.2f)" % (corr, SANE["rank_corr_min"]),
         corr >= SANE["rank_corr_min"]),
        ("no genre's share of the top %d moves more than %s (largest move %s)" % (TOP, pct(SANE["genre_shift_max"]), pct(shift)),
         shift <= SANE["genre_shift_max"]),
        ("Radio keeps most of its seeds (%d of %d kept, need %d)" % (seed_keep, len(seeds_old), SANE["seed_keep_min"]),
         seed_keep >= min(SANE["seed_keep_min"], len(seeds_old))),
        ("the taste layer made at least one mix (%d)" % len(prof["mixes"]), len(prof["mixes"]) > 0),
        ("every taste mix has 15+ songs", all(len(m["tracks"]) >= 15 for m in prof["mixes"])),
        ("what-if binge (%d plays) gets a New in your rotation mix" % WHAT_IF_PLAYS, bool(what_if.get("rotation_mix"))),
        ("what-if binge stays below the long-term favourite (%s vs top cluster %s)" % (
            pct(what_if.get("blended", 0)), pct(what_if.get("top_blended", 0))),
         what_if.get("ran") and what_if.get("blended", 1) < what_if.get("top_blended", 0)),
    ]
    sane = all(ok for _m, ok in checks)

    L = ["# Taste layer dry run", "",
         "Built %s for %s in %.0f s. **Nothing was switched on or saved**: this compares the lists Sonomill would make tomorrow "
         "with the taste layer against the lists it makes today without it." % (
             time.strftime("%a %d %b %Y, %H:%M", time.localtime(now)), users.current(), time.time() - t0), "",
         "## Verdict: %s" % ("looks sane" if sane else "needs a look before switching on"), ""]
    L += ["- %s %s" % ("PASS" if ok else "FAIL", m) for m, ok in checks]
    L += ["", "## Brain scores (they steer the 4 AM Daily mixes)", "",
          "Rank correlation %.2f; %d of today's top 100 stay in the top 100." % (corr, round(overlap100 * 100)), "",
          "| Genre (first tag) | Share of top %d today | Tomorrow |" % TOP, "| --- | --- | --- |"]
    L += ["| %s | %s | %s |" % (g, pct(g_old.get(g, 0)), pct(g_new.get(g, 0))) for g in genres]
    L += ["", "Biggest risers: " + "; ".join("%s (+%d places in 100)" % (name(k), round(100 * d)) for d, k in moves[:6]),
          "", "Biggest fallers: " + "; ".join("%s (%d)" % (name(k), round(100 * d)) for d, k in moves[::-1][:6]), ""]
    if mixes_today:
        L += ["How today's Daily mix lists would score (mean brain weight; a random draw is about 1.10):", "",
              "| Mix | Songs | Today | Tomorrow |", "| --- | --- | --- | --- |"]
        L += ["| %s | %d | %.3f | %.3f |" % (m["mix"], m["songs"], m["old"], m["new"]) for m in mixes_today]
    elif mix_note:
        L.append(mix_note)
    L += ["", "## Radio and Discovery seeds", "", "%d of %d seeds stay." % (seed_keep, len(seeds_old)), "",
          "| # | Today | Tomorrow |", "| --- | --- | --- |"]
    for i in range(max(len(seeds_old), len(seeds_new))):
        a = name(seeds_old[i][0]) if i < len(seeds_old) else ""
        b = name(seeds_new[i][0]) if i < len(seeds_new) else ""
        L.append("| %d | %s | %s |" % (i + 1, a, b))
    L += ["", "## The brain's playlist slate (rule names)", ""]
    if slate_old_err or slate_new_err:
        L.append("Slate not built: %s" % (slate_old_err or slate_new_err))
    else:
        L += ["Today: " + ", ".join("%s (%d)" % (c["name"], c["songs"]) for c in slate_old),
              "", "Tomorrow: " + ", ".join("%s (%d)" % (c["name"], c["songs"]) for c in slate_new)]
    L += ["", "## The taste layer's own view", ""]
    L += taste.render(prof, "Taste profile").splitlines()[2:]
    L += ["", "Sample songs per mix:", ""]
    for m in prof["mixes"]:
        L.append("- **%s**: %s" % (m["name"], "; ".join(name(t) for t, _f in m["tracks"][:6])))
    L += ["", "## What if you binged a new sound yesterday?", ""]
    for w in (what_if, what_if_light):
        if not w.get("ran"):
            L.append("Not run: %s" % w.get("why"))
            continue
        L += ["Made-up test: %d plays of the %d most typical unplayed %s songs (a genre you hardly play; %s ...), added to your "
              "real history as one evening yesterday." % (w["plays"], w["n_songs"], w["genre"], "; ".join(w["songs"][:3])),
              "", "They land in the %s cluster (%d clusters in all for the %d songs): %s of the last few days, %s long-term, %s "
              "blended; burst: %s (%s). New in your rotation mix: %s (%d songs, %d you have not played). Your top cluster stays "
              "%s at %s." % (
                  w["cluster_label"], w["group_clusters"], w["n_songs"], pct(w["short_share"]), pct(w["long_share"]),
                  pct(w["blended"]), "yes" if w["burst"] else "no", "; ".join(w["reasons"]),
                  "yes" if w["rotation_mix"] else "no", w["rotation_tracks"], w["rotation_new"],
                  w["top_cluster"], pct(w["top_blended"])), ""]
    out = users.state_dir()
    digest.atomic_write(out / "taste-dryrun.md", "\n".join(L) + "\n")
    digest.atomic_write(out / "taste-dryrun.json", json.dumps({
        "generated": int(now), "sane": sane, "checks": [[m, ok] for m, ok in checks], "rank_corr": corr,
        "top100_overlap": overlap100, "genre_top_old": g_old, "genre_top_new": g_new, "mixes_today": mixes_today,
        "seeds_old": seeds_old, "seeds_new": seeds_new, "slate_old": slate_old, "slate_new": slate_new,
        "what_if": what_if, "what_if_light": what_if_light, "taste_mixes": [{"name": m["name"], "songs": len(m["tracks"])} for m in prof["mixes"]],
    }, ensure_ascii=False, indent=1) + "\n")
    print("taste dry run: %s; wrote %s" % ("looks sane" if sane else "NEEDS A LOOK", out / "taste-dryrun.md"))
    for m, ok in checks:
        print("  %s %s" % ("PASS" if ok else "FAIL", m))
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr) if (sys := __import__("sys")) else ():
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    sys.exit(main())
