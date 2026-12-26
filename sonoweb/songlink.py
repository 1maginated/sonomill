r"""Paste a song's link in Find (roadmap 84b, 24 Dec 2026). Design: docs/designs/easy-links-84.md.

A listener pastes what another app shared (a link, or the words and link a Share button gives) and gets that song, ready to
request. The pasted address itself is never opened: only the song's id is taken out of it, and the id is looked up where that
is allowed:

  * YouTube, YouTube Music: the link is the song. Its name and length come from YouTube Music (ytmusicapi), else yt-dlp.
  * Apple Music, and Shazam's /song/ links: Apple's public lookup (iTunes Search API), no key. Only the names and the length
    are used: no cover, no preview clip.
  * Spotify: MusicBrainz, whose open data lists Spotify links for many songs, then Wikidata, which is free for any use (CC0)
    and lists others. Spotify itself is never contacted: its terms (IV.2.5, policy III.5 and III.9) don't let its answers be
    used to find the song somewhere else.
  * Shazam's other links: the words Shazam shares ("... discover X by Y"), else the song's name in the link.
  * TikTok: a link doesn't say which song it is, so the answer says how to save it instead.

A song known by name is then searched on YouTube Music (or SoundCloud when YouTube is off), closest match first, and the
listener presses Request. Nothing is requested by pasting.

    parse(text)            -> {"service", "kind", "id", "country", "slug", "words"} or None when there is no link in it
    find(text, cfg)        -> {"song": {...}, "results": [...]}; Ask when the listener has to do something else
"""
import json, re, urllib.parse, urllib.request

from . import settings as S, songsearch

MAX_TEXT = 1000
SHOW = 6
UA = "Sonomill (https://github.com/1maginated/sonomill)"

_HOSTS = r"(?:youtube\.com|youtu\.be|spotify\.com|spotify\.link|apple\.com|shazam\.com|shz\.am|tiktok\.com)"
# A link, with or without https://. The text box drops line breaks, so a link may follow the words without a space.
_URL = re.compile(r"https?://(?P<a>[^\s<>\"]+)|(?<![\w./@-])(?P<b>(?:[a-z0-9-]+\.)*%s/[^\s<>\"]+)" % _HOSTS, re.I)
_SPOTIFY_URI = re.compile(r"\bspotify:(track|album|playlist|artist|episode|show):([A-Za-z0-9]{22})\b")
_YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


class Ask(Exception):
    """The link can't give the song. str() is a sentence for the listener that says what to do instead."""


def _site(host):
    """Which service a host belongs to: the service's own domain or a name under it, never one that only contains it."""
    host = host.lower().rsplit("@", 1)[-1].split(":")[0].rstrip(".")
    for site, names in (("youtube", ("youtube.com", "youtu.be")), ("spotify", ("spotify.com", "spotify.link")),
                        ("apple", ("music.apple.com", "itunes.apple.com")), ("shazam", ("shazam.com", "shz.am")),
                        ("tiktok", ("tiktok.com",))):
        if any(host == n or host.endswith("." + n) for n in names):
            return site, host
    return "other", host


def parse(text):
    text = str(text or "")[:MAX_TEXT].strip()
    out = {"service": "other", "kind": "other", "id": "", "country": "", "slug": "", "words": ""}
    m = _SPOTIFY_URI.search(text)
    if m:
        return dict(out, service="spotify", kind=m.group(1), id=m.group(2), words=(text[:m.start()] + " " + text[m.end():]).strip())
    m = _URL.search(text)
    if not m:
        return None
    out["words"] = " ".join((text[:m.start()] + " " + text[m.end():]).split())
    raw = (m.group("a") or m.group("b")).rstrip(".,;:!?)]}'\u201d\u2019")
    try:
        u = urllib.parse.urlsplit("https://" + raw)
    except ValueError:
        return out
    service, host = _site(u.netloc)
    parts = [urllib.parse.unquote(p) for p in u.path.split("/") if p]
    q = urllib.parse.parse_qs(u.query)
    out["service"] = service
    reader = {"youtube": _youtube, "spotify": _spotify, "apple": _apple, "shazam": _shazam}.get(service)
    if reader:
        out.update(reader(host, parts, lambda k: (q.get(k) or [""])[0]))
    return out


