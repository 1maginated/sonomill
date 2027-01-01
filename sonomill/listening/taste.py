#!/usr/bin/env python3
r"""taste.py - the per-user taste layer in Sonomill (section B, merged 30 Nov 2026 from prototypes/taste-layer).

What it adds
  Every night, for the user this process runs for (users.current(), env SONO_UID), it turns that user's listening into two
  fading memories per song (short: half-life 2 days, long: 90 days), groups the played songs into taste clusters by sound
  (the same CLAP+MERT blend recommend.py uses), and blends 30% short / 70% long into each cluster's share of the user's taste.
  A cluster that suddenly takes a big share of the last few days (a "burst") gets a "New in your rotation" mix the next
  morning; months of taste are never wiped out by one binge. The maths lives in taste_layer\ (no Sonomill imports there);
  this file only gathers the inputs and saves the result.

  Inputs (all this user's own):
    full plays      Navidrome scrobbles, matched browser plays (ytlistens.plays, deduplicated against scrobbles exactly as
                    digest.merge_browser_plays does), the songs heard inside video mixes (mixsongs.py) and the owner's
                    recovered gap plays
    skips           exact stop points from the Sonomill Bridge plugin (digest\playback-events.jsonl, "ended" with skipped),
                    then skipdata.py's judged skips for anything the plugin did not see; under 30 s counts -0.5, later +0.3
    likes / bans    a star counts as a like (+3), a 1-star rating as a ban (-5)
    mix votes       "More / Less like this" on a mix (sonoweb/mixfeedback.py): each of its songs +0.6 or -0.6, fading
                    with a 21-day half-life (14 Dec 2026, item 28b)

  Outputs (per user, in users.state_dir()):  taste-profile.json (read by recommend.py, radio.py and curator.py),
  taste-state.json (cluster centres and burst timers kept between nights) and taste-report.md (what it saw, for people).

Where it is used (only while the switch is on and the profile is under max_age_hours old; otherwise everything behaves
exactly as before):
  recommend.py  each song's cluster preference is blended with how well it fits the taste clusters (recommend_weight), so
                the brain scores that steer the Daily mixes, the brain's playlists and Discovery lean to the blended taste
  radio.py      Radio and Discovery seeds are weighted by their cluster's blended share (radio_weight); a seed you have
                mostly skipped lately is dropped
  curator.py    the "New in your rotation" list joins the brain's playlist slate first (rotation_playlist)

Settings: the "taste" block of dashboard\config.json (example in docs/public/config.example.json). "enabled" is the switch
(env SONO_TASTE_ENABLED=0/1 wins); every TasteConfig number in taste_layer\config.py can be set there by name.
Never writes a music file, tag, playlist or Navidrome row.

Run:  python -m sonomill.listening.taste                 nightly build (does nothing while the switch is off; --force builds anyway)
      python -m sonomill.listening.taste --dry-run       build without saving, and compare tomorrow's lists with today's (digest\taste-dryrun.md)
      python -m sonomill.listening.taste --show          print the saved profile
"""
import sonomill.listening  # noqa: F401,E402  (puts the app folder on the import path)
import sonopaths as _sp
import argparse
import sys
import json
import os
import time
from dataclasses import asdict, fields
from datetime import datetime, timezone

from taste_layer import Event, TasteConfig, Track, UserState, run_nightly

PROFILE_NAME = "taste-profile.json"
STATE_NAME = "taste-state.json"
REPORT_NAME = "taste-report.md"
PLAYBACK_EVENTS = _sp.NAV / "digest" / "playback-events.jsonl"
CONFIG_FILE = _sp.NAV / "dashboard" / "config.json"          # tests point this at a temp file
SAME_PLAY_S = 30               # a scrobble this close to the time between a play's start and its exact stop belongs to that play
PLUGIN_MATCH_S = 15 * 60       # a judged skip this close to an exact plugin stop of the same song is that same stop
LIKE_AGE_DAYS = 30.0           # a star with no date counts as given this long ago

