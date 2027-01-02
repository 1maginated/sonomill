r"""The player's station and its choices on the listener page (roadmap 79d, 30 Dec 2026).

sonomill/mixes/station.py says which song comes next; this file feeds it with what is known about one listener and gives the page
songs it can play. Everything answers only while listener_web.player is on, and always for the session's own listener.

GET  /api/play/station          {"state", "songs"}: how many songs the station can choose from
GET  /api/play/chapters/<id>    {"parts": [{"start", "artist", "title"}]}: the parts of a long mix, as its chapters name them; [] for any
                                other song (roadmap 79h). They come from the nightly mix-detect, so a new mix has them the next day
     /api/play/queue...         the queue on another device, in handoffweb.py
GET  /api/play/words/<id>       the words of a song, in wordsweb.py
GET  /api/play/no               {"total", "songs"}: the songs turned down with Not for me, newest first, with "since" (when, in seconds), 100 at most.
                                One that left the library isn't shown, and stays turned down should it come back
POST /api/play/more             {"queue", "n", "share", "start", "begun"} -> {"state", "songs", "ask", "begun"}
    queue   the song ids that are playing or waiting already, in order; n: how many more the page wants
    share   favourites, balanced or explore: how much of it is familiar
    start   {"song": id}, {"artist": name} or {"artists": [up to 4 names]}: what the listener started the station from. The first answer begins with it
    begun   when this station started, from the answer that started it: what was played before no longer steers the station
    songs   as in a search answer, with "why": a true line about the pick, or ""
    ask     after six skips in a row the station stops guessing: songs to start again from
    state   "ready", "loading" (the library is still being read: ask again), "empty" (nothing fits any more), "error"
POST /api/play/mark             {"song", "kind": "no" | "more", "on"}: Not for me and More like this. "no" stays until it is taken back
POST /api/play/loved            {"song"} -> {"loved"}: whether it has a heart now, asked with the listener's own login. Lists that wait in a browser can be old
POST /api/play/loud             {"songs": [ids]} -> {"gains": {id: decibels}}: how much louder (or, below 0, quieter) a song has to play to be as loud
                                as the others (ReplayGain, replaygain_scan.py). A song that wasn't measured is left out
POST /api/play/choice           {"on", "orbit", "share", "even"}: the listener's own choices, kept with their other ones on their account

Every pick is written down with the chance it had (player_picks), so that ways of picking can be compared fairly later.
"""
import threading
import time

import numpy as np

from . import handoffweb, mydash, ndclient, playweb, songsearch, wordsweb

CHOICE = {"on": False, "orbit": True, "share": "balanced", "even": True}
SITTING = 1800                      # half an hour without music starts a new sitting, as in station_score.py
LOOK_BACK = 12 * 3600
MOST, QUEUE = 25, 50                # songs in one answer; ids the page may send
SHOWN = 100                         # songs turned down that the page lists
FRESH = 300                         # seconds a listener's history is kept before it is read again
STARTS, TOGETHER = 5, 4             # songs that stand for an artist, and artists one station can start from
KEEP_PICKS = 400 * 86400
AGO = 60 * 86400                    # not played for this long is worth saying

SCHEMA = """
create table if not exists player_marks (nd_user text, song text, kind text, at real, primary key (nd_user, song, kind));
create table if not exists player_picks (nd_user text, song text, at real, chance real, pool text, by text, rule text);
create index if not exists player_picks_when on player_picks (nd_user, at);
"""

_LOCK = threading.Lock()            # one station thinks at a time: its likeness cache is shared
_INDEX, _SONGS, _HISTORY = None, {}, {}


def connect():
    con = playweb.connect()
    con.executescript(SCHEMA)
    return con


# ------------------------------------------------------------------------------------------------ the listener's own choices
def choice(uid):
    """{"on", "orbit", "share", "even", "asked"}; a new listener's page is for their library only. asked: they have answered, at the first
    sign-in, on Home, under You or in the question that a pressed song opens, so nobody asks them again."""
    from sonomill.mixes import station
    kept = (mydash._read_json(mydash._prefs_file(uid), {}) or {}).get("player")
    out = dict(CHOICE, **{k: v for k, v in (kept if isinstance(kept, dict) else {}).items() if k in CHOICE and type(v) is type(CHOICE[k])})
    return dict(out, share=out["share"] if out["share"] in station.SHARES else CHOICE["share"], asked=isinstance(kept, dict) and "on" in kept)


