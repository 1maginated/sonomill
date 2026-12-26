#!/usr/bin/env python3
r"""taste_sources.py (15 Dec 2026, roadmap items 42a to 42c, 42e on 18 Dec): opt-in taste sources a listener connects for themselves.

Plan: docs/designs/taste-connectors-42.md (approved by the owner on 15 Dec). 42a: the shared frame and Last.fm. 42b: YouTube
history from a Google Takeout export (uploaded, see "YouTube history" below). 42c: MyAnimeList, whose shows' openings and
endings (from AnimeThemes) count; AniList does the same without a key (80b, 26 Dec 2026). 42e: Spotify listening history from Spotify's own data download (uploaded, like 42b).
42d step 1 (19 Dec): ListenBrainz by public user name, like Last.fm: loved songs, the last 90 days of listens, and the
songs in the newest playlists ListenBrainz made for them (Weekly Jams, Weekly Exploration, Daily Jams). Sending plays TO
ListenBrainz is Navidrome's own job (the listener adds their ListenBrainz token under You > Your music apps, sonoweb/appsweb.py), so
nothing here posts anything or keeps a token.

What it does
- A listener connects Last.fm on the listener page (You > Music you play elsewhere) by typing their Last.fm user name. Nothing is read
  before that. Only their PUBLIC profile is read, with the server's own Last.fm key (Settings > Services and keys): top
  tracks of the last 6 months, loved tracks and the last 90 days of scrobbles. No password and no token is ever asked for
  or stored.
- What is kept is reduced to artist, title, a count or a date: per listener in users.state_path("taste/..."), so the owner's
  is digest\taste\ and everyone else's digest\users\<uid>\taste\. "Disconnect and delete" removes the file at once.
- recommend.py asks signals() for a bonus per library song, capped by the listener's level: "little" lets the sources make
  up at most 10% of a song's score, "more" at most 20%, "off" none. discovery.py asks discovery_picks() for songs the
  listener plays elsewhere but doesn't have, for at most a quarter of their weekly trial songs, after their usual picks.
- Dated plays (25 Dec 2026, roadmap 83c) from Spotify's and YouTube's files and from ListenBrainz are kept by elsewhere.py in the
  same folder, plays-<source>.json. They also count in the listener's week on Home and in their look back, unless they switch
  that off (set_stats()). ListenBrainz is read every six hours for them, the others when asked or once a week.
- Scrobbles that are Sonomill's own plays (Navidrome scrobbling to Last.fm) are left out by signals(): same song within
  10 minutes of a play in Sonomill's log.

Run by the scheduler every 8 minutes (library-sync, step "taste"): `python taste_sources.py update --due` reads every
source that asked for "Update now" or is a week old, for every listener, and does nothing otherwise.
  python taste_sources.py status [--uid UID]
  python taste_sources.py update --due | --uid UID
Standard library only. No network request is made unless a listener connected a source.
"""
import argparse
import json
import os
import re
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import sonomill.listening  # noqa: F401,E402  (puts the app folder on the import path)
HERE = sonomill.listening.app_folder()

from sonomill.core import safepath  # noqa: E402
from sonomill.core import users as _users  # noqa: E402
from sonomill.core.durable import replace_retry  # noqa: E402

SOURCES = ("listenbrainz", "lastfm", "youtube", "anilist", "mal", "spotify")      # the page's order: free for every server first
NAMES = {"lastfm": "Last.fm", "listenbrainz": "ListenBrainz", "youtube": "YouTube history", "mal": "MyAnimeList",
         "anilist": "AniList", "spotify": "Spotify history"}
KIND = {"lastfm": "name", "listenbrainz": "name", "youtube": "file", "mal": "name", "anilist": "name", "spotify": "file"}           # connected by a public user name, or by uploading an export file
KEYED = ("lastfm", "mal")                              # read with the server's own key
LEVELS = {"off": 0.0, "little": 0.10, "more": 0.20}   # most of a song's score the sources together can make up
DEFAULT_LEVEL = "little"
DISCOVERY_SHARE = 0.25                                 # at most a quarter of a listener's weekly trial songs
WEEK_S = 7 * 86400
RETRY_S = (600, 1800, 7200, 21600, 86400)              # after a failed read: tried again in 10 minutes, then 30, 2 h, 6 h, daily
LATE_S = 3600                                          # the sync runs every 8 minutes: a read an hour overdue isn't being done
RECENT_DAYS = 90
SAME_PLAY_S = 600                                      # a scrobble this close to a Sonomill play of the same song is ours
TOP_LIMIT, LOVED_LIMIT, RECENT_PAGES = 200, 200, 5     # Last.fm pages of 200; 1000 recent scrobbles at most
USER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{1,14}$")  # Last.fm user names: 2 to 15, letter first
NAME_RE = {"lastfm": USER_RE, "mal": re.compile(r"^[A-Za-z0-9_-]{2,16}$"),   # MyAnimeList: 2 to 16
           "anilist": re.compile(r"^[A-Za-z0-9_-]{2,20}$"),
           # ListenBrainz uses MusicBrainz names, which allow more; these cover nearly all, and the name is URL-quoted anyway
           "listenbrainz": re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")}
API = "https://ws.audioscrobbler.com/2.0/"
LFM_PRO = 33                                           # Last.fm's error for a key without Pro (reads only; scrobbling stays free)


class TasteError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code, self.msg = code, msg


# ------------------------------------------------------------------------------------------------ files
def folder(uid=None):
    return _users.state_path("taste", uid)


def _index_path(uid=None):
    return folder(uid) / "sources.json"


DATA_FILES = {"lastfm": "lastfm.json", "listenbrainz": "listenbrainz.json", "youtube": "youtube.json", "mal": "mal.json", "anilist": "anilist.json", "spotify": "spotify.json"}     # fixed names: a request only picks one of these, never builds a path


def _elsewhere():
    from sonomill.listening import elsewhere          # the dated plays of Spotify, ListenBrainz and YouTube (roadmap 83c)
    return elsewhere


def data_path(uid, source):
    name = DATA_FILES.get(source)
    if not name:
        raise TasteError(400, "Unknown source.")
    base = folder(uid)
    p = safepath.inside(base, name)              # code scanning: the path stays inside the listener's taste folder
    if not p:
        raise TasteError(400, "Unknown source.")
    return Path(p)


def _read(p, default):
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, type(default)) else default
    except Exception:
        return default


def _write(p, data, indent=1):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=p.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=indent, separators=None if indent else (",", ":"))
        replace_retry(tmp, p)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def load(uid=None):
    """{"level": "off|little|more", "stats": whether the plays also count in their week and look back, "sources": {source: {"user", "connected_at", "updated_at", "read_at", "wanted_at",
    "matched", "error", "fails", "retry_at"}}}. updated_at is the last try, read_at the last one that worked, fails the
    tries in a row that didn't and retry_at the next one after those. Missing or unreadable means
    nothing is connected."""
    d = _read(_index_path(uid), {})
    level = d.get("level") if d.get("level") in LEVELS else DEFAULT_LEVEL
    src = {k: v for k, v in (d.get("sources") or {}).items() if k in SOURCES and isinstance(v, dict)}
    return {"level": level, "stats": d.get("stats") is not False, "sources": src}


def _save(uid, d):
    _write(_index_path(uid), {"level": d["level"], "stats": d["stats"], "sources": d["sources"]})


# ------------------------------------------------------------------------------------------------ admin switches
def allowed(source, cfg=None):
    """The admin's switch (dashboard\\config.json listener_dashboard.taste_<source>, default on)."""
    if cfg is None:
        try:
            from sonoweb import settings as S
            cfg = S.dash()
        except Exception:
            cfg = {}
    return bool(cfg.get("taste_" + source, True))


