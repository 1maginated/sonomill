r"""sonomill/settings/ndradio.py - Navidrome's radio stations: list, find, add, change and remove (25 Dec 2026, roadmap 78k).

Settings > Music sources shows them. Navidrome keeps the list, and every music app with a radio list shows it to everyone on the server.
Two things Navidrome's own page doesn't do:

  find()    looks a station up by name, kind of music or country on radio-browser.info, a free public list anyone may use. It is asked
            only when an admin presses Find, and hears nothing but the words that were typed.
  listen()  opens a stream for a moment before it is saved, because a wrong address looks the same as a right one until somebody presses
            play. A small list file (.pls, .m3u) is opened too: the stream inside it is what apps can play.
"""
import http.client
import json
import re
import urllib.error
import urllib.parse
import urllib.request

import sonomill.settings  # noqa: F401  (puts the app folder on the import path)
from sonomill.settings.ndlibrary import Refused, _api

DIRECTORY = ("https://all.api.radio-browser.info", "https://de1.api.radio-browser.info", "https://fi1.api.radio-browser.info")   # one after the other
FOUND = 20                                                            # most stations one search shows
WAIT_S = 8
LOOK = 4096                                                           # bytes of a stream that are read
MAX_URL, MAX_NAME = 500, 100


# ---- names and addresses -------------------------------------------------------------------------------------------------
def _name(v):
    v = " ".join(str(v or "").split())
    if not v or len(v) > MAX_NAME or not v.isprintable():
        raise Refused("Give the station a name of up to %d characters." % MAX_NAME)
    return v


def _url(v, what, scheme="http"):
    v = str(v or "").strip()
    if v and "://" not in v:
        v = scheme + "://" + v
    try:
        u = urllib.parse.urlsplit(v)
        host = (u.hostname or "").encode("idna").decode("ascii")
        ok = u.scheme in ("http", "https") and host and re.fullmatch(r"[A-Za-z0-9.:_-]+", host) and len(v) <= MAX_URL and v.isprintable() and " " not in u.netloc
        port = u.port                                                 # raises on a bad one
    except ValueError:                                                # UnicodeError is one too
        ok = False
    if not ok:
        raise Refused("%s isn't a web address. It starts with http:// or https://." % what)
    if u.username or u.password:
        raise Refused("%s has a name or password in it. Everyone on the server would see it, so it can't be saved." % what)
    netloc = ("[%s]" % host if ":" in host else host) + (":%d" % port if port else "")
    safe = "%/:=&?~+!$,;'@()*[]"
    return urllib.parse.urlunsplit((u.scheme, netloc, urllib.parse.quote(u.path, safe), urllib.parse.quote(u.query, safe), ""))


def clean(name, stream, home):
    return {"name": _name(name), "streamUrl": _url(stream, "The stream address"), "homePageUrl": _url(home, "The home page", "https") if str(home or "").strip() else ""}


# ---- the list ------------------------------------------------------------------------------------------------------------
def stations(api):
    rows = api.radios()
    out = [{"id": str(r["id"]), "name": str(r.get("name") or ""), "stream": str(r.get("streamUrl") or ""), "home": str(r.get("homePageUrl") or "")} for r in rows if isinstance(r, dict) and r.get("id")] \
        if isinstance(rows, list) else []
    return sorted(out, key=lambda x: x["name"].lower())


def _same(url):
    return re.sub(r"^https?://", "", str(url).strip().lower()).rstrip("/")


def _twice(have, stream, but=None):
    for s in have:
        if s["id"] != but and _same(s["stream"]) == _same(stream):
            raise Refused("%s has this stream already." % s["name"])


def add(name, stream, home="", sure=False, api=None):
    """-> (what is unsure about the stream or "", a function that adds it and gives back its name). `sure` skips the listening."""
    rec, api = clean(name, stream, home), api or _api()
    have = stations(api)
    _twice(have, rec["streamUrl"])
    doubt = ""
    if not sure:
        rec["streamUrl"], doubt = listen(rec["streamUrl"])
        _twice(have, rec["streamUrl"])
    return doubt, lambda: api.add_radio(rec) and rec["name"]


def change(sid, name, stream, home="", sure=False, api=None):
    """The same for a station that is there. -> ("", None) when nothing is different."""
    rec, api = clean(name, stream, home), api or _api()
    have = stations(api)
    cur = next((s for s in have if s["id"] == str(sid)), None)
    if not cur:
        raise Refused("That station is gone already. Reload the page.")
    if (rec["name"], rec["streamUrl"], rec["homePageUrl"]) == (cur["name"], cur["stream"], cur["home"]):
        return "", None
    doubt = ""
    if rec["streamUrl"] != cur["stream"]:
        _twice(have, rec["streamUrl"], cur["id"])
        if not sure:
            rec["streamUrl"], doubt = listen(rec["streamUrl"])
            _twice(have, rec["streamUrl"], cur["id"])
    return doubt, lambda: api.save_radio(cur["id"], rec) and rec["name"]