def save_choice(uid, body, ApiError):
    from sonomill.core import durable
    from sonomill.mixes import station
    changes = {k: body[k] for k in CHOICE if k in body}
    if not changes or any(type(v) is not type(CHOICE[k]) for k, v in changes.items()) or changes.get("share", "balanced") not in station.SHARES:
        raise ApiError(400, "Unknown choice.")
    f = mydash._prefs_file(uid)
    kept = mydash._read_json(f, {}) or {}
    now = dict(choice(uid), **changes)
    kept["player"] = {k: now[k] for k in CHOICE if k != "on" or now["asked"] or "on" in changes}      # a cover without orbits is no answer
    f.parent.mkdir(parents=True, exist_ok=True)
    durable.atomic_write_json(f, kept)
    return choice(uid)


def me(user, web):
    """For /api/me: None while the admin has the player off, else the listener's choices."""
    return choice(user["uid"]) if playweb.on(web) and user.get("uid") else None


# ------------------------------------------------------------------------------------------------ what is known
def index():
    global _INDEX
    if _INDEX is None:
        from sonomill.audio import similar_service
        _INDEX = similar_service.Index()
    return _INDEX


def songs_of(snap, uid):
    """(Songs, library id) of the listener's own library, made once for each snapshot."""
    from sonomill.core import ndread
    from sonomill.mixes import station, video_mixes
    lib = ndread.library_ids(uid)[0]
    if (id(snap), lib) not in _SONGS:
        for k in [k for k in _SONGS if k[0] != id(snap)]:
            del _SONGS[k]
        _HISTORY.clear()
        # the snapshot is kept with its songs: once it were gone, the next one could get the same id, and with it the old songs
        _SONGS[(id(snap), lib)] = (snap, station.Songs.of(snap, lib, video_mixes.stems()))
    return _SONGS[(id(snap), lib)][1], lib


def _plays(uid, lib):
    """[(time, song key)] of everything Navidrome counted for this listener in their own library."""
    from sonomill.core import ndread, songkey
    con = ndread.connect(row_factory=None)
    try:
        rows = con.execute("select s.submission_time, m.path from scrobbles s join media_file m on m.id = s.media_file_id "
                           "where s.user_id = ? and m.library_id = ?", (ndread.user_id(uid, con), lib)).fetchall()
    finally:
        con.close()
    return [(float(t), songkey.of(p or "")) for t, p in rows]


def _starred(uid, lib):
    from sonomill.core import ndread, songkey
    con = ndread.connect(row_factory=None)
    try:
        return [songkey.of(p or "") for (p,) in con.execute(
            "select m.path from annotation a join media_file m on m.id = a.item_id where a.item_type = 'media_file' and a.starred = 1 "
            "and a.user_id = ? and m.library_id = ?", (ndread.user_id(uid, con), lib))]
    finally:
        con.close()


def history(songs, uid, lib, now):
    """(History, loved songs), read again every few minutes. What was played since then is in the sitting."""
    from sonomill.listening import skipdata
    from sonomill.mixes import station
    kept = _HISTORY.get(uid)
    if not kept or now - kept[0] > FRESH:
        kept = (now, station.History(songs, _plays(uid, lib), skipdata.events(uid, fresh=True)), _starred(uid, lib))
        _HISTORY[uid] = kept
    return kept[1], kept[2]


def sitting(plays, now, more=(), begun=0.0):
    """This sitting as station.Session wants it, from playweb.plays(): cut where nothing was played for half an hour. What came
    before `begun` still counts as heard, but doesn't steer."""
    out, end = [], now
    for p in reversed(plays):
        if end - (p["started"] + p["listened"]) > SITTING:
            break
        end = p["started"]
        steers = p["started"] >= begun - playweb.SLACK
        out.append({"id": p["song"], "end": p["reason"], "listened": p["listened"], "length": p["length"], "more": p["song"] in more}
                   if steers else {"id": p["song"], "end": "chosen"})
    return out[::-1]