# ------------------------------------------------------------------------------------------------ listener actions
def connect(uid, source, name, now=None, cfg=None):
    """Connect a source by its public user name. The first read happens on the next scheduler run (within 8 minutes)."""
    if source not in SOURCES:
        raise TasteError(400, "Unknown source.")
    if KIND[source] != "name":
        raise TasteError(400, "Connect %s by uploading its file." % NAMES[source])
    if not allowed(source, cfg):
        raise TasteError(403, "%s is switched off on this server." % NAMES[source])
    name = str(name or "").strip()
    if not NAME_RE[source].match(name):
        raise TasteError(400, "That doesn't look like a %s user name." % NAMES[source])
    now = now or time.time()
    d = load(uid)
    old = d["sources"].get(source) or {}
    if old.get("user", "").lower() != name.lower():
        try:
            data_path(uid, source).unlink()
        except FileNotFoundError:
            pass
        _elsewhere().forget(uid, source)
        old = {}
    d["sources"][source] = {"user": name, "connected_at": old.get("connected_at") or now, "updated_at": old.get("updated_at"),
                            "read_at": _read_at(uid, source, old), "wanted_at": now, "matched": old.get("matched", 0), "error": ""}
    _save(uid, d)
    return d


def disconnect(uid, source):
    """Disconnect and delete: the entry and the source's data file go at once."""
    if source not in SOURCES:
        raise TasteError(400, "Unknown source.")
    d = load(uid)
    d["sources"].pop(source, None)
    _save(uid, d)
    try:
        data_path(uid, source).unlink()
    except FileNotFoundError:
        pass
    _elsewhere().forget(uid, source)
    return d


def ask_update(uid, source, now=None):
    d = load(uid)
    s = d["sources"].get(source)
    if not s:
        raise TasteError(404, "%s isn't connected." % NAMES.get(source, "That source"))
    if KIND.get(source) != "name":
        raise TasteError(400, "Upload a new %s file to update it." % NAMES[source])
    s["wanted_at"] = now or time.time()
    _save(uid, d)
    return d


def set_level(uid, level):
    if level not in LEVELS:
        raise TasteError(400, "Pick Off, A little or More.")
    d = load(uid)
    d["level"] = level
    _save(uid, d)
    return d


def set_stats(uid, on):
    """Whether plays from elsewhere count in the listener's week and look back. How they steer the mixes is the level."""
    d = load(uid)
    d["stats"] = bool(on)
    _save(uid, d)
    return d


def cap(uid=None):
    """The share of a song's score the sources may make up for this listener; 0 when nothing is connected."""
    d = load(uid)
    if not d["sources"]:
        return 0.0
    return LEVELS[d["level"]]


def forget_user(uid):
    """Removing a listener removes their taste folder."""
    f = folder(uid)
    if f.is_dir():
        for p in f.iterdir():
            if p.is_file():
                p.unlink()
        try:
            f.rmdir()
        except OSError:
            pass


# ------------------------------------------------------------------------------------------------ Last.fm
def _ua():
    try:
        from sonomill.core import sonokeys
        return sonokeys.user_agent("taste")
    except Exception:
        return "Sonomill (https://github.com/1maginated/sonomill)"


def _http(params, key, opener=None):
    q = dict(params, api_key=key, format="json")
    req = urllib.request.Request(API + "?" + urllib.parse.urlencode(q), headers={"User-Agent": _ua()})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=15) as r:
            status, body = 200, r.read()
    except urllib.error.HTTPError as e:                # Last.fm sends its own error number in the body of a 4xx
        status, body = e.code, e.read()
    d = _parsed(body)
    if isinstance(d, dict) and (status == 200 or d.get("error")):
        return d
    raise TasteError(502, "Last.fm answered with HTTP %s." % status if status != 200 else
                     "Last.fm's answer wasn't data, most likely a web page or an empty reply.")


def _parsed(body):
    try:
        return json.loads(body)
    except ValueError:                                 # also UnicodeDecodeError
        return None


def _lfm_key():
    try:
        from sonomill.core import sonokeys
        return sonokeys.get("lastfm_api_key") or ""
    except Exception:
        return ""


def lastfm_ready():
    """False when this server is known not to get an answer from Last.fm: no key, or the newest test of today's key failed
    (since 1 December 2026 reads want a Pro subscription on the key's owner). True while nobody has tried."""
    try:
        from sonomill.core import sonokeys
        if not sonokeys.get("lastfm_api_key"):
            return False
        return (sonokeys.last_test("lastfm_api_key") or {}).get("ok") is not False
    except Exception:
        return True


def _note_key(ok, why):
    """What a listener's read just showed about the server's Last.fm key, kept as that key's test result (Services and keys),
    so the page stops offering Last.fm, or offers it again, without anyone pressing Test. Written only when it is news."""
    try:
        from sonomill.core import sonokeys
        if ok == lastfm_ready() or not sonokeys.get("lastfm_api_key"):
            return
        sonokeys.record_test("lastfm_api_key", ok, why)
    except Exception:
        pass


def _tracks(rows, with_date=False):
    out = []
    for t in rows if isinstance(rows, list) else [rows] if isinstance(rows, dict) else []:
        art = t.get("artist") or {}
        art = art.get("name") or art.get("#text") if isinstance(art, dict) else art
        title = t.get("name") or ""
        if not art or not title or (t.get("@attr") or {}).get("nowplaying"):
            continue
        row = {"artist": str(art)[:200], "title": str(title)[:200]}
        if with_date:
            try:
                row["uts"] = int((t.get("date") or {}).get("uts"))
            except (TypeError, ValueError):
                continue
        else:
            try:
                row["count"] = int(t.get("playcount") or 1)
            except (TypeError, ValueError):
                row["count"] = 1
        out.append(row)
    return out


def fetch_lastfm(name, now, key, http=None):
    """The public profile's top tracks (6 months), loved tracks and last 90 days of scrobbles, reduced. Raises TasteError
    with a plain message when the user doesn't exist, the profile is private or the server has no Last.fm key."""
    if not key:
        raise TasteError(503, "This server has no Last.fm key yet. Ask the admin to add one in Settings > Services and keys.")
    http = http or _http

    def ask(params):
        d = http(params, key)
        if isinstance(d, dict) and d.get("error"):
            code = d.get("error")
            if code == 6:
                raise TasteError(404, "Last.fm has no user called %s." % name)
            if code == 17:
                raise TasteError(403, "%s's Last.fm listening is private. Make it public in Last.fm's privacy settings, "
                                      "or disconnect it here." % name)
            if code == LFM_PRO:
                raise TasteError(402, "Since 1 December 2026 Last.fm only answers a server whose key belongs to a Last.fm Pro "
                                      "subscriber, and this server's doesn't. ListenBrainz is free and works here.")
            if code in (10, 26):
                raise TasteError(403, "Last.fm doesn't accept this server's API key. Ask the admin to check it in Settings > "
                                      "Services and keys.")
            if code == 29:
                raise TasteError(502, "Last.fm asked Sonomill to slow down.")
            raise TasteError(502, "Last.fm didn't answer properly (error %s)." % code)
        return d or {}

    top = _tracks((ask({"method": "user.gettoptracks", "user": name, "period": "6month", "limit": TOP_LIMIT})
                   .get("toptracks") or {}).get("track") or [])
    loved = _tracks((ask({"method": "user.getlovedtracks", "user": name, "limit": LOVED_LIMIT})
                     .get("lovedtracks") or {}).get("track") or [], with_date=True)
    recent, since = [], int(now - RECENT_DAYS * 86400)
    for page in range(1, RECENT_PAGES + 1):
        r = ask({"method": "user.getrecenttracks", "user": name, "from": since, "limit": 200, "page": page})
        block = r.get("recenttracks") or {}
        recent += _tracks(block.get("track") or [], with_date=True)
        try:
            pages = int((block.get("@attr") or {}).get("totalPages") or 1)
        except (TypeError, ValueError):
            pages = 1
        if page >= pages:
            break
    return {"user": name, "fetched_at": now, "top": top, "loved": loved, "recent": recent}