# The Sonomill glue settings. Every TasteConfig field can be set in the same block too.
DEFAULTS = {
    "enabled": False,            # the switch
    "recommend_weight": 0.5,     # 0 = recommend.py ignores the taste layer, 1 = cluster preference comes only from it
    "radio_weight": 0.4,         # how much a seed's cluster share moves its Radio/Discovery weight (0 = not at all)
    "rotation_playlist": True,   # put "New in your rotation" on the brain's playlist slate
    "max_age_hours": 36.0,       # an older profile is ignored (the old behaviour returns by itself)
    "fit_floor": 0.20,           # a song must sound at least this close to a cluster centre to count as fitting it
}
# Sonomill's starting tuning where it differs from the prototype's synthetic-data defaults. The library's CLAP+MERT vectors are
# centred (similar.centred), so two random songs score about 0 and nearest neighbours about 0.6: the prototype's 0.80 made
# almost every song its own cluster. 0.35 gave 71 clusters for the owner's 699 played songs on 30 Nov 2026 (0.30: 52, 0.40: 117).
SONOMILL_TUNING = {"cluster_similarity": 0.35, "new_track_similarity": 0.30}
_cache = {"t": -1e9, "v": None}
_override = {"profile": None}    # set_override(): the dry run compares with and without a profile it has not saved


def _as_bool(v, default):
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("1", "true", "on", "yes"):
        return True
    if s in ("0", "false", "off", "no"):
        return False
    return default


def settings(refresh=False):
    """-> (glue settings dict, TasteConfig, [problems]). Defaults, then config.json "taste", then SONO_TASTE_ENABLED.
    A bad number is reported in problems and its default is used; this never raises."""
    now = time.monotonic()
    if not refresh and _cache["v"] is not None and now - _cache["t"] < 30:
        return _cache["v"]
    try:
        with open(CONFIG_FILE, encoding="utf-8-sig") as f:
            blk = json.load(f).get("taste") or {}
        if not isinstance(blk, dict):
            blk = {}
    except Exception:
        blk = {}
    glue, problems = dict(DEFAULTS), []
    known = {f.name for f in fields(TasteConfig)}
    tune = dict(SONOMILL_TUNING)
    for k, v in blk.items():
        if k.startswith("_"):
            continue
        if k == "enabled" or k == "rotation_playlist":
            glue[k] = _as_bool(v, glue[k])
        elif k in DEFAULTS:
            try:
                glue[k] = float(v)
            except (TypeError, ValueError):
                problems.append("%s: not a number (%r)" % (k, v))
        elif k in known:
            tune[k] = v
        else:
            problems.append("unknown taste setting %r" % k)
    env = os.environ.get("SONO_TASTE_ENABLED")
    if env is not None and env.strip():
        glue["enabled"] = _as_bool(env, glue["enabled"])
    try:
        cfg = TasteConfig(**tune)
    except (TypeError, ValueError) as e:
        problems.append("tuning ignored: %s" % e)
        cfg = TasteConfig()
    _cache.update(t=now, v=(glue, cfg, problems))
    return glue, cfg, problems


def enabled():
    return bool(settings()[0]["enabled"])


def set_override(profile):
    """profile dict = use it instead of the saved file; False = act as if there were none; None = normal."""
    _override["profile"] = profile


# ------------------------------------------------------------------------------------------------ inputs
def _parse_time(s):
    """Navidrome's starred_at ("2026-11-20 03:04:05.123+00:00", "...T...Z") -> unix seconds (UTC), None if unreadable."""
    from sonomill.core import ndread
    return ndread.nd_time(s)


def plugin_stops(rows, nd2vid, keep):
    """[(stop time, song id, seconds played)] for plugin "ended" records marked skipped, of this user's rows only."""
    out = []
    for r in rows:
        if not keep(r):
            continue
        e = r.get("ended") or {}
        if not e.get("skipped"):
            continue
        sid = nd2vid.get(str(e.get("navidrome_id") or ""))
        if not sid:
            continue
        try:
            pos = max(0.0, float(e.get("position_ms") or 0) / 1000.0)
            t = float(r.get("received") or 0)
        except (TypeError, ValueError):
            continue
        if t > 0:
            out.append((t, sid, pos))
    return out


