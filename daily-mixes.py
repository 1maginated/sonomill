#!/usr/bin/env python3
"""
daily-mixes.py - daily-rotating playlists plus auto-built genre/mood smart playlists for Navidrome.

What it does on every run (cheap: only changed files are re-read, and it prints
nothing when nothing changed, so it is safe to run every 8 minutes):

  1. Daily mixes   -> "Daily - *.m3u8" files. One fixed list per "day" that changes
                      at DAY_START_HOUR (4 AM), with a no-repeat cooldown per mix.
  2. Wild Card     -> a different theme every day (Sing-Along, Bass Boosted, Tempo Warp,
                      Genre Blends, Night Drive...). Add your own in config.json "mixes" (mixplan.py).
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
TRIAL_TSV = str(_sp.NAV / "digest/discovery/trial-mix.tsv")
DISCOVERY_MOD = "sonomill.discovery.engine"   # 19 Dec 2026: discovery.py moved; run as a module from the app folder
DISCOVERY_STATE = str(_sp.NAV / "digest/discovery/state.json")

# Multi-user slice 3 (21 Nov 2026, C:\navidrome\docs\MULTI_USER_PLAN.md): per-user state through users.py. For the owner
# (no SONO_UID) these resolve to exactly the paths above; another user's run uses C:\navidrome\digest\users\<uid>\.
if str(_sp.NAV) not in sys.path:
    sys.path.insert(0, str(_sp.NAV))
import users as _users
STATE_FILE = str(_users.state_path("daily-mixes-state.json", legacy=STATE_FILE))
TRIAL_TSV = str(_users.state_dir() / "discovery" / "trial-mix.tsv")
DISCOVERY_STATE = str(_users.state_dir() / "discovery" / "state.json")

# 9 Dec 2026 (roadmap item 12, TODO-04/05): which mixes, themes and smart playlists exist now comes from mixplan.py and
# config.json ("mixes", "activity_tags"). Nothing personal ships: by default the genre mixes are the listener's own top
# genres, and Gym is no longer built in; it is one admin-made activity tag. The original server keeps its old lists in its
# own config.json. See mixplan.py for the format.
import mixplan as _mixplan
import mixrefresh as _mixrefresh      # 15 Dec 2026, roadmap 28c: "Refresh now" requests from the listener page

# Wild Card: one theme per day. Every theme plays once per cycle, in a shuffled order that
# changes each cycle. A theme with fewer than MIN_POOL matching songs is skipped automatically.
#   any / all / exclude : genre filters (case-insensitive)
#   lyrics              : only songs that have a synced .lrc file
#   blend               : songs tagged with 2+ real genres (activity tags don't count)
#   rare                : songs whose genres are all small ones (fewer than RARE_GENRE_MAX songs)
#   feature             : (audio feature, (low, high)) slice of your library, 0 = lowest, 1 = highest
VIDEO_LIST = "YouTube mixes"   # 48i step 2 (mixlist.VIDEO_LIST): one list per listener, from their own video mixes
WILD_CARD = {"name": "Daily - Wild Card", "count": 40, "cooldown": 3}
RARE_GENRE_MAX = 25
CONTEXT_TAGS = set()        # lower-case activity tag names; main() fills it from mixplan.plan()
GENRE_NSP = False           # 31 Oct 2026: no "Genre - X" smart playlists (30-playlist cap); the brain curator proposes genre lists


def tempo_pref():
    """This listener's "tempo_in_mixes" choice from the listener page (listener-prefs.json in their state folder), or None."""
    try:
        p = Path(str(_users.state_dir())) / "listener-prefs.json"
        return (json.loads(p.read_text(encoding="utf-8-sig")) or {}).get("tempo_in_mixes")
    except (OSError, ValueError, AttributeError):
        return None


def video_pref():
    """This listener's "video_mixes" choice (never | list | mixed) from listener-prefs.json, or None (48i step 2)."""
    try:
        p = Path(str(_users.state_dir())) / "listener-prefs.json"
        return (json.loads(p.read_text(encoding="utf-8-sig")) or {}).get("video_mixes")
    except (OSError, ValueError, AttributeError):
        return None