# ------------------------------------------------------------------------------------------------ ListenBrainz (42d)
# Public reads only, no token: a listener's listens, loved songs and the playlists ListenBrainz makes for them are public
# on ListenBrainz (https://listenbrainz.readthedocs.io/en/latest/users/api/). Stats are not read: when Navidrome sends the
# listener's Sonomill plays to ListenBrainz, totals can't tell those apart, while dated listens can (_ours), as for Last.fm.
LB_API = "https://api.listenbrainz.org/1/"
LB_PAGES, LB_PAGE = 10, 1000                           # listens in one read: 1000 to a page is ListenBrainz's own limit. Older
                                                       # ones come with the next reads, so a long history never asks for much at once
LB_OVERLAP_S = 2 * 86400                               # Spotify can hand its plays to ListenBrainz hours late
LB_EVERY_S, LB_MORE_S = 6 * 3600, 3600                 # listens are read this often, and sooner while older ones are still to come
LB_LOVED = 200
LB_LIST_TRACKS = 100
# the playlists ListenBrainz makes for a listener, by the "source_patch" in their JSPF extension (or their title)
LB_LISTS = {"weekly-jams": "Weekly Jams", "weekly-exploration": "Weekly Exploration", "daily-jams": "Daily Jams"}
_JSPF = "https://musicbrainz.org/doc/jspf#playlist"


def _lb_get(path, params=None, get=None):
    url = LB_API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    return (get or _get_json)(url)


def _lb_status(status, name):
    if status == 404:
        raise TasteError(404, "ListenBrainz has no user called %s." % name)
    if status == 429:
        raise TasteError(503, "ListenBrainz asked Sonomill to slow down.")
    if status not in (200, 204):
        raise TasteError(502, "ListenBrainz didn't answer properly (HTTP %s)." % status)


def _lb_song(meta):
    meta = meta if isinstance(meta, dict) else {}
    art, title = str(meta.get("artist_name") or "").strip(), str(meta.get("track_name") or "").strip()
    return {"artist": art[:200], "title": title[:200]} if art and title else None


def _lb_kind(pl):
    ext = ((pl.get("extension") or {}).get(_JSPF) or {})
    algo = ((ext.get("additional_metadata") or {}).get("algorithm_metadata") or {})
    patch = str(algo.get("source_patch") or "").lower()
    if patch in LB_LISTS:
        return patch
    title = str(pl.get("title") or "").lower()
    for k, v in LB_LISTS.items():
        if title.startswith(v.lower()):
            return k
    return None


def _lb_mbid(identifier):
    ident = identifier[0] if isinstance(identifier, list) and identifier else identifier
    m = re.search(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})", str(ident or ""), re.I)
    return m.group(1).lower() if m else None


def _lb_play(r):
    """One listen as elsewhere.py keeps it, or None: (time, artist, title, seconds, place). A play that Navidrome sent there is Sonomill's own."""
    meta = r.get("track_metadata") if isinstance(r.get("track_metadata"), dict) else {}
    song, info = _lb_song(meta), meta.get("additional_info") if isinstance(meta.get("additional_info"), dict) else {}
    if not song or str(info.get("submission_client") or "").lower() == "navidrome":
        return None
    try:
        seconds = int(float(info.get("duration_ms") or 0) / 1000 or float(info.get("duration") or 0))
    except (TypeError, ValueError, OverflowError):
        seconds = 0
    place = _elsewhere().place_of(info.get("music_service"), info.get("music_service_name"), info.get("origin_url"), info.get("spotify_id"))
    return [int(r["listened_at"]), song["artist"], song["title"], seconds, place]


def _lb_listens(q, name, first, get, pages, max_ts=None, sleep=time.sleep):
    """Listens from max_ts (or now) back to `first`, at most `pages` pages. -> (plays, where to go on next time or None)."""
    out = []
    for n in range(pages):
        if n:
            sleep(1)                                   # ListenBrainz asks for no more than one call a second
        params = {"count": LB_PAGE}
        if max_ts:
            params["max_ts"] = int(max_ts)
        status, d = _lb_get("user/%s/listens" % q, params, get)
        if n and status == 429:
            return out, max_ts                         # it is busy: what came is kept, the rest is asked for next time
        _lb_status(status, name)
        listens = [r for r in ((d or {}).get("payload") or {}).get("listens") or [] if isinstance(r, dict)]
        times = [int(r["listened_at"]) for r in listens if isinstance(r.get("listened_at"), (int, float))]
        out += [p for p in (_lb_play(r) for r in listens if isinstance(r.get("listened_at"), (int, float)) and r["listened_at"] >= first) if p]
        if not times or min(times) <= first or (max_ts and min(times) >= max_ts):
            return out, None
        max_ts = min(times)
    return out, max_ts


def fetch_listenbrainz(name, now, key=None, get=None, have=None, sleep=time.sleep):
    """Listens (dated, for elsewhere.py), loved songs and the newest Weekly Jams, Weekly Exploration and Daily Jams, reduced to artist, title
    and, for listens, time, length and service. have: {"newest": the last listen that is kept, "back": where older ones go on} from the
    read before. `key` is unused: public data needs none."""
    q = urllib.parse.quote(name, safe="")
    have = have or {}
    first, newest, back = _elsewhere().since(now), have.get("newest"), have.get("back")
    plays, more = _lb_listens(q, name, max(first, newest - LB_OVERLAP_S) if newest else first, get, LB_PAGES, sleep=sleep)
    if newest and back:                                # the new ones are in; go on where the last read of the old ones stopped
        sleep(1)
        older, more = _lb_listens(q, name, first, get, LB_PAGES, back, sleep)
        plays += older
    since = int(now - RECENT_DAYS * 86400)
    recent = [{"artist": p[1], "title": p[2], "uts": p[0]} for p in plays if p[0] >= since]
    status, d = _lb_get("feedback/user/%s/get-feedback" % q, {"score": 1, "metadata": "true", "count": LB_LOVED}, get)
    _lb_status(status, name)
    loved = [s for s in (_lb_song((f or {}).get("track_metadata")) for f in (d or {}).get("feedback") or []) if s]
    status, d = _lb_get("user/%s/playlists/createdfor" % q, {"count": 25}, get)
    _lb_status(status, name)
    newest = {}
    for item in (d or {}).get("playlists") or []:
        pl = (item or {}).get("playlist") or {}
        kind, mbid = _lb_kind(pl), _lb_mbid(pl.get("identifier"))
        if kind and mbid and (kind not in newest or str(pl.get("date") or "") > newest[kind][0]):
            newest[kind] = (str(pl.get("date") or ""), mbid, str(pl.get("title") or LB_LISTS[kind])[:120])
    picks, lists = [], []
    for kind in LB_LISTS:
        if kind not in newest:
            continue
        date, mbid, title = newest[kind]
        status, d = _lb_get("playlist/%s" % mbid, None, get)
        if status != 200:
            continue                                   # one list that won't open doesn't spoil the rest
        n = 0
        for t in ((d or {}).get("playlist") or {}).get("track") or []:
            art, title_ = str((t or {}).get("creator") or "").strip(), str((t or {}).get("title") or "").strip()
            if art and title_ and n < LB_LIST_TRACKS:
                picks.append({"artist": art[:200], "title": title_[:200], "list": kind})
                n += 1
        lists.append({"kind": kind, "title": title, "date": date[:10], "songs": n})
    return {"user": name, "fetched_at": now, "recent": recent, "loved": loved, "picks": picks, "lists": lists,
            "plays": plays, "back": more}


def _lb_pick_why(r):
    return "in your ListenBrainz %s" % LB_LISTS.get(r.get("list"), "playlist")


def _lb_pick_strength(r):
    # Jams are songs ListenBrainz expects them to like already; Exploration is new to them, so it counts a little less
    return 0.45 if r.get("list") == "weekly-exploration" else 0.6