def _youtube(host, parts, q):
    music = host == "music.youtube.com"
    first = parts[0].lower() if parts else ""
    vid = ""
    if host.endswith("youtu.be"):
        vid = parts[0] if parts else ""
    elif first == "watch":
        vid = q("v")
    elif first in ("embed", "v", "live") and len(parts) > 1:
        vid = parts[1]
    elif first == "shorts":
        return {"kind": "short"}
    elif first == "playlist":
        return {"kind": "playlist"}
    elif first == "browse":
        return {"kind": "album"}
    return {"kind": "track", "id": vid, "music": music} if _YT_ID.match(vid) else {"kind": "other"}


def _spotify(host, parts, q):
    if host.endswith("spotify.link"):
        return {"kind": "shortlink"}
    parts = [p for p in parts if not re.match(r"^(intl-[a-z-]{2,8}|embed)$", p)]
    if len(parts) > 1 and parts[0] in ("track", "album", "playlist", "artist", "episode", "show") \
            and re.match(r"^[A-Za-z0-9]{22}$", parts[1]):
        return {"kind": parts[0], "id": parts[1]}
    return {"kind": "other"}


def _apple(host, parts, q):
    out = {"country": parts.pop(0).lower() if parts and re.match(r"^[A-Za-z]{2}$", parts[0]) else ""}
    kind, last = (parts[0] if parts else ""), re.sub(r"^id", "", parts[-1] if parts else "")
    if kind == "album" and re.match(r"^\d{1,20}$", q("i")):
        return dict(out, kind="track", id=q("i"))                       # the name in this link is the album's
    if kind in ("song", "music-video") and re.match(r"^\d{1,20}$", last):
        return dict(out, kind="track", id=last, slug=_slug(parts[1]) if len(parts) > 2 else "")
    return dict(out, kind=kind if kind in ("album", "playlist", "artist") else "other")


def _shazam(host, parts, q):
    if host.endswith("shz.am"):
        return {"kind": "shortlink"}
    out = {"country": ""}
    m = re.match(r"^[a-z]{2}(?:-([a-z]{2}))?$", parts[0], re.I) if parts else None
    if m:
        out["country"] = (m.group(1) or "").lower()
        parts = parts[1:]
    if len(parts) > 1 and parts[0] in ("track", "song") and re.match(r"^\d{1,20}$", parts[1]):
        # /song/ links carry Apple's number for the song, /track/ links Shazam's own, which nothing public reads.
        return dict(out, kind="track", id=parts[1] if parts[0] == "song" else "", slug=_slug(parts[2]) if len(parts) > 2 else "")
    return dict(out, kind="other")


def _slug(s):
    return " ".join(re.sub(r"[-_+]+", " ", s or "").split())[:120]


_BY = re.compile(r"^(?P<title>.+)\s+by\s+(?P<artist>.+?)[\s.!,]*$", re.I | re.S)


def named_in(words):
    """{"artist", "title"} from shared words such as "I used Shazam to discover X by Y." or "X by Y", else None."""
    w = re.sub(r"^.*\bdiscover(?:ed)?\s+", "", str(words or ""), flags=re.I | re.S)
    w = re.split(r"\u2026|\.\.\.|:\s", w)[-1].strip().strip("\"'\u201c\u201d")
    m = _BY.match(w)
    if not m:
        return None
    t, a = m.group("title").strip(" \"'\u201c\u201d"), m.group("artist").strip(" \"'\u201c\u201d")
    return {"title": t[:200], "artist": a[:200]} if t and a else None


