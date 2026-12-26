"""Music you play elsewhere on the listener page (15 Dec 2026, roadmap 42a and 42b; plans docs/designs/taste-connectors-42.md and
plays-elsewhere-83c.md).

GET  /api/me/taste   what the You > Music you play elsewhere card shows: each source's state, counts and times, never the data.
POST /api/me/taste   {"action": "connect", "source": "lastfm" | "listenbrainz" | "mal" | "anilist", "user": "<public name>"}
                     {"action": "update" | "disconnect", "source": "lastfm"}
                     {"action": "level", "level": "off" | "little" | "more"}
                     {"action": "stats", "on": true | false}: whether these plays count in their week and look back (83c)
POST /api/me/taste/youtube, POST /api/me/taste/spotify
                     {"songs": [...], "plays": [[time it began, song, seconds], ...]}: what the page took from the listener's own
                     history file, in their browser (42b, 42e; with dates since 83c). A Spotify song is [artist, title], a YouTube
                     one [title, channel, YouTube Music?]. taste_sources.py checks them again. {"rows": [...]}, counts without
                     dates, is what a page opened before 83c still sends.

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
        elif action == "stats":
            TS.set_stats(uid, body.get("on") is True)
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
        sent = body if isinstance(body, dict) else {}
        d = importer(uid, sent if "plays" in sent else sent.get("rows"), time.time(), settings.dash())
    except TS.TasteError as e:
        raise api_error(e.code, e.msg)
    if log:
        log("taste %s: %s uploaded (%d songs kept)" % (uid, label, d["sources"][source]["matched"]))
    return TS.view(uid, settings.dash())


def upload_youtube(handler, settings, api_error, log=None):
    return upload(handler, "youtube", settings, api_error, log)