# ------------------------------------------------------------------------------------------------ YouTube history (42b)
# The listener picks watch-history.json from a Google Takeout export ("YouTube and YouTube Music", history, JSON format).
# The listener page reads the file in the browser and sends only the lines that can be music from the last 90 days, counted
# per video ({title, channel, count, last, music}); the full history never leaves their device. parse_youtube() checks and
# reduces those lines again here, so the server never relies on the page: only artist, title, a count and a date are kept.
YT_MAX_ROWS = 4000
MAX_SONGS, MAX_PLAYS = 60_000, 150_000                 # in one upload; years of heavy listening stay under both
YT_MAX_BYTES = 8_000_000                               # what the upload route accepts (the page sends far less)
_WATCHED = re.compile(r"^(?:Watched|Vu|A regardé|Visto|Has visto|Assistiu a|Angesehen:?|Bekeken|Guardato|Obejrzano)\s+", re.I)
_VEVO = re.compile(r"VEVO$")
_DASH = re.compile(r" [-\u2013\u2014] ")              # on whitespace already collapsed to single spaces (linear time)


def _one_space(s):
    return " ".join(str(s or "").split())


def _music(artist, title):
    """False for podcasts, trailers, gameplay and the like, by the same words as for browser listens."""
    from sonomill.tags import songid
    return songid.listen_kind({"artist": artist, "title": title})[0] == "music"


def _dated(body, song):
    """What the page made of a history file, {"songs": [[...]], "plays": [[time it began, song, seconds]]} -> [(time, artist, title,
    seconds)]. song() turns one entry of "songs" into (artist, title), or None when it isn't a song."""
    songs, plays = body.get("songs"), body.get("plays")
    if not isinstance(songs, list) or not isinstance(plays, list) or len(songs) > MAX_SONGS or len(plays) > MAX_PLAYS:
        raise TasteError(400, "That file couldn't be read.")
    named, out = [song(x) if isinstance(x, list) else None for x in songs], []
    for p in plays:
        if isinstance(p, list) and len(p) == 3 and isinstance(p[1], int) and 0 <= p[1] < len(named) and named[p[1]]:
            out.append((p[0], named[p[1]][0], named[p[1]][1], p[2]))
    return out


def _yt_song(title, channel, music):
    """(artist, title) when a watched video is a song, else None. Songs are: YouTube Music plays, "Artist - Topic" channels
    (YouTube's own song uploads), VEVO channels, and "Artist - Title" videos posted by that artist's channel."""
    title = _WATCHED.sub("", _one_space(str(title or "")[:400]))[:300]
    channel = _one_space(str(channel or "")[:300])[:200]
    if not title or not channel or title.startswith("http"):
        return None
    if channel.lower().endswith(" - topic") and len(channel) > 8:
        return channel[:-8], title
    parts = _DASH.split(title, maxsplit=1)
    if len(parts) == 2 and parts[0] and parts[1]:
        left = norm_artist(parts[0])
        chan = norm(_VEVO.sub("", channel))
        if left and (left == chan or chan.startswith(left) or left.startswith(chan) or music or _VEVO.search(channel)):
            return parts[0], parts[1]
    if music or _VEVO.search(channel):
        return _VEVO.sub("", channel).strip() or channel, title
    return None


def parse_youtube(rows, now):
    """The page's lines -> {"songs": [{artist, title, count, last}]}, music from the last 90 days only, most watched first."""
    if not isinstance(rows, list):
        raise TasteError(400, "That file couldn't be read. Pick watch-history.json from your Takeout export.")
    since, out = now - RECENT_DAYS * 86400, {}
    for r in rows[:YT_MAX_ROWS]:
        if not isinstance(r, dict):
            continue
        try:
            last, n = float(r.get("last")), int(r.get("count") or 1)
        except (TypeError, ValueError):
            continue
        if last < since or last > now + 86400 or n < 1:
            continue
        song = _yt_song(r.get("title"), r.get("channel"), bool(r.get("music")))
        if not song:
            continue
        art, tit = song[0][:200], song[1][:200]
        k = (norm_artist(art), norm(tit))
        if not k[0] or not k[1]:
            continue
        o = out.setdefault(k, {"artist": art, "title": tit, "count": 0, "last": 0})
        o["count"] += min(n, 500)
        o["last"] = max(o["last"], int(last))
    songs = sorted(out.values(), key=lambda x: (-x["count"], -x["last"]))
    return {"songs": songs}


def import_youtube(uid, rows, now=None, cfg=None):
    """Connect the YouTube source from an upload, or add a newer file's plays to it. rows as a list is what a page from before
    roadmap 83c sends: counts without dates, which replace what an earlier upload kept."""
    if not allowed("youtube", cfg):
        raise TasteError(403, "%s is switched off on this server." % NAMES["youtube"])
    now = now or time.time()
    if isinstance(rows, dict):
        def song(x):
            got = _yt_song(x[0], x[1], bool(x[2])) if len(x) == 3 else None
            return got if got and _music(*got) else None
        return _keep_plays(uid, "youtube", _dated(rows, song), now, "No music was found in that file. Pick watch-history.json from "
                           "a Takeout export of \"YouTube and YouTube Music\" history, in JSON format.")
    data = parse_youtube(rows, now)
    if not data["songs"]:
        raise TasteError(400, "No music from the last 90 days was found in that file. Pick watch-history.json from a "
                              "Takeout export of \"YouTube and YouTube Music\" history, in JSON format.")
    return _keep_upload(uid, "youtube", data, now)


# ------------------------------------------------------------------------------------------------ Spotify history (42e)
# The listener asks Spotify for their data (Account privacy > Download your data). Either download works: "Account data"
# has StreamingHistory_music_*.json (the last year: endTime, artistName, trackName, msPlayed), "Extended streaming history"
# has Streaming_History_Audio_*.json (ts, master_metadata_album_artist_name, master_metadata_track_name, ms_played, and
# also IP address, device and country). The listener page reads every file they pick in the browser and sends only
# {artist, title, count, last} per song: plays of 30 seconds or more (what Spotify itself counts as a stream), songs only
# (no podcasts or audiobooks), from the last 365 days. IP addresses, devices and everything
# else stay on their device. parse_spotify() checks and reduces the lines again here.
SP_KEEP_DAYS = 365          # Spotify's own "Account data" covers a year, and the download takes days to arrive
SP_MAX_ROWS = 6000
SP_MAX_BYTES = 8_000_000


def parse_spotify(rows, now):
    """The page's lines -> {"songs": [{artist, title, count, last}]}, the last 365 days, most played first."""
    if not isinstance(rows, list):
        raise TasteError(400, "Those files couldn't be read. Pick the StreamingHistory files from your Spotify data download.")
    since, out = now - SP_KEEP_DAYS * 86400, {}
    for r in rows[:SP_MAX_ROWS]:
        if not isinstance(r, dict):
            continue
        try:
            last, n = float(r.get("last")), int(r.get("count") or 1)
        except (TypeError, ValueError):
            continue
        if last < since or last > now + 86400 or n < 1:
            continue
        art, tit = _one_space(str(r.get("artist") or "")[:400])[:200], _one_space(str(r.get("title") or "")[:400])[:200]
        k = (norm_artist(art), norm(tit))
        if not k[0] or not k[1]:
            continue
        o = out.setdefault(k, {"artist": art, "title": tit, "count": 0, "last": 0})
        o["count"] += min(n, 2000)
        o["last"] = max(o["last"], int(last))
    songs = sorted(out.values(), key=lambda x: (-x["count"], -x["last"]))
    return {"songs": songs}


def import_spotify(uid, rows, now=None, cfg=None):
    """Connect the Spotify source from an upload, or add newer files' plays to it. rows as a list: as for import_youtube()."""
    if not allowed("spotify", cfg):
        raise TasteError(403, "%s is switched off on this server." % NAMES["spotify"])
    now = now or time.time()
    if isinstance(rows, dict):
        plays = _dated(rows, lambda x: x if len(x) == 2 else None)
        return _keep_plays(uid, "spotify", plays, now, "No songs were found in those files. Pick the StreamingHistory_music or "
                           "Streaming_History_Audio files from your Spotify data download.")
    data = parse_spotify(rows, now)
    if not data["songs"]:
        raise TasteError(400, "No songs from the last year were found in those files. Pick the StreamingHistory_music or "
                              "Streaming_History_Audio files from your Spotify data download.")
    return _keep_upload(uid, "spotify", data, now)


