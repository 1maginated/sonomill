#!/usr/bin/env python3
"""
daily-mixes.py - daily-rotating playlists plus auto-built genre/mood smart playlists for Navidrome.

What it does on every run (cheap: only changed files are re-read, and it prints
nothing when nothing changed, so it is safe to run every 8 minutes):

  1. Daily mixes   -> "Daily - *.m3u8" files. One fixed list per "day" that changes
                      at DAY_START_HOUR (4 AM), with a no-repeat cooldown per mix.
  2. Wild Card     -> a different theme every day (Sing-Along, Bass Boosted, Tempo Warp,
                      Genre Blends, Night Drive...). Edit THEMES to add your own.
  3. Audio moods   -> "Daily - Hype / Steady / Calm" built from the loudness, tempo etc.
                      that genre-tagger.py already cached in genre-audio.jsonl.
  4. Radio         -> "Daily - Radio.m3u8": songs that sound like what you have been playing
                      (built by C:\\navidrome\\radio.py from Navidrome's play history).
  4. Live smart playlists (.nsp) built from the genres that actually exist in your
                      library: "Genre - <name>", "Mood - Wind Down / Focus / Hype Mode".

Files are written next to your songs (the library folder). Navidrome imports them on
its normal scan. Only files this script owns are ever touched.

Requires:  pip install mutagen
"""
from __future__ import annotations

import os as _os, sys as _sys
def _sono_home():
    """release prep 30 Nov 2026: the project folder is SONO_NAV, else this folder when sonopaths.py is here (the published
    layout), else the path in sonomill-home.txt next to this script (the original server keeps these in its music folder)."""
    here = _os.path.dirname(_os.path.abspath(__file__))
    h = _os.environ.get("SONO_NAV")
    if not h and _os.path.exists(_os.path.join(here, "sonopaths.py")):
        h = here
    if not h:
        try:
            with open(_os.path.join(here, "sonomill-home.txt"), encoding="utf-8") as f:
                h = f.readline().strip()
        except OSError:
            pass
    return h or here
if _sono_home() not in _sys.path:
    _sys.path.append(_sono_home())
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import argparse
import json
import os
import random
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

try:
    from mutagen.id3 import ID3
except ImportError:
    sys.exit("mutagen is missing. Run:  pip install mutagen")

# ----------------------------------------------------------------------------
# Settings - edit freely
# ----------------------------------------------------------------------------
LIBRARY = str(_sp.LIB)
STATE_FILE = str(_sp.MUSIC / r"daily-mixes-state.json")
CACHE_FILE = str(_sp.MUSIC / r"daily-mixes-cache.json")
AUDIO_FILE = str(_sp.NAV / r"genre-audio.jsonl")
DAY_START_HOUR = 4          # the "day" flips at 4 AM so late-night sessions keep their mix
MIN_POOL = 10               # a mix with fewer matching songs is skipped
MIN_GENRE_NSP = 40          # make a "Genre - X" smart playlist for genres with this many songs
HISTORY_DAYS = 30

# Discovery trial (15 Nov 2026): songs in "Discovery Trial/" are mixed into the genre Daily mixes (TRIAL_PER_MIX each, spread out)
# and get their own "Daily - Discovery" list. The list comes from C:\navidrome\discovery.py mix (least-heard first in
# week 1, Thompson sampling after). Set the environment variable DISCOVERY=0 to switch all of this off.
TRIAL_PREFIX = "Discovery Trial/"
TRIAL_PER_MIX = 2
TRIAL_LIST_COUNT = 14
TRIAL_TSV = str(_sp.NAV / r"digest\discovery\trial-mix.tsv")
DISCOVERY_PY = str(_sp.NAV / r"discovery.py")
DISCOVERY_STATE = str(_sp.NAV / r"digest\discovery\state.json")

# Multi-user slice 3 (21 Nov 2026, C:\navidrome\docs\MULTI_USER_PLAN.md): per-user state through users.py. For the owner
# (no SONO_UID) these resolve to exactly the paths above; another user's run uses C:\navidrome\digest\users\<uid>\.
if str(_sp.NAV) not in sys.path:
    sys.path.insert(0, str(_sp.NAV))
import users as _users
STATE_FILE = str(_users.state_path("daily-mixes-state.json", legacy=STATE_FILE))
TRIAL_TSV = str(_users.state_dir() / "discovery" / "trial-mix.tsv")
DISCOVERY_STATE = str(_users.state_dir() / "discovery" / "state.json")

