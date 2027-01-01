r"""Playlists from other music services (roadmap item 52, step 1, 18 Dec 2026). Design: docs/designs/playlist-sync-52.md.

A listener pastes a playlist link from another service. Sonomill reads only the playlist's track list (artist, title,
length) through that service's own public interface, finds each song on YouTube Music the same way the Find page does
(sonoweb/songsearch.search_ytm), and from then on the playlist behaves like a YouTube playlist in sources.py: the same
read guard, the same downloads, the same membership files.

Step 1 reads Deezer, whose public API needs no key and no sign-in. Spotify, Tidal and Apple Music links are recognised
(parse_link) so the page can say why they aren't read yet:
  * Spotify (since Feb 2026) answers only an app whose owner pays for Premium, for at most five other people. So a Spotify
    playlist comes in as a copy on YouTube Music that a transfer service keeps up to date, and Sonomill reads the copy like
    any YouTube playlist (step 2, 23 Dec 2026; the listener page's Spotify choice). Nothing here talks to Spotify.
  * Tidal and Apple Music need a developer key (Apple's comes with a paid developer account).

Matches are cached per service track id in one shared file, so a song found once is never searched again, and a read
searches at most NEW_LOOKUPS_PER_READ new songs (about a second each), so a large playlist fills in over a few reads
instead of hammering YouTube Music. A song with no good match is tried again after MISS_RETRY_DAYS.

    python -m sonomill.ops.playlist_sync read <link> [--lookups N]    read a playlist and show what each song matched
"""
import json, re, sys, time, unicodedata, urllib.parse, urllib.request
from pathlib import Path

DAY = 86400
NEW_LOOKUPS_PER_READ = 60
MISS_RETRY_DAYS = 7
MAX_TRACKS = 5000
CACHE_KEEP = 20000
UA = "Sonomill playlist sync (https://github.com/1maginated/sonomill)"

LINKS = (
    ("deezer", re.compile(r"^https://(?:www\.)?deezer\.com/(?:[a-z]{2}(?:-[a-z]{2})?/)?playlist/(\d{1,15})/?(?:[?#].*)?$", re.I)),
    ("spotify", re.compile(r"^https://open\.spotify\.com/(?:intl-[a-z]{2}/)?playlist/([A-Za-z0-9]{22})/?(?:[?#].*)?$")),
    ("tidal", re.compile(r"^https://(?:listen\.|www\.)?tidal\.com/(?:browse/)?playlist/([0-9a-f-]{36})/?(?:[?#].*)?$", re.I)),
    ("apple", re.compile(r"^https://music\.apple\.com/[a-z]{2}/playlist/(?:[^/?#]+/)?(pl\.[A-Za-z0-9.-]{8,80})/?(?:[?#].*)?$")),
)
NAMES = {"deezer": "Deezer", "spotify": "Spotify", "tidal": "Tidal", "apple": "Apple Music", "file": "File"}
NOT_YET = {
    "spotify": "Sonomill can't read a Spotify link itself. Copy the playlist to YouTube Music for free, then add the copy's link.",
    "tidal": "Tidal playlists need a Tidal developer key, and that isn't set up yet.",
    "apple": "Apple Music playlists need an Apple developer key, and that isn't set up yet.",
}


def parse_link(url):
    """(service, playlist id) for a playlist link from Deezer, Spotify, Tidal or Apple Music, else (None, None)."""
    url = str(url or "").strip()
    for service, rx in LINKS:
        m = rx.match(url)
        if m:
            return service, m.group(1)
    return None, None


# ------------------------------------------------------------------------------------------------------ reading
def _http_json(url):                                  # replaced in tests
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


_SAME_SONG = re.compile(r"\b(remaster(ed)?|mono|stereo|single version|radio edit|radio mix|original mix|album version)\b", re.I)


def kept_version(t):
    """1 Jan 2027: " (Live)" when Deezer keeps that the track is another recording in title_version, apart from its name, else "".
    Left out, a live or remixed track brought in the studio song."""
    v, name = str(t.get("title_version") or "").strip(), set(words(t.get("title_short") or t.get("title")))
    if not t.get("title_short") or not v or _SAME_SONG.search(v) or _FEAT.match(v):
        return ""
    return " " + v if any(w in VERSION_WORDS and w not in name for w in words(v)) else ""