def gather_events(scrobbles, browser, gap, judged, stops, stars, bans, now, merge=None):
    """Pure: the taste-layer Events from one user's evidence.
    scrobbles/browser/gap: [(t, sid)] full plays; judged: skipdata events ({"t","id","outcome","listened"});
    stops: plugin_stops(); stars: {sid: starred time or None}; bans: {sid}. merge(server, browser) -> (plays, n_added).
    -> (events, counts)."""
    if merge is None:
        def merge(server, extra):
            return sorted(list(server) + list(extra)), len(extra)
    plays, n_browser = merge(scrobbles, browser)
    # 1 Jan 2027: a song stopped after it was scrobbled is one listen, and the plugin knows how far it got
    plays = [(t, sid) for t, sid in plays
             if not any(s == sid and x - pos - SAME_PLAY_S <= float(t) <= x + SAME_PLAY_S for x, s, pos in stops)]
    ev = [Event(sid, float(t), "play") for t, sid in plays]
    ev += [Event(sid, float(t), "play") for t, sid in gap]
    exact = {}
    for t, sid, pos in stops:
        exact.setdefault(sid, []).append(t)
        ev.append(Event(sid, float(t) - pos, "play", pos))
    n_judged = 0
    for e in judged:
        if e.get("outcome") != "skipped" or e.get("listened") is None:
            continue
        t, sid = float(e["t"]), e["id"]
        if t > now:
            continue
        if any(abs((t + float(e["listened"])) - x) <= PLUGIN_MATCH_S for x in exact.get(sid, ())):
            continue                                  # the plugin already gave the exact stop point
        ev.append(Event(sid, t, "play", float(e["listened"])))
        n_judged += 1
    for sid, t in stars.items():
        ev.append(Event(sid, float(t) if t else now - LIKE_AGE_DAYS * 86400, "like"))
    ev += [Event(sid, now - 1.0, "ban") for sid in bans]
    ev = [e for e in ev if e.ts <= now]
    ev.sort(key=lambda e: (e.ts, e.track_id))
    return ev, {"scrobbles": len(scrobbles), "browser_added": n_browser, "gap": len(gap), "plugin_skips": len(stops),
                "judged_skips": n_judged, "likes": len(stars), "bans": len(bans)}


def build_tracks(songs, ids, matrix, skip_ids=()):
    """{sid: Track} for the user's library songs that have vectors (video mixes and loops left out)."""
    index = {sid: k for k, sid in enumerate(ids)}
    skip = set(skip_ids)
    out = {}
    for sid, s in songs.items():
        if sid in skip:
            continue
        k = index.get(sid)
        genres = tuple(s.get("genres") or ())
        out[sid] = Track(sid, s.get("artist") or "", s.get("title") or "", genres[0] if genres else "", genres,
                         float(s.get("duration") or 210.0) or 210.0, matrix[k] if k is not None else None)
    return out


def collect(now, uid=None):
    """Read everything for one user. -> (events, tracks, counts, extra) where extra holds ids/index/matrix for the dry run."""
    from sonomill.listening import digest
    from sonomill.discovery import recommend
    from sonomill.listening import skipdata
    from sonomill.core import users
    uid = uid or users.current()
    db = digest.load_db(uid)
    songs, nd2vid = digest.build_songs(db)
    scrobbles = [(float(t), digest.vid_of(p)) for t, p in db["plays"]]
    scrobbles = [(t, s) for t, s in scrobbles if s in songs]
    try:
        from sonomill.listening import ytlistens
        browser = [(float(t), s) for t, s in ytlistens.plays(now, uid=uid) if s in songs]
    except Exception:
        browser = []
    try:  # 22 Dec 2026 (roadmap 48i step 3): the songs heard inside the video mixes this listener played
        from sonomill.listening import mixsongs
        inside = [(float(t), s) for t, s in mixsongs.plays(now, uid=uid) if s in songs]
    except Exception:
        inside = []
    try:
        from sonomill.listening import gapplays
        gap = [(float(t), s) for t, s in gapplays.plays(now, uid=uid) if s in songs]
    except Exception:
        gap = []
    try:
        judged = [e for e in skipdata.events(uid) if e.get("id") in songs]
    except Exception:
        judged = []
    try:
        keep = users.feed_filter(uid)
        rows = skipdata.read_events(PLAYBACK_EVENTS)   # 22 Dec 2026: _read_rows() dropped them all
        stops = plugin_stops(rows, nd2vid, keep)
    except Exception:
        stops = []
    stars, bans = _stars_and_bans(uid, nd2vid, db)
    try:  # 11 Dec 2026 (songid.py): liking a slowed, sped-up or nightcore version also likes its original
        from sonomill.tags import songid
        stars = songid.carry_likes(stars, songid.original_map(uid))
    except Exception:
        pass
    ids, index, matrix, _w, vnote = recommend.vector_data()
    try:
        skip_ids = __import__("sonomill.mixes.video_mixes", fromlist=["_"]).stems()
    except Exception:
        skip_ids = ()
    tracks = build_tracks(songs, ids, matrix, skip_ids)
    events, counts = gather_events(scrobbles, sorted(browser + inside), gap, judged, stops, stars, bans, now,
                                   merge=lambda a, b: digest.merge_browser_plays(a, b, songs))
    picks = onboarding_events(uid, now, tracks)
    votes = mix_events(uid, now, tracks, nd2vid)
    if picks or votes:
        events = sorted(list(events) + picks + votes, key=lambda e: (e.ts, e.track_id))
    counts["mix_songs"] = len(inside)
    counts["onboarding_picks"] = len(picks)
    counts["mix_votes"] = len(votes)
    counts["vectors"] = vnote
    counts["library_tracks"] = len(tracks)
    return events, tracks, counts, {"songs": songs, "ids": ids, "index": index, "matrix": matrix}


