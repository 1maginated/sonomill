r"""The song request queue (30 Nov 2026): roles, approval, quotas, server-wide limits, dedupe, the request log and the
download worker. Request model copied in idea (not code) from DroppedNeedle/Musicseerr: Admin / Trusted / User.

    python -m sonoweb.reqqueue status            counts by state, storage used, the last 20 log lines (no tokens)
    python -m sonoweb.reqqueue work [--once]     run the worker here (the web server normally runs it in a thread)

Storage: SQLite at digest\requests\requests.db (env SONO_REQ_DB). One row per song in `requests` (server-wide dedupe on
source + id, so three people asking for one song make one download); one row per person in `wants`; `log` is the admin
log (who, what, when, result). States: waiting (for an admin) -> queued -> downloading -> ready, or denied / failed.

Downloads reuse the existing paths: YouTube ids go through sources.YouTubePlaylist.download (same yt-dlp settings as
sync.ps1, --sleep-requests, the shared archive), SoundCloud through extsources (preview check, tags, MusicBrainz, quarantine
first). The owner's songs land in library\FULL PLAYLIST V2 (SoundCloud: Sources\SoundCloud), everyone else's in
library\_store. Each person then gets the song in a list file ("Requested", or "New for you" for nightly picks) that
listener_library.py links into their own library and nd_admin.py claim hands to them; it is starred the next time they
open the page (starring needs their own login).
"""
import argparse, json, os, re, sqlite3, sys, threading, time
from pathlib import Path

from . import settings as S
from sonomill.core.durable import replace_retry

STATES = ("waiting", "queued", "downloading", "ready", "failed", "denied")
OPEN = ("waiting", "queued", "downloading")
LIST_NAME = {"song": "Requested", "bulk": "Requested", "starter": "Requested", "grow": "New for you", "album": "Requested",
             "radar": "Release Radar"}                # 25 Dec 2026 (roadmap 82): sonoweb/radar.py
# 21 Dec 2026 (roadmap 40b): a whole album is one row (source "mb", the MusicBrainz release group) that a listener asks for
# with kind "albumreq"; once approved, the worker files its songs as kind "album" requests, which need no second OK and
# don't count against the daily song limit (the album took the day's "album or top 10" request).
# 29 Dec 2026: `album_tracks` holds the album's song list, and `album_songs` which of them each person gets: chosen = 1 while
# an ask for only some songs waits (no chosen row = the whole album), request_id once the worker filed that song.
OWNER_LIST_PREFIX = "Sonomill - "
_LOCK = threading.RLock()
STALE_DOWNLOAD_S = 3600


def db_path():
    e = os.environ.get("SONO_REQ_DB")
    if e:
        return Path(e)
    import sonopaths
    return sonopaths.DIGEST / "requests" / "requests.db"


SCHEMA = """
create table if not exists requests (
  id integer primary key autoincrement, key text unique, source text, ext_id text, url text,
  artist text, title text, duration real, state text, reason text default '',
  created real, updated real, started real, file text default '', bytes integer default 0,
  decided_by text default '', target text default '');
create table if not exists wants (
  request_id integer, nd_user text, username text, uid text, kind text, created real,
  listed integer default 0, starred integer default 0, primary key (request_id, nd_user));
create table if not exists log (t real, username text, action text, detail text);
create table if not exists album_tracks (
  album_id integer, pos integer, track_id text, title text, artist text, duration real default 0,
  primary key (album_id, track_id));
create table if not exists album_songs (
  album_id integer, nd_user text, track_id text, chosen integer default 0, request_id integer default 0,
  primary key (album_id, nd_user, track_id));
create index if not exists wants_user on wants (nd_user, created);
create index if not exists req_state on requests (state, created);
"""


def connect():
    p = db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p), timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def _log(con, username, action, detail):
    con.execute("insert into log values (?,?,?,?)", (time.time(), username or "", action, (detail or "")[:400]))


def _log_simple(username, action, detail):
    con = connect()
    try:
        _log(con, username, action, detail)
        con.commit()
    finally:
        con.close()


# ------------------------------------------------------------------------------------------------------ roles
def role(user, cfg=None):
    """admin (Navidrome admin, or the owner) | trusted | user."""
    cfg = cfg or S.requests()
    if user.get("is_admin") or user.get("uid") == "u1":
        return "admin"
    if user.get("username") in cfg["trusted"]:
        return "trusted"
    return "user"


def needs_approval(user, kind, cfg=None):
    cfg = cfg or S.requests()
    if kind == "album":                              # the songs of an album that was already approved as a whole
        return False
    if kind in ("grow", "radar"):                    # Sonomill's own picks, not something the person asked for
        return bool(cfg["grow_needs_approval"]) and role(user, cfg) != "admin"
    r = role(user, cfg)
    if r == "admin":
        return False
    if r == "trusted":
        return cfg["who"] == "approval"
    return True                                      # "approval" and "trusted" modes both hold plain users


def _count(con, nd_user, since, kinds):
    q = ("select count(*) from wants w join requests r on r.id = w.request_id where w.nd_user = ? and w.created >= ? "
         "and r.state != 'denied' and w.kind in (%s)" % ",".join("?" * len(kinds)))
    return con.execute(q, [nd_user, since] + list(kinds)).fetchone()[0]


