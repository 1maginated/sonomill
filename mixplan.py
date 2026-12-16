r"""mixplan.py - which Daily mixes, Wild Card themes and smart playlists daily-mixes.py builds (roadmap item 12, 9 Dec 2026).

Until 9 Dec 2026 the lists were hard-coded in daily-mixes.py with the original owner's taste in them (Daily - Phonk,
Daily - Brazilian Funk, Daily - Gym, "Anime Gym", "Brazil Meets Phonk"...). Every fresh install inherited that bias.
Now nothing personal ships:

  * genre mixes   "auto" by default: one "Daily - <genre>" mix for each of the listener's top genres, ranked by how many
                  songs they have in it, weighted by the nightly brain scores (their taste). Activity tags never count
                  as a genre. config.json "mixes" -> "genre_mixes" replaces auto with a fixed list.
  * activity tags admin-made context labels (Gym, Study, Run...) in config.json "activity_tags". They live in the MP3
                  Genre field like any genre, but they are a context, not a style: they are left out of genre ranking,
                  "Genre Blends" and "Off the Beaten Path", and a tag with "energy": "high" is kept out of Steady, Calm,
                  Wind Down and Focus. "mix": true gives the tag its own "Daily - <tag>" mix.
  * themes        a genre-neutral Wild Card set. "mixes" -> "themes" adds themes, or replaces one with the same name.
  * tempo tags    Slowed / Sped Up / Nightcore (tempo_tags.py, roadmap item 15). config.json "tempo_tags" -> "mixes" is the
                  server default ("mixed", "fewer", "none"); a listener's own choice (listener-prefs.json "tempo_in_mixes")
                  wins. "fewer" keeps about "fewer_share" (25%) of a mix. "own_mix": true adds "Daily - Slowed".

config.json example (the original server's own choices go in its own config.json, never in the repo):
  "activity_tags": [{"name": "Gym", "energy": "high", "mix": true}],
  "mixes": {"auto_genre_mixes": 5,
            "genre_mixes": [{"name": "Daily - Phonk", "genres": ["Phonk"], "count": 40, "cooldown": 3}],
            "themes": [{"name": "Anime Gym", "all": ["Anime", "Gym"]}]}
Everything here is pure: daily-mixes.py passes in the config block, the genre counts and the taste weights.
"""
from __future__ import annotations

import json
import random
import re

from sonomill.audio import tempo_tags as _tempo

AUTO_GENRE_MIXES = 5          # how many "Daily - <genre>" mixes auto mode makes
AUTO_MIN_SONGS = 40           # a genre needs this many songs to get its own auto mix
AUTO_KEEP_SLACK = 2           # yesterday's auto genre stays while it is still within the top N + this (no daily flip-flop)
GENRE_MIX_DEFAULT = {"count": 40, "cooldown": 3}
# Edits of a song, not a style of music: fine for Wild Card themes ("Tempo Warp"), never an automatic genre mix.
EDIT_STYLES = {"slowed + reverb", "slowed", "sped up", "nightcore", "reverb", "8d", "bass boosted"}
TAG_MIX_DEFAULT = {"count": 40, "cooldown": 4}

THEMES = [
    {"name": "Tempo Warp",          "any": ["Slowed + Reverb", "Sped Up", "Nightcore"], "tempo": True},
    {"name": "Sing-Along",          "lyrics": True},
    {"name": "Bass Boosted",        "feature": ("bass", (0.80, 1.00))},
    {"name": "Speed Run",           "feature": ("tempo", (0.85, 1.00))},
    {"name": "Maximum Volume",      "feature": ("loudness", (0.85, 1.00))},
    {"name": "Night Drive",         "any": ["Synthwave", "Vaporwave", "Lo-fi", "Slowed + Reverb", "Chillwave", "Darkwave"]},
    {"name": "Genre Blends",        "blend": True},
    {"name": "Off the Beaten Path", "rare": True},
    {"name": "Sunny Day",           "any": ["Pop", "J-Pop", "K-Pop", "Reggae", "Soca", "Afrobeats", "Dancehall",
                                            "Latin", "Indie"], "calm_safe": True},
    {"name": "Guitar Day",          "any": ["Rock", "Metal", "Nu Metal", "Punk", "Emo", "J-Rock", "Shoegaze"]},
    {"name": "Soul Kitchen",        "any": ["R&B", "Soul", "Funk", "Gospel", "Jazz", "Neo Soul"]},
    {"name": "Beat Tape",           "any": ["Hip Hop", "Rap", "Trap", "Drill", "Boom Bap", "Plugg"]},
    {"name": "Four on the Floor",   "any": ["House", "Techno", "EDM", "Dance", "Disco", "Eurodance", "Trance"]},
]

MOOD_MIXES = [
    {"name": "Daily - Hype",   "band": (0.75, 1.00), "calm": False, "count": 40, "cooldown": 3},
    {"name": "Daily - Steady", "band": (0.40, 0.70), "calm": True,  "count": 40, "cooldown": 3},
    {"name": "Daily - Calm",   "band": (0.00, 0.25), "calm": True,  "count": 40, "cooldown": 3},
]

