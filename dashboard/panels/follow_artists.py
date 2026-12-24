"""Library > Following (19 Dec 2026, roadmap 53 step 2): follow artists and see their new releases (pages/following.js).

Data: digest/follows.json and digest/new-releases.json, kept by sonomill/ops/follow.py (docs/designs/follow-artists-53.md).
The nightly run looks for new releases (run-digest.ps1 and the scheduler's nightly-digest job, step "follow"); Check now
does the same in the background. Following and unfollowing only change the follow list, and Clear only takes releases off
the list (they stay seen, so they never come back), so none of these asks first. Nothing here downloads: getting a
release is step 3.

Roadmap 54 step 2 (19 Dec 2026): for people who already run Lidarr. Once its address and key are in Settings > Services &
keys, the page offers the switch "Get albums with Lidarr" (sonomill/ops/lidarr.py, config.json "lidarr_albums", off by
default). With it on, each release has "Get with Lidarr", which asks Lidarr to want that album and search for it now, and
the list shows what Lidarr is doing with the albums sent to it.

Roadmap 53 step 3 (21 Dec 2026): without Lidarr, a release that is out has "Get it". It runs
`python -m sonomill.ops.follow get <rg>` in the background (sonomill/ops/release_get.py): the release's track list from
MusicBrainz, each song found on YouTube Music and filed in the request queue as the owner's request, so it arrives like
any requested song, one at a time inside the server's request limits. The admin pressed it for that one release, so it
doesn't ask again (like Get with Lidarr). One background job at a time: a check or one release.

Roadmap 53 step 4 (21 Dec 2026): each followed artist has "Get new releases by themselves" (off by default). With it on,
the check that follows (nightly, or Check now) gets that artist's releases that are out and not in the library, through
Lidarr when its switch is on and the request queue otherwise (release_get.auto_get). It changes only the follow list and
the admin turns it on for one artist, so it doesn't ask first; the page says what it will do.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import os
import re
import subprocess
import time

import common as c

ID = "follow_artists"
TITLE = "Following"
ORDER = 36
TTL = 15
PAGE, TAB, SLOT, ICON = "library", "follow", "main", "users"

LIST_MAX = 300
NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_job = {"p": None, "t": 0.0, "rg": "", "disco": ""}


def _f():
    from sonomill.ops import follow
    return follow


def _disco():
    from sonomill.ops import discography
    return discography


def _digest():
    return _P(c.DIGEST)


def log_file():
    return _digest() / "follow-check.log"


def running() -> bool:
    p = _job["p"]
    return bool(p and p.poll() is None)


def _tail(n=4):
    try:
        lines = log_file().read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return [line for line in lines if line.strip()][-n:]


STATE_TTL = 60
STATE_MAX = 20            # albums whose Lidarr state is read per refresh, newest first
_states = {}              # rg -> (time read, state key)


def _lid():
    from sonomill.ops import lidarr
    return lidarr


def lidarr_view(items, now=None, client=None):
    """{"configured", "on", "states": {rg: label}} for the page. States are read only for releases sent to Lidarr, and
    each at most once a minute; when Lidarr doesn't answer they are left out."""
    L = _lid()
    keys = L.settings()
    out = {"configured": L.configured(keys), "on": L.switch_on(keys), "states": {}}
    if not out["configured"]:
        return out
    now = now or time.time()
    sent = [i["rg"] for i in items if isinstance(i.get("lidarr"), dict) and i.get("rg")][:STATE_MAX]
    lid = client
    for rg in sent:
        hit = _states.get(rg)
        if not hit or now - hit[0] > STATE_TTL:
            try:
                lid = lid or L.Lidarr(*keys)
                hit = _states[rg] = (now, lid.album_state(rg))
            except Exception:
                break                                     # Lidarr unreachable: show the last known states only
        out["states"][rg] = L.STATES.get(hit[1], "")
    return out


