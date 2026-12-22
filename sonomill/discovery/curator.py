#!/usr/bin/env python3
r"""curator.py - brain stage 3, phase 0: the SHADOW SLATE (31 Oct 2026).  Plan: BRAIN_CURATOR_PLAN.md.

Each run looks at the listening evidence and proposes which playlists to make today, not just new songs for fixed boxes:
  generators  artist core, sound cluster, genre now, locked-in sessions, late night, played-then-forgotten, new arrivals,
              unheard picks, and one "just outside your lane" wildcard
  scoring     sound coherence of the songs, fit to current taste (brain scores), strength of the evidence, skip risk
  slate       best concepts first, no two lists sharing more than 35% of their songs, at most 2 of a kind, up to 10 lists
Phase 1: a model names each list, writes a one-line reason and may doubt a set (a doubted list is dropped only if it is also
measurably weak); every list is then put in flow order (flow.py). With no model free the rule names stay.

SAFETY: reads a COPY of Navidrome's database and the digest files; writes only digest\brain-slate.json, digest\brain-slate.md and
dated copies in digest\brain-slate-history\ (newest 30 kept).  No login, no playlist, no Navidrome row, no music file or tag.
Phase 1 sends only FACTS (artist names, genres, tempo range, never song titles) to a model: the local model if it is
already loaded (never loaded by this job), then FreeLLMAPI only with --allow-cloud (owner; local-only is the default since 21 Nov 2026).
21 Dec 2026 (roadmap 63): a cloud service in Settings > AI models' "Playlist names" row takes over from LLM_CHAIN and counts
as the owner's opt-in; other listeners' lists still never leave this PC.

Run:  python C:\navidrome\curator.py            (build and print a short summary)
      python C:\navidrome\curator.py --debug    (also print every concept's metrics, kept or not)
      python C:\navidrome\curator.py --no-llm   (rule names only, no model call)
      python C:\navidrome\curator.py --local-only  (never send facts to FreeLLMAPI)
"""
import argparse
import re
import urllib.error
import urllib.request
import json
import os
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

import sonomill.discovery  # noqa: F401,E402  (puts the app folder on the import path)
HERE = sonomill.discovery.app_folder()
from sonomill.mixes import brain_lists as brainreg
import sonopaths as _sp   # 30 Nov 2026 (packaging): LLM_BASE
from sonomill.core import sonokeys            # 2 Dec 2026: keys come from Settings > Services and keys
from sonomill.listening import digest
from sonomill.discovery import recommend

from sonomill.core import users as _users   # multi-user slice 3: per-user state; the owner's paths are unchanged (users.state_dir)
OUT = _users.state_dir()
SLATE_JSON = OUT / "brain-slate.json"
SLATE_MD = OUT / "brain-slate.md"
HIST = OUT / "brain-slate-history"
TZ = digest.TZ

MAX_LISTS = 10
TARGET = 28            # songs per list
MIN_SONGS = 15
MAX_PER_ARTIST = 3
DUP_SIM = 0.965        # near-identical neighbours (remix, slowed copy of the same song) are not both used
MAX_OVERLAP = 0.35
MAX_PER_TYPE = 2
SLOT = {"rotation": "staple", "sound": "staple", "genre": "staple", "unheard": "staple", "fresh": "staple", "artist": "experiment", "session": "experiment",
        "late": "experiment", "forgotten": "experiment", "edge": "wildcard"}
C = {}


def clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, float(v)))


# ----------------------------------------------------------------------------------------------- evidence
def build_context(now):
    db = digest.load_db()
    songs, _nd2vid = digest.build_songs(db)
    plays = [(float(t), digest.vid_of(p)) for t, p in db["plays"]]
    plays = [(t, s) for t, s in plays if s in songs]
    data = recommend.analyse(now, 20, keep_all=True)          # fills recommend.LAST_ROWS with every scored song
    rows = {r["id"]: r for r in recommend.LAST_ROWS}
    ordered = sorted(rows.values(), key=lambda r: r["score"])
    n = max(1, len(ordered) - 1)
    ids, index, matrix, _w, _note = recommend.vector_data()
    cluster_of, cdet = recommend.cluster_data(plays, songs, now)
    rng = np.random.default_rng(7)
    base = []
    for _ in range(40):
        pick_idx = rng.choice(len(ids), size=TARGET, replace=False)
        m = matrix[pick_idx]
        s = m @ m.T
        base.append((s.sum() - TARGET) / (TARGET * (TARGET - 1)))
    C.update(now=now, songs=songs, plays=plays, data=data, rows=rows, pct={r["id"]: i / n for i, r in enumerate(ordered)},
             ids=ids, index=index, matrix=matrix, cluster_of=cluster_of, cdet=cdet, base_coh=float(np.mean(base)),
             rec=recommend.weighted_plays(plays, now, 14, 3.0), long=recommend.weighted_plays(plays, now, 180, 60.0),
             total=Counter(s for _t, s in plays), last={})
    for t, s in plays:
        C["last"][s] = max(C["last"].get(s, 0.0), t)


def song_label(sid):
    r = C["rows"].get(sid) or {}
    s = C["songs"].get(sid) or {}
    return r.get("title") or s.get("title") or sid, r.get("artist") or s.get("artist") or ""


def bpm(sid):
    """The song's BPM, or 0 when unknown. 14 Dec 2026 (item 36c): the sound index can hold songs the curator's song list
    doesn't (removed from Navidrome, or not in this digest yet); C["songs"][sid] raised KeyError for them and stopped
    gen_session and gen_late every night. They are treated like songs with no BPM tag."""
    return (C["songs"].get(sid) or {}).get("bpm") or 0


def pick(ranked, n=TARGET, artist_cap=MAX_PER_ARTIST):
    """First n usable ids of a ranked list: scored, not a repeat-skip, artist cap, no near-duplicates."""
    out, art, idxs = [], Counter(), []
    for sid in ranked:
        r = C["rows"].get(sid)
        k = C["index"].get(sid)
        if r is None or k is None or sid in out or r["skip_penalty"] >= 1.0:
            continue
        a = r["artist"] or "(unknown)"
        if art[a] >= artist_cap:
            continue
        if idxs and float(np.max(C["matrix"][idxs] @ C["matrix"][k])) >= DUP_SIM:
            continue
        out.append(sid)
        art[a] += 1
        idxs.append(k)
        if len(out) >= n:
            break
    return out


