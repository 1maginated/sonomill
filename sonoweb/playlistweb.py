r"""Add a song to one of your own playlists (14 Dec 2026, roadmap item 40; the picker item 28 will share).

The Find page's "On this server" results get an "Add to" button: one of the listener's own hand-made playlists, a new
playlist, or their liked songs. Everything goes through the listener's own Navidrome login (Subsonic), so Navidrome
itself decides what they may change; nothing here uses admin rights.

  GET  /api/playlists/mine                       their own playlists that can take songs (Sonomill's made lists are left
                                                 out: the next run would overwrite a hand-added song)
  POST /api/playlists/add {song, playlist}       playlist: an id from the list above, or "liked"
  POST /api/playlists/new {song, name}           a new private playlist holding that song

14 Dec 2026, roadmap item 28 (mixes on the listener page), first part:
  GET  /api/playlists/tracks?id=<playlist>       the songs of one of their own playlists (mixes included), with a
                                                 suggested name for a copy
  POST /api/playlists/copy {playlist, name}      "Keep a copy": a new private playlist with the same songs, so the next
                                                 nightly run can't replace them. The same again after it stopped
                                                 halfway adds the songs that are missing (31 Dec 2026)
Second part (28b):
  POST /api/playlists/feedback {playlist, vote}  "More like this" / "Less like this" on a mix Sonomill made for them
                                                 (vote "more", "less" or "none" to take it back; sonoweb/mixfeedback.py)
Third part (28c, 15 Dec 2026):
  POST /api/playlists/refresh {playlist}         "Refresh now" on one of their Daily mixes: a request daily-mixes.py
                                                 picks up on its next run (every 8 minutes); mixrefresh.LIMIT a day
30 Dec 2026, roadmap 79 (a list has a page of its own):
  POST /api/playlists/takeout {playlist, song, at}  take one song out of a playlist of their own. Never from a list Sonomill
                                                 makes or one that follows a playlist elsewhere: the next run would undo it
"""
import threading
import time
import re

from sonoweb import ndclient, shelf

SONG_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
LIST_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
NAME_MAX = 60
MAX_LISTS = 200
CHUNK = 100          # song ids per Subsonic call: keeps each request URL a few KB long, under proxy limits
MAX_SONGS = 5000
_LOCK, _COPYING = threading.Lock(), set()      # {(login, name)} being copied right now


def _kind(name):
    from sonoweb import mydash
    return mydash._kind(name)


def _down(err):
    return err(503, "The music server isn't answering. Try again in a minute.")


def own_lists(user, sub):
    """-> [{id, name, songs}] the playlists this login owns and Sonomill doesn't remake, by name. All of them: whether a name is
    taken depends on every one (1 Jan 2027). Only mine() stops at MAX_LISTS, for the page."""
    out = []
    for p in sub.playlists():
        name = str(p.get("name") or "")
        if str(p.get("owner") or "") != user["username"] or _kind(name) != "other":
            continue
        out.append({"id": str(p.get("id") or ""), "name": name, "songs": int(p.get("songCount") or 0)})
    out.sort(key=lambda p: p["name"].lower())
    return out


def _song(sub, sid, err):
    """The song as this listener sees it (Navidrome refuses a song outside their libraries)."""
    try:
        s = (sub.call("getSong.view", id=sid).get("song")) or {}
    except ndclient.NDError as e:
        if e.code in (70, "70"):
            raise err(404, "That song isn't in your library.")
        raise _down(err)
    if not s.get("id"):
        raise err(404, "That song isn't in your library.")
    return s


def mine(s, err):
    sub = ndclient.Subsonic(s["user"])
    try:
        return {"playlists": own_lists(s["user"], sub)[:MAX_LISTS]}
    except ndclient.NDError:
        raise _down(err)