# genres = songs matching ANY of these (case-insensitive). Empty list = whole library.
# cooldown = songs used in this mix during the last N days are avoided when possible.
DAILY_MIXES = [
    {"name": "Daily - Gym",         "genres": ["Gym"],     "count": 40, "cooldown": 4},
    {"name": "Daily - Phonk",       "genres": ["Phonk"],   "count": 40, "cooldown": 3},
    {"name": "Daily - Hip Hop",     "genres": ["Hip Hop"], "count": 40, "cooldown": 3},
    {"name": "Daily - Anime",       "genres": ["Anime"],   "count": 40, "cooldown": 3},
    {"name": "Daily - Pop",         "genres": ["Pop"],     "count": 40, "cooldown": 3},
    {"name": "Daily - Brazilian Funk", "genres": ["Brazilian Funk"], "count": 30, "cooldown": 3},
    {"name": "Daily - Rock",        "genres": ["Rock"],    "count": 30, "cooldown": 3},
    # 31 Oct 2026: Daily - Lo-fi and Daily - Nightcore retired (30-playlist cap; the brain curator decides genre lists now)
]

# Wild Card: one theme per day. Every theme plays once per cycle, in a shuffled order that
# changes each cycle. A theme with fewer than MIN_POOL matching songs is skipped automatically.
#   any / all / exclude : genre filters (case-insensitive)
#   lyrics              : only songs that have a synced .lrc file
#   blend               : songs tagged with 2+ real genres (Gym doesn't count)
#   rare                : songs whose genres are all small ones (fewer than RARE_GENRE_MAX songs)
#   feature             : (audio feature, (low, high)) slice of your library, 0 = lowest, 1 = highest
WILD_CARD = {"name": "Daily - Wild Card", "count": 40, "cooldown": 3}
RARE_GENRE_MAX = 25
THEMES = [
    {"name": "Tempo Warp",          "any": ["Slowed + Reverb", "Sped Up", "Nightcore"]},
    {"name": "Sing-Along",          "lyrics": True},
    {"name": "Bass Boosted",        "feature": ("bass", (0.80, 1.00))},
    {"name": "Speed Run",           "feature": ("tempo", (0.85, 1.00))},
    {"name": "Maximum Volume",      "feature": ("loudness", (0.85, 1.00))},
    {"name": "Night Drive",         "any": ["Synthwave", "Vaporwave", "Drift Phonk", "Lo-fi", "Slowed + Reverb"]},
    {"name": "Genre Blends",        "blend": True},
    {"name": "Off the Beaten Path", "rare": True},
    {"name": "Anime Gym",           "all": ["Anime", "Gym"]},
    {"name": "Brazil Meets Phonk",  "all": ["Brazilian Funk", "Phonk"]},
    {"name": "Sunny Day",           "any": ["Pop", "J-Pop", "K-Pop", "Reggae", "Soca", "Afrobeats", "Dancehall",
                                            "Latin", "Indie"], "exclude": ["Gym"]},
    {"name": "Guitar Day",          "any": ["Rock", "Metal", "Nu Metal", "Punk", "Emo", "J-Rock", "Shoegaze"]},
]

# Mood mixes from audio features. band = (low, high) slice of the energy ranking
# (0 = quietest song in your library, 1 = the most intense).
MOOD_MIXES = [
    {"name": "Daily - Hype",   "band": (0.75, 1.00), "exclude": [],      "count": 40, "cooldown": 3},
    {"name": "Daily - Steady", "band": (0.40, 0.70), "exclude": ["Gym"], "count": 40, "cooldown": 3},
    {"name": "Daily - Calm",   "band": (0.00, 0.25), "exclude": ["Gym"], "count": 40, "cooldown": 3},
]