def onboarding_events(uid, now, tracks):
    """30 Nov 2026: the listener's onboarding picks (sonoweb/onboarding.py) as "pick" Events with their own weight and
    half-life, for songs in their library only. [] when the listener page was never used or anything fails."""
    try:
        from sonoweb import onboarding
        rows = onboarding.taste_events(uid, now)
    except Exception:
        return []
    return [Event(sid, float(t), "pick", None, float(w), float(hl)) for sid, t, w, hl in rows if sid in tracks]


def mix_events(uid, now, tracks, nd2vid):
    """14 Dec 2026 (item 28b): "More / Less like this" on a mix (sonoweb/mixfeedback.py) as "pick" Events, one per song,
    with their own weight and half-life, for songs in this library only. [] when never used or anything fails."""
    try:
        from sonoweb import mixfeedback
        rows = mixfeedback.taste_events(uid, now)
    except Exception:
        return []
    out = []
    for nd_id, t, w, hl in rows:
        sid = nd2vid.get(nd_id)
        if sid in tracks:
            out.append(Event(sid, float(t), "pick", None, float(w), float(hl)))
    return out


def _stars_and_bans(uid, nd2vid, db):
    """({sid: starred time}, {sid rated 1 star}). Star times come from the annotation table when it has them."""
    stars, bans = {}, set()
    times = {}
    try:
        from sonomill.core import ndread
        con = ndread.connect(row_factory=None)
        try:
            for mid, at in con.execute("select item_id, starred_at from annotation where item_type = 'media_file' "
                                       "and user_id = ? and starred = 1", (ndread.user_id(uid, con),)):
                times[mid] = _parse_time(at)
        finally:
            con.close()
    except Exception:
        pass
    for mid, _pc, st, rate in db["ann"]:
        sid = nd2vid.get(mid)
        if not sid:
            continue
        if st:
            stars[sid] = times.get(mid)
        if int(rate or 0) == 1:
            bans.add(sid)
    return stars, bans


# ------------------------------------------------------------------------------------------------ the nightly run
def _state_path(uid=None):
    from sonomill.core import users
    return users.state_dir(uid) / STATE_NAME


def profile_path(uid=None):
    from sonomill.core import users
    return users.state_dir(uid) / PROFILE_NAME


def load_state(uid=None):
    try:
        return UserState.from_json(_state_path(uid).read_text(encoding="utf-8"))
    except Exception:
        return None


def cluster_labels(assign, tracks):
    """{cluster id: readable label}: its most common genre, plus the second when that is at least half as common
    ("Phonk / Hardstyle"); a label used twice gets a number ("Phonk 2"), strongest cluster first as given by `assign` order."""
    from collections import Counter, defaultdict
    genres = defaultdict(Counter)
    order = []
    for tid, cid in assign.items():
        if cid not in genres:
            order.append(cid)
        t = tracks.get(tid)
        for g in ((t.tags or (t.genre,)) if t else ()):
            if g:
                genres[cid][g] += 1
    out, used = {}, Counter()
    for cid in order:
        top = genres[cid].most_common(2)
        if not top:
            base = "Mixed"
        elif len(top) > 1 and top[1][1] * 2 >= top[0][1]:
            base = "%s / %s" % (top[0][0], top[1][0])
        else:
            base = top[0][0]
        used[base] += 1
        out[cid] = base if used[base] == 1 else "%s %d" % (base, used[base])
    return out


