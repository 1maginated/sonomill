r"""radio.py - "Daily - Radio": songs that sound like what you have actually been playing.

How it works (roadmap step 3, first version):
  1. Seeds: your plays of the last 14 days from Navidrome, offline recovery and matched laptop YouTube
     listens. Navidrome's database is read from a COPY, never the live file. A play counts half as much
     for every 3 days of age; the 12 heaviest songs are the seeds.
  2. For each seed, its nearest songs by sound: the same vectors, blend and tempo filter as similar.py
     (general CLAP alone until MERT covers the library, then the 50/50 blend).
  3. A song's score adds up its similarity to every seed it is close to, weighted by that seed's weight.
     No single seed may supply more than a quarter of the mix. Songs played in the last 3 days, the seeds
     themselves and the last days' Radio picks are left out, so the list is music that sounds like your
     week but is not what you just heard.
  4. The picks are ordered as a chain: each song is followed by its closest not-yet-used neighbour.

daily-mixes.py calls draw() once per day (at the 4 AM flip); nothing here is heavy and nothing here
writes except --write below.

Preview by hand (system Python + numpy are enough):
  python -m sonomill.mixes.radio [--day YYYY-MM-DD] [--count 40] [--model auto|blend|clap_general|mert95m] [--genre 1.5]
                               [--write "Radio - preview"]     # also writes D:\Music\library\<name>.m3u8
"""
import sonomill.mixes   # first: puts the app folder on the import path
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import argparse
import json
import math
import random
import re
import shutil
import sqlite3
import sys
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

import numpy as np

from sonomill.discovery import similar  # noqa: E402  (vectors, blend, tempo filter)

NDB = Path(str(_sp.NDB))
TMP = Path(str(_sp.AI / r"tmp"))
PREFIX = _sp.MAIN_PREFIX
_YT_ID = re.compile(r"[A-Za-z0-9_-]{11}")
TRIAL_PREFIX = "Discovery Trial/"
STORE_PREFIX = "_store/"                              # songs only other listeners hold (multi-user, sources.py)
SOURCES_PREFIX = "Sources/"                           # the owner's SoundCloud / Bandcamp songs (extsources.py, 30 Nov 2026)
LISTENER_PREFIX = "songs/"                            # a listener's own library (/listeners/<uid>/songs, listener_library.py)
LIBROOT_STORE = Path(str(_sp.LIB / r"_store"))
from sonomill.core import songkey  # noqa: E402
from sonomill.tags.formats import EXTS  # noqa: E402
from sonomill.core import users as _users   # multi-user slice 3: this run's user's Discovery state; the owner's path is unchanged
DISCOVERY_STATE = _users.state_dir() / "discovery" / "state.json"
WINDOW_DAYS = 14          # plays older than this are ignored
HALF_LIFE = 3.0           # days: a play's weight halves every 3 days
N_SEEDS = 12
MIN_SEEDS = 3             # fewer than this and the mix is skipped until there is more history
EXCLUDE_DAYS = 3          # songs played this recently are not suggested back
PER_SEED_NEIGHBOURS = 80
MAX_SHARE = 0.25          # one seed may supply at most this share of the mix
MIN_TRACKS = 10
# 25 Dec 2026 (roadmap 76): Instant Mix also puts songs that share genres with the song it starts from higher, since a score on real
# plays said that helps. The same for Radio, for each seed song. 0 = off, by sound and tempo alone; similar_parts.MORE (1.5) = as strong as in
# Instant Mix. It stays 0 until radio_score.py says it helps Radio too: Radio starts from many songs and has its genre balance.
GENRE = 0.0


def _owner_kept_trial_ids():
    try:
        state = json.loads(DISCOVERY_STATE.read_text(encoding="utf-8"))
        return {vid for vid, row in (state.get("tracks") or {}).items()
                if row.get("owner_playlist") and row.get("status") == "kept"}
    except (OSError, ValueError, AttributeError):
        return set()