# ------------------------------------------------------------------------------------------------ the next songs
def why(reason, title, last, now):
    """One plain line that is true, or "". last: when the listener last played it (epoch), or None."""
    r = reason or {}
    if r.get("kind") == "like" and title:
        return ("Because you finished %s" if r["finished"] else "Like %s, where you started") % title
    if r.get("kind") == "other":
        return "Something else you like: %s" % r["genre"]
    if last and now - last > AGO:
        a, b = time.localtime(last), time.localtime(now)
        return "You haven't played this since " + time.strftime("%B" if a.tm_year == b.tm_year else "%B %Y", a)
    if r.get("kind") == "habit":
        d = r["days"]
        return "You play this %s" % ("most days" if d < 2 else "every few days" if d < 10 else "every few weeks" if d < 45 else "now and then")
    return "You haven't played this yet" if r.get("kind") == "unplayed" else ""


def _started_from(body, snap, lib, songs, ApiError):
    """[song key] the station was started from."""
    s = body.get("start")
    if not isinstance(s, dict):
        return []
    if s.get("song"):
        row = snap.songs.get(str(s["song"]))
        if not row or row[0] not in songs.pos:
            raise ApiError(404, "That song isn't in your library any more.")
        return [row[0]]
    many = s.get("artists")
    names = {str(n or "").strip().lower() for n in (many[:TOGETHER] if isinstance(many, list) else [s.get("artist")])} - {""}
    keys = [r[0] for r in snap.songs.values() if r[1] == lib and r[5] in names and r[0] in songs.pos]
    if not keys:
        raise ApiError(404, "There are no songs by them in your library.")
    return sorted(set(keys))


def _begin_with(start, songs, taste, blocked, rng):
    """The song a new station opens with: the one it was started from, or one by that artist, a rested one if there is any."""
    ok = [k for k in start if k not in blocked and not songs.video[songs.pos[k]]]
    if len(start) == 1:
        return start[0]
    rested = [k for k in ok if not taste.resting[songs.pos[k]]]
    return str(rng.choice(rested or ok or start))


def _guides(start, songs, taste):
    """The STARTS songs that stand for what the station was started from: the most played ones, each artist's in turn."""
    if len(start) <= STARTS:
        return start
    turn, order = {}, []
    for k in sorted(start, key=lambda k: -taste.count[songs.pos[k]]):
        a = int(songs.artists[songs.pos[k]])
        turn[a] = turn.get(a, 0) + 1
        order.append((turn[a], len(order), k))
    return [k for _turn, _n, k in sorted(order)[:STARTS]]


