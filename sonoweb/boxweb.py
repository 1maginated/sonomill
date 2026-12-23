r"""sonoweb/boxweb.py (30 Nov 2026, section B #18): the "describe a playlist" box on the listener page.

Each signed-in listener describes a playlist in as much detail as they like, picks the scope (their likes and playlists,
or everything they can play) and gets a preview; "Save" writes "[Box] <title>" to their own Navidrome account. The work is
playlistbox.py (recipe from a local model, songs from AudioMuse sound search and tags); this file only adds the routes,
always as the signed-in listener: the uid comes from the session, never from the request, and a listener can only see
and save their own searches.

    GET  /api/box            {enabled, length, sound: {up, status, progress}, history: [...], jobs: [...]}
    POST /api/box/plan       {request, scope, n}  -> {job}
    POST /api/box/job        {job}                -> the job (state running | done | failed, songs when done)
    POST /api/box/save       {job, drop: [ids]}   -> {name, count, replaced}
    POST /api/box/delete     {id}                 -> {ok, message, lists}   (30 Nov 2026) only the listener's own "[Box] ..."
                                                     playlist, deleted through their own Navidrome login
server.py calls route_get / route_post for paths under /api/box; the page part is static/box.js.
"""
import threading

from sonomill.mixes import playlistbox

_BOARD = None
_BLOCK = threading.Lock()
_SOUND = {"t": 0.0, "v": None}


def board():
    global _BOARD
    with _BLOCK:
        if _BOARD is None:
            _BOARD = playlistbox.JobBoard()
        return _BOARD


def _sound():
    """AudioMuse status for the page, cached 30 s so polling pages don't hammer it."""
    import time
    if time.time() - _SOUND["t"] > 30 or _SOUND["v"] is None:
        try:
            from sonomill.mixes.audiomuse import Client, scan_status
            st = scan_status(Client(playlistbox.settings()["audiomuse_url"]))
            _SOUND["v"] = {k: st.get(k) for k in ("up", "status", "progress")}
        except Exception:
            _SOUND["v"] = {"up": False, "status": "down", "progress": None}
        _SOUND["t"] = time.time()
    return _SOUND["v"]


def _listener(handler):
    """The session's Sonomill uid; the server's own ApiError when not signed in or not a listener."""
    s = handler._session(listener=True)
    return s["user"]["uid"]


def own_lists(user):
    """The signed-in listener's own "[Box] ..." playlists in Navidrome, through their own login (others' lists dropped)."""
    from sonoweb import ndclient
    out = []
    for p in ndclient.Subsonic(user).playlists():
        name = str(p.get("name") or "")
        if str(p.get("owner") or "") == user["username"] and name.startswith(playlistbox.PREFIX):
            out.append({"id": str(p.get("id")), "name": name, "count": int(p.get("songCount") or 0),
                        "changed": str(p.get("changed") or "")[:10]})
    return sorted(out, key=lambda x: x["name"].lower())


def delete_list(user, pid):
    """Delete one playlist only if Navidrome says it is this listener's and its name starts with "[Box] ". -> its name."""
    from sonoweb import ndclient
    import re
    pid = str(pid or "")
    if not re.match(r"^[A-Za-z0-9_-]{1,64}$", pid):
        raise ValueError("That playlist isn't one of your box playlists.")
    sub = ndclient.Subsonic(user)
    try:
        p = (sub.call("getPlaylist.view", id=pid).get("playlist") or {})
    except ndclient.NDError:
        raise ValueError("That playlist isn't one of your box playlists.")
    name = str(p.get("name") or "")
    if str(p.get("owner") or "") != user["username"] or not name.startswith(playlistbox.PREFIX):
        raise ValueError("That playlist isn't one of your box playlists.")
    sub.call("deletePlaylist.view", id=pid)
    return name


def route_get(handler, path, error):
    if path != "/api/box":
        raise error(404, "Not found.")
    uid = _listener(handler)
    s = playlistbox.settings()
    if not s["enabled"]:
        return {"enabled": False}
    try:
        lists = own_lists(handler._session(listener=True)["user"])
    except Exception:
        lists = None
    return {"enabled": True, "length": s["length"], "sound": _sound(), "history": playlistbox.history(uid, 5),
            "jobs": board().recent(uid, 3), "lists": lists}


def route_post(handler, path, body, error):
    uid = _listener(handler)
    if not playlistbox.settings()["enabled"]:
        raise error(403, "The playlist box is switched off on this server.")
    try:
        if path == "/api/box/plan":
            return {"job": board().start(body.get("request"), uid, body.get("scope"), body.get("n"))}
        if path == "/api/box/job":
            j = board().get(body.get("job"), uid)
            if not j:
                raise error(404, "That search is gone. Run it again.")
            return j
        if path == "/api/box/save":
            return board().save(body.get("job"), uid, body.get("drop") or [])
        if path == "/api/box/delete":
            user = handler._session(listener=True)["user"]
            name = delete_list(user, body.get("id"))
            return {"ok": True, "message": "Deleted %s." % name, "lists": own_lists(user)}
    except ValueError as e:
        raise error(400, str(e))
    except RuntimeError as e:
        raise error(502, "Navidrome didn't take the playlist: %s" % str(e)[:160])
    raise error(404, "Not found.")