# ------------------------------------------------------------------------------------------------- looking a song up
def youtube_info(vid):
    """{"artist", "title", "duration", "live"} of a video, or None when YouTube doesn't say (private, removed, no answer)."""
    try:
        d = (songsearch._ytmusic().get_song(vid) or {}).get("videoDetails") or {}
        if d.get("title") and d.get("videoId", vid) == vid:
            secs = int(d.get("lengthSeconds") or 0)
            artist, title = ((d.get("author") or "", d["title"]) if d.get("musicVideoType") == "MUSIC_VIDEO_TYPE_ATV"
                             else songsearch.split_title(d["title"], d.get("author") or ""))
            return {"artist": artist, "title": title or d["title"], "duration": secs, "live": bool(d.get("isLive")) or not secs}
    except Exception:
        pass
    try:
        d = songsearch._ytdlp_json(["--no-playlist", "https://www.youtube.com/watch?v=" + vid])
    except Exception:
        return None
    if not d.get("title"):
        return None
    artist, title = songsearch.split_title(d["title"], d.get("channel") or d.get("uploader") or "")
    return {"artist": d.get("artist") or artist, "title": d.get("track") or title or d["title"],
            "duration": int(d.get("duration") or 0), "live": d.get("live_status") in ("is_live", "is_upcoming")}


def _http_json(url):                                # replaced in tests
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read(500_000).decode("utf-8"))