def to_profile(result, cfg, glue, counts, uid, tracks=None):
    """The JSON the other scripts read. Centroids are rounded to keep the file small."""
    clusters = []
    ranked = {c.cluster_id: i for i, c in enumerate(result.clusters)}
    labels = cluster_labels(dict(sorted(result.assign.items(), key=lambda kv: ranked.get(kv[1], 1e9))), tracks or {})
    for m in result.mixes:
        m.label = labels.get(m.cluster_id, m.label)
        m.name = m.name.split(":")[0] + ": " + m.label
    for c in result.clusters:
        c.label = labels.get(c.cluster_id, c.label)
        d = asdict(c)
        for k in ("short", "long", "short_share", "long_share", "blended", "window_skip_rate"):
            d[k] = round(float(d[k]), 5)
        clusters.append(d)
    tracks = {}
    for tid, cid in result.assign.items():
        s = result.stats[tid]
        tracks[tid] = [cid, round(s.short, 4), round(s.long, 4)]
    return {
        "as_of": int(result.as_of), "uid": uid, "built": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "settings": {k: glue[k] for k in DEFAULTS if k != "enabled"}, "tuning": asdict(cfg), "sources": counts,
        "clusters": clusters,
        "centroids": {cid: [round(float(x), 4) for x in v] for cid, v in result.state.centroids.items()},
        "tracks": tracks, "tag_weights": {k: round(v, 5) for k, v in result.tag_weights.items()},
        "mixes": [{"name": m.name, "kind": m.kind, "cluster_id": m.cluster_id, "label": m.label,
                   "weight": round(m.weight, 5), "tracks": [[t.track_id, t.familiar] for t in m.tracks]} for m in result.mixes],
    }


def build(now=None, uid=None, state=None, cfg=None, glue=None):
    """-> (profile dict, new UserState, tracks, extra). Writes nothing."""
    from sonomill.core import users
    uid = uid or users.current()
    now = float(now or time.time())
    g, c, _p = settings()
    glue, cfg = glue or g, cfg or c
    events, tracks, counts, extra = collect(now, uid)
    if state is None:
        state = load_state(uid)
    result = run_nightly(events, tracks, now, state, cfg)
    return to_profile(result, cfg, glue, counts, uid, tracks), result.state, tracks, extra


def save(profile, state, uid=None):
    from sonomill.listening import digest
    digest.atomic_write(profile_path(uid), json.dumps(profile, ensure_ascii=False) + "\n")
    digest.atomic_write(_state_path(uid), state.to_json() + "\n")
    from sonomill.core import users
    digest.atomic_write(users.state_dir(uid) / REPORT_NAME, render(profile))


def pct(x):
    return "%.1f%%" % (100.0 * float(x))


def render(p, title="Taste layer"):
    when = datetime.fromtimestamp(p["as_of"]).strftime("%a %d %b %Y, %H:%M")
    s = p["sources"]
    L = ["# %s" % title, "", "Built %s. Nothing in the library, its tags or Navidrome was changed." % when, "",
         "Evidence: %d scrobbles, %d extra browser plays, %d recovered gap plays, %d exact plugin skips, %d judged skips, "
         "%d songs heard inside mixes, %d stars, %d one-star bans; %d library songs with vectors (%s)." % (
             s.get("scrobbles", 0), s.get("browser_added", 0), s.get("gap", 0), s.get("plugin_skips", 0),
             s.get("judged_skips", 0), s.get("mix_songs", 0), s.get("likes", 0), s.get("bans", 0), s.get("library_tracks", 0), s.get("vectors", "")), "",
         "## Taste clusters (strongest 15)", "",
         "| Cluster | Songs | Short | Long | Blended | Burst | Mix |", "| --- | --- | --- | --- | --- | --- | --- |"]
    mix_of = {m["cluster_id"]: m["name"] for m in p["mixes"]}
    for c in p["clusters"][:15]:
        L.append("| %s (%s) | %d | %s | %s | %s | %s | %s |" % (
            c["label"], c["cluster_id"], c["n_tracks"], pct(c["short_share"]), pct(c["long_share"]), pct(c["blended"]),
            "yes" if c["is_burst"] else "no", mix_of.get(c["cluster_id"], "")))
    L += ["", "%d clusters in all." % len(p["clusters"]), "", "## Mixes", ""]
    for m in p["mixes"]:
        fam = sum(1 for _t, f in m["tracks"] if f)
        L.append("- **%s**: %d songs (%d played, %d new), %s of your taste" % (
            m["name"], len(m["tracks"]), fam, len(m["tracks"]) - fam, pct(m["weight"])))
    if not p["mixes"]:
        L.append("No cluster qualified for a mix yet.")
    near = [c for c in p["clusters"] if not c["is_burst"] and c["short_share"] >= 0.05][:3]
    if near:
        L += ["", "## Closest to a burst", ""]
        for c in near:
            L.append("- %s: %s" % (c["label"], "; ".join(c["burst_reasons"])))
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------------------------------ readers for other scripts
def profile(uid=None):
    """The saved profile, or None while the switch is off, the file is missing or older than max_age_hours."""
    o = _override["profile"]
    if o is False:
        return None
    if o is not None:
        return o
    glue = settings()[0]
    if not glue["enabled"]:
        return None
    try:
        p = json.loads(profile_path(uid).read_text(encoding="utf-8"))
    except Exception:
        return None
    if time.time() - float(p.get("as_of") or 0) > glue["max_age_hours"] * 3600:
        return None
    return p


