#!/usr/bin/env python3
"""
genre-tagger.py  -  adds Genre (and a "Gym" tag) to the MP3s in your Navidrome library.

How it decides, per song:
  1. YouTube metadata   yt-dlp --dump-json by video ID (the file name): real artist/track fields,
                        tags, description. Cached, so each video is fetched once.
  2. Keyword rules      phonk, funk, jumpstyle, "gym", "workout", ... in title/tags/description.
  3. Audio analysis     BPM, loudness, brightness, bass share, onset strength (ffmpeg + librosa).
  4. Local LLM          LM Studio's OpenAI-compatible server gets all of the above (plus lyrics if you
                        have a .lrc/.txt) and returns artist, genres and a 0-100 "gym" rating.
                        It is told to say "not recognised" instead of guessing.
  5. Gym calibration    Songs in your seed playlist (default "Gym Seed") are always Gym. The audio
                        numbers of those songs define what "gym" sounds like for you; every other song
                        is scored by how close it is (louder/harder than the seeds is never penalised).

Nothing is written to your files unless you pass --apply. Analysis results are cached either way.

Examples
  python genre-tagger.py --limit 20                    # dry run on 20 random songs, prints verdicts
  python genre-tagger.py --limit 20 --apply            # same, and write the tags
  python genre-tagger.py --apply                       # whole library (hours the first time)
  python genre-tagger.py --apply --limit 15            # what the scheduled task should run
  python genre-tagger.py --no-llm --no-youtube         # audio + keyword rules only
  python genre-tagger.py --undo --run 20261216-033012   # put back what one --apply run changed
  python genre-tagger.py --undo                        # put back every change still on record (or --undo ID1,ID2)

Every --apply write first saves the file's old Genre values to genre-changes.jsonl (16 Dec 2026); --undo restores them,
newest first, and leaves alone a file whose Genre changed again since.

Needs:  pip install mutagen librosa numpy     and  ffmpeg + (optionally) yt-dlp on PATH.
"""
import sonomill.tags  # noqa: F401,E402  (puts the app folder, where sonopaths lives, on the import path)
from sonomill.tags import app_folder  # noqa: E402
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import argparse
import difflib
import hashlib
import json
import math
import os
import random
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

# --------------------------------------------------------------------------- tunables
GENRES = [
    "Phonk", "Brazilian Funk", "Hip Hop", "Trap", "Drill", "R&B", "Pop", "Rock", "Metal", "Punk",
    "Hardstyle", "Hardbass", "Jumpstyle", "Techno", "House", "EDM", "Drum & Bass", "Lo-fi",
    "Ambient", "Anime", "Soundtrack", "Classical", "Jazz", "Reggae", "Dancehall", "Soca",
    "Afrobeats", "Reggaeton", "Latin", "K-Pop", "J-Pop", "Country", "Folk", "Gospel",
    # added in v2 (internet / subculture genres and a few gaps)
    "Angelcore", "Breakcore", "Hyperpop", "Jersey Club", "Rage", "Plugg", "Nightcore", "Vaporwave",
    "Gabber", "Eurodance", "Spoken Word", "J-Rock", "Indie", "Emo", "Synthwave", "Video Game Music",
]
VERDICT_VERSION = 3       # verdicts saved by older versions are re-done by --upgrade

# Gym is a per-install workout-context label, not a standard genre. These score priors are used only after
# this install supplies enough of its own Gym examples; otherwise no generic score can add the label.
# How much a genre suggests a heavy workout (0..1). Anything not listed gets GENRE_PRIOR_DEFAULT.
GYM_GENRE_PRIOR = {
    "Phonk": 1.0, "Hardstyle": 0.9, "Hardbass": 0.9, "Metal": 0.8, "Drill": 0.8, "Trap": 0.7,
    "Jumpstyle": 0.7, "Brazilian Funk": 0.6, "Drum & Bass": 0.6, "Hip Hop": 0.5, "Punk": 0.5,
    "Techno": 0.5, "EDM": 0.5, "Rock": 0.4, "Anime": 0.3,
    "Gabber": 0.95, "Rage": 0.9, "Breakcore": 0.8, "Jersey Club": 0.6, "Hyperpop": 0.5, "Nightcore": 0.5,
    "Spoken Word": 0.5, "Plugg": 0.4, "Eurodance": 0.4, "J-Rock": 0.4, "Synthwave": 0.4,
    "Angelcore": 0.3, "Emo": 0.3, "Video Game Music": 0.3, "Vaporwave": 0.1,
}
GENRE_PRIOR_DEFAULT = 0.15

# Weights of the gym score (renormalised automatically if a component is unavailable).
W_AUDIO, W_GENRE, W_LLM, W_KEYWORD = 0.45, 0.25, 0.20, 0.10
GYM_THRESHOLD = 0.72      # score >= this  -> Gym tag (0.70 until 15 Oct 2026, raised after the by-ear check)
REVIEW_BAND = 0.15        # scores within this distance below the threshold go to the review file

# Personal Gym sources (16 Oct 2026). This install's own YouTube "Gym" playlist is the ground truth for Gym:
#   - a song in it is always Gym;
#   - for the rest, a classifier trained on it (gym-classify.py, CLAP+MERT vectors) decides at GYM_CLF_THRESHOLD;
#   - without a playlist, at least 8 matched Gym Seed tracks are needed before the old score may expand the label;
#   - with no personal calibration, only explicit seed tracks get Gym; generic genre/keyword/LLM scores do not.
GYM_PLAYLIST_IDS = Path(str(_sp.MUSIC / r"gym-playlist-ids.txt"))    # written by sync.ps1 on every run
GYM_OLD_IDS = Path(str(_sp.NAV / r"gym-old-ids.txt"))
GYM_CLF_JSON = Path(str(_sp.NAV / r"gym-clf.json"))
GYM_CLF_PY = Path(__file__).with_name("gym_classify.py")   # run as python -m sonomill.tags.gym_classify
GYM_VENV_PY = str(_sp.AI / "venv/Scripts/python.exe")
GYM_CLF_THRESHOLD = 0.50   # 0.70 until 16 Oct 2026; by-ear check of 48 songs: no Not-gym song at p >= 0.50 (first at 0.47)
# The model sometimes echoes the instruction as the artist ("recognise_song", "recognised=False", "None"...).
# Such an artist/title means the song was NOT recognised, whatever the 'recognised' flag says.
PLACEHOLDER_NAME = re.compile(
    r"^\s*(recogni[sz]e_?song|recogni[sz]ed\s*=\s*(false|true)|not\s+recogni[sz]ed|none|unknown|n/?a|null)?\s*$",
    re.I)
MIN_GENRE_CONFIDENCE = 40  # below this the LLM's genres are not written (goes to review instead)

