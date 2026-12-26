"""Song search for the listener page (30 Nov 2026).

"On this server" comes from Navidrome's own search (Subsonic search3 as the signed-in listener, so it only ever shows their
own library). "Get it" comes from YouTube Music (ytmusicapi, MIT, unofficial; filter=songs so official audio comes first)
with a yt-dlp ytsearch fallback when ytmusicapi is missing or fails, and from SoundCloud (yt-dlp scsearch). Bandcamp has no
search, so it stays link-only. Online results that the listener already has are folded into "On this server" so nobody
requests a duplicate. Online searches are cached for 24 h (settings: search_cache_hours) and limited per user per minute.

Nothing about a search leaves the server except the query itself to YouTube Music / SoundCloud.
"""
import collections, hashlib, json, re, subprocess, threading, time

from . import settings as S

_RATE = collections.defaultdict(collections.deque)
_RLOCK = threading.Lock()


def allowed(user_id, now=None, per_min=None):
    """Per-user online search limiter (sliding minute). -> True when this search may run."""
    per_min = per_min or S.requests()["searches_per_min"]
    now = now or time.time()
    with _RLOCK:
        dq = _RATE[user_id]
        while dq and dq[0] < now - 60:
            dq.popleft()
        if len(dq) >= per_min:
            return False
        dq.append(now)
        return True


# ------------------------------------------------------------------------------------------------- server side
def _album(s):
    """The album, or "" for the name Navidrome gives a song without one (26 Dec 2026: Find showed "[Unknown Album]")."""
    a = s.get("album") or ""
    return "" if a == "[Unknown Album]" else a


def server_songs(sub, q, n=20):
    res = sub.search(q, songs=n, artists=0, albums=0)
    out = []
    for s in res.get("song") or []:
        out.append({"id": s.get("id"), "title": s.get("title") or "", "artist": s.get("artist") or "",
                    "album": _album(s), "duration": s.get("duration") or 0, "cover": s.get("coverArt") or "",
                    "starred": bool(s.get("starred"))})
    return out


def _song_row(s):
    return {"id": s.get("id"), "title": s.get("title") or "", "artist": s.get("artist") or "", "album": _album(s),
            "duration": s.get("duration") or 0, "cover": s.get("coverArt") or "", "starred": bool(s.get("starred")),
            "genre": s.get("genre") or ""}


def server_genres(sub, limit=80):
    """30 Nov 2026: the genres in the listener's own library (Subsonic getGenres as them), biggest first."""
    res = sub.call("getGenres.view")
    out = [{"genre": str(g.get("value") or ""), "songs": int(g.get("songCount") or 0)}
           for g in ((res.get("genres") or {}).get("genre") or []) if g.get("value") and int(g.get("songCount") or 0) > 0]
    out.sort(key=lambda g: (-g["songs"], g["genre"].lower()))
    return out[:limit]


def genre_songs(sub, genre, offset=0, n=50):
    """Songs of one genre in the listener's own library (getSongsByGenre as them), n at a time."""
    res = sub.call("getSongsByGenre.view", genre=genre, count=n, offset=max(0, int(offset)))
    return [_song_row(s) for s in ((res.get("songsByGenre") or {}).get("song") or [])]


# ------------------------------------------------------------------------------------------------- online
def _cache_get(con, key, max_age):
    row = con.execute("select t, data from search_cache where key = ?", (key,)).fetchone()
    if row and time.time() - row[0] < max_age:
        return json.loads(row[1])
    return None


def _cache_put(con, key, data):
    con.execute("insert or replace into search_cache values (?,?,?)", (key, time.time(), json.dumps(data)))
    con.commit()


def _con():
    from . import reqqueue
    con = reqqueue.connect()
    con.execute("create table if not exists search_cache (key text primary key, t real, data text)")
    return con


