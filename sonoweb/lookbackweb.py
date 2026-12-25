r"""lookbackweb.py - the look back page on the listener page (roadmap 83, 25 Dec 2026): a listener's year, half year and month.

The numbers come from sonomill/listening/lookback.py, which reads the plays the nightly digest keeps in the listener's own state
folder. The uid is always the signed-in session's, never the request's, so nobody can open somebody else's.

  GET  /api/home/lookback?period=2026    the periods there are, and one of them in numbers (none named: the one to open first)
  POST /api/home/lookback/seen {period}  opened or put away: its card leaves Home
  POST /api/home/lookback/playlist {period}
                                         the period's 50 most played songs as a playlist of their own, through their own login
"""
import json
import threading
from pathlib import Path

from sonoweb import ndclient
from sonoweb import settings as S

SONGS = 50
KEEP_SEEN = 40
_LOCK = threading.Lock()
_CACHE = {}                    # uid -> (the file's stamp, Plays); a handful of listeners at most
_CACHE_MAX = 8


def _mod():
    from sonomill.listening import lookback
    return lookback


def _state(uid):
    from sonomill.core import users
    return Path(str(users.state_dir(uid)))


def _today():
    from sonoweb import mydash
    return mydash._today()


def kinds(uid):
    """The kinds of look back this listener gets: none when the admin switched it off."""
    return _mod().wanted(_state(uid)) if S.dash()["lookback"] else []


def plays(uid):
    """The listener's kept plays and what they play elsewhere (elsewhere.py), read again only when one of the files changed or the day
    did. Empty while there is nothing yet."""
    from sonomill.listening import elsewhere
    L, cfg = _mod(), S.dash()
    f = L.path(_state(uid))
    try:
        st = f.stat()
        stamp = (str(f), st.st_size, st.st_mtime_ns)
    except OSError:
        stamp = (str(f), 0, 0)
    stamp += (str(_today()), elsewhere.stamp(uid, cfg))
    with _LOCK:
        hit = _CACHE.get(uid)
    if hit and hit[0] == stamp:
        return hit[1]
    try:
        P = L.Plays(elsewhere.combine(uid, L.read(_state(uid)), cfg=cfg))
    except (ValueError, KeyError, TypeError, IndexError):       # the digest's log says which file and why; a listener only needs to know it isn't them
        raise ValueError("Your plays can't be read right now. Ask the admin to look at last night's digest.") from None
    with _LOCK:
        while len(_CACHE) >= _CACHE_MAX and uid not in _CACHE:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[uid] = (stamp, P)
    return P


def _prefs(uid):
    from sonoweb import mydash
    d = mydash._read_json(mydash._prefs_file(uid), {})
    return d if isinstance(d, dict) else {}


def put_pref(uid, key, value):
    """One value in the listener's own preferences file; the others stay."""
    from sonomill.core.durable import atomic_write_text
    from sonoweb import mydash
    f = mydash._prefs_file(uid)
    cur = _prefs(uid)
    cur[key] = value
    f.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(str(f), json.dumps(cur, indent=2))


def home(uid):
    """For Home: {"card": the look back worth a card now, or None, "any": there is one to open}. None when it is switched off."""
    want = kinds(uid)
    if not want:
        return None
    P, L, seen = plays(uid), _mod(), _prefs(uid).get("lookback_seen")
    return {"card": L.news(P, _today(), want, seen if isinstance(seen, list) else ()), "any": bool(L.periods(P, want))}


def view(uid, pid=""):
    want = kinds(uid)
    if not want:
        raise ValueError("The look back is switched off." if S.dash()["lookback"] else "The look back is switched off on this server.")
    P, L, today = plays(uid), _mod(), _today()
    have = L.periods(P, want)
    if not have:
        return {"periods": [], "look": None, "plays": len(P.rows), "needed": L.MIN_PLAYS}
    if pid and pid not in {p["id"] for p in have}:
        raise ValueError("There's no look back for that time.")
    first = L.news(P, today, want) or have[0]
    return {"periods": have, "look": L.look(P, pid or first["id"])}


def seen(uid, pid):
    """Opened or put away. The year so far and the finished year are two cards, so putting one away leaves the other."""
    got = _mod().span(pid)
    if not got:
        raise ValueError("There's no look back for that time.")
    mark = pid if got[2] <= plays(uid).through else pid + "~"
    have = _prefs(uid).get("lookback_seen")
    have = [x for x in have if isinstance(x, str)] if isinstance(have, list) else []
    if mark not in have:
        put_pref(uid, "lookback_seen", (have + [mark])[-KEEP_SEEN:])


def list_name(pid, through):
    """'My top songs 2026', 'My top songs December 2026', and with the last day counted while the period still runs."""
    kind, a, b = _mod().span(pid)
    what = str(a.year) if kind == "year" else "%s to %s %d" % (a.strftime("%B"), b.strftime("%B"), a.year) if kind == "half" else a.strftime("%B %Y")
    return "My top songs %s%s" % (what, "" if b <= through else ", up to %d %s" % (through.day, through.strftime("%b")))


def playlist(s, pid, err, log=lambda m: None):
    from sonoweb import playlistweb
    user = s["user"]
    uid = user["uid"]
    if not kinds(uid) or not _mod().span(pid):
        raise err(400, "There's no look back for that time.")
    P = plays(uid)
    ids = _mod().song_ids(P, pid, SONGS)
    if not ids:
        raise err(400, "None of those songs are in your library any more.")
    name, sub = list_name(pid, P.through), ndclient.Subsonic(user)
    try:
        if any(p["name"].lower() == name.lower() for p in playlistweb.own_lists(user, sub)):
            raise err(409, "You already have it: look for %s in your music app." % name)
        sub.call("createPlaylist.view", name=name, songId=ids)
    except ndclient.NDError:
        raise err(503, "The music server isn't answering. Try again in a minute.")
    log("look back playlist (%d songs) for %s" % (len(ids), user["username"]))
    return {"ok": True, "message": "Made %s with %d %s. It's in your music app." % (name, len(ids), "song" if len(ids) == 1 else "songs")}
