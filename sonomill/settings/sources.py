r"""sonomill/settings/sources.py - what Settings > Music sources reads and saves (24 Dec 2026, roadmap 78e).

The switches and choices of config.json "sources" (sonomill/fetch/extsources.py uses them) and "clean_tags"
(sonomill/tags/tagclean.py). The sign-ins on the same page are the cookie settings of dashboard/panels/keys.py.

An environment variable wins over the file (SONO_SOURCES_<NAME>, SONO_CLEAN_TAGS); the page shows such a setting as locked.
Left in the file on purpose: the two folders and the bandcampsync program. A wrong folder strands songs, and the program is a
command this server runs, so the page only says what they are.
"""
import os
from pathlib import Path

import sonopaths

FORMATS = {"flac": "FLAC, lossless", "alac": "ALAC, lossless for Apple", "mp3-320": "MP3, 320 kbps", "mp3-v0": "MP3, smaller files",
           "aac-hi": "AAC", "vorbis": "Ogg Vorbis", "wav": "WAV, very large", "aiff-lossless": "AIFF, very large"}
CHOICES = {"audio_format": {"mp3": "MP3", "keep": "As the site has it"},
           "auto_promote": {"off": "Never, I add them myself", "matched": "Only songs MusicBrainz is sure of", "all": "Every song"},
           "bandcamp_format": FORMATS}
SWITCHES = ("soundcloud", "bandcamp", "bandcamp_purchases", "soundcloud_allow_streams", "bandcamp_allow_streams", "youtube_fallback",
            "musicbrainz_match", "clean_tags")
HOURS = "auto_promote_hours"
HOURS_MAX = 24 * 30
KEYS = SWITCHES + tuple(CHOICES) + (HOURS,)
NAMES = {"soundcloud": "SoundCloud", "bandcamp": "Bandcamp", "bandcamp_purchases": "albums bought on Bandcamp", "clean_tags": "tidy artist and title",
         "soundcloud_allow_streams": "SoundCloud streams", "bandcamp_allow_streams": "Bandcamp streams",
         "youtube_fallback": "YouTube when a song can't be played", "musicbrainz_match": "MusicBrainz look-up", "audio_format": "audio format",
         "auto_promote": "new songs join the library", "bandcamp_format": "format of bought albums", HOURS: "hours a new song waits"}


def _env(key):
    return "SONO_CLEAN_TAGS" if key == "clean_tags" else "SONO_SOURCES_" + key.upper()


def locked():
    """{setting: environment variable} for every setting one decides."""
    return {k: _env(k) for k in KEYS if (os.environ.get(_env(k)) or "").strip()}


def _config():
    from sonomill.settings import storage
    return storage._read(sonopaths.CONFIG_FILE)


def _hours(v):
    f = float(v)
    if not 0 <= f <= HOURS_MAX:             # also refuses nan
        raise ValueError
    return int(f) if f == int(f) else round(f, 1)


def values():
    """Every setting as the jobs use it right now."""
    from sonomill.fetch import extsources
    s = extsources.settings()
    out = {k: s[k] for k in KEYS if k in s}
    out["clean_tags"] = sonopaths._as_bool(os.environ.get("SONO_CLEAN_TAGS") or _config().get("clean_tags", True), True)
    try:
        out[HOURS] = _hours(s[HOURS] or 0)
    except ValueError:
        out[HOURS] = 24
    return out


def current():
    """What the page shows: values, what is locked, and what only the file holds."""
    from sonomill.fetch import extsources
    s = extsources.settings()
    return {"values": values(), "locked": locked(), "choices": {k: list(v.items()) for k, v in CHOICES.items()},
            "folders": {"wait": str(extsources.quarantine(s)), "library": str(extsources.promote_root(s))},
            "waiting": len(extsources.waiting(s)),
            "purchases": {"program": bool(s["bandcampsync"]), "sign_in": bool(s["bandcamp_cookies"]),
                          "folder": str(extsources.quarantine(s) / "bandcamp-purchases")}}


def clean(changes):
    """The changes that differ from what is in force, checked. ValueError says what is wrong in plain words."""
    now, fixed, out = values(), locked(), {}
    for k, v in (changes or {}).items():
        if k not in KEYS:
            raise ValueError("Unknown setting.")
        if k in SWITCHES:
            if not isinstance(v, bool):
                raise ValueError("A switch is on or off.")
        elif k in CHOICES:
            # a format from before this page stays as it is until another is picked
            if v not in CHOICES[k] and v != now[k]:
                raise ValueError("Pick one of the choices for %s." % NAMES[k])
        else:
            try:
                v = _hours(v)
            except (TypeError, ValueError):
                raise ValueError("Hours a new song waits: a number from 0 to %d." % HOURS_MAX)
        if v == now[k]:
            continue
        if k in fixed:
            raise ValueError("%s sets %s. Change it there." % (fixed[k], NAMES[k]))
        out[k] = v
    return out


def describe(new):
    """The changes in words, for the question and the log."""
    say = []
    for k, v in new.items():
        say.append("%s: %s" % (NAMES[k], ("on" if v else "off") if k in SWITCHES else CHOICES[k][v] if k in CHOICES else v))
    return "; ".join(say)


def save(new):
    from sonomill.settings import storage

    def put(raw):
        for k, v in new.items():
            if k == "clean_tags":
                raw[k] = v
                continue
            if not isinstance(raw.get("sources"), dict):
                raw["sources"] = {}
            raw["sources"][k] = v
    return storage._write(Path(sonopaths.CONFIG_FILE), put, "sources")