def mix_ranked(ranked, share=0.4):
    """Re-order a ranked list so about `share` of it is songs you already know and the rest unplayed ones (brain scores alone favour unplayed)."""
    fam = [s for s in ranked if C["rows"].get(s, {}).get("plays", 0) > 0 and C["rows"][s]["skip_penalty"] < 0.3]
    new = [s for s in ranked if C["rows"].get(s, {}).get("plays", 0) == 0]
    out, fi, ni, acc = [], 0, 0, 0.0
    while fi < len(fam) or ni < len(new):
        acc += share
        if (acc >= 1.0 and fi < len(fam)) or ni >= len(new):
            out.append(fam[fi])
            fi += 1
            acc = max(0.0, acc - 1.0)
        else:
            out.append(new[ni])
            ni += 1
    return out


def centroid(sids):
    idx = [C["index"][s] for s in sids if s in C["index"]]
    if not idx:
        return None
    v = C["matrix"][idx].mean(0)
    return v / (np.linalg.norm(v) + 1e-9)


def neighbours(vec, exclude=()):
    sims = C["matrix"] @ vec
    skip = set(exclude) | set(__import__("sonomill.mixes.video_mixes", fromlist=["_"]).stems())   # 20 Nov 2026: video mixes and loops stay out of brain lists (mixlist.py, PL-02)
    return [C["ids"][i] for i in np.argsort(-sims) if C["ids"][i] not in skip]


def by_score(sids):
    return sorted(sids, key=lambda s: -(C["rows"][s]["score"] if s in C["rows"] else -1))


def concept(ctype, key, name, reason, songs, strength, facts=None):
    return {"type": ctype, "key": key, "name": name, "reason": reason, "songs": songs, "strength": round(clamp(strength), 3),
            "facts": facts or {}}


def pct_text(x):
    return "%.0f%%" % (100 * x)


# ----------------------------------------------------------------------------------------------- generators
def gen_artist():
    S, rec = C["songs"], C["rec"]
    total = sum(rec.values()) or 1.0
    lib, w, played = defaultdict(list), Counter(), defaultdict(set)
    for sid, s in S.items():
        a = (s["artist"] or "").strip()
        if not a or not s["resolved"] or sid not in C["rows"]:
            continue
        lib[a].append(sid)
        if rec.get(sid):
            w[a] += rec[sid]
            played[a].add(sid)
    out = []
    ltot = sum(C["long"].values()) or 1.0
    lw = Counter()
    for a, sids in lib.items():
        lw[a] = sum(C["long"].get(s, 0) for s in sids)
    # evidence = 60% last 14 days + 40% last 6 months, so an artist you keep returning to counts even in a broad week
    ev = {a: 0.6 * w[a] / total + 0.4 * lw[a] / ltot for a in lib}
    for a in sorted(ev, key=lambda x: -ev[x])[:12]:
        share = ev[a]
        for s in lib[a]:
            if C["total"].get(s):
                played[a].add(s)
        if share < 0.012 or len(lib[a]) < 5 or len(played[a]) < 3:
            continue
        own = pick(by_score(lib[a]), 14, artist_cap=14)
        vec = centroid(own)
        if vec is None:
            continue
        near = pick(neighbours(vec, exclude=lib[a]), TARGET - len(own))
        share_recent = w[a] / total
        long_share = lw[a] / ltot
        reason = ("%s of your listening in the last 14 days and %s over the last six months, %d of their songs in the library, then the "
                  "closest-sounding songs by other artists." % (pct_text(share_recent), pct_text(long_share), len(lib[a])))
        out.append(concept("artist", "artist:" + a, "%s Core" % a, reason, own + near, share / 0.04,
                           {"artist": a, "recent_share": round(share_recent, 3), "long_share": round(long_share, 3), "library_songs": len(lib[a])}))
    return out[:3]


def gen_sound():
    pref = C["data"]["preference"]["clusters"]
    members = defaultdict(list)
    for sid, c in C["cluster_of"].items():
        if sid in C["rows"]:
            members[c].append(sid)
    recw = Counter()
    for sid, wv in C["rec"].items():
        c = C["cluster_of"].get(sid)
        if c:
            recw[c] += wv
    total = sum(recw.values()) or 1.0
    out = []
    for c, p in sorted(pref.items(), key=lambda kv: -kv[1])[:4]:
        det, mem = C["cdet"].get(c, {}), members.get(c, [])
        if len(mem) < MIN_SONGS:
            continue
        genres = [g for g, _ in det.get("top_genres", [])[:2]]
        bpm = det.get("median_bpm") or 0
        name = " / ".join(g.title() for g in genres) or "Sound group %s" % c
        if bpm:
            name += ", ~%d BPM" % bpm
        reason = ("%s of your last 14 days of listening sits in this sound group, which is %s of the library; it is currently favoured "
                  "(preference %.2f)." % (pct_text(recw[c] / total), pct_text(det.get("song_share", 0)), p))
        out.append(concept("sound", "sound:" + c, name, reason, pick(mix_ranked(by_score(mem))), p / 1.55,
                           {"cluster": c, "genres": genres, "median_bpm": bpm, "preference": round(p, 3)}))
    return out


def gen_genre():
    gp, lib = C["data"]["preference"]["genres"], defaultdict(list)
    for sid, s in C["songs"].items():
        if sid in C["rows"]:
            for g in s["genres"]:
                lib[g].append(sid)
    out = []
    for g, p in sorted(gp.items(), key=lambda kv: -kv[1]):
        if g == "(no genre)" or len(lib.get(g, [])) < 25:
            continue
        out.append(concept("genre", "genre:" + g, "%s Now" % g.title(),
                           "%s is one of your strongest current genres (lift %.2f) with %d songs in the library." % (g, p, len(lib[g])),
                           pick(mix_ranked(by_score(lib[g]))), p / 1.55, {"genre": g, "preference": round(p, 3), "library_songs": len(lib[g])}))
        if len(out) >= 3:
            break
    return out