GENRE_RULES = [
    (r"phonk", "Phonk"),
    (r"montagem|\bmtg\b|baile|automotivo|berimbau|aten[c\u00e7][a\u00e3]o|funk", "Brazilian Funk"),
    (r"jumpstyle", "Jumpstyle"),
    (r"hardstyle|rawstyle", "Hardstyle"),
    (r"hardbass|gopnik", "Hardbass"),
    (r"\bgabber\b|speedcore|frenchcore", "Gabber"),
    (r"angelcore", "Angelcore"),
    (r"breakcore", "Breakcore"),
    (r"hyperpop|digicore|glitchcore|dariacore", "Hyperpop"),
    (r"jersey ?club|baltimore club", "Jersey Club"),
    (r"nightcore", "Nightcore"),
    (r"vaporwave", "Vaporwave"),
    (r"eurodance", "Eurodance"),
    (r"\bplugg\b|pluggnb", "Plugg"),
    (r"j-?rock", "J-Rock"),
    (r"\bdrill\b", "Drill"),
    (r"\btrap\b", "Trap"),
    (r"metalcore|\bmetal\b", "Metal"),
    (r"lo-?fi", "Lo-fi"),
    (r"\bdnb\b|drum ?(?:and|&|n) ?bass", "Drum & Bass"),
    (r"\btechno\b", "Techno"),
    (r"reggaeton", "Reggaeton"),
    (r"dancehall", "Dancehall"),
    (r"\bamv\b|\banime\b|\bopening\b|\bost\b", "Anime"),
]
GYM_KEYWORDS = re.compile(
    r"\b(gym|workout|work out|training|lifting|pump|beast mode|aggressive|sigma|gigachad|baki|"
    r"grindset|grind|motivation|monster|hardstyle|hardbass)\b", re.I)

# Genre values that carry no information (yt-dlp/YouTube put things like "Music" in the tag).
# Files whose only genres are these are treated as untagged.
JUNK_GENRES = {"music", "entertainment", "people & blogs", "film & animation", "other", "unknown",
               "none", "genre", "misc", "various", "youtube", "n/a", "",
               # YouTube category names that yt-dlp embeds as the genre
               "gaming", "education", "comedy", "howto & style", "autos & vehicles", "pets & animals",
               "sports", "news & politics", "science & technology", "travel & events",
               "nonprofits & activism", "shows", "trailers", "movies"}

# Roadmap 48a (18 Dec 2026): every format sonomill/tags/formats.py writes (MP3, FLAC, Ogg, Opus, M4A, MP4).
from sonomill.tags.formats import EXTS as AUDIO_EXTS   # noqa: E402  (model-compare.py lists files with it too)
from sonomill.core.durable import replace_retry  # noqa: E402
SIDECARS = (".lrc", ".txt")
FEATURES = ("rms_db", "centroid", "onset", "bass")
ONE_SIDED = {"rms_db", "onset"}   # being *more* intense than the seeds is fine

SYSTEM_PROMPT = (
    "You tag songs for a personal music library made of YouTube uploads (many are edits, remixes, "
    "phonk, funk, nightcore, sped-up or slowed versions). Work out the real artist and song title "
    "ONLY if you actually recognise the song; otherwise set recognised=false and do not invent "
    "anything. Choose 1-3 genres ONLY from this list: " + ", ".join(GENRES) + ". "
    "Then give 0-3 'styles': more specific subgenre, scene or version tags written as plain lowercase "
    "names of real music genres or scenes (for example: drift phonk, funk automotivo, breakcore, "
    "jersey club, dark ambient, slowed + reverb, sped up). Only include a style if you are fairly sure; "
    "an empty list is fine. Do not repeat a genre as a style. "
    "Note: 'Soca' means Caribbean soca music (Trinidad carnival). The word 'soca' in Portuguese "
    "titles such as 'Soca Aten\u00e7\u00e3o' belongs to Brazilian funk/phonk, not soca music. "
    "'gym' is 0-100: how well the track suits a loud, heavy, high-energy workout. "
    "'confidence' is 0-100: how sure you are about the genres. Reply with JSON only."
)
LLM_SCHEMA = {
    "type": "object",
    "properties": {
        "artist": {"type": "string"},
        "title": {"type": "string"},
        "recognised": {"type": "boolean"},
        "genres": {"type": "array", "items": {"type": "string", "enum": GENRES}, "maxItems": 3},
        "styles": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
        "gym": {"type": "integer", "minimum": 0, "maximum": 100},
        "confidence": {"type": "integer", "minimum": 0, "maximum": 100},
    },
    "required": ["artist", "title", "recognised", "genres", "styles", "gym", "confidence"],
    "additionalProperties": False,
}

# ---- style vocabulary: free-text styles from the model are only kept if they match a known name.
# Known names = GENRES + EXTRA_STYLES + STYLE_ALIASES + (optionally) genre-vocab.json built by
# build-genre-vocab.py from the open MusicBrainz genre list.
EXTRA_STYLES = [
    "angelcore", "breakcore", "hyperpop", "dariacore", "glitchcore", "digicore", "jersey club",
    "baltimore club", "plugg", "pluggnb", "rage", "drift phonk", "memphis phonk", "brazilian phonk",
    "phonk house", "funk carioca", "funk mandelao", "funk automotivo", "ultrafunk", "montagem",
    "baile funk", "tamborzao", "jumpstyle", "rawstyle", "euphoric hardstyle", "hardcore", "gabber",
    "happy hardcore", "speedcore", "frenchcore", "uk hardcore", "nightcore", "future funk",
    "vaporwave", "synthwave", "retrowave", "darksynth", "witch house", "chiptune", "bedroom pop",
    "alt pop", "dream pop", "shoegaze", "emo rap", "cloud rap", "boom bap", "trap soul", "melodic rap",
    "drill", "uk drill", "jersey drill", "ny drill", "grime", "dancehall", "soca", "power soca",
    "groovy soca", "chutney soca", "chutney", "calypso", "parang", "steelpan", "afrobeats", "amapiano",
    "reggaeton", "latin trap", "j-rock", "anime opening", "vocaloid", "city pop", "j-core", "denpa",
    "touhou", "video game music", "lo-fi hip hop", "chillhop", "dark ambient", "ambient", "drone",
    "industrial", "ebm", "darkwave", "post-punk", "pop punk", "metalcore", "nu metal", "hardcore punk",
    "emo", "midwest emo", "alternative rock", "indie rock", "indie pop", "alt rock", "grunge",
    "trip hop", "dubstep", "brostep", "riddim", "drumstep", "future bass", "hardwave", "trance",
    "psytrance", "hard techno", "hardbass", "eurobeat", "italo disco", "disco", "funk", "soul",
    "neo soul", "alternative r&b", "pop rap", "sample drill", "rage rap", "hood trap", "mumble rap",
    "dark trap", "underground hip hop", "horrorcore", "country rap", "spoken word", "motivational speech",
    "slowed + reverb", "sped up", "bass boosted", "phonk remix", "mashup", "orchestral", "cinematic",
    "epic music", "film score", "classical crossover", "sea shanty", "gospel", "worship",
]
STYLE_ALIASES = {
    "dnb": "Drum & Bass", "drum and bass": "Drum & Bass", "drum n bass": "Drum & Bass",
    "rnb": "R&B", "rhythm and blues": "R&B", "hip-hop": "Hip Hop", "hiphop": "Hip Hop", "rap": "Hip Hop",
    "lofi": "Lo-fi", "lo-fi": "Lo-fi", "lofi hip hop": "Lo-Fi Hip Hop",
    "slowed": "Slowed + Reverb", "slowed reverb": "Slowed + Reverb", "slowed and reverb": "Slowed + Reverb",
    "slowed + reverb": "Slowed + Reverb", "slowed & reverb": "Slowed + Reverb", "ultra slowed": "Slowed + Reverb",
    "sped-up": "Sped Up", "speed up": "Sped Up", "sped up": "Sped Up", "spedup": "Sped Up",
    "brazilian funk": "Brazilian Funk", "funk brasileiro": "Brazilian Funk",
    "video game": "Video Game Music", "game music": "Video Game Music", "vgm": "Video Game Music",
    "jrock": "J-Rock", "j rock": "J-Rock", "jpop": "J-Pop", "kpop": "K-Pop",
}
SMALL_WORDS = {"and", "of", "the", "in", "a", "on"}
ACRONYMS = {"idm", "uk", "us", "edm", "dnb", "dj", "ost", "ny", "ebm", "vgm", "r&b"}