# Live smart playlists. Genre names are matched against the genres that really exist
# in your library, so spelling variants and missing genres are fine.
THEME_NSP = [
    {"file": "Mood - Wind Down", "name": "Wind Down", "limit": 75, "exclude": ["Gym"],
     "genres": ["Lo-fi", "Lofi", "Chill", "Chillout", "Ambient", "Acoustic", "Jazz", "R&B",
                "Soul", "Indie", "Classical", "Folk", "Piano", "Slowed + Reverb", "Vaporwave",
                "Shoegaze"]},
    {"file": "Mood - Focus", "name": "Focus", "limit": 75, "exclude": ["Gym"],
     "genres": ["Lo-fi", "Lofi", "Ambient", "Instrumental", "Classical", "Soundtrack",
                "Synthwave", "Electronic", "Downtempo", "Piano", "Video Game Music", "Vaporwave"]},
    {"file": "Mood - Hype Mode", "name": "Hype Mode", "limit": 75, "exclude": [],
     "genres": ["Gym", "Phonk", "Drift Phonk", "Hardstyle", "Drum & Bass", "Drum and Bass",
                "Trap", "Hood Trap", "Metal", "Nu Metal", "Hardcore", "Jumpstyle", "Drill", "Rage",
                "Brazilian Funk", "Funk Automotivo", "Breakcore", "Nightcore", "Hyperpop"]},
]
NSP_SKIP_GENRES = ["Gym"]   # covered by the static "Gym - ..." playlists
GENRE_NSP = False           # 31 Oct 2026: no "Genre - X" smart playlists (30-playlist cap); the brain curator proposes genre lists

# Play order inside each mix is set by C:\navidrome\flow.py (smooth sound/tempo/energy transitions).
# "build" = also shape the energy as warm-up -> peak -> ease-off. Mixes not listed play flat.
FLOW_ARC = {"Daily - Gym": "build", "Daily - Hype": "build"}

# ----------------------------------------------------------------------------
AUTO_MARK = "[auto:daily-mixes]"
FEATURE_HINTS = {
    "loudness": ("rms", "loud", "energy"),
    "brightness": ("centroid", "bright"),
    "bass": ("bass",),
    "onset": ("onset",),
    "tempo": ("tempo", "bpm"),
}


def stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, obj):
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)


def write_if_changed(path: Path, text: str, dry: bool) -> bool:
    """Write only when the content differs, so file timestamps (and Navidrome imports) stay quiet."""
    try:
        if path.read_text(encoding="utf-8") == text:
            return False
    except OSError:
        pass
    if dry:
        return True
    path.parent.mkdir(parents=True, exist_ok=True)      # another user's preview or _playlists folder (multi-user)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)
    return True


def read_genres(path: Path) -> list[str]:
    try:
        frame = ID3(path).get("TCON")
    except Exception:
        return []
    if not frame:
        return []
    out = []
    for g in frame.genres:
        g = str(g).strip()
        if g and g not in out:
            out.append(g)
    return out


def scan(lib: Path, cache_path: str, dry: bool) -> dict[str, list[str]]:
    """relative path -> genres, re-reading tags only for files that changed."""
    cache = load_json(cache_path, {})
    songs, fresh_cache = {}, {}
    dirty = False
    for p in lib.rglob("*.mp3"):
        rel = p.relative_to(lib).as_posix()
        try:
            st = p.stat()
        except OSError:
            continue
        sig = [int(st.st_mtime), st.st_size]
        hit = cache.get(rel)
        if hit and hit[:2] == sig:
            genres = hit[2]
        else:
            genres = read_genres(p)
            dirty = True
        songs[rel] = genres
        fresh_cache[rel] = sig + [genres]
    if len(fresh_cache) != len(cache):
        dirty = True
    if dirty and not dry:
        save_json(cache_path, fresh_cache)
    return songs


def genre_index(songs):
    counts, spelling = {}, {}
    for gs in songs.values():
        for g in gs:
            k = g.lower()
            spelling.setdefault(k, g)
            counts[k] = counts.get(k, 0) + 1
    return counts, spelling


def theme_pool(t, songs, counts, ranks, lrc):
    """Songs matching a Wild Card theme, or None when the data it needs isn't available."""
    low = {rel: {g.lower() for g in gs} for rel, gs in songs.items()}
    pool = set(songs)
    if t.get("any"):
        inc = {g.lower() for g in t["any"]}
        pool = {r for r in pool if low[r] & inc}
    if t.get("all"):
        req = {g.lower() for g in t["all"]}
        pool = {r for r in pool if req <= low[r]}
    if t.get("exclude"):
        exc = {g.lower() for g in t["exclude"]}
        pool = {r for r in pool if not (low[r] & exc)}
    if t.get("lyrics"):
        pool = {r for r in pool if Path(r).stem in lrc}
    if t.get("blend"):
        pool = {r for r in pool if len(low[r] - {"gym"}) >= 2}
    if t.get("rare"):
        rare = {k for k, c in counts.items() if c < RARE_GENRE_MAX}
        pool = {r for r in pool if (low[r] - {"gym"}) and (low[r] - {"gym"}) <= rare}
    if t.get("feature"):
        feat, (lo, hi) = t["feature"]
        if not ranks or feat not in ranks:
            return None
        pool = {r for r in pool if lo <= ranks[feat].get(r, -1) <= hi}
    return sorted(pool)


