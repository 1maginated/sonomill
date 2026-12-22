r"""Artists like the ones a listener has, and those artists' best known songs (22 Dec 2026).

Discovery fills a week that is still short with songs by similar artists. That used to need a Last.fm key; since
1 December 2026 Last.fm answers such reads only when the key's owner pays for Last.fm Pro (error 33). Deezer's public
catalogue gives the same two lists with no key and no account, so it comes first for everyone. Last.fm stays as an extra
for a server whose key does have Pro: it is asked only about an artist Deezer doesn't know.

  Neighbours(cache).around(artist)  -> yields (similar artist, [song titles]), closest first
  LastFm(key, cache)                -> the same two questions for Last.fm; after a refused key it asks nothing more

What Deezer sees: the names of up to ten artists the listener has most songs of, and only in a week the YouTube Mixes
left short. Names and titles are kept a week in digest\discovery\similar-artists.json; no picture and no sound is
fetched. Deezer allows 50 requests in 5 seconds; this asks at most 5 a second. Switch: config.json "discovery"
"similar_artists" (or SONO_DISCOVERY_SIMILAR_ARTISTS), on by default.
"""
import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

import sonomill.discovery  # noqa: F401  (puts the app folder on the import path)
import sonopaths
from sonomill.core.durable import replace_retry

DEEZER = "https://api.deezer.com/"
LASTFM = "https://ws.audioscrobbler.com/2.0/"
KEEP_S = 7 * 86400
ARTISTS, SONGS = 10, 5
REFUSED = {33: "Last.fm needs a Pro subscription on the key's owner for this since 1 December 2026",
           10: "Last.fm doesn't accept the key", 26: "Last.fm has suspended the key"}
BUSY = (8, 11, 16, 29)


def wanted():
    v = os.environ.get("SONO_DISCOVERY_SIMILAR_ARTISTS")
    if v is None or not v.strip():
        v = (sonopaths.CFG.get("discovery") or {}).get("similar_artists", True)
    return sonopaths._as_bool(v, True)


def _norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).casefold()
    return re.sub(r"[\W_]+", "", "".join(c for c in s if not unicodedata.combining(c)))


def _agent():
    from sonomill.core import sonokeys
    return sonokeys.user_agent("discovery")


def _get(url):                                            # replaced in tests
    """The parsed answer, also when it comes with an HTTP error (Last.fm explains itself there); None when it isn't JSON."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": _agent()}), timeout=10) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        body = e.read()
    try:
        return json.loads(body)
    except ValueError:
        return None


class _Cached:
    """One question, one answer, kept a week. Errors are never kept."""
    gap, name = 0.2, ""

    def __init__(self, cache_path, get=None, sleep=time.sleep, clock=time.time):
        self.path, self.get, self.sleep, self.clock, self.last = cache_path, get or _get, sleep, clock, 0
        self.refused = ""
        try:
            d = json.loads(cache_path.read_text(encoding="utf-8"))
            self.cache = {k: v for k, v in d.items() if isinstance(v, dict) and clock() - v.get("t", 0) < KEEP_S}
        except (OSError, ValueError, AttributeError):
            self.cache = {}

    def ask(self, key, url, pick):
        """pick(answer) for url, or None when the service didn't answer. key: what the cache calls it (never holds an API key)."""
        if key in self.cache:
            return self.cache[key]["v"]
        for i in range(3):
            if self.refused:
                return None
            self.sleep(max(0, self.last + self.gap - self.clock()))
            self.last = self.clock()
            try:
                d = self.get(url)
            except Exception as e:
                print("%s didn't answer (%s)" % (self.name, type(e).__name__))
                d = None
            if isinstance(d, dict) and not d.get("error"):
                v = pick(d)
                self.cache[key] = {"t": int(self.clock()), "v": v}
                self._save()
                return v
            if isinstance(d, dict) and not self._again(d["error"]):
                return None
            self.sleep(2 ** i)
        self.refused = "%s didn't answer" % self.name       # down or busy: the rest of this run does without it
        return None

    def _again(self, error):
        return True

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name("%s.%d.tmp" % (self.path.name, os.getpid()))
        tmp.write_text(json.dumps(self.cache, ensure_ascii=False), encoding="utf-8")
        replace_retry(tmp, self.path)


class Deezer(_Cached):
    name = "Deezer"

    def _again(self, error):
        return isinstance(error, dict) and error.get("code") == 4         # quota: wait and ask again

    def _url(self, path, **q):
        return DEEZER + path + "?" + urllib.parse.urlencode(q)

    def around(self, artist):
        """[(id, name)] of similar artists; [] when Deezer knows the artist but no neighbours; None when it doesn't know them."""
        want = _norm(artist)
        if not want:
            return None
        found = self.ask("deezer who " + want, self._url("search/artist", q=artist, limit=10), lambda d: next(
            (a["id"] for a in d.get("data") or [] if a.get("id") and _norm(a.get("name")) == want), 0))
        if not found:
            return None
        return self.ask("deezer near %d" % found, self._url("artist/%d/related" % found, limit=ARTISTS), lambda d: [
            [a["id"], str(a["name"])[:200]] for a in d.get("data") or [] if a.get("id") and a.get("name")][:ARTISTS])

    def songs(self, who):
        return self.ask("deezer top %d" % who, self._url("artist/%d/top" % who, limit=SONGS), lambda d: [
            str(t["title"])[:200] for t in d.get("data") or [] if t.get("title")][:SONGS]) or []


class LastFm(_Cached):
    name, gap = "Last.fm", 1.1

    def __init__(self, key, cache_path, **kw):
        super().__init__(cache_path, **kw)
        self.key = key

    def _again(self, error):
        if error in REFUSED:
            self.refused = REFUSED[error]
            print("%s, so it isn't asked again in this run." % self.refused)
        return error in BUSY

    def _url(self, method, **q):
        return LASTFM + "?" + urllib.parse.urlencode(dict(q, method=method, api_key=self.key, format="json"))

    @staticmethod
    def _names(rows):
        rows = rows if isinstance(rows, list) else [rows] if isinstance(rows, dict) else []
        return [str(r["name"])[:200] for r in rows if isinstance(r, dict) and r.get("name")]

    def around(self, artist):
        got = self.ask("lastfm near " + _norm(artist), self._url("artist.getSimilar", artist=artist, limit=ARTISTS),
                       lambda d: self._names((d.get("similarartists") or {}).get("artist"))[:ARTISTS])
        return None if got is None else [[n, n] for n in got]

    def songs(self, who):
        return self.ask("lastfm top " + _norm(who), self._url("artist.getTopTracks", artist=who, limit=SONGS),
                        lambda d: self._names((d.get("toptracks") or {}).get("track"))[:SONGS]) or []


class Neighbours:
    def __init__(self, folder, key="", **kw):
        self.services = [Deezer(folder / "similar-artists.json", **kw)]
        if key:
            self.services.append(LastFm(key, folder / "similar-artists-lastfm.json", **kw))

    def around(self, artist):
        """Yields (similar artist, [titles]), one service at a time: the next is asked only when the one before knows nothing."""
        for s in self.services:
            near = s.around(artist)
            if near:
                for who, name in near:
                    yield name, s.songs(who)
                return
