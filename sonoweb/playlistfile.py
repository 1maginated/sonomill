r"""Playlists from a file (23 Dec 2026, roadmap item 52): Spotify's own data download, or a CSV from any playlist exporter.

  POST /api/home/playlist-file {lists: [{name, from, tracks: [[artist, title, album, seconds], ...]}]}

The browser reads the file (static/playlistfile.js) and sends only the names of the songs in the playlists the listener ticked.
Each becomes one of their source playlists (platform "file"), matched to YouTube Music songs by the usual sync
(sonomill/ops/playlist_sync.read_file_list). A list with the name of one that came from a file before replaces its songs, so a
newer file is an update. The names stay in sources/<uid>/<id>.tracks.json until the playlist is removed.
"""
import json
import re
import time
from pathlib import Path

MAX_BYTES = 6_000_000
MAX_LISTS = 50
MAX_TRACKS = 5000
KINDS = {"spotify": "Spotify's file", "csv": "CSV file"}


def _text(v, n):
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", v if isinstance(v, str) else "")).strip()[:n]


def clean(lists):
    """The browser's lists, checked: [{name, from, tracks}], songs without a title or an artist left out. ValueError if none."""
    out = []
    for d in lists if isinstance(lists, list) else []:
        if not isinstance(d, dict) or not isinstance(d.get("tracks"), list):
            continue
        rows, seen = [], set()
        for r in d["tracks"]:
            if not isinstance(r, list) or len(r) < 2:
                continue
            artist, title = _text(r[0], 200), _text(r[1], 200)
            album = _text(r[2], 200) if len(r) > 2 else ""
            secs = r[3] if len(r) > 3 and isinstance(r[3], (int, float)) and not isinstance(r[3], bool) and 0 < r[3] < 36000 else 0
            key = (artist.lower(), title.lower())
            if not artist or not title or key in seen:
                continue
            seen.add(key)
            rows.append([artist, title, album, int(secs)])
        name = re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|]', " ", _text(d.get("name"), 200))).strip()[:60]
        if rows and name:
            out.append({"name": name, "from": d.get("from") if d.get("from") in KINDS else "csv", "tracks": rows[:MAX_TRACKS]})
    if not out:
        raise ValueError("No playlist with songs was found in that file.")
    if len(out) > MAX_LISTS:
        raise ValueError("Pick at most %d playlists at a time." % MAX_LISTS)
    return out


def save(uid, lists, cfg, now=None):
    """Add or update this listener's playlists from a file. -> message. ValueError with a plain message when refused, and
    then nothing is written."""
    from sonoweb import mydash
    from sonomill.core import durable
    if not cfg["self_sources"] or not cfg["playlist_files"]:
        raise ValueError("Adding playlists from a file is switched off on this server. Ask the admin.")
    lists, now = clean(lists), now or time.time()
    u, sm, A = mydash._users(), mydash._srcmod(), mydash._admin()
    if sm is None:
        raise ValueError("This server can't add playlists right now.")
    raw = mydash._read_json(u.CONFIG, {}) or {}
    rec = next((r for r in raw.get("users") or [] if isinstance(r, dict) and r.get("uid") == uid), None)
    if rec is None:
        raise ValueError("Your login isn't set up as a Sonomill listener yet.")
    srcs = rec.setdefault("sources", [])
    fold = lambda n: sm._mirror_base(uid, n).rstrip(" .").casefold()
    byname = {fold(s.get("name") or "YouTube - %s" % s.get("id")): s for s in srcs}
    plan, new = {}, []
    for l in lists:
        old = byname.get(fold(l["name"]))
        if old is not None and old.get("platform") != "file":
            raise ValueError("You already have a playlist called %s that isn't from a file. Untick it or remove that one first." % l["name"])
        if old is None:
            used, n = {s.get("id") for s in srcs}, 2
            while "p%d" % n in used:
                n += 1
            old = {"platform": "file", "id": "p%d" % n, "role": "extra", "cookies": False, "name": l["name"]}
            if uid == u.OWNER_UID:
                import sonopaths
                shown = sm.mirror_name(uid, l["name"], old["id"])
                if any(f.stem.lower() == shown.lower() for f in Path(str(sonopaths.LIB)).glob("*.m3u8")):
                    raise ValueError("A list called %s already exists in your library. Untick it, or rename one of them." % shown)
            srcs.append(old)
            byname[fold(l["name"])] = old
            new.append(old["id"])
        plan[old["id"]] = l
    if new and len(srcs) > cfg["max_sources"]:
        free = max(0, cfg["max_sources"] - (len(srcs) - len(new)))
        raise ValueError("This server allows %d playlists each, so you can add %d more. Tick fewer, or ask the admin for more." % (cfg["max_sources"], free))
    for sid, l in plan.items():
        f = sm.tracks_file(uid, sid)
        f.parent.mkdir(parents=True, exist_ok=True)
        durable.atomic_write_json(str(f), dict(l, added=int(now)))
        if sid in new:                               # an id used before by a removed playlist: its old songs aren't this one's
            for p in sm._paths(uid, sid):
                p.unlink(missing_ok=True)
        _found(sm, uid, sid).unlink(missing_ok=True)
    if new:
        sec = A._load(u.SECRETS)
        for sid in new:
            sec.setdefault(uid, {}).setdefault("sources", {})[sid] = "file:%s/%s" % (uid, sid)
        A._save(u.SECRETS, sec, True, "playlist files for %s (listener page)" % uid)
        A._save(u.CONFIG, raw, True, "playlist files for %s (listener page)" % uid)
    mydash._fresh()
    n, k = len(new), len(plan) - len(new)
    said = " and ".join(x for x in ("added %d playlist%s" % (n, "" if n == 1 else "s") if n else "",
                                    "updated %d" % k if k else "") if x)
    return said[0].upper() + said[1:] + ". Sonomill looks the songs up a few at a time, so a long playlist takes a while to fill."