def more(user, body, ApiError, now=None, rng=None):
    from sonomill.mixes import station, station_score
    now, uid = time.time() if now is None else now, user["uid"]
    rng = rng or np.random.default_rng()
    try:
        n, begun = min(MOST, max(1, int(body.get("n") or 5))), float(body.get("begun") or 0)
    except (TypeError, ValueError, OverflowError):
        raise ApiError(400, "Bad request.") from None
    share = str(body.get("share") or "balanced")
    waiting = body.get("queue") or []
    if share not in station.SHARES or not isinstance(waiting, list) or not np.isfinite(begun):
        raise ApiError(400, "Bad request.")
    snap = index().get()
    if snap is None:
        return _not_yet()
    con = connect()
    try:
        marks = {}
        for r in con.execute("select song, kind from player_marks where nd_user = ? and (kind = 'no' or at > ?)", (user["id"], now - LOOK_BACK)):
            marks.setdefault(r["kind"], set()).add(r["song"])
        key = lambda nid: snap.songs[nid][0] if nid in snap.songs else None  # noqa: E731
        with _LOCK:
            songs, lib = songs_of(snap, uid)
            nid = {k: snap.by_key[(lib, k)] for k in songs.keys}
            start = _started_from(body, snap, lib, songs, ApiError)
            opening = bool(start) and not begun
            begun = now if opening else min(begun, now)
            past, loved = history(songs, uid, lib, now)
            taste = past.at(now, stars=loved)
            plays = sitting(playweb.plays(user["id"], now - LOOK_BACK, con), now, marks.get("more", ()), begun)
            plays = [dict(p, id=key(p["id"])) for p in plays if key(p["id"])]
            blocked = {key(s) for s in marks.get("no", ())} - {None}
            heard, picks = {p["id"] for p in plays}, []
            queue = [k for k in (key(str(s)) for s in waiting[:QUEUE]) if k and k not in heard]
            if opening:
                first = _begin_with(start, songs, taste, blocked, rng)
                picks, queue = [{"id": first, "chance": 1.0, "pool": "start", "by": "start", "why": None}], [first]
                n -= 1
            guides = _guides(start, songs, taste)
            rule = station_score.chosen(uid)
            got = station.more(songs, taste, plays, queue, len(queue) + n, rng, guides, blocked, share, rule)
            picks += got["picks"]
            last = {p["id"]: float(taste.last[songs.pos[p["id"]]]) for p in picks}
        sub, known = ndclient.Subsonic(user), {}
        rows = [_row(sub, nid, p["id"], known, ApiError) for p in picks]
        for p, row in zip(picks, rows):
            if row:
                like = (p["why"] or {}).get("song")
                title = (_row(sub, nid, like, known, ApiError) or {}).get("title") if like else ""
                row["why"] = why(p["why"], title, last[p["id"]] if np.isfinite(last[p["id"]]) else None, now)
        with con:
            con.executemany("insert into player_picks (nd_user, song, at, chance, pool, by, rule) values (?, ?, ?, ?, ?, ?, ?)",
                            [(user["id"], nid[p["id"]], now, p["chance"], p["pool"], p["by"], station_score.name_of(rule)) for p in picks])
            con.execute("delete from player_picks where nd_user = ? and at < ?", (user["id"], now - KEEP_PICKS))
        ask = [r for r in (_row(sub, nid, k, known, ApiError) for k in got["ask"]) if r]
        out = [r for r in rows if r]
        return {"state": "ready" if out or ask else "empty", "songs": out, "ask": ask, "begun": begun}
    finally:
        con.close()


def _row(sub, nid, key, known, ApiError):
    """What the page shows of a song, asked with the listener's own login; None when it is gone."""
    if key not in known:
        try:
            known[key] = dict(songsearch._song_row(sub.call("getSong.view", id=nid[key]).get("song") or {}), id=nid[key], why="")
        except ndclient.NDError as e:
            if e.code != 70:
                raise ApiError(503, "The music server isn't answering. Try again in a minute.") from None
            known[key] = None
    return known[key]


def _not_yet():
    st = index().status()
    if st["error"] and not st["loading"]:
        return {"state": "error", "songs": [], "ask": [], "begun": 0, "message": "Sonomill can't read your library right now. Try again in a minute."}
    return {"state": "loading", "songs": [], "ask": [], "begun": 0}


def about(user):
    from sonomill.core import ndread
    snap = index().get()
    if snap is None:
        return dict(_not_yet(), songs=0)
    lib = ndread.library_ids(user["uid"])[0]
    return {"state": "ready", "songs": sum(1 for at, _k in snap.by_key if at == lib)}


def chapters(user, song, ApiError):
    """The parts of a mix, for a song this listener may see: Navidrome is asked with their own login first."""
    from sonomill.core import ndread, songkey
    from sonomill.listening import mixsongs
    if not playweb.SONG_ID.fullmatch(song):
        raise ApiError(400, "Bad request.")
    try:
        ndclient.Subsonic(user).call("getSong.view", id=song)
    except ndclient.NDError as e:
        raise ApiError(404, "That song isn't in your library any more.") if e.code == 70 else ApiError(503, "The music server isn't answering. Try again in a minute.") from None
    con = ndread.connect(row_factory=None)
    try:
        row = con.execute("select path from media_file where id = ?", (song,)).fetchone()
    finally:
        con.close()
    return {"parts": [{"start": round(at, 1), "artist": artist, "title": title} for at, artist, title in (mixsongs.parts_of(songkey.of(row[0] or "")) if row else [])]}