def gen_session():
    now = C["now"]
    recent = [(t, s) for t, s in C["plays"] if now - t <= 14 * 86400]
    sessions, cur = [], []
    for t, s in recent:
        if cur and t - cur[-1][0] > digest.SESSION_GAP:
            sessions.append(cur)
            cur = []
        cur.append((t, s))
    if cur:
        sessions.append(cur)
    long = [x for x in sessions if len(x) >= 10]
    if len(long) < 2:
        return []
    good = [s for s in dict.fromkeys(s for x in long for _t, s in x)
            if s in C["index"] and C["rows"].get(s, {}).get("skip_penalty", 0) < 0.5]
    vec = centroid(good)
    if vec is None:
        return []
    bpms = [bpm(s) for s in good if bpm(s)]
    med = float(np.median(bpms)) if bpms else 0.0
    ranked = [s for s in neighbours(vec) if not med or not bpm(s) or abs(bpm(s) - med) <= 30]
    start_h = int(np.median([datetime.fromtimestamp(x[0][0], TZ).hour for x in long]))
    reason = ("%d long sessions (10+ songs in a row) in the last 14 days, usually starting around %02d:00; the songs you play then sound "
              "centred near %d BPM, so this is their closest neighbours." % (len(long), start_h, med))
    return [concept("session", "session", "Locked in", reason, pick(ranked), len(long) / 4.0,
                    {"long_sessions": len(long), "start_hour": start_h, "median_bpm": round(med)})]


def gen_late():
    now = C["now"]
    late = [(t, s) for t, s in C["plays"] if now - t <= 30 * 86400 and datetime.fromtimestamp(t, TZ).hour in (22, 23, 0, 1, 2, 3, 4, 5)]
    sids = list(dict.fromkeys(s for _t, s in late if s in C["index"]))
    if len(late) < 15 or len(sids) < 10:
        return []
    vec = centroid(sids)
    bpms = [bpm(s) for s in sids if bpm(s)]
    med = float(np.median(bpms)) if bpms else 0.0
    ranked = [s for s in neighbours(vec) if not med or not bpm(s) or bpm(s) <= med + 20]
    reason = ("%d plays between 22:00 and 06:00 in the last 30 days (%d different songs); their sound is centred near %d BPM, so these "
              "are the closest songs at that pace or slower." % (len(late), len(sids), med))
    return [concept("late", "late", "After dark", reason, pick(ranked), len(late) / 60.0,
                    {"late_plays": len(late), "median_bpm": round(med)})]


def gen_forgotten():
    now = C["now"]
    cand = [s for s, n in C["total"].items() if n >= 2 and now - C["last"][s] >= 7 * 86400 and s in C["rows"]
            and C["rows"][s]["skip_penalty"] < 0.3]
    if len(cand) < MIN_SONGS:
        return []
    ranked = sorted(cand, key=lambda s: (-C["total"][s], -C["rows"][s]["score"]))
    return [concept("forgotten", "forgotten", "Played, then forgotten",
                    "%d songs you played at least twice and have not played for a week or more, none of them skipped repeatedly." % len(cand),
                    pick(ranked), len(cand) / 60.0, {"candidates": len(cand)})]


def gen_fresh():
    cand = [r["id"] for r in C["rows"].values() if r["freshness"] >= 0.93 and r["unplayed"]]
    if len(cand) < MIN_SONGS:
        return []
    return [concept("fresh", "fresh", "Fresh in the library",
                    "%d of the newest additions you have not played yet, ranked by how well they fit your current taste." % len(cand),
                    pick(by_score(cand)), min(1.0, len(cand) / 60.0), {"candidates": len(cand)})]


def gen_unheard():
    cand = [r["id"] for r in C["rows"].values() if r["unplayed"]]
    # 20 Nov 2026 (song families, docs/SONG_IDENTITY.md): an unplayed slowed / sped-up / remix version of a song you already play
    # is not "hidden in your library"; leave it out. No family data = old behaviour.
    try:
        fam = __import__("sonomill.tags.songid", fromlist=["_"]).family_map()
        cand = [s for s in cand if not (s in fam and fam[s][1] > 0)]
    except Exception:
        pass
    return [concept("unheard", "unheard", "Hidden in your library",
                    "Songs you have never played whose sound is closest to what you play now (%d unplayed songs scored)." % len(cand),
                    pick(by_score(cand)), 0.6, {"candidates": len(cand)})]


def gen_edge():
    pref = C["data"]["preference"]["clusters"]
    cand = [r for r in C["rows"].values() if r["affinity"] >= 0.53 and pref.get(r["cluster"], 1.0) <= 1.05]
    cand.sort(key=lambda r: -r["affinity"])
    return [concept("edge", "edge", "Just outside your lane",
                    "A deliberate stretch: songs that still sound close to your recent plays but sit in sound groups you play less than average.",
                    pick(mix_ranked([r["id"] for r in cand], 0.25)), 0.5, {"candidates": len(cand)})]


def gen_rotation():
    """30 Nov 2026 (section B, taste.py): "New in your rotation", the morning after a new taste shows up (a burst: a sound that
    suddenly takes a big share of the last few days). It goes on the slate first and keeps its rule name."""
    from sonomill.listening import taste
    if not taste.settings()[0]["rotation_playlist"]:
        return []
    prof = taste.profile()
    out = []
    for m in taste.rotation_mixes(prof)[:1]:
        c = next((x for x in prof.get("clusters", []) if x["cluster_id"] == m["cluster_id"]), {})
        label = clean_name((m.get("label") or "").replace(" / ", " & ")) or "a new sound"
        reason = ("%s of your last few days went to %s, which is only %s of your long-term taste: a new interest, mixed with "
                  "similar songs you have not played." % (pct_text(c.get("short_share", 0)), label, pct_text(c.get("long_share", 0))))
        songs = pick([sid for sid, _fam in m["tracks"]])
        out.append(concept("rotation", "rotation:" + m["cluster_id"], "New in your rotation (%s)" % label, reason, songs, 1.0,
                           {"cluster": m["cluster_id"], "label": label, "short_share": c.get("short_share"),
                            "long_share": c.get("long_share"), "blended": c.get("blended")}))
    return out


def clean_name(n):
    return "".join(ch for ch in str(n) if ch not in BAD_CHARS).strip()[:30]


GENERATORS = (gen_rotation, gen_artist, gen_sound, gen_genre, gen_session, gen_late, gen_forgotten, gen_fresh, gen_unheard, gen_edge)
MIN_FOR = {"rotation": 10}


