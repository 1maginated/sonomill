r"""Playing full songs on the listener page, and one honest record of each play (roadmap 79d, 29 Dec 2026).

The page of the player comes later; this is what it stands on. Everything here answers only while listener_web.player is on.

GET /api/play/song/<navidrome id>   the original file, as the signed-in listener, with Range, passed on from Navidrome. The browser
    never gets a Navidrome login in an address, and it works where only this page can be reached. This server handles 16 requests
    at once in all, so audio has its own limit (MAX_STREAMS, PER_LISTENER); past it the answer is 503 and the player asks again.
    A paused song costs nothing for long: a browser that stops reading loses its place after the handler's timeout and asks for the
    rest with Range when it needs it.

POST /api/play/report   {"play", "song", "listened", "position", "reason", "source"}
    The page sends one when a song starts to sound, every half minute, and at its end. "play" is a random name the page makes for
    this one play, so a report sent twice, or again after a lost connection, never counts twice. "listened" is seconds that were
    really heard: jumping to the end is not listening. The song's length comes from Navidrome, not from the page.
    - The first report tells Navidrome "now playing", so Sonomill's own skip data sees the start as it does for any other app.
    - At half the song or four minutes the play is counted in Navidrome, once, with the time it started. When this server stopped
      or Navidrome's answer got lost on the way, the next report, or the listener's next song, finishes it (_count).
    - "reason" says how it ended: finished, next, notforme, chosen (another song was picked), error, closed. Only "next" and
      "notforme" are the listener turning a song down; an error or a closed page never is. The station (79d) reads these, and
      faults() keeps such ends out of the skips that the daily mixes and Radio count (sonomill/listening/skipdata.py).
"""
import json
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.request

from . import ndclient, reqqueue, shelf

MAX_STREAMS, PER_LISTENER = 8, 3
UPSTREAM_TIMEOUT = 20
CHUNK = 65536
COUNT_SHARE, COUNT_SECONDS = 0.5, 240       # Last.fm's rule, on time really listened
SLACK = 5                                   # seconds a page's clock may run ahead of this one
FASTEST = 2                                 # times the normal speed (player.js): a song heard at 2x is over in half its seconds
REASONS = ("finished", "next", "notforme", "chosen", "error", "closed")
SONG_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
PLAY_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")
RANGE = re.compile(r"bytes=(\d+-\d*|-\d+)")
WAITING, COUNTED, SENDING = 0, 1, 2         # player_plays.counted; SENDING: on its way to Navidrome, and nobody knows yet whether it got there
SETTLE_DAYS, SETTLE_AT_ONCE = 14, 5
PASS_ON = ("Content-Range", "Content-Length", "Accept-Ranges", "Last-Modified", "ETag")

SCHEMA = """
create table if not exists player_plays (nd_user text, play text, uid text, song text, title text default '',
  started real, seen real, length real, listened real, position real, reason text default '', source text default '', counted integer default 0,
  primary key (nd_user, play));
create index if not exists player_plays_when on player_plays (nd_user, started);
"""

_LOCK = threading.Lock()
_OPEN = {}                                  # {navidrome user id: how many songs are being sent to them}
_NOW = set()                                # {(navidrome user id, play)} being counted by a request right now


def on(web):
    return bool(web.get("player"))


def connect():
    con = reqqueue.connect()
    con.executescript(SCHEMA)
    con.row_factory = sqlite3.Row
    return con


# ------------------------------------------------------------------------------------------------ songs
def take(user_id):
    with _LOCK:
        if sum(_OPEN.values()) >= MAX_STREAMS or _OPEN.get(user_id, 0) >= PER_LISTENER:
            return False
        _OPEN[user_id] = _OPEN.get(user_id, 0) + 1
        return True


def give_back(user_id):
    with _LOCK:
        left = _OPEN.get(user_id, 0) - 1
        if left > 0:
            _OPEN[user_id] = left
        else:
            _OPEN.pop(user_id, None)


def _refused(answer, ApiError):
    """Navidrome says "no such song", and nearly every other error, as 200 with JSON. That must never reach an <audio> element."""
    code = None
    try:
        code = ((json.loads(answer.read(CHUNK)).get("subsonic-response") or {}).get("error") or {}).get("code")
    except (ValueError, AttributeError, OSError):
        pass
    if code == 70:
        return ApiError(404, "That song isn't in your library any more.")
    if code in (40, 41, 44):
        return ApiError(401, "Please sign in again.")
    return ApiError(502, "The music server couldn't open that song.")