def taste_by_genre(songs):
    """{genre_lower: sum of brain weights} for ranking auto genre mixes; {} when the brain has no scores (count only)."""
    try:
        sys.path.insert(0, str(_sp.NAV))
        import brain
        out = {}
        for rel, gs in songs.items():
            w = brain.weight(rel)
            for g in {g.lower() for g in gs}:
                out[g] = out.get(g, 0.0) + w
        return out
    except Exception:
        return {}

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


def _formats():
    """sonomill/tags/formats.py (48b), or None on an install without it: then only MP3s are read, as before 48a."""
    try:
        from sonomill.tags import formats
        return formats
    except Exception:
        return None


def readable(path) -> bool:
    """A song whose genres Daily Mixes can read: MP3, and since 17 Dec 2026 (roadmap 48a) FLAC, Ogg, Opus and M4A."""
    ext = Path(path).suffix.lower()
    if ext == ".mp3":
        return True
    f = _formats()
    return bool(f and ext in f.EXTS)


def song_key(rel) -> str:
    """The key a song is known by elsewhere (plays, mix lists, versions): songkey.py, which gives every MP3 its file name
    without .mp3 as before, and another file its Sonomill id or an "f-" key from its path."""
    try:
        import songkey
        return songkey.of(rel)
    except Exception:
        return Path(rel).stem


def read_any_genres(path: Path) -> list[str]:
    """Genres of any readable song; an MP3 is read exactly as before. Only reads: nothing is written to the file."""
    if Path(path).suffix.lower() == ".mp3":
        return read_genres(path)
    f = _formats()
    try:
        out = []
        for g in (f.read_genres(path) if f else []):
            g = str(g).strip()
            if g and g not in out:
                out.append(g)
        return out
    except Exception:
        return []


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
    """relative path -> genres, re-reading tags only for files that changed. Every readable format (readable()); the
    cache keeps one entry per file, so an MP3's entry is the same as before."""
    cache = load_json(cache_path, {})
    songs, fresh_cache = {}, {}
    dirty = False
    for p in sorted(lib.rglob("*")):
        if not readable(p) or not p.is_file():
            continue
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
            genres = read_any_genres(p)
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


def lrc_index(lib: Path) -> set:
    """The synced lyrics files: each one's file name without .lrc (how an MP3 named by its id finds its lyrics, as
    before) and its path inside the library without .lrc, in lower case (how any other song finds the one next to it)."""
    out = set()
    for p in lib.rglob("*.lrc"):
        out.add(p.stem)
        out.add(p.relative_to(lib).with_suffix("").as_posix().lower())
    return out


def has_lrc(rel, lrc) -> bool:
    if rel.lower().endswith(".mp3"):
        return Path(rel).stem in lrc
    return rel.rsplit(".", 1)[0].lower() in lrc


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
        pool = {r for r in pool if has_lrc(r, lrc)}
    if t.get("blend"):
        pool = {r for r in pool if len(low[r] - CONTEXT_TAGS) >= 2}
    if t.get("rare"):
        rare = {k for k, c in counts.items() if c < RARE_GENRE_MAX}
        pool = {r for r in pool if (low[r] - CONTEXT_TAGS) and (low[r] - CONTEXT_TAGS) <= rare}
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
    stems = {Path(rel).stem: rel for rel in songs if rel.lower().endswith(".mp3")}   # the features cover Sonomill's MP3s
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


_FAMILIES = None


def song_families():
    """songid.family_map() for this run's user: {file stem: (key, plays, members)}, read once. {} when songid.py or the
    Navidrome database cannot be read, so the mixes then draw exactly as before."""
    global _FAMILIES
    if _FAMILIES is None:
        try:
            if str(_sp.NAV) not in sys.path:
                sys.path.insert(0, str(_sp.NAV))
            import songid
            _FAMILIES = songid.family_map()
        except Exception:
            _FAMILIES = {}
    return _FAMILIES