# ----------------------------------------------------------------------------------------------- scoring and slate
def measure(c):
    songs, rows = c["songs"], C["rows"]
    idx = [C["index"][s] for s in songs]
    m = len(idx)
    coh = 0.0
    if m > 1:
        sim = C["matrix"][idx] @ C["matrix"][idx].T
        coh = float((sim.sum() - m) / (m * (m - 1)))
    coh_n = clamp((coh - C["base_coh"]) / 0.5)
    fit = float(np.mean([C["pct"][s] for s in songs])) if songs else 0.0
    skip = float(np.mean([rows[s]["skip_penalty"] for s in songs])) if songs else 0.0
    c["metrics"] = {"songs": m, "coherence": round(coh, 3), "coherence_vs_random": round(coh_n, 3), "fit": round(fit, 3),
                    "skip_risk": round(skip, 3), "recently_played_share": round(sum(1 for s in songs if s in C["rec"]) / max(m, 1), 2),
                    "unplayed_share": round(sum(1 for s in songs if rows[s]["unplayed"]) / max(m, 1), 2)}
    c["score"] = round(0.30 * coh_n + 0.30 * fit + 0.25 * c["strength"] + 0.15 * (1.0 - clamp(skip)), 4)


def overlap(a, b):
    return len(set(a) & set(b)) / max(1, min(len(a), len(b)))


def choose_slate(concepts):
    scored, rejected = [], []
    for c in concepts:
        if len(c["songs"]) < MIN_FOR.get(c["type"], MIN_SONGS):
            rejected.append((c, "only %d usable songs (needs %d)" % (len(c["songs"]), MIN_FOR.get(c["type"], MIN_SONGS))))
            continue
        measure(c)
        c["score"] = round(c["score"] * C.get("bonus", {}).get(c["type"], 1.0), 4)      # kinds of list you actually play get a nudge
        scored.append(c)
    scored.sort(key=lambda c: (c["key"] not in C.get("pinned_keys", ()) and c["type"] != "rotation", -c["score"]))   # kept lists and New in your rotation first
    C["scored"] = scored
    slate, per_type = [], Counter()
    limit = C.get("limit", MAX_LISTS)
    for c in scored:
        pin = c["key"] in C.get("pinned_keys", ())
        if len(slate) >= limit:
            rejected.append((c, "slate already full (room for %d under the cap of %d playlists)" % (limit, brainreg.CAP)))
        elif per_type[c["type"]] >= MAX_PER_TYPE and not pin:
            rejected.append((c, "already %d lists of this kind" % MAX_PER_TYPE))
        else:
            clash = next(((o, overlap(c["songs"], o["songs"])) for o in slate if overlap(c["songs"], o["songs"]) > MAX_OVERLAP), None)
            if clash:
                rejected.append((c, "shares %s of its songs with \"%s\"" % (pct_text(clash[1]), clash[0]["name"])))
            else:
                slate.append(c)
                per_type[c["type"]] += 1
    if not any(c["type"] == "edge" for c in slate):          # one deliberate stretch each day when there is one
        edge = next((c for c in scored if c["type"] == "edge" and overlap(c["songs"], [s for o in slate for s in o["songs"]]) <= 0.5), None)
        if edge:
            if len(slate) >= C.get("limit", MAX_LISTS):
                dropped = next((x for x in reversed(slate) if x["key"] not in C.get("pinned_keys", ())), slate[-1])
                slate.remove(dropped)
                rejected.append((dropped, "made room for the daily wildcard"))
            rejected = [(c, why) for c, why in rejected if c is not edge]
            slate.append(edge)
    for i, c in enumerate(slate, 1):
        c["rank"], c["slot"] = i, SLOT.get(c["type"], "experiment")
    return slate, rejected


# ----------------------------------------------------------------------------------------------- phase 1: model names, doubts, flow order
LLM_CHAIN = [("local", "qwen3.6-35b-a3b-mtp"),("freellm", "gpt-oss-20b"), ("freellm", "qwen3.8-27b"), ("freellm", "auto")]
NAME_BUDGET = 150            # seconds for all model calls of one run together (the nightly step is stopped at 300 s in run-digest.ps1)
LOCAL_TIMEOUT = 100
CLOUD_TIMEOUT = 45
VETO_BELOW = 0.35            # a list the model doubts is dropped only if its measured sound coherence (vs random) is also below this
MAX_REPLACE = 2
PROTECTED = {"full playlist v2"}
BAD_CHARS = set('[]\\/:*?<>|"')
ARC = {"late": "down"}       # energy shape per kind of list; the others get the smoothest path (flow.py)
NAME_SYSTEM = ("You name music playlists for one person's private music server. You cannot hear any music: you only see the facts given. "
               "Reply with JSON only, no commentary.")


def list_facts(c):
    """Only structured facts go to a model: artist names, genres, tempo range, daypart. Never song titles."""
    S = C["songs"]
    arts = Counter(song_label(s)[1] or "(unknown)" for s in c["songs"])
    gens = Counter(g for s in c["songs"] for g in S[s]["genres"])
    bpms = [S[s]["bpm"] for s in c["songs"] if S[s]["bpm"]]
    f = {"kind": c["type"], "working_title": c["name"], "songs": len(c["songs"]),
         "top_artists": ["%s (%d)" % (a, n) for a, n in arts.most_common(6)],
         "top_genres": ["%s (%d)" % (g, n) for g, n in gens.most_common(4)],
         "share_of_songs_already_played": round(1 - c["metrics"]["unplayed_share"], 2),
         "sound_coherence_vs_random_0_to_1": c["metrics"]["coherence_vs_random"], "why_chosen": c["reason"]}
    if bpms:
        f["bpm_range"] = "%d to %d (median %d)" % (np.percentile(bpms, 10), np.percentile(bpms, 90), np.median(bpms))
    return f


def name_prompt(facts):
    body = "\n".join("#%d %s" % (i, json.dumps(f, ensure_ascii=False)) for i, f in enumerate(facts, 1))
    return ("It is %s in Trinidad. Here are %d playlists the brain chose today, each with facts about its songs.\n\n%s\n\n"
            "For EACH playlist return {\"n\": <its number>, \"name\": ..., \"reason\": ..., \"coherent\": true or false, \"issue\": ...}.\n"
            "Rules:\n"
            "- name: 2 to 4 words, at most 32 characters, no emoji, no quotes, no colons, different from every other name. Name it the way a "
            "friend would label a mixtape: a mood, a scene, a pace, a time of day or the artist, in plain words. Do not just stack genre names, and "
            "avoid filler words (mix, blend, beats, vibes, tracks, hits, session, playlist). It must match the facts and nothing else. "
            "working_title is a rule-based default: keep it unchanged when it is already a good name, and change it only to make it more distinctive "
            "or more true to the facts. A playlist of kind artist keeps that artist's name in its title.\n"
            "- reason: one plain sentence of at most 140 characters saying why this playlist exists today, using only the facts, no invented numbers.\n"
            "- coherent: false only when the facts show songs that clearly do not belong together (clashing genres or paces, or an unrelated pile "
            "of artists); otherwise true. When false, issue says what clashes in under 15 words; otherwise issue is an empty string.\n"
            "Think silently. Your reply must start with [ and end with ]: only the JSON array, no reasoning, no preface, no code fence.\n"
            "Return one JSON array with one object per playlist." % (C["data"]["daypart"], len(facts), body))