def read_plays(detail=None, uid=None):
    """[(epoch seconds, song id)] of one user (users.py uid; None = the owner) from Navidrome, offline recovery and
    matched YouTube listens."""
    TMP.mkdir(parents=True, exist_ok=True)
    from sonomill.core import ndread   # 21 Nov 2026: shared recent snapshot (review item 4)
    con = ndread.connect(src=NDB, row_factory=None)
    try:
        rows = con.execute("select s.submission_time, m.path from scrobbles s "
                           "join media_file m on m.id = s.media_file_id where s.user_id = ?",
                           (ndread.user_id(uid, con),)).fetchall()
    finally:
        con.close()
    out = []
    owner_kept = _owner_kept_trial_ids()
    # multi-user: a listener's plays are on the copies in their own library (songs/, listener_library.py); older ones on _store
    stores = (PREFIX, SOURCES_PREFIX) if (uid or _users.current()) == _users.OWNER_UID else (LISTENER_PREFIX, STORE_PREFIX)
    for t, p in rows:
        p = str(p).replace("\\", "/")
        if Path(p).suffix.lower() not in EXTS:
            continue
        key = songkey.of(p)
        if p.startswith(stores) or (p.startswith(TRIAL_PREFIX) and key in owner_kept):
            out.append((float(t), key))
    try:  # plays from the days the server was off, matched from AmpSonic's statistics (gapplays.py)
        from sonomill.listening import gapplays
        out += [(t, sid) for t, sid in gapplays.plays(now=None, uid=uid)]
    except Exception:
        pass
    youtube_count = 0
    try:  # completed laptop YouTube listens matched to a library file by video id or title/artist
        from sonomill.listening import ytlistens
        from sonomill.listening import digest
        yt = ytlistens.plays(now=None, uid=uid)
        # 1 Jan 2027: as in the digest, a browser play next to a play Navidrome counted is the same listen
        out, youtube_count = digest.merge_browser_plays(out, yt, {sid for _t, sid in yt})
    except Exception:
        pass
    try:  # 22 Dec 2026 (roadmap 48i step 3): the songs heard inside the video mixes this listener played
        from sonomill.listening import mixsongs
        out += mixsongs.plays(now=None, uid=uid)
    except Exception:
        pass
    if detail is not None:
        detail["youtube_plays"] = youtube_count
    return out


def pick_seeds(plays, now, uid=None, n=None):
    """-> ([(song id, weight)] heaviest first, ids played within EXCLUDE_DAYS, distinct songs in the window).
    uid: whose taste profile weights the seeds (users.py; None = this run's user). n: how many (None = N_SEEDS). Discovery
    asks for more and spreads them over the tastes (newsongs.spread_seeds)."""
    weight = defaultdict(float)
    recent = set()
    for t, sid in plays:
        age = max(0.0, (now - t) / 86400.0)
        if age <= WINDOW_DAYS:
            weight[sid] += 0.5 ** (age / HALF_LIFE)
        if age <= EXCLUDE_DAYS:
            recent.add(sid)
    distinct = len(weight)
    # 30 Nov 2026 (section B, taste.py): while the taste layer is on, a seed's weight follows its taste cluster's blended
    # (short + long) share, and a seed you have mostly skipped lately is dropped. Off or no fresh profile = as before.
    try:
        from sonomill.listening import taste
        prof = taste.profile(uid)
    except Exception:
        prof = None
    if prof:
        weight = {s: w * taste.seed_factor(prof, s) for s, w in weight.items()}
        weight = {s: w for s, w in weight.items() if w > 0}
    top = sorted(weight.items(), key=lambda kv: -kv[1])[:n or N_SEEDS]
    # 20 Nov 2026 (song families): a song played recently also rests its other versions (slowed, sped up, remix ...).
    try:
        fam = __import__("sonomill.tags.songid", fromlist=["_"]).family_map(uid)
        recent = recent | {m for s in list(recent) if s in fam for m in fam[s][2]}
    except Exception:
        pass
    return top, recent, distinct


def _ids(tracks):
    out = set()
    for t in tracks or ():
        t = str(t)
        if t.endswith(".mp3") or "/" in t:              # any library path (FULL PLAYLIST V2/, Sources/<platform>/ ...)
            t = Path(t).stem if t.endswith(".mp3") else t.rsplit("/", 1)[-1]
        out.add(t)
    return out