def apple_info(aid, country=""):
    """{"artist", "title", "duration", "album"} from Apple's public lookup, or None. A song is only in the stores of the
    countries that sell it, so the link's own country is asked first."""
    for cc in dict.fromkeys([country or "us", "us"]):
        try:
            d = _http_json("https://itunes.apple.com/lookup?" + urllib.parse.urlencode({"id": aid, "country": cc}))
        except Exception:
            continue
        for r in (d.get("results") or []) if isinstance(d, dict) else []:
            if isinstance(r, dict) and r.get("wrapperType") == "track" and r.get("trackName") \
                    and r.get("kind") in ("song", "music-video"):
                return {"artist": str(r.get("artistName") or ""), "title": str(r["trackName"]),
                        "duration": int(r.get("trackTimeMillis") or 0) // 1000, "album": str(r.get("collectionName") or "")}
    return None


def _mb(path, params):                              # replaced in tests
    from sonomill.ops import follow
    return follow._mb_soon(path, params)


def spotify_info(sid):
    """{"artist", "title", "duration"} of the song MusicBrainz, else Wikidata, lists this Spotify link under, None when neither
    does. Ask when MusicBrainz didn't answer and Wikidata doesn't have it, which isn't the same."""
    try:
        song, busy = _spotify_mb(sid), None
    except Ask as e:
        song, busy = None, e
    song = song or wikidata_info(sid)
    if busy and not song:
        raise busy
    return song


def _spotify_mb(sid):
    from sonomill.ops import release_get
    busy = Ask("The song list we look Spotify links up in didn't answer. Try again in a minute, or type the song and artist.")
    d = _mb("url", {"resource": "https://open.spotify.com/track/" + sid, "inc": "recording-rels"})
    if not isinstance(d, dict) or (d.get("_error") and not d.get("_missing")):
        raise busy
    recs = [r.get("recording") or {} for r in d.get("relations") or [] if isinstance(r, dict) and not r.get("ended")]
    rec = next((r for r in recs if r.get("id")), None)
    if not rec:
        return None
    full = _mb("recording/" + str(rec["id"]), {"inc": "artist-credits"})
    if not isinstance(full, dict) or full.get("_error"):
        raise busy
    title = full.get("title") or rec.get("title") or ""
    return {"artist": release_get._credit(full.get("artist-credit")), "title": title,
            "duration": int(full.get("length") or rec.get("length") or 0) // 1000} if title else None


# ---- Wikidata (roadmap 84h, 25 Dec 2026). P2207 is a song's Spotify track ID; an item can hold several, one for each version.
_WD = "https://www.wikidata.org/w/api.php?"
_SECONDS = {"Q11574": 1, "Q7727": 60}                          # the units a length comes in: seconds or minutes


def _wd(**params):
    d = _http_json(_WD + urllib.parse.urlencode(dict(params, format="json", formatversion=2)))
    if not isinstance(d, dict) or d.get("error"):
        raise ValueError("Wikidata didn't answer")
    return d


def _wd_values(snaks):
    return [v for v in (((s.get("datavalue") or {}).get("value")) for s in snaks or []) if v is not None]


def _wd_claims(item, prop):
    """The statements of one kind that hold: the preferred ones where the item says so, never those marked wrong."""
    rows = [c for c in ((item.get("claims") or {}).get(prop) or []) if c.get("rank") != "deprecated"]
    return [c for c in rows if c.get("rank") == "preferred"] or rows


def _wd_name(item):
    labels = item.get("labels") or {}
    return str(next((labels[k]["value"] for k in ("en", "mul") if (labels.get(k) or {}).get("value")), ""))


def _wd_seconds(v):
    unit = str(v.get("unit") or "").rsplit("/", 1)[-1]
    return int(float(v.get("amount") or 0) * _SECONDS.get(unit, 0))


def wikidata_info(sid):
    """{"artist", "title", "duration"} of the song Wikidata lists this Spotify track under, None when it lists none or doesn't
    answer. The artist is "" when the item covers several versions and doesn't say whose this one is."""
    try:
        hits = _wd(action="query", list="search", srsearch="haswbstatement:P2207=" + sid, srnamespace=0, srlimit=3)
        ids = [h["title"] for h in (hits.get("query") or {}).get("search") or [] if re.match(r"^Q\d+$", str(h.get("title")))]
        if not ids:
            return None
        items = _wd(action="wbgetentities", ids="|".join(ids), props="claims|labels", languages="en|mul").get("entities") or {}
        for q in ids:
            item = items.get(q) or {}
            links = [c for c in (item.get("claims") or {}).get("P2207") or [] if c.get("rank") != "deprecated"]
            mine = next((c for c in links if sid in _wd_values([c.get("mainsnak") or {}])), None)           # the very same id
            titles = [v.get("text") for v in _wd_values([c.get("mainsnak") or {} for c in _wd_claims(item, "P1476")])]
            title = titles[0] if len(titles) == 1 and titles[0] else _wd_name(item)
            if not (mine and title):
                continue
            who = _wd_values((mine.get("qualifiers") or {}).get("P175"))                              # whose version this is
            if not who:
                who = _wd_values([c.get("mainsnak") or {} for c in _wd_claims(item, "P175")])
                if len(who) > 1 and (len(links) > 1 or len(who) > 3):
                    who = []                                                                         # covers, not a duet
            who = [w["id"] for w in who if re.match(r"^Q\d+$", str(w.get("id")))]
            names = {}
            if who:
                got = _wd(action="wbgetentities", ids="|".join(who[:5]), props="labels", languages="en|mul").get("entities") or {}
                names = {k: _wd_name(v) for k, v in got.items()}
            long = [_wd_seconds(v) for v in _wd_values([c.get("mainsnak") or {} for c in _wd_claims(item, "P2047")])]
            return {"artist": " & ".join(names[w] for w in who if names.get(w))[:200], "title": str(title)[:200],
                    "duration": long[0] if len(long) == 1 and len(links) == 1 else 0}
    except Exception:
        pass
    return None


NAMES = {"youtube": "YouTube", "spotify": "Spotify", "apple": "Apple Music", "shazam": "Shazam", "tiktok": "TikTok"}
TYPE_IT = "Type the song and artist here instead."


def _why_not(p):
    """The sentence for a link that isn't one song."""
    s, k = p["service"], p["kind"]
    if s == "tiktok":
        return ("A TikTok link doesn't say which song it is. Type the song's name here, or press Add Song under the video "
                "to save it to YouTube Music.")
    if s == "other":
        return "Links from YouTube, Spotify, Apple Music and Shazam work here. For this one, type the song and artist."
    if k == "playlist" and s in ("youtube", "spotify"):
        return "That's a whole playlist. Add it under You > Your source playlists. For one song, share the song itself."
    if k in ("album", "playlist", "artist"):
        return "That's %s, not one song. Share the song itself, or type its name here." % (
            {"album": "a whole album", "playlist": "a whole playlist", "artist": "an artist's page"}[k])
    if k == "short":
        return "That's a YouTube Short, so it's only a clip. Type the song's name here to get the full song."
    if k in ("episode", "show"):
        return "That's a podcast, not a song."
    if k == "shortlink":
        return "That short link doesn't say which song it is. %s" % TYPE_IT
    return "That %s link isn't a link to one song. Share the song itself, or type its name here." % NAMES[s]


def look_up(p, con=None, cfg=None):
    """The song a parsed link names: {"artist", "title", "duration", ...}; artist is "" when only the name is known. Ask when
    it can't be told. A found song is kept as long as a search is."""
    cfg = cfg or S.requests()
    text = named_in(p["words"])
    if p["kind"] != "track":
        if text and p["kind"] in ("shortlink", "other") and p["service"] in ("spotify", "shazam", "apple"):
            return dict(text, duration=0)
        raise Ask(_why_not(p))
    own = con is None
    con = con or songsearch._con()
    try:
        key = "link|%s|%s" % ("apple" if p["service"] == "shazam" else p["service"], p["id"])
        song = songsearch._cache_get(con, key, cfg["search_cache_hours"] * 3600) if p["id"] else None
        if song is None and p["id"]:
            try:
                song = {"youtube": lambda: youtube_info(p["id"]), "spotify": lambda: spotify_info(p["id"]),
                        "apple": lambda: apple_info(p["id"], p["country"]),
                        "shazam": lambda: apple_info(p["id"], p["country"])}[p["service"]]()
            except Ask:
                if not text:
                    raise
            if song and not song.get("live"):
                songsearch._cache_put(con, key, song)
    finally:
        if own:
            con.close()
    if song and p["service"] == "shazam" and p["slug"]:                 # Apple's song must be the one the link names
        from sonomill.ops import playlist_sync as ps
        if not set(ps.words(p["slug"])) & set(ps.words(song["title"])):
            song = None
    if song:
        return song
    if p["service"] == "youtube":
        raise Ask("YouTube doesn't say what that video is, so it may be private or removed. Check the link, or type the song's name here.")
    if text:
        return dict(text, duration=0)
    if p["slug"]:
        return {"artist": "", "title": p["slug"], "duration": 0}
    raise Ask("We couldn't tell which song that %s link is. %s" % (NAMES[p["service"]], TYPE_IT))


def ranked(song, rows):
    """Search results for a song known by name, the closest first; "best" marks the one that fits the name and the artist."""
    from sonomill.ops import playlist_sync as ps
    scored = sorted(((ps.score(song, r), -i, r) for i, r in enumerate(rows)), key=lambda x: (-x[0], -x[1]))
    return [dict(r, best=bool(i == 0 and s and song.get("artist"))) for i, (s, _n, r) in enumerate(scored[:SHOW])]


def find(text, cfg=None, con=None):
    """-> {"song": {"artist", "title", "duration"}, "results": [search rows, closest first]}. Ask when there is no song in it."""
    cfg = cfg or S.requests()
    p = parse(text)
    if not p:
        raise Ask("There's no link in that. %s" % TYPE_IT)
    if p["service"] == "youtube" and p["kind"] == "track" and not cfg["youtube_music"]:
        raise Ask("YouTube requests are switched off on this server. Type the song's name here to search for it.")
    song = look_up(p, con=con, cfg=cfg)
    said = {"artist": song.get("artist") or "", "title": song["title"], "duration": song.get("duration") or 0}
    if p["service"] == "youtube":
        if song.get("live"):
            raise Ask("That's a live stream, so it can't be requested. Type the song's name here.")
        site = "https://music.youtube.com" if p.get("music") else "https://www.youtube.com"
        return {"song": said, "results": [dict(said, source="ytm" if p.get("music") else "yt", ext_id=p["id"], album="", thumb="",
                                               url="%s/watch?v=%s" % (site, p["id"]), best=True)]}
    from sonomill.ops import playlist_sync as ps
    q = ("%s %s" % (said["artist"], ps.clean_title(said["title"]) or said["title"])).strip()[:200]
    for src in ("ytm", "sc"):
        rows = songsearch.online(q, src, cfg, con)
        if rows:
            return {"song": said, "results": ranked(said, rows)}
    return {"song": said, "results": []}


if __name__ == "__main__":                          # python -m sonoweb.songlink "<link>" ...: what each link gives, nothing requested
    import sys
    for arg in sys.argv[1:]:
        try:
            got = find(arg)
            print("%s\n  = %s - %s (%d s)" % (arg, got["song"]["artist"], got["song"]["title"], got["song"]["duration"]))
            for r in got["results"]:
                print("  %s %s - %s [%s:%s]" % ("*" if r.get("best") else " ", r["artist"], r["title"], r["source"], r["ext_id"]))
        except Ask as e:
            print("%s\n  ? %s" % (arg, e))