def _ask(user, song, headers, ApiError):
    """Navidrome's answer for the original file: (http status, response). A 416 is an answer too."""
    req = urllib.request.Request(ndclient.Subsonic(user).url("stream.view", id=song, format="raw"))
    if RANGE.fullmatch((headers.get("Range") or "").strip()):
        req.add_header("Range", headers["Range"].strip())
        if headers.get("If-Range"):
            req.add_header("If-Range", headers["If-Range"])
    try:
        r = ndclient._open(req, UPSTREAM_TIMEOUT)
        return r.status, r
    except urllib.error.HTTPError as e:
        if e.code == 416:
            return 416, e
        e.close()
        raise ApiError(404 if e.code == 404 else 502, "The music server couldn't open that song.") from None
    except (urllib.error.URLError, OSError):
        raise ApiError(503, "The music server isn't answering. Try again in a minute.") from None


def send_song(handler, user, song, ApiError, clean=str):
    """Pass one song on to the browser. clean: server.header_value."""
    if not SONG_ID.fullmatch(song):
        raise ApiError(404, "Not found.")
    if not take(user["id"]):
        raise ApiError(503, "Too many songs are playing at once. Try again in a moment.")
    try:
        status, r = _ask(user, song, handler.headers, ApiError)
        try:
            ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if status != 416 and (ctype.endswith(("json", "xml", "html")) or ctype.startswith("text/")):
                raise _refused(r, ApiError)
            handler.send_response(status)
            handler.send_header("Content-Type", clean(ctype or "audio/mpeg") if status != 416 else "text/plain")
            handler.send_header("Cache-Control", "private, max-age=3600")
            for k in PASS_ON:
                if r.headers.get(k) and not (status == 416 and k == "Content-Length"):
                    handler.send_header(k, clean(r.headers[k]))
            if status == 416:
                handler.send_header("Content-Length", "0")
            elif not r.headers.get("Content-Length"):
                handler.send_header("Connection", "close")
                handler.close_connection = True
            handler.end_headers()
            if status != 416 and handler.command != "HEAD":
                _copy(handler, r)
        finally:
            r.close()
    finally:
        give_back(user["id"])


def _copy(handler, r):
    want, sent = r.headers.get("Content-Length"), 0
    try:
        while True:
            chunk = r.read(CHUNK)
            if not chunk:
                break
            handler.wfile.write(chunk)
            sent += len(chunk)
    except (OSError, ValueError):           # the listener skipped, or Navidrome went away
        handler.close_connection = True
        return
    if want and sent < int(want):           # cut short: the browser has to see that, or it takes half a song for a whole one
        handler.close_connection = True


