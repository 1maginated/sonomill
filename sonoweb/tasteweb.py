"""Taste sources on the listener page (15 Dec 2026, roadmap 42a and 42b; plan docs/designs/taste-connectors-42.md).

GET  /api/me/taste   what the You > Taste sources card shows: each source's state, counts and times, never the data.
POST /api/me/taste   {"action": "connect", "source": "lastfm" | "listenbrainz" | "mal", "user": "<public name>"}
                     {"action": "update" | "disconnect", "source": "lastfm"}
                     {"action": "level", "level": "off" | "little" | "more"}
POST /api/me/taste/youtube   {"rows": [{title, channel, count, last, music}, ...]}: 42b, the music lines the page took
                     from the listener's Takeout watch-history.json in their browser (up to 1 MB; taste_sources.parse_youtube
                     checks them again and keeps only artist, title, a count and a date).
POST /api/me/taste/spotify   {"rows": [{artist, title, count, last}, ...]}: 42e (18 Dec), the songs the page counted from
                     the listener's Spotify data download in their browser (up to 1.5 MB; taste_sources.parse_spotify).

The uid comes from the signed-in session only, so a listener reaches only their own taste folder (taste_sources.py).
"""
import json
import time

from sonomill.listening import taste_sources as TS


def _uid(handler):
    s = handler._session(listener=True)
    uid = s["user"].get("uid")
    return uid


def get(handler, settings, api_error):
    uid = _uid(handler)
    if not uid:
        raise api_error(400, "This login has no Sonomill account.")
    return TS.view(uid, settings.dash())


def post(handler, body, settings, api_error, log=None):
    uid = _uid(handler)
    if not uid:
        raise api_error(400, "This login has no Sonomill account.")
    body = body if isinstance(body, dict) else {}
    action = str(body.get("action") or "")
    source = str(body.get("source") or "")
    cfg = settings.dash()
    try:
        if action == "connect":
            TS.connect(uid, source, body.get("user"), time.time(), cfg)
        elif action == "update":
            if not TS.allowed(source, cfg):
                raise TS.TasteError(403, "%s is switched off on this server." % TS.NAMES.get(source, "That source"))
            TS.ask_update(uid, source, time.time())
        elif action == "disconnect":
            TS.disconnect(uid, source)
        elif action == "level":
            TS.set_level(uid, str(body.get("level") or ""))
        else:
            raise TS.TasteError(400, "Unknown action.")
    except TS.TasteError as e:
        raise api_error(e.code, e.msg)
    if log and action in ("connect", "disconnect"):
        log("taste %s: %s %s" % (uid, action, source))
    return TS.view(uid, cfg)


UPLOADS = {   # source -> (byte limit, import function, what to say when the body isn't JSON, what the log line calls it)
    "youtube": (TS.YT_MAX_BYTES, TS.import_youtube, "That file couldn't be read. Pick watch-history.json from your Takeout export.",
                "YouTube history"),
    "spotify": (TS.SP_MAX_BYTES, TS.import_spotify, "Those files couldn't be read. Pick the StreamingHistory files from your "
                "Spotify data download.", "Spotify history"),
}


def upload(handler, source, settings, api_error, log=None):
    """A history upload (YouTube or Spotify). Read here rather than through the server's 64 KB JSON body, with its own limit."""
    if source not in UPLOADS:
        raise api_error(404, "Not found.")
    limit, importer, unreadable, label = UPLOADS[source]
    uid = _uid(handler)
    if not uid:
        raise api_error(400, "This login has no Sonomill account.")
    n = handler._content_length(limit)
    raw = handler.rfile.read(n) if n else b""
    if len(raw) != n:
        raise api_error(400, "Bad request.")
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise api_error(400, unreadable)
    try:
        d = importer(uid, (body or {}).get("rows") if isinstance(body, dict) else None, time.time(), settings.dash())
    except TS.TasteError as e:
        raise api_error(e.code, e.msg)
    if log:
        log("taste %s: %s uploaded (%d songs kept)" % (uid, label, d["sources"][source]["matched"]))
    return TS.view(uid, settings.dash())


def upload_youtube(handler, settings, api_error, log=None):
    return upload(handler, "youtube", settings, api_error, log)