def likeness(seeds, ids, weights, mats, bpm, skip, shared=None, genre=0.0, per_seed=PER_SEED_NEIGHBOURS):
    """How much every song is like the seed songs: ({song: score}, {song: {seed: its part of that}}). Each seed brings its nearest
    `per_seed` songs with a fitting tempo. shared: similar_parts.Genres of `ids`, and genre: how strongly shared genres count, in
    units of how much the sound scores differ."""
    index = {i: k for k, i in enumerate(ids)}
    score, by_seed = defaultdict(float), defaultdict(lambda: defaultdict(float))
    for sid, wt in seeds:
        k = index[sid]
        sim = sum(wm * (mats[m] @ mats[m][k]) for m, wm in weights.items())
        same = shared.like(k) if shared and genre else None
        if same is not None:
            sim = sim + genre * float(sim.std()) * same
        order = [j for j in np.argsort(-sim) if j != k]
        ok = [j for j in order if similar.tempo_ok(bpm.get(sid), bpm.get(ids[j]))]
        if len(ok) >= per_seed:
            order = ok
        taken = 0
        for j in order:
            c = ids[j]
            if c in skip:
                continue
            s = float(sim[j])
            if s <= 0:
                break
            score[c] += wt * s
            by_seed[c][sid] += wt * s
            taken += 1
            if taken >= per_seed:
                break
    return score, by_seed


def shortlist(ranked, by_seed, count, genres_of=None, gcap=None):
    """The first `count` songs of `ranked` (best first) without too many from one seed or, with gcap, of one genre.
    -> (songs, how many the genre balance passed over)"""
    from sonomill.mixes import calibrate
    cap, used, gused = max(2, math.ceil(count * MAX_SHARE)), defaultdict(int), defaultdict(int)
    chosen, held = [], 0
    for c in ranked:
        main = max(by_seed[c], key=by_seed[c].get)
        if used[main] >= cap:
            continue
        if gcap is not None and not calibrate.allowed(c, genres_of, gused, gcap):
            held += 1
            continue
        used[main] += 1
        if gcap is not None:
            calibrate.take(c, genres_of, gused)
        chosen.append(c)
        if len(chosen) >= count:
            break
    if len(chosen) < count:  # top up from the rest if the caps left gaps
        have = set(chosen)
        chosen += [c for c in ranked if c not in have][:count - len(chosen)]
    return chosen, held


def known_genres(ids, res):
    """{song: [genre]}: the files' Genre field (Gym included), else what the genre tagger found (res)."""
    from sonomill.mixes import calibrate
    tags = calibrate.library_genres(_sp.MUSIC / "daily-mixes-cache.json")
    return {i: (tags.get(i) or res.get(i, {}).get("genres") or []) for i in ids}


def shared_genres(ids, genres_of):
    from sonomill.audio import similar_parts
    return similar_parts.Genres(ids, range(len(ids)), genres_of)


def genre_caps(plays, now, ids, genres_of, count):
    """Most songs of each genre in a list of `count`: its share of the last months' plays, blended with the library (calibrate.py)."""
    from sonomill.mixes import calibrate
    long_plays = [sid for t, sid in plays if now - t <= calibrate.LONG_DAYS * 86400]
    return calibrate.caps(calibrate.target(long_plays, ids, genres_of), count)