# ------------------------------------------------------------------------------------------------ plays
def _seconds(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return 0.0
    return min(v, 86400.0) if v > 0 else 0.0            # also turns NaN into 0


def enough(listened, length):
    return length > 0 and listened >= min(length * COUNT_SHARE, COUNT_SECONDS)


def report(user, body, ApiError, now=None):
    """Save one report. -> {"ok", "counted"}: whether this play stands in Navidrome's play count now."""
    now = time.time() if now is None else now
    play, song = str(body.get("play") or ""), str(body.get("song") or "")
    reason, source = str(body.get("reason") or ""), str(body.get("source") or "")[:40]
    if not PLAY_ID.fullmatch(play) or not SONG_ID.fullmatch(song) or (reason and reason not in REASONS):
        raise ApiError(400, "Bad report.")
    listened, position = _seconds(body.get("listened")), _seconds(body.get("position"))
    sub, con = ndclient.Subsonic(user), connect()
    try:
        row = con.execute("select * from player_plays where nd_user = ? and play = ?", (user["id"], play)).fetchone()
        if row is None:
            row = _begin(con, sub, user, play, song, source, now, ApiError)
            _settle(con, sub, user, play, now, ApiError)
        if row["song"] != song:
            raise ApiError(400, "Bad report.")
        # a report that arrives late never takes anything back, and nobody hears more than has gone by, at the fastest speed
        listened = max(row["listened"], min(listened, (now - row["started"]) * FASTEST + SLACK))
        ended = row["reason"] if row["reason"] not in ("", "closed") else reason     # a closed page can come back and go on
        with con:
            con.execute("update player_plays set listened = ?, position = ?, reason = ?, seen = ? where nd_user = ? and play = ?",
                        (listened, position, ended, now, user["id"], play))
        counted = row["counted"] == COUNTED
        if not counted and enough(listened, row["length"]):
            counted = _count(con, sub, user, play, song, row["started"], ApiError)
        return {"ok": True, "counted": counted}
    finally:
        con.close()


def _begin(con, sub, user, play, song, source, now, ApiError):
    try:
        about = sub.call("getSong.view", id=song).get("song") or {}
    except ndclient.NDError as e:
        if e.code == 70:
            raise ApiError(404, "That song isn't in your library any more.") from None
        raise ApiError(503, "The music server isn't answering. Try again in a minute.") from None
    with con:
        new = con.execute("insert or ignore into player_plays (nd_user, play, uid, song, title, started, seen, length, listened, position, "
                          "source) values (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?)",
                          (user["id"], play, user.get("uid") or "", song, str(about.get("title") or ""), now, now,
                           _seconds(about.get("duration")), source)).rowcount
    if new:
        try:
            sub.call("scrobble.view", id=song, submission="false")
        except ndclient.NDError:                        # only "now playing": the play itself is counted later
            pass
    return con.execute("select * from player_plays where nd_user = ? and play = ?", (user["id"], play)).fetchone()


def _count(con, sub, user, play, song, started, ApiError):
    """Tell Navidrome about one play, once. -> True when Navidrome has it. 31 Dec 2026: marked SENDING first and COUNTED only when Navidrome answered; it used
    to say counted from the start, so a play was lost for good when the server stopped in between. A play found as SENDING is one
    whose answer nobody saw, so Navidrome is asked whether it has it."""
    key = (user["id"], play)

    def mark(n):
        with con:
            con.execute("update player_plays set counted = ? where nd_user = ? and play = ?", (n, *key))
    with _LOCK:
        if key in _NOW:                                 # the report beside this one is sending it, and can still fail (1 Jan 2027)
            return False
        _NOW.add(key)
    try:
        was = con.execute("select counted from player_plays where nd_user = ? and play = ?", key).fetchone()["counted"]
        if was == WAITING or (was == SENDING and not _arrived(sub, song, started)):
            mark(SENDING)
            sub.call("scrobble.view", id=song, time=int(started * 1000), submission="true")
        if was != COUNTED:
            mark(COUNTED)
        return True
    except ndclient.NDError:
        raise ApiError(503, "The music server isn't answering. Try again in a minute.") from None
    finally:
        with _LOCK:
            _NOW.discard(key)


def _arrived(sub, song, started):
    """Whether Navidrome has the play that started then. It keeps the newest play of a song: an older one, or none, means this one
    never came. A newer one can't tell; then it stays as it is, since one play too few is better than a made-up one."""
    try:
        about = sub.call("getSong.view", id=song).get("song") or {}
    except ndclient.NDError as e:
        if e.code == 70:                                # the song is gone, and its play count with it
            return True
        raise
    return shelf._when(about.get("played") or "") >= int(started * 1000) / 1000 - 0.002


def _settle(con, sub, user, play, now, ApiError):
    """This listener's earlier plays that were heard long enough and never got through. Best effort, a few at a time."""
    for r in con.execute("select play, song, started from player_plays where nd_user = ? and play != ? and started > ? and length > 0 "
                         "and listened >= min(length * ?, ?) and counted != ? order by started limit ?",
                         (user["id"], play, now - SETTLE_DAYS * 86400, COUNT_SHARE, COUNT_SECONDS, COUNTED, SETTLE_AT_ONCE)).fetchall():
        try:
            _count(con, sub, user, r["play"], r["song"], r["started"], ApiError)
        except ApiError:
            return


def plays(nd_user, since=0.0, con=None):
    """This listener's own plays in the player, oldest first, for the station. Never creates the database."""
    own = con is None
    if own and not reqqueue.db_path().exists():
        return []
    con = con or connect()
    try:
        return [dict(r) for r in con.execute("select song, started, length, listened, reason, source, counted from player_plays "
                                             "where nd_user = ? and started >= ? order by started", (nd_user, since))]
    finally:
        if own:
            con.close()


def faults(uid, since=0.0):
    """[(when it started, title)] of this listener's plays that stopped by an error or a closed page, for skipdata.py: Navidrome
    saw them start and never saw them counted, which looks the same as a skip. Never creates the database."""
    if not reqqueue.db_path().exists():
        return []
    con = connect()
    try:
        return [(r["started"], r["title"]) for r in con.execute(
            "select started, title from player_plays where uid = ? and started >= ? and reason in ('error', 'closed')", (uid, since))]
    finally:
        con.close()
