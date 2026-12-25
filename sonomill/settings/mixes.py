r"""sonomill/settings/mixes.py - what Settings > Mixes and Discovery reads and saves (24 Dec 2026, roadmap 78f).

  Daily mixes             mixes.auto_genre_mixes (sonomill/mixes/plan.py), video_mixes.default (sonomill/mixes/video_mixes.py)
  Taste                   taste.enabled, taste.rotation_playlist, and one choice for the two weights (sonomill/listening/taste.py)
  Where Discovery looks   sources.*_discovery and sources.discovery_youtube_mix (sonomill/fetch/extsources.py),
                          discovery.similar_artists (sonomill/discovery/neighbours.py)
  Release Radar           requests.radar_* (sonoweb/radar.py), off by default
  Listening test          discovery.listening_test (sonomill/discovery/listening_test.py), off by default
  Plays and skips         the player switches that still matter with the Navidrome plugin connected (sonopaths.players)

The two taste weights are one question to a person: how close should the picks stay to what somebody plays most? A higher weight
lets the biggest taste clusters decide more. Numbers somebody wrote in the file stay until another choice is picked. The AmpSonic
switches stay in the file: they are for scripts and screenshots that one server had.
"""
import sonopaths
from sonomill.settings.fields import Field, Fields

VIDEO = {"list": "In a YouTube mixes list", "mixed": "In that list and in the Daily mixes", "never": "Nowhere"}
CLOSENESS = "taste.closeness"
CLOSE = {"familiar": "Familiar: mostly what they play most", "balanced": "Balanced", "adventurous": "Adventurous: their smaller tastes count too"}
WEIGHTS = {"familiar": (0.8, 0.7), "balanced": (0.5, 0.4), "adventurous": (0.2, 0.1)}      # taste.recommend_weight, taste.radio_weight
OWN = "own"

SETTINGS = Fields(
    Field("mixes.auto_genre_mixes", "genre mixes for each person", "number", 5, hi=12),
    Field("video_mixes.default", "long YouTube mixes", VIDEO, "list"),
    Field("taste.enabled", "learn from what people play", "switch", False, "SONO_TASTE_ENABLED"),
    Field("taste.rotation_playlist", "New in your rotation", "switch", True),
    Field("sources.soundcloud_discovery", "Discovery on SoundCloud", "switch", True, "SONO_SOURCES_SOUNDCLOUD_DISCOVERY"),
    Field("sources.bandcamp_discovery", "Discovery on Bandcamp", "switch", True, "SONO_SOURCES_BANDCAMP_DISCOVERY"),
    Field("sources.discovery_youtube_mix", "Discovery finds SoundCloud and Bandcamp songs on YouTube", "switch", True, "SONO_SOURCES_DISCOVERY_YOUTUBE_MIX"),
    Field("discovery.similar_artists", "Discovery asks for similar artists", "switch", True, "SONO_DISCOVERY_SIMILAR_ARTISTS"),
    # 25 Dec 2026 (roadmap 82; the owner: off by default). The limits are the ones sonoweb/settings.py holds them to.
    Field("requests.radar_enabled", "Release Radar", "switch", False, "SONO_REQ_RADAR_ENABLED"),
    Field("requests.radar_songs", "songs in Release Radar", "number", 30, "SONO_REQ_RADAR_SONGS", lo=5, hi=100),
    Field("requests.radar_weeks", "weeks a song stays in Release Radar", "number", 4, "SONO_REQ_RADAR_WEEKS", lo=1, hi=12),
    Field("requests.radar_storage_gb", "GB for everybody's Release Radar", "number", 3, "SONO_REQ_RADAR_STORAGE_GB", lo=1, hi=100),
    Field("requests.radar_per_night", "new Release Radar songs a night for each person", "number", 8, "SONO_REQ_RADAR_PER_NIGHT", lo=0, hi=30),
    Field("requests.radar_per_release", "Release Radar songs from one album", "number", 3, "SONO_REQ_RADAR_PER_RELEASE", lo=1, hi=30),
    Field("discovery.listening_test", "the blind listening test", "switch", False),
    Field("players.plugin_events", "plays and skips from the Navidrome plugin", "switch", True, "SONO_PLAYERS_PLUGIN_EVENTS"),
    Field("players.nowplaying_poll", "ask Navidrome what is playing", "switch", True, "SONO_PLAYERS_NOWPLAYING_POLL"),
    Field("players.player_label", "name of the phone app", "text", "", "SONO_PLAYERS_PLAYER_LABEL", longest=40))


def closeness():
    """"familiar", "balanced" or "adventurous" when both weights are that choice's, else "own"."""
    from sonomill.listening import taste
    s = taste.settings(refresh=True)[0]
    now = (s["recommend_weight"], s["radio_weight"])
    return next((k for k, w in WEIGHTS.items() if w == now), OWN)


def values():
    out = SETTINGS.values()
    out["players.player_label"] = sonopaths.players(refresh=True)["player_label"]      # its default depends on the AmpSonic switch
    out[CLOSENESS] = closeness()
    return out


def _file():
    from sonomill.settings import storage
    return storage._read(sonopaths.CONFIG_FILE)


def fixed_list():
    """Whether the file names the genre mixes one by one (mixes.genre_mixes); the number does nothing then."""
    m = _file().get("mixes")
    return bool(isinstance(m, dict) and isinstance(m.get("genre_mixes"), list) and m["genre_mixes"])


def current():
    """What the page shows."""
    from sonomill.core import sounddata
    from sonomill.fetch import extsources
    s = extsources.settings()
    return {"values": values(), "locked": SETTINGS.locked(), "choices": dict(SETTINGS.choices(), **{CLOSENESS: list(CLOSE.items())}),
            "fixed_list": fixed_list(), "sources": {"soundcloud": s["soundcloud"], "bandcamp": s["bandcamp"]}, "sound": sounddata.why()}


def clean(changes):
    changes = dict(changes or {})
    close = changes.pop(CLOSENESS, None)
    out = SETTINGS.clean(changes)
    if "players.player_label" in out and out["players.player_label"] == values()["players.player_label"]:
        del out["players.player_label"]
    if close is not None and close != closeness():
        if close not in CLOSE:
            raise ValueError("Pick one of the choices for how close the picks stay.")
        out[CLOSENESS] = close
    return out


def describe(new):
    say = [SETTINGS.describe({k: v for k, v in new.items() if k != CLOSENESS})]
    if CLOSENESS in new:
        say.append("how close the picks stay: %s" % new[CLOSENESS])
    return "; ".join(x for x in say if x)


def save(new):
    new = dict(new)
    if CLOSENESS in new:
        new["taste.recommend_weight"], new["taste.radio_weight"] = WEIGHTS[new.pop(CLOSENESS)]
    return SETTINGS.save(new, "mixes")