def _post(url, headers, body, timeout):
    req = urllib.request.Request(url, json.dumps(body).encode("utf-8"), headers)
    with urllib.request.urlopen(req, timeout=max(5, timeout)) as r:
        return json.load(r)["choices"][0]["message"].get("content") or ""


def _dump(label, text, first):
    """Raw model answers go to digest/brain-naming-last.txt (no keys, no listening data beyond the facts that were sent), for debugging."""
    try:
        with open(OUT / "brain-naming-last.txt", "w" if first else "a", encoding="utf-8") as f:
            f.write("=== %s ===\n%s\n\n" % (label, text))
    except OSError:
        pass


# 21 Dec 2026 (roadmap 63 step 3, playlist names): Settings > AI models can put a cloud service in the "Playlist names"
# row (or the default order). Then the names follow that order instead of LLM_CHAIN: "this PC" is still the curator's
# local model, used only if already loaded; the hosted service uses its own address, model and key; FreeLLMAPI tries the
# curator's FreeLLMAPI models in turn; the Worker is skipped (this job never loads a model). A refused or used-up cloud
# key stops for today with one alert and the next service answers (services.Chain). The 21 Nov owner rule stands: list
# facts go to a cloud service only on the owner's own run (main()), so another listener's lists stay on this PC.
def _alert(text):
    try:
        from sonomill.ops import health_alerts
        health_alerts.send(health_alerts.targets(), "Sonomill: playlist names switched AI service", text, "warn")
    except Exception:                                # no alert targets, offline: the note is enough
        pass


def names_order():
    """services.Chain("names") when the names' order has a cloud service in it, else None (LLM_CHAIN as before)."""
    try:
        from sonomill.models import services as S
        conf = S.load()
        if not any(k in S.CLOUD for k in S.order_for("names", conf)):
            return None
        return S.Chain("names", conf=conf, alert=_alert)
    except Exception:
        return None


class _OutOfTime(RuntimeError):
    pass


def _ask_in_order(ch, prompt, local_only, notes, accept, deadline):
    from sonomill.models import chatcall
    from sonomill.models import services as S
    ch.log = notes.append
    if local_only:                                   # another listener's lists, or --local-only: this PC's model only
        ch.left = [e for e in ch.left if not e["cloud"]]
        if not any(e["kind"] == "local" for e in ch.left):
            ch.left.append({"kind": "local", "label": S.LABELS["local"], "base": "", "model": "", "cloud": False})
    dumped = []
    local_model = next(m for k, m in LLM_CHAIN if k == "local")
    free_models = [m for k, m in LLM_CHAIN if k == "freellm"]

    def one(svc):
        kind = svc["kind"]
        if kind == "worker":
            raise ValueError("the Worker isn't asked for names, since this job never loads a model")
        models = [local_model] if kind == "local" else free_models if kind == "freellm" else [svc["model"]]
        for model in models:
            left = deadline - time.time()
            if left < 10:
                raise _OutOfTime()
            body = {"model": model, "temperature": 0.7, "max_tokens": 6000,
                    "messages": [{"role": "system", "content": NAME_SYSTEM}, {"role": "user", "content": prompt}]}
            headers = {"Content-Type": "application/json"}
            if kind == "local":
                from sonomill.models import lmgate
                state, why = lmgate.placement(model)
                if state != "local":
                    raise ValueError("%s not loaded, and this job never loads a model" % model if state == "not loaded"
                                     else (why or state))
                body["chat_template_kwargs"] = {"enable_thinking": False}
                url, timeout = (_sp.LLM_BASE or "http://127.0.0.1:1234/v1") + "/chat/completions", min(LOCAL_TIMEOUT, left)
            else:
                url, timeout = svc["base"].rstrip("/") + "/chat/completions", min(CLOUD_TIMEOUT, left)
                headers.update(svc.get("headers") or {})
            if kind == "hosted":                     # some thought helps a name, but it counts in max_tokens
                body["reasoning_effort"] = "low"
            t0 = time.time()
            text = chatcall.send(lambda b: _post(url, headers, b, timeout), body, svc["base"], cloud=svc["cloud"])
            label = "%s:%s" % (kind, model)
            if text.strip():
                _dump(label, text, first=not dumped)
                dumped.append(label)
                if accept is None or accept(text):
                    notes.append("%s (%s) answered in %.0f s" % (model, svc["label"], time.time() - t0))
                    return text, label
                notes.append("%s (%s) answered but not with usable JSON (answer kept in brain-naming-last.txt)" % (
                    model, svc["label"]))
            else:
                notes.append("%s (%s) returned nothing" % (model, svc["label"]))
        raise ValueError("no usable answer")
    try:
        return ch.call(one)
    except _OutOfTime:
        notes.append("naming time budget used up")
    except S.NoService:
        pass
    except urllib.error.HTTPError as e:
        notes.append("naming failed: HTTP %d" % e.code)
    except Exception as e:                           # never let naming stop the slate
        notes.append("naming failed: %s" % type(e).__name__)
    return None, None