def quota_left(con, user, now=None, cfg=None):
    """{"day", "week", "bulk", "starter"} left for this user; None = no limit (admins)."""
    cfg = cfg or S.requests()
    onb = S.onboarding()
    now = now or time.time()
    r = role(user, cfg)
    if r == "admin":
        return {"day": None, "week": None, "bulk": None, "starter": None}
    f = cfg["trusted_factor"] if r == "trusted" else 1
    nd = user["id"]
    day = cfg["per_day"] * f - _count(con, nd, now - 86400, ("song", "bulk", "grow"))
    week = cfg["per_week"] * f - _count(con, nd, now - 7 * 86400, ("song", "bulk", "grow"))
    bulk_used = con.execute("select count(*) from log where username = ? and action = 'bulk' and t >= ?",
                            (user["username"], now - 86400)).fetchone()[0]
    starter = onb["starter_request_allowance"] - _count(con, nd, 0, ("starter",))
    return {"day": max(0, day), "week": max(0, week), "bulk": max(0, cfg["bulk_per_day"] * f - bulk_used),
            "starter": max(0, starter)}


def _fold(s):
    from . import catalog
    return catalog._fold(s)


# Scripts written without spaces (Thai, Lao, Japanese, Chinese): a blocked word there can stand inside a longer run of letters.
_NO_SPACES = re.compile("[\u0e00-\u0eff\u3040-\u30ff\u3400-\u9fff]")


def _blocked(text, terms):
    """Does the text hold one of the admin's blocked words, as a word of its own?"""
    hay = _fold(text)
    return any(t in hay if _NO_SPACES.search(t) else re.search(r"\b%s\b" % re.escape(t), hay) for t in map(_fold, terms) if t)


def check_item(item, cfg=None):
    """None when the result may be requested, else a sentence saying why not."""
    cfg = cfg or S.requests()
    if item.get("source") in ("ytm", "yt") and not cfg["youtube_music"]:
        return "YouTube requests are switched off on this server."
    if item.get("source") == "sc" and not cfg["soundcloud"]:
        return "SoundCloud requests are switched off on this server."
    if item.get("source") not in ("ytm", "yt", "sc"):
        return "That source can't be requested."
    if item.get("live"):
        return "Live streams can't be requested."
    dur = float(item.get("duration") or 0)
    if dur and dur > cfg["max_minutes"] * 60 and not item.get("long"):
        return "That's over %d minutes, so it's probably a mix. Tick \"long mix\" if you really want it." % cfg["max_minutes"]
    if dur and dur < 45 and item.get("source") == "sc":
        return "That looks like a short preview, not the full song."
    if _blocked("%s %s" % (item.get("artist"), item.get("title")), cfg["blocked_terms"]):
        return "The admin has blocked requests like this one."
    return None


def item_key(item):
    return "%s:%s" % ("yt" if item["source"] in ("ytm", "yt") else item["source"], item["ext_id"])


def submit(user, item, kind="song", now=None, con=None, cfg=None):
    """File one request for `user` ({"id","username","is_admin","uid"}). -> (ok, {"message", "state", "id"}).
    The caller has already checked that `item` came from a search this server ran (never a raw URL from the browser)."""
    cfg = cfg or S.requests()
    now = now or time.time()
    own = con is None
    con = con or connect()
    try:
        with _LOCK:
            if not cfg["enabled"]:
                return False, {"message": "Requests are switched off on this server."}
            r = role(user, cfg)
            if cfg["who"] == "off" and r != "admin":
                return False, {"message": "Only admins can request songs on this server."}
            if not user.get("uid"):
                return False, {"message": "Your login isn't set up as a Sonomill listener yet. Ask the admin to add you."}
            if user["username"] in cfg["banned"]:
                return False, {"message": "Requests are turned off for your account. Ask the admin if that's a mistake."}
            why = check_item(item, cfg)
            if why:
                return False, {"message": why}
            q = quota_left(con, user, now, cfg)
            if kind == "starter":
                if q["starter"] is not None and q["starter"] <= 0:
                    return False, {"message": "Your starter requests are used up. Search for more songs any time."}
            elif kind not in ("album", "radar") and q["day"] is not None and (q["day"] <= 0 or q["week"] <= 0):
                return False, {"message": "You've reached today's request limit (%d a day, %d a week). Try again tomorrow."
                               % (cfg["per_day"], cfg["per_week"])}
            key = item_key(item)
            row = con.execute("select * from requests where key = ?", (key,)).fetchone()
            hold = needs_approval(user, kind, cfg)
            new_state = "waiting" if hold else "queued"
            if row is None:
                cur = con.execute("insert into requests (key, source, ext_id, url, artist, title, duration, state, created, "
                                  "updated) values (?,?,?,?,?,?,?,?,?,?)",
                                  (key, key.split(":")[0], item["ext_id"], item.get("url") or "", item.get("artist") or "",
                                   item.get("title") or "", float(item.get("duration") or 0), new_state, now, now))
                rid, state = cur.lastrowid, new_state
            else:
                rid, state = row["id"], row["state"]
                if state in ("failed", "denied") or (state == "waiting" and not hold):
                    state = new_state
                    con.execute("update requests set state = ?, reason = '', decided_by = '', updated = ? where id = ?", (state, now, rid))
            have = con.execute("select kind from wants where request_id = ? and nd_user = ?", (rid, user["id"])).fetchone()
            if not have:                             # a Release Radar song gets no heart: a heart is how the listener keeps one
                con.execute("insert into wants (request_id, nd_user, username, uid, kind, created, starred) values (?,?,?,?,?,?,?)",
                            (rid, user["id"], user["username"], user["uid"], kind, now, int(kind == "radar")))
            elif have["kind"] == "radar" and kind != "radar":      # asked for by name now: theirs for good, in its own list
                con.execute("update wants set kind = ?, created = ?, listed = 0, starred = 0 where request_id = ? and nd_user = ?",
                            (kind, now, rid, user["id"]))
            _log(con, user["username"], "request" if kind != "grow" else "grow",
                 "%s - %s (%s) -> %s" % (item.get("artist"), item.get("title"), key, state))
            con.commit()
            msg = {"waiting": "Requested. An admin needs to OK it first.", "queued": "Requested. It's in the queue.",
                   "downloading": "Already downloading for someone else. It'll show up for you too.",
                   "ready": "Already on the server. It's been added to your Requested playlist."}[state]
            return True, {"message": msg, "state": state, "id": rid}
    finally:
        if own:
            con.close()


