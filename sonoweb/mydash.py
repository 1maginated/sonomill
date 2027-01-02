r"""sonoweb/mydash.py (30 Nov 2026, roadmap #17): the listener's own dashboard on the listener page ("Home" tab).

A per-user version of the owner's dashboard: listening stats (Navidrome plays plus matched browser plays), plays per day and
per hour, top genres and artists, the taste profile (what is rising, "New in your rotation"), their mixes and Discovery
picks, their source playlists (YouTube, SoundCloud, Bandcamp) with sync status, their preferences and their requests.

Isolation rule: every function here takes the uid (and the Navidrome user) from the signed-in session, never from the
request, and reads only that user's files: users.state_dir(uid) for the digest, taste profile and Discovery, the
membership files of their own sources, and their own Navidrome playlists (getPlaylists returns other people's public
playlists too, so the list is filtered on owner). Playlist links are never sent back to the browser; the listener sees
only the platform, the name and whether a link is saved. 30 Nov 2026: every source can be added and removed here, the
owner's main and Gym too (sync.ps1 reads users.json through sources.py owner-roles and stops reading a removed one), and
every add or remove is asked first (dry=True returns the question without writing).

Same files the owner's dashboard reads (panels/listening.py, panels/listeners.py), shaped the same way, so both stay in
step. Every section is built on its own: a broken file shows "unavailable" for that card, not a blank page.
"""
import json
import re
import threading
import time
import urllib.parse
from concurrent import futures
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

from sonoweb import settings as S
from sonomill.core.durable import replace_retry

PLATFORMS = {
    "youtube": ("YouTube", re.compile(r"^https://(www\.|m\.|music\.)?youtube\.com/playlist\?list=[A-Za-z0-9_-]{10,64}(&[A-Za-z0-9_=&-]*)?$"),
                "a YouTube playlist link like https://www.youtube.com/playlist?list=..."),
    "soundcloud": ("SoundCloud", re.compile(r"^https://(www\.|m\.)?soundcloud\.com/[A-Za-z0-9_-]{1,80}/(sets/[A-Za-z0-9_-]{1,120}|likes)/?$"),
                   "a SoundCloud playlist link like https://soundcloud.com/artist/sets/name"),
    "bandcamp": ("Bandcamp", re.compile(r"^https://[a-z0-9-]{1,63}\.bandcamp\.com/(album|track)/[A-Za-z0-9_-]{1,120}/?$"),
                 "a Bandcamp album link like https://artist.bandcamp.com/album/name"),
    # 18 Dec 2026 (roadmap item 52): only the track list is read; each song is found on YouTube Music
    "deezer": ("Deezer", re.compile(r"^https://(www\.)?deezer\.com/([a-z]{2}(-[a-z]{2})?/)?playlist/\d{1,15}/?(\?[A-Za-z0-9_=&.-]*)?$"),
               "a public Deezer playlist link like https://www.deezer.com/playlist/1234567890"),
}
# 23 Dec 2026 (roadmap item 52 step 2): Spotify is a choice in the form, not a platform. Spotify lets no free app read a
# playlist, so the listener has a transfer service copy it to YouTube Music and adds the copy; it is stored and read as a
# YouTube playlist, with "via": "spotify" so the card can say where it really comes from.
VIA = {"spotify": ("Spotify (through YouTube)", "Spotify, through YouTube")}
POOLS = ("default", "shared", "own")
TEMPO_CHOICES = ("default", "mixed", "fewer", "none")   # 9 Dec 2026 (roadmap item 15): Slowed / Sped Up songs in my mixes
VIDEO_CHOICES = ("never", "list", "mixed")              # 18 Dec 2026 (roadmap 48i step 2): long YouTube mixes (mixlist.py)
PREFS_FILE = "listener-prefs.json"


def _users():
    from sonomill.core import users
    return users