def ask_model(prompt, local_only, notes, accept=None):
    """Walk the names' AI order when it has a cloud service in it (names_order), else LLM_CHAIN. The local model is used only if it is ALREADY loaded on the server (this job never loads one: RAM is tight and the
    PC has been unstable). Returns (text, "kind:model") or (None, None). Never raises; the key file is never printed."""
    deadline = time.time() + NAME_BUDGET
    ch = names_order()
    if ch is not None:
        notes.append("AI for playlist names: %s first%s" % (ch.first() or "nothing", " (this listener's lists stay on this PC)"
                                                            if local_only and any(e["cloud"] for e in ch.left) else ""))
        return _ask_in_order(ch, prompt, local_only, notes, accept, deadline)
    dumped = False
    for kind, model in LLM_CHAIN:
        left = deadline - time.time()
        if left < 10:
            notes.append("naming time budget used up")
            break
        if kind == "freellm" and local_only:
            continue
        body = {"model": model, "temperature": 0.7, "max_tokens": 6000,
                "messages": [{"role": "system", "content": NAME_SYSTEM}, {"role": "user", "content": prompt}]}
        headers = {"Content-Type": "application/json"}
        try:
            if kind == "local":
                from sonomill.models import lmgate
                state, why = lmgate.placement(model)
                if state != "local":
                    notes.append("%s (local) skipped: %s" % (model, "not loaded, and this job never loads a model" if state == "not loaded" else (why or state)))
                    continue
                body["chat_template_kwargs"] = {"enable_thinking": False}
                url, timeout = (_sp.LLM_BASE or "http://127.0.0.1:1234/v1") + "/chat/completions", min(LOCAL_TIMEOUT, left)   # 30 Nov 2026: config "ai_backend"
                headers.update(sonokeys.llm_headers(url))           # 2 Dec 2026: the installer's hosted-AI key, if any
            else:
                url, timeout = "http://127.0.0.1:31415/v1/chat/completions", min(CLOUD_TIMEOUT, left)
                fk = sonokeys.get("freellm_key")
                if not fk:
                    notes.append("%s (freellm) skipped: no FreeLLMAPI key (Settings > Services and keys)" % model)
                    continue
                headers["Authorization"] = "Bearer " + fk
            t0 = time.time()
            text = _post(url, headers, body, timeout)
            if text.strip():
                _dump("%s:%s" % (kind, model), text, first=not dumped)
                dumped = True
                if accept is None or accept(text):
                    notes.append("%s (%s) answered in %.0f s" % (model, kind, time.time() - t0))
                    return text, "%s:%s" % (kind, model)
                notes.append("%s (%s) answered in %.0f s but not with usable JSON (answer kept in brain-naming-last.txt); trying the next model" % (
                    model, kind, time.time() - t0))
                continue
            notes.append("%s (%s) returned nothing" % (model, kind))
        except urllib.error.HTTPError as e:
            notes.append("%s (%s) failed: HTTP %d" % (model, kind, e.code))
        except Exception as e:
            notes.append("%s (%s) failed: %s" % (model, kind, type(e).__name__))
    return None, None


def parse_items(text):
    t = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.M).strip()
    data = None
    m = re.search(r"\[.*\]", t, re.S)
    if m:
        try:
            data = json.loads(m.group(0))
        except ValueError:
            data = None
    return [x for x in (data if isinstance(data, list) else []) if isinstance(x, dict)]


def clean_text(x, limit):
    return re.sub(r"\s+", " ", str(x or "")).strip().strip("\"'`")[:limit]


def name_problem(c, name, taken):
    low = name.lower()
    if not 3 <= len(name) <= 34:
        return "length"
    if any(ch in BAD_CHARS for ch in name) or any(ord(ch) >= 0x1F000 or 0x2600 <= ord(ch) <= 0x27BF for ch in name):
        return "characters"
    if low in PROTECTED or low.startswith(("daily -", "daily-", "[brain]")):
        return "reserved name"
    if low in taken:
        return "same as another list"
    if c["type"] == "artist" and c["facts"].get("artist", "").lower() not in low:
        return "artist name missing"
    return ""


def name_lists(lists, others, local_only, notes):
    """Ask a model to name `lists`. A name, reason or doubt is used only if it passes the checks; otherwise the rule name stays.
    Returns the model label or None."""
    text, label = ask_model(name_prompt([list_facts(c) for c in lists]), local_only, notes, accept=lambda t: bool(parse_items(t)))
    if not text:
        notes.append("no model gave a usable answer: rule names kept")
        return None
    items = parse_items(text)
    taken = {o["name"].lower() for o in others} | {c["name"].lower() for c in lists}
    done = set()
    for it in items:
        try:
            k = int(it.get("n")) - 1
            c = lists[k]
        except (TypeError, ValueError, IndexError):
            continue
        if k in done or k < 0:
            continue
        done.add(k)
        name = clean_text(it.get("name"), 40)
        own = c["name"].lower()
        why = name_problem(c, name, taken - {own})
        if why:
            notes.append("name %r for %r rejected (%s): rule name kept" % (name, c["name"], why))
        elif name != c["name"]:
            c["working_name"], c["name"], c["name_source"] = c["name"], name, label
            taken.discard(own)
            taken.add(name.lower())
        else:
            c["name_source"] = label
        blurb = clean_text(it.get("reason"), 160)
        if len(blurb) >= 12:
            c["blurb"] = blurb
        if it.get("coherent") is False or str(it.get("coherent")).strip().lower() == "false":
            c["model_doubt"] = clean_text(it.get("issue"), 120) or "the model doubted this set"
    notes.append("%d of %d lists got a usable answer" % (len(done), len(lists)))
    return label


def apply_vetoes(slate, rejected, local_only, notes):
    """The model cannot hear the songs, so its doubt alone removes nothing: a list goes only if it is ALSO measurably weak (sound coherence
    versus random below VETO_BELOW). A dropped list is replaced by the next best concept that fits the slate rules."""
    out, fresh = [], []
    for c in [x for x in slate if x.get("model_doubt")]:
        coh = c["metrics"]["coherence_vs_random"]
        if coh >= VETO_BELOW or len(fresh) >= MAX_REPLACE:
            out.append({"name": c["name"], "issue": c["model_doubt"],
                        "action": "kept: its measured sound coherence is %.2f of the way from random, so the doubt alone is not enough" % coh})
            continue
        slate.remove(c)
        rejected.append((c, "the model doubted it (%s) and its measured sound coherence is only %.2f" % (c["model_doubt"], coh)))
        types = Counter(x["type"] for x in slate + fresh)
        repl = next((x for x in C.get("scored", []) if x is not c and x not in slate and x not in fresh and not x.get("model_doubt")
                     and types[x["type"]] < MAX_PER_TYPE and all(overlap(x["songs"], o["songs"]) <= MAX_OVERLAP for o in slate + fresh)), None)
        if repl:
            fresh.append(repl)
            rejected[:] = [(x, why) for x, why in rejected if x is not repl]
        out.append({"name": c["name"], "issue": c["model_doubt"],
                    "action": "dropped (coherence %.2f); replaced by %s" % (coh, repl["name"] if repl else "nothing suitable")})
    if fresh:
        for x in fresh:
            x["name_source"] = "rule"
        slate.extend(fresh)
        name_lists(fresh, [o for o in slate if o not in fresh], local_only, notes)
        for x in fresh:
            x.pop("model_doubt", None)
    return out