def loud(user, body, ApiError):
    """{song id: decibels} from the files' ReplayGain tags, as Navidrome read them, for songs in libraries this listener can open."""
    from sonomill.core import ndread
    ids = body.get("songs")
    if not isinstance(ids, list) or not 0 < len(ids) <= QUEUE or not all(isinstance(i, str) and playweb.SONG_ID.fullmatch(i) for i in ids):
        raise ApiError(400, "Bad request.")
    try:
        con = ndread.connect(row_factory=None)
        try:
            rows = con.execute("select m.id, m.rg_track_gain from media_file m join user_library l on l.library_id = m.library_id "
                               "where l.user_id = ? and m.id in (%s)" % ",".join("?" * len(ids)), (user["id"], *ids)).fetchall()
        finally:
            con.close()
    except Exception:  # noqa: BLE001  a database that can't be read, or keeps this elsewhere: the page plays songs as they are
        rows = []
    return {"gains": {i: round(float(g), 2) for i, g in rows if g}}         # exactly 0 is how an older Navidrome writes "not known"


def turned_down(user, ApiError):
    con = connect()
    try:
        rows = con.execute("select song, at from player_marks where nd_user = ? and kind = 'no' order by at desc", (user["id"],)).fetchall()
    finally:
        con.close()
    sub, songs, gone = ndclient.Subsonic(user), [], 0
    for r in rows:
        if len(songs) == SHOWN:
            break
        try:
            songs.append(dict(songsearch._song_row(sub.call("getSong.view", id=r["song"]).get("song") or {}), id=r["song"], since=int(r["at"])))
        except ndclient.NDError as e:
            if e.code != 70:
                raise ApiError(503, "The music server isn't answering. Try again in a minute.") from None
            gone += 1
    return {"total": len(rows) - gone, "songs": songs}


def is_loved(user, body, ApiError):
    song = str(body.get("song") or "")
    if not playweb.SONG_ID.fullmatch(song):
        raise ApiError(400, "Bad request.")
    try:
        return {"loved": bool((ndclient.Subsonic(user).call("getSong.view", id=song).get("song") or {}).get("starred"))}
    except ndclient.NDError as e:
        raise ApiError(404, "That song isn't in your library any more.") if e.code == 70 else ApiError(503, "The music server isn't answering. Try again in a minute.") from None


def mark(user, body, ApiError, now=None):
    song, kind, on = str(body.get("song") or ""), str(body.get("kind") or ""), body.get("on") is not False
    if not playweb.SONG_ID.fullmatch(song) or kind not in ("no", "more"):
        raise ApiError(400, "Bad request.")
    con = connect()
    try:
        with con:
            if on:
                con.execute("insert or replace into player_marks (nd_user, song, kind, at) values (?, ?, ?, ?)",
                            (user["id"], song, kind, time.time() if now is None else now))
                con.execute("delete from player_marks where nd_user = ? and song = ? and kind = ?", (user["id"], song, "more" if kind == "no" else "no"))
            else:
                con.execute("delete from player_marks where nd_user = ? and song = ? and kind = ?", (user["id"], song, kind))
    finally:
        con.close()
    return {"ok": True}


# ------------------------------------------------------------------------------------------------ routes
def route_get(user, path, ApiError):
    if path == "/api/play/station":
        return about(user)
    if path.startswith("/api/play/chapters/"):
        return chapters(user, path.rsplit("/", 1)[1], ApiError)
    if path.startswith("/api/play/queue/"):
        return handoffweb.other(user, path.rsplit("/", 1)[1], ApiError)
    if path == "/api/play/no":
        return turned_down(user, ApiError)
    if path.startswith("/api/play/words/"):
        return wordsweb.words(user, path.rsplit("/", 1)[1], ApiError)
    raise ApiError(404, "Not found.")


def route_post(user, path, body, ApiError):
    act = path[len("/api/play/"):]
    if act == "report":
        out, moved = playweb.report(user, body, ApiError), handoffweb.after_report(user, body)
        return dict(out, moved=moved) if moved else out
    if act == "queue":
        return handoffweb.keep(user, body, ApiError)
    if act == "queue/take":
        return handoffweb.take(user, body, ApiError)
    if act == "more":
        return more(user, body, ApiError)
    if act == "mark":
        return mark(user, body, ApiError)
    if act == "loved":
        return is_loved(user, body, ApiError)
    if act == "loud":
        return loud(user, body, ApiError)
    if act == "choice":
        return save_choice(user["uid"], body, ApiError)
    raise ApiError(404, "Not found.")