def _read_json(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def _state(uid):
    return Path(str(_users().state_dir(uid)))


def _today():
    """Today in the install's time zone (config "timezone"), the same zone digest.py counts plays per day in."""
    import sonopaths
    return datetime.now(sonopaths.TZ).date()


def _age(p):
    try:
        return max(0, int(time.time() - Path(p).stat().st_mtime))
    except OSError:
        return None


# ------------------------------------------------------------------------------------------------------------ stats
def stats(uid, today=None):
    """Listening stats from the user's own nightly digest (digest.json in their state folder)."""
    f = _state(uid) / "digest.json"
    d = _read_json(f)
    if not isinstance(d, dict):
        return {"ready": False, "note": "Your first listening summary is made overnight, after you've played a few songs."}
    h, lib, sk = d.get("history") or {}, d.get("library") or {}, d.get("skips") or {}
    byday = {str(k): int(v or 0) for k, v in (h.get("plays_by_day") or {}).items()}
    today = today or _today()
    days = [(today - timedelta(days=i)).isoformat() for i in range(29, -1, -1)]
    plays, browser = int(h.get("plays") or 0), int(h.get("plays_browser") or 0)
    # songs without a genre or an artist have no row of their own ("(no genre)", "(unknown)": digest.py's names for them)
    gl = sorted((g for g in (d.get("genres") or {}).get("genres") or [] if g.get("genre") != "(no genre)"), key=lambda g: -(g.get("plays") or 0))[:8]
    arts = [a for a in (d.get("artists") or {}).get("top") or [] if a.get("artist") not in ("(unknown)", "[Unknown Artist]")][:8]
    by_hour = [int(x or 0) for x in (h.get("by_hour") or [])][:24]
    return {
        "ready": plays > 0,
        "age_s": _age(f),
        "plays": plays, "plays_browser": browser, "plays_navidrome": int(h.get("plays_navidrome", plays - browser) or 0),
        "first": h.get("first"), "last": h.get("last"),
        "distinct": h.get("distinct_songs"), "active_days": h.get("active_days"),
        "last7": sum(byday.get((today - timedelta(days=i)).isoformat(), 0) for i in range(7)),
        "per_active_day": h.get("plays_per_active_day"),
        "skip_rate": sk.get("skip_rate"), "skipped": sk.get("skipped"), "starts": sk.get("starts"),
        "library_songs": lib.get("songs"), "never_played": lib.get("never_played"),
        "days": [[k, byday.get(k, 0)] for k in days],
        "by_hour": by_hour + [0] * (24 - len(by_hour)) if by_hour else [],
        "genres": [{"genre": g.get("genre"), "plays": g.get("plays") or 0, "lift": g.get("lift")} for g in gl if g.get("genre")],
        "artists": [{"artist": a.get("artist"), "plays": a.get("plays") or 0, "songs": a.get("songs_played") or 0}
                    for a in arts if a.get("artist")],
        # 10 Dec 2026 (ideas from navidrome-stat): streaks, the weekday x hour grid and this month against last month
        "streak": _streak(h, byday, today),
        "week_hours": _grid(h.get("by_weekday_hour")),
        "review": _review(d.get("review"), today),
    }


def _streak(h, byday, today):
    """Current and longest run of days with a play. The digest is made overnight, so a play today (counted in plays_by_day
    only after the next run) is not known; the current run is checked back from yesterday when today has none."""
    if h.get("streak_longest") is None:
        return None
    cur, d = 0, today if byday.get(today.isoformat()) else today - timedelta(days=1)
    while byday.get(d.isoformat()):
        cur += 1
        d -= timedelta(days=1)
    return {"current": cur, "longest": int(h.get("streak_longest") or 0), "longest_end": h.get("streak_longest_end")}


def _grid(g):
    if not isinstance(g, list) or len(g) != 7 or not all(isinstance(r, list) and len(r) == 24 for r in g):
        return None
    return [[int(x or 0) for x in r] for r in g]


def _review(r, today):
    """This month against last month, from the digest. Dropped when it is for an earlier month (no run since the 1st)."""
    if not isinstance(r, dict) or r.get("month") != today.strftime("%Y-%m"):
        return None
    keep = ("month", "prev_month", "day", "plays", "prev_plays", "minutes", "prev_minutes", "new_songs", "comebacks")
    out = {k: r.get(k) for k in keep}
    out["new_top"] = [{"title": x.get("title"), "artist": x.get("artist"), "plays": x.get("plays")} for x in (r.get("new_top") or [])[:5]]
    out["comeback_top"] = [{"title": x.get("title"), "artist": x.get("artist")} for x in (r.get("comeback_top") or [])[:5]]
    c = r.get("climber")
    out["climber"] = {"artist": c.get("artist"), "plays": c.get("plays"), "before": c.get("before")} if isinstance(c, dict) else None
    return out


def numbers(uid):
    """30 Nov 2026: the headline numbers, from the same helper the admin Listeners page uses (C:\\navidrome\\listenstats.py),
    so both pages agree: Navidrome plays for 7 days, 14 days and all time, library songs, and source songs on disk."""
    from sonomill.listening import listenstats
    out = listenstats.numbers(uid, srcmod=_srcmod(), wait=False)   # 21 Dec 2026 (69): never wait on a database copy
    try:                                                # 25 Dec 2026 (83c): only on this listener's own page, never on the admin's
        from sonomill.listening import elsewhere
        from sonoweb import settings as S
        week = elsewhere.week(uid, cfg=S.dash())
    except Exception as e:                              # the count from their music apps stands on its own
        print("plays from elsewhere not counted for %s (%s: %s)" % (uid, type(e).__name__, e))
        week = None
    return dict(out, elsewhere=week) if week else out


# ------------------------------------------------------------------------------------------------------------ taste
def taste(uid):
    """The taste layer's view of this listener: genre weights and sound groups, with what is rising now."""
    f = _state(uid) / "taste-profile.json"
    t = _read_json(f)
    if not isinstance(t, dict) or not t.get("clusters"):
        return {"ready": False, "note": "Your taste profile appears after a few days of listening."}
    tw = sorted((t.get("tag_weights") or {}).items(), key=lambda kv: -float(kv[1] or 0))[:8]
    cl = sorted(t.get("clusters") or [], key=lambda c: -float(c.get("blended") or 0))
    groups = []
    for c in cl[:6]:
        short, long_ = float(c.get("short_share") or 0), float(c.get("long_share") or 0)
        groups.append({"label": c.get("label") or c.get("cluster_id"), "share": round(float(c.get("blended") or 0), 4),
                       "now": round(short, 4), "usual": round(long_, 4),
                       "trend": "rising" if short - long_ > 0.05 else ("cooling" if long_ - short > 0.05 else "steady"),
                       "songs": c.get("n_tracks")})
    rotation = [c.get("label") or c.get("cluster_id") for c in cl if c.get("is_burst") or c.get("rotation_slot")]
    src = t.get("sources") or {}
    return {"ready": True, "age_s": _age(f),
            "genres": [{"genre": k, "weight": round(float(v or 0), 4)} for k, v in tw],
            "groups": groups, "rotation": rotation[:3],
            "evidence": {"plays": src.get("scrobbles"), "browser": src.get("browser_added"), "likes": src.get("likes"),
                         "skips": (src.get("plugin_skips") or 0) + (src.get("judged_skips") or 0)},
            "mixes": [{"name": m.get("name"), "songs": len(m.get("tracks") or []),
                       "new": sum(1 for x in (m.get("tracks") or []) if isinstance(x, list) and len(x) > 1 and not x[1])}
                      for m in (t.get("mixes") or [])][:8]}


# ------------------------------------------------------------------------------------------------------------ discovery
def discovery(uid):
    """This listener's Discovery songs on trial, newest first, with the days left on each trial and any Keep / Not for me
    they chose (20 Dec 2026, roadmap 68: picks they dropped are listed apart, to take back until the weekly run settles
    them at settles_at), and how past weeks went."""
    u = _users()
    try:
        rec = u.get(uid)
    except KeyError:
        rec = {}
    on = bool((rec.get("features") or {}).get("discovery"))
    budgets = rec.get("budgets") or {}
    per_week = budgets.get("trial_per_week")
    trial_days = int(budgets.get("trial_days") or 14)
    d = _state(uid) / "discovery"
    from sonomill.discovery import choices
    st = _read_json(d / "state.json", {}) or {}
    tracks = st.get("tracks") or {}
    chosen = choices.pending(d, tracks)
    now = datetime.now().astimezone()
    said = choices.read(d)
    picks, dropped = [], []
    for vid, t in tracks.items():
        if t.get("status") != "trial" or not t.get("title"):
            continue
        if chosen.get(vid) == "drop":
            dropped.append({"id": vid, "artist": t.get("artist") or "", "title": t["title"], "added": str(said[vid].get("at") or 0),
                            "days_left": choices.days_left(t, now, trial_days), "kept": False, "hidden": True})
            continue
        picks.append({"id": vid, "artist": t.get("artist") or "", "title": t["title"], "added": str(t.get("added") or ""),
                      "days_left": choices.days_left(t, now, trial_days), "kept": chosen.get(vid) == "keep"})
    picks.sort(key=lambda p: p["added"], reverse=True)
    dropped.sort(key=lambda p: float(p["added"]), reverse=True)
    for p in picks + dropped:
        p.pop("added")
    settles = choices.settles_at(now) if dropped or picks else None
    counts = {}
    for t in tracks.values():
        s = str(t.get("status") or "?")
        counts[s] = counts.get(s, 0) + 1
    return {"on": on, "per_week": per_week, "trial_days": trial_days, "picks": picks[:40], "total_picks": len(picks),
            "dropped": dropped[:40], "settles_at": int(settles.timestamp()) if settles else None,
            "age_s": _age(d / "state.json"), "outcomes": {k: v for k, v in counts.items() if k != "replaced"}}


def discovery_choose(uid, vid, choice):
    """Keep / Not for me / take back on one of this listener's own trial songs (choices.choose). -> message."""
    from sonomill.discovery import choices
    return choices.choose(_state(uid) / "discovery", vid, choice)


def discovery_file(uid, vid):
    """The audio file of one of this listener's own trial songs, for Play on the card. Raises ValueError otherwise.
    No path is built from the request: the id must be one of the listener's trial songs in Discovery's state, and the
    file is picked from what is actually in their trial folder (CodeQL py/path-injection, 20 Dec 2026)."""
    from sonomill.discovery import choices
    vid = str(vid or "")
    tracks = (_read_json(_state(uid) / "discovery" / "state.json", {}) or {}).get("tracks") or {}
    t = tracks.get(vid) if choices.YT_ID.match(vid) else None
    if not t or t.get("status") != "trial":
        raise ValueError("That song isn't one of your Discovery picks.")
    folder = Path(str(_users().trial_dir(uid))).resolve()
    try:
        found = {p.stem: p for p in folder.glob("*.mp3") if p.is_file()}
    except OSError:
        found = {}
    f = found.get(vid)
    if f is None or f.resolve().parent != folder:
        raise ValueError("That song hasn't finished downloading yet. Try again later.")
    return str(f)


PLAYED_S = 240              # what counts as a listen, as in Navidrome's own players: half the song, or 4 minutes


def discovery_song(uid, vid):
    """(Navidrome's id, seconds that count as a listen) of a pick in this listener's own library, or None while Navidrome hasn't
    found the file yet."""
    from sonomill.core import ndread
    con = ndread.connect()
    try:
        where, args = ndread.lib_sql("m", uid, con, own_only=True)
        rows = con.execute("select m.id, m.path, m.duration from media_file m where m.missing = 0 and m.path like ? and" + where,
                           ("%" + str(vid) + ".mp3", *args)).fetchall()
    finally:
        con.close()
    rows = [r for r in rows if re.split(r"[\\/]", r[1])[-1] == str(vid) + ".mp3"]          # "_" in an id is a wildcard to LIKE
    return (rows[0][0], min(PLAYED_S, (rows[0][2] or 0) / 2 or PLAYED_S)) if rows else None


# ------------------------------------------------------------------------------------------------------------ mixes
ROTATION_RE = re.compile(r"^New in your rotation", re.I)


def _kind(name):
    n = name.lower()
    if ROTATION_RE.match(name):
        return "rotation"
    if n.startswith("daily mix"):
        return "daily"
    if "discovery" in n or "trial" in n:
        return "discovery"
    if n.startswith("daily - "):     # 15 Dec 2026: daily-mixes.py names its lists "Daily - <genre or mood>", "Daily - Wild Card"
        return "daily"
    if n.startswith("[box]"):
        return "box"
    if n.startswith("sonomill - ") or n in ("starter mix", "new for you", "requested", "release radar"):
        return "sonomill"
    return "other"


def mixes(user, sub):
    """The listener's own Navidrome playlists, through their own login. Other people's public lists are dropped."""
    res = sub.call("getPlaylists.view")
    out = []
    for p in ((res.get("playlists") or {}).get("playlist") or []):
        if str(p.get("owner") or "") != user["username"]:
            continue
        name = str(p.get("name") or "")
        out.append({"id": str(p.get("id") or ""), "name": name, "songs": int(p.get("songCount") or 0), "kind": _kind(name),
                    "changed": str(p.get("changed") or "")[:10], "at": str(p.get("changed") or ""), "cover": p.get("coverArt") or None})
    order = {"rotation": 0, "daily": 1, "discovery": 2, "sonomill": 3, "box": 4, "other": 5}
    out.sort(key=lambda p: (order[p["kind"]], p["name"].lower()))
    return out


PING_IDLE_S = 600            # a browser "playing now" ping with no song length counts as playing for 10 minutes


def _browser(uid):
    """(playing-now ping, newest listen) of this listener's browser (Web Scrobbler through listen_receiver.py), each a
    dict or None. 19 Dec 2026: the Home hero read only Navidrome, so songs played in the browser never showed there."""
    try:
        from sonomill.listening import ytlistens
        if not ytlistens.ENABLED:
            return None, None
        return ytlistens.now_playing(uid), ytlistens.newest_listen(uid)
    except Exception:
        return None, None


def _iso_epoch(v):
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def _named(s):
    """A name as a listener should read it: "" for "[Unknown Album]" and "[Unknown Artist]", Navidrome's names for a missing tag."""
    s = str(s or "")
    return "" if s in ("[Unknown Album]", "[Unknown Artist]") else s


def now(user, sub, browser=None, at=None):
    """8 Dec 2026 (Front room): the Home hero. The song this listener is playing now (Navidrome's getNowPlaying lists every
    user's players, so only their own entry is kept), else the album they played last, else nothing.
    19 Dec 2026: songs played in the browser count too. A browser song that is still playing shows when no player in
    Navidrome is playing; the last browser listen wins over the last album when it is newer (an album with no "played"
    date loses to a browser listen from the last 12 hours). browser: (ping, last listen) for tests; at: the time now."""
    at = time.time() if at is None else at
    res = sub.call("getNowPlaying.view") or {}
    entries = (res.get("nowPlaying") or {}).get("entry") or []
    def on(e):              # 23 Dec 2026: Navidrome keeps a paused song in its list; the admin page's rule: its length + 60 s
        try:
            dur, ago = float(e.get("duration") or 0), float(e.get("minutesAgo") or 0) * 60
        except (TypeError, ValueError):
            return True
        return not dur or ago < dur + 60
    mine = [e for e in entries if str(e.get("username") or "") == user["username"] and on(e)]
    if mine:
        e = min(mine, key=lambda x: int(x.get("minutesAgo") or 0))
        return {"playing": True, "id": e.get("id"), "title": e.get("title") or "", "artist": _named(e.get("artist")),
                "album": _named(e.get("album")), "cover": e.get("coverArt") or None, "duration": int(e.get("duration") or 0), "loved": bool(e.get("starred")),
                "player": e.get("playerName") or "", "minutes_ago": int(e.get("minutesAgo") or 0)}
    ping, last = browser if browser is not None else _browser(user.get("uid"))
    if isinstance(ping, dict) and ping.get("title"):
        try:
            t, dur = float(ping["at"]), float(ping.get("duration_ms") or 0) / 1000.0
        except (KeyError, TypeError, ValueError):
            t = None
        if t is not None and t - 60 <= at < t + ((dur + 60) if dur else PING_IDLE_S):
            return {"playing": True, "id": None, "title": ping["title"], "artist": ping.get("artist") or "", "album": "",
                    "cover": None, "duration": int(dur), "player": "%s in the browser" % (ping.get("music_service") or "YouTube"),
                    "minutes_ago": max(0, int((at - t) // 60))}
    res = sub.call("getAlbumList2.view", type="recent", size=1) or {}
    albums = (res.get("albumList2") or {}).get("album") or []
    album = albums[0] if albums else None
    if isinstance(last, dict) and last.get("title") and isinstance(last.get("listened_at"), (int, float)):
        played = _iso_epoch(album.get("played")) if album else None
        if album is None or (played is not None and last["listened_at"] > played) or \
                (played is None and at - last["listened_at"] < 12 * 3600):
            return {"playing": False, "song": last["title"], "artist": last.get("artist") or "", "cover": None,
                    "where": "in the browser", "at": int(last["listened_at"])}
    if album:
        a = album
        if not _named(a.get("name")) and a.get("id"):       # 25 Dec 2026 (86f): loose files share one nameless album, so name the song
            songs = ((sub.call("getAlbum.view", id=a["id"]) or {}).get("album") or {}).get("song") or []
            s = max((x for x in songs if x.get("title") and _iso_epoch(x.get("played"))), key=lambda x: _iso_epoch(x["played"]), default=None)
            if s:
                return {"playing": False, "song": s["title"], "artist": _named(s.get("artist")), "cover": s.get("coverArt") or None}
        return {"playing": False, "album": a.get("name") or "", "artist": _named(a.get("artist")), "cover": a.get("coverArt") or None,
                "album_id": a.get("id")}
    return {"playing": False}


# ------------------------------------------------------------------------------------------------------------ sources
def _main_name():
    """The owner's main playlist name (config "main_playlist", see sonopaths.MAIN_NAME)."""
    import sonopaths
    return sonopaths.MAIN_NAME


def _srcmod():
    try:
        from sonomill.fetch import sources
        return sources
    except Exception:
        return None


def _by_role(uid, src):
    """The owner's main or Gym on the original server, whose main sync reads those two from its own links; elsewhere every
    playlist is alike (roadmap 73)."""
    sm = _srcmod()
    if uid != _users().OWNER_UID or src.get("role") not in ("main", "gym"):
        return False
    return not sm.managed(uid, src) if sm and hasattr(sm, "managed") else True


def sources(uid):
    """The listener's source playlists with sync status. No links: only whether one is saved."""
    u = _users()
    try:
        rec = u.get(uid)
    except KeyError:
        return []
    sm = _srcmod()
    out = []
    for s in rec.get("sources") or []:
        sid, plat = s.get("id"), s.get("platform") or "youtube"
        m = sm.meta(uid, sid) if sm else {}
        ids = sm.membership(uid, sid) if sm else []
        locked = _by_role(uid, s)                    # read by sync.ps1, removable since 30 Nov 2026
        supported = bool(sm and plat in getattr(sm, "PLATFORMS", {}))
        # 13 Dec 2026 (roadmap item 21, bug 1): one count per card. A listener source uses its accepted count (playable
        # songs, sources.accept); the owner's main and Gym use the main sync's own count file. Never read = None, and
        # the page says so instead of showing 0.
        songs, on_disk = None, None
        if locked:                                   # the owner's main and Gym: the main sync reads them, not sources.py
            oc = (getattr(sm, "owner_counts", None) or (lambda: {}))().get(s.get("role")) if sm else None
            if oc:
                ago = int(time.time() - float(oc.get("read") or 0))
                state = "ok" if ago < 36 * 3600 else "warn"
                songs = int(oc["count"])
                on_disk = oc.get("downloaded") if isinstance(oc.get("downloaded"), int) else None
                text = "Last read %s, %d songs." % (_ago(ago), songs)
            else:
                state, text = "waiting", "Not read yet. The main playlist sync reads it every 8 minutes."
        elif not u.source_url(uid, sid):
            state, text = "bad", "No link saved. Remove it and add it again."
        elif not supported:
            state, text = "waiting", "Saved. %s playlists for listeners are read once the server's %s sync is switched on." % (
                PLATFORMS.get(plat, (plat,))[0], PLATFORMS.get(plat, (plat,))[0])
        elif m.get("accepted"):
            ago = int(time.time() - float(m["accepted"]))
            state = "ok" if ago < 36 * 3600 else "warn"
            songs = int(m["count"]) if isinstance(m.get("count"), int) else len(ids)
            text = "Last read %s, %d songs." % (_ago(ago), songs)
            if ago > PROBLEM_AFTER_S and _problem(sm, m):    # one failed read in between isn't worth a word
                state, text = "warn", text + " " + _problem(sm, m)
        elif _problem(sm, m):                                # 23 Dec 2026: a private playlist used to say "waiting" for good
            state, text = "bad", _problem(sm, m)
        else:
            state, text = "waiting", "Waiting for the first read (every few minutes)."
        if not locked and sm and ids and supported and hasattr(sm, "_on_disk"):
            from sonomill.listening import listenstats
            on_disk = listenstats.on_disk(sm, ids)
        out.append({"id": sid, "platform": plat,
                    "platform_name": VIA[s["via"]][1] if s.get("via") in VIA else PLATFORMS.get(plat, (plat,))[0],
                    "name": s.get("name") or {"main": "Main playlist", "gym": "Gym"}.get(s.get("role"), sid),
                    "role": s.get("role"), "songs": songs, "downloaded": on_disk,
                    "state": state, "text": text, "removable": True, "main_sync": locked})
    from sonoweb import playlistfile
    return playlistfile.label(uid, out, sm)


PROBLEM_AFTER_S = 6 * 3600


def _problem(sm, m):
    """Why the newest read failed, in plain words, or "" (sources.note_problem writes it, an accepted read clears it)."""
    p = m.get("problem")
    if not isinstance(p, dict) or not hasattr(sm, "problem_text"):
        return ""
    return sm.problem_text(p.get("why"))


def _ago(s):
    if s < 120:
        return "just now"
    if s < 7200:
        return "%d min ago" % (s // 60)
    if s < 172800:
        return "%d h ago" % (s // 3600)
    return "%d days ago" % (s // 86400)


def _fresh():
    """Forget users.py's cached copies after a write (its cache keys on file times, which can tie within one tick)."""
    u = _users()
    for c in ("_cache", "_scache"):
        if isinstance(getattr(u, c, None), dict):
            getattr(u, c)["key"] = None
    with _HOME_LOCK:                                 # what Home kept may show the playlist or choice from before the write
        _HOME["gen"] += 1
        _HOME["runs"].clear(); _HOME["kept"].clear()


def _admin():
    import importlib.util
    import sonomill.accounts
    f = Path(sonomill.accounts.__file__).with_name("admin.py")   # in the package: a pipx or Docker home folder has no sonomill/ of its own
    spec = importlib.util.spec_from_file_location("users_admin_sonoweb", f)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _list_id(link):
    m = re.search(r"[?&]list=([A-Za-z0-9_-]+)", link)
    return ("yt:" + m.group(1)) if m else link.rstrip("/").lower()


# 26 Dec 2026 (roadmap 84a): the lists YouTube makes itself. Nobody but their owner can open the first three, whatever they set.
OWN_LISTS = {"WL": "Watch later", "LL": "Liked videos", "LM": "Liked music"}
_CHECKING = threading.BoundedSemaphore(2)       # at most two looks at YouTube at a time, however often somebody presses Add


def youtube_link(link):
    """The playlist's own link for what a phone's Share gives: a song opened inside a playlist (watch?v=...&list=...,
    youtu.be/...?list=...) counts as that playlist. Anything else comes back as it was. ValueError for a list that YouTube
    makes and keeps to its owner."""
    m = re.match(r"^https://((www|m|music)\.)?(youtube\.com/(playlist|watch)|youtu\.be/[A-Za-z0-9_-]{11})\?(\S+)$", link)
    lid = (urllib.parse.parse_qs(m.group(5)).get("list") or [""])[0] if m else ""
    if lid in OWN_LISTS:
        raise ValueError("%s can't be added: YouTube keeps it private. Make a playlist of your own there, set it to Unlisted, "
                         "and add that one." % OWN_LISTS[lid])
    if not re.match(r"^[A-Za-z0-9_-]{10,64}$", lid) or PLATFORMS["youtube"][1].match(link):
        return link
    if lid.startswith("RD") and not lid.startswith("RDCLAK"):          # RDCLAK: a playlist by YouTube Music's editors, the same for everyone
        raise ValueError("That's a mix YouTube makes up as it plays, not a playlist. Save the songs you like to a playlist of "
                         "your own and add that one.")
    return "https://www.youtube.com/playlist?list=" + lid


def _hidden(sm, link):
    """Why YouTube won't show this playlist, or "". Never the reason an add fails when YouTube can't be asked."""
    look = getattr(getattr(sm, "PLATFORMS", {}).get("youtube"), "hidden", None)
    if not look or not _CHECKING.acquire(blocking=False):
        return ""
    try:
        return sm.PLATFORMS["youtube"](link).hidden()
    except Exception:
        return ""
    finally:
        _CHECKING.release()


def add_source(uid, platform, link, name, dry=False):
    """Add a source playlist for this listener. -> message (dry=True: every check, then the question to confirm, nothing
    written). ValueError with a plain message when refused."""
    cfg = S.dash()
    if not cfg["self_sources"]:
        raise ValueError("Adding playlists yourself is switched off on this server. Ask the admin.")
    via = platform if platform in VIA else ""
    if via:
        platform = "youtube"
    if platform not in PLATFORMS:
        raise ValueError("Pick YouTube, Spotify, SoundCloud, Bandcamp or Deezer.")
    label, rx, hint = PLATFORMS[platform]
    link = str(link or "").strip()
    if platform == "youtube":
        link = youtube_link(link)
    if not rx.match(link):
        try:                                   # 18 Dec 2026: a Spotify, Tidal or Apple Music link gets the real reason
            from sonomill.ops import playlist_sync
            svc = playlist_sync.parse_link(link)[0]
        except Exception:
            svc = None
        if svc == "spotify":
            raise ValueError("That's the Spotify link. Paste the link of the copy on YouTube Music instead." if via else
                             playlist_sync.NOT_YET[svc] + " Pick Spotify under Where from for the steps.")
        if svc in getattr(playlist_sync, "NOT_YET", {}):
            raise ValueError(playlist_sync.NOT_YET[svc] + " Deezer playlists work today.")
        raise ValueError("Use %s." % hint)
    u = _users()
    raw = _read_json(u.CONFIG, {}) or {}
    rec = next((r for r in raw.get("users") or [] if isinstance(r, dict) and r.get("uid") == uid), None)
    if rec is None:
        raise ValueError("Your login isn't set up as a Sonomill listener yet.")
    owner_yt = uid == u.OWNER_UID and platform == "youtube"   # 30 Nov 2026: read with the owner's cookies, like the dashboard's add
    srcs = rec.setdefault("sources", [])
    if len(srcs) >= cfg["max_sources"]:
        raise ValueError("You already have %d playlists, the most this server allows." % len(srcs))
    A = _admin()
    sec = A._load(u.SECRETS)
    links = ((sec.get(uid) or {}).get("sources") or {})
    if _list_id(link) in {_list_id(str(v)) for v in links.values()}:
        raise ValueError("You've already added this playlist.")
    name = re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|]', " ", str(name or ""))).strip()[:60] or "%s %d" % (label, len(srcs) + 1)
    sm = _srcmod()
    # BUG-09 (7 Dec 2026): compare names the way they become file names ("Chill?" and "Chill_" are one file on disk)
    fold = (lambda n: sm._mirror_base(uid, n).rstrip(" .").casefold()) if sm and hasattr(sm, "_mirror_base") \
        else (lambda n: str(n).lower())
    if fold(name) in {fold(s.get("name") or "YouTube - %s" % s.get("id")) for s in srcs}:
        raise ValueError("You already have a playlist called %s. Pick another name." % name)
    used = {s.get("id") for s in srcs}
    n = 2
    while "p%d" % n in used:
        n += 1
    sid = "p%d" % n
    shown = name
    if owner_yt and sm and hasattr(sm, "mirror_name"):
        shown = sm.mirror_name(uid, name, sid)
        import sonopaths
        if any(f.stem.lower() == shown.lower() for f in Path(str(sonopaths.LIB)).glob("*.m3u8")):
            raise ValueError("A list called %s already exists in your library. Pick another name." % shown)
    reads = platform in getattr(sm, "PLATFORMS", {})          # 23 Dec 2026: Deezer said "once the sync is on" though it is read
    if dry:
        if owner_yt:
            return ("Add '%s'? From the next 8-minute syncs it is read with your YouTube cookies (a few songs per run), its "
                    "songs download into %s, and it shows in your app as '%s'." % (name, _main_name(), shown))
        if platform == "youtube":
            why = _hidden(sm, link)
            if why:
                raise ValueError("%s Set it to Unlisted, then add it again. %s" % (why, sm.WHERE_UNLISTED))
            return ("Add '%s'? Sonomill reads it every few minutes and downloads a few new songs each time into your library. "
                    "It must be public or unlisted." % name)
        if reads:
            return ("Add '%s'? Sonomill reads its song list every few minutes, finds each song on YouTube Music and downloads a "
                    "few new ones each time. It must be public." % name)
        return "Save '%s'? %s playlists are read once the server's %s sync is on for listeners." % (name, label, label)
    sec.setdefault(uid, {}).setdefault("sources", {})[sid] = link      # the link first, so a source never exists without one
    A._save(u.SECRETS, sec, True, "source %s for %s (listener page)" % (sid, uid))
    srcs.append(dict({"platform": platform, "id": sid, "role": "extra", "cookies": owner_yt, "name": name},
                     **({"via": via} if via else {})))
    A._save(u.CONFIG, raw, True, "add source %s for %s (listener page)" % (sid, uid))
    _fresh()
    if platform == "youtube":
        return "Added %s. It's read within a few minutes, then its songs arrive a few at a time." % name
    if reads:
        return "Saved %s. It's read within a few minutes, then its songs arrive a few at a time." % name
    return "Saved %s. %s playlists are read once the server's %s sync is on for listeners." % (name, label, label)


def remove_question(uid, src):
    """The confirmation sentence for removing one source (also used by the admin Listeners page's wording)."""
    name = src.get("name") or {"main": "main", "gym": "Gym"}.get(src.get("role"), src.get("id"))
    if _by_role(uid, src):
        return ("Remove your %s playlist? The main playlist sync stops reading it from its next run; a run already going "
                "finishes first. %s Nothing is deleted: songs that only this playlist held become prune candidates, moved "
                "only if you later approve a prune dry run. To undo, add the playlist link again here." % (
                    "main" if src.get("role") == "main" else "Gym",
                    "%s stays in your app exactly as it is now." % _main_name() if src.get("role") == "main"
                    else "Gym-only songs already downloaded stay."))
    return ("Stop reading '%s'? Its list stays in your app as it is now and nothing is deleted. Songs that only this "
            "playlist held may be tidied up later, only after an admin check." % name)


def remove_source(uid, sid, dry=False):
    u = _users()
    raw = _read_json(u.CONFIG, {}) or {}
    rec = next((r for r in raw.get("users") or [] if isinstance(r, dict) and r.get("uid") == uid), None)
    src = next((s for s in (rec or {}).get("sources") or [] if s.get("id") == sid), None)
    if not src:
        raise ValueError("That playlist isn't in your list.")
    if dry:
        return remove_question(uid, src)
    rec["sources"] = [s for s in rec["sources"] if s.get("id") != sid]
    A = _admin()
    A._save(u.CONFIG, raw, True, "remove source %s for %s (listener page)" % (sid, uid))
    sec = A._load(u.SECRETS)
    if ((sec.get(uid) or {}).get("sources") or {}).pop(sid, None) is not None:
        A._save(u.SECRETS, sec, True, "drop source %s for %s (listener page)" % (sid, uid))
    if src.get("platform") == "file":
        from sonoweb import playlistfile
        playlistfile.forget(uid, sid)                # the song names from the file go at once
    _fresh()
    if _by_role(uid, src):
        return "Removed your %s playlist. The main sync stops reading it from its next run." % (
            "main" if src.get("role") == "main" else "Gym")
    return "Stopped reading %s. Its songs stay in your app." % (src.get("name") or sid)


# ------------------------------------------------------------------------------------------------------------ prefs
def _prefs_file(uid):
    return _state(uid) / PREFS_FILE


def user_pool(uid):
    """The listener's own onboarding pool choice, or None for the server default (onboarding.pool reads this)."""
    p = (_read_json(_prefs_file(uid), {}) or {}).get("onboarding_pool")
    return p if p in ("shared", "own") else None


def prefs(uid):
    u = _users()
    try:
        rec = u.get(uid)
    except KeyError:
        rec = {}
    owner = uid == u.OWNER_UID
    return {"discovery": bool((rec.get("features") or {}).get("discovery")),
            "discovery_per_week": int((rec.get("budgets") or {}).get("trial_per_week") or 0),
            "discovery_max": S.dash()["discovery_max_per_week"],
            "discovery_locked": owner,
            "onboarding_pool": user_pool(uid) or "default", "pool_default": S.onboarding()["pool"],
            "notifications": None, **_tempo_prefs(uid), **_video_prefs(uid), **_radar_prefs(uid), **_lookback_prefs(uid)}


def _lookback_prefs(uid):
    """The kinds of look back the listener wants (roadmap 83); lookback_on is False when the admin switched it off for everyone."""
    from sonomill.listening import lookback
    return {"lookback": lookback.wanted(_state(uid)), "lookback_on": S.dash()["lookback"]}


def _lookback(uid):
    from sonoweb import lookbackweb
    return lookbackweb.home(uid)


def _tempo_prefs(uid):
    """The listener's "tempo_in_mixes" (default | mixed | fewer | none), the server default and whether tagging is on.
    daily-mixes.py reads the same file (users.state_dir()/listener-prefs.json)."""
    p = (_read_json(_prefs_file(uid), {}) or {}).get("tempo_in_mixes")
    try:
        from sonomill.mixes import plan as mixplan
        import sonopaths
        from sonomill.audio import tempo_tags
        st = tempo_tags.settings(mixplan.read_config(sonopaths.CONFIG_FILE))
    except Exception:
        st = {"enabled": True, "mixes": "mixed", "names": {"slowed": "Slowed"}, "fewer_share": 0.25}
    return {"tempo_in_mixes": p if p in TEMPO_CHOICES else "default", "tempo_default": st["mixes"],
            "tempo_on": bool(st["enabled"]), "tempo_share": st["fewer_share"]}


def _video_prefs(uid):
    """The listener's "video_mixes" choice (never | list | mixed), None until they pick, and the server default.
    video_asked is False until they pick, so Home asks them once (owner, 18 Dec 2026: each listener decides)."""
    p = (_read_json(_prefs_file(uid), {}) or {}).get("video_mixes")
    try:
        from sonomill.mixes import video_mixes as mixlist
        from sonomill.mixes import plan as mixplan
        import sonopaths
        default = mixlist.video_default(mixplan.read_config(sonopaths.CONFIG_FILE))
    except Exception:
        default = "list"
    return {"video_mixes": p if p in VIDEO_CHOICES else None, "video_default": default, "video_asked": p in VIDEO_CHOICES}


def radar(uid):
    """25 Dec 2026 (roadmap 82): this listener's Release Radar, for the card on Mixes."""
    from sonoweb import radar as rr
    return rr.view(uid)


def _radar_prefs(uid):
    from sonoweb import radar as rr
    c, cfg = rr.choices(uid), S.requests()
    return {"radar": c["on"], "radar_songs": c["songs"], "radar_allowed": bool(cfg["radar_enabled"] and cfg["enabled"] and cfg["youtube_music"])}


def _save_radar(uid, changes):
    """Release Radar on or off, its number of songs, and an artist to leave out or take back. Read by the nightly run."""
    f = _prefs_file(uid)
    cur = _read_json(f, {}) or {}
    if "radar" in changes:
        cur["radar"] = changes["radar"] is True
    if "radar_songs" in changes:
        n = changes["radar_songs"]
        if isinstance(n, bool) or not isinstance(n, int) or not 5 <= n <= 100:
            raise ValueError("Pick between 5 and 100 songs for Release Radar.")
        cur["radar_songs"] = n
    muted = [str(a) for a in cur.get("radar_muted") or []]
    for key in ("radar_mute", "radar_unmute"):
        name = " ".join(str(changes.get(key) or "").split())[:200]
        if name:
            muted = [a for a in muted if a.casefold() != name.casefold()] + ([name] if key == "radar_mute" else [])
    if len(muted) > 500:
        raise ValueError("That's as many artists as can be left out.")
    cur["radar_muted"] = muted
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    replace_retry(tmp, f)


RADAR_KEYS = ("radar", "radar_songs", "radar_mute", "radar_unmute")


def save_prefs(uid, changes):
    """Discovery on/off and songs a week (users.json, read by Discovery each Monday) and the onboarding pool (own file)."""
    u = _users()
    msgs = []
    if "onboarding_pool" in changes:
        pool = str(changes["onboarding_pool"])
        if pool not in POOLS:
            raise ValueError("Unknown choice.")
        f = _prefs_file(uid)
        cur = _read_json(f, {}) or {}
        cur["onboarding_pool"] = pool
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps(cur, indent=2), encoding="utf-8")
        replace_retry(tmp, f)
        msgs.append("starting picks")
    if "tempo_in_mixes" in changes:
        v = str(changes["tempo_in_mixes"])
        if v not in TEMPO_CHOICES:
            raise ValueError("Unknown choice.")
        f = _prefs_file(uid)
        cur = _read_json(f, {}) or {}
        cur["tempo_in_mixes"] = v
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps(cur, indent=2), encoding="utf-8")
        replace_retry(tmp, f)
        msgs.append("slowed versions")
    if "video_mixes" in changes:
        v = str(changes["video_mixes"])
        if v not in VIDEO_CHOICES:
            raise ValueError("Unknown choice.")
        f = _prefs_file(uid)
        cur = _read_json(f, {}) or {}
        cur["video_mixes"] = v
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps(cur, indent=2), encoding="utf-8")
        replace_retry(tmp, f)
        msgs.append("YouTube mixes")
    if any(k in changes for k in RADAR_KEYS):
        _save_radar(uid, changes)
    if "lookback" in changes:
        from sonomill.listening import lookback
        from sonoweb import lookbackweb
        v = changes["lookback"]
        if not isinstance(v, list) or any(k not in lookback.KINDS for k in v):
            raise ValueError("Unknown choice.")
        lookbackweb.put_pref(uid, "lookback", [k for k in lookback.KINDS if k in v])
        msgs.append("look back")
    if "discovery" in changes or "discovery_per_week" in changes:
        if uid == u.OWNER_UID:
            raise ValueError("Your own Discovery settings stay in users.py.")
        raw = _read_json(u.CONFIG, {}) or {}
        rec = next((r for r in raw.get("users") or [] if isinstance(r, dict) and r.get("uid") == uid), None)
        if rec is None:
            raise ValueError("Your login isn't set up as a Sonomill listener yet.")
        if "discovery" in changes:
            feats = dict(u.NEW_USER_FEATURES, **(rec.get("features") or {}))
            feats["discovery"] = bool(changes["discovery"])
            rec["features"] = feats
        if "discovery_per_week" in changes:
            try:
                n = int(changes["discovery_per_week"])
            except (TypeError, ValueError):
                raise ValueError("Songs a week must be a number.")
            mx = S.dash()["discovery_max_per_week"]
            if not 0 <= n <= mx:
                raise ValueError("Pick between 0 and %d songs a week." % mx)
            rec["budgets"] = dict(u.NEW_USER_BUDGETS, **(rec.get("budgets") or {}))
            rec["budgets"]["trial_per_week"] = n
        _admin()._save(u.CONFIG, raw, True, "discovery prefs for %s (listener page)" % uid)
        _fresh()
        msgs.append("Discovery")
    return "Saved (%s). Discovery changes count from next Monday." % ", ".join(msgs) if "Discovery" in msgs else "Saved."


# ------------------------------------------------------------------------------------------------------------ all
# 22 Dec 2026 (roadmap 69): Home's first answer never waits long for a slow part. These parts can be slow (Navidrome, or a
# library on a slow disk); one that isn't ready after FIRST_ANSWER_S comes from the last good copy, or as {"loading": True}, and
# is named in "late". The page draws what it has and asks for the late parts, which join the read that is already running.
LATE = ("now", "mixes", "numbers", "sources")
FIRST_ANSWER_S = 0.4
KEPT_S = {"now": 120}                                # how old a copy may be shown while the real one loads; others: a day
JOIN_S = 30                                          # a read that finished this recently answers the page's second question
_HOME_LOCK = threading.Lock()
_HOME = {"gen": 0, "runs": {}, "kept": {}}           # runs, kept: (uid, Navidrome id, part) -> the read / (time, last good value)


def _one(fn):
    t = time.perf_counter()
    try:
        got = fn()
    except Exception as e:                           # noqa: BLE001  shown as "unavailable" on that card only
        got = {"error": "Couldn't read this right now (%s)." % type(e).__name__}
    return got, round((time.perf_counter() - t) * 1000, 1)


def _run(pool, key, fn, joined=False):
    """Start one late part, or join the same listener's read of it when that one still runs (joined: or just finished), so
    pressing refresh while Navidrome hangs never stacks up reads. -> Future of (value, milliseconds)."""
    with _HOME_LOCK:
        run = _HOME["runs"].get(key)
        if run and (not run["f"].done() or (joined and time.time() - run["end"] < JOIN_S)):
            return run["f"]
        gen, run = _HOME["gen"], {"end": 0.0}

        def work():
            got = _one(fn)
            with _HOME_LOCK:
                run["end"] = time.time()
                if gen == _HOME["gen"] and not (isinstance(got[0], dict) and "error" in got[0]):
                    _HOME["kept"][key] = (run["end"], got[0])
            return got
        run["f"] = pool.submit(work)
        _HOME["runs"][key] = run
        return run["f"]


def _late_parts(user, sub):
    uid = user["uid"]
    parts = {"numbers": lambda: numbers(uid), "sources": lambda: sources(uid)}
    if sub is not None:
        parts.update(mixes=lambda: mixes(user, sub), now=lambda: now(user, sub))
    return parts


def late(user, sub, keys, timing=None):
    """The parts Home's first answer named as late, once they are there: {part: value}."""
    parts = {k: fn for k, fn in _late_parts(user, sub).items() if k in keys}
    return _gather(user, parts, {}, timing, None, joined=True)[0]


def _gather(user, slow, quick, timing, wait, joined=False):
    """-> ({part: value}, the parts still loading after `wait` seconds). wait None = wait for all of them."""
    start, out, behind = time.perf_counter(), {}, []
    pool = ThreadPoolExecutor(max_workers=max(1, len(slow)))
    try:
        runs = {k: _run(pool, (user["uid"], user.get("id"), k), fn, joined) for k, fn in slow.items()}
    finally:
        pool.shutdown(wait=False)                    # a read that is late goes on; its threads end with it
    for key, fn in quick.items():
        out[key], ms = _one(fn)
        if timing is not None:
            timing[key] = ms
    for key, f in runs.items():
        try:
            left = None if wait is None else max(0.0, start + wait - time.perf_counter())
            out[key], ms = f.result(timeout=left)
        except futures.TimeoutError:
            behind.append(key)
            ms = round((time.perf_counter() - start) * 1000, 1)
            with _HOME_LOCK:
                at, value = _HOME["kept"].get((user["uid"], user.get("id"), key), (0, None))
            fresh = value is not None and time.time() - at < KEPT_S.get(key, 86400)
            out[key] = value if fresh else {"loading": True}
        if timing is not None:
            timing[key] = ms
    if timing is not None:
        timing["total"] = round((time.perf_counter() - start) * 1000, 1)
    return out, behind


def overview(user, sub=None, timing=None, wait=None):
    """Everything the Home tab shows, each part on its own so one broken file never blanks the page. timing: a dict that
    gets each part's milliseconds and the whole's as "total" (21 Dec 2026, roadmap 69: sent as Server-Timing, logged when
    the whole is slow). wait: seconds to wait for the parts that can be slow (LATE above); None = until all are there."""
    uid = user["uid"]
    quick = {"stats": lambda: stats(uid), "taste": lambda: taste(uid), "discovery": lambda: discovery(uid), "radar": lambda: radar(uid), "prefs": lambda: prefs(uid),
             "lookback": lambda: _lookback(uid)}
    out = {"name": user.get("name") or user["username"],
           "playlist_files": bool(S.dash()["playlist_files"] and S.dash()["self_sources"])}
    got, behind = _gather(user, _late_parts(user, sub), quick, timing, wait)
    out.update(got)
    if behind:
        out["late"] = behind
    out["platforms"] = [{"id": k, "name": v[0]} for k, v in PLATFORMS.items()]
    out["platforms"][1:1] = [{"id": k, "name": v[0]} for k, v in VIA.items()]
    out["self_sources"] = S.dash()["self_sources"]
    return out