def flow_order(c):
    """Reorder one list for smooth transitions (flow.py): same songs, better order. On any problem the ranked order stays."""
    try:
        from sonomill.mixes import flow
        tracks = ["curator/%s.mp3" % s for s in c["songs"]]
        arc = ARC.get(c["type"])
        before = flow.quality(tracks)
        out = flow.order(tracks, arc=arc)
        after = flow.quality(out)
        new = [Path(t).stem for t in out]
        if sorted(new) != sorted(c["songs"]):
            c["flow"] = {"error": "ordering changed the song set; ranked order kept"}
            return
        known = sum(1 for s in c["songs"] if s in flow._load()["index"])
        c["songs"] = new
        c["flow"] = {"arc": arc or "smooth", "cost_before": round(before["cost"], 3), "cost_after": round(after["cost"], 3),
                     "tempo_match": round(after["tempo"], 2), "same_artist_pairs": int(after["same_artist"]), "songs_with_sound_data": known}
    except Exception as e:
        c["flow"] = {"error": "%s: %s" % (type(e).__name__, e)}


def finish_slate(slate, rejected, use_llm, local_only):
    notes, vetoes = [], []
    for c in slate:
        c["name_source"] = "rule"
    label = None
    if use_llm and slate:
        label = name_lists(slate, [], local_only, notes)
        if label:
            vetoes = apply_vetoes(slate, rejected, local_only, notes)
    elif not use_llm:
        notes.append("models switched off (--no-llm): rule names")
    t0 = time.time()
    for c in slate:
        flow_order(c)
    notes.append("flow ordering took %.0f s" % (time.time() - t0))
    slate[:] = sorted(slate, key=lambda c: c["type"] == "edge")          # stable: the daily wildcard stays last
    for i, c in enumerate(slate, 1):
        c["rank"], c["slot"] = i, SLOT.get(c["type"], "experiment")
    return {"model": label, "notes": notes}, vetoes


def song_rows(c):
    out = []
    for s in c["songs"]:
        r = C["rows"][s]
        title, artist = song_label(s)
        out.append({"id": s, "title": title, "artist": artist, "score": r["score"], "plays": r["plays"],
                    "why": "; ".join(r["reasons"][:2])})
    return out


def render(doc):
    ev, nm = doc["evidence"], doc.get("naming", {})
    lines = ["# Brain slate (shadow, nothing was written to Navidrome)", "",
             "Built %s Trinidad time from %d plays on %d active days; current daypart %s. Names and reasons: %s. Songs are in flow order, "
             "not rank order." % (doc["built_at"], ev["plays"], ev["active_days"], ev["daypart"],
                                  nm.get("model") or "rule-based (no model answered)"), "",
             "## Today's slate (%d lists)" % len(doc["slate"]), ""]
    for c in doc["slate"]:
        m, fl = c["metrics"], c.get("flow") or {}
        lines += ["### %d. %s  (%s, %s)" % (c["rank"], c["name"], c["slot"], c["type"]), ""]
        if c.get("blurb"):
            lines += ["*%s*" % c["blurb"], ""]
        lines += ["Evidence: %s" % c["reason"], ""]
        if c.get("working_name"):
            lines += ["Rule name was \"%s\"." % c["working_name"], ""]
        lines += ["%d songs. Sound coherence %.2f (random %.2f), taste fit %.0f%%, skip risk %.2f, final score %.3f." % (
            m["songs"], m["coherence"], doc["base_coherence"], 100 * m["fit"], m["skip_risk"], c["score"])]
        if "cost_after" in fl:
            lines += ["Order: %s arc, average transition cost %.2f (ranked order was %.2f), %.0f%% of transitions tempo-compatible, %d same-artist "
                      "neighbours." % (fl["arc"], fl["cost_after"], fl["cost_before"], 100 * fl["tempo_match"], fl["same_artist_pairs"])]
        elif fl.get("error"):
            lines += ["Order: ranked order kept (%s)." % fl["error"]]
        lines += ["", "| # | Song | Artist | Why |", "| --- | --- | --- | --- |"]
        for n, s in enumerate(c["song_rows"][:10], 1):
            lines.append("| %d | %s | %s | %s |" % (n, recommend.markdown_cell(s["title"]), recommend.markdown_cell(s["artist"]),
                                                    recommend.markdown_cell(s["why"])))
        if len(c["song_rows"]) > 10:
            lines.append("| | ... %d more in brain-slate.json | | |" % (len(c["song_rows"]) - 10))
        lines.append("")
    lines += ["## Naming and checks", ""] + ["- %s" % n for n in nm.get("notes", [])]
    for v in doc.get("vetoes", []):
        lines.append("- Model doubt about \"%s\" (%s): %s" % (v["name"], v["issue"], v["action"]))
    lines += ["", "## Considered but not chosen", ""]
    for r in doc["rejected"]:
        lines.append("- **%s** (%s): %s" % (r["name"], r["type"], r["why"]))
    if doc["errors"]:
        lines += ["", "## Generator errors", ""] + ["- %s" % e for e in doc["errors"]]
    return "\n".join(lines) + "\n"


def build(now=None, debug=False, use_llm=True, local_only=True):
    now = float(now or time.time())
    build_context(now)
    concepts, errors = [], []
    for g in GENERATORS:
        try:
            concepts += g()
        except Exception as e:                                # one broken generator must not stop the slate
            errors.append("%s: %s: %s" % (g.__name__, type(e).__name__, e))
    reg = brainreg.load()
    blocked = brainreg.blocked(reg, now)
    pre = [(c, blocked[c["key"]]) for c in concepts if c["key"] in blocked]
    concepts = [c for c in concepts if c["key"] not in blocked]
    slots = brainreg.slots(reg)
    C["limit"] = max(1, min(MAX_LISTS, slots["brain_slots"]))
    C["bonus"] = brainreg.type_bonus(reg, now)
    C["pinned_keys"] = {e["key"] for e in brainreg.pinned_entries(reg)}
    slate, rejected = choose_slate(concepts)
    rejected += pre
    naming, vetoes = finish_slate(slate, rejected, use_llm, local_only)
    for c in slate:                                           # a kept list or a name you typed keeps its name
        e = reg["lists"].get(c["key"]) or {}
        if (e.get("name_locked") or e.get("pinned")) and e.get("name") and e["name"] != c["name"]:
            c["name"], c["name_source"] = e["name"], "you"
        elif c["type"] == "rotation" and c.get("working_name"):            # New in your rotation keeps its rule name
            c["name"], c["name_source"] = c.pop("working_name"), "rule"
    here = {c["key"] for c in slate}
    missing = [e.get("name") or e["key"] for e in brainreg.pinned_entries(reg) if e["key"] not in here]
    if missing:
        naming["notes"].append("Kept, but not on today's slate (no usable evidence today): " + ", ".join(missing))
    naming["notes"].append("Slate limit %d = cap %d minus %d fixed and %d adopted playlists" % (
        C["limit"], slots["cap"], slots["fixed"], slots["adopted"]))
    hist = C["data"]["history"]
    doc = {"generated": int(now), "built_at": datetime.fromtimestamp(now, TZ).strftime("%a %d %b %Y, %H:%M"), "mode": "shadow",
           "evidence": {"plays": hist["plays"], "active_days": hist["active_days"], "distinct_songs": hist["distinct_songs"],
                        "daypart": C["data"]["daypart"]},
           "base_coherence": round(C["base_coh"], 3), "errors": errors,
           "slate": [], "rejected": [{"name": c["name"], "type": c["type"], "why": why, "score": c.get("score")} for c, why in rejected]}
    for c in slate:
        c["song_rows"] = song_rows(c)
        doc["slate"].append({k: c[k] for k in ("rank", "slot", "type", "key", "name", "reason", "strength", "facts", "metrics", "score", "song_rows")})
        for k in ("blurb", "working_name", "name_source", "model_doubt", "flow"):
            if c.get(k):
                doc["slate"][-1][k] = c[k]
    doc["naming"], doc["vetoes"] = naming, vetoes
    doc["slots"] = slots
    if debug:
        for c in sorted(concepts, key=lambda c: -c.get("score", 0)):
            print("%-10s %-34s songs %2d score %s %s" % (c["type"], c["name"][:34], len(c["songs"]), c.get("score"), c.get("metrics", {})))
    return doc