def _keep_upload(uid, source, data, now):
    data["fetched_at"] = now
    _write(data_path(uid, source), data)
    return _uploaded(uid, source, len(data["songs"]), now)


def _keep_plays(uid, source, plays, now, nothing):
    """An upload with dates goes to the plays from elsewhere, on top of what is there."""
    E = _elsewhere()
    plays = E.clean([(t, a, n, sec, source) for t, a, n, sec in plays], now)
    if not plays:
        raise TasteError(400, nothing)
    E.add(uid, source, plays, now)
    data_path(uid, source).unlink(missing_ok=True)      # the counts an older version kept: these plays are in them
    return _uploaded(uid, source, len(E.read(uid, source)["songs"]), now)


def _uploaded(uid, source, songs, now):
    d = load(uid)
    old = d["sources"].get(source) or {}
    d["sources"][source] = {"user": "", "connected_at": old.get("connected_at") or now, "updated_at": now,
                            "wanted_at": None, "matched": songs, "error": ""}
    _save(uid, d)
    return d


# ------------------------------------------------------------------------------------------------ MyAnimeList (42c)
# The listener types their MyAnimeList user name. Their PUBLIC anime list is read with the Client ID the admin adds once in
# Settings > Services and keys (mal_client_id; no listener login). Shows they are watching, or scored 8 or more, are looked up
# on AnimeThemes (public, no key) for their openings and endings; only those songs are kept: artist, title, show, OP or ED.
MAL_API = "https://api.myanimelist.net/v2/users/%s/animelist"
THEMES_API = "https://api.animethemes.moe/anime"
MAL_PAGES, MAL_PAGE = 5, 1000                          # 5000 list entries at most
MAL_SHOWS, THEMES_BATCH = 300, 25                      # shows looked up, and per AnimeThemes request
MAL_GOOD = 8                                           # a score of 8 or more counts, as does "watching"


def _mal_key():
    try:
        from sonomill.core import sonokeys
        return sonokeys.get("mal_client_id") or ""
    except Exception:
        return ""


HOSTS = {"api.listenbrainz.org": "ListenBrainz", "api.myanimelist.net": "MyAnimeList", "api.animethemes.moe": "AnimeThemes",
         "graphql.anilist.co": "AniList"}
BUSY = (429, 502, 503, 504)
BUSY_WAIT_S = 5


def _get_json(url, headers=None, opener=None, sleep=time.sleep, post=None):
    """(status, json or None). HTTP errors come back as their status, never raised; a service that is busy for a moment is
    asked once more. An empty answer is None (ListenBrainz sends one, HTTP 204, when it has nothing). An answer that
    isn't JSON raises TasteError with the service's name. `post` is a question sent as JSON (AniList takes them that way)."""
    headers = dict(headers or {}, **{"User-Agent": _ua(), "Accept": "application/json"})
    if post is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, headers=headers, data=None if post is None else json.dumps(post).encode("utf-8"))
    for last in (False, True):
        try:
            with (opener or urllib.request.urlopen)(req, timeout=20) as r:
                status, body = getattr(r, "status", 200), r.read()
        except urllib.error.HTTPError as e:
            if e.code in BUSY and not last:
                sleep(BUSY_WAIT_S)
                continue
            return e.code, None
        if not body.strip():
            return status, None
        d = _parsed(body)
        if d is None:
            raise TasteError(502, "%s's answer wasn't data, most likely a web page (HTTP %s)."
                             % (HOSTS.get(urllib.parse.urlsplit(url).hostname, "The service"), status))
        return status, d


def _mal_list(name, key, get):
    shows = []
    for page in range(MAL_PAGES):
        q = urllib.parse.urlencode({"fields": "list_status", "limit": MAL_PAGE, "offset": page * MAL_PAGE, "nsfw": "true"})
        status, d = get(MAL_API % urllib.parse.quote(name, safe="") + "?" + q, {"X-MAL-CLIENT-ID": key})
        if status == 404:
            raise TasteError(404, "MyAnimeList has no user called %s." % name)
        if status in (401, 403):
            raise TasteError(403, "%s's anime list on MyAnimeList isn't public. Make it public in MyAnimeList's list "
                                  "settings, or disconnect it here." % name)
        if status == 400:
            raise TasteError(403, "MyAnimeList refused the request (HTTP 400), most often because of a wrong Client ID. Ask "
                                  "the admin to check it in Settings > Services and keys.")
        if status != 200 or not isinstance(d, dict):
            raise TasteError(502, "MyAnimeList didn't answer properly (HTTP %s)." % status)
        rows = d.get("data") or []
        for r in rows:
            node, ls = r.get("node") or {}, r.get("list_status") or {}
            try:
                sid, score = int(node.get("id")), int(ls.get("score") or 0)
            except (TypeError, ValueError):
                continue
            st = str(ls.get("status") or "")
            if st == "watching" or score >= MAL_GOOD:
                shows.append({"id": sid, "show": str(node.get("title") or "")[:200], "status": st, "score": score})
        if len(rows) < MAL_PAGE or not (d.get("paging") or {}).get("next"):
            break
    shows.sort(key=lambda x: (x["status"] != "watching", -x["score"]))
    return shows[:MAL_SHOWS]


def _themes(shows, get):
    by_id, out = {s["id"]: s for s in shows}, []
    ids = list(by_id)
    for i in range(0, len(ids), THEMES_BATCH):
        q = urllib.parse.urlencode({"filter[has]": "resources", "filter[site]": "MyAnimeList",
                                    "filter[external_id]": ",".join(str(x) for x in ids[i:i + THEMES_BATCH]),
                                    "include": "resources,animethemes.song.artists", "page[size]": 100})
        status, d = get(THEMES_API + "?" + q, {})
        if status != 200 or not isinstance(d, dict):
            raise TasteError(502, "AnimeThemes didn't answer properly (HTTP %s)." % status)
        for a in d.get("anime") or []:
            mal = next((r.get("external_id") for r in a.get("resources") or [] if r.get("site") == "MyAnimeList"), None)
            show = by_id.get(mal) if isinstance(mal, int) else None
            if not show:
                continue
            for t in a.get("animethemes") or []:
                song = t.get("song") or {}
                arts = [str(x.get("name") or "") for x in song.get("artists") or [] if x.get("name")]
                kind = str(t.get("type") or "")
                if song.get("title") and arts and kind in ("OP", "ED"):
                    out.append({"artist": arts[0][:200], "artists": ", ".join(arts)[:300], "title": str(song["title"])[:200], "show": show["show"],
                                "kind": kind, "status": show["status"], "score": show["score"]})
    return out


def fetch_mal(name, now, key, get=None):
    """The public anime list's watching and 8+ shows, and their openings and endings from AnimeThemes, reduced."""
    if not key:
        raise TasteError(503, "This server has no MyAnimeList Client ID yet. Ask the admin to add one in Settings > "
                              "Services and keys.")
    get = get or _get_json
    shows = _mal_list(name, key, get)
    return {"user": name, "fetched_at": now, "shows": len(shows), "themes": _themes(shows, get) if shows else []}


# ------------------------------------------------------------------------------------------------ AniList (roadmap 80b, 26 Dec 2026)
# The same as MyAnimeList, for people who keep their list on AniList: their PUBLIC anime list by user name, then the openings
# and endings of the shows they're watching or scored 8 or more. AniList needs no key, so it works on every server. It names the
# MyAnimeList number of nearly every show, which is what AnimeThemes is asked with; a show without one is left out.
# Its terms allow free use by an app like this and forbid mass collection: one listener's list, once a week.
ANILIST_API = "https://graphql.anilist.co"
ANILIST_CHUNK, ANILIST_CHUNKS = 500, 10                # AniList's most per request; 5000 list entries, as above
ANILIST_ASK = """query ($name: String, $chunk: Int, $size: Int) {
  MediaListCollection(userName: $name, type: ANIME, chunk: $chunk, perChunk: $size) {
    hasNextChunk
    lists { entries { status score(format: POINT_10) media { idMal title { romaji english } } } }
  }
}"""