def read_deezer(pid, get=None, sleep=time.sleep):
    """[{id, artist, title, album, duration}] of a public Deezer playlist, in its order. ValueError with a plain reason
    when the playlist is missing or private, or Deezer answers with an error."""
    get = get or _http_json
    url = "https://api.deezer.com/playlist/%s/tracks?%s" % (urllib.parse.quote(str(pid)), urllib.parse.urlencode({"limit": 100, "index": 0}))
    out = []
    while url and len(out) < MAX_TRACKS:
        if not url.startswith("https://api.deezer.com/"):          # follow Deezer's own paging links only
            break
        d = get(url)
        err = d.get("error") if isinstance(d, dict) else None
        if err:
            code = (err or {}).get("code")
            if code == 800:
                raise ValueError("Deezer can't find that playlist. Check that it's public.")
            raise ValueError("Deezer answered: %s" % ((err or {}).get("message") or "an error"))
        for t in (d.get("data") or []):
            if not isinstance(t, dict) or t.get("type", "track") != "track" or not t.get("title"):
                continue
            title, version = t.get("title_short") or t.get("title") or "", kept_version(t)
            out.append({"id": "deezer:%s%s" % (t.get("id"), ":v" if version else ""),          # :v, so a match made without it isn't used again
                        "artist": ((t.get("artist") or {}).get("name") or ""), "title": title + version,
                        "album": ((t.get("album") or {}).get("title") or ""), "duration": int(t.get("duration") or 0)})
        url = d.get("next")
        if url:
            sleep(0.2)                                   # Deezer allows 50 requests in 5 seconds
    return out[:MAX_TRACKS]


# ----------------------------------------------------------------------------------------------------- matching
VERSION_WORDS = ("live", "remix", "sped", "slowed", "nightcore", "cover", "karaoke", "acoustic", "instrumental", "8d",
                 "reverb", "edit", "mix", "demo", "hour", "loop", "lyrics")
_FEAT = re.compile(r"[\(\[]\s*(feat|ft|with)\.?\s[^\)\]]*[\)\]]", re.I)
_SUFFIX = re.compile(r"\s+-\s+(\d{4}\s+)?(remaster(ed)?|mono|stereo|single version|radio edit|album version)(\s+\d{4})?.*$", re.I)


def words(s):
    """Lower-case words with accents dropped; letters of any script are kept, so a Japanese title still matches."""
    s = unicodedata.normalize("NFKD", str(s or "").replace("&", " and "))
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    return [w for w in re.split(r"[\W_]+", s) if w]


def clean_title(title):
    """The song's own name: no "(feat. X)" and no " - Remastered 2011" style tail."""
    return _SUFFIX.sub("", _FEAT.sub("", str(title or ""))).strip()