def get():
    f = _f()
    artists = f.load(_digest()).get("artists") or []
    rep = f.load_report(_digest())
    items = [i for i in rep.get("items") or [] if isinstance(i, dict)]
    out = [i for i in items if not i.get("upcoming")]
    data = {"artists": [{"id": a.get("id"), "name": a.get("name"), "about": a.get("about") or "", "since": a.get("since"),
                         "auto": bool(a.get("auto"))} for a in artists],
            "items": items[:LIST_MAX], "more": max(0, len(items) - LIST_MAX), "at": rep.get("at"),
            "failed": rep.get("failed") or [], "running": running(), "log": _tail() if running() or _job["t"] else [],
            "getting": _job["rg"] if running() else ""}
    try:
        data["lidarr"] = lidarr_view(items)
    except Exception:
        data["lidarr"] = {"configured": False, "on": False, "states": {}}
    # Roadmap 53 step 4b (21 Dec 2026): per followed artist, how many albums a discography fill got, and the one running.
    data["disco"] = _disco().summary(_digest())
    data["filling"] = _job.get("disco", "") if running() else ""
    if not artists:
        return {"status": "info", "summary": "Not following anyone yet", "data": data,
                "blocks": [{"type": "text", "text": "Follow an artist on Library > Following to hear about new releases."}]}
    summary = "%d new release%s from %d followed artist%s" % (len(out), "" if len(out) == 1 else "s", len(artists),
                                                             "" if len(artists) == 1 else "s")
    return {"status": "warn" if data["failed"] else "ok", "summary": summary, "data": data,
            "blocks": [{"type": "stats", "items": [c.stat("Following", len(artists)), c.stat("New releases", len(out))]}]}


def _start(ctx, rg="", disco="", songs=None, picked=False):
    """A check, with rg the songs of one release (step 3; songs: only those), or with disco an artist's discography fill
    (step 4b; picked: only what was chosen, step 4c), in the background. One job at a time."""
    lf = log_file()
    lf.parent.mkdir(parents=True, exist_ok=True)
    if disco:
        mod, args, what = "sonomill.ops.discography", ["get", disco] + (["--picked"] if picked else []), "discography %s" % disco
    else:
        mod, args, what = "sonomill.ops.follow", (["get", rg] + (["--songs", ",".join(songs)] if songs else []) if rg else ["check"]), ("get %s" % rg if rg else "check")
    with open(lf, "a", encoding="utf-8") as log:
        log.write("\n[%s] %s started\n" % (time.strftime("%Y-%m-%d %H:%M"), what))
        log.flush()
        _job.update(p=subprocess.Popen([_sys.executable, "-m", mod] + args, cwd=str(c.NAV),
                                       stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NO_WIN,
                                       env=dict(os.environ, PYTHONIOENCODING="utf-8")),
                    t=time.time(), rg=rg, disco=disco)
    ctx.log("following: %s started" % what)


def _name(body):
    v = str(body.get("name") or "").strip()
    if not v or len(v) > 200 or re.search(r"[\x00-\x1f\x7f]", v):
        raise ValueError("Type an artist's name.")
    return v