def _anilist_list(name, get):
    shows = {}
    for chunk in range(1, ANILIST_CHUNKS + 1):
        status, d = get(ANILIST_API, {}, post={"query": ANILIST_ASK, "variables": {"name": name, "chunk": chunk, "size": ANILIST_CHUNK}})
        if status == 404:
            raise TasteError(404, "AniList shows no list for %s. Check the name, and that the profile isn't private in AniList's "
                                  "settings." % name)
        got = ((d or {}).get("data") or {}).get("MediaListCollection") if isinstance(d, dict) and not d.get("errors") else None
        if status != 200 or not isinstance(got, dict):
            raise TasteError(502, "AniList didn't answer properly (HTTP %s)." % status)
        for part in got.get("lists") or []:             # one list per status, and the listener's own, which can repeat a show
            for e in part.get("entries") or []:
                m = e.get("media") or {}
                try:
                    sid, score = int(m.get("idMal") or 0), int(e.get("score") or 0)
                except (TypeError, ValueError):
                    continue
                st = "watching" if e.get("status") in ("CURRENT", "REPEATING") else str(e.get("status") or "").lower()
                if sid > 0 and (st == "watching" or score >= MAL_GOOD):
                    names = m.get("title") or {}
                    shows[sid] = {"id": sid, "show": str(names.get("romaji") or names.get("english") or "")[:200], "status": st, "score": score}
        if not got.get("hasNextChunk"):
            break
    return sorted(shows.values(), key=lambda x: (x["status"] != "watching", -x["score"]))[:MAL_SHOWS]


def fetch_anilist(name, now, key=None, get=None):
    """The public AniList anime list, reduced exactly like fetch_mal's."""
    get = get or _get_json
    shows = _anilist_list(name, get)
    return {"user": name, "fetched_at": now, "shows": len(shows), "themes": _themes(shows, get) if shows else []}


ANIME = ("mal", "anilist")                             # both keep "themes"


def _theme_why(r, source="mal"):
    what = "opening" if r.get("kind") == "OP" else "ending"
    how = "which you're watching" if r.get("status") == "watching" else "which you scored %s" % r.get("score")
    return "the %s of %s, %s on %s" % (what, r.get("show") or "a show", how, NAMES[source])


def _theme_strength(r):
    return 0.7 if r.get("status") == "watching" else min(0.8, 0.55 + 0.1 * (int(r.get("score") or 8) - MAL_GOOD))


# ------------------------------------------------------------------------------------------------ matching
# 15 Dec 2026 (code scanning alert 82): names come from a listener's own Last.fm, YouTube or MyAnimeList data, so every
# pattern here runs in linear time: text is cut to MAX_NAME characters, whitespace is collapsed first, brackets are removed
# by one left-to-right pass, and no pattern starts with an open-ended \s* or \s+ that a long run of spaces could backtrack over.
MAX_NAME = 300
_FEAT = re.compile(r" (?:feat\.?|ft\.?|featuring|with) .*$")
_ARTIST_SPLIT = re.compile(r",|&|\bx\b|\band\b|\u2022")


def _drop_brackets(s):
    """'Song (Live) [2019]' -> 'Song   ': each ( or [ up to the first ) or ] after it becomes one space, as before."""
    out, i, n = [], 0, len(s)
    while i < n:
        ch = s[i]
        if ch in "([":
            ends = [j for j in (s.find(")", i + 1), s.find("]", i + 1)) if j >= 0]
            if not ends:                 # no closer after this one, so none after any later opener either
                out.append(s[i:])
                break
            out.append(" ")
            i = min(ends) + 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _clean(s):
    s = unicodedata.normalize("NFKD", str(s or "")[:MAX_NAME]).encode("ascii", "ignore").decode().lower()
    return " ".join(s.split())


def norm(s):
    s = " ".join(_drop_brackets(_clean(s)).split())
    s = _FEAT.sub("", s)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def norm_artist(s):
    s = _ARTIST_SPLIT.split(str(s or "")[:MAX_NAME], maxsplit=1)[0]     # on the text as given: "X" is not the "x" of "A x B"
    return norm(s)


def song_keys(s):
    """Every (artist, title) a library song can be known by elsewhere, the file's own tags first. digest.build_songs()
    keeps a YouTube song's video title ("Tide - Tide - Blue Hour") as its title, which no other service calls it."""
    a, t = s.get("tag") or ("", "")
    out = []
    for artist, title in ((a, t), (s.get("artist"), t), (a, s.get("title")), (s.get("artist"), s.get("title"))):
        k = (norm_artist(artist), norm(title))
        if k[0] and k[1] and k not in out:
            out.append(k)
    return out


def _plays_index(songs, sonomill_plays):
    out = {}
    for t, sid in sonomill_plays or ():
        s = songs.get(sid)
        for k in song_keys(s) if s else ():
            out.setdefault(k, []).append(float(t))
    return out


def _ours(row, played):
    times = played.get((norm_artist(row["artist"]), norm(row["title"])))
    return bool(times) and any(abs(row["uts"] - t) <= SAME_PLAY_S for t in times)


def _songs(uid, source, now=None):
    """[{artist, title, count, last}] of an uploaded history: its last year (YouTube: 90 days), or the counts an older version kept."""
    days = RECENT_DAYS if source == "youtube" else SP_KEEP_DAYS
    got = _elsewhere().counts(uid, source, (now or time.time()) - days * 86400)
    return _read(data_path(uid, source), {}).get("songs") or [] if got is None else got


def _recent(uid, source, data, now=None):
    """[{artist, title, uts, place?}]: the dated plays of the last 90 days of a source read by name."""
    got = _elsewhere().recent(uid, source, (now or time.time()) - RECENT_DAYS * 86400)
    return data.get("recent") or [] if got is None else got


def _on(row, name):
    """The service a play was on: ListenBrainz passes on what was played on Spotify, YouTube and others."""
    places = _elsewhere().PLACES
    return name if row.get("place") in (None, "other") else places[row["place"]]


def taste_counts(uid, songs=None, sonomill_plays=None):
    """({(artist, title): (strength 0..1, reason)}, {artist: (strength 0..1, reason)}) from every connected source."""
    d = load(uid)
    tracks, artists = {}, {}

    def put(table, key, v, why):
        if key and v > table.get(key, (0, ""))[0]:
            table[key] = (v, why)

    def artist_strengths(counts, why):
        top_n = max(counts.values()) if counts else 0
        for a, n in counts.items():
            if a and top_n:
                put(artists, a, 0.15 + 0.25 * n / top_n, why)

    if "lastfm" in d["sources"] and allowed("lastfm"):
        data = _read(data_path(uid, "lastfm"), {})
        played = _plays_index(songs or {}, sonomill_plays)
        for r in data.get("loved") or []:
            put(tracks, (norm_artist(r["artist"]), norm(r["title"])), 1.0, "you loved this on Last.fm")
        top = data.get("top") or []
        for i, r in enumerate(top):
            put(tracks, (norm_artist(r["artist"]), norm(r["title"])), 0.9 - 0.5 * i / max(1, len(top)), "one of your top songs on Last.fm")
        recent = [r for r in data.get("recent") or [] if not _ours(r, played)]
        counts, acounts = {}, {}
        for r in recent:
            k = (norm_artist(r["artist"]), norm(r["title"]))
            counts[k] = counts.get(k, 0) + 1
            acounts[k[0]] = acounts.get(k[0], 0) + 1
        for k, n in counts.items():
            put(tracks, k, min(0.8, 0.3 + 0.1 * n), "you play this on Last.fm")
        for r in top:
            a = norm_artist(r["artist"])
            acounts[a] = acounts.get(a, 0) + int(r.get("count") or 1)
        artist_strengths(acounts, "on Last.fm")
    if "listenbrainz" in d["sources"] and allowed("listenbrainz"):
        data = _read(data_path(uid, "listenbrainz"), {})
        played = _plays_index(songs or {}, sonomill_plays)
        for r in data.get("loved") or []:
            put(tracks, (norm_artist(r["artist"]), norm(r["title"])), 1.0, "you loved this on ListenBrainz")
        for r in data.get("picks") or []:
            put(tracks, (norm_artist(r["artist"]), norm(r["title"])), _lb_pick_strength(r), _lb_pick_why(r))
        counts, acounts, where = {}, {}, {}
        for r in _recent(uid, "listenbrainz", data):
            if _ours(r, played):
                continue
            k = (norm_artist(r["artist"]), norm(r["title"]))
            counts[k] = counts.get(k, 0) + 1
            acounts[k[0]] = acounts.get(k[0], 0) + 1
            where[k] = _on(r, "ListenBrainz")
        for k, n in counts.items():
            put(tracks, k, min(0.8, 0.3 + 0.1 * n), "you play this on %s" % where[k])
        artist_strengths(acounts, "on ListenBrainz")
    if "youtube" in d["sources"] and allowed("youtube"):
        acounts = {}
        for r in _songs(uid, "youtube"):
            k = (norm_artist(r["artist"]), norm(r["title"]))
            n = int(r.get("count") or 1)
            put(tracks, k, min(0.8, 0.3 + 0.1 * n), "you watch this on YouTube")
            acounts[k[0]] = acounts.get(k[0], 0) + n
        artist_strengths(acounts, "on YouTube")
    if "spotify" in d["sources"] and allowed("spotify"):
        acounts = {}
        for r in _songs(uid, "spotify"):
            k = (norm_artist(r["artist"]), norm(r["title"]))
            n = int(r.get("count") or 1)
            put(tracks, k, min(0.8, 0.3 + 0.05 * n), "you play this on Spotify")
            acounts[k[0]] = acounts.get(k[0], 0) + n
        artist_strengths(acounts, "on Spotify")
    for src in ANIME:
        if src in d["sources"] and allowed(src):
            for r in _read(data_path(uid, src), {}).get("themes") or []:
                put(tracks, (norm_artist(r["artist"]), norm(r["title"])), _theme_strength(r), _theme_why(r, src))
    return tracks, artists


