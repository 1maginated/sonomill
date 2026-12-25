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
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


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
    hay = _fold("%s %s" % (item.get("artist"), item.get("title")))
    for term in cfg["blocked_terms"]:
        if _fold(term) and re.search(r"\b%s\b" % re.escape(_fold(term)), hay):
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


def submit_album(user, album, now=None, con=None, cfg=None):
    """File one album request ({"ext_id": release group id, "artist", "title"} from albums.search). -> (ok, {"message",
    "state", "id"}). Same roles and limits as a song; it uses the day's "album or top 10" request (bulk_per_day)."""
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
            q = quota_left(con, user, now, cfg)
            if q["bulk"] is not None and q["bulk"] <= 0:
                return False, {"message": "You've used today's album or top 10 request. Try again tomorrow."}
            hay = _fold("%s %s" % (album.get("artist"), album.get("title")))
            for term in cfg["blocked_terms"]:
                if _fold(term) and re.search(r"\b%s\b" % re.escape(_fold(term)), hay):
                    return False, {"message": "The admin has blocked requests like this one."}
            key = "mb:" + album["ext_id"]
            row = con.execute("select * from requests where key = ?", (key,)).fetchone()
            hold = needs_approval(user, "albumreq", cfg)
            new_state = "waiting" if hold else "queued"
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
            if not con.execute("select 1 from wants where request_id = ? and nd_user = ?", (rid, user["id"])).fetchone():
                con.execute("insert into wants (request_id, nd_user, username, uid, kind, created) values (?,?,?,?,?,?)",
                            (rid, user["id"], user["username"], user["uid"], "albumreq", now))
            _log(con, user["username"], "bulk", "album %s - %s (%s) -> %s" % (album.get("artist"), album.get("title"), key, state))
            con.commit()
            msg = {"waiting": "Album requested. An admin needs to OK it first.",
                   "queued": "Album requested. Its songs are being looked up and will arrive one at a time."}.get(
                state, "Album requested.")
            return True, {"message": msg, "state": state, "id": rid}
    finally:
        if own:
            con.close()


def expand_album(row, wants, request_release=None, log=print):
    """The worker's step for an approved album: file its songs as each asker's requests. -> (ok, summary)."""
    if request_release is None:
        from sonomill.ops import release_get
        request_release = release_get.request_release
    done, msgs = 0, []
    for w in wants:
        user = {"id": w["nd_user"], "username": w["username"], "uid": w["uid"], "is_admin": False}
        res = request_release(row["ext_id"], submit=lambda u, it: submit(u, it, kind="album"), user=user, log=log)
        if "tracks" not in res:                      # MusicBrainz didn't answer: try again later
            return None, res.get("msg") or "MusicBrainz didn't answer."
        done += res.get("requested") or 0
        msgs.append(res.get("msg") or "")
    return (done > 0), (msgs[0] if msgs else "")


EXPANDERS = {"mb": expand_album}


def mine(user, con=None, limit=60):
    """The person's "On the way" rows, newest first: [{"id","artist","title","state","reason","kind","created"}]."""
    own = con is None
    con = con or connect()
    try:
        rows = con.execute("select r.id, r.artist, r.title, r.state, r.reason, r.source, w.kind, w.created, r.updated from "
                           "wants w join requests r on r.id = w.request_id where w.nd_user = ? and w.kind != 'radar' order by w.created desc "
                           "limit ?", (user["id"], limit)).fetchall()
        return [dict(r) for r in rows]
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
        return [dict(r) for r in con.execute(q, args + [limit]).fetchall()]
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


def download_youtube(req, owner, log=print):
    """-> (ok, absolute file path or "", error). An id already on disk is reused, never downloaded twice."""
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
        ok, err = sources.YouTubePlaylist("", cookies=False).download(vid, dest, timeout=900)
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
            ok, path, err = fn(dict(row), owner, log) if fn else (False, "", "unknown source")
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