def fit_scores(prof, ids, matrix, floor=None):
    """How well each song fits the blended taste -> ({sid: 0..1}, {sid: cluster id it fits best}). Fit = sum over clusters of
    blended share x closeness to the cluster centre above `floor`, scaled so the best-fitting song is 1."""
    import numpy as np
    floor = settings()[0]["fit_floor"] if floor is None else floor
    share = {c["cluster_id"]: float(c["blended"]) for c in prof.get("clusters", []) if c["blended"] > 0}
    cids = [c for c in share if c in prof.get("centroids", {})]
    if not cids or not len(ids):
        return {}, {}
    C = np.asarray([prof["centroids"][c] for c in cids], dtype=np.float32)
    C /= np.linalg.norm(C, axis=1, keepdims=True) + 1e-9
    w = np.asarray([share[c] for c in cids], dtype=np.float32)
    sims = np.asarray(matrix, dtype=np.float32) @ C.T
    close = np.clip((sims - floor) / max(1e-6, 1.0 - floor), 0.0, 1.0)
    contrib = close * w
    fit = contrib.sum(axis=1)
    top = float(fit.max()) if fit.size else 0.0
    if top <= 0:
        return {}, {}
    best = contrib.argmax(axis=1)
    return ({sid: float(fit[k] / top) for k, sid in enumerate(ids)},
            {sid: cids[int(best[k])] for k, sid in enumerate(ids) if fit[k] > 0})


def seed_factor(prof, sid, weight=None):
    """Multiplier for a Radio/Discovery seed: 0 for a song whose taste memory is net negative (mostly skipped), else
    (1 - weight) + weight x its cluster's blended share relative to the strongest cluster. Unknown songs get 1.0."""
    weight = settings()[0]["radio_weight"] if weight is None else weight
    row = (prof.get("tracks") or {}).get(sid)
    if not row:
        return 1.0
    cid, short, long_ = row
    if short + long_ <= 0:
        return 0.0
    shares = {c["cluster_id"]: float(c["blended"]) for c in prof.get("clusters", [])}
    top = max(shares.values(), default=0.0)
    rel = shares.get(cid, 0.0) / top if top > 0 else 1.0
    return (1.0 - weight) + weight * rel


def rotation_mixes(prof):
    return [m for m in (prof or {}).get("mixes", []) if m.get("kind") == "rotation"]


# ------------------------------------------------------------------------------------------------ CLI
def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Per-user taste layer (short and long fading memories, New in your rotation).")
    ap.add_argument("--force", action="store_true", help="build and save even while the switch is off")
    ap.add_argument("--dry-run", action="store_true", help="build without saving; compare with today (taste_dryrun.py)")
    ap.add_argument("--show", action="store_true", help="print the saved profile report")
    a = ap.parse_args(argv)
    glue, _cfg, problems = settings(refresh=True)
    for p in problems:
        print("taste setting problem:", p)
    if a.show:
        from sonomill.core import users
        try:
            print((users.state_dir() / REPORT_NAME).read_text(encoding="utf-8"))
        except OSError:
            print("no taste report yet")
        return 0
    if a.dry_run:
        from sonomill.listening import taste_dryrun
        return taste_dryrun.main()
    if not glue["enabled"] and not a.force:
        print("taste: switched off (dashboard\\config.json \"taste\": {\"enabled\": true}); nothing built")
        return 0
    t = time.time()
    try:
        prof, state, _tracks, _x = build()
    except RuntimeError as e:
        print("taste: nothing built (%s)" % e)
        return 0
    save(prof, state)
    print("taste: %d clusters, %d mixes (%s) in %.0f s" % (len(prof["clusters"]), len(prof["mixes"]),
                                                          ", ".join(m["name"] for m in prof["mixes"]) or "none", time.time() - t))
    return 0


if __name__ == "__main__":
    sys.exit(main())
