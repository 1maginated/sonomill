"""Taste sources on the listener page (15 Dec 2026, roadmap 42a and 42b; plan docs/designs/taste-connectors-42.md).

GET  /api/me/taste   what the You > Taste sources card shows: each source's state, counts and times, never the data.
POST /api/me/taste   {"action": "connect", "source": "lastfm" | "mal", "user": "<public name>"}
                     {"action": "update" | "disconnect", "source": "lastfm"}
                     {"action": "level", "level": "off" | "little" | "more"}
POST /api/me/taste/youtube   {"rows": [{title, channel, count, last, music}, ...]}: 42b, the music lines the page took
                     from the listener's Takeout watch-history.json in their browser (up to 1 MB; taste_sources.parse_youtube
                     checks them again and keeps only artist, title, a count and a date).

The uid comes from the signed-in session only, so a listener reaches only their own taste folder (taste_sources.py).
"""
import json
import time

import taste_sources as TS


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


def upload_youtube(handler, settings, api_error, log=None):
    """The YouTube history upload. Read here rather than through the server's 64 KB JSON body, with its own limit."""
    uid = _uid(handler)
    if not uid:
        raise api_error(400, "This login has no Sonomill account.")
    n = handler._content_length(TS.YT_MAX_BYTES)
    raw = handler.rfile.read(n) if n else b""
    if len(raw) != n:
        raise api_error(400, "Bad request.")
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise api_error(400, "That file couldn't be read. Pick watch-history.json from your Takeout export.")
    try:
        d = TS.import_youtube(uid, (body or {}).get("rows") if isinstance(body, dict) else None, time.time(), settings.dash())
    except TS.TasteError as e:
        raise api_error(e.code, e.msg)
    if log:
        log("taste %s: YouTube history uploaded (%d songs kept)" % (uid, d["sources"]["youtube"]["matched"]))
    return TS.view(uid, settings.dash())