def min_lists(owner, limit):
    """Fewest lists a slate needs before it replaces the old one: 3 for the owner, 1 for listeners, never more than the slate
    limit. 14 Dec 2026 (item 36c): the owner's playlist limit left room for one brain list from 30 Nov, the floor stayed at 3,
    and every night failed with "only 1 lists qualified"."""
    return min(3, max(1, int(limit or 1))) if owner else 1


def too_few_message(n, floor, slots, limit):
    """Why the slate was not saved, naming the limit so the fix (Listeners > Playlist cap) is findable."""
    return ("only %d list%s qualified, %d needed; the previous slate was kept. Your playlist limit %s leaves room for %d brain "
            "list%s (%s fixed and %s adopted playlists count against it); raise 'Playlist cap' on the Listeners page for more."
            % (n, "" if n == 1 else "s", floor, slots.get("cap", "?"), limit, "" if limit == 1 else "s",
               slots.get("fixed", "?"), slots.get("adopted", "?")))


def save(doc):
    OUT.mkdir(parents=True, exist_ok=True)
    digest.atomic_write(SLATE_JSON, json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    digest.atomic_write(SLATE_MD, render(doc))
    HIST.mkdir(parents=True, exist_ok=True)
    (HIST / ("slate-%s.json" % time.strftime("%Y%m%d-%H%M%S"))).write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    for old in sorted(HIST.glob("slate-*.json"))[:-30]:
        try:
            old.unlink()
        except OSError:
            pass


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Shadow slate: which playlists the brain would make today (writes only digest files).")
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--no-llm", action="store_true", help="rule names only")
    ap.add_argument("--local-only", action="store_true", help="never use FreeLLMAPI (the default since 21 Nov 2026)")
    ap.add_argument("--allow-cloud", action="store_true",
                    help="owner only: let FreeLLMAPI name the lists when the local model fails (sends top artists and played share)")
    a = ap.parse_args()
    if brainreg.load().get("freeze"):
        print("curator: the brain is frozen (dashboard switch); the slate was left as it is")
        return
    t = time.time()
    # 21 Nov 2026 (multi-user plan 5.9, owner-approved default q6): list facts are derived from listening, so they never go
    # to a cloud model by default, for anyone. Only the owner can opt back in with --allow-cloud.
    # 21 Dec 2026 (roadmap 63): putting a cloud service in Settings > AI models' "Playlist names" row is the owner's opt-in
    # too, as --allow-cloud is; still only for the owner's own lists.
    cloud_ok = a.allow_cloud or names_order() is not None
    local_only = a.local_only or not (cloud_ok and _users.current() == _users.OWNER_UID)
    try:
        doc = build(debug=a.debug, use_llm=not a.no_llm, local_only=local_only)
    except RuntimeError as e:
        if _users.current() == _users.OWNER_UID:
            raise
        print("curator [%s]: no slate yet (%s)" % (_users.current(), e))   # 21 Nov 2026: a new listener waits for plays
        return
    # 24 Nov 2026: a listener with a small library (u2: 78 songs) only ever qualified 2 lists, so every night exited 1 and
    # u2 never got a slate. Listeners now get whatever qualifies (1 or more); the owner keeps the 3-list floor.
    # 14 Dec 2026 (item 36c): ...but never more than the playlist limit leaves room for (min_lists).
    owner = _users.current() == _users.OWNER_UID
    limit = C.get("limit", MAX_LISTS)
    floor = min_lists(owner, limit)
    if len(doc["slate"]) < floor:
        if not owner:
            print("curator [%s]: no list qualified yet; the previous slate was kept" % _users.current())
            return
        sys.exit(too_few_message(len(doc["slate"]), floor, doc.get("slots") or {}, limit))
    save(doc)
    try:                                                      # remember what was proposed and judge older slates; never stops the run
        try:
            from sonomill.listening import skipdata
            ev = skipdata.events()
        except Exception:
            ev = []
        for line in brainreg.after_build(doc, time.time(), ev, len(C["ids"])):
            print("  " + line)
    except Exception as e:
        print("  registry not updated: %s: %s" % (type(e).__name__, e))
    print("curator: %d lists in %.0f s (%s); saved %s" % (len(doc["slate"]), time.time() - t,
                                                          ", ".join("%s [%s]" % (c["name"], c["slot"]) for c in doc["slate"]), SLATE_JSON))
    for e in doc["errors"]:
        print("  generator error:", e)
    for n in doc["naming"]["notes"]:
        print("  naming:", n)
    for v in doc["vetoes"]:
        print("  model doubt:", v["name"], "->", v["action"])


if __name__ == "__main__":
    try:
        main()
    except recommend.NoHistoryYet as e:      # 30 Nov 2026 (packaging): a new install, nothing to learn from yet
        print("nothing to do yet: %s" % e)
        sys.exit(3)          # "not ready": schedule.default.json lists 3 in this step's ok_exits; any other runner still sees it

