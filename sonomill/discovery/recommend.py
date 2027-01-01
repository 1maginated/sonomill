#!/usr/bin/env python3
r"""recommend.py - read-only, evidence-led music recommendations.

This is the first executable recommendation pass for the library "brain".  It reads a copy of
Navidrome's database, the existing listening/skip logs, metadata and local CLAP+MERT vectors, then writes
only a human-reviewable report and JSON under C:\navidrome\digest\.  It never writes a music file, tag,
playlist, Navidrome database row, scheduled task, or network request.

The report intentionally proposes rather than applies.  A completed play, replay and recent listening are
positive evidence; a repeat quick skip is negative evidence.  One skip is deliberately weak because it can
mean an interruption.  The mix has three lanes: familiar current taste, unplayed library matches and small,
labelled exploration.  Before any playlist is created, the owner reviews several reports and can correct the
weights or say more/less like a recommendation.

Run: python -m sonomill.discovery.recommend
     python -m sonomill.discovery.recommend --count 24 --no-write
"""
import argparse
import json
import math
import os
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

import sonomill.discovery  # noqa: F401,E402  (puts the app folder on the import path)
HERE = sonomill.discovery.app_folder()

from sonomill.listening import digest
from sonomill.discovery import similar
from sonomill.listening import skipdata


from sonomill.core import users as _users   # multi-user slice 3: per-user state; the owner's paths are unchanged (users.state_dir)
OUT = _users.state_dir()
REPORT = OUT / "recommendation-dry-run.md"
DATA = OUT / "recommendation-dry-run.json"
# 14 Dec 2026: the owner's MyAnimeList theme bonus was removed (owner's decision). Taste connectors like it may come back as
# opt-in sources any listener can connect (docs/ROADMAP.md, item 42).
TZ = digest.TZ
RECENT_DAYS = 14
RECENT_HALF_LIFE = 3.0
LONG_HALF_LIFE = 60.0
EXCLUDE_RECENT_DAYS = 3
SEED_LIMIT = 20
MAX_ARTIST = 2
SIMILARITY_CEILING = 0.94
STAR_SEEDS = os.environ.get("REC_STAR_SEEDS", "1") != "0"      # starred songs stay as small lasting seeds (14 Nov 2026)
RATING_RULES = os.environ.get("REC_RATING_RULES", "1") != "0"  # 1 star = never recommended, 2 stars = weaker (14 Nov 2026)
LAST_ROWS = []   # every scored song from the latest analyse(); brain.py reads it (31 Oct 2026)



class NoHistoryYet(RuntimeError):
    """30 Nov 2026 (packaging): a new install has no plays yet. brain.py and curator.py exit 3 on it ("not ready"), which the
    built-in scheduler accepts for those steps, so a new install's nightly job is not red until the first songs are played."""


class NoSoundData(NoHistoryYet):
    """23 Dec 2026: no song (or too few) has sound vectors (sonomill/core/sounddata.py), which a new install makes once asked. The same
    "not ready" as above: without it the nightly job failed every night from the first play on."""


def clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def song_name(song, n=78):
    return digest.short(song["title"], n)


def markdown_cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ")


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def library_freshness(song):
    """A gentle boost for new additions, never a penalty for older music (same curve as freshness.py)."""
    pos = song.get("pos")
    newness = 0.75 if pos is None else 0.60 + 0.40 * 0.5 ** (float(pos) * 2292 / 600.0)
    return clamp((newness - 0.60) / 0.40), newness


def weighted_plays(plays, now, days, half_life):
    """Recent listening strength per song.  Plays older than `days` do not participate."""
    out = defaultdict(float)
    for t, sid in plays:
        age = max(0.0, (now - t) / 86400.0)
        if age <= days:
            out[sid] += 0.5 ** (age / half_life)
    return out


