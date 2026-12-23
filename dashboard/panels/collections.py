"""Shared collections (17 Dec 2026, roadmap item 48d step 1): Listeners > Collections (static/app/js/pages/collections.js).

An admin shares a music folder with chosen listeners. Each collection is one Navidrome library that only the people
switched on can see, next to their own library. Step 2 adds a Mixes choice per collection and per person, step 3 an
optional playlist of the whole collection in each person's library (off by default). The work is done by
shared_collections.py: mirroring a big folder can take minutes, so it runs as a child process and its last lines show here.
Every change asks first; the admin's own folder is never written to.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import os
import subprocess
import time

import common as c

ID = "collections"
TITLE = "Shared collections"
ORDER = 62
TTL = 30
PAGE, TAB, SLOT, ICON = "listeners", "collections", "main", "folder-open"

NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_job = {"p": None, "what": None, "t": 0.0}


def _sc():
    import importlib
    from sonomill.accounts import shared as shared_collections
    return importlib.reload(shared_collections)


def _users():
    from sonomill.core import users
    return users


def _log_file():
    import sonopaths
    return _P(sonopaths.DIGEST) / "shared-collections.log"


def _running():
    p = _job["p"]
    return bool(p and p.poll() is None)


def _start(args, what, ctx):
    """One shared_collections.py run in the background; its output goes to the log this page shows."""
    if _running():
        raise _Busy()
    f = _log_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "a", encoding="utf-8") as log:
        log.write("\n[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M"), what))
        log.flush()
        _job.update(p=subprocess.Popen([sys_executable(), str(c.NAV / "shared_collections.py")] + args, cwd=str(c.NAV),
                                       stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NO_WIN,
                                       env=dict(os.environ, PYTHONIOENCODING="utf-8")),
                    what=what, t=time.time())
    ctx.log("shared collections: " + what)


def sys_executable():
    return _sys.executable


def _run(args, timeout=120):
    """A quick shared_collections.py step (grants), waited for. Returns (exit code, output lines)."""
    try:
        p = subprocess.run([sys_executable(), str(c.NAV / "shared_collections.py")] + args, cwd=str(c.NAV),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                           creationflags=NO_WIN, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        out = (p.stdout or "") + (p.stderr or "")
        return p.returncode, [l for l in out.splitlines() if l.strip()][-30:]
    except subprocess.TimeoutExpired:
        return 124, ["timed out after %d s" % timeout]


def _tail(n=12):
    try:
        lines = _log_file().read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return [l for l in lines if l.strip()][-n:]


class _Busy(Exception):
    pass


def _people():
    U = _users()
    out = []
    for r in U._records():
        uid = r.get("uid")
        if not uid:
            continue
        out.append({"uid": uid, "display": r.get("display") or uid, "owner": uid == U.OWNER_UID,
                    "enabled": bool(r.get("enabled", True))})
    if not any(p["owner"] for p in out):
        out.insert(0, {"uid": U.OWNER_UID, "display": "You", "owner": True, "enabled": True})
    out.sort(key=lambda p: (not p["owner"], p["display"].casefold()))
    return out


def get():
    try:
        sc = _sc()
        cols = sc.summary()
    except Exception as e:
        return {"status": "warn", "summary": "could not read shared-collections.json (%s)" % type(e).__name__, "blocks": [],
                "data": {"collections": [], "people": [], "error": str(e)[:200]}}
    gone = [x["name"] for x in cols if not x["source_ok"]]
    alerts = [{"level": "warn", "text": "Shared collection folder missing: %s" % ", ".join(gone), "link": "#/listeners/collections"}] if gone else []
    data = {"collections": cols, "people": _people(), "running": _running(), "job": _job["what"] if _running() else None,
            "log": _tail(), "listeners_folder": str(sc.listeners_root() / sc.SHARED)}
    return {"status": "warn" if gone else "ok",
            "summary": "%d shared collection(s)" % len(cols) if cols else "No shared collections",
            "alerts": alerts, "data": data,
            "blocks": [{"type": "kv", "items": [[x["name"], "%d songs, %d people" % (x["songs"], len(x["listeners"]))] for x in cols]}]}


def feed():
    try:
        res = get()
    except Exception:
        return {}
    return {"alerts": [dict(a, tier="attention") for a in res.get("alerts") or []]}


def _names(uids):
    by = {p["uid"]: ("you" if p["owner"] else p["display"]) for p in _people()}
    names = [by.get(u, u) for u in uids]
    if not names:
        return "nobody yet"
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _count(source):
    """Songs in the folder and whether linking them needs a copy (another drive), for the question before Add."""
    sc = _sc()
    n, size = 0, 0
    for d, dirs, files in os.walk(source):
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        for f in files:
            if os.path.splitext(f)[1].lower() in sc.AUDIO:
                n += 1
                try:
                    size += os.path.getsize(os.path.join(d, f))
                except OSError:
                    pass
    base = sc.listeners_root()
    copy = base.exists() and not sc._same_drive(str(source), str(base))
    return n, size, copy


MIX_WORDS = {"never": "Their mixes stay as they are.",
             "played": "Only the songs they play or like from it reach their mixes.",
             "like": "Its songs reach their mixes like their own music."}
MIX_LABEL = {"never": "never", "played": "only what they play", "like": "like their own music"}
LIST_WORDS = {True: "A playlist with every song of it shows up in their library after Navidrome's next scan.",
              False: "No playlist of it; its songs stay in Albums, Artists and Songs."}


def _lists(ctx, what):
    """Write the playlists now (quick) so the next Navidrome scan picks them up; the nightly run does it too."""
    code, lines = _run(["lists", "--apply"])
    ctx.log("shared collection %s" % what)
    if code:
        return 200, {"ok": False, "message": "Saved, but the playlists weren't written yet. The nightly run tries again.", "lines": lines}
    return 200, {"ok": True, "message": "Saved. The playlist changes show up after Navidrome's next scan.", "lines": lines}


def _onoff(v):
    if v in (True, "on"):
        return True
    if v in (False, "off"):
        return False
    return "same" if v == "same" else None


def act(action, body, ctx):
    """add {name, source, listeners, new_listeners, mix} · member {id, uid, on} · new_listeners {id, on}
    · mix {id, mode, uid?} (no uid: the collection's choice; with uid: that person's, "same" to follow the collection)
    · playlist {id, value, uid?} (value on or off; with uid also "same")
    · update {id} · remove {id}.
    Each asks first (ctx.need_confirm). ctx.user is the admin who acts (logged)."""
    sc = _sc()
    try:
        if action == "add":
            name = " ".join(str(body.get("name") or "").split())
            if not name:
                raise sc.Refused("Give the collection a name, like Old country.")
            if any(x["name"].casefold() == name.casefold() for x in sc.collections()):
                raise sc.Refused("There is already a collection called %s." % name)
            src = sc.check_source(body.get("source"))
            who = [u for u in (body.get("listeners") or []) if isinstance(u, str)]
            mix = str(body.get("mix") or "never")
            if mix not in sc.MODES:
                raise sc.Refused("Pick never, played or like.")
            n, size, copy = _count(src)
            if not n:
                raise sc.Refused("%s holds no songs Sonomill can share." % src)
            ctx.need_confirm(body, "Share %s (%d songs from %s) with %s? Sonomill links the songs into Navidrome's listeners "
                             "folder and makes a library for them; your folder isn't changed.%s %s" % (
                                 name or "this collection", n, src, _names(who),
                                 (" It's on another drive, so Sonomill copies %.1f GB." % (size / 1e9)) if copy else "",
                                 MIX_WORDS[mix] + (" " + LIST_WORDS[True] if body.get("playlist") else "")))
            if _running():
                raise _Busy()
            rec = sc.add(name, str(src), who, bool(body.get("new_listeners")), mix, bool(body.get("playlist")))
            _start(["sync", "--apply"], "add %s" % rec["name"], ctx)
            return 200, {"ok": True, "message": "Added %s. Linking its songs now; Navidrome shows them after its next scan." % rec["name"]}
        if action == "member":
            data = sc.load()
            col = sc.find(data, str(body.get("id") or ""))
            uid, on = str(body.get("uid") or ""), bool(body.get("on"))
            if (uid in col["listeners"]) == on:
                return 200, {"ok": True, "message": "Nothing changed."}
            who = _names([uid])
            ctx.need_confirm(body, ("Give %s %s? It shows up in their player's Albums, Artists and Songs. " +
                                    MIX_WORDS[sc.mix_mode(col, uid)]
                                    if on else "Take %s away from %s? Their own music and mixes stay as they are.") % (
                                        (who, col["name"]) if on else (col["name"], who)))
            sc.set_member(col["id"], uid, on)
            code, lines = _run(["grant", "--apply"])
            ctx.log("shared collection %s: %s %s" % (col["id"], uid, "on" if on else "off"))
            if code:
                return 200, {"ok": False, "message": "Saved, but Navidrome wasn't updated yet. Press Update to try again.", "lines": lines}
            return 200, {"ok": True, "message": "%s %s %s." % (col["name"], "is now shared with" if on else "no longer goes to", who), "lines": lines}
        if action == "new_listeners":
            data = sc.load()
            col = sc.find(data, str(body.get("id") or ""))
            on = bool(body.get("on"))
            if bool(col["new_listeners"]) == on:
                return 200, {"ok": True, "message": "Nothing changed."}
            ctx.need_confirm(body, ("Give %s to everyone you add from now on? People already here keep their own switch."
                                    if on else "Stop giving %s to new listeners? People who have it keep it.") % col["name"])
            sc.set_new_listeners(col["id"], on)
            ctx.log("shared collection %s: new listeners %s" % (col["id"], "on" if on else "off"))
            return 200, {"ok": True, "message": "Saved."}
        if action == "mix":
            data = sc.load()
            col = sc.find(data, str(body.get("id") or ""))
            mode = str(body.get("mode") or "")
            uid = body.get("uid")
            if uid is None:
                if mode not in sc.MODES:
                    raise sc.Refused("Pick never, played or like.")
                if col["mix"] == mode:
                    return 200, {"ok": True, "message": "Nothing changed."}
                odd = [u for u in col["listeners"] if u in col["mixes"]]
                ctx.need_confirm(body, "Mixes for %s: %s, for everyone who has it%s? %s" % (
                    col["name"], MIX_LABEL[mode], (" except %s, who keep their own choice" % _names(odd)) if odd else "",
                    MIX_WORDS[mode]))
                sc.set_mix(col["id"], mode)
                ctx.log("shared collection %s: mixes %s" % (col["id"], mode))
            else:
                uid = str(uid)
                if mode != "same" and mode not in sc.MODES:
                    raise sc.Refused("Pick same, never, played or like.")
                now = col["mixes"].get(uid, "same")
                if now == mode:
                    return 200, {"ok": True, "message": "Nothing changed."}
                after = col["mix"] if mode == "same" else mode
                ctx.need_confirm(body, "Mixes for %s from %s: %s%s? %s" % (
                    _names([uid]), col["name"], MIX_LABEL[after], " (the collection's choice)" if mode == "same" else "",
                    MIX_WORDS[after]))
                sc.set_mix(col["id"], mode, uid)
                ctx.log("shared collection %s: mixes for %s %s" % (col["id"], uid, mode))
            return 200, {"ok": True, "message": "Saved. Mixes change with the next nightly run."}
        if action == "playlist":
            data = sc.load()
            col = sc.find(data, str(body.get("id") or ""))
            value = _onoff(body.get("value"))
            uid = body.get("uid")
            if uid is None:
                if not isinstance(value, bool):
                    raise sc.Refused("Pick on or off.")
                if col["playlist"] == value:
                    return 200, {"ok": True, "message": "Nothing changed."}
                odd = [u for u in col["listeners"] if u in col["playlists"]]
                ctx.need_confirm(body, "Playlist of %s: %s, for everyone who has it%s? %s" % (
                    col["name"], "on" if value else "off",
                    (" except %s, who keep their own choice" % _names(odd)) if odd else "", LIST_WORDS[value]))
                sc.set_playlist(col["id"], value)
                return _lists(ctx, "%s: playlist %s" % (col["id"], "on" if value else "off"))
            uid = str(uid)
            if value is None:
                raise sc.Refused("Pick same, on or off.")
            now = col["playlists"].get(uid, "same")
            if now == value:
                return 200, {"ok": True, "message": "Nothing changed."}
            after = col["playlist"] if value == "same" else value
            ctx.need_confirm(body, "Playlist of %s for %s: %s%s? %s" % (
                col["name"], _names([uid]), "on" if after else "off", " (the collection's choice)" if value == "same" else "",
                LIST_WORDS[after]))
            sc.set_playlist(col["id"], value, uid)
            return _lists(ctx, "%s: playlist for %s %s" % (col["id"], uid, value if value == "same" else ("on" if value else "off")))
        if action == "update":
            col = sc.find(sc.load(), str(body.get("id") or ""))
            ctx.need_confirm(body, "Bring %s up to date with %s? New songs are linked in and songs gone from the folder leave "
                             "everyone's player." % (col["name"], col["source"]))
            _start(["sync", "--apply"], "update %s" % col["name"], ctx)
            return 200, {"ok": True, "message": "Updating %s now." % col["name"]}
        if action == "remove":
            col = sc.find(sc.load(), str(body.get("id") or ""))
            ctx.need_confirm(body, "Stop sharing %s? It leaves the player of %s, and Navidrome forgets the plays and stars on "
                             "its songs. Your folder %s stays as it is." % (col["name"], _names(col["listeners"]), col["source"]))
            _start(["remove", col["id"], "--apply"], "remove %s" % col["name"], ctx)
            return 200, {"ok": True, "message": "Removing %s now." % col["name"]}
    except sc.Refused as e:
        return 400, {"error": str(e)}
    except _Busy:
        return 409, {"error": "Another collection change is still running. Try again when it finishes."}
    return 404, {"error": "unknown action"}
