r"""Playlist box (30 Nov 2026, section B #18): data and actions for Library > Playlist box (static/app/js/pages/playlistbox.js).

The page: a text box ("music to read Blue Lock to"), who it is for, the scope (their likes and playlists, or the whole
library they can open) and a length. "Find songs" runs playlistbox.plan() in a background thread (the model can take
30-90 s on this CPU); the page polls the "job" action. Nothing is written until "Save to Navidrome", which writes only a
"[Box] <title>" playlist owned by that listener (playlistbox.write_playlist). The listener may untick songs first.
Also shows AudioMuse-AI's status (the separate sound-analysis service) and can start its library scan.

Actions (the dashboard gate, this PC or the tailnet plus X-Dash, runs in server.py first):
  plan   {request, uid, scope, n}   -> {job}          start a search; one at a time per listener
  job    {job}                      -> the job state   {state: running|done|failed, log, result?, error?}
  save   {job, drop: [song ids]}    -> {name, count}   write the playlist
  scan   {}                         -> AudioMuse's answer   start/continue the library scan (background, in AudioMuse)
  switch {enabled?, knowledge?}     -> settings        the on/off switch and the world-knowledge source, in config.json
"""
import json
import os
import sys
import threading
import time

import common as c

if str(c.NAV) not in sys.path:
    sys.path.append(str(c.NAV))

ID = "playlistbox"
TITLE = "Playlist box"
ORDER = 46
TTL = 20
PAGE, TAB, SLOT, ICON = "library", "playlist", "main", "music"

# kept on `common`, which never reloads, so a hot reload of this panel keeps running searches
_CFG_LOCK = c.__dict__.setdefault("_playlistbox_cfg_lock", threading.Lock())


def _board():
    b = c.__dict__.get("_playlistbox_board")
    if b is None:
        b = c.__dict__.setdefault("_playlistbox_board", _box().JobBoard())
    return b


class _Bad(Exception):
    pass


_BOX = {"mt": None}


def _box():
    """C:\\navidrome\\playlistbox.py, re-imported when the file changes. 30 Nov 2026 fix: the dashboard process had imported an
    older copy (before JobBoard existed), so every refresh failed with "module 'playlistbox' has no attribute 'JobBoard'"."""
    import importlib
    import playlistbox
    f = c.NAV / "playlistbox.py"
    try:
        mt = f.stat().st_mtime
    except OSError:
        return playlistbox
    if _BOX["mt"] is None and hasattr(playlistbox, "JobBoard"):
        _BOX["mt"] = mt
    elif _BOX["mt"] != mt or not hasattr(playlistbox, "JobBoard"):
        playlistbox = importlib.reload(playlistbox)
        _BOX["mt"] = mt
    return playlistbox


def _listeners():
    import users
    out = []
    for r in users.all():
        if r.get("enabled", True):
            out.append({"uid": r["uid"], "name": r.get("display") or r["uid"], "owner": r["uid"] == users.OWNER_UID})
    return out


def get():
    box = _box()
    s = box.settings(refresh=True)
    from audiomuse_client import Client, scan_status
    am = scan_status(Client(s["audiomuse_url"]))
    jobs = _board().recent()
    hist = {}
    for l in _listeners():
        h = box.history(l["uid"], 5)
        if h:
            hist[l["uid"]] = h
    summary = "on" if s["enabled"] else "off"
    if s["enabled"] and not am["up"]:
        summary += ", sound search down"
    return {"status": "ok", "summary": "playlist box " + summary, "blocks": [],
            "data": {"enabled": s["enabled"], "knowledge": s["knowledge"], "model": s["model"], "length": s["length"],
                     "rerank": s["rerank"], "audiomuse": am, "listeners": _listeners(), "jobs": jobs, "history": hist}}


def _plan(body):
    box = _box()
    if not box.settings()["enabled"]:
        raise _Bad("The playlist box is off. Turn it on first.")
    uid = str(body.get("uid") or "")
    if uid not in {l["uid"] for l in _listeners()}:
        raise _Bad("Pick who the playlist is for.")
    try:
        return 202, {"job": _board().start(body.get("request"), uid, body.get("scope"), body.get("n"))}
    except ValueError as e:
        raise _Bad(str(e))


def _job(body):
    j = _board().get(body.get("job"))
    if not j:
        return 404, {"error": "That search is gone (the dashboard restarted or it is over an hour old). Run it again."}
    return 200, j


def _save(body, ctx):
    try:
        out = _board().save(body.get("job"), drop=body.get("drop") or [])
    except ValueError as e:
        raise _Bad(str(e))
    ctx.log("playlist box saved %s (%d songs)" % (out.get("name"), out.get("count", 0)))
    return 200, out


def _scan(ctx):
    from audiomuse_client import Client, Unavailable
    try:
        r = Client(_box().settings()["audiomuse_url"]).start_scan()
    except Unavailable as e:
        raise _Bad("AudioMuse is not running: %s" % e)
    ctx.log("AudioMuse scan started")
    return 202, r if isinstance(r, dict) else {"ok": True}


def _switch(body, ctx):
    box = _box()
    with _CFG_LOCK:
        cfg_path = box.CONFIG_FILE
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            cfg = {}
        except ValueError:
            raise _Bad("dashboard\\config.json cannot be read; nothing changed.")
        blk = dict(cfg.get("playlist_box") or {})
        if "enabled" in body:
            blk["enabled"] = bool(body["enabled"])
        if "knowledge" in body:
            if body["knowledge"] not in ("wikipedia", "big_model", "off"):
                raise _Bad("knowledge must be wikipedia, big_model or off")
            blk["knowledge"] = body["knowledge"]
        cfg["playlist_box"] = blk
        tmp = cfg_path.with_suffix(".json.tmp-playlistbox")
        tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, cfg_path)
    ctx.log("playlist box settings: %s" % blk)
    s = box.settings(refresh=True)
    return 200, {"enabled": s["enabled"], "knowledge": s["knowledge"]}


def act(action, body, ctx):
    try:
        if action == "plan":
            return _plan(body)
        if action == "job":
            return _job(body)
        if action == "save":
            return _save(body, ctx)
        if action == "scan":
            return _scan(ctx)
        if action == "switch":
            return _switch(body, ctx)
        return 404, {"error": "unknown action"}
    except _Bad as e:
        return 400, {"error": str(e)}
    except RuntimeError as e:
        return 502, {"error": str(e)[:300]}