def _found(sm, uid, sid):
    from sonomill.ops import playlist_sync
    return playlist_sync.found_path(sm.tracks_file(uid, sid))


def forget(uid, sid):
    from sonoweb import mydash
    sm = mydash._srcmod()
    if sm is not None and hasattr(sm, "tracks_file"):
        sm.tracks_file(uid, sid).unlink(missing_ok=True)
        _found(sm, uid, sid).unlink(missing_ok=True)


def label(uid, cards, sm):
    """What a card from a file says: where it came from, when, and how many of its songs were found so far."""
    from sonomill.ops import playlist_sync
    for c in cards:
        if c["platform"] != "file" or not hasattr(sm, "tracks_file"):
            continue
        d = playlist_sync.load_file_list(sm.tracks_file(uid, c["id"]))
        c["platform_name"] = KINDS.get(d.get("from"), "File")
        if not d:
            c.update(state="bad", text="Its file is gone. Remove it and add it again.")
            continue
        n = playlist_sync.load_cache(_found(sm, uid, c["id"]))
        t = "%d songs, added %s." % (len(d["tracks"]), time.strftime("%d %b %Y", time.localtime(d.get("added") or 0)).lstrip("0"))
        if not n:
            c.update(state="waiting", text=t + " Looking them up starts within a few minutes.")
            continue
        t += " %d found on YouTube Music" % n.get("matched", 0)
        t += ", %d still to look up" % n["waiting"] if n.get("waiting") else ""
        t += ", %d not found" % n["missed"] if n.get("missed") else ""
        c.update(state="waiting" if n.get("waiting") else "ok", text=t + ".")
    return cards


def upload(handler, settings, api_error, log=None):
    from sonoweb import mydash
    s = handler._session(listener=True)
    if not settings.dash()["enabled"]:
        raise api_error(403, "The Home tab is switched off on this server.")
    uid = s["user"]["uid"]
    n = handler._content_length(MAX_BYTES)
    data = handler.rfile.read(n) if n else b""
    if len(data) != n:
        raise api_error(400, "Bad request.")
    try:
        body = json.loads(data or b"{}")
    except ValueError:
        raise api_error(400, "Bad request.")
    try:
        msg = save(uid, body.get("lists") if isinstance(body, dict) else None, settings.dash())
    except ValueError as e:
        raise api_error(400, str(e))
    if log:
        log("playlists from a file for %s" % s["user"]["username"])
    return {"ok": True, "message": msg, "sources": mydash.sources(uid)}