# --------------------------------------------------------------------------- small helpers
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

STATE = Path(".")
LOG_FILE = None


def log(msg):
    line = "%s  %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line, flush=True)
    if LOG_FILE:
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass


def load_jsonl(path):
    """Later lines override earlier ones, so we can simply append updates."""
    out = {}
    if path.exists():
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    j = json.loads(line)
                    out[j["id"]] = j
                except (ValueError, KeyError):
                    continue
    return out


def append_jsonl(path, obj):
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def norm(s):
    return re.sub(r"[^\w]", "", (s or "").lower())


def smart_title(name):
    out = []
    for w in re.split(r"(\s+)", name.strip()):
        if not w.strip():
            out.append(w)
            continue
        parts = []
        for part in w.split("-"):
            low = part.lower()
            if low in ACRONYMS:
                parts.append(low.upper())
            elif low in SMALL_WORDS and out:
                parts.append(low)
            else:
                parts.append(part[:1].upper() + part[1:].lower())
        out.append("-".join(parts))
    return "".join(out)


def build_style_index(vocab_file):
    """Maps a normalised style name to the display name we write into the tag."""
    index = {}
    for g in GENRES:
        index[norm(g)] = g
    for name in EXTRA_STYLES:
        index.setdefault(norm(name), smart_title(name))
    for alias, canon in STYLE_ALIASES.items():
        index[norm(alias)] = canon
    loaded = 0
    if vocab_file and Path(vocab_file).exists():
        try:
            names = json.loads(Path(vocab_file).read_text(encoding="utf-8"))
            for name in names:
                k = norm(name)
                if k and k not in index:
                    index[k] = smart_title(name)
                    loaded += 1
        except (ValueError, OSError) as e:
            log("Could not read %s (%s); using the built-in style list only." % (vocab_file, e))
    return index, loaded


def normalize_style(style, index):
    k = norm(style)
    if not k:
        return None
    if k in index:
        return index[k]
    close = difflib.get_close_matches(k, index.keys(), n=1, cutoff=0.9)
    return index[close[0]] if close else None


def gym_external():
    """9 Dec 2026 (roadmap item 12): True when config.json's Gym activity tag has a source, so activity_tags.py learns and
    writes Gym. This tagger then never adds or removes the Gym value (it keeps whatever the file has). False = as before."""
    try:
        from sonomill.tags import activity_tags
        from sonomill.mixes import plan as mixplan
        return activity_tags.gym_handed_over(mixplan.read_config(_sp.CONFIG_FILE))
    except Exception:
        return False


GYM_EXTERNAL = False


def tempo_external():
    """9 Dec 2026 (roadmap item 15): while config.json "tempo_tags" is on, tempo_tags.py owns Slowed / Sped Up / Nightcore
    (decided by the title). -> the lower-case values this tagger then never writes and keeps as the file has them; empty = off."""
    try:
        from sonomill.mixes import plan as mixplan
        from sonomill.audio import tempo_tags
        st = tempo_tags.settings(mixplan.read_config(_sp.CONFIG_FILE))
        return set(tempo_tags.tempo_values(st)) if st["enabled"] else set()
    except Exception:
        return set()


TEMPO_VALUES = set()


def activity_labels():
    """22 Dec 2026 (roadmap 41f): the admin's activity tags apart from Gym, lower case. An automation can put one on a new song
    before this tagger has seen it: it says when the song fits, not its genre, so the song still gets classified and keeps it."""
    try:
        from sonomill.tags import activity_tags
        return {n.casefold() for n in activity_tags.tag_names(json.loads(Path(_sp.CONFIG_FILE).read_text(encoding="utf-8-sig")))} - {"gym"}
    except Exception:
        return set()


ACTIVITY = set()


def tag_values(rec):
    """What goes into the Genre tag: up to 3 genres + styles (5 total, de-duplicated) + Gym (unless GYM_EXTERNAL)."""
    vals = []
    for t in list(rec.get("genres") or []) + list(rec.get("styles") or []):
        if t and t.lower() not in [v.lower() for v in vals]:
            vals.append(t)
    vals = [v for v in vals if not (GYM_EXTERNAL and v.lower() == "gym") and v.lower() not in TEMPO_VALUES][:5]
    if rec.get("gym") and not GYM_EXTERNAL:
        vals.append("Gym")
    return vals


LOCK = None


def lock_is_live(lock, max_age):
    """True only while the run that wrote the lock (its PID is inside) is still running.

    A run that was killed or lost to a restart leaves its lock behind; that must not block later runs.
    The age limit stays as a backstop, and a process that started after the lock was last touched is a
    recycled PID, not the owner. If the lock or psutil cannot be read, fall back to the age rule alone.
    """
    try:
        age_ok = time.time() - lock.stat().st_mtime < max_age
    except OSError:
        return False
    if not age_ok:
        return False
    try:
        import psutil
        owner = int(lock.read_text().strip())
        if not psutil.pid_exists(owner):
            return False
        started = psutil.Process(owner).create_time()
        return started <= lock.stat().st_mtime + 5
    except Exception:
        return True


def heartbeat():
    """Keeps the lock file fresh so a long run is never mistaken for a dead one."""
    try:
        if LOCK is not None:
            LOCK.touch()
    except OSError:
        pass


def video_id(path):
    from sonomill.core import songkey   # <youtube id>.mp3 or sc-/bc-<id>.mp3 keep their name; other files: songkey.py (48a)
    return songkey.of(path)


def _source_meta(vid):
    """30 Nov 2026: metadata for a SoundCloud / Bandcamp song (extsources.py) from its own sidecar, in fetch_yt_meta's
    shape, so no YouTube lookup is made by a name that is not a YouTube id. None for a YouTube id or without a sidecar."""
    try:
        from sonomill.fetch import extsources
    except Exception:
        return None
    if not extsources.is_source_key(vid):
        return None
    r = extsources.source_record(vid)
    if not r:
        return None
    return {"id": vid, "title": r.get("original_title") or r.get("title"), "channel": r.get("artist"),
            "artist": r.get("artist"), "track": r.get("title"), "album": r.get("album"),
            "tags": [g for g in [r.get("genre")] if g], "categories": [r.get("platform") or ""], "description": "",
            "source": r.get("platform")}


def _platform_genre_only(vid, genres):
    """True when the file's only genre is the one its SoundCloud / Bandcamp page gave (extsources.py wrote it): that is a
    hint, not someone else's choice, so the tagger may still classify the song."""
    meta = _source_meta(vid)
    page = str((meta or {}).get("tags", [""])[0] if meta and meta.get("tags") else "").strip().lower()
    return bool(meta) and all(g.strip().lower() == page for g in genres)


# --------------------------------------------------------------------------- file tags
def read_tags(path):
    from sonomill.tags import formats   # 17 Dec 2026 (48b): one place for every format's fields
    return formats.read(path)


def write_genres(path, genres):
    from sonomill.tags import formats
    formats.write_genres(path, genres)   # MP3: one multi-valued TCON frame, other frames (cover art etc.) kept


CHANGES = "genre-changes.jsonl"   # 16 Dec 2026: what every --apply write changed, so --undo can put it back