def act(action, body, ctx):
    """find {name}: MusicBrainz artists with that name (namesakes told apart by MusicBrainz's own note).
    follow {id, name}: follow that artist from today. unfollow {id}. check: look for new releases now, in the background.
    clear {rg}: take one release off the list; clear_all: take them all off. None of these downloads or asks first.
    lidarr_switch {value: on|off}: the "Get albums with Lidarr" switch. lidarr_get {rg}: ask Lidarr to get that release
    (only with the switch on); the admin pressed the button for that one album, so it doesn't ask again.
    get {rg, songs?}: request that release's songs, or only the ones chosen, through the request queue, in the
    background (step 3). songs {rg}: a release's songs, to choose from. albums {id}: a followed artist's studio albums, to
    choose from. discography {id, albums: {rg: null | [song ids]}}: get exactly those (step 4c); without albums it counts
    and asks, then gets every album not in the library (step 4b).
    auto {id, value: on|off}: "Get new releases by themselves" for one followed artist (step 4)."""
    body = body if isinstance(body, dict) else {}
    f = _f()
    try:
        if action == "find":
            hits = f.find(_name(body))
            return 200, {"ok": True, "artists": hits,
                         "message": "" if hits else "MusicBrainz has no artist by that name. Check the spelling."}
        if action == "follow":
            mbid = str(body.get("id") or "")
            if not f.MBID_RE.match(mbid):
                return 400, {"error": "Pick the artist from the list."}
            e = f.add(name=str(body.get("name") or "")[:200], mbid=mbid, digest=_digest())
            ctx.log("following: %s" % e["name"][:120])
            return 200, {"ok": True, "artist": e, "message": "Following %s. Releases from today on show up here." % e["name"]}
        if action == "unfollow":
            mbid = str(body.get("id") or "")
            if not f.MBID_RE.match(mbid):
                return 400, {"error": "Pick the artist from the list."}
            if not f.remove(mbid, _digest()):
                return 404, {"error": "Not following that artist."}
            ctx.log("following: stopped %s" % mbid)
            return 200, {"ok": True, "message": "Stopped following. Their releases already on the list stay until you clear them."}
        if action == "check":
            if running():
                return 409, {"error": "A check is already running."}
            if not f.load(_digest()).get("artists"):
                return 400, {"error": "Follow an artist first."}
            _start(ctx)
            return 200, {"ok": True, "running": True, "message": "Looking for new releases. The list updates when it ends."}
        if action == "clear":
            rg = str(body.get("rg") or "")
            if not f.MBID_RE.match(rg):
                return 400, {"error": "Pick a release from the list."}
            n = f.clear([rg], _digest())
            return 200, {"ok": True, "changed": bool(n), "message": "Cleared." if n else "Already gone."}
        # Roadmap 53 step 4b (21 Dec 2026): "Fill in the discography" for one followed artist. The count comes first and
        # the admin confirms it (it can mean hundreds of songs); then the albums not in the library go to Lidarr or the
        # request queue in the background (sonomill/ops/discography.py).
        if action == "songs":
            rg = str(body.get("rg") or "")
            if not f.MBID_RE.match(rg):
                return 400, {"error": "Pick an album from the list."}
            from sonomill.ops import release_get
            tr = release_get.release_tracks(rg, f._mb_default)
            if tr is None:
                return 503, {"error": "MusicBrainz didn't answer just now."}
            return 200, {"ok": True, "songs": [{"id": t["id"], "title": t["title"], "duration": t["duration"]} for t in tr]}
        if action == "albums":
            mbid = str(body.get("id") or "")
            if not f.MBID_RE.match(mbid):
                return 400, {"error": "Pick the artist from the list."}
            D = _disco()
            p = D.plan(mbid, _digest())
            return 200, {"ok": True, "name": p["name"], "albums": p["albums"], "max": D.MAX_ALBUMS, "lidarr": _lid().switch_on(),
                         "message": "" if p["count"] else "MusicBrainz lists no studio albums by %s." % p["name"]}
        if action == "discography":
            mbid = str(body.get("id") or "")
            if not f.MBID_RE.match(mbid):
                return 400, {"error": "Pick the artist from the list."}
            if running():
                return 409, {"error": "Still busy with the last job. Try again when it ends."}
            D = _disco()
            if "albums" in body:                    # step 4c: the page showed the albums and the admin ticked these
                a = D._followed(mbid, _digest())
                picks = D.check_picks(body["albums"])
                D.save_pick(mbid, picks, _digest())
                _start(ctx, disco=mbid, picked=True)
                return 200, {"ok": True, "running": True, "message": "Getting %d album%s by %s. The log below shows each one." % (
                    len(picks), "" if len(picks) == 1 else "s", a["name"])}
            p = D.plan(mbid, _digest())
            if not p["todo"]:
                return 200, {"ok": True, "message": "Nothing to get: %s." % (
                    "every one of %s's %d studio albums seems to be in your library or was requested before" % (p["name"], p["count"])
                    if p["count"] else "MusicBrainz lists no studio albums by %s" % p["name"])}
            ctx.need_confirm(body, D.sentence(p, _lid().switch_on()))
            _start(ctx, disco=mbid)
            return 200, {"ok": True, "running": True,
                         "message": "Getting %d album%s by %s. The log below shows each one." % (p["todo"], "" if p["todo"] == 1 else "s", p["name"])}
        if action == "lidarr_switch":
            v = body.get("value")
            if v not in (True, False, "on", "off"):
                return 400, {"error": "Pick on or off."}
            L = _lid()
            if not L.configured():
                return 400, {"error": "Add Lidarr's address and API key under Settings > Services and keys first."}
            on = v in (True, "on")
            L.set_switch(on)
            ctx.log("following: get albums with Lidarr %s" % ("on" if on else "off"))
            return 200, {"ok": True, "on": on, "message": "New releases can go to Lidarr now." if on else
                         "Lidarr is off for new releases. Albums already sent to it stay there."}
        if action == "lidarr_get":
            rg = str(body.get("rg") or "")
            if not f.MBID_RE.match(rg):
                return 400, {"error": "Pick a release from the list."}
            if not any(i.get("rg") == rg for i in f.load_report(_digest()).get("items") or []):
                return 404, {"error": "That release isn't on the list any more."}
            L = _lid()
            if not L.switch_on():
                return 400, {"error": "Turn on Get albums with Lidarr first."}
            try:
                msg = L.Lidarr().request_album(rg)
            except L.LidarrError as e:
                return 502, {"error": str(e)[:300]}
            f.mark(rg, {"lidarr": {"at": int(time.time()), "msg": msg[:300]}}, _digest())
            _states.pop(rg, None)
            ctx.log("following: sent %s to Lidarr" % rg)
            return 200, {"ok": True, "message": msg}
        if action == "get":
            rg = str(body.get("rg") or "")
            if not f.MBID_RE.match(rg):
                return 400, {"error": "Pick a release from the list."}
            hit = next((i for i in f.load_report(_digest()).get("items") or [] if i.get("rg") == rg), None)
            if hit is None:
                return 404, {"error": "That release isn't on the list any more."}
            if hit.get("upcoming"):
                return 400, {"error": "That release isn't out yet."}
            if running():
                return 409, {"error": "Still busy with the last one. Try again when it ends."}
            _start(ctx, rg, songs=None if body.get("songs") is None else _disco().check_songs(body["songs"]))
            return 200, {"ok": True, "running": True,
                         "message": "Looking up its songs. They go to the request queue and arrive one at a time."}
        if action == "auto":
            mbid = str(body.get("id") or "")
            v = body.get("value")
            if not f.MBID_RE.match(mbid) or v not in (True, False, "on", "off"):
                return 400, {"error": "Pick the artist from the list."}
            a = f.set_auto(mbid, v in (True, "on"), _digest())
            if a is None:
                return 404, {"error": "Not following that artist."}
            ctx.log("following: %s by themselves %s" % (mbid, "on" if a.get("auto") else "off"))
            return 200, {"ok": True, "auto": bool(a.get("auto")), "message": (
                "%s's new releases now arrive by themselves after each check, a few a night." % a["name"]) if a.get("auto")
                else "%s's new releases wait for Get it again." % a["name"]}
        if action == "clear_all":
            n = f.clear(None, _digest())
            ctx.log("following: cleared %d" % n)
            return 200, {"ok": True, "message": "Cleared %d release%s." % (n, "" if n == 1 else "s")}
    except ValueError as e:
        return 400, {"error": str(e)[:300]}
    except f.NoAnswer as e:                   # 22 Dec 2026 (roadmap 70): didn't answer, which isn't "no such artist"
        return 503, {"error": str(e), "no_answer": True}
    except Exception as e:                    # MusicBrainz unreachable and the like
        if type(e).__name__ == "_Confirm":    # the server's "ask the admin first" (discography), not an error
            raise
        return 502, {"error": "MusicBrainz couldn't be asked just now (%s). Try again in a minute." % type(e).__name__}
    return 404, {"error": "unknown action"}
