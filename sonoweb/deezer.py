r"""What an artist released, from Deezer's public catalogue (28 Dec 2026, roadmap 82), for Release Radar.

YouTube Music isn't offered in every country. A server elsewhere gets no songs, albums or singles from it, only an artist's
playlists (measured on the owner's server, 28 Dec 2026), and MusicBrainz, asked next, answered two of eight calls that night.
Deezer's catalogue needs no key and no account. sonomill/discovery/neighbours.py uses it for similar artists.

  ask(path, **q)                 one answer as a dict, {} when Deezer doesn't have it; NoAnswer when it didn't answer
  find(artist, dz)               the Deezer id of an artist (radar.artists() makes them), None when Deezer can't tell
  released(aid, since, today, dz)  their albums, EPs and singles with a day in that time, newest first
  songs(album, dz)               [{"title", "artist", "duration", "made"}]

dz: ask, or a stand-in in tests. What Deezer sees: the names of the artists people play most and the titles of up to three
songs by each, never who plays them. Deezer allows 50 requests in 5 seconds; this asks at most 5 a second.
"""
import re
import time
import urllib.parse

GAP = 0.2
QUOTA = 4                  # Deezer's error code for "too many requests"
MAX_TRACKS = 60
_sleep, _clock = time.sleep, time.time            # replaced in tests
_last = 0.0


class NoAnswer(RuntimeError):
    """Deezer didn't answer. Never the same as "doesn't have it"."""


def _get(url):                                    # replaced in tests
    from sonomill.discovery import neighbours
    return neighbours._get(url)


def ask(path, tries=3, **q):
    global _last
    from sonomill.discovery.neighbours import DEEZER
    url, why = DEEZER + path + "?" + urllib.parse.urlencode(q), ""
    for n in range(tries):
        if n:
            _sleep(2 ** n)
        _sleep(max(0.0, _last + GAP - _clock()))
        _last = _clock()
        try:
            d = _get(url)
        except Exception as e:                    # noqa: BLE001  offline, too slow, cut off
            why = type(e).__name__
            continue
        if not isinstance(d, dict):
            why = "not an answer"
            continue
        err = d.get("error")
        if not err:
            return d
        if not (isinstance(err, dict) and err.get("code") == QUOTA):
            return {}                             # "no data" and the like: an answer
        why = "too many requests"
    raise NoAnswer("Deezer didn't answer (%s)" % why)


def _rows(d):
    return [r for r in (d or {}).get("data") or [] if isinstance(r, dict) and r.get("id")]


def _words(s):
    """For a search: what stands in brackets and the search's own quotes are left out."""
    s = re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", str(s or "")).replace('"', " ")
    return " ".join(s.split())


def find(artist, dz=ask):
    """Two artists can share a name, so the name alone never decides: an artist counts when Deezer has a song of theirs that
    the listener has too. The songs they played most are looked up first, then the best known songs of the namesakes."""
    from sonoweb.radar import _fold, base
    for title in artist.get("heard") or []:
        words = _words(title)
        if not words:
            continue
        for t in _rows(dz("search/track", q='artist:"%s" track:"%s"' % (_words(artist["name"]), words), limit=10)):
            who = t.get("artist") or {}
            if who.get("id") and _fold(who.get("name")) == artist["key"] and base(t.get("title")) == base(title):
                return who["id"]
    for h in [h for h in _rows(dz("search/artist", q=artist["name"], limit=10)) if _fold(h.get("name")) == artist["key"]][:3]:
        if any(base(t.get("title")) in artist["titles"] for t in _rows(dz("artist/%d/top" % h["id"], limit=50))):
            return h["id"]
    return None


def released(aid, since, today, dz=ask):
    """The page is the newest 100: in no artist's case more than some weeks' worth. A day in the future is left for later."""
    out = [r for r in _rows(dz("artist/%d/albums" % int(aid), limit=100))
           if r.get("record_type") != "compile" and since <= str(r.get("release_date") or "") <= today]
    return sorted(out, key=lambda r: r["release_date"], reverse=True)


def year_made(code, this_year=None):
    """The year in a recording's own code (ISRC, "QZES72212345": 2022), 0 without one. An album's day says nothing about its
    songs: an artist can collect the songs of four years on a new album, and they keep their codes (30 Dec 2026)."""
    m = re.match(r"^[A-Z]{2}[A-Z0-9]{3}(\d{2})\d{5}$", str(code or "").replace("-", "").strip().upper())
    if not m:
        return 0
    y = 2000 + int(m.group(1))
    return y if y <= (this_year or time.localtime().tm_year) + 1 else y - 100


def songs(album, dz=ask):
    """made: the year the recording got its code, 0 when Deezer doesn't say."""
    return [{"title": str(t.get("title") or ""), "artist": str((t.get("artist") or {}).get("name") or ""),
             "duration": int(t.get("duration") or 0), "made": year_made(t.get("isrc"))} for t in _rows(dz("album/%d/tracks" % int(album), limit=MAX_TRACKS)) if t.get("title")]