def draw(day, recent_radio=(), count=40, model="auto", weight=0.5, now=None, detail=None, uid=None, genre=None):
    """-> (tracks as 'FULL PLAYLIST V2/<id>.mp3', title, note). tracks is [] (and note says why) when it cannot be built.
    uid: whose listening seeds it (users.py; None = the owner). genre: how strongly shared genres count (None = GENRE)."""
    genre = GENRE if genre is None else genre
    now = now or time.time()
    play_sources = {}
    try:
        plays = read_plays(play_sources, uid=uid)
    except Exception as e:
        return [], "", "could not read Navidrome's play history (%r)" % (e,)
    seeds, played_recent, distinct = pick_seeds(plays, now, uid=uid)
    if len(seeds) < MIN_SEEDS:
        return [], "", "not enough listening history yet (%d distinct songs played in the last %d days, need %d)" % (
            distinct, WINDOW_DAYS, MIN_SEEDS)
    try:
        weights, vnote = similar.pick_models(model, weight)
        ids, mats = similar.build(list(weights))
    except Exception as e:
        return [], "", "could not load the song vectors (%r)" % (e,)
    if not ids:
        return [], "", "no song has sound data yet, and Radio is built from it"
    index = {i: k for k, i in enumerate(ids)}
    seeds = [(s, w) for s, w in seeds if s in index]
    if len(seeds) < MIN_SEEDS:
        return [], "", "only %d of the seed songs have vectors yet" % len(seeds)

    aud = similar.read_jsonl(similar.AUDIO)
    bpm = {i: float(o["bpm"]) for i, o in aud.items() if o.get("bpm")}
    skip = {s for s, _ in seeds} | played_recent | _ids(recent_radio) | set(__import__("sonomill.mixes.video_mixes", fromlist=["_"]).stems())   # 20 Nov 2026: no video mixes or loops (mixlist.py)

    res, genres_of = similar.read_jsonl(similar.RESULTS), None
    try:
        genres_of = known_genres(ids, res)
    except Exception:
        pass
    score, by_seed = likeness(seeds, ids, weights, mats, bpm, skip, shared_genres(ids, genres_of) if genre and genres_of else None, genre)

    snote = ""
    try:  # songs you skipped lately: a lower score for them and for songs that sound like them (skipdata.py)
        from sonomill.listening import skipdata
        if skipdata.ENABLED and skipdata.dislikes(uid=uid):
            down = 0
            for c in list(score):
                f = skipdata.factor(c, uid=uid)
                if f < 1.0:
                    score[c] *= f
                    down += 1
            neg = [(s, w) for s, w in skipdata.top(10, skipdata.NEG_MIN, uid=uid) if s in index]
            cut = 0
            if neg:  # a negative seed works like a positive one, pointing the other way: only its nearest
                #          neighbours lose score, and at most as much as one average seed would add
                mean_seed = sum(wt for _, wt in seeds) / len(seeds)
                pen = defaultdict(float)
                for sid, w in neg:
                    k = index[sid]
                    sim = sum(wm * (mats[m] @ mats[m][k]) for m, wm in weights.items())
                    taken = 0
                    for j in np.argsort(-sim):
                        if j == k:
                            continue
                        s = float(sim[j])
                        if s <= 0 or taken >= PER_SEED_NEIGHBOURS:
                            break
                        taken += 1
                        c = ids[j]
                        if c in score:
                            pen[c] += min(w, 1.0) * s
                for c, p in pen.items():
                    score[c] -= skipdata.NEIGHBOUR_STRENGTH * mean_seed * p
                for c in [c for c, v in score.items() if v <= 0]:
                    del score[c]
                    cut += 1
            snote = "; skips: %d songs down-weighted, %d negative seeds, %d dropped" % (down, len(neg), cut)
    except Exception:
        pass

    rng = random.Random("radio|%s" % day)
    for c in score:  # +-3 percent, fixed for the day, so near-ties do not always fall the same way
        score[c] *= 1 + rng.uniform(-0.03, 0.03)
    fnote = ""
    try:
        from sonomill.mixes import freshness
        if freshness.ENABLED:
            for c in score:  # slight lean to newer songs: weight 0.6 to 1.0 (freshness.py, newness-led mix)
                score[c] *= freshness.weight(c, "Daily - Radio")
            fnote = "; slight preference for newer songs"
    except Exception:
        pass
    ranked = sorted(score.items(), key=lambda kv: -kv[1])
    try:  # 11 Dec 2026: one version of a song per Radio list (the best-scored one), songid.family_map()
        sid_mod = __import__("sonomill.tags.songid", fromlist=["_"])
        ranked = sid_mod.one_per_family(ranked, sid_mod.family_map(uid), key=lambda kv: kv[0])
    except Exception:
        pass
    # 9 Dec 2026 (roadmap item 12, calibrate.py): no genre may take more of Radio than its long-term share of your plays
    # (blended with the library) plus 10 points, so a few days of one genre cannot snowball. RADIO_CALIBRATE=0 = as before.
    gcap = None
    try:
        from sonomill.mixes import calibrate
        if calibrate.ENABLED:
            gcap = genre_caps(plays, now, ids, genres_of, count)
    except Exception:
        gcap = None
    chosen, held = shortlist([c for c, _ in ranked], by_seed, count, genres_of, gcap)
    cnote = "; genre balance: %d over-represented songs passed over" % held if gcap is not None else ""
    if genre and genres_of:
        cnote += "; shared genres count"
    if len(chosen) < MIN_TRACKS:
        return [], "", "only %d songs qualified" % len(chosen)

    # order as a chain: start from the best-scoring song, always step to the closest unused one
    idx = [index[c] for c in chosen]
    S = sum(wm * (mats[m][idx] @ mats[m][idx].T) for m, wm in weights.items())
    order, left = [0], set(range(1, len(idx)))
    while left:
        cur = order[-1]
        nxt = max(left, key=lambda j: S[cur, j])
        order.append(nxt)
        left.remove(nxt)
    chosen = [chosen[i] for i in order]

    gw = defaultdict(float)
    for sid, wt in seeds:
        for g in (res.get(sid, {}).get("genres") or [])[:2]:
            gw[g] += wt
    top_g = [g for g, _ in sorted(gw.items(), key=lambda kv: -kv[1])[:2]]
    title = "Daily - Radio" + (" - " + ", ".join(top_g) if top_g else "")
    note = "%s; %d seed songs from %d distinct plays; %d matched YouTube plays; tempo filter on" % (
        vnote, len(seeds), distinct, play_sources.get("youtube_plays", 0)) + fnote + snote + cnote
    if detail is not None:
        detail.update(seeds=seeds, score=dict(score), by_seed={c: dict(v) for c, v in by_seed.items()},
                      models=weights, bpm=bpm, play_sources=play_sources)
    return [_track_path(c) for c in chosen], title, note