def remove(sid, api=None):
    """-> (its name, a function that removes it)"""
    api = api or _api()
    cur = next((s for s in stations(api) if s["id"] == str(sid)), None)
    if not cur:
        raise Refused("That station is gone already. Reload the page.")
    return cur["name"], lambda: api.forget_radio(cur["id"])


# ---- does it play --------------------------------------------------------------------------------------------------------
class _WebOnly(urllib.request.HTTPRedirectHandler):
    """A stream may send us on, but only to another web address."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme not in ("http", "https"):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url):                                                       # replaced in tests
    """-> (content type, the first bytes)"""
    req = urllib.request.Request(url, headers={"User-Agent": _agent(), "Accept": "*/*"})
    with urllib.request.build_opener(_WebOnly()).open(req, timeout=WAIT_S) as r:
        return (r.headers.get("Content-Type") or "").split(";")[0].strip().lower(), r.read(LOOK)


def _agent():
    from sonomill.core import sonokeys
    return "Sonomill/%s (%s)" % (sonokeys.VERSION, sonokeys.PROJECT_URL)   # never this install's contact address


def _inside(data):
    """The first stream address in a .pls or .m3u file, or ""."""
    m = re.search(r"^\s*(?:File\d+\s*=\s*)?(https?://\S+)", data.decode("utf-8", "replace"), re.I | re.M)
    return m.group(1) if m else ""


_LISTS = ("audio/x-scpls", "application/pls+xml", "audio/x-mpegurl", "audio/mpegurl", "application/x-mpegurl", "application/vnd.apple.mpegurl")
_START = (b"ID3", b"OggS", b"fLaC")


def listen(url, deeper=True):
    """-> (the address to save, what is wrong with it or "")"""
    try:
        kind, data = _open(url)
    except urllib.error.HTTPError as e:
        return url, "The address answered with an error (HTTP %d)." % e.code
    except http.client.BadStatusLine as e:                            # old Shoutcast servers say "ICY 200 OK", which isn't HTTP but plays
        return url, "" if str(e).strip("'\" ").upper().startswith("ICY 200") else "The address answered, but not like a radio stream."
    except Exception:
        return url, "The address didn't answer."
    if kind in _LISTS or data.lstrip()[:10].lower() == b"[playlist]" or data.lstrip()[:7] == b"#EXTM3U":
        if b"#EXT-X-" in data:
            return url, "This is an HLS stream, which many music apps can't play."
        try:
            to = _url(_inside(data), "The stream inside it") if deeper else ""
        except Refused:
            to = ""
        return listen(to, deeper=False) if to else (url, "This is a list file without a stream in it.")
    if kind.startswith("audio/") or kind == "application/ogg" or data.startswith(_START) or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0):
        return url, ""
    if kind in ("text/html", "application/xhtml+xml"):
        return url, "This is a web page, not a stream."
    return url, "The address answered, but not like a radio stream."


# ---- finding one ---------------------------------------------------------------------------------------------------------
def _ask(path):                                                       # replaced in tests
    err = None
    for host in DIRECTORY:
        try:
            with urllib.request.urlopen(urllib.request.Request(host + path, headers={"User-Agent": _agent()}), timeout=WAIT_S) as r:
                rows = json.loads(r.read(4_000_000))
            if isinstance(rows, list):
                return rows
        except (OSError, ValueError, http.client.HTTPException) as e:
            err = e
    raise Refused("The list on radio-browser.info didn't answer. Try again later, or add the station by its address.") from err


def find(words):
    """Stations by name; when none has that name, by kind of music, then by country. The ones most people play come first."""
    words = " ".join(str(words or "").split())
    if len(words) < 2 or len(words) > 80:
        raise Refused("Type a station's name, a kind of music or a country.")
    rows = []
    for field in ("name", "tag", "country"):
        rows = _ask("/json/stations/search?" + urllib.parse.urlencode({field: words, "limit": 60, "hidebroken": "true", "order": "clickcount", "reverse": "true"}))
        if rows:
            break
    out, seen = [], set()
    for r in rows:
        if not isinstance(r, dict) or r.get("hls") or not r.get("lastcheckok", 1):
            continue                                                  # few apps play HLS
        try:
            rec = clean(str(r.get("name") or "")[:MAX_NAME], r.get("url_resolved") or r.get("url"), "")
        except Refused:
            continue
        try:
            rec["homePageUrl"] = _url(r["homepage"], "", "https") if r.get("homepage") else ""
        except Refused:
            pass
        key = _same(rec["streamUrl"])
        if key in seen:
            continue
        seen.add(key)
        rate, codec = r.get("bitrate"), str(r.get("codec") or "")
        about = [str(r.get("country") or r.get("countrycode") or "")[:60], codec[:20] if codec.upper() != "UNKNOWN" else "", "%d kbps" % rate if isinstance(rate, int) and rate > 0 else ""]
        out.append({"name": rec["name"], "stream": rec["streamUrl"], "home": rec["homePageUrl"], "about": ", ".join(x for x in about if x)})
        if len(out) == FOUND:
            break
    return out