def make_pool(songs, include, exclude, allowed=None) -> list[str]:
    inc = {g.lower() for g in include}
    exc = {g.lower() for g in exclude}
    out = []
    for rel, gs in songs.items():
        low = {g.lower() for g in gs}
        if inc and not (low & inc):
            continue
        if low & exc:
            continue
        if allowed is not None and rel not in allowed:
            continue
        out.append(rel)
    return sorted(out)


# ---------------------------------------------------------------- audio moods
def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def load_energy(audio_path: str, songs):
    """Energy 0..1 per song from the cached audio features. Returns (dict | None, message)."""
    p = Path(audio_path)
    if not p.exists():
        return None, f"audio features file not found ({audio_path})", None
    stems = {Path(rel).stem: rel for rel in songs}
    rows, seen_keys = {}, set()
    with p.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if not isinstance(obj, dict):
                continue
            flat = {}
            for k, v in obj.items():
                if isinstance(v, dict):
                    for k2, v2 in v.items():
                        flat[f"{k}.{k2}"] = v2
                else:
                    flat[k] = v
            rel = None
            for v in flat.values():
                if isinstance(v, str):
                    name = v.replace("\\", "/").rsplit("/", 1)[-1]
                    if name.lower().endswith(".mp3"):
                        name = name[:-4]
                    rel = stems.get(name)
                    if rel:
                        break
            if rel:
                rows[rel] = flat
                seen_keys.update(flat)
    if not rows:
        return None, "no rows in the audio features file matched songs in the library", None

    mapping = {}
    for feat, hints in FEATURE_HINTS.items():
        for k in sorted(seen_keys):
            if any(h in k.lower() for h in hints):
                numeric = sum(1 for r in rows.values() if _is_num(r.get(k)))
                if numeric > len(rows) / 2:
                    mapping[feat] = k
                    break
    if len(mapping) < 2:
        return None, f"could not find at least 2 audio columns (keys seen: {sorted(seen_keys)[:20]})", None

    ranks, feat_ranks = {}, {}
    for feat, k in mapping.items():
        vals = sorted((r[k], rel) for rel, r in rows.items() if _is_num(r.get(k)))
        n = len(vals)
        for i, (_, rel) in enumerate(vals):
            pct = i / (n - 1) if n > 1 else 0.5
            ranks.setdefault(rel, []).append(pct)
            feat_ranks.setdefault(feat, {})[rel] = pct
    energy = {rel: sum(rs) / len(rs) for rel, rs in ranks.items() if len(rs) >= 2}
    # re-rank the averages so the bands (0.75-1.0 etc.) really are slices of the library
    order = sorted(energy, key=energy.get)
    n = len(order)
    energy = {rel: (i / (n - 1) if n > 1 else 0.5) for i, rel in enumerate(order)}
    return energy, "using " + ", ".join(f"{f}={k}" for f, k in mapping.items()), feat_ranks


# ------------------------------------------------------------------ selection
def fresh_shuffle(items, rng, mix=None):
    """Shuffle with a slight lean to newer songs (C:\\navidrome\\freshness.py). A plain shuffle if that
    module is missing or fails, which is exactly how the mixes behaved before."""
    try:
        if str(_sp.NAV) not in sys.path:
            sys.path.insert(0, str(_sp.NAV))
        import freshness
        return freshness.shuffle(items, rng, mix)
    except Exception:
        items = list(items)
        rng.shuffle(items)
        return items


POOL_REF = {}   # mix name -> the songs it could draw from (for the log line only)


def fresh_note(name, tracks, universe):
    """Log suffix for a new mix: which lean it used (replays or newness) and how the picks compare with the
    songs it could draw from. Radio has no pool, so it is compared with the whole library."""
    try:
        import freshness
        return freshness.summary(tracks, POOL_REF.get(name) or list(universe), name)
    except Exception:
        return ""