def build_skip_evidence(db, nd2vid, plays, now):
    """Same event classification as digest.py and the daily mixes: {id: (completed, skipped)}."""
    rows = skipdata.read_starts(digest.NOWPLAYING, skipdata.API_STARTS, plugin_path=skipdata.PLUGIN_STARTS, stream_users=skipdata._stream_users())   # 20 Nov 2026: plus the getNowPlaying poll
    mine = _users.feed_filter()                 # 1 Jan 2027: everyone's starts were judged against this listener's plays
    rows = [r for r in rows if mine(r)]
    if not rows:
        return {}, {"starts": 0, "completed": 0, "skipped": 0}
    library = [(nd2vid[mid], title, artist, duration)
               for mid, _path, title, artist, duration, _lyrics in db["songs"] if mid in nd2vid]
    cand, durations, by_song = skipdata.lookups(library, plays)
    events, counts = skipdata.classify(skipdata.mark_faults(rows, skipdata.player_faults()), cand, durations, by_song, now)
    evidence = defaultdict(lambda: [0, 0])
    for event in events:
        if event["outcome"] == "completed":
            evidence[event["id"]][0] += 1
        elif event["outcome"] == "skipped":
            evidence[event["id"]][1] += 1
    return dict(evidence), {k: counts[k] for k in ("starts", "completed", "skipped")}


def vector_data():
    weights, note = similar.pick_models("auto", 0.5)
    ids, mats = similar.build(list(weights))
    if not ids:
        raise NoSoundData("no song has sound data yet, and these lists are built from it")
    # Concatenation with square-root weights makes a dot product equal the weighted sum of the individual
    # model cosine similarities, even though CLAP and MERT have different dimensions.
    blend = np.hstack([math.sqrt(weight) * mats[model] for model, weight in weights.items()]).astype(np.float32)
    # Normalising makes its cosine readable again after concatenation.
    blend /= np.linalg.norm(blend, axis=1, keepdims=True) + 1e-9
    return ids, {sid: n for n, sid in enumerate(ids)}, blend, weights, note


def cluster_data(plays, songs, now):
    capped = digest.cap_plays(plays, digest.Z_CAP)
    summary, membership = digest.sec_clusters(plays, songs, 12, now, capped)
    if not membership:
        from sonomill.mixes import brain
        # 24 Dec 2026 (roadmap 85): sound data that is still being made is "not ready"; losing it after a build is an error
        raise (RuntimeError if brain._songs_before() else NoSoundData)(summary.get("error", "could not derive sound clusters"))
    ids, labels = membership
    by_song = {sid: "C%d" % (int(labels[i]) + 1) for i, sid in enumerate(ids)}
    details = {row["cluster"]: row for row in summary["clusters"]}
    return by_song, details