def _save_tracks(con, rid, tracks):
    con.execute("delete from album_tracks where album_id = ?", (rid,))
    con.executemany("insert or ignore into album_tracks values (?,?,?,?,?,?)",
                    [(rid, i, t["id"], t.get("title") or "", t.get("artist") or "", float(t.get("duration") or 0))
                     for i, t in enumerate(tracks)])


def _picks(con, rid, nd_user=None):
    """Track ids chosen in an ask that is still open: one person's, or everybody's."""
    q, a = "select track_id from album_songs where album_id = ? and chosen = 1", [rid]
    if nd_user:
        q, a = q + " and nd_user = ?", a + [nd_user]
    return {r[0] for r in con.execute(q, a)}


def _covered(con, rid, songs):
    """Whether the asks already OKed on this album (not fetched yet) include these songs (None = all of them)."""
    for w in con.execute("select nd_user from wants where request_id = ? and listed = 0", (rid,)).fetchall():
        if not _picks(con, rid, w[0]):
            return True                              # somebody's whole album
    return songs is not None and set(songs) <= _picks(con, rid)


def submit_album(user, album, now=None, con=None, cfg=None, songs=None, tracks=None):
    """File one album request ({"ext_id": release group id, "artist", "title"} from albums.search). -> (ok, {"message",
    "state", "id"}). Same roles and limits as a song; it uses the day's "album or top 10" request (bulk_per_day).
    tracks: its song list (albums.tracks), when the page has read it. songs: the ids of the chosen ones, None for the
    whole album. Songs added while the person's own request still waits for an admin join it and cost nothing more."""
    cfg = cfg or S.requests()
    now = now or time.time()
    own = con is None
    con = con or connect()
    try:
        with _LOCK:
            if not cfg["enabled"]:
                return False, {"message": "Requests are switched off on this server."}
            r = role(user, cfg)
            if cfg["who"] == "off" and r != "admin":
                return False, {"message": "Only admins can request music on this server."}
            if not user.get("uid"):
                return False, {"message": "Your login isn't set up as a Sonomill listener yet. Ask the admin to add you."}
            if user["username"] in cfg["banned"]:
                return False, {"message": "Requests are turned off for your account. Ask the admin if that's a mistake."}
            if not re.match(r"^[0-9a-f-]{36}$", str(album.get("ext_id") or "")):
                return False, {"message": "That album can't be requested."}
            if songs is not None:
                known = [t["id"] for t in tracks or []]
                songs = [t for t in known if t in set(songs)]
                if not songs:
                    return False, {"message": "Choose at least one song."}
                if len(songs) == len(known):
                    songs = None
            key = "mb:" + album["ext_id"]
            row = con.execute("select * from requests where key = ?", (key,)).fetchone()
            want = row and con.execute("select * from wants where request_id = ? and nd_user = ?", (row["id"], user["id"])).fetchone()
            adding = bool(want and not want["listed"] and row["state"] == "waiting")
            q = quota_left(con, user, now, cfg)
            if q["bulk"] is not None and q["bulk"] <= 0 and not adding:
                return False, {"message": "You've used today's album or top 10 request. Try again tomorrow."}
            if _blocked("%s %s" % (album.get("artist"), album.get("title")), cfg["blocked_terms"]):
                return False, {"message": "The admin has blocked requests like this one."}
            hold = needs_approval(user, "albumreq", cfg)
            new_state = "waiting" if hold else "queued"
            if row and (row["state"] == "downloading" or (row["state"] == "queued" and hold and not _covered(con, row["id"], songs))):
                return False, {"message": "Songs from this album are being looked up right now. Ask again in a few minutes."}
            if row is None:
                cur = con.execute("insert into requests (key, source, ext_id, url, artist, title, duration, state, created, "
                                  "updated) values (?,?,?,?,?,?,?,?,?,?)",
                                  (key, "mb", album["ext_id"], "", album.get("artist") or "", album.get("title") or "", 0,
                                   new_state, now, now))
                rid, state = cur.lastrowid, new_state
            else:
                rid, state = row["id"], row["state"]
                if state in ("failed", "denied", "ready") or (state == "waiting" and not hold):
                    state = new_state             # an album asked for again (or by someone new) is read again
                    con.execute("update requests set state = ?, reason = '', updated = ? where id = ?", (state, now, rid))
            if tracks:
                _save_tracks(con, rid, tracks)
            open_ask = want and not want["listed"] and row["state"] in ("waiting", "queued")
            whole_already = open_ask and not _picks(con, rid, user["id"])
            if not open_ask:                         # what a denied ask had ticked doesn't come along
                con.execute("update album_songs set chosen = 0 where album_id = ? and nd_user = ?", (rid, user["id"]))
            if not want:
                con.execute("insert into wants (request_id, nd_user, username, uid, kind, created) values (?,?,?,?,?,?)",
                            (rid, user["id"], user["username"], user["uid"], "albumreq", now))
            elif want["listed"]:                     # an earlier ask is finished: this is a new one
                con.execute("update wants set listed = 0, created = ? where request_id = ? and nd_user = ?", (now, rid, user["id"]))
            if songs is None:
                con.execute("update album_songs set chosen = 0 where album_id = ? and nd_user = ?", (rid, user["id"]))
            elif not whole_already:
                con.executemany("insert into album_songs (album_id, nd_user, track_id, chosen) values (?,?,?,1) "
                                "on conflict (album_id, nd_user, track_id) do update set chosen = 1",
                                [(rid, user["id"], t) for t in songs])
            what = "Album" if songs is None else "1 song" if len(songs) == 1 else "%d songs" % len(songs)
            _log(con, user["username"], "album" if adding else "bulk", "album %s - %s (%s)%s -> %s" % (
                album.get("artist"), album.get("title"), key, "" if songs is None else ", " + what, state))
            con.commit()
            msg = {"waiting": what + " requested. An admin needs to OK %s first." % ("it" if songs is None or len(songs) == 1 else "them"),
                   "queued": what + (" requested. Its songs are being looked up and will arrive one at a time." if songs is None else
                                     " requested. Coming to your Requested playlist soon." if len(songs) == 1 else
                                     " requested. They arrive one at a time in your Requested playlist.")}.get(state, what + " requested.")
            return True, {"message": msg, "state": state, "id": rid}
    finally:
        if own:
            con.close()