def pick_tracks(name, pool, count, cooldown, today, state, force, title):
    """Return (tracks, title, is_new). Same day = same list; new day = fresh seeded draw."""
    day = today.isoformat()
    cur = state["mixes"].get(name)
    if cur and cur.get("day") == day and not force:
        return cur["tracks"], cur.get("title") or title, False

    hist = state["history"].setdefault(name, {})
    recent = set()
    for d, tracks in hist.items():
        try:
            age = (today - date.fromisoformat(d)).days
        except ValueError:
            continue
        if 0 < age <= cooldown:
            recent.update(tracks)

    rng = random.Random(f"{day}|{name}")
    fresh = [t for t in pool if t not in recent]
    stale = [t for t in pool if t in recent]
    fresh = fresh_shuffle(fresh, rng, name)
    stale = fresh_shuffle(stale, rng, name)
    chosen = (fresh + stale)[:count]
    rng.shuffle(chosen)
    POOL_REF[name] = pool

    state["mixes"][name] = {"day": day, "tracks": chosen, "title": title}
    hist[day] = chosen
    for d in list(hist):
        try:
            if (today - date.fromisoformat(d)).days > HISTORY_DAYS:
                del hist[d]
        except ValueError:
            del hist[d]
    return chosen, title, True


def m3u_text(title: str, tracks: list[str]) -> str:
    return "#EXTM3U\n#PLAYLIST:" + title + "\n" + "\n".join(tracks) + "\n"


def user_scope(songs, lib):
    """Multi-user slice 6 (C:\\navidrome\\docs\\MULTI_USER_PLAN.md 5.6): which songs this run's user (users.current())
    may get, and where the lists go. -> (songs, trial prefix, output folder, path prefix inside list files).

    Owner: the songs under the owner's folders (users.OWNER_FOLDERS: FULL PLAYLIST V2/, Discovery Trial/), i.e. today's
    whole library; other listeners' songs live in _store/ and _trials/ and are left out by path. Output: the library
    root, paths as today.
    Anyone else: only songs their own sources or Discovery keeps reference (in either store), plus their own
    _trials/<uid>/ songs. Output: a preview folder in their state (digest/users/<uid>/mixes) until their record says
    "delivery": "files"; then library/_playlists/<uid>/ (slice 7). Paths are relative to library/_playlists/<uid>/."""
    me = _users.current()
    if me == _users.OWNER_UID:
        keep = {k: g for k, g in songs.items() if not k.startswith(("_trials/", "_playlists/", "_store/"))}
        return keep, "Discovery Trial/", lib, ""
    import sources               # another user: fail closed (no list is better than a list from everyone's songs)
    mine = {v for v, h in sources.refs().items() if any(u == me for u, _r in h)}
    tp = f"_trials/{me}/"
    keep = {k: g for k, g in songs.items()
            if (k.startswith(("FULL PLAYLIST V2/", "_store/")) and Path(k).stem in mine) or k.startswith(tp)}
    rec = _users.get(me)
    out = (lib / "_playlists" / me) if rec.get("delivery") == "files" else (_users.state_dir(me) / "mixes")
    return keep, tp, out, "../../"