def lifts(plays, songs, cluster_of, now):
    """Conservative long-term/current preference lifts, measured against library availability."""
    current = weighted_plays(plays, now, RECENT_DAYS, RECENT_HALF_LIFE)
    long = weighted_plays(plays, now, 180, LONG_HALF_LIFE)
    members = Counter(cluster_of.values())
    genre_members = Counter(g for song in songs.values() for g in (song["genres"] or ["(no genre)"]))
    cluster_current, cluster_long = Counter(), Counter()
    genre_current, genre_long = Counter(), Counter()
    daypart_cluster = defaultdict(float)
    hour = datetime.fromtimestamp(now, TZ).hour
    part = next(name for name, lo, hi in digest.DAYPARTS if lo <= hour < hi)
    for t, sid in plays:
        if sid not in songs:
            continue
        age = max(0.0, (now - t) / 86400.0)
        c = cluster_of.get(sid)
        if c:
            if age <= 180:
                cluster_long[c] += 0.5 ** (age / LONG_HALF_LIFE)
            if age <= RECENT_DAYS:
                cluster_current[c] += 0.5 ** (age / RECENT_HALF_LIFE)
        for g in (songs[sid]["genres"] or ["(no genre)"]):
            if age <= 180:
                genre_long[g] += 0.5 ** (age / LONG_HALF_LIFE)
            if age <= RECENT_DAYS:
                genre_current[g] += 0.5 ** (age / RECENT_HALF_LIFE)
    # The exact current daypart gets a modest, not decisive, boost.  It needs enough observations first.
    for t, sid in plays:
        if sid not in songs or cluster_of.get(sid) is None:
            continue
        if datetime.fromtimestamp(t, TZ).hour in range(
                next(lo for name, lo, hi in digest.DAYPARTS if name == part),
                next(hi for name, lo, hi in digest.DAYPARTS if name == part)):
            daypart_cluster[cluster_of[sid]] += 1

    def ratio(counts, library_counts, total_weight, total_library):
        out = {}
        for key, n in library_counts.items():
            base = n / max(total_library, 1)
            observed = counts.get(key, 0.0) / max(total_weight, 1e-9)
            # Shrink the noisy small-history estimate towards neutral.
            out[key] = clamp(0.50 + 0.50 * (observed / max(base, 1e-9)), 0.35, 1.55)
        return out

    c_long = ratio(cluster_long, members, sum(long.values()), len(cluster_of))
    c_recent = ratio(cluster_current, members, sum(current.values()), len(cluster_of))
    g_long = ratio(genre_long, genre_members, sum(long.values()), len(songs))
    g_recent = ratio(genre_current, genre_members, sum(current.values()), len(songs))
    c_pref = {key: clamp(0.55 * c_long.get(key, 1.0) + 0.45 * c_recent.get(key, 1.0), 0.35, 1.55)
              for key in members}
    g_pref = {key: clamp(0.60 * g_long.get(key, 1.0) + 0.40 * g_recent.get(key, 1.0), 0.35, 1.55)
              for key in genre_members}
    observed_part = sum(daypart_cluster.values())
    all_part = sum(1 for t, _ in plays if next(name for name, lo, hi in digest.DAYPARTS if lo <= datetime.fromtimestamp(t, TZ).hour < hi) == part)
    c_context = ratio(daypart_cluster, members, observed_part, len(cluster_of)) if all_part >= 12 else {key: 1.0 for key in members}
    # Context should nudge selection only; 1.0 stays neutral.
    c_context = {key: clamp(0.8 + 0.2 * val, 0.8, 1.2) for key, val in c_context.items()}
    return current, c_pref, g_pref, c_context, part


def choose(rows, count, chosen, index, matrix, max_cluster):
    """Diversity filter: artist/cluster caps and no almost-identical neighbour pairs."""
    artist_count = Counter(r["artist"] or "(unknown)" for r in chosen)
    cluster_count = Counter(r["cluster"] for r in chosen)
    selected = []
    chosen_idx = [index[r["id"]] for r in chosen if r["id"] in index]
    for row in rows:
        if len(selected) >= count:
            break
        if artist_count[row["artist"] or "(unknown)"] >= MAX_ARTIST:
            continue
        if cluster_count[row["cluster"]] >= max_cluster:
            continue
        k = index[row["id"]]
        if chosen_idx and float(np.max(matrix[k] @ matrix[chosen_idx].T)) >= SIMILARITY_CEILING:
            continue
        selected.append(row)
        chosen_idx.append(k)
        artist_count[row["artist"] or "(unknown)"] += 1
        cluster_count[row["cluster"]] += 1
    return selected