def write_logged(path, vid, values, changes_f, run_id):
    """write_genres, after the Genre values the file held are saved to genre-changes.jsonl and flushed to disk. A file whose
    genres stay the same is written as before but not logged."""
    before = read_tags(path)["genre"]
    if list(before) != list(values):
        with open(changes_f, "a", encoding="utf-8") as f:
            f.write(json.dumps({"time": int(time.time()), "run": run_id, "id": vid, "file": str(path),
                                "before": list(before), "after": list(values)}, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
    write_genres(path, values)


def undo(state, which="all", run_id=""):
    """Put back the genres --apply replaced, newest change first. which: "all" or "ID1,ID2"; run_id narrows it to one run.
    A file whose Genre changed again since (by hand or another tool) is left as it is. Undone rows move to
    genre-changes-undone.jsonl, so nothing is put back twice. Returns how many files were put back."""
    log_f = Path(state) / CHANGES
    try:
        rows = [json.loads(l) for l in log_f.read_text(encoding="utf-8").splitlines() if l.strip()]
    except OSError:
        log("Nothing to undo: no %s yet." % CHANGES)
        return 0
    want = None if which in (None, "", "all") else {x.strip() for x in str(which).split(",") if x.strip()}
    picked = [i for i, r in enumerate(rows) if (want is None or r.get("id") in want) and (not run_id or r.get("run") == run_id)]
    if not picked:
        log("Nothing to undo for %s%s." % ("every song" if want is None else ", ".join(sorted(want)),
                                         " in run %s" % run_id if run_id else ""))
        return 0
    done, undone = 0, set()
    for i in reversed(picked):
        r = rows[i]
        try:
            have = read_tags(r["file"])["genre"]
        except Exception as e:
            log("Could not read %s: %s" % (r.get("file"), e))
            continue
        if list(have) != list(r.get("after") or []):
            log("%s: Genre changed since; left as it is" % r.get("id"))
            undone.add(i)
            continue
        try:
            write_genres(r["file"], r.get("before") or [])
        except Exception as e:
            log("Could not write %s: %s" % (r.get("file"), e))
            continue
        undone.add(i)
        done += 1
    keep = [r for i, r in enumerate(rows) if i not in undone]
    with open(Path(state) / "genre-changes-undone.jsonl", "a", encoding="utf-8") as f:
        for i in sorted(undone):
            f.write(json.dumps(dict(rows[i], undone=int(time.time())), ensure_ascii=False) + "\n")
    tmp = log_f.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in keep), encoding="utf-8")
    replace_retry(tmp, log_f)
    log("Undo: %d file(s) put back. A later genre pass tags a song again only when its verdict changes." % done)
    return done


def lyrics_snippet(path, n=350):
    for ext in SIDECARS:
        p = path.with_suffix(ext)
        if p.exists():
            try:
                txt = p.read_text(encoding="utf-8", errors="replace")[:3000]
            except OSError:
                continue
            txt = re.sub(r"\[[0-9:.]+\]", "", txt)
            txt = re.sub(r"\s*\n\s*", " / ", txt).strip(" /")
            return txt[:n]
    return ""


# --------------------------------------------------------------------------- YouTube metadata
def fetch_yt_meta(vid, args):
    from sonomill.core import songkey
    if not songkey.YOUTUBE_ID.match(str(vid)):
        # 18 Dec 2026 (48a): a song whose name isn't a YouTube id (someone's own "Artist - Song.flac", keyed by its path)
        # has no video to look up; classify it from its own tags instead of asking YouTube for a made-up id.
        return {"id": vid, "error": "not a YouTube id", "temporary": False}
    cmd = [args.ytdlp, "--dump-json", "--skip-download", "--no-playlist", "--no-warnings"]
    if args.cookies_browser is None:             # 23 Dec 2026: the same setting as every download; it was always Firefox
        import sonopaths
        cmd += sonopaths.ytdlp_cookie_args()
    elif args.cookies_browser:
        cmd += ["--cookies-from-browser", args.cookies_browser]
    cmd.append("https://www.youtube.com/watch?v=" + vid)
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"id": vid, "error": str(e)[:200], "temporary": True}
    out = r.stdout.decode("utf-8", "replace").strip()
    if r.returncode != 0 or not out:
        err = r.stderr.decode("utf-8", "replace")
        m = re.search(r"ERROR:[^\r\n]*", err)
        dead = bool(re.search(r"unavailable|Private video|removed|terminated|copyright", err, re.I))
        return {"id": vid, "error": (m.group(0) if m else err[:200]), "temporary": not dead}
    try: j = json.loads(out.splitlines()[0])
    except ValueError: return {"id": vid, "error": "yt-dlp output was not JSON: " + out[:100], "temporary": True}   # audit
    return {
        "id": vid,
        "title": j.get("title"), "channel": j.get("channel") or j.get("uploader"),
        "artist": j.get("artist"), "track": j.get("track"), "album": j.get("album"),
        "tags": (j.get("tags") or [])[:20], "categories": j.get("categories") or [],
        "description": (j.get("description") or "")[:600],
    }