def expand_album(row, wants, request_release=None, log=print, release_tracks=None):
    """The worker's step for an approved album: file its songs (or the ones each person chose) as each asker's requests,
    and remember which request each song became. -> (ok, summary)."""
    if request_release is None:
        from sonomill.ops import release_get
        request_release, release_tracks = release_get.request_release, release_tracks or release_get.release_tracks
    tracks = release_tracks(row["ext_id"]) if release_tracks else []
    if tracks is None:
        return None, "MusicBrainz didn't answer."
    done, msgs = 0, []
    con = connect()
    try:
        if tracks:
            with _LOCK:
                _save_tracks(con, row["id"], tracks)
                con.commit()
        for w in wants:
            if w["listed"]:                          # their ask was finished before somebody else asked
                continue
            user = {"id": w["nd_user"], "username": w["username"], "uid": w["uid"], "is_admin": False}
            chosen, got = sorted(_picks(con, row["id"], w["nd_user"])), {}

            def file_song(u, it):
                ok, ans = submit(u, it, kind="album")
                if ok and it.get("track"):
                    got[it["track"]] = ans["id"]
                return ok, ans
            res = request_release(row["ext_id"], submit=file_song, user=user, log=log, only=chosen or None)
            if "tracks" not in res:                  # MusicBrainz didn't answer: try again later
                return None, res.get("msg") or "MusicBrainz didn't answer."
            done += res.get("requested") or 0
            msgs.append(res.get("msg") or "")
            with _LOCK:
                con.executemany("insert into album_songs (album_id, nd_user, track_id, request_id) values (?,?,?,?) "
                                "on conflict (album_id, nd_user, track_id) do update set request_id = "
                                "case when excluded.request_id then excluded.request_id else request_id end",
                                [(row["id"], w["nd_user"], t, got.get(t, 0)) for t in chosen or [x["id"] for x in tracks] or list(got)])
                con.commit()
    finally:
        con.close()
    return (done > 0), (msgs[0] if msgs else "")


EXPANDERS = {"mb": expand_album}


def album_songs(con, rid, nd_user):
    """What one person asked of an album, song by song -> (state, note, [{"title", "artist", "duration", "state", "reason"}]).
    The state is theirs, not the album row's: somebody else may have asked for the same album since. A song's state is ""
    when it isn't known (asked before 29 Dec 2026) and "missing" when nothing turned up for it."""
    row = con.execute("select r.*, w.listed from requests r join wants w on w.request_id = r.id where r.id = ? and w.nd_user = ?",
                      (rid, nd_user)).fetchone()
    tracks = con.execute("select t.track_id, t.title, t.artist, t.duration, s.track_id as asked, s.chosen, r.state, r.reason from album_tracks t "
                         "left join album_songs s on s.album_id = t.album_id and s.track_id = t.track_id and s.nd_user = ? "
                         "left join requests r on r.id = s.request_id where t.album_id = ? order by t.pos", (nd_user, rid)).fetchall()
    settled, some, known = bool(row["listed"]), bool(_picks(con, rid, nd_user)), any(t["asked"] for t in tracks)
    out = []
    for t in tracks:
        if not t["asked"] and (some or (settled and known)):
            continue
        pending = not settled and (t["chosen"] or not some) and t["state"] not in ("ready",) + OPEN
        out.append({"id": t["track_id"], "title": t["title"], "artist": "" if _fold(t["artist"]) == _fold(row["artist"]) else t["artist"],
                    "duration": t["duration"], "state": row["state"] if pending else t["state"] or ("missing" if known else ""),
                    "reason": "" if pending else t["reason"] or ""})
    n, of, states = len(out), len(tracks), [s["state"] for s in out]
    if not settled:
        note = ("%d of %d songs" % (n, of)) if some and tracks else "whole album" + (", %d songs" % of if of > 1 else "")
        return row["state"], note, out
    if not known:                                    # finished before its songs were remembered
        return ("failed" if row["state"] == "failed" else "ready"), "whole album", out
    ready, gone = states.count("ready"), sum(1 for s in states if s in ("missing", "failed", "denied"))
    songs = lambda k: "%d song%s" % (k, "" if k == 1 else "s")
    note = songs(n) if ready == n or gone == n else songs(ready) if ready + gone == n else "%d of %s ready" % (ready, songs(n))
    if 0 < gone < n:
        note += ", %d not found" % gone
    return next((s for s in ("downloading", "queued", "waiting", "ready") if s in states), "failed"), note, out