THEME_NSP = [
    {"file": "Mood - Wind Down", "name": "Wind Down", "limit": 75, "calm": True,
     "genres": ["Lo-fi", "Lofi", "Chill", "Chillout", "Ambient", "Acoustic", "Jazz", "R&B",
                "Soul", "Indie", "Classical", "Folk", "Piano", "Slowed + Reverb", "Vaporwave",
                "Shoegaze"]},
    {"file": "Mood - Focus", "name": "Focus", "limit": 75, "calm": True,
     "genres": ["Lo-fi", "Lofi", "Ambient", "Instrumental", "Classical", "Soundtrack",
                "Synthwave", "Electronic", "Downtempo", "Piano", "Video Game Music", "Vaporwave"]},
    {"file": "Mood - Hype Mode", "name": "Hype Mode", "limit": 75, "calm": False, "high_tags": True,
     "genres": ["Phonk", "Drift Phonk", "Hardstyle", "Drum & Bass", "Drum and Bass",
                "Trap", "Hood Trap", "Metal", "Nu Metal", "Hardcore", "Jumpstyle", "Drill", "Rage",
                "Brazilian Funk", "Funk Automotivo", "Breakcore", "Nightcore", "Hyperpop", "Punk", "Techno"]},
]

_NAME_OK = re.compile(r"^[\w&+' .-]{1,40}$", re.U)


def activity_tags(cfg):
    """[{name, energy, mix, count, cooldown}] from config.json "activity_tags"; bad rows are dropped, never raised."""
    out, seen = [], set()
    for row in (cfg or {}).get("activity_tags") or []:
        if isinstance(row, str):
            row = {"name": row}
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        if not name or not _NAME_OK.match(name) or name.lower() in seen:
            continue
        seen.add(name.lower())
        energy = str(row.get("energy") or "any").lower()
        out.append({"name": name, "energy": energy if energy in ("high", "low", "any") else "any",
                    "mix": bool(row.get("mix", False)),
                    "count": _int(row.get("count"), TAG_MIX_DEFAULT["count"]),
                    "cooldown": _int(row.get("cooldown"), TAG_MIX_DEFAULT["cooldown"])})
    return out


def _int(v, default, lo=1, hi=500):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def tag_names(tags):
    return {t["name"].lower() for t in tags}


def rank_genres(counts, taste, tags, extra_skip=()):
    """Genres (lower-case keys) best first: song count weighted by taste (sum of brain weights; 1.0 per song without
    one), activity tags left out. counts: {genre_lower: n}; taste: {genre_lower: weighted n} (may be empty)."""
    skip = tag_names(tags) | EDIT_STYLES | set(_tempo.LEGACY) | set(extra_skip)
    keys = [k for k in counts if k not in skip and k not in ("", "(no genre)", "unknown", "other")]
    return sorted(keys, key=lambda k: (-(taste.get(k, counts[k])), -counts[k], k))


def auto_genre_mixes(counts, spelling, taste, tags, n, previous=(), extra_skip=()):
    """Top-n genre mixes. A genre picked yesterday stays while it is within the top n + AUTO_KEEP_SLACK and still big
    enough, so the list does not flip every night when two genres are close."""
    ranked = [k for k in rank_genres(counts, taste, tags, extra_skip) if counts[k] >= AUTO_MIN_SONGS]
    keep_zone = set(ranked[: n + AUTO_KEEP_SLACK])
    chosen = [k for k in (p.lower() for p in previous) if k in keep_zone][:n]
    for k in ranked:
        if len(chosen) >= n:
            break
        if k not in chosen:
            chosen.append(k)
    return [dict(GENRE_MIX_DEFAULT, name="Daily - %s" % spelling.get(k, k), genres=[spelling.get(k, k)], auto=True)
            for k in chosen]


def tempo_mode(st, pref=None):
    """"mixed" | "fewer" | "none" for one listener: their own choice, else the server default; "mixed" while the switch is off."""
    if not st.get("enabled", True):
        return "mixed"
    return pref if pref in _tempo.MIX_MODES else st.get("mixes", "mixed")


def thin_pool(pool, tagged, mode, share, seed):
    """The pool a mix draws from. "none": no tempo-tagged songs; "fewer": all untagged songs plus enough tagged ones (picked
    by seed, so a day's draw is stable) that they make about `share` of it; "mixed": unchanged. Pool order is kept."""
    if mode == "mixed":
        return list(pool)
    tag = [s for s in pool if s in tagged]
    untagged = [s for s in pool if s not in tagged]
    if mode == "none" or not tag:
        return untagged
    k = min(len(tag), int(round(len(untagged) * share / (1.0 - share))))
    keep = set(random.Random(str(seed)).sample(tag, k))
    return [s for s in pool if s not in tagged or s in keep]


