r"""lookbackweb.py - the look back page on the listener page (roadmap 83, 25 Dec 2026): a listener's year, half year and month,
and everything together (period "all").

The numbers come from sonomill/listening/lookback.py, which reads the plays the nightly digest keeps in the listener's own state
folder. The uid is always the signed-in session's, never the request's, so nobody can open somebody else's.

  GET  /api/home/lookback?period=2026    the periods there are, and one of them in numbers (none named: the one to open first)
  POST /api/home/lookback/seen {period}  opened or put away: its card leaves Home
  POST /api/home/lookback/story {period, state}
                                         the year's story was "watched", or its banner "hidden" (static/story.js)
  GET  /api/cover/yt-<video id>          the picture of a song that isn't in the library, from YouTube, kept in the listener's folder
  POST /api/home/lookback/playlist {period}
                                         the period's 50 most played songs as a playlist of their own, through their own login
"""
import json
import threading
import time
from pathlib import Path

from sonoweb import ndclient, photos
from sonoweb import settings as S

SONGS = 50
KEEP_SEEN = 40
_LOCK = threading.Lock()
_CACHE = {}                    # uid -> (the file's stamp, Plays); a handful of listeners at most
_CACHE_MAX = 8
COVERS_MAX = 300               # pictures of songs outside the library kept for one listener, the oldest go first
RETRY_S = 3600
_MISSING = {}                  # video id -> when it had no picture, so a page doesn't ask YouTube again and again


def _mod():
    from sonomill.listening import lookback
    return lookback


def _state(uid):
    from sonomill.core import users
    return Path(str(users.state_dir(uid)))