def add(s, body, err, log=lambda m: None):
    sid, target = str(body.get("song") or ""), str(body.get("playlist") or "")
    if not SONG_RE.match(sid):
        raise err(400, "That song can't be added.")
    if target != "liked" and not LIST_RE.match(target):
        raise err(400, "Pick a playlist.")
    user = s["user"]
    sub = ndclient.Subsonic(user)
    song = _song(sub, sid, err)
    title = str(song.get("title") or "the song")
    try:
        if target == "liked":
            sub.star([sid])
            shelf.loved(user, sid, True)
            log("liked from Find by %s" % user["username"])
            return {"ok": True, "message": "Added %s to your liked songs." % title}
        lists = {p["id"]: p for p in own_lists(user, sub)}
        pl = lists.get(target)
        if not pl:
            raise err(403, "You can only add to your own playlists.")
        have = (sub.call("getPlaylist.view", id=target).get("playlist") or {}).get("entry") or []
        if any(str(e.get("id")) == sid for e in have):
            return {"ok": True, "already": True, "message": "%s is already in %s." % (title, pl["name"])}
        sub.call("updatePlaylist.view", playlistId=target, songIdToAdd=sid)
    except ndclient.NDError:
        raise _down(err)
    log("song added to a playlist from Find by %s" % user["username"])
    return {"ok": True, "message": "Added %s to %s." % (title, pl["name"])}


def new(s, body, err, log=lambda m: None):
    sid = str(body.get("song") or "")
    name = re.sub(r"\s+", " ", str(body.get("name") or "")).strip()
    if not SONG_RE.match(sid):
        raise err(400, "That song can't be added.")
    if not name:
        raise err(400, "Give the playlist a name.")
    if len(name) > NAME_MAX:
        raise err(400, "Keep the name under %d characters." % NAME_MAX)
    if _kind(name) != "other":
        raise err(400, "Sonomill uses names like that for the lists it makes. Pick another name.")
    user = s["user"]
    sub = ndclient.Subsonic(user)
    song = _song(sub, sid, err)
    try:
        if any(p["name"].lower() == name.lower() for p in own_lists(user, sub)):
            raise err(409, "You already have a playlist called %s. Add to it instead." % name)
        sub.call("createPlaylist.view", name=name, songId=sid)
    except ndclient.NDError:
        raise _down(err)
    log("new playlist from Find by %s" % user["username"])
    return {"ok": True, "message": "Made %s with %s in it." % (name, song.get("title") or "the song")}


# ---- item 28: tracklist and "Keep a copy" ----------------------------------------------------------------------------
def _own_any(user, sub, pid, err):
    """One of this login's own playlists, Sonomill's mixes included. 404 for anything else (someone else's list or a
    missing id look the same)."""
    try:
        for p in sub.playlists():
            if str(p.get("id") or "") == pid and str(p.get("owner") or "") == user["username"]:
                return p
    except ndclient.NDError:
        raise _down(err)
    raise err(404, "That playlist isn't one of yours.")


def _entries(sub, pid, err):
    try:
        return (sub.call("getPlaylist.view", id=pid).get("playlist") or {}).get("entry") or []
    except ndclient.NDError as e:
        if e.code in (70, "70"):
            raise err(404, "That playlist isn't one of yours.")
        raise _down(err)


def copy_name(name, today=None):
    """A name for the copy that Sonomill never remakes (so _kind says "other"), at most NAME_MAX characters."""
    day = today or time.strftime("%d %b").lstrip("0")
    for cand in ("%s, kept %s" % (name, day), "My copy of %s" % name):
        cand = cand[:NAME_MAX].strip()
        if _kind(cand) == "other":
            return cand
    return "Kept mix, %s" % day


def synced(p):
    """Navidrome read this list from a playlist file the sync writes, so its songs are decided where the playlist lives."""
    return str(p.get("comment") or "").startswith("Auto-imported from")


def editable(p):
    """Can the listener take songs out here, and does that stay so?"""
    return _kind(str(p.get("name") or "")) in ("other", "box") and not synced(p) and not p.get("readonly")


def tracks(s, pid, err):
    pid = str(pid or "")
    if not LIST_RE.match(pid):
        raise err(400, "Pick a playlist.")
    user = s["user"]
    sub = ndclient.Subsonic(user)
    p = _own_any(user, sub, pid, err)
    name = str(p.get("name") or "")
    there = [e for e in _entries(sub, pid, err) if e.get("id")]
    songs = [{"id": str(e.get("id") or ""), "title": str(e.get("title") or ""), "artist": str(e.get("artist") or ""),
              "duration": int(e.get("duration") or 0), "cover": shelf.cover(e), "loved": bool(e.get("starred")),
              "played": e.get("played") or None, "people": shelf.people(e), "album_id": shelf.album_id(e)}
             for e in there[:MAX_SONGS]]
    kind = _kind(name)
    vote = ""
    if kind != "other":
        from sonoweb import mixfeedback
        vote = mixfeedback.vote_of(user, pid)
    return {"id": pid, "name": name, "kind": kind, "songs": songs, "total": len(there), "copy_name": copy_name(name), "vote": vote,
            "refresh": refresh_state(user, name), "cover": p.get("coverArt") or None, "synced": synced(p), "editable": editable(p)}