def signals(uid, songs, sonomill_plays=None):
    """{sid: (strength 0..1, reason)} for library songs. recommend.py turns it into a capped share of the score."""
    if not cap(uid):
        return {}
    tracks, artists = taste_counts(uid, songs, sonomill_plays)
    if not tracks and not artists:
        return {}
    out = {}
    for sid, s in songs.items():
        hits = [tracks[k] for k in song_keys(s) if k in tracks]
        if hits:
            out[sid] = max(hits, key=lambda h: h[0])
            continue
        for name in (s.get("artist"), (s.get("tag") or ("",))[0]):
            a = norm_artist(name)
            if a and a in artists:
                v, where = artists[a]
                out[sid] = (v, "you play %s %s" % (name, where))
                break
    return out


def boost(score, strength, share):
    """A song's score with the sources' part capped at `share` of the result: the bonus is share*strength of the final
    score, never more (score / (1 - share*strength)). Zero or negative scores are left alone."""
    part = max(0.0, min(1.0, strength)) * max(0.0, min(0.5, share))
    if score <= 0 or part <= 0:
        return score
    return score / (1.0 - part)


def discovery_picks(uid, known, limit):
    """Songs the listener plays elsewhere and doesn't have: [(artist, title, reason, source)], strongest first.
    `known(artist, title)` says whether a song is already in the library, on trial or cooling down."""
    if limit <= 0 or not cap(uid):
        return []
    d = load(uid)
    rows = []
    if "lastfm" in d["sources"] and allowed("lastfm"):
        data = _read(data_path(uid, "lastfm"), {})
        rows += [(r, 1.0, "loved on Last.fm", "lastfm") for r in data.get("loved") or []]
        top = data.get("top") or []
        rows += [(r, 0.9 - 0.5 * i / max(1, len(top)), "top song on Last.fm", "lastfm") for i, r in enumerate(top)]
    if "listenbrainz" in d["sources"] and allowed("listenbrainz"):
        data = _read(data_path(uid, "listenbrainz"), {})
        rows += [(r, 1.0, "loved on ListenBrainz", "listenbrainz") for r in data.get("loved") or []]
        rows += [(r, _lb_pick_strength(r) + 0.15, _lb_pick_why(r), "listenbrainz") for r in data.get("picks") or []]
        # three plays or more, as for Spotify's own file below
        rows += [(r, min(0.85, 0.4 + 0.05 * r["count"]), "played %d times on %s" % (r["count"], _on(r, "ListenBrainz")), "listenbrainz")
                 for r in _elsewhere().counts(uid, "listenbrainz", time.time() - SP_KEEP_DAYS * 86400) or [] if r["count"] >= 3]
    if "youtube" in d["sources"] and allowed("youtube"):
        # only songs watched at least twice: one view is often an autoplay or a link someone sent
        rows += [(r, min(0.85, 0.4 + 0.1 * int(r.get("count") or 1)), "watched %d times on YouTube" % int(r.get("count") or 1),
                  "youtube") for r in _songs(uid, "youtube") if int(r.get("count") or 1) >= 2]
    if "spotify" in d["sources"] and allowed("spotify"):
        # three plays or more: a year of history holds plenty of songs that played once on someone else's playlist
        rows += [(r, min(0.85, 0.4 + 0.05 * int(r.get("count") or 1)), "played %d times on Spotify" % int(r.get("count") or 1),
                  "spotify") for r in _songs(uid, "spotify") if int(r.get("count") or 1) >= 3]
    for src in ANIME:
        if src in d["sources"] and allowed(src):
            rows += [(r, _theme_strength(r) - 0.1, _theme_why(r, src), src)
                     for r in _read(data_path(uid, src), {}).get("themes") or []]
    rows.sort(key=lambda x: -x[1])
    out, seen = [], set()
    for r, _v, why, src in rows:
        k = (norm_artist(r["artist"]), norm(r["title"]))
        if k in seen or known(r["artist"], r["title"]):
            continue
        seen.add(k)
        out.append((r["artist"], r["title"], why, src))
        if len(out) >= limit:
            break
    return out


def heard_songs(uid, before=None):
    """[(artist, title)] this listener has played on the services they connected (24 Dec 2026, roadmap 79a), so Discovery
    doesn't call them new. Songs a service only suggests, and MyAnimeList's openings, aren't plays. before: only what was
    played earlier than this time, where the source says when."""
    d, out = load(uid), []

    def add(rows, when):
        for r in rows or []:
            at = r.get(when) if when else None
            if before is None or (at is not None and float(at) < before):
                out.append((r["artist"], r["title"]))
    for src in ("lastfm", "listenbrainz"):
        if src in d["sources"] and allowed(src):
            data = _read(data_path(uid, src), {})
            add(_recent(uid, src, data), "uts")
            add(data.get("loved"), None)
            add(data.get("top"), None)
    for src in ("youtube", "spotify"):
        if src in d["sources"] and allowed(src):
            add(_songs(uid, src), "last")
    return out


def discovery_limit(weekly_cap):
    return int(weekly_cap * DISCOVERY_SHARE)


# ------------------------------------------------------------------------------------------------ updates
def _due_at(entry, source="lastfm"):
    """When the next read of a source connected by name is due (epoch seconds; 0 = it has waited from the start)."""
    asked, tried = entry.get("wanted_at") or 0, entry.get("updated_at") or 0
    if not tried or asked > tried:
        return asked or entry.get("connected_at") or 0
    if entry.get("error"):
        return entry.get("retry_at") or tried + RETRY_S[0]
    if source == "listenbrainz":
        return tried + (LB_MORE_S if entry.get("more") else LB_EVERY_S)
    return tried + WEEK_S


def _failed(entry, now, msg, code=0):
    """A read that didn't work is not a read: the wait until the next try grows from 10 minutes to a day. What won't mend
    by itself (no such user, a private list, a missing or refused key) is tried once a day, a key without Pro once a week."""
    n = int(entry.get("fails") or 0)
    wait = WEEK_S if code == 402 else RETRY_S[-1] if code in (403, 404) else RETRY_S[min(n, len(RETRY_S) - 1)]
    entry.update(updated_at=now, error=msg, fails=n + 1, retry_at=now + wait)


