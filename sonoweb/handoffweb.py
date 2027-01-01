r"""The player's queue, taken over by another device of the same listener (roadmap 79i, 1 Jan 2027).

POST /api/play/queue        {"device", "name", "song", "position", "playing", "state"} -> {"ok", "moved"}: what plays on this device, and what comes after it.
                            state is the page's own (player.js, share()); this file only checks its size and that it is a queue
GET  /api/play/queue/<device>   {"other": null or {"device", "name", "ago", "playing", "position", "state"}}: the listener's device where music
                            played last, when that wasn't this one. ago: seconds since its last word; position is from then
POST /api/play/queue/take   {"device", "from", "name"}: this device goes on with what the other one played. name: of this one

Every device keeps its own queue, as before; nothing moves by itself. The rule for two at once: the one where Play here was pressed last
plays, and the other stops. It hears about it in the answer to its next report, at most half a minute later ("moved"). A device that
was paused, or hears of it much later, isn't stopped: the listener who presses Play there means it.

One row for each device of a listener, for two weeks. Nobody else's page is ever told, and nothing leaves the server.
"""
import json
import re
import time

from . import playweb

KEEP, FRESH = 14 * 86400, 75            # seconds a queue is kept; since the last word of a device that counts as playing now (it reports every 30 s)
STOP_WITHIN = 120                       # a device that hears later than this that its music moved on goes on playing
LARGEST, DEVICES = 64_000, 10           # letters of one queue (the page sends 65,536 bytes at most); devices of one listener
DEVICE = re.compile(r"[a-f0-9]{16}")

SCHEMA = """
create table if not exists player_queue (nd_user text, device text, name text, song text, position real, playing integer, seen real, state text,
  taken real default 0, taken_by text default '', primary key (nd_user, device));
"""


def connect():
    con = playweb.connect()
    con.executescript(SCHEMA)
    return con


def _device(v, ApiError):
    if not isinstance(v, str) or not DEVICE.fullmatch(v):
        raise ApiError(400, "Bad request.")
    return v


def _name(v):
    return " ".join(str(v or "").split())[:60] or "another device"


def keep(user, body, ApiError, now=None):
    now, device = time.time() if now is None else now, _device(body.get("device"), ApiError)
    song, state = str(body.get("song") or ""), body.get("state")
    lists = [state.get(k) for k in ("next", "list", "station")] if isinstance(state, dict) else [None]
    if not playweb.SONG_ID.fullmatch(song) or not all(isinstance(x, list) for x in lists) or not isinstance(state.get("now"), dict):
        raise ApiError(400, "Bad request.")
    text = json.dumps(state, separators=(",", ":"), ensure_ascii=False)          # as the page counted it: a Japanese title isn't six letters for one
    if len(text) > LARGEST:
        raise ApiError(413, "Too much data.")
    con = connect()
    try:
        with con:
            con.execute("insert into player_queue (nd_user, device, name, song, position, playing, seen, state) values (?, ?, ?, ?, ?, ?, ?, ?) "
                        "on conflict (nd_user, device) do update set name = excluded.name, song = excluded.song, position = excluded.position, "
                        "playing = excluded.playing, seen = excluded.seen, state = excluded.state",
                        (user["id"], device, _name(body.get("name")), song, playweb._seconds(body.get("position")), bool(body.get("playing")), now, text))
            con.execute("delete from player_queue where seen < ?", (now - KEEP,))
            con.execute("delete from player_queue where nd_user = ? and device not in (select device from player_queue where nd_user = ? order by seen desc limit ?)",
                        (user["id"], user["id"], DEVICES))
        return {"ok": True, "moved": _moved(con, user, device, now) if body.get("playing") else ""}
    finally:
        con.close()


def other(user, device, ApiError, now=None):
    now, device = time.time() if now is None else now, _device(device, ApiError)
    con = connect()
    try:
        r = con.execute("select * from player_queue where nd_user = ? and seen > ? order by seen desc limit 1", (user["id"], now - KEEP)).fetchone()
    finally:
        con.close()
    if r is None or r["device"] == device:
        return {"other": None}
    return {"other": {"device": r["device"], "name": r["name"], "ago": round(max(0, now - r["seen"]), 1), "position": r["position"],
                            "playing": bool(r["playing"]) and r["seen"] > now - FRESH, "state": json.loads(r["state"])}}


def take(user, body, ApiError, now=None):
    now = time.time() if now is None else now
    _device(body.get("device"), ApiError)
    con = connect()
    try:
        with con:
            con.execute("update player_queue set taken = case when playing and seen > ? then ? else 0 end, taken_by = ?, playing = 0 "
                        "where nd_user = ? and device = ?", (now - FRESH, now, _name(body.get("name")), user["id"], _device(body.get("from"), ApiError)))
    finally:
        con.close()
    return {"ok": True}


def _moved(con, user, device, now):
    """The name of the device that took this one's music, told once, or ""."""
    r = con.execute("select taken, taken_by from player_queue where nd_user = ? and device = ?", (user["id"], device)).fetchone()
    if r is None or not r["taken"]:
        return ""
    with con:
        con.execute("update player_queue set taken = 0, taken_by = '' where nd_user = ? and device = ?", (user["id"], device))
    return r["taken_by"] if r["taken"] > now - STOP_WITHIN else ""


def after_report(user, body, now=None):
    """With each report of a play: this device's song is at another second now. -> as _moved. The report of an ending doesn't ask: the
    next song's own report comes right after it."""
    now, device = time.time() if now is None else now, str(body.get("device") or "")
    if not DEVICE.fullmatch(device):
        return ""
    con = connect()
    try:
        moved = "" if body.get("reason") else _moved(con, user, device, now)
        if not moved:
            with con:
                con.execute("update player_queue set position = ?, playing = ?, seen = ? where nd_user = ? and device = ? and song = ? and not taken",
                            (playweb._seconds(body.get("position")), not body.get("reason"), now, user["id"], device, str(body.get("song") or "")))
        return moved
    finally:
        con.close()