def score(track, cand):
    """How well a search result fits a playlist track, 0 when it doesn't. Every word of the song's name must be in the
    result's title, one of the artist's words must be in the result's artist or title, the length must be within 10
    seconds (or 10% for long songs), and a live, remix, sped-up or other version only counts when the track asked for it."""
    tw = set(words(clean_title(track["title"])))
    if not tw:
        return 0
    ct = set(words(cand.get("title")))
    ca = set(words(cand.get("artist")))
    if not tw <= ct:
        return 0
    aw = set(words(track.get("artist"))) - {"the", "and"}
    if aw and not (aw & (ca | ct)):
        return 0
    asked = set(words(track["title"]))
    if any(v in ct and v not in asked for v in VERSION_WORDS):
        return 0
    d, cd = int(track.get("duration") or 0), int(cand.get("duration") or 0)
    s = 10 - len(ct - tw - aw)                    # fewer extra words is a closer title
    if d and cd:
        if abs(d - cd) > max(10, d * 0.1):
            return 0
        s += 5 - min(5, abs(d - cd) // 2)
    if aw and aw <= ca:
        s += 3
    return max(1, s)


def best_match(track, search):
    """The YouTube video id that fits the track best, or None. search(q, n) -> songsearch.search_ytm rows."""
    q = ("%s %s" % (track.get("artist") or "", clean_title(track["title"]))).strip()
    best, top = None, 0
    for cand in search(q, 8) or []:
        vid = cand.get("ext_id")
        if not vid or not re.match(r"^[A-Za-z0-9_-]{11}$", str(vid)):
            continue
        s = score(track, cand)
        if s > top:
            best, top = vid, s
    return best


def _ytm_search(q, n):
    from sonoweb import songsearch
    return songsearch.search_ytm(q, n)


def load_cache(path):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _at(entry):
    return float((entry or {}).get("at") or 0)


def save_cache(path, cache):
    from sonomill.core import durable
    now = load_cache(path)                        # 1 Jan 2027: what another run found since this one read the file stays
    cache = dict(now, **{k: v for k, v in cache.items() if _at(v) >= _at(now.get(k))})
    if len(cache) > CACHE_KEEP:                   # keep the newest entries
        keep = sorted(cache.items(), key=lambda kv: -_at(kv[1]))[:CACHE_KEEP]
        cache = dict(keep)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    durable.atomic_write_json(str(path), cache)


def match_all(tracks, cache, search=None, now=None, lookups=NEW_LOOKUPS_PER_READ):
    """-> (video ids in playlist order, counts {matched, missed, waiting, searched}). Uses and updates cache in place.
    A track whose song was already found reuses it; at most `lookups` tracks are searched this time; the rest wait."""
    search = search or _ytm_search
    now = now or time.time()
    ids, seen = [], set()
    n = {"matched": 0, "missed": 0, "waiting": 0, "searched": 0}
    for t in tracks:
        c = cache.get(t["id"])
        fresh = c and (c.get("v") or now - float(c.get("at") or 0) < MISS_RETRY_DAYS * DAY)
        if not fresh:
            if n["searched"] >= lookups:
                n["waiting"] += 1
                continue
            n["searched"] += 1
            try:
                vid = best_match(t, search)
            except Exception:
                n["waiting"] += 1                     # a failed search is tried again next read, not a miss
                continue
            c = cache[t["id"]] = {"v": vid or "", "at": now, "q": "%s - %s" % (t.get("artist"), t.get("title"))}
        if c.get("v"):
            n["matched"] += 1
            if c["v"] not in seen:
                seen.add(c["v"])
                ids.append(c["v"])
        else:
            n["missed"] += 1
    return ids, n


def note(service, total, n):
    parts = ["%s playlist, %d songs" % (NAMES.get(service, service), total), "%d found on YouTube Music" % n["matched"]]
    if n["waiting"]:
        parts.append("%d still to look up" % n["waiting"])
    if n["missed"]:
        parts.append("%d not found" % n["missed"])
    if total >= MAX_TRACKS:
        parts.append("only the first %s songs are read" % format(MAX_TRACKS, ","))
    return ", ".join(parts)


def read_playlist(url, cache_path, get=None, search=None, now=None, lookups=NEW_LOOKUPS_PER_READ):
    """-> (video ids in order, note). ([], reason) when the link can't be read."""
    service, pid = parse_link(url)
    if service is None:
        return [], "not a playlist link this server can read"
    if service in NOT_YET:
        return [], NOT_YET[service]
    try:
        tracks = read_deezer(pid, get=get)
    except ValueError as e:
        return [], str(e)
    except Exception as e:
        return [], "read failed: %s" % type(e).__name__
    cache = load_cache(cache_path)
    ids, n = match_all(tracks, cache, search=search, now=now, lookups=lookups)
    if n["searched"]:
        try:
            save_cache(cache_path, cache)
        except OSError:
            pass
    return ids, note(service, len(tracks), n)


# ------------------------------------------------------------------------------------ a playlist from a file (23 Dec 2026)
# The listener picks Spotify's own data download, or a CSV from any playlist exporter; the page reads it in the browser and
# sends the song names (sonoweb/playlistfile.py keeps them). It is matched here like a Deezer playlist. One process searches
# at most NEW_LOOKUPS_PER_READ songs over all of a listener's files, so six new playlists don't use up a sync run's time.
FILE_WINDOW_S = 600
_file_budget = {"t": 0.0, "n": 0}


def file_track_id(artist, title):
    import hashlib
    key = " ".join(words(artist)) + "|" + " ".join(words(clean_title(title)) or [str(title).strip().lower()])
    return "file:" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


def load_file_list(path):
    """The kept playlist {"name", "from", "added", "tracks": [[artist, title, album, seconds], ...]}, or {}."""
    d = load_cache(path)
    return d if isinstance(d.get("tracks"), list) else {}


def found_path(tracks_path):
    p = Path(tracks_path)
    return p.with_name(p.name.replace(".tracks.json", ".found.json"))


def read_file_list(path, cache_path, search=None, now=None):
    """-> (video ids in order, note) for a playlist kept from a file. The counts go to <id>.found.json for its card."""
    from sonomill.core import durable
    now = now or time.time()
    rows = load_file_list(path).get("tracks") or []
    if not rows:
        return [], "the playlist's file is gone; add it again"
    tracks = [{"id": file_track_id(r[0], r[1]), "artist": r[0], "title": r[1], "album": r[2], "duration": r[3]} for r in rows]
    if now - _file_budget["t"] > FILE_WINDOW_S:
        _file_budget.update(t=now, n=0)
    cache = load_cache(cache_path)
    ids, n = match_all(tracks, cache, search=search, now=now, lookups=max(0, NEW_LOOKUPS_PER_READ - _file_budget["n"]))
    _file_budget["n"] += n["searched"]
    try:
        if n["searched"]:
            save_cache(cache_path, cache)
        durable.atomic_write_json(str(found_path(path)), {k: n[k] for k in ("matched", "missed", "waiting")})
    except OSError:
        pass
    return ids, note("file", len(tracks), n)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("read")
    r.add_argument("link")
    r.add_argument("--lookups", type=int, default=20)
    a = ap.parse_args(argv)
    service, pid = parse_link(a.link)
    if service != "deezer":
        print(NOT_YET.get(service, "Not a Deezer, Spotify, Tidal or Apple Music playlist link."))
        return 1
    tracks = read_deezer(pid)
    cache = {}
    ids, n = match_all(tracks, cache, lookups=a.lookups)
    for t in tracks:
        c = cache.get(t["id"])
        if c:
            print("%-11s  %s - %s" % (c.get("v") or "(none)", t["artist"], t["title"]))
    print(note(service, len(tracks), n))
    return 0


if __name__ == "__main__":
    sys.exit(main())