def takeout(s, body, err, log=lambda m: None):
    """Take one song out of a playlist of the listener's own. `at` is its place in the list they were looking at: the same
    song can be in a list twice, and the list may have changed since, so the place only counts when that song is there."""
    pid, sid = str(body.get("playlist") or ""), str(body.get("song") or "")
    if not LIST_RE.match(pid):
        raise err(400, "Pick a playlist.")
    if not SONG_RE.match(sid):
        raise err(400, "Pick a song.")
    try:
        at = int(body.get("at"))
    except (TypeError, ValueError):
        at = 0
    user = s["user"]
    sub = ndclient.Subsonic(user)
    p = _own_any(user, sub, pid, err)
    name = str(p.get("name") or "")
    if synced(p):
        raise err(400, "%s follows a playlist elsewhere. Take the song out there and it leaves here too." % name)
    if not editable(p):
        raise err(400, "Sonomill makes this list, so its next run would put the song back.")
    places = [i for i, e in enumerate(_entries(sub, pid, err)) if str(e.get("id")) == sid]
    if not places:
        return {"ok": True, "gone": True, "message": "That song isn't in %s any more." % name}
    try:
        sub.call("updatePlaylist.view", playlistId=pid, songIndexToRemove=min(places, key=lambda i: abs(i - at)))
    except ndclient.NDError:
        raise _down(err)
    log("song taken out of a playlist by %s" % user["username"])
    return {"ok": True, "message": "Taken out of %s." % name}


def refresh_state(user, name):
    """28c: can this listener refresh this mix now? -> None when the mix isn't one that can be refreshed, else
    {left: refreshes left today, pending: a refresh is on its way}."""
    from sonomill.mixes import refresh as mixrefresh
    if not user.get("uid") or not mixrefresh.refreshable(name):
        return None
    try:
        return {"left": mixrefresh.left(user["uid"]),
                "pending": name in mixrefresh.pending(user["uid"], mixrefresh.handled(user["uid"]))}
    except Exception:
        return None


def refresh(s, body, err, log=lambda m: None):
    """28c: "Refresh now" on one of the listener's Daily mixes."""
    from sonomill.mixes import refresh as mixrefresh
    pid = str(body.get("playlist") or "")
    if not LIST_RE.match(pid):
        raise err(400, "Pick a playlist.")
    user = s["user"]
    if not user.get("uid"):
        raise err(400, "Mixes aren't made for this login, so there's nothing to refresh.")
    sub = ndclient.Subsonic(user)
    name = str(_own_any(user, sub, pid, err).get("name") or "")
    if not mixrefresh.refreshable(name):
        raise err(400, "Only the Daily mixes can be refreshed. Radio and Discovery make their own lists.")
    ok, msg, n = mixrefresh.request(user["uid"], name, handled=mixrefresh.handled(user["uid"]))
    if not ok:
        raise err(429 if n == 0 else 409, msg)
    log("mix refresh asked for a daily list by %s (%d left today)" % (user["username"], n))
    return {"ok": True, "message": msg, "left": n, "pending": True}