def asked_songs(user, ext_id, con=None):
    """{track id: state} for the songs of this album the person has on the way already."""
    own = con is None
    con = con or connect()
    try:
        row = con.execute("select r.id from requests r join wants w on w.request_id = r.id where r.key = ? and w.nd_user = ?",
                          ("mb:" + ext_id, user["id"])).fetchone()
        return {s["id"]: s["state"] for s in album_songs(con, row["id"], user["id"])[2] if s["state"] in OPEN} if row else {}
    finally:
        if own:
            con.close()


def album_view(user, rid, tracks_of=None, con=None):
    """One album under "On the way", opened: its songs and how far each one is. The song list is read from MusicBrainz the
    first time when nobody looked at it before asking. None when the person didn't ask for this album."""
    own = con is None
    con = con or connect()
    try:
        row = con.execute("select r.id, r.ext_id from requests r join wants w on w.request_id = r.id where r.id = ? and w.nd_user = ? "
                          "and r.source = 'mb'", (rid, user["id"])).fetchone()
        if not row:
            return None
        if not con.execute("select 1 from album_tracks where album_id = ?", (rid,)).fetchone():
            if tracks_of is None:
                from sonoweb import albums
                tracks_of = albums.tracks
            found = tracks_of(row["ext_id"])
            with _LOCK:
                _save_tracks(con, rid, found)
                con.commit()
        state, note, songs = album_songs(con, rid, user["id"])
        return {"state": state, "note": note, "songs": songs}
    finally:
        if own:
            con.close()


def _asked_for(con, rid, state):
    """The admin's line under an album: who wants which songs. Only the open asks while it waits or is in the queue."""
    people = con.execute("select nd_user, username, listed from wants where request_id = ? order by created", (rid,)).fetchall()
    people = [w for w in people if not w["listed"]] or people if state in OPEN else people
    names = {r[0]: r[1] for r in con.execute("select track_id, title from album_tracks where album_id = ? order by pos", (rid,))}
    out = []
    for w in people:
        got = _picks(con, rid, w["nd_user"]) or ({r[0] for r in con.execute(
            "select track_id from album_songs where album_id = ? and nd_user = ?", (rid, w["nd_user"]))} if w["listed"] else set())
        titles = [t for k, t in names.items() if k in got]
        text = "whole album" + (", %d songs" % len(names) if len(names) > 1 else "")
        if titles and len(titles) < len(names):
            text = "%d of %d songs: %s%s" % (len(titles), len(names), ", ".join(titles[:12]), " and %d more" % (len(titles) - 12) if len(titles) > 12 else "")
        out.append((w["username"], text))
    if len({t for _, t in out}) <= 1:
        return out[0][1] if out else "whole album"
    return "; ".join("%s: %s" % x for x in out)


def mine(user, con=None, limit=60):
    """The person's "On the way" rows, newest first: [{"id","artist","title","state","reason","kind","created"}]. An album is
    one row with a "note" ("4 of 12 songs ready"); the songs filed from it are inside it (album_view), not rows of their own."""
    own = con is None
    con = con or connect()
    try:
        rows = con.execute("select r.id, r.artist, r.title, r.state, r.reason, r.source, w.kind, w.created, w.listed, r.updated from "
                           "wants w join requests r on r.id = w.request_id where w.nd_user = ? and w.kind != 'radar' and not (w.kind = 'album' "
                           "and exists (select 1 from album_songs s where s.nd_user = w.nd_user and s.request_id = r.id)) order by w.created desc "
                           "limit ?", (user["id"], limit)).fetchall()
        out = [dict(r) for r in rows]
        for r in out:
            listed = r.pop("listed")
            if r["kind"] == "albumreq":
                r["state"], r["note"], _songs = album_songs(con, r["id"], user["id"])
                if listed and r["state"] != "failed":
                    r["reason"] = ""                 # the album's own summary: the note says it better, and may be someone else's
        return out
    finally:
        if own:
            con.close()


def all_requests(con=None, states=None, limit=200):
    own = con is None
    con = con or connect()
    try:
        q = ("select r.*, group_concat(w.username, ', ') as who, min(w.kind) as kind from requests r left join wants w on "
             "w.request_id = r.id where r.decided_by != 'radar'")      # songs that left Release Radar aren't denied requests
        args = []
        if states:
            q += " and r.state in (%s)" % ",".join("?" * len(states))
            args += list(states)
        q += " group by r.id order by r.created desc limit ?"
        out = [dict(r) for r in con.execute(q, args + [limit]).fetchall()]
        for r in out:
            if r["source"] in EXPANDERS:
                r["songs"] = _asked_for(con, r["id"], r["state"])
        return out
    finally:
        if own:
            con.close()