def _fetch(video):                                                 # replaced in tests
    """The video's picture as a square JPEG, or None: the clean wide one, else the small one, which every video has."""
    import io
    import urllib.request
    from PIL import Image
    for name in ("maxresdefault", "mqdefault"):
        try:
            ask = urllib.request.Request("https://i.ytimg.com/vi/%s/%s.jpg" % (video, name), headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(ask, timeout=8) as r:
                im = Image.open(io.BytesIO(r.read(4 << 20))).convert("RGB")
        except Exception:
            continue
        side = min(im.size)
        if side <= 90:                                             # YouTube's grey picture for a video that is gone
            continue
        x, y, out = (im.width - side) // 2, (im.height - side) // 2, io.BytesIO()
        im = im.crop((x, y, x + side, y + side))
        im.resize((min(side, 600),) * 2, Image.LANCZOS).save(out, "JPEG", quality=85)
        return out.getvalue()
    return None


def cover(uid, cid):
    """The picture behind a "yt-..." cover of this listener's look back, or None. Only a song they played can be asked for, and each
    picture is fetched once."""
    L = _mod()
    video = cid[len(L.YOUTUBE):]
    if not kinds(uid) or video not in plays(uid).video_covers():
        return None
    f = L.path(_state(uid)).parent / "covers" / (video + ".jpg")
    try:
        return f.read_bytes()
    except OSError:
        pass
    if time.time() - _MISSING.get(video, -RETRY_S) < RETRY_S:
        return None
    data = _fetch(video)
    if not data:
        if len(_MISSING) > 2000:
            _MISSING.clear()
        _MISSING[video] = time.time()
        return None
    try:
        from sonomill.core.durable import replace_retry
        f.parent.mkdir(parents=True, exist_ok=True)
        new = f.with_name("%s.%d.tmp" % (f.name, threading.get_ident()))
        new.write_bytes(data)
        replace_retry(new, f)
        for old in sorted(f.parent.glob("*.jpg"), key=lambda p: p.stat().st_mtime)[:-COVERS_MAX]:
            old.unlink(missing_ok=True)
    except OSError:
        pass                                                       # it is shown all the same
    return data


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


def season(today, first, last):
    """The year whose story is on Home today ('2026'), or None. first, last: 'MM-DD', both included; a season may run over New Year.
    From July on it is this year's, before July last year's."""
    now = "%02d-%02d" % (today.month, today.day)
    on = first <= now <= last if first <= last else now >= first or now <= last
    return str(today.year if today.month >= 7 else today.year - 1) if on else None


def _story(uid, P, want):
    """The banner on top of Home while the admin's season runs: the year to play, or how many plays are still missing. None: no banner."""
    cfg, L = S.dash(), _mod()
    pid = season(_today(), cfg["story_from"], cfg["story_to"]) if cfg["story"] and "year" in want else None
    marks = _prefs(uid).get("story_seen")
    state = marks.get(pid) if isinstance(marks, dict) else None
    if not pid or state == "hidden":
        return None
    kind, a, b = L.span(pid)
    n = len(P.between(a, b))
    if n < L.MIN_PLAYS:
        return {"id": pid, "plays": n, "needed": L.MIN_PLAYS} if n else None
    return {"id": pid, "plays": n, "covers": L.covers(P, pid), "watched": state == "watched"}


def tells(kind):
    """Does this kind of look back play as a story? The admin has a switch for the story, and one under it for all but the year."""
    cfg = S.dash()
    return bool(cfg["story"] and (kind == "year" or cfg["story_more"]))


def home(uid):
    """For Home: {"story": the banner of the year's click-through, or None, "card": the look back worth a card now, or None, "any": there
    is one to open}. None when it is switched off."""
    want = kinds(uid)
    if not want:
        return None
    P, L, seen = plays(uid), _mod(), _prefs(uid).get("lookback_seen")
    story, card = _story(uid, P, want), L.news(P, _today(), want, seen if isinstance(seen, list) else ())
    if story and card and card["id"] == story["id"]:
        card = None                                                 # the banner is about the same year
    if card and tells(L.span(card["id"])[0]):
        card.update(story=True, covers=L.covers(P, card["id"]))
    return {"story": story, "card": card, "any": bool(L.periods(P, want))}


def story_mark(uid, pid, state):
    """The listener watched the year's story, or put its banner away until next year."""
    got = _mod().span(pid)
    if not got or got[0] != "year" or state not in ("watched", "hidden"):
        raise ValueError("There's no look back for that time.")
    have = _prefs(uid).get("story_seen")
    have = dict(have) if isinstance(have, dict) else {}
    if have.get(pid) not in (state, "hidden"):
        have[pid] = state
        put_pref(uid, "story_seen", dict(sorted(have.items())[-5:]))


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
    pid = pid or (L.news(P, today, want) or have[0])["id"]
    out = {"periods": have, "look": L.look(P, pid)}
    if tells(P.span(pid)[0]):
        out["story"] = L.story(P, pid)
        face = photos.cover(out["look"]["top_artists"][0]["artist"]) if out["story"] and out["look"]["top_artists"] else None
        if face:                                            # 1 Jan 2027: the card of the artist they played most has the artist in front
            out["story"]["artist_covers"] = [face] + out["story"]["artist_covers"][:4]
    return out


def seen(uid, pid):
    """Opened or put away. The year so far and the finished year are two cards, so putting one away leaves the other. All time has none."""
    if pid == _mod().ALL:
        return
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
    if pid == _mod().ALL:
        return "My top songs of all time, up to %d %s" % (through.day, through.strftime("%b %Y"))
    kind, a, b = _mod().span(pid)
    what = str(a.year) if kind == "year" else "%s to %s %d" % (a.strftime("%B"), b.strftime("%B"), a.year) if kind == "half" else a.strftime("%B %Y")
    return "My top songs %s%s" % (what, "" if b <= through else ", up to %d %s" % (through.day, through.strftime("%b")))


def playlist(s, pid, err, log=lambda m: None):
    from sonoweb import playlistweb
    user = s["user"]
    uid = user["uid"]
    P = plays(uid) if kinds(uid) else None
    if not P or not P.span(pid):
        raise err(400, "There's no look back for that time.")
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