def copy(s, body, err, log=lambda m: None):
    pid = str(body.get("playlist") or "")
    name = re.sub(r"\s+", " ", str(body.get("name") or "")).strip()
    if not LIST_RE.match(pid):
        raise err(400, "Pick a playlist.")
    if not name:
        raise err(400, "Give the copy a name.")
    if len(name) > NAME_MAX:
        raise err(400, "Keep the name under %d characters." % NAME_MAX)
    if _kind(name) != "other":
        raise err(400, "Sonomill uses names like that for the lists it makes. Pick another name.")
    user = s["user"]
    sub = ndclient.Subsonic(user)
    src = _own_any(user, sub, pid, err)
    ids = [str(e.get("id")) for e in _entries(sub, pid, err)[:MAX_SONGS] if e.get("id")]
    if not ids:
        raise err(400, "That playlist has no songs to keep.")
    key, at = (user["username"], name.lower()), 0
    with _LOCK:
        if key in _COPYING:
            raise err(409, "%s is still being made." % name)
        _COPYING.add(key)
    try:
        same = [p["id"] for p in own_lists(user, sub) if p["name"].lower() == name.lower()]
        if same:
            new_id, at = same[0], _halfway(sub, same, ids, err)
            if not at:
                raise err(409, "You already have a playlist called %s. Pick another name." % name)
        else:
            made = (sub.call("createPlaylist.view", name=name, songId=ids[:CHUNK]).get("playlist") or {})
            new_id, at = str(made.get("id") or ""), min(CHUNK, len(ids))
            if not new_id:      # older servers answer with no body: find the list just made by its name
                new_id = next((p["id"] for p in own_lists(user, sub) if p["name"] == name), "")
        while at < len(ids):
            if not new_id:
                raise err(502, "Made %s, but couldn't add all its songs. Try again." % name)
            sub.call("updatePlaylist.view", playlistId=new_id, songIdToAdd=ids[at:at + CHUNK])
            at = min(at + CHUNK, len(ids))
    except ndclient.NDError:
        if at:
            raise err(503, "The music server stopped answering: %s has %d of %d songs so far. Keep a copy with the same name again in "
                           "a minute and the rest is added." % (name, at, len(ids))) from None
        raise _down(err)
    finally:
        with _LOCK:
            _COPYING.discard(key)
    log("kept a copy of a mix (%d songs) for %s" % (len(ids), user["username"]))
    return {"ok": True, "id": new_id, "message": "Kept %d songs from %s as %s." % (len(ids), src.get("name") or "the mix", name)}


def _halfway(sub, same, ids, err):
    """31 Dec 2026: how many songs a copy of `ids` that stopped halfway has already, or 0 when the listener's playlist of that name
    is anything else. A copy grows by CHUNK songs at a time, so only exactly the first 100, 200... songs in order are one.
    It is read from Navidrome each time: a restart changes nothing, and songs whose answer got lost aren't added twice."""
    if len(same) != 1 or same[0] == "":
        return 0
    have = [str(e.get("id")) for e in _entries(sub, same[0], err)]
    return len(have) if 0 < len(have) < len(ids) and len(have) % CHUNK == 0 and have == ids[:len(have)] else 0


FEEDBACK_SAID = {
    "more": "Got it. Your next mixes lean towards songs like %s.",
    "less": "Got it. Your next mixes play fewer songs like %s.",
    "none": "Taken back. %s no longer steers your mixes.",
}


def feedback(s, body, err, log=lambda m: None):
    """28b: "More / Less like this" on one of the mixes Sonomill made for this listener."""
    from sonoweb import mixfeedback
    pid = str(body.get("playlist") or "")
    vote = str(body.get("vote") or "")
    if not LIST_RE.match(pid):
        raise err(400, "Pick a playlist.")
    if vote not in ("more", "less", "none"):
        raise err(400, "Pick more or less like this.")
    user = s["user"]
    if not user.get("uid"):
        raise err(400, "Your taste isn't tracked on this login, so there's nothing to steer.")
    sub = ndclient.Subsonic(user)
    p = _own_any(user, sub, pid, err)
    name = str(p.get("name") or "")
    if _kind(name) == "other":
        raise err(400, "This works on the mixes Sonomill makes for you, not on your own playlists.")
    ids = [str(e.get("id")) for e in _entries(sub, pid, err)[:MAX_SONGS] if e.get("id")] if vote != "none" else []
    if vote != "none" and not ids:
        raise err(400, "That mix has no songs right now.")
    n = mixfeedback.record(user, pid, name, vote, ids)
    log("mix vote %s on a %s list (%d songs) for %s" % (vote, _kind(name), n, user["username"]))
    msg = FEEDBACK_SAID[vote] % ("the ones in " + name if vote != "none" else name)
    if vote != "none" and not _sound_data():
        msg = "Saved, but it can't steer your mixes yet: this server has no sound data of its songs."
    elif vote != "none" and not _taste_on():
        msg += " It starts counting once the owner switches on taste learning."
    return {"ok": True, "vote": "" if vote == "none" else vote, "message": msg}


def _sound_data():
    from sonomill.core import sounddata           # 23 Dec 2026: the brain, which reads the votes, needs it
    return sounddata.have()


def _taste_on():
    try:
        from sonomill.listening import taste
        return bool(taste.enabled())
    except Exception:
        return True