def decide(admin_user, rid, approve, reason="", con=None):
    own = con is None
    con = con or connect()
    try:
        with _LOCK:
            row = con.execute("select * from requests where id = ?", (rid,)).fetchone()
            if not row:
                return False, "No such request."
            if row["state"] != "waiting":
                return False, "That request isn't waiting for approval any more (%s)." % row["state"]
            st = "queued" if approve else "denied"
            con.execute("update requests set state = ?, reason = ?, decided_by = ?, updated = ? where id = ?",
                        (st, "" if approve else (reason or "Not approved by the admin."), admin_user["username"],
                         time.time(), rid))
            _log(con, admin_user["username"], "approve" if approve else "deny", "%s - %s" % (row["artist"], row["title"]))
            con.commit()
            return True, "Approved." if approve else "Denied."
    finally:
        if own:
            con.close()


def log_rows(con=None, limit=100):
    own = con is None
    con = con or connect()
    try:
        return [dict(r) for r in con.execute("select * from log order by t desc limit ?", (limit,)).fetchall()]
    finally:
        if own:
            con.close()


def storage_used(con):
    return int(con.execute("select coalesce(sum(bytes), 0) from requests where state = 'ready'").fetchone()[0])


def status(con=None):
    own = con is None
    con = con or connect()
    try:
        cfg = S.requests()
        counts = {s: 0 for s in STATES}
        for st, n in con.execute("select state, count(*) from requests where decided_by != 'radar' group by state"):
            counts[st] = n
        used = storage_used(con)
        cap = cfg["storage_cap_gb"] * 1e9
        hour = con.execute("select count(*) from requests where started >= ?", (time.time() - 3600,)).fetchone()[0]
        return {"counts": counts, "storage_bytes": used, "storage_cap_bytes": int(cap),
                "storage_share": round(used / cap, 3) if cap else 0, "last_hour": hour,
                "per_hour_server": cfg["per_hour_server"]}
    finally:
        if own:
            con.close()


# ------------------------------------------------------------------------------------------------------ the worker
def _owner_in(wants):
    return any(w["uid"] == "u1" for w in wants)


def album_for(con, rid):
    """{"title", "artist", "track"} of the album a song was asked for from, None for a song asked for by itself. The downloaded
    file only knows its video, so without this each song of an album got its own title as the album (30 Dec 2026)."""
    r = con.execute("select a.title, a.artist, t.pos from album_songs s join requests a on a.id = s.album_id left join album_tracks t "
                    "on t.album_id = s.album_id and t.track_id = s.track_id where s.request_id = ? and a.title != '' "
                    "order by s.album_id limit 1", (rid,)).fetchone()
    return {"title": r["title"], "artist": r["artist"] or "", "track": 0 if r["pos"] is None else r["pos"] + 1} if r else None


def download_youtube(req, owner, log=print):
    """-> (ok, absolute file path or "", error). An id already on disk is reused as it is, never downloaded twice.
    req["album"]: album_for(), written into a new file's tags."""
    from sonomill.fetch import sources
    vid = req["ext_id"]
    if not sources.ID_RE.match(vid or ""):
        return False, "", "not a YouTube id"
    if owner and (sources.OTHER_STORE / (vid + ".mp3")).exists():
        sources._promote([vid], log=log)            # the owner's library ignores _store: move it into FULL PLAYLIST V2
    for d in sources.STORES:
        p = d / (vid + ".mp3")
        if p.exists():
            return True, str(p), ""
    dest = sources.STORE if owner else sources.OTHER_STORE     # same split as users.store_dir()
    dest.mkdir(parents=True, exist_ok=True)
    lk = sources._lock(vid)
    if lk is None:
        return False, "", "another task is downloading it; will retry"
    try:
        ok, err = sources.YouTubePlaylist("", cookies=False).download(vid, dest, timeout=900, album=req.get("album"))
    finally:
        try:
            lk.unlink()
        except OSError:
            pass
    p = dest / (vid + ".mp3")
    return (True, str(p), "") if ok and p.exists() else (False, "", err or "no file")


def download_soundcloud(req, owner, log=print):
    """Through extsources: probe, preview check, download into the quarantine, tags + MusicBrainz, then move into the
    owner's Sources\\SoundCloud or the shared _store. -> (ok, path, error)."""
    import sonopaths
    from sonomill.fetch import extsources
    cfg = extsources.settings()
    if not cfg.get("soundcloud"):
        return False, "", "SoundCloud is switched off (sources.soundcloud)"
    entries, err = extsources.probe(req["url"], "soundcloud", cfg, limit=1)
    if not entries:
        return False, "", err or "nothing found"
    info = entries[0]
    key = extsources.make_key("soundcloud", info["id"])
    dest_dir = (extsources.promote_root(cfg) / extsources.FOLDER["soundcloud"]) if owner else sonopaths.LIB / "_store"
    for f in dest_dir.glob(key + ".*") if dest_dir.exists() else ():
        if f.suffix.lower() in (".m4a", ".mp3", ".opus", ".ogg", ".flac"):
            return True, str(f), ""
    v = extsources.check_entry("soundcloud", info, cfg)
    if not v["ok"]:
        return False, "", v["why"]
    qdir = extsources.quarantine(cfg)
    qdir.mkdir(parents=True, exist_ok=True)
    path, derr = extsources.download("soundcloud", info, v, qdir, cfg)
    if not path:
        return False, "", derr or "download failed"
    rec = extsources.ingest_file(path, key, "soundcloud", extsources.fields_for("soundcloud", info),
                                 info.get("webpage_url") or req["url"], str(info["id"]), info.get("license") or "",
                                 info.get("duration"), cfg, qdir, log=log, kind=v["kind"], info=info)
    if not rec:
        return False, "", "the file failed the length or tag checks"
    src = qdir / rec["file"]
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / rec["file"]
    if not dest.exists():
        src.replace(dest)
    (qdir / "promoted").mkdir(exist_ok=True)
    rec["promoted"] = int(time.time())
    (qdir / "promoted" / (key + ".source.json")).write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        (qdir / (key + ".source.json")).unlink()
    except OSError:
        pass
    return True, str(dest), ""