def _track_path(sid):
    """Library-relative path for a chosen song: 'FULL PLAYLIST V2/<id>.mp3' as always for the owner; for another listener
    the song may live in library\\_store (multi-user), where daily-mixes.py looks for it."""
    if _users.current() != _users.OWNER_UID and (LIBROOT_STORE / (sid + ".mp3")).exists():
        return STORE_PREFIX + sid + ".mp3"
    if not _YT_ID.fullmatch(sid):                     # 30 Nov 2026: a SoundCloud / Bandcamp song lives under Sources/
        try:
            from sonomill.fetch import extsources
            rel = extsources.library_rel(sid)
            if rel:
                return rel
        except Exception:
            pass
    return PREFIX + sid + ".mp3"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="Preview the Daily - Radio mix (read-only unless --write).")
    ap.add_argument("--day", default=date.today().isoformat())
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--model", default="auto", choices=("auto", "blend") + similar.MODELS)
    ap.add_argument("--weight", type=float, default=0.5)
    ap.add_argument("--genre", type=float, default=None, help="how strongly shared genres count: 0 = not, 1.5 = as in Instant Mix (default: what Radio does now)")
    ap.add_argument("--write", default="", help='also write D:\\Music\\library\\<name>.m3u8, e.g. "Radio - preview"')
    a = ap.parse_args()
    d = {}
    recent = []
    try:  # 9 Dec 2026: leave out the last days' Radio picks, as the live 4 AM draw in daily-mixes.py does
        st = json.loads(Path(_users.state_path("daily-mixes-state.json", legacy=str(_sp.MUSIC / "daily-mixes-state.json")))
                        .read_text(encoding="utf-8"))
        day0 = date.fromisoformat(a.day)
        for d_, trk in ((st.get("history") or {}).get("Daily - Radio") or {}).items():
            try:
                if 0 < (day0 - date.fromisoformat(d_)).days <= 2:
                    recent += trk
            except ValueError:
                pass
    except Exception:
        pass
    tracks, title, note = draw(a.day, recent, count=a.count, model=a.model, weight=a.weight, detail=d, genre=a.genre)
    if not tracks:
        sys.exit("no Radio mix: " + note)
    meta, res = similar.read_jsonl(similar.META), similar.read_jsonl(similar.RESULTS)
    t = lambda i: (meta.get(i, {}).get("title") or i)[:70]
    g = lambda i: ", ".join(res.get(i, {}).get("genres") or [])
    b = lambda i: "%.0f" % d["bpm"][i] if i in d["bpm"] else "?"
    print(note)
    print("\nSEEDS (what you have been playing, heaviest first)")
    for sid, wt in d["seeds"]:
        print("  %5.2f  %s  [%s]  %s BPM" % (wt, t(sid), g(sid), b(sid)))
    print("\n%s  (%d songs, in play order)" % (title, len(tracks)))
    for n, tr in enumerate(tracks, 1):
        sid = Path(tr).stem
        main_seed = max(d["by_seed"][sid], key=d["by_seed"][sid].get)
        print("%2d  %s  [%s]  %s BPM   <- like: %s" % (n, t(sid), g(sid), b(sid), t(main_seed)[:34]))
    if a.write:
        out = similar.LIBROOT / (a.write + ".m3u8")
        out.write_text("#EXTM3U\n#PLAYLIST:" + a.write + "\n" + "\n".join(tracks) + "\n", encoding="utf-8")
        print("\nwrote", out)


if __name__ == "__main__":
    main()