def _ytdlp_json(args, timeout=60):                  # replaced in tests
    from sonomill.fetch import sources
    r = subprocess.run(sources._cmd(["--encoding", "utf-8", "-J", "--flat-playlist", "--no-warnings"] + args),
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return json.loads(r.stdout) if r.stdout.strip().startswith("{") else {}


def _ytmusic():                                     # replaced in tests
    from ytmusicapi import YTMusic
    return YTMusic()


def _thumb(thumbs):
    thumbs = [t for t in (thumbs or []) if isinstance(t, dict) and t.get("url")]
    return thumbs[-1]["url"] if thumbs else ""


def search_ytm(q, n=10):
    """[{source, ext_id, url, artist, title, album, duration, thumb}] from YouTube Music; plain YouTube (yt-dlp) when
    ytmusicapi is missing, fails or comes back empty (seen 30 Nov 2026: its song search returned nothing from this server)."""
    try:
        res = _ytmusic().search(q, filter="songs", limit=n)
        out = []
        for r in res[:n]:
            vid = r.get("videoId")
            if not vid:
                continue
            out.append({"source": "ytm", "ext_id": vid, "url": "https://music.youtube.com/watch?v=" + vid,
                        "artist": ", ".join(a.get("name", "") for a in (r.get("artists") or []) if a.get("name")),
                        "title": r.get("title") or "", "album": ((r.get("album") or {}).get("name") or ""),
                        "duration": r.get("duration_seconds") or 0, "thumb": _thumb(r.get("thumbnails")),
                        "explicit": bool(r.get("isExplicit"))})
        if out:
            return out
    except Exception:
        pass
    return search_yt_fallback(q, n)


_NOISE = re.compile(r"\s*[\(\[](official\s+(music\s+)?(video|audio|visualizer|lyric video)|lyrics?|audio|visualizer|hd|hq|4k)[\)\]]",
                    re.I)


def split_title(title, channel=""):
    """("Artist", "Title") from a YouTube title like "Artist - Title (Official Audio)"; the channel (minus " - Topic") when
    the title has no dash."""
    t = _NOISE.sub("", title or "").strip()
    ch = re.sub(r"\s*-\s*Topic$", "", channel or "").strip()
    m = re.match(r"^(.+?)\s+[-\u2013\u2014]\s+(.+)$", t)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return ch, t


def _rank(e, q):
    """Higher = more likely the plain studio song: official audio and Topic channels first; videos, lyric uploads, live
    cuts and edits the query did not ask for last."""
    t, ql = (e.get("title") or "").lower(), q.lower()
    ch = (e.get("channel") or e.get("uploader") or "").lower()
    score = 0
    if ch.endswith("- topic") or "official audio" in t:
        score += 3
    if "official video" in t or "music video" in t:
        score += 1
    for w in ("live", "remix", "sped up", "slowed", "nightcore", "cover", "karaoke", "8d", "reverb", "1 hour", "extended"):
        if w in t and w not in ql:
            score -= 2
    if "lyric" in t:
        score -= 0.5
    return score


def search_yt_fallback(q, n=10):
    info = _ytdlp_json(["ytsearch%d:%s" % (n * 2, q)])
    ents = [e for e in (info.get("entries") or []) if e and e.get("id") and e.get("live_status") not in ("is_live", "is_upcoming")]
    ents.sort(key=lambda e: -_rank(e, q))                  # stable: YouTube's own order breaks ties
    out = []
    for e in ents[:n]:
        artist, title = split_title(e.get("title"), e.get("channel") or e.get("uploader") or "")
        out.append({"source": "yt", "ext_id": e["id"], "url": "https://www.youtube.com/watch?v=" + e["id"],
                    "artist": artist, "title": title or e.get("title") or "", "album": "",
                    "duration": e.get("duration") or 0, "thumb": ""})
    return out


def search_sc(q, n=10):
    info = _ytdlp_json(["scsearch%d:%s" % (n + 5, q)])
    out = []
    for e in info.get("entries") or []:
        url = (e or {}).get("url") or (e or {}).get("webpage_url")
        if not url:
            continue
        dur = e.get("duration") or 0
        if dur and dur <= 31:                              # a Go+ 30-second preview, not the song
            continue
        ident = str(e.get("id") or hashlib.sha1(url.encode()).hexdigest()[:16])
        out.append({"source": "sc", "ext_id": ident, "url": url, "artist": e.get("uploader") or "",
                    "title": e.get("title") or "", "album": "", "duration": dur, "thumb": ""})
    return out[:n]


def artist_top(q, n=10):
    """An artist's top songs (for "Request top 10" and the nightly growth step). -> (artist name, [result]) or ("", []).
    YouTube Music's artist page first; when that fails (ytmusicapi broke on artist pages on 30 Nov 2026), a YouTube search
    for the artist's official audio, keeping only uploads that name the artist, one per title."""
    try:
        yt = _ytmusic()
        hits = yt.search(q, filter="artists", limit=1)
        if hits:
            a = yt.get_artist(hits[0]["browseId"])
            name = a.get("name") or hits[0].get("artist") or q
            songs = ((a.get("songs") or {}).get("results") or [])[:n]
            out = [{"source": "ytm", "ext_id": s["videoId"], "url": "https://music.youtube.com/watch?v=" + s["videoId"],
                    "artist": ", ".join(x.get("name", "") for x in (s.get("artists") or [])) or name,
                    "title": s.get("title") or "", "album": ((s.get("album") or {}).get("name") or ""),
                    "duration": s.get("duration_seconds") or 0, "thumb": ""}
                   for s in songs if s.get("videoId")]
            if out:
                return name, out
    except Exception:
        pass
    want = _fold(q)
    seen, out = set(), []
    for r in search_yt_fallback("%s official audio" % q, n * 2):
        if want not in _fold(r["artist"] + " " + r["title"]):
            continue
        k = _fold(r["title"])
        if k in seen or (r["duration"] and r["duration"] > 15 * 60):
            continue
        seen.add(k)
        out.append(r)
    return (q if out else ""), out[:n]


def _fold(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


ENGINES = {"ytm": search_ytm, "sc": search_sc}


def online(q, src, cfg=None, con=None):
    """Cached online search. -> [result]; [] when the source is off or fails."""
    cfg = cfg or S.requests()
    if (src == "ytm" and not cfg["youtube_music"]) or (src == "sc" and not cfg["soundcloud"]) or src not in ENGINES:
        return []
    key = "%s|%s" % (src, " ".join(q.lower().split()))
    own = con is None
    con = con or _con()
    try:
        hit = _cache_get(con, key, cfg["search_cache_hours"] * 3600)
        if hit is not None:
            return hit
        try:
            res = ENGINES[src](q, cfg["online_results"])
        except Exception:
            return []
        _cache_put(con, key, res)
        return res
    finally:
        if own:
            con.close()


def fold(results, local_songs):
    """Split online results: (still to get, already here). A result is "here" when the listener's library has the same
    song (artist + title, length within 3 s) or a file named after the same YouTube id."""
    from . import catalog
    by_sid = {s["sid"]: s for s in local_songs}
    get, here = [], []
    for r in results:
        hit = by_sid.get(r["ext_id"]) if r["source"] in ("ytm", "yt") else None
        hit = hit or catalog.find_local(local_songs, r.get("artist"), r.get("title"), r.get("duration"))
        (here if hit else get).append(dict(r, nd_id=hit["nd_id"]) if hit else r)
    return get, here