def list_file(uid, kind):
    """(list file path, function giving a list entry for a library file)."""
    import sonopaths
    name = LIST_NAME.get(kind, "Requested")
    lib = sonopaths.LIB
    if uid == "u1":
        f = lib / (OWNER_LIST_PREFIX + name + ".m3u8")
        return f, lambda p: Path(p).resolve().relative_to(lib.resolve()).as_posix()
    f = lib / "_playlists" / uid / (name + ".m3u8")
    return f, lambda p: "../../" + Path(p).resolve().relative_to(lib.resolve()).as_posix()


def add_to_list(uid, kind, path):
    """Append one song to the person's list file (no duplicates). -> True when the list changed."""
    f, entry = list_file(uid, kind)
    e = entry(path)
    lines = f.read_text(encoding="utf-8-sig").splitlines() if f.exists() else ["#EXTM3U"]
    lines = [_moved(f, entry, x) for x in lines]
    if e in lines:
        return False
    if kind == "radar":                              # newest on top until the nightly run puts the list in order
        lines[1:1] = [e]
    else:
        lines.append(e)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    replace_retry(tmp, f)
    return True


def _moved(list_path, entry, line):
    """A list line whose song moved between library\\_store and FULL PLAYLIST V2 (sync.ps1 / sources._promote move a song
    once the owner holds it) is pointed at the new place; anything else is kept as it is."""
    s = line.strip()
    if not s or s.startswith("#") or (list_path.parent / s).exists():
        return line
    try:
        from sonomill.fetch import sources
        for d in sources.STORES:
            p = d / Path(s).name
            if p.exists():
                return entry(p)
    except Exception:
        pass
    return line


def publish(uids, log=print):
    """Link new songs into listeners' libraries and hand new list files to their owners (best effort)."""
    try:
        from sonomill.accounts import library as listener_library
        for uid in sorted(set(u for u in uids if u and u != "u1")):
            listener_library.sync(apply=True, only=uid, log=lambda *a: None)
    except Exception as e:
        log("listener library sync failed: %s" % e)


def claim(log=print):
    try:
        from sonomill.accounts import navidrome as nd_admin
        nd_admin.claim(apply=True, log=lambda *a: None)
    except Exception as e:
        log("claim failed: %s" % e)


DOWNLOADERS = {"yt": download_youtube, "sc": download_soundcloud}
_last = {"claim": 0.0, "storage_note": 0.0, "want_claim": False}


def want_claim():
    """Ask the worker to hand new list files to their owners on its next pass (after Navidrome has scanned them)."""
    _last["want_claim"] = True


def work_one(now=None, con=None, downloaders=None, publisher=None, log=print):
    """One worker step. -> what happened ("idle", "busy", "hour-cap", "storage-cap", "ready", "failed")."""
    cfg = S.requests()
    now = now or time.time()
    downloaders = downloaders or DOWNLOADERS
    publisher = publisher or publish
    own = con is None
    con = con or connect()
    try:
        with _LOCK:
            con.execute("update requests set state = 'queued', reason = 'retried after a stuck download', updated = ? "
                        "where state = 'downloading' and started < ?", (now, now - STALE_DOWNLOAD_S))
            if cfg["one_at_a_time"] and con.execute("select 1 from requests where state = 'downloading'").fetchone():
                con.commit()
                return "busy"
            if con.execute("select count(*) from requests where started >= ?", (now - 3600,)).fetchone()[0] >= cfg["per_hour_server"]:
                return "hour-cap"
            if storage_used(con) >= cfg["storage_cap_gb"] * 1e9:
                if now - _last["storage_note"] > 3600:
                    _log(con, "", "storage-cap", "requests paused: requested music is over %.0f GB" % cfg["storage_cap_gb"])
                    con.commit()
                    _last["storage_note"] = now
                return "storage-cap"
            row = con.execute("select * from requests where state = 'queued' order by created limit 1").fetchone()
            if not row:
                return "idle"
            con.execute("update requests set state = 'downloading', started = ?, updated = ? where id = ?", (now, now, row["id"]))
            con.commit()
        wants = [dict(w) for w in con.execute("select * from wants where request_id = ?", (row["id"],))]
        if row["source"] in EXPANDERS:               # roadmap 40b: an approved album becomes song requests
            return _expand(con, row, wants, log)
        owner = _owner_in(wants)
        fn = downloaders.get(row["source"])
        try:
            ok, path, err = fn(dict(row, album=album_for(con, row["id"])), owner, log) if fn else (False, "", "unknown source")
        except Exception as e:                       # never let one bad song stop the worker
            ok, path, err = False, "", "%s: %s" % (type(e).__name__, e)
        with _LOCK:
            if not ok:
                con.execute("update requests set state = 'failed', reason = ?, updated = ? where id = ?",
                            (_plain_error(err), time.time(), row["id"]))
                _log(con, "", "failed", "%s - %s: %s" % (row["artist"], row["title"], err))
                con.commit()
                return "failed"
            size = os.path.getsize(path) if os.path.exists(path) else 0
            con.execute("update requests set state = 'ready', file = ?, bytes = ?, updated = ?, reason = '' where id = ?",
                        (path, size, time.time(), row["id"]))
            uids = []
            for w in wants:
                try:
                    add_to_list(w["uid"], w["kind"], path)
                    con.execute("update wants set listed = 1 where request_id = ? and nd_user = ?", (row["id"], w["nd_user"]))
                    uids.append(w["uid"])
                except Exception as e:
                    log("list for %s: %s" % (w["uid"], e))
            _log(con, "", "ready", "%s - %s" % (row["artist"], row["title"]))
            con.commit()
        if any(w["kind"] == "radar" for w in wants):
            want_claim()                             # its list may be new, and these songs wait for no heart
        publisher(uids, log=log)
        return "ready"
    finally:
        if own:
            con.close()