def safe_filename(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', "-", name).strip()


def nsp_text(name, comment, genres, exclude, limit, pool=None) -> str:
    """pool (multi-user slice 7): users.owner_pool_rule(), the clause that keeps other listeners' songs out; None = today."""
    rules = [pool] if pool else []
    if len(genres) == 1:
        rules.append({"is": {"genre": genres[0]}})
    else:
        rules.append({"any": [{"is": {"genre": g}} for g in genres]})
    for g in exclude:
        rules.append({"isNot": {"genre": g}})
    obj = {"name": name, "comment": f"{comment} {AUTO_MARK}", "all": rules,
           "sort": "random", "limit": limit}
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


# ----------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--library", default=LIBRARY)
    ap.add_argument("--state", default=STATE_FILE)
    ap.add_argument("--cache", default=CACHE_FILE)
    ap.add_argument("--audio", default=AUDIO_FILE)
    ap.add_argument("--day-start-hour", type=int, default=DAY_START_HOUR)
    ap.add_argument("--today", help="pretend today is YYYY-MM-DD (testing)")
    ap.add_argument("--force", action="store_true", help="redraw today's mixes now")
    ap.add_argument("--dry-run", action="store_true", help="show what would change, write nothing")
    ap.add_argument("--list-genres", action="store_true", help="print genre counts and exit")
    ap.add_argument("--no-nsp", action="store_true", help="skip the auto genre/mood .nsp files")
    args = ap.parse_args()

    lib = Path(args.library)
    if not lib.is_dir():
        sys.exit(f"library folder not found: {lib}")
    today = (date.fromisoformat(args.today) if args.today
             else (datetime.now() - timedelta(hours=args.day_start_hour)).date())

    songs = scan(lib, args.cache, args.dry_run)
    global TRIAL_PREFIX
    songs, TRIAL_PREFIX, out_dir, pfx = user_scope(songs, lib)   # multi-user slice 6; owner: unchanged
    is_owner = _users.current() == _users.OWNER_UID
    # Active trial songs stay out of normal pools. A track the owner manually keeps in a YouTube playlist
    # remains at the same path to preserve its Navidrome id; treat that one path as library music. If a Full
    # copy already exists, prefer it and keep the duplicate Trial path out of generated mixes.
    dstate = load_json(DISCOVERY_STATE, {})
    owner_kept = {vid for vid, t in (dstate.get("tracks") or {}).items()
                  if t.get("owner_playlist") and t.get("status") == "kept"}
    full_ids = {Path(k).stem for k in songs if k.startswith("FULL PLAYLIST V2/")}
    trial_songs, normal_songs = {}, {}
    for k, genres in songs.items():
        if not k.startswith(TRIAL_PREFIX):
            normal_songs[k] = genres
            continue
        vid = Path(k).stem
        if vid in owner_kept:
            if vid not in full_ids:
                normal_songs[k] = genres
        else:
            trial_songs[k] = genres
    songs = normal_songs
    # 20 Nov 2026 (C:/navidrome/mixlist.py, docs/BACKLOG.md PL-02): video mixes and loops stay out of the Daily mixes.
    # Missing or broken list = nothing excluded (old behaviour).
    try:
        sys.path.insert(0, str(_sp.NAV))
        import mixlist
        _mx = mixlist.stems()
        if _mx:
            songs = {k: g for k, g in songs.items() if Path(k).stem not in _mx}
    except Exception:
        pass
    counts, spelling = genre_index(songs)

    if args.list_genres:
        print(f"{len(songs)} songs")
        for k, c in sorted(counts.items(), key=lambda kv: -kv[1]):
            print(f"{c:6d}  {spelling[k]}")
        return

    state = load_json(args.state, {})
    state.setdefault("mixes", {})
    state.setdefault("history", {})
    state.setdefault("warned", {})
    day = today.isoformat()
    state_dirty = False

    def warn_once(key, msg):
        nonlocal state_dirty
        if state["warned"].get(key) != day:
            print(f"{stamp()} WARNING {msg}")
            state["warned"][key] = day
            state_dirty = True

    def flow_order(name, tracks):
        """Put a mix in a smooth-playing order (C:\\navidrome\\flow.py). Same songs, cached per song set,
        original order on any problem (a flow failure never stops the mixes)."""
        nonlocal state_dirty
        if len(tracks) < 4:
            return tracks
        try:
            import hashlib
            sys.path.insert(0, str(_sp.NAV))
            import flow
            arc = FLOW_ARC.get(name)
            key = hashlib.sha1(("v1|%s|%s" % (arc, "|".join(sorted(tracks)))).encode("utf-8")).hexdigest()
            cache = state.setdefault("flow", {})
            hit = cache.get(name)
            if hit and hit.get("key") == key and sorted(hit["order"]) == sorted(tracks):
                return hit["order"]
            ordered = flow.order(tracks, arc)
            cache[name] = {"key": key, "order": ordered}
            state_dirty = True
            return ordered
        except Exception as e:
            warn_once("flow-error", f"flow ordering skipped: {e!r}")
            return tracks

    def load_trial_list():
        """Today's trial songs (relative paths) from discovery.py's mix list; [] when off, missing or on any problem."""
        if os.environ.get("DISCOVERY") == "0" or not trial_songs:
            return []
        try:
            tsv = Path(TRIAL_TSV)
            stale = True
            if tsv.exists():
                mday = (datetime.fromtimestamp(tsv.stat().st_mtime) - timedelta(hours=args.day_start_hour)).date()
                stale = mday != today
            if stale and not args.dry_run:
                import subprocess
                subprocess.run([sys.executable, DISCOVERY_PY, "mix", "--count", str(TRIAL_LIST_COUNT)],
                               capture_output=True, timeout=120)
            if not tsv.exists():
                return []
            rels = []
            for line in tsv.read_text(encoding="utf-8").splitlines()[1:]:
                rel = f"{TRIAL_PREFIX}{line.split(chr(9))[0]}.mp3"
                if rel in trial_songs and rel not in rels:
                    rels.append(rel)
            return rels
        except Exception as e:
            warn_once("trial-error", f"trial songs skipped: {e!r}")
            return []

    trial_list = load_trial_list()

    def inject_trial(name, tracks, k=TRIAL_PER_MIX):
        """Spread k trial songs through a genre mix (same picks all day, different per mix and day)."""
        cand = [t for t in trial_list if t not in tracks]
        if not cand or k <= 0:
            return tracks
        pick = random.Random(f"trial|{day}|{name}").sample(cand, min(k, len(cand)))
        out = list(tracks)
        step = max(3, len(out) // (len(pick) + 1))
        for i, t in enumerate(pick):
            out.insert(min(len(out), (i + 1) * step), t)
        return out

    trial_used = set()

    def place_trial(name, tracks):
        """23 Nov 2026 (Discovery v2, docs/designs/discovery-v2.md): after flow ordering, put TRIAL_PER_MIX trial songs right
        after the mix songs they sound most like (C:\\navidrome\\flow.py place_trials, preview vectors saved by discovery.py),
        preferring trial songs not used in an earlier mix today. Trial songs without a vector are spread as before."""
        out, chosen = tracks, []
        try:
            sys.path.insert(0, str(_sp.NAV))
            import flow
            out, chosen = flow.place_trials(tracks, trial_list, TRIAL_PER_MIX, trial_used)
            trial_used.update(chosen)
        except Exception as e:
            warn_once("trial-place", f"trial placement by sound skipped: {e!r}")
            out, chosen = tracks, []
        return inject_trial(name, out, TRIAL_PER_MIX - len(chosen))

    def emit(name, tracks, title, is_new, label=None, trials=False):
        nonlocal state_dirty
        tracks = flow_order(name, [t for t in tracks if t in songs or t in trial_songs])
        if trials:          # 23 Nov 2026: trial songs go in after flow ordering, so their place next to a look-alike stays
            tracks = place_trial(name, tracks)
        wrote = write_if_changed(out_dir / f"{safe_filename(name)}.m3u8", m3u_text(title, [pfx + t for t in tracks]), args.dry_run)
        if is_new:
            state_dirty = True
        if wrote or is_new:
            print(f"{stamp()} {label or title}: {len(tracks)} songs" + (fresh_note(name, tracks, songs) if is_new else "")
                  + (" (dry run)" if args.dry_run else ""))

    # 1. genre-based daily mixes
    for mix in DAILY_MIXES:
        pool = make_pool(songs, mix["genres"], [])
        if len(pool) < MIN_POOL:
            warn_once(mix["name"], f"{mix['name']} skipped: only {len(pool)} songs match {mix['genres']}")
            continue
        tracks, title, new = pick_tracks(mix["name"], pool, mix["count"], mix["cooldown"],
                                         today, state, args.force, mix["name"])
        emit(mix["name"], tracks, title, new, trials=True)

    # 1b. the dedicated trial list (written as it comes from discovery.py: exposure order, not flow-ordered)
    if trial_list:
        if write_if_changed(out_dir / "Daily - Discovery.m3u8", m3u_text("Daily - Discovery", [pfx + t for t in trial_list]), args.dry_run):
            print(f"{stamp()} Daily - Discovery: {len(trial_list)} trial songs" + (" (dry run)" if args.dry_run else ""))

    # 2. audio features (used by the mood mixes and by some Wild Card themes)
    energy, msg, ranks = load_energy(args.audio, songs)

    # 3. wild card - a different theme every day
    wc = WILD_CARD
    lrc = {p.stem for p in lib.rglob("*.lrc")}
    usable = []
    for t in THEMES:
        pool = theme_pool(t, songs, counts, ranks, lrc)
        if pool is not None and len(pool) >= MIN_POOL:
            usable.append((t, pool))
    if usable:
        n, ordinal = len(usable), today.toordinal()
        order = random.Random(f"themes|{ordinal // n}").sample(range(n), n)
        theme, pool = usable[order[ordinal % n]]
        tracks, title, new = pick_tracks(wc["name"], pool, wc["count"], wc["cooldown"], today, state,
                                         args.force, f"{wc['name']} - {theme['name']}")
        # Navidrome keeps the name a playlist had when it was first imported, so the file title stays fixed;
        # the day's theme is only in the log line.
        emit(wc["name"], tracks, wc["name"], new, label=title)
    else:
        warn_once(wc["name"], "Wild Card skipped: no theme has enough songs")

    # 4. audio moods
    if energy is None:
        warn_once("moods", f"mood mixes skipped: {msg}")
    else:
        if state.get("mood_note") != msg:
            print(f"{stamp()} mood mixes {msg}")
            state["mood_note"] = msg
            state_dirty = True
        for mix in MOOD_MIXES:
            lo, hi = mix["band"]
            allowed = {rel for rel, e in energy.items() if lo <= e <= hi}
            pool = make_pool(songs, [], mix["exclude"], allowed)
            if len(pool) < MIN_POOL:
                warn_once(mix["name"], f"{mix['name']} skipped: only {len(pool)} songs in that energy band")
                continue
            tracks, title, new = pick_tracks(mix["name"], pool, mix["count"], mix["cooldown"],
                                             today, state, args.force, mix["name"])
            emit(mix["name"], tracks, title, new)

    # 5. radio - songs that sound like what you have been playing (radio.py reads Navidrome's own
    #    play history and the sound vectors). One fixed list per day like the others; any problem here
    #    only skips Radio and never stops the mixes above or below.
    radio_cfg = {"name": "Daily - Radio", "count": 40, "cooldown": 2}
    try:
        rname = radio_cfg["name"]
        cur = state["mixes"].get(rname)
        if cur and cur.get("day") == day and not args.force:
            emit(rname, cur["tracks"], cur.get("title") or rname, False)
        else:
            rhist = state["history"].setdefault(rname, {})
            rrecent = set()
            for d, trk in rhist.items():
                try:
                    age = (today - date.fromisoformat(d)).days
                except ValueError:
                    continue
                if 0 < age <= radio_cfg["cooldown"]:
                    rrecent.update(trk)
            sys.path.insert(0, str(_sp.NAV))
            import radio
            rtracks, rtitle, rnote = radio.draw(day, rrecent, radio_cfg["count"])
            if rtracks:
                state["mixes"][rname] = {"day": day, "tracks": rtracks, "title": rtitle}
                rhist[day] = rtracks
                for d in list(rhist):
                    try:
                        if (today - date.fromisoformat(d)).days > HISTORY_DAYS:
                            del rhist[d]
                    except ValueError:
                        del rhist[d]
                print(f"{stamp()} radio: {rnote}")
                emit(rname, rtracks, rtitle, True)
            else:
                warn_once(rname, f"Radio skipped: {rnote}")
    except Exception as e:
        warn_once("radio-error", f"Radio failed: {e!r}")

    # 6. live smart playlists from real genres (the owner's only, for now: another user's .nsp would need its own pool
    # rule and an owner transfer in Navidrome, multi-user slice 7)
    if not args.no_nsp and is_owner:
        pool_rule = _users.owner_pool_rule()       # None (today's lists) until users.json "owner_pool_rule": true
        wanted = []
        skip = {g.lower() for g in NSP_SKIP_GENRES}
        for k, c in sorted(counts.items(), key=lambda kv: -kv[1]):
            if c >= MIN_GENRE_NSP and k not in skip and GENRE_NSP:
                g = spelling[k]
                wanted.append((f"Genre - {g}", f"Genre: {g}", f"All {g} songs, random 100.", [g], [], 100))
        for t in THEME_NSP:
            real = [spelling[g.lower()] for g in t["genres"] if g.lower() in spelling]
            real = list(dict.fromkeys(real))
            if real:
                wanted.append((t["file"], t["name"], "Built from: " + ", ".join(real) + ".",
                               real, [spelling.get(g.lower(), g) for g in t["exclude"]], t["limit"]))
        for fname, name, comment, genres, exclude, limit in wanted:
            path = lib / f"{safe_filename(fname)}.nsp"
            if path.exists() and AUTO_MARK not in path.read_text(encoding="utf-8", errors="replace"):
                continue  # a hand-made file with the same name: never overwrite
            if write_if_changed(path, nsp_text(name, comment, genres, exclude, limit, pool_rule), args.dry_run):
                print(f"{stamp()} smart playlist {path.name} updated" + (" (dry run)" if args.dry_run else ""))

    if state_dirty and not args.dry_run:
        save_json(args.state, state)


if __name__ == "__main__":
    main()