def _why(name, e):
    """An unexpected error as a sentence."""
    if isinstance(e, urllib.error.HTTPError):
        return "%s answered with HTTP %s." % (name, e.code)
    if isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError):
        return "%s didn't answer in time." % name
    if isinstance(e, OSError):
        return "%s couldn't be reached from this server." % name
    return "%s's answer couldn't be read (%s)." % (name, type(e).__name__)


def due(entry, now, source="lastfm"):
    if not entry or KIND.get(source) != "name":        # an uploaded file is only replaced by a new upload
        return False
    return not entry.get("updated_at") or now >= _due_at(entry, source)


def _read_at(uid, source, entry):
    """When this source was last read with success, or None. Entries written before 22 Dec 2026 have no read_at: a try
    without an error was a read, and after an error the kept data says when it was fetched."""
    if entry.get("read_at"):
        return entry["read_at"]
    if entry.get("updated_at") and not entry.get("error"):
        return entry["updated_at"]
    return (_read(data_path(uid, source), {}).get("fetched_at") or None) if entry.get("updated_at") else None


def waiting(uid, now=None, cfg=None):
    """{source: due since} for the sources whose read is more than an hour overdue: the job that reads them isn't
    running. On one server that lasted a week, while the page said "in the next few minutes" (22 Dec 2026)."""
    now = now or time.time()
    out = {}
    for source, s in load(uid)["sources"].items():
        if KIND[source] == "name" and allowed(source, cfg) and now - _due_at(s, source) > LATE_S:
            out[source] = _due_at(s, source)
    return out


def _have(uid):
    """What is kept of ListenBrainz's listens, for the next read to go on from."""
    d = _elsewhere().read(uid, "listenbrainz")
    return {"newest": d["plays"][-1][0] if d["plays"] else None, "back": d.get("back")}


def update(uid, source, now=None, fetch=None, key=None):
    """Read one source now. Errors are kept on the entry for the listener page; the old data stays until a read works."""
    now = now or time.time()
    d = load(uid)
    s = d["sources"].get(source)
    if not s:
        return None
    if not allowed(source) or KIND.get(source) != "name":
        return s
    s["read_at"] = _read_at(uid, source, s)
    own_key = source == "lastfm" and key is None            # the server's key, not one a caller brought
    try:
        fetch = fetch or {"mal": fetch_mal, "anilist": fetch_anilist, "listenbrainz": lambda *a: fetch_listenbrainz(*a, have=_have(uid))}.get(source, fetch_lastfm)
        if key is None:
            key = {"mal": _mal_key, "anilist": lambda: "", "listenbrainz": lambda: ""}.get(source, _lfm_key)()
        data = fetch(s["user"], now, key)
        still = load(uid)["sources"].get(source) or {}      # a read takes a while: removed or renamed meanwhile, nothing of it is kept
        if still.get("user") != s["user"]:
            return None
        if "plays" in data:                             # dated plays have a file of their own, which only grows
            _elsewhere().add(uid, source, data.pop("plays"), now, data.get("back"))
            s["more"] = data.pop("back", None) is not None
            data.pop("recent", None)
        _write(data_path(uid, source), data)
        n = len(data.get("themes", [])) if source in ANIME else \
            len(data.get("top", [])) + len(data.get("loved", [])) + len(_recent(uid, source, data, now)) + len(data.get("picks", []))
        s.update(updated_at=now, read_at=now, error="", matched=n, fails=0, retry_at=None)
        if own_key:
            _note_key(True, "Last.fm answered when a listener's profile was read.")
    except TasteError as e:
        _failed(s, now, e.msg, 403 if not key and source in KEYED else e.code)
        if own_key and e.code == 402:
            _note_key(False, e.msg)
    except Exception as e:
        _failed(s, now, _why(NAMES[source], e))
    d = dict(load(uid))                                     # the listener may have changed something meanwhile
    if source in d["sources"] and d["sources"][source].get("user") == s["user"]:
        d["sources"][source].update({k: s.get(k) for k in ("updated_at", "read_at", "error", "matched", "fails", "retry_at", "more")})
        _save(uid, d)
    return s


def update_due(now=None, uids=None):
    now = now or time.time()
    done = 0
    for uid in uids if uids is not None else [u["uid"] for u in _users.all()]:
        for source, entry in load(uid)["sources"].items():
            if due(entry, now, source) and allowed(source):
                r = update(uid, source, now) or {"error": "removed while it was read"}
                done += 1
                print("%s %s: %s" % (uid, source, r.get("error") or "ok, %d rows" % r.get("matched", 0)))
    return done


def song_count(uid, source):
    """Different songs in what was read from a source: a song played 40 times is one, and one that is also a pick too."""
    data = _read(data_path(uid, source), {})
    rows = [r for part in ("top", "loved", "picks", "themes") for r in data.get(part) or []] + _recent(uid, source, data)
    return len({(norm_artist(r.get("artist")), norm(r.get("title"))) for r in rows})


def view(uid, cfg=None, now=None):
    """What the listener page shows. Never the data itself, only counts and times. late_since: when a read that hasn't
    happened was due, None while all is well. ready: False when this server can't read that source for anyone."""
    d = load(uid)
    late = waiting(uid, now, cfg)
    rows = []
    for source in SOURCES:
        s = d["sources"].get(source)
        rows.append({"id": source, "name": NAMES[source], "kind": KIND[source], "allowed": allowed(source, cfg), "connected": bool(s),
                     "ready": source != "lastfm" or lastfm_ready(),
                     "user": (s or {}).get("user", ""), "updated_at": (s or {}).get("updated_at"),
                     "read_at": _read_at(uid, source, s) if s else None, "late_since": late.get(source),
                     "next_at": _due_at(s, source) if s and KIND[source] == "name" else None,
                     "pending": bool(s and (s.get("wanted_at") or 0) > (s.get("updated_at") or 0)),
                     "matched": (song_count(uid, source) if KIND[source] == "name" else s.get("matched", 0)) if s else 0,
                     "error": (s or {}).get("error", ""), "plays": _elsewhere().about(uid, source, now) if s else None})
    from sonomill.core import sounddata        # 23 Dec 2026: without it only Discovery uses these sources (recommend.py needs it)
    return {"stats": d.get("stats", True), "level": d["level"], "levels": [{"id": k, "share": v} for k, v in LEVELS.items()], "sources": rows,
            "steers_mixes": sounddata.have()}


def _said(s):
    """One source for `status`: its error, or when it was last read, and since when a read is overdue."""
    day = lambda t: time.strftime("%Y-%m-%d %H:%M", time.localtime(t))
    text = "read %s" % day(s["read_at"]) if s["read_at"] else "not read yet"
    if s["error"]:
        text = "%s %s, next try %s" % (s["error"], text, day(s["next_at"]))
    return text + (", a read has been due since %s" % day(s["late_since"]) if s["late_since"] else "")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd")
    u = sub.add_parser("update")
    u.add_argument("--due", action="store_true")
    u.add_argument("--uid")
    st = sub.add_parser("status")
    st.add_argument("--uid")
    fg = sub.add_parser("forget", help="delete a listener's taste folder (after users-admin.py remove)")
    fg.add_argument("--uid", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "forget":
        forget_user(a.uid)
        print("%s: taste sources deleted" % a.uid)
        return 0
    if a.cmd == "update":
        if a.uid:
            for source in load(a.uid)["sources"]:
                update(a.uid, source)
            return 0
        n = update_due()
        if n:
            print("Taste sources read: %d" % n)
        return 0
    uids = [a.uid] if getattr(a, "uid", None) else [u["uid"] for u in _users.all()]
    for uid in uids:
        v = view(uid)
        on = [s for s in v["sources"] if s["connected"]]
        print("%s: level %s, %s" % (uid, v["level"], ", ".join("%s (%s)" % (s["name"], _said(s)) for s in on) or "nothing connected"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