def _expand(con, row, wants, log):
    try:
        ok, msg = EXPANDERS[row["source"]](dict(row), wants, log=log)
    except Exception as e:
        ok, msg = False, "%s: %s" % (type(e).__name__, e)
    with _LOCK:
        if ok is None:                               # nothing known yet: back in the queue, tried again in an hour
            con.execute("update requests set state = 'queued', reason = ?, updated = ?, created = ? where id = ?",
                        (msg[:200], time.time(), time.time() + 3600, row["id"]))
            con.commit()
            return "busy"
        state = "ready" if ok else "failed"
        con.execute("update requests set state = ?, reason = ?, updated = ? where id = ?", (state, msg[:300], time.time(), row["id"]))
        con.execute("update wants set listed = 1 where request_id = ?", (row["id"],))   # its songs are listed one by one
        con.execute("update album_songs set chosen = 0 where album_id = ?", (row["id"],))
        _log(con, "", "album" if ok else "failed", "%s - %s: %s" % (row["artist"], row["title"], msg))
        con.commit()
    return state


def deliver_late(con=None, publisher=None, log=print):
    """Songs that were already ready when someone else asked: add them to that person's list too."""
    publisher = publisher or publish
    own = con is None
    con = con or connect()
    try:
        rows = con.execute("select w.*, r.file from wants w join requests r on r.id = w.request_id where r.state = 'ready' "
                           "and w.listed = 0 and r.source not in (%s)" % ",".join("?" * len(EXPANDERS)),
                           list(EXPANDERS)).fetchall()
        uids = []
        for w in rows:
            try:
                add_to_list(w["uid"], w["kind"], w["file"])
                con.execute("update wants set listed = 1 where request_id = ? and nd_user = ?", (w["request_id"], w["nd_user"]))
                uids.append(w["uid"])
            except Exception as e:
                log("late list for %s: %s" % (w["uid"], e))
        con.commit()
        if uids:
            publisher(uids, log=log)
        return len(uids)
    finally:
        if own:
            con.close()


def _plain_error(err):
    e = (err or "").lower()
    if "private" in e or "unavailable" in e or "removed" in e:
        return "The video isn't available any more."
    if "not a bot" in e or "asked this connection to sign in" in e:      # 22 Dec 2026: about the server, not this song
        return "YouTube isn't letting the server download right now. Request it again later."
    if "sign in" in e or "age" in e:
        return "YouTube wants a signed-in account for this one."
    if "preview" in e or "go+" in e or "locked" in e:
        return "Only a short preview is available on SoundCloud."
    if "timeout" in e:
        return "The download took too long. You can request it again."
    return (err or "Download failed.")[:160]


def to_star(user, con=None):
    """[(request id, file)] ready for this user but not starred yet."""
    own = con is None
    con = con or connect()
    try:
        return [(r[0], r[1]) for r in con.execute("select r.id, r.file from wants w join requests r on r.id = w.request_id "
                                                  "where w.nd_user = ? and r.state = 'ready' and w.starred = 0 and w.listed = 1",
                                                  (user["id"],))]
    finally:
        if own:
            con.close()


def mark_starred(user, rids, con=None):
    own = con is None
    con = con or connect()
    try:
        con.executemany("update wants set starred = 1 where request_id = ? and nd_user = ?", [(r, user["id"]) for r in rids])
        con.commit()
    finally:
        if own:
            con.close()


def worker_loop(stop=None, log=print):
    """Runs until stop (a threading.Event) is set. Claims new list files for their owners at most every 2 minutes."""
    while not (stop and stop.is_set()):
        try:
            if not S.requests()["enabled"]:
                time.sleep(30); continue
            what = work_one(log=log)
            deliver_late(log=log)
            if time.time() - _last["claim"] > 120:
                con = connect()
                try:
                    pending = con.execute("select count(*) from wants where listed = 1 and starred = 0").fetchone()[0]
                finally:
                    con.close()
                if pending or _last["want_claim"]:
                    claim(log=log)
                    _last["want_claim"] = False
                _last["claim"] = time.time()
            if what in ("ready", "failed"):
                continue
        except Exception as e:
            log("request worker: %s: %s" % (type(e).__name__, e))
        (stop.wait if stop else time.sleep)(S.requests()["worker_poll_s"])


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m sonoweb.reqqueue")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    w = sub.add_parser("work")
    w.add_argument("--once", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        st = status()
        print(json.dumps(st, indent=1))
        for r in log_rows(limit=20):
            print(time.strftime("%d %b %H:%M", time.localtime(r["t"])), r["username"] or "-", r["action"], r["detail"])
        return 0
    if a.once:
        print(work_one())
        return 0
    worker_loop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