def plan(cfg, counts, spelling, taste=None, previous_auto=(), tempo_pref=None):
    """Everything daily-mixes.py needs, from config.json (cfg = the whole parsed file, {} on a fresh install).
    tempo_pref: this listener's "tempo_in_mixes" choice (None = server default).
    -> {genre_mixes, themes, mood_mixes, theme_nsp, nsp_skip, flow_arc, tags, context_tags, high_tags, auto_genres,
        tempo, tempo_mode, tempo_values}"""
    cfg = cfg if isinstance(cfg, dict) else {}
    tst = _tempo.settings(cfg)
    tnames = list(tst["names"].values())
    tvalues = set(_tempo.tempo_values(tst))
    mode = tempo_mode(tst, tempo_pref)
    mcfg = cfg.get("mixes") if isinstance(cfg.get("mixes"), dict) else {}
    tags = activity_tags(cfg)
    present = {t["name"].lower() for t in tags} & set(counts)
    high = [t["name"] for t in tags if t["energy"] == "high"]

    explicit = mcfg.get("genre_mixes")
    if isinstance(explicit, list) and explicit:
        genre_mixes = []
        for m in explicit:
            if isinstance(m, dict) and m.get("name") and m.get("genres"):
                genre_mixes.append({"name": str(m["name"]), "genres": [str(g) for g in m["genres"]],
                                    "count": _int(m.get("count"), GENRE_MIX_DEFAULT["count"]),
                                    "cooldown": _int(m.get("cooldown"), GENRE_MIX_DEFAULT["cooldown"])})
    else:
        n = _int(mcfg.get("auto_genre_mixes"), AUTO_GENRE_MIXES, lo=0, hi=12)
        genre_mixes = auto_genre_mixes(counts, spelling, taste or {}, tags, n, previous_auto, tvalues)
    have = {m["name"].lower() for m in genre_mixes}
    for t in tags:
        name = "Daily - %s" % t["name"]
        if t["mix"] and name.lower() not in have:
            genre_mixes.append({"name": name, "genres": [t["name"]], "count": t["count"], "cooldown": t["cooldown"],
                                "tag": True})

    if tst["enabled"] and tst["own_mix"] and mode != "none":
        name = "Daily - %s" % tst["names"]["slowed"]
        if name.lower() not in {m["name"].lower() for m in genre_mixes}:
            genre_mixes.append({"name": name, "genres": [tst["names"]["slowed"]], "count": GENRE_MIX_DEFAULT["count"],
                                "cooldown": GENRE_MIX_DEFAULT["cooldown"], "tempo": True})

    themes = [dict(t) for t in THEMES]
    for t in themes:                       # themes built from edit values also know the configured names
        if t.get("tempo") or "Slowed + Reverb" in (t.get("any") or []):
            t["any"] = list(dict.fromkeys(list(t["any"]) + (tnames if t.get("tempo") else [tst["names"]["slowed"]])))
    for t in (mcfg.get("themes") or []):
        if isinstance(t, dict) and t.get("name"):
            themes = [x for x in themes if x["name"].lower() != str(t["name"]).lower()] + [dict(t)]
    for t in themes:
        if t.pop("calm_safe", False):
            t["exclude"] = list(dict.fromkeys(list(t.get("exclude") or []) + high))
        if isinstance(t.get("feature"), list):           # JSON has no tuples: ["bass", [0.8, 1.0]]
            f, band = t["feature"]
            t["feature"] = (f, tuple(band))

    mood_mixes = [{"name": m["name"], "band": m["band"], "exclude": list(high) if m["calm"] else [],
                   "count": m["count"], "cooldown": m["cooldown"]} for m in MOOD_MIXES]
    theme_nsp = []
    for t in THEME_NSP:
        genres = list(t["genres"]) + (high if t.get("high_tags") else [])
        if "Slowed + Reverb" in genres:
            genres.append(tst["names"]["slowed"])
        theme_nsp.append({"file": t["file"], "name": t["name"], "limit": t["limit"], "genres": genres,
                          "exclude": list(high) if t["calm"] else []})

    flow_arc = {"Daily - Hype": "build"}
    for t in tags:
        if t["mix"] and t["energy"] == "high":
            flow_arc["Daily - %s" % t["name"]] = "build"
    for name, arc in ((mcfg.get("flow") or {}).items() if isinstance(mcfg.get("flow"), dict) else ()):
        if arc in ("build", "flat"):
            flow_arc[str(name)] = arc

    return {"genre_mixes": genre_mixes, "themes": themes, "mood_mixes": mood_mixes, "theme_nsp": theme_nsp,
            "nsp_skip": [t["name"] for t in tags], "flow_arc": flow_arc, "tags": tags,
            "context_tags": tag_names(tags), "high_tags": high, "present_tags": sorted(present),
            "auto_genres": [m["genres"][0] for m in genre_mixes if m.get("auto")],
            "tempo": tst, "tempo_mode": mode, "tempo_values": tvalues}


def read_config(path):
    """The parsed config.json, {} when missing or unreadable (a broken file must never stop the mixes)."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}