# --------------------------------------------------------------------------- audio analysis
def analyse_audio(path, args, seg=45, sr=22050):
    import librosa
    from sonomill.tags import formats
    length = formats.length(path)
    start = max(0.0, length / 2 - seg / 2) if length else 0.0
    cmd = [args.ffmpeg, "-v", "error", "-ss", "%.2f" % start, "-t", str(seg), "-i", str(path),
           "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    r = subprocess.run(cmd, capture_output=True, timeout=120)
    y = np.frombuffer(r.stdout, dtype=np.float32)
    if y.size < sr * 5:
        return None
    rms = float(np.mean(librosa.feature.rms(y=y)))
    onset_env = librosa.onset.onset_strength(y=y, sr=sr)
    tempo, _ = librosa.beat.beat_track(onset_envelope=onset_env, sr=sr)
    S = np.abs(librosa.stft(y, n_fft=2048)) ** 2
    freqs = librosa.fft_frequencies(sr=sr, n_fft=2048)
    return {
        "rms_db": round(20 * math.log10(rms + 1e-9), 2),
        "centroid": round(float(np.mean(librosa.feature.spectral_centroid(y=y, sr=sr))), 1),
        "onset": round(float(onset_env.mean()), 3),
        "bass": round(float(S[freqs < 150].sum() / (S.sum() + 1e-12)), 4),
        "bpm": round(float(np.atleast_1d(tempo)[0]), 1),
    }


def pct_rank(values, x):
    if not values:
        return 0.5
    return sum(1 for v in values if v <= x) / float(len(values))


class GymAudioModel:
    """Turns the audio numbers into a 0..1 'sounds like gym' score."""

    def __init__(self, seed_feats, all_feats):
        self.seed = None
        self.all = {k: [f[k] for f in all_feats] for k in FEATURES}
        if len(seed_feats) >= 8:
            self.seed = {}
            for k in FEATURES:
                vals = np.array([f[k] for f in seed_feats], dtype=float)
                mu, sd = float(vals.mean()), float(vals.std())
                self.seed[k] = (mu, max(sd, 0.15 * abs(mu), 1e-6))

    def fit(self, f):
        if self.seed:
            parts = []
            for k in FEATURES:
                mu, sd = self.seed[k]
                z = (f[k] - mu) / sd
                if k in ONE_SIDED:
                    z = min(0.0, z)
                parts.append(math.exp(-0.5 * z * z))
            return sum(parts) / len(parts)
        return sum(pct_rank(self.all[k], f[k]) for k in FEATURES) / len(FEATURES)


# --------------------------------------------------------------------------- rules + LLM
def rule_hits(text):
    genres = []
    for rx, g in GENRE_RULES:
        if re.search(rx, text, re.I) and g not in genres:
            genres.append(g)
    return genres, bool(GYM_KEYWORDS.search(text))


def http_json(url, body=None, headers=None, timeout=300):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    h = {"Content-Type": "application/json"}
    try:
        from sonomill.core import sonokeys                     # 2 Dec 2026: the installer's hosted-AI key, sent only to the configured ai_url
        h.update(sonokeys.llm_headers(url))
    except ImportError:
        pass
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def pick_model(base):
    """--model auto. 1 Dec 2026: /v1/models lists every model LM Studio can load (laptop ones too, through LM Link), not
    only loaded ones, so the old "first id" picked the slow 27B or a laptop model. Now: the tagger model named in
    localmodels.py (the 4B), else a model that is already loaded on this server."""
    models = http_json(base.rstrip("/") + "/models", timeout=15).get("data", [])
    ids = [m["id"] for m in models if not re.search(r"embed|rerank", m["id"], re.I)]
    try:
        from sonomill.models import local as localmodels
        if localmodels.TAGGER in ids:
            return localmodels.TAGGER
    except ImportError:
        pass
    try:
        loaded = http_json(base.rstrip("/").rsplit("/v1", 1)[0] + "/api/v0/models", timeout=15).get("data", [])
        loaded = [m["id"] for m in loaded if m.get("state") == "loaded" and m.get("type") in ("llm", "vlm")]
    except Exception:
        loaded = []
    if loaded:
        return loaded[0]
    raise RuntimeError("no tagger model: the 4B named in localmodels.py is not in LM Studio and nothing is loaded; pass --model")


def llm_classify(base, model, prompt, headers=None, cloud=False):
    body = {
        "model": model, "temperature": 0, "max_tokens": 500,
        "reasoning_effort": "none",       # LM Studio: stops Qwen3.x spending the token budget on hidden thinking
        "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                     {"role": "user", "content": prompt}],
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": "track", "strict": True, "schema": LLM_SCHEMA}},
    }
    url = base.rstrip("/") + "/chat/completions"
    from sonomill.models import chatcall     # leaves out what a server or model refuses, and asks again
    resp = chatcall.send(lambda b: http_json(url, b, headers), body, base, cloud)
    text = resp["choices"][0]["message"]["content"] or ""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        j = json.loads(m.group(0))
    except ValueError:
        return None
    genres = [g for g in (j.get("genres") or []) if g in GENRES][:3]
    styles = [str(x).strip() for x in (j.get("styles") or []) if isinstance(x, str) and x.strip()][:4]
    artist = str(j.get("artist") or "").strip()
    title = str(j.get("title") or "").strip()
    if PLACEHOLDER_NAME.match(artist):
        artist = ""
    if PLACEHOLDER_NAME.match(title):
        title = ""
    # Trust 'recognised' only if the model also gave a real artist and title.
    recognised = bool(j.get("recognised")) and bool(artist) and bool(title)
    return {
        "artist": artist, "title": title,
        "recognised": recognised, "genres": genres, "styles": styles,
        "gym": max(0, min(100, int(j.get("gym") or 0))),
        "confidence": max(0, min(100, int(j.get("confidence") or 0))),
    }


def ai_services():
    from sonomill.models import services
    return services


def _alert(text):
    try:
        from sonomill.ops import health_alerts
        health_alerts.send(health_alerts.targets(), "Sonomill: genre tagging switched AI service", text, "warn")
    except Exception:                                # no alert targets, offline: the log line is enough
        pass


def ai_chain(args):
    """The services genre tagging tries this run (sonomill.models.services.Chain). --lm-url pins one address as before;
    --model names the model on this PC and the Worker (task-wrapper.ps1 passes one); a hosted service keeps the model
    set for it in Settings > AI models."""
    S = ai_services()
    ch = S.Chain("genre", pick_model=pick_model, log=log, alert=_alert, wait=90)
    if args.lm_url:
        ch.left = [{"kind": "local", "label": args.lm_url, "base": args.lm_url.rstrip("/"), "model": "", "cloud": False}]
    if args.model != "auto":
        for c in ch.left:
            if not c["cloud"]:
                c["model"] = args.model
    return ch


def build_prompt(tags, meta, lyr, feat, hints):
    lines = ["Title (as tagged): %s" % (meta.get("title") or tags["title"]),
             "Channel/uploader: %s" % (meta.get("channel") or tags["artist"])]
    if meta.get("artist") or meta.get("track"):
        lines.append("YouTube music metadata: artist=%s, track=%s, album=%s"
                     % (meta.get("artist"), meta.get("track"), meta.get("album")))
    if meta.get("tags"):
        lines.append("YouTube tags: " + ", ".join(meta["tags"][:15]))
    if meta.get("description"):
        lines.append("Description (start): " + meta["description"][:300].replace("\n", " "))
    if lyr:
        lines.append("Lyrics (start): " + lyr)
    if feat:
        lines.append("Audio: about %s BPM (may be half/double time), loudness %s dBFS, bass share %.0f%%, "
                     "brightness %s Hz" % (feat["bpm"], feat["rms_db"], feat["bass"] * 100, feat["centroid"]))
    if hints:
        lines.append("Keyword hints: " + ", ".join(hints))
    return "\n".join(lines)


# --------------------------------------------------------------------------- Navidrome seed playlist
def fetch_seed_ids(args, files=None):
    ids = set()
    if args.seed_file and Path(args.seed_file).exists():
        for line in Path(args.seed_file).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                ids.add(Path(line).stem)
        if ids:
            return ids, None   # 31 Oct 2026: the seed list is a file now, no Navidrome playlist or login needed
    user = args.nd_user or os.environ.get("ND_USER")
    pw = args.nd_pass or os.environ.get("ND_PASS")
    if not (user and pw):
        return ids, "no Navidrome login given (use --nd-user/--nd-pass or ND_USER/ND_PASS)"
    salt = "%032x" % random.getrandbits(128)
    auth = {"u": user, "t": hashlib.md5((pw + salt).encode()).hexdigest(), "s": salt,
            "v": "1.16.1", "c": "genre-tagger", "f": "json"}

    def call(endpoint, **extra):
        q = urllib.parse.urlencode(dict(auth, **extra))
        r = http_json("%s/rest/%s?%s" % (args.nd_url.rstrip("/"), endpoint, q), timeout=30)
        r = r.get("subsonic-response", {})
        if r.get("status") != "ok":
            raise RuntimeError(r.get("error", {}).get("message", "Subsonic error"))
        return r

    try:
        pls = call("getPlaylists").get("playlists", {}).get("playlist", [])
        match = [p for p in pls if p.get("name", "").strip().lower() == args.seed_playlist.lower()]
        if not match:
            return ids, "playlist '%s' not found" % args.seed_playlist
        entries = call("getPlaylist", id=match[0]["id"]).get("playlist", {}).get("entry", [])
        for e in entries:
            ids.add(Path(e.get("path", "")).stem)
    except Exception as e:
        return ids, "could not read seed playlist: %s" % e
    return ids, None


# --------------------------------------------------------------------------- main
def main():
    global STATE, LOG_FILE
    ap = argparse.ArgumentParser(description="Genre + Gym tagger for a Navidrome MP3 library")
    ap.add_argument("--music-dir", default=str(_sp.LIB))
    ap.add_argument("--state-dir", default=None, help="where caches/logs live (default: next to this script)")
    ap.add_argument("--apply", action="store_true", help="write tags into the MP3 files")
    ap.add_argument("--undo", nargs="?", const="all", default=None, metavar="all|ID1,ID2",
                    help="put back the genres earlier --apply runs replaced (from genre-changes.jsonl)")
    ap.add_argument("--run", default="", help="with --undo: only that run (its id is printed after each --apply)")
    ap.add_argument("--limit", type=int, default=0, help="classify at most N songs this run")
    ap.add_argument("--force", action="store_true", help="re-classify songs that already have a verdict")
    ap.add_argument("--upgrade", action="store_true",
                    help="after new songs, re-classify songs whose verdict was made by an older version")
    ap.add_argument("--redo-genres", default="",
                    help="comma list of genres; songs currently tagged with any of them are re-classified")
    ap.add_argument("--vocab", default=None, help="style vocabulary json (default: genre-vocab.json next to the script)")
    ap.add_argument("--overwrite", action="store_true", help="also replace genres that were not written by this script")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--no-youtube", action="store_true")
    ap.add_argument("--threshold", type=float, default=GYM_THRESHOLD)
    # 21 Dec 2026 (roadmap 63 step 2): with no --lm-url the tagger follows "Genre tagging" in Settings > AI models (first
    # service, then the next when one refuses or doesn't answer); --lm-url still pins one address, as before.
    ap.add_argument("--lm-url", default=None)
    ap.add_argument("--model", default="auto")
    ap.add_argument("--nd-url", default=_sp.NAVIDROME_URL)
    ap.add_argument("--nd-user", default=None)
    ap.add_argument("--nd-pass", default=None)
    ap.add_argument("--seed-playlist", default="Gym Seed")
    ap.add_argument("--seed-file", default=str(_sp.NAV / r"gym-seed.txt"), help="text file of seed song file names/IDs, one per line (default: the 51-song Gym seed list)")
    ap.add_argument("--ytdlp", default="yt-dlp")
    ap.add_argument("--ffmpeg", default="ffmpeg")
    ap.add_argument("--cookies-browser", default=None, help="a browser's name; '' for none (default: the YouTube cookies setting)")
    args = ap.parse_args()

    STATE = Path(args.state_dir) if args.state_dir else app_folder()   # the app folder, as before the move
    STATE.mkdir(parents=True, exist_ok=True)
    LOG_FILE = STATE / "genre-tagger.log"
    if LOG_FILE.exists() and LOG_FILE.stat().st_size > 1_000_000:
        LOG_FILE.unlink()
    global LOCK
    lock = STATE / "genre-tagger.lock"
    if lock_is_live(lock, 20 * 60):
        print("Another run is in progress, exiting.")
        return 0
    lock.write_text(str(os.getpid()))
    LOCK = lock
    try:
        if args.undo is not None:
            undo(STATE, args.undo, args.run)
            return 0
        return run(args)
    finally:
        try:
            lock.unlink()
        except OSError:
            pass


GYM_PL, GYM_CLF, GYM_OLD = set(), {}, set()


def refresh_gym_sources():
    """Load the Gym playlist ids and the classifier's probabilities; refit the classifier first if an input is newer."""
    global GYM_PL, GYM_CLF, GYM_OLD
    GYM_PL, GYM_CLF, GYM_OLD = set(), {}, set()
    try:
        if not GYM_PLAYLIST_IDS.exists():
            log("Gym playlist: %s not found; only explicit Gym Seed tracks can receive the label." % GYM_PLAYLIST_IDS)
            return
        ids = {l.strip() for l in GYM_PLAYLIST_IDS.read_text(encoding="utf-8-sig").splitlines() if l.strip()}
        if len(ids) < 50:
            log("Gym playlist: only %d ids in %s; ignored until 50 are available." % (len(ids), GYM_PLAYLIST_IDS.name))
            return
        old = set()
        if GYM_OLD_IDS.exists():
            old = {l.strip() for l in GYM_OLD_IDS.read_text(encoding="utf-8-sig").splitlines() if l.strip()}
        inputs = [GYM_PLAYLIST_IDS, GYM_OLD_IDS, Path(str(_sp.AI / "embed-cache/full-clap_general.npz")),
                  Path(str(_sp.AI / "embed-cache/full-mert95m.npz"))]
        stale = (not GYM_CLF_JSON.exists()) or any(p.exists() and p.stat().st_mtime > GYM_CLF_JSON.stat().st_mtime for p in inputs)
        if stale and GYM_CLF_PY.exists() and Path(GYM_VENV_PY).exists():
            r = subprocess.run([GYM_VENV_PY, "-m", "sonomill.tags.gym_classify"], capture_output=True, text=True, timeout=180,
                               cwd=str(app_folder()))
            lines = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
            log("Gym classifier: %s" % (lines[-1] if lines else "exit %d" % r.returncode))
        clf = {}
        if GYM_CLF_JSON.exists():
            clf = json.loads(GYM_CLF_JSON.read_text(encoding="utf-8")).get("p", {})
        GYM_PL, GYM_CLF, GYM_OLD = ids, clf, old
        log("Gym playlist: %d songs; classifier probabilities for %d songs." % (len(ids), len(clf)))
    except Exception as e:
        GYM_PL, GYM_CLF, GYM_OLD = set(), {}, set()
        log("Gym playlist/classifier could not be loaded (%s); only explicit Gym Seed tracks can receive the label." % e)


def decide_gym(vid, score, is_seed, threshold, gym_enabled=False):
    """-> (is_gym, source). Rules are described next to the GYM_* constants."""
    if is_seed:
        return True, "seed"
    if vid in GYM_PL:
        return True, "playlist"
    if not gym_enabled:
        return False, "personal Gym labels not configured"
    p = GYM_CLF.get(vid)
    if p is None:
        return score >= threshold, "score %.2f" % score
    if p >= GYM_CLF_THRESHOLD:
        return True, "classifier %.2f" % p
    # Older-song fallback (old score >= threshold) removed 16 Oct 2026: on the by-ear sample it tagged 6 songs, 1 right.
    return False, "classifier %.2f" % p


def run(args):
    meta_f, audio_f = STATE / "genre-meta.jsonl", STATE / "genre-audio.jsonl"
    changes_f, run_id = STATE / CHANGES, time.strftime("%Y%m%d-%H%M%S")
    res_f, review_f = STATE / "genre-results.jsonl", STATE / "genre-review.tsv"
    meta_c, audio_c, results = load_jsonl(meta_f), load_jsonl(audio_f), load_jsonl(res_f)

    root = Path(args.music_dir)
    if not root.exists():
        log("Music folder not found: %s" % root)
        return 1
    from sonomill.tags import formats
    files = {video_id(p): p for p in formats.audio_files(root)}
    log("%d songs found." % len(files))
    # Roadmap 48c (18 Dec 2026): songs Sonomill didn't add are classified and written only when Library > Overview's
    # switch "Write tags into songs Sonomill didn't add" is on. --undo is not affected.
    from sonomill.tags import ownership
    may_write = ownership.writable_filter(root)
    alone = [vid for vid, p in files.items() if not may_write(p)]
    for vid in alone:
        del files[vid]
    if alone:
        log(ownership.note(len(alone)))

    seed_ids, seed_err = fetch_seed_ids(args)
    seed_ids = {i for i in seed_ids if i in files}
    log("Seed playlist: %d songs matched%s." % (len(seed_ids), (" (" + seed_err + ")") if seed_err else ""))
    if len(seed_ids) < 8:
        log("Fewer than 8 matched Gym Seed songs; seed tracks remain explicit positives, but they cannot calibrate expansion yet.")
    global GYM_EXTERNAL, TEMPO_VALUES, ACTIVITY
    ACTIVITY = activity_labels()
    GYM_EXTERNAL = gym_external()
    TEMPO_VALUES = tempo_external()
    if GYM_EXTERNAL:
        log("Gym is learned and written by activity_tags.py (config.json activity_tags); this run leaves Gym values alone.")
    else:
        refresh_gym_sources()
    gym_enabled = (len(seed_ids) >= 8 or bool(GYM_PL)) and not GYM_EXTERNAL
    if not gym_enabled:
        log("Automatic Gym labels are off until this install has 8 matched seed tracks or an accepted 50+ track Gym playlist.")

    # ---- decide what to classify this run
    todo = []
    redo, upgrade = [], []
    skipped = {}
    redo_genres = {g.strip().lower() for g in args.redo_genres.split(",") if g.strip()}
    from sonomill.tags import genre_redo   # 48f step 3b: Library > File check's "Try the genre again"
    asked = set(genre_redo.ids(STATE))
    for vid, p in files.items():
        if vid in asked and vid in results and not args.force:
            redo.append(vid)
            continue
        if vid in results and not args.force:
            r = results[vid]
            if redo_genres and redo_genres & {str(g).lower() for g in (r.get("genres") or [])}:
                redo.append(vid)
            elif args.upgrade and r.get("v", 1) < VERDICT_VERSION:
                upgrade.append(vid)
            continue
        existing = read_tags(p)["genre"]
        real = [g for g in existing if g.strip().lower() not in JUNK_GENRES and g.strip().casefold() not in ACTIVITY]
        if real and vid not in results and not args.overwrite and not _platform_genre_only(vid, real):
            key = ", ".join(real)
            skipped[key] = skipped.get(key, 0) + 1
            continue                       # someone else's genre tag: leave it alone
        todo.append(vid)
    if skipped:
        top = sorted(skipped.items(), key=lambda kv: -kv[1])[:5]
        log("Skipped %d file(s) that already have a real genre tag (most common: %s). "
            "Use --overwrite to replace them." % (sum(skipped.values()),
                                                  "; ".join("%s x%d" % kv for kv in top)))
    for group in (todo, redo, upgrade):
        random.Random(42).shuffle(group)
    asked_first = [v for v in redo if v in asked]          # asked for on the page: before other re-dos
    redo = asked_first + [v for v in redo if v not in asked]
    todo = todo + redo + upgrade          # new songs first, then targeted re-dos, then older verdicts
    seeds_first = [v for v in todo if v in seed_ids]
    todo = seeds_first + [v for v in todo if v not in seed_ids]   # audit: seeds first also when --limit is used
    if args.limit:
        todo = todo[:args.limit]
    log("%d song(s) to classify this run." % len(todo))
    started = int(time.time())
    style_index, vocab_n = build_style_index(args.vocab or (STATE / "genre-vocab.json"))
    log("Style vocabulary: %d names (%d added from genre-vocab.json)." % (len(style_index), vocab_n))
    unknown_f = STATE / "genre-unknown.tsv"

    # ---- LLM availability (21 Dec 2026, roadmap 63 step 2: the services in Settings > AI models, in the job's order)
    llm_model = None
    ai = None
    if not args.no_llm:
        ai = ai_chain(args)
        if ai:
            llm_model = "order"
            log("AI for genre tagging: %s" % ", then ".join(
                "%s%s" % (c["label"], (" (%s)" % c["model"]) if c.get("model") else "") for c in ai.left))
        else:
            log("No AI service for genre tagging is on (Settings > AI and Worker). Songs will be analysed but classified on a "
                "later run.")

    # ---- phase A: audio features (seeds + todo) and YouTube metadata (todo)
    need_audio = [v for v in list(seed_ids) + todo if v not in audio_c]
    need_audio = list(dict.fromkeys(need_audio))
    for n, vid in enumerate(need_audio, 1):
        heartbeat()
        try:
            feat = analyse_audio(files[vid], args)
        except Exception as e:
            feat = None
            log("Audio analysis failed for %s: %s" % (vid, e))
        rec = dict(feat or {}, id=vid, ok=bool(feat))
        audio_c[vid] = rec
        append_jsonl(audio_f, rec)
        if n % 10 == 0 or n == len(need_audio):
            log("Audio: %d/%d analysed." % (n, len(need_audio)))

    for vid in todo:                              # SoundCloud / Bandcamp songs: their own page's data, even with --no-youtube
        if vid not in meta_c:
            rec = _source_meta(vid)
            if rec is not None:
                meta_c[vid] = rec
                append_jsonl(meta_f, rec)
    if not args.no_youtube:
        for vid in todo:
            if vid in meta_c and not meta_c[vid].get("temporary"):
                continue
            heartbeat()
            rec = _source_meta(vid)
            if rec is not None:                    # SoundCloud / Bandcamp: no YouTube lookup, no wait
                meta_c[vid] = rec
                append_jsonl(meta_f, rec)
                continue
            rec = fetch_yt_meta(vid, args)
            meta_c[vid] = rec
            append_jsonl(meta_f, rec)
            time.sleep(2)

    all_feats = [r for r in audio_c.values() if r.get("ok")]
    seed_feats = [audio_c[v] for v in seed_ids if audio_c.get(v, {}).get("ok")]
    model = GymAudioModel(seed_feats, all_feats) if all_feats else None

    # ---- phase B: classify
    review = []
    done = gym_n = 0
    for vid in todo:
        heartbeat()
        path = files[vid]
        tags = read_tags(path)
        meta = meta_c.get(vid, {})
        feat = audio_c.get(vid) if audio_c.get(vid, {}).get("ok") else None
        text = " ".join(str(x) for x in [meta.get("title") or tags["title"], meta.get("channel"),
                                          " ".join(meta.get("tags") or []), meta.get("description")]
                        if x)
        rgenres, kw = rule_hits(text)
        hints = rgenres + (["gym keyword"] if kw else [])

        llm = None
        if llm_model:
            prompt = build_prompt(tags, meta, lyrics_snippet(path), feat, hints)
            try:
                llm = ai.call(lambda svc: llm_classify(svc["base"], svc["model"], prompt, svc.get("headers"),
                                                       svc["cloud"]))
            except ai_services().NoService as e:
                log("LLM call failed for %s: %s" % (vid, e))
                llm_model = None           # every service in the order is gone; stop for this run
            except Exception as e:
                log("LLM call failed for %s: %s" % (vid, e))
        if not args.no_llm and llm is None:
            continue                       # LLM unavailable or unusable: retry on a later run

        styles, unknown = [], []
        if llm and llm["genres"] and llm["confidence"] >= MIN_GENRE_CONFIDENCE:
            genres = llm["genres"]
            for raw_style in llm.get("styles", []):
                canon = normalize_style(raw_style, style_index)
                if not canon:
                    unknown.append(raw_style)
                elif canon.lower() not in [x.lower() for x in genres + styles]:
                    styles.append(canon)
            styles = styles[:3]
        else:
            genres = rgenres[:2]

        parts = []                         # (weight, value)
        if model and feat:
            parts.append((W_AUDIO, model.fit(feat)))
        prior = max([GYM_GENRE_PRIOR.get(g, GENRE_PRIOR_DEFAULT) for g in genres] or [GENRE_PRIOR_DEFAULT])
        parts.append((W_GENRE, prior))
        if llm:
            parts.append((W_LLM, llm["gym"] / 100.0))
        parts.append((W_KEYWORD, 1.0 if kw else 0.0))
        score = sum(w * v for w, v in parts) / sum(w for w, _ in parts)
        is_seed = vid in seed_ids
        gym, gym_src = decide_gym(vid, score, is_seed, args.threshold, gym_enabled)
        previous = results.get(vid)
        if not gym_enabled and not is_seed and previous is not None:
            # Keep an older explicit/local verdict stable when its source is unavailable; do not reclassify it from generic signals.
            gym = bool(previous.get("gym"))
            gym_src = str(previous.get("gym_src") or "kept existing verdict")

        shown = (llm["artist"] + " - " + llm["title"]) if llm and llm["recognised"] else (meta.get("title") or tags["title"])
        reason = gym_src
        rec = {
            "id": vid, "genres": genres, "styles": styles, "gym": gym, "score": round(score, 3),
            "seed": is_seed, "llm": llm, "rules": rgenres, "kw": kw, "ts": int(time.time()),
            "tagged": False, "v": VERDICT_VERSION, "gym_src": gym_src,
        }
        if unknown:
            new_u = not unknown_f.exists()
            with open(unknown_f, "a", encoding="utf-8") as uf:
                if new_u:
                    uf.write("id\ttitle\tstyle_not_in_vocabulary\n")
                for u in unknown:
                    uf.write("%s\t%s\t%s\n" % (vid, shown.replace("\t", " "), u))
        results[vid] = rec
        append_jsonl(res_f, rec)
        done += 1
        gym_n += 1 if gym else 0
        label = ", ".join(genres) or "(no genre)"
        if styles:
            label += "  [" + ", ".join(styles) + "]"
        log("%-11s %-45.45s -> %-44s %s (%s)" % (vid, shown, label, "GYM" if gym else "-", reason))
        low_conf = bool(llm) and llm["confidence"] < MIN_GENRE_CONFIDENCE
        borderline = gym_enabled and (not is_seed) and (args.threshold - REVIEW_BAND <= score < args.threshold)
        if low_conf or borderline or not genres:
            review.append((vid, shown, ", ".join(genres), "%.2f" % score,
                           "low confidence" if low_conf else ("no genre" if not genres else "borderline gym")))

    if review:
        new_file = not review_f.exists()
        with open(review_f, "a", encoding="utf-8") as f:
            if new_file:
                f.write("id\ttitle\tgenres\tgym_score\twhy\n")
            for row in review:
                f.write("\t".join(row) + "\n")
    log("Classified %d (%d gym). %d row(s) added to %s." % (done, gym_n, len(review), review_f.name))
    tried = [v for v in todo if v in asked and (results.get(v) or {}).get("ts", 0) >= started]
    if tried:
        genre_redo.done(tried, STATE)                    # asked-for songs got their new verdict: off the list

    # ---- phase C: write tags
    if not args.apply:
        log("Dry run: no files were changed. Add --apply to write tags.")
        return 0
    # ---- phase B2: re-decide Gym when this install has personal calibration (or an explicit seed was added)
    gym_add = gym_del = 0
    # BUG-02 (7 Dec 2026): a seed list that failed to read is not an empty one. Keep every saved verdict until it reads
    # again; songs saved as seeds also stay seeds (rec["seed"]), as before 3 Dec.
    seed_unreadable = bool(seed_err) and seed_err.startswith("could not read seed playlist")
    if seed_unreadable:
        log("Gym re-decide skipped: %s." % seed_err)
    for vid, rec in results.items():
        if seed_unreadable or GYM_EXTERNAL or vid not in files:
            continue
        was_seed = bool(rec.get("seed")) or vid in seed_ids
        if not gym_enabled and not was_seed:
            continue
        now_gym, src = decide_gym(vid, rec.get("score") or 0.0, was_seed, args.threshold, gym_enabled)
        if now_gym != bool(rec.get("gym")):
            rec["gym"], rec["gym_src"] = now_gym, src
            append_jsonl(res_f, rec)
            gym_add += 1 if now_gym else 0
            gym_del += 0 if now_gym else 1
    if gym_add or gym_del:
        log("Gym re-decided from the Gym playlist and classifier: %d added, %d removed." % (gym_add, gym_del))
    wrote = 0
    for vid, rec in results.items():
        if vid not in files:
            continue
        values = tag_values(rec)
        if not (rec.get("genres") or rec.get("styles")):
            if GYM_EXTERNAL:
                continue          # only the Gym value would change, and activity_tags.py owns it now
            # No genre (the model did not recognise the song): keep whatever genre tags the file already has
            # and only add or remove the single value "Gym" so the file matches the verdict (17 Oct 2026).
            try:
                have = read_tags(files[vid])["genre"]
            except Exception as e:
                log("Could not read tags of %s: %s" % (vid, e))
                continue
            values = [g for g in have if g.lower() != "gym"] + (["Gym"] if rec.get("gym") else [])
            if values == have:
                continue
        elif not values or rec.get("tagged") == values:
            continue
        base = values            # what the tagger itself wants; "tagged" records this, never the extras below
        prev = rec.get("tagged") or []
        if prev and (rec.get("genres") or rec.get("styles")):
            # A song the tagger has tagged before: keep genres in the file that neither this verdict nor the previous one
            # contain (added by other tools, e.g. genre-api-apply.py on 23 Oct 2026). Genres it wrote earlier and has dropped now still go.
            try:
                have = read_tags(files[vid])["genre"]
                seen = {g.casefold() for g in list(values) + list(prev)}
                values = list(values) + [g for g in have if g.casefold() not in seen]
            except Exception as e:
                log("Could not read tags of %s to keep extra genres: %s" % (vid, e))
                continue
        if GYM_EXTERNAL:          # keep the file's own Gym value exactly as activity_tags.py (or a person) left it
            try:
                have_gym = [g for g in read_tags(files[vid])["genre"] if g.lower() == "gym"]
            except Exception as e:
                log("Could not read tags of %s: %s" % (vid, e))
                continue
            values = [g for g in values if g.lower() != "gym"] + have_gym[:1]
        if TEMPO_VALUES:          # keep the file's own tempo values ("Slowed" and "Slowed (Heavy)") as tempo_tags.py (or a person) left them
            try:
                have_tempo = [g for g in read_tags(files[vid])["genre"] if g.lower() in TEMPO_VALUES]
            except Exception as e:
                log("Could not read tags of %s: %s" % (vid, e))
                continue
            values = [g for g in values if g.lower() not in TEMPO_VALUES] + list(dict.fromkeys(have_tempo))
        if ACTIVITY:              # keep the activity tags the file has, also the first time the song gets its genres
            try:
                have = [g for g in read_tags(files[vid])["genre"] if g.casefold() in ACTIVITY]
            except Exception as e:
                log("Could not read tags of %s: %s" % (vid, e))
                continue
            values = list(values) + [g for g in have if g.casefold() not in {v.casefold() for v in values}]
        # 30 Dec 2026 (server check of 0.5.0): the values above can end up exactly as the file has them. For a song without a genre
        # that says "Gym, Slowed", the Gym step wants "Slowed, Gym" and the tempo step puts the order back, so 18 songs were
        # written again every 8 minutes, with nothing new in them. A file that already says this is left alone.
        try:
            same = list(read_tags(files[vid])["genre"]) == list(values)
            if not same:
                write_logged(files[vid], vid, values, changes_f, run_id)
        except Exception as e:
            log("Could not tag %s: %s" % (vid, e))
            continue
        if rec.get("tagged") != base:
            rec["tagged"] = base
            append_jsonl(res_f, rec)
        wrote += 0 if same else 1
    log("Wrote genre tags to %d file(s).%s" % (wrote, " Navidrome picks them up on its next scan." if wrote else ""))
    if wrote:
        log("Undo this run with: python genre-tagger.py --undo --run %s" % run_id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
