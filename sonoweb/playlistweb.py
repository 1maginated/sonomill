r"""Add a song to one of your own playlists (14 Dec 2026, roadmap item 40; the picker item 28 will share).

The Find page's "On this server" results get an "Add to" button: one of the listener's own hand-made playlists, a new
playlist, or their liked songs. Everything goes through the listener's own Navidrome login (Subsonic), so Navidrome
itself decides what they may change; nothing here uses admin rights.

  GET  /api/playlists/mine                       their own playlists that can take songs (Sonomill's made lists are left
                                                 out: the next run would overwrite a hand-added song)
  POST /api/playlists/add {song, playlist}       playlist: an id from the list above, or "liked"
  POST /api/playlists/new {song, name}           a new private playlist holding that song
"""
import re

from sonoweb import ndclient

SONG_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
LIST_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
NAME_MAX = 60
MAX_LISTS = 200


def _kind(name):
    from sonoweb import mydash
    return mydash._kind(name)


def _down(err):
    return err(503, "The music server isn't answering. Try again in a minute.")


def own_lists(user, sub):
    """-> [{id, name, songs}] the playlists this login owns and Sonomill doesn't remake, by name."""
    out = []
    for p in sub.playlists():
        name = str(p.get("name") or "")
        if str(p.get("owner") or "") != user["username"] or _kind(name) != "other":
            continue
        out.append({"id": str(p.get("id") or ""), "name": name, "songs": int(p.get("songCount") or 0)})
    out.sort(key=lambda p: p["name"].lower())
    return out[:MAX_LISTS]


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
        return {"playlists": own_lists(s["user"], sub)}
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