def analyse(now, count, keep_all=False, uid=None):
    db = digest.load_db(uid)   # uid: users.py (None = the owner), multi-user slice 2
    songs, nd2vid = digest.build_songs(db)
    # db["plays"] holds media-file paths, while nd2vid is keyed by Navidrome media ids.
    server_plays = [(float(t), digest.vid_of(path)) for t, path in db["plays"]]
    server_plays = [(t, sid) for t, sid in server_plays if sid in songs]
    youtube_plays = []
    try:  # personal YouTube listens matched by video id or unambiguous title/artist
        from sonomill.listening import ytlistens
        youtube_plays = [(float(t), sid) for t, sid in ytlistens.plays(now, uid=uid) if sid in songs]
    except Exception:
        pass
    mix_plays = []
    try:  # 22 Dec 2026 (roadmap 48i step 3): the songs heard inside the video mixes this listener played
        from sonomill.listening import mixsongs
        mix_plays = [(float(t), sid) for t, sid in mixsongs.plays(now, uid=uid) if sid in songs]
    except Exception:
        pass
    taste_plays = server_plays + youtube_plays + mix_plays
    if not taste_plays:
        raise NoHistoryYet("no matched Navidrome or YouTube listening history exists yet")
    annotations = {nd2vid[mid]: {"plays": int(pc or 0), "starred": bool(st), "rating": int(rate or 0)}
                   for mid, pc, st, rate in db["ann"] if mid in nd2vid}
    # 11 Dec 2026 (versions linked to originals, songid.py): a starred slowed, sped-up or nightcore version also stars its
    # original here, and the lanes hold one version of a song. No songid data = exactly the old behaviour.
    families, carried = {}, set()
    try:
        from sonomill.tags import songid
        families = songid.family_map(uid)
        starred = {sid for sid, a in annotations.items() if a["starred"]}
        carried = songid.carry_likes(starred, songid.original_map(uid)) - starred
        for sid in carried:
            annotations.setdefault(sid, {"plays": 0, "starred": False, "rating": 0})["starred"] = True
    except Exception:
        families, carried = {}, set()
    ids, index, matrix, vector_weights, vector_note = vector_data()      # first: it says "not ready" when there are none
    cluster_of, cluster_info = cluster_data(taste_plays, songs, now)
    current, cluster_pref, genre_pref, context_pref, daypart = lifts(taste_plays, songs, cluster_of, now)
    # 30 Nov 2026 (section B, taste.py): while the taste layer is on and its profile is fresh, each song's cluster preference
    # is blended with how well it fits the user's short+long taste clusters. Off, missing or stale = exactly the old scoring.
    taste_fit, taste_best, taste_info = {}, {}, {"used": False}
    try:
        from sonomill.listening import taste
        tprof = taste.profile(uid)
        if tprof:
            taste_w = float(taste.settings()[0]["recommend_weight"])
            taste_fit, taste_best = taste.fit_scores(tprof, ids, matrix)
            taste_label = {c["cluster_id"]: (c["label"], c["blended"], c.get("rotation_slot")) for c in tprof.get("clusters", [])}
            taste_info = {"used": bool(taste_fit), "weight": taste_w, "as_of": tprof.get("as_of"),
                          "clusters": len(tprof.get("clusters", [])),
                          "rotation": [m["label"] for m in tprof.get("mixes", []) if m.get("kind") == "rotation"]}
    except Exception as e:
        taste_info = {"used": False, "error": "%s: %s" % (type(e).__name__, e)}
    # Skip classification stays tied to Navidrome starts/scrobbles; YouTube's receiver stores completed listens only.
    skip_events, skip_counts = build_skip_evidence(db, nd2vid, server_plays, now)
    dislike = skipdata.dislikes(now, uid=uid)
    total_plays = Counter(sid for _t, sid in taste_plays)
    recent_ids = {sid for t, sid in taste_plays if now - t <= EXCLUDE_RECENT_DAYS * 86400}
    gap_info = {"plays": 0, "songs": 0}
    try:  # plays from the days the server was off (gapplays.py): seeds, recent exclusion and novelty only, not genre/cluster/daypart stats
        from sonomill.listening import gapplays
        gp = [(t, sid) for t, sid in gapplays.plays(now, uid=uid) if sid in songs]
        for sid, w in weighted_plays(gp, now, RECENT_DAYS, RECENT_HALF_LIFE).items():
            current[sid] += w
        total_plays.update(sid for _t, sid in gp)
        recent_ids |= {sid for t, sid in gp if now - t <= EXCLUDE_RECENT_DAYS * 86400}
        gap_info = {"plays": len(gp), "songs": len({sid for _t, sid in gp})}
    except Exception:
        pass
    artist_outcomes = defaultdict(lambda: [0, 0])
    for sid, (completed, skipped) in skip_events.items():
        if sid in songs:
            artist_outcomes[songs[sid]["artist"]][0] += completed
            artist_outcomes[songs[sid]["artist"]][1] += skipped

    seeds = [(sid, strength) for sid, strength in sorted(current.items(), key=lambda kv: -kv[1])
             if sid in index and dislike.get(sid, 0.0) < 1.0][:SEED_LIMIT]
    if STAR_SEEDS and seeds:
        have = {sid for sid, _w in seeds}
        top_w = max(w for _sid, w in seeds)
        stars = sorted((sid for sid, a in annotations.items() if a["starred"] and sid in index and sid not in have and dislike.get(sid, 0.0) < 1.0),
                       key=lambda sid: -annotations[sid]["plays"])[:8]
        seeds += [(sid, 0.15 * top_w) for sid in stars]
    if not seeds:
        raise RuntimeError("no recent played songs have vectors")
    seed_idx = np.array([index[sid] for sid, _strength in seeds])
    seed_strength = np.array([strength for _sid, strength in seeds], dtype=np.float32)
    seed_strength /= seed_strength.sum()
    negative = [(sid, min(net, 1.0)) for sid, net in skipdata.top(10, skipdata.NEG_MIN, uid=uid) if sid in index]
    negative_idx = np.array([index[sid] for sid, _weight in negative])
    negative_weight = np.array([weight for _sid, weight in negative], dtype=np.float32)
    if len(negative_weight):
        negative_weight /= negative_weight.sum()
    nearest_seed = {}
    affinity = {}
    negative_affinity = {}
    for sid, k in index.items():
        values = matrix[k] @ matrix[seed_idx].T
        j = int(np.argmax(values))
        nearest_seed[sid] = seeds[j][0]
        # A weighted mean stops one accidental neighbour from deciding the entire recommendation.
        affinity[sid] = clamp((float(values @ seed_strength) + 1.0) / 2.0)
        if len(negative):
            negative_affinity[sid] = max(0.0, float(matrix[k] @ matrix[negative_idx].T @ negative_weight))
        else:
            negative_affinity[sid] = 0.0

    # 9 Dec 2026 (roadmap 16, sonomill/lyrics/similarity.py): blend in "the words are about what you played" for songs with lyrics vectors.
    # Weight 0 or switch off (the defaults) = exactly the sound affinity, so nothing changes until it is turned on.
    lyrics_info = {"used": False}
    try:
        from sonomill.lyrics import similarity as lyrics_signal
        affinity, lyrics_info = lyrics_signal.apply(affinity, seeds)
    except Exception as e:
        lyrics_info = {"used": False, "error": "%s: %s" % (type(e).__name__, e)}

    # 15 Dec 2026 (roadmap 42a): opt-in taste sources the listener connected (taste_sources.py, Last.fm first). Their part of a
    # song's score is capped at the listener's level (10% "a little", 20% "more"); nothing when none is connected.
    taste_src, taste_share = {}, 0.0
    try:
        from sonomill.listening import taste_sources
        taste_share = taste_sources.cap(uid or _users.current())
        if taste_share:
            taste_src = taste_sources.signals(uid or _users.current(), songs, server_plays)
    except Exception as e:
        print("Taste sources not used (%s: %s)" % (type(e).__name__, e))

    rows, excluded = [], Counter()
    for sid, song in songs.items():
        if sid not in index or sid not in cluster_of:
            excluded["no vector or cluster"] += 1
            continue
        if sid in recent_ids and not keep_all:   # keep_all (brain.py) scores recently played songs too
            excluded["played in last 3 days"] += 1
            continue
        net = dislike.get(sid, 0.0)
        if RATING_RULES and annotations.get(sid, {}).get("rating", 0) == 1 and not keep_all:
            excluded["rated 1 star"] += 1
            continue
        if net >= 2.0 and not keep_all:
            excluded["strong repeat-skip signal"] += 1
            continue
        artist_completed, artist_skipped = artist_outcomes[song["artist"]]
        artist_judged = artist_completed + artist_skipped
        artist_hard_skip = artist_judged >= 3 and artist_skipped / artist_judged >= 0.75
        if artist_hard_skip and not keep_all:
            excluded["artist repeatedly skipped"] += 1
            continue
        cluster = cluster_of[sid]
        gp = [genre_pref.get(g, 1.0) for g in (song["genres"] or ["(no genre)"])]
        genre_score = sum(gp) / len(gp)
        fresh_score, fresh_weight = library_freshness(song)
        nplay = total_plays.get(sid, 0)
        novelty = 1.0 if not nplay else 0.62 if nplay == 1 else 0.34 if nplay <= 3 else 0.15
        replay = clamp(math.log1p(nplay) / math.log(8), 0.0, 1.0)
        star = annotations.get(sid, {}).get("starred", False)
        rated = annotations.get(sid, {}).get("rating", 0)
        explicit = 0.15 if star else 0.08 * max(0, rated - 2)
        pref = clamp(cluster_pref.get(cluster, 1.0) / 1.55)
        if taste_fit:
            pref = (1.0 - taste_w) * pref + taste_w * taste_fit.get(sid, 0.0)
        genre_component = clamp(genre_score / 1.55)
        context_component = clamp(context_pref.get(cluster, 1.0) / 1.2)
        # Familiarity is deliberately small: the goal is recommendation, not a Top 100 clone.
        score = (0.38 * affinity[sid] + 0.22 * pref + 0.15 * genre_component +
                 0.15 * novelty + 0.05 * context_component + 0.05 * replay + explicit +
                 0.05 * fresh_score)
        # Negative seeds make close neighbours less likely.  This is capped at a nudge, not a hard genre ban.
        score -= 0.12 * negative_affinity[sid]
        if RATING_RULES and rated in (1, 2):
            score *= 0.4 if rated == 1 else 0.7
        score *= max(skipdata.FACTOR_FLOOR, 0.5 ** net) if net else 1.0
        if keep_all and artist_hard_skip:   # brain.py: a repeatedly skipped artist sinks to the bottom instead of being left out
            score *= 0.5
        src_strength, src_why = taste_src.get(sid, (0.0, ""))
        if src_strength:
            score = taste_sources.boost(score, src_strength, taste_share)
        completed, skipped = skip_events.get(sid, (0, 0))
        seed = nearest_seed[sid]
        preferred_genres = sorted((song["genres"] or ["(no genre)"]), key=lambda g: -genre_pref.get(g, 1.0))[:2]
        reasons = []
        reasons.append("unplayed library match" if not nplay else "%d earlier completed play%s" % (nplay, "s" if nplay != 1 else ""))
        reasons.append("sounds close to %s" % song_name(songs[seed], 42))
        if cluster_pref.get(cluster, 1.0) >= 1.08:
            reasons.append("%s is currently favoured" % cluster)
        if taste_fit.get(sid, 0.0) >= 0.6 and taste_best.get(sid) in taste_label:
            tl, tb, trot = taste_label[taste_best[sid]]
            reasons.append(("new in your rotation: %s" if trot else "fits your taste: %s (%.0f%%)") % ((tl,) if trot else (tl, 100 * tb)))
        if preferred_genres and genre_pref.get(preferred_genres[0], 1.0) >= 1.08:
            reasons.append("%s has positive listening lift" % preferred_genres[0])
        if src_strength and src_why:
            reasons.append(src_why)
        if fresh_score >= 0.80:
            reasons.append("recent library addition")
        if net > 0:
            reasons.append("skip caution %.2f" % net)
        rows.append({
            "id": sid, "title": song_name(song), "artist": digest.short(song["artist"], 42),
            "genres": song["genres"], "cluster": cluster, "score": round(score, 4),
            "affinity": round(affinity[sid], 4), "plays": nplay, "completed": completed, "skipped": skipped,
            "skip_penalty": round(net, 3), "negative_affinity": round(negative_affinity[sid], 4),
            "freshness": round(fresh_weight, 4),
            "unplayed": not nplay, "seed": seed,
            "taste_fit": round(taste_fit.get(sid, 0.0), 4),
            "feat": {"pref": round(pref, 4), "genre": round(genre_component, 4), "novelty": novelty, "replay": round(replay, 4), "context": round(context_component, 4), "explicit": round(explicit, 4), "fresh": round(fresh_score, 4)},
            "reasons": reasons,
        })
    rows.sort(key=lambda row: -row["score"])
    LAST_ROWS[:] = rows
    # Kept disjoint.  The overall share is intentionally mostly discovery, with a small labelled edge lane.
    familiar_n = max(6, round(count * 0.50))
    hidden_n = max(4, round(count * 0.35))
    explore_n = max(2, count - familiar_n - hidden_n)
    picks = rows
    if families:   # rows are best first, so each song keeps its best-scored version
        from sonomill.tags import songid
        picks = songid.one_per_family(rows, families, key=lambda r: r["id"])
    familiar = choose(picks, familiar_n, [], index, matrix, max(3, familiar_n // 2))
    used = {r["id"] for r in familiar}
    # An unplayed version of a song you already play is not hidden in your library (as in curator.py since 20 Nov 2026).
    hidden_pool = [r for r in picks if r["unplayed"] and r["id"] not in used
                   and not any(total_plays.get(m, 0) for m in (families.get(r["id"]) or (0, 0, []))[2])]
    hidden = choose(hidden_pool, hidden_n, familiar, index, matrix, max(3, hidden_n // 2))
    used.update(r["id"] for r in hidden)
    # Explore only slightly outside the strongest clusters, but retain a clear audio connection to recent taste.
    edge_pool = [r for r in picks if r["id"] not in used and r["affinity"] >= 0.53 and
                 cluster_pref.get(r["cluster"], 1.0) <= 1.05]
    exploration = choose(edge_pool, explore_n, familiar + hidden, index, matrix, max(2, explore_n))
    # A small library can exhaust a lane after diversity filtering; fill from the best remaining eligible rows.
    all_selected = familiar + hidden + exploration
    if len(all_selected) < count:
        fill = choose([r for r in picks if r["id"] not in {x["id"] for x in all_selected}],
                      count - len(all_selected), all_selected, index, matrix, max(3, count // 2))
        exploration += fill

    history = digest.sec_history(taste_plays, now)
    return {
        "generated": int(now),
        "mode": "dry-run", "history": history, "daypart": daypart,
        "sources": {"vector_note": vector_note, "vector_models": vector_weights, "skip_events": skip_counts,
                    "navidrome_plays": len(server_plays),
                    "youtube_plays": {"plays": len(youtube_plays), "songs": len({sid for _t, sid in youtube_plays})},
                    "gap_plays": gap_info, "lyrics": lyrics_info},
        "context": {"freshness": "new additions receive a small boost; older songs are not penalised"},
        "method": {
            "recent_window_days": RECENT_DAYS, "recent_exclude_days": EXCLUDE_RECENT_DAYS,
            "lanes": {"for_you": len(familiar), "hidden": len(hidden), "exploration": len(exploration)},
            "excluded": dict(excluded), "taste_layer": taste_info,
        },
        "preference": {"clusters": {k: round(v, 3) for k, v in cluster_pref.items()},
                       "genres": {k: round(v, 3) for k, v in genre_pref.items()}},
        "recommendations": {"for_you_now": familiar, "hidden_in_your_library": hidden, "try_the_edge": exploration},
    }


def render(data):
    generated = datetime.fromtimestamp(data["generated"], TZ).strftime("%a %d %b %Y, %H:%M")
    history = data["history"]
    lines = ["# Recommendation analysis — dry run", "",
             "Generated %s (this server's time). **Nothing was changed:** this report does not create playlists or write to "
             "Navidrome, music files or tags. It is an evidence-led proposal for review." % generated, "",
             "## Readiness", "",
             ("%d plays, %d distinct songs and %d active listening days. The previous 21-day calendar guardrail is not "
              "used as a block here: activity coverage is already broad enough for a cautious first dry run."
              % (history["plays"], history["distinct_songs"], history["active_days"])), "",
             "## How these were chosen", "",
             "Recent and long-term completed plays from Navidrome and matched laptop YouTube listens build taste signals; "
             "CLAP/MERT similarity connects candidates "
             "to recent music; genre/cluster, library freshness and current daypart only nudge the score. "
             "Songs heard in the last 3 days are excluded. Repeated quick skips lower a song's score or remove it; one skip "
             "remains weak evidence. Artist, "
             "cluster and near-duplicate caps preserve variety. The lanes below are disjoint.", "",
             "## Recommendations", ""]
    names = (("For you now", "for_you_now", "Current taste, with a mix of familiar and not-overplayed tracks."),
             ("Hidden in your library", "hidden_in_your_library", "Unplayed songs with strong evidence of fit."),
             ("Try the edge", "try_the_edge", "Small, clearly labelled exploration just outside the strongest current clusters."))
    for title, key, explanation in names:
        rows = data["recommendations"][key]
        lines += ["### " + title, "", explanation, ""]
        if not rows:
            lines += ["No distinct candidates qualified in this lane yet.", ""]
            continue
        lines += ["| # | Song | Artist | Score | Why |", "| --- | --- | --- | --- | --- |"]
        for n, row in enumerate(rows, 1):
            why = "; ".join(row["reasons"][:4])
            lines.append("| %d | %s | %s | %.3f | %s |" % (
                n, markdown_cell(row["title"]), markdown_cell(row["artist"]), row["score"], markdown_cell(why)))
        lines.append("")
    top_clusters = sorted(data["preference"]["clusters"].items(), key=lambda item: -item[1])[:5]
    top_genres = sorted(data["preference"]["genres"].items(), key=lambda item: -item[1])[:6]
    sources = data["sources"]
    lines += ["## Evidence snapshot", "",
             "Listening history includes %d Navidrome scrobbles and %d matched YouTube listens across %d library songs. "
             "YouTube matches are positive listening evidence; skip judgments still come from Navidrome playback starts."
             % (sources.get("navidrome_plays", 0), sources.get("youtube_plays", {}).get("plays", 0),
                sources.get("youtube_plays", {}).get("songs", 0)), "",
             "Current context: **%s**. Strongest blended cluster signals: %s. Strongest genre signals: %s."
             % (data["daypart"], ", ".join("%s %.2f" % item for item in top_clusters),
                ", ".join("%s %.2f" % item for item in top_genres)), "",
             "Skip evidence: %d starts, %d completed, %d judged skips. %s."
             % (sources["skip_events"]["starts"], sources["skip_events"]["completed"], sources["skip_events"]["skipped"],
                sources["vector_note"]), "",
             "Additional context: freshness gives only a small new-arrival boost.", "",
             "## Review before any apply", "",
             "Check whether the reasons are believable and whether the three lanes feel balanced. Corrections such as "
             "‘more like this’, ‘less like this’, or ‘this was an interruption rather than a dislike’ should change the "
             "scoring before any playlist writer is built. Any future apply step will be limited to a dedicated generated "
             "playlist prefix, snapshot first, and require explicit approval.", ""]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Create a read-only recommendation dry-run report.")
    ap.add_argument("--count", type=int, default=20, help="maximum recommendations across all lanes (default: 20)")
    ap.add_argument("--no-write", action="store_true", help="analyse and print a short summary without writing digest outputs")
    ap.add_argument("--output", type=Path, default=REPORT, help="Markdown report path (default: digest\\recommendation-dry-run.md)")
    ap.add_argument("--json-output", type=Path, default=DATA, help="JSON evidence path (default: digest\\recommendation-dry-run.json)")
    args = ap.parse_args()
    if args.count < 6:
        ap.error("--count must be at least 6 so each lane can remain useful")
    data = analyse(time.time(), args.count)
    if args.no_write:
        print("dry run: %d recommendations (%s)" % (sum(len(v) for v in data["recommendations"].values()),
                                                     ", ".join("%s=%d" % (k, len(v)) for k, v in data["recommendations"].items())))
        return
    digest.atomic_write(args.output, render(data))
    digest.atomic_write(args.json_output, json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    print("wrote", args.output)
    print("wrote", args.json_output)
    print("recommendations:", ", ".join("%s=%d" % (k, len(v)) for k, v in data["recommendations"].items()))


if __name__ == "__main__":
    main()