def pick_tracks(name, pool, count, cooldown, today, state, force, title, families=None, refresh=None):
    """Return (tracks, title, is_new). Same day = same list; new day = fresh seeded draw.
    11 Dec 2026 (versions linked to originals): one version of a song per mix. Of a song and its slowed, sped-up,
    nightcore or remix versions only the first in the draw order goes in (families: songid.family_map()).
    15 Dec 2026 (roadmap 28c, mixrefresh.py): refresh = {mix name: request time} from "Refresh now" on the listener page.
    A request made today draws this mix again, with today's earlier songs held back like the cooldown's; it is noted
    in state["refreshed"] so it is handled once."""
    day = today.isoformat()
    cur = state["mixes"].get(name)
    req = (refresh or {}).get(name)
    again = 0
    if req:
        state.setdefault("refreshed", {})[name] = req
        if cur and cur.get("day") == day and _mixrefresh.day_of(req) == day:
            again = int(cur.get("refreshes") or 0) + 1
    if cur and cur.get("day") == day and not force and not again:
        return cur["tracks"], cur.get("title") or title, False

    hist = state["history"].setdefault(name, {})
    recent = set()
    for d, tracks in hist.items():
        try:
            age = (today - date.fromisoformat(d)).days
        except ValueError:
            continue
        if 0 < age <= cooldown or (again and age == 0):
            recent.update(tracks)
    if again:
        recent.update(cur.get("tracks") or ())

    rng = random.Random(f"{day}|{name}" + (f"|r{again}" if again else ""))
    fresh = [t for t in pool if t not in recent]
    stale = [t for t in pool if t in recent]
    fresh = fresh_shuffle(fresh, rng, name)
    stale = fresh_shuffle(stale, rng, name)
    order = fresh + stale
    fam = song_families() if families is None else families
    if fam:
        import songid
        order = songid.one_per_family(order, fam)
    chosen = order[:count]
    rng.shuffle(chosen)
    POOL_REF[name] = pool

    state["mixes"][name] = {"day": day, "tracks": chosen, "title": title}
    if again:
        state["mixes"][name]["refreshes"] = again
        chosen_set = set(chosen)
        hist[day] = [t for t in hist.get(day) or [] if t not in chosen_set] + chosen   # both draws count for the cooldown
    else:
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
            if (k.startswith((_sp.MAIN_PREFIX, "_store/")) and song_key(k) in mine) or k.startswith(tp)}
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
def collection_songs(lib, me, dry, cache_path=None):
    """17 Dec 2026 (roadmap 48d step 2): the songs of the shared collections this user's admin let into their mixes
    (shared_collections.py: "like" = all of them, "played" = the ones they played or liked). -> {list line: genres}.
    The owner's lists sit in the library root (/music in Navidrome), so their lines go up to /listeners; another
    listener's lists sit in library/_playlists/<uid>/ and listener_library.py rewrites the line for their own library.
    {} when the user has none or anything fails: the mixes then stay as they were."""
    try:
        if str(_sp.NAV) not in sys.path:
            sys.path.insert(0, str(_sp.NAV))
        import posixpath
        import ndread
        from sonomill.accounts import shared as sc
        if not sc.mix_choices(me):
            return {}
        played = ndread.collection_played_paths(me)
        files = sc.mix_files(me, played)
    except Exception as e:
        print(f"{stamp()} shared collections left out of the mixes: {e}")
        return {}
    cache_path = cache_path or str(_users.state_path("daily-mixes-collections.json"))
    cache, fresh, out = load_json(cache_path, {}), {}, {}
    owner = me == _users.OWNER_UID
    for p, c in files.items():
        if not readable(p):                     # every format Daily Mixes reads (48a)
            continue
        if owner:
            nd = "%s/%s" % (sc.nd_path(c), p.relative_to(sc.folder(c)).as_posix())
            line = posixpath.relpath(ndread._slash(nd), ndread._slash(ndread.owner_path()))   # either slash (no Docker)
        else:
            try:
                line = Path(os.path.relpath(p, lib)).as_posix()
            except ValueError:                  # another drive: no relative line can reach it
                continue
        try:
            st = p.stat()
        except OSError:
            continue
        sig, hit = [int(st.st_mtime), st.st_size], cache.get(str(p))
        genres = hit[2] if hit and hit[:2] == sig else read_any_genres(p)
        fresh[str(p)] = sig + [genres]
        out[line] = genres
    if fresh != cache and not dry:
        save_json(cache_path, fresh)
    return out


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
    songs.update(collection_songs(lib, _users.current(), args.dry_run))   # 48d step 2: only where the admin allowed it
    is_owner = _users.current() == _users.OWNER_UID
    # Active trial songs stay out of normal pools. A track the owner manually keeps in a YouTube playlist
    # remains at the same path to preserve its Navidrome id; treat that one path as library music. If a Full
    # copy already exists, prefer it and keep the duplicate Trial path out of generated mixes.
    dstate = load_json(DISCOVERY_STATE, {})
    owner_kept = {vid for vid, t in (dstate.get("tracks") or {}).items()
                  if t.get("owner_playlist") and t.get("status") == "kept"}
    full_ids = {song_key(k) for k in songs if k.startswith(_sp.MAIN_PREFIX)}
    trial_songs, normal_songs = {}, {}
    for k, genres in songs.items():
        if not k.startswith(TRIAL_PREFIX):
            normal_songs[k] = genres
            continue
        vid = song_key(k)
        if vid in owner_kept:
            if vid not in full_ids:
                normal_songs[k] = genres
        else:
            trial_songs[k] = genres
    songs = normal_songs
    # 20 Nov 2026 (C:/navidrome/mixlist.py, docs/BACKLOG.md PL-02): video mixes and loops stay out of the Daily mixes.
    # Missing or broken list = nothing excluded (old behaviour).
    # 18 Dec 2026 (roadmap 48i step 2): this listener's "video_mixes" choice. "mixed" lets video mixes (class "mix", never
    # talk) into the Daily mixes; "list" and "mixed" also get a "YouTube mixes" list (1c below); "never" gets neither.
    video_rels, video_choice = [], None          # None: mixlist unavailable, leave any list as it is
    try:
        sys.path.insert(0, str(_sp.NAV))
        import mixlist
        _mx = mixlist.stems()
        try:
            video_choice = mixlist.video_choice(video_pref(), _mixplan.read_config(_sp.CONFIG_FILE))
            _vid = mixlist.video_mix_stems()
        except Exception:
            video_choice, _vid = mixlist.VIDEO_DEFAULT, set()
        video_rels = [k for k in songs if song_key(k) in _vid]
        if video_choice == "mixed" and _vid:
            _mx = _mx - _vid
        if _mx:
            songs = {k: g for k, g in songs.items() if song_key(k) not in _mx}
    except Exception:
        pass
    counts, spelling = genre_index(songs)
    global CONTEXT_TAGS
    state = load_json(args.state, {})
    mp = _mixplan.plan(_mixplan.read_config(_sp.CONFIG_FILE), counts, spelling, taste_by_genre(songs),
                       state.get("auto_genres") or (), tempo_pref())
    CONTEXT_TAGS = mp["context_tags"]
    # 9 Dec 2026 (roadmap item 15): Slowed / Sped Up / Nightcore songs per this listener's choice (mixed / fewer / none).
    tempo_tagged = {rel for rel, gs in songs.items() if {g.lower() for g in gs} & mp["tempo_values"]}
    tempo_share = mp["tempo"]["fewer_share"]

    def tempo_thin(name, pool, keep_all=False):
        if keep_all:
            return pool
        return _mixplan.thin_pool(pool, tempo_tagged, mp["tempo_mode"], tempo_share, f"{today.isoformat()}|{name}")
    FLOW_ARC = mp["flow_arc"]

    if args.list_genres:
        print(f"{len(songs)} songs")
        for k, c in sorted(counts.items(), key=lambda kv: -kv[1]):
            print(f"{c:6d}  {spelling[k]}")
        return

    state.setdefault("mixes", {})
    state.setdefault("history", {})
    state.setdefault("warned", {})
    day = today.isoformat()
    refresh = _mixrefresh.pending(handled=state.get("refreshed"))     # roadmap 28c; {} when nobody asked
    if refresh:
        print(f"{stamp()} refresh asked for: {', '.join(sorted(refresh))}")
    state_dirty = False
    if state.get("auto_genres") != mp["auto_genres"]:
        state["auto_genres"] = mp["auto_genres"]
        state_dirty = True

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
                subprocess.run([sys.executable, "-m", DISCOVERY_MOD, "mix", "--count", str(TRIAL_LIST_COUNT)], cwd=str(_sp.NAV),
                               capture_output=True, timeout=120)
            if not tsv.exists():
                return []
            gone = set()
            try:        # 20 Dec 2026 (roadmap 68): picks the listener said "Not for me" to leave their lists now
                from sonomill.discovery import choices
                gone = choices.dropped(tsv.parent)
            except Exception as e:
                warn_once("trial-choices", f"Discovery choices unreadable ({e!r}); every trial song stays in the lists")
            rels = []
            for line in tsv.read_text(encoding="utf-8").splitlines()[1:]:
                if line.split(chr(9))[0] in gone:
                    continue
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
    for mix in mp["genre_mixes"]:
        pool = tempo_thin(mix["name"], make_pool(songs, mix["genres"], []), keep_all=mix.get("tempo"))
        if len(pool) < MIN_POOL:
            warn_once(mix["name"], f"{mix['name']} skipped: only {len(pool)} songs match {mix['genres']}")
            continue
        tracks, title, new = pick_tracks(mix["name"], pool, mix["count"], mix["cooldown"],
                                         today, state, args.force, mix["name"], refresh=refresh)
        emit(mix["name"], tracks, title, new, trials=True)

    # 1b. the dedicated trial list (written as it comes from discovery.py: exposure order, not flow-ordered)
    if trial_list:
        if write_if_changed(out_dir / "Daily - Discovery.m3u8", m3u_text("Daily - Discovery", [pfx + t for t in trial_list]), args.dry_run):
            print(f"{stamp()} Daily - Discovery: {len(trial_list)} trial songs" + (" (dry run)" if args.dry_run else ""))

    # 1c. 48i step 2: the listener's own "YouTube mixes" list, newest first; removed when they choose "never". With no video
    # mixes found (or mixlist unavailable) an existing list is left as it is, so a missing report never wipes it.
    vpath = out_dir / f"{safe_filename(VIDEO_LIST)}.m3u8"
    if video_choice in ("list", "mixed") and video_rels:
        def _newest(rel):
            try:
                return -(lib / rel).stat().st_mtime
            except OSError:
                return 0
        vlist = sorted(sorted(video_rels), key=_newest)
        if write_if_changed(vpath, m3u_text(VIDEO_LIST, [pfx + t for t in vlist]), args.dry_run):
            print(f"{stamp()} {VIDEO_LIST}: {len(vlist)} video mixes" + (" (dry run)" if args.dry_run else ""))
    elif video_choice == "never" and vpath.exists():
        if not args.dry_run:
            try:
                vpath.unlink()
            except OSError as e:
                warn_once("video-list", f"{VIDEO_LIST} not removed: {e!r}")
        print(f"{stamp()} {VIDEO_LIST}: removed (this listener chose never)" + (" (dry run)" if args.dry_run else ""))

    # 1d. 42d step 2 (sonomill/listening/lb_list.py): "Daily - ListenBrainz", the songs of the playlists ListenBrainz made for
    # this listener that are in their library. Only for a listener who connected ListenBrainz; the database is read at most
    # once per day and per ListenBrainz update, not on every 8-minute run. Any problem leaves the list as it is.
    try:
        from sonomill.listening import lb_list
        lpath = out_dir / f"{safe_filename(lb_list.LIST_NAME)}.m3u8"
        uid = _users.current()
        kind, data = lb_list.state(uid)
        key = f"{(data or {}).get('fetched_at')}|{day}|{len(songs)}"
        lb_state = state.get("listenbrainz") or {}
        if kind == "on" and lb_state.get("key") == key and (lpath.exists() or not lb_state.get("songs")):
            pass                                           # same picks, same day, same library: nothing new to decide
        elif kind == "wait":
            pass                                           # first fetch not done yet: never remove a list for that
        else:
            was_on = kind == "on"
            kind, rels = lb_list.plan(uid, lambda: lb_list.library_names(list(songs), song_key, uid))
            if kind == "list":
                if write_if_changed(lpath, m3u_text(lb_list.LIST_NAME, [pfx + t for t in rels]), args.dry_run):
                    print(f"{stamp()} {lb_list.LIST_NAME}: {len(rels)} songs" + (" (dry run)" if args.dry_run else ""))
            elif lpath.exists():
                if not args.dry_run:
                    lpath.unlink()
                print(f"{stamp()} {lb_list.LIST_NAME}: removed (ListenBrainz not connected, or too few of its songs here)"
                      + (" (dry run)" if args.dry_run else ""))
            new_state = {"key": key, "songs": len(rels)} if was_on else None
            if (state.get("listenbrainz") or None) != new_state:
                if new_state:
                    state["listenbrainz"] = new_state
                else:
                    state.pop("listenbrainz", None)
                state_dirty = True
    except Exception as e:
        warn_once("listenbrainz-list", f"Daily - ListenBrainz left as it is: {e!r}")

    # 2. audio features (used by the mood mixes and by some Wild Card themes)
    energy, msg, ranks = load_energy(args.audio, songs)

    # 3. wild card - a different theme every day
    wc = WILD_CARD
    lrc = lrc_index(lib)
    usable = []
    for t in mp["themes"]:
        pool = theme_pool(t, songs, counts, ranks, lrc)
        if pool is not None and not t.get("tempo"):
            pool = tempo_thin(wc["name"] + "|" + t["name"], pool)
        if pool is not None and len(pool) >= MIN_POOL:
            usable.append((t, pool))
    if usable:
        n, ordinal = len(usable), today.toordinal()
        order = random.Random(f"themes|{ordinal // n}").sample(range(n), n)
        theme, pool = usable[order[ordinal % n]]
        tracks, title, new = pick_tracks(wc["name"], pool, wc["count"], wc["cooldown"], today, state,
                                         args.force, f"{wc['name']} - {theme['name']}", refresh=refresh)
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
        for mix in mp["mood_mixes"]:
            lo, hi = mix["band"]
            allowed = {rel for rel, e in energy.items() if lo <= e <= hi}
            pool = tempo_thin(mix["name"], make_pool(songs, [], mix["exclude"], allowed))
            if len(pool) < MIN_POOL:
                warn_once(mix["name"], f"{mix['name']} skipped: only {len(pool)} songs in that energy band")
                continue
            tracks, title, new = pick_tracks(mix["name"], pool, mix["count"], mix["cooldown"],
                                             today, state, args.force, mix["name"], refresh=refresh)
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
            if mp["tempo_mode"] != "mixed" and rtracks:     # Radio draws by sound; thin its draw the same way
                rtracks = [t for t in rtracks if t in _mixplan.thin_pool(rtracks, tempo_tagged, mp["tempo_mode"],
                                                                          tempo_share, f"{day}|{rname}")]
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
        skip = {g.lower() for g in mp["nsp_skip"]}
        for k, c in sorted(counts.items(), key=lambda kv: -kv[1]):
            if c >= MIN_GENRE_NSP and k not in skip and GENRE_NSP:
                g = spelling[k]
                wanted.append((f"Genre - {g}", f"Genre: {g}", f"All {g} songs, random 100.", [g], [], 100))
        for t in mp["theme_nsp"]:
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

    if refresh:        # 28c: every request seen is handled once, also one for a mix that wasn't built this run
        state.setdefault("refreshed", {}).update(refresh)
        state_dirty = True
    if state_dirty and not args.dry_run:
        save_json(args.state, state)


if __name__ == "__main__":
    main()
