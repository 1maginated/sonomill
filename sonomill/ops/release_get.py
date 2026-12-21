r"""release_get.py - get a followed artist's new release through song requests (roadmap 53 step 3, 21 Dec 2026).

On Library > Following the admin presses "Get it" on a release. Sonomill reads that release's track list from MusicBrainz
(one official release of the release group: the earliest dated one, with its tracks), finds each song on YouTube Music the
way playlist sync does (sonomill/ops/playlist_sync.score: every word of the song's name in the result, one of the artist's
words, the length within 10 s, no live or remix version unless the track is one), and files each match as a request in
the request queue (sonoweb/reqqueue.submit, kind "bulk", as the owner). From there it lands like any requested song: the
queue's worker downloads it one at a time, inside the server's hourly and storage limits, into the owner's library, and
lists it in the owner's "Requested" playlist.

The release on the list remembers what happened ({"get": {"at", "tracks", "requested", "missed", "msg"}}), so the page
shows it. A second press tries again; a song the queue already has is never downloaded twice (the queue dedupes on the
YouTube id).

    get(rg, ...)  -> {"ok", "tracks", "requested", "missed": [titles], "msg"}
    python -m sonomill.ops.follow get <release-group id>
"""
from __future__ import annotations

import re
import time

from sonomill.ops import follow, playlist_sync

MAX_TRACKS = 60          # a deluxe album; anything longer is a box set, which is step 4's discography work
SEARCH_N = 8
DAY = 86400
VID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def _credit(ac) -> str:
    """MusicBrainz artist-credit list -> "A feat. B" as written on the release."""
    out = []
    for c in ac or []:
        if isinstance(c, dict):
            out.append(str(c.get("name") or (c.get("artist") or {}).get("name") or "") + str(c.get("joinphrase") or ""))
    return "".join(out).strip()


def pick_release(releases) -> dict | None:
    """The release to take tracks from: official ones first, the earliest date first, then the one with more tracks."""
    def tracks(r):
        return sum(len(m.get("tracks") or []) for m in r.get("media") or [])
    usable = [r for r in releases or [] if isinstance(r, dict) and tracks(r)]
    if not usable:
        return None
    usable.sort(key=lambda r: (r.get("status") not in (None, "Official"), r.get("date") or "9999", -tracks(r)))
    return usable[0]


def release_tracks(rg, mb=follow._mb_default) -> list | None:
    """[{id (recording id), artist, title, duration (s)}] in disc and track order, or None when MusicBrainz didn't answer."""
    ans = mb("release", {"release-group": rg, "inc": "recordings+artist-credits", "limit": 25}, max_age=DAY)
    if not ans or ans.get("_error"):
        return None
    rel = pick_release(ans.get("releases"))
    if not rel:
        return []
    rel_artist = _credit(rel.get("artist-credit"))
    out, seen = [], set()
    for m in rel.get("media") or []:
        for t in m.get("tracks") or []:
            rec = t.get("recording") or {}
            rid = rec.get("id") or t.get("id")
            if not rid or rid in seen:
                continue
            seen.add(rid)
            ms = t.get("length") or rec.get("length") or 0
            out.append({"id": rid, "title": t.get("title") or rec.get("title") or "",
                        "artist": _credit(t.get("artist-credit") or rec.get("artist-credit")) or rel_artist,
                        "duration": int(ms) // 1000 if ms else 0})
            if len(out) >= MAX_TRACKS:
                return out
    return out


def best(track, search) -> dict | None:
    """The search row that fits the track best (playlist_sync's scoring), or None."""
    q = ("%s %s" % (track.get("artist") or "", playlist_sync.clean_title(track["title"]))).strip()
    top, hit = 0, None
    for cand in search(q, SEARCH_N) or []:
        if not VID_RE.match(str(cand.get("ext_id") or "")):
            continue
        s = playlist_sync.score(track, cand)
        if s > top:
            top, hit = s, cand
    return hit


def owner_user() -> dict:
    """The request queue's user for the owner: an admin, so no approval and no daily limit."""
    import users
    o = users.owner()
    return {"id": o.get("nd_user_id") or "owner", "username": o.get("nd_username") or o.get("display") or "owner",
            "uid": o.get("uid") or "u1", "is_admin": True}


def _submit_default(user, item):
    from sonoweb import reqqueue
    return reqqueue.submit(user, item, kind="bulk")


def request_release(rg, mb=follow._mb_default, search=None, submit=None, user=None, log=print) -> dict:
    """Any release group's songs into the request queue, listed or not (get() below for the new-release list, the
    discography fill in discography.py). -> {"ok", "tracks", "requested", "missed", "msg"}; no "tracks" key when
    MusicBrainz didn't answer."""
    search = search or playlist_sync._ytm_search
    submit = submit or _submit_default
    user = user or owner_user()
    tracks = release_tracks(rg, mb)
    if tracks is None:
        return {"ok": False, "msg": "MusicBrainz didn't answer. Try again in a minute."}
    if not tracks:
        return {"ok": False, "tracks": 0, "requested": 0, "missed": [],
                "msg": "MusicBrainz has no track list for this release yet. Try again in a few days."}
    requested, missed, refused = 0, [], ""
    for t in tracks:
        try:
            cand = best(t, search)
        except Exception as e:                   # a failed search counts as not found this time
            log("get: search failed for %s (%s)" % (t["title"], type(e).__name__))
            cand = None
        if not cand:
            missed.append(t["title"])
            continue
        it = dict(cand, source=cand.get("source") or "ytm")
        ok, ans = submit(user, it)
        if ok:
            requested += 1
            log("get: %s - %s -> %s" % (t["artist"], t["title"], ans.get("state")))
        else:
            refused = refused or str(ans.get("message") or "")
            missed.append(t["title"])
    n = len(tracks)
    if requested == n:
        msg = "All %d song%s requested. They arrive one at a time in your Requested playlist." % (n, "" if n == 1 else "s")
    elif requested:
        msg = "%d of %d songs requested. Not found on YouTube Music: %s." % (requested, n, ", ".join(missed[:5]) +
                                                                             (" and more" if len(missed) > 5 else ""))
    else:
        msg = refused or "None of its %d songs turned up on YouTube Music yet. Try again in a few days." % n
    return {"ok": bool(requested), "tracks": n, "requested": requested, "missed": missed[:20], "msg": msg}


def get(rg, digest=None, mb=follow._mb_default, search=None, submit=None, user=None, clock=time.time, log=print) -> dict:
    """Find the release's songs and file them as requests. Raises ValueError when the release isn't on the list."""
    item = next((i for i in follow.load_report(digest).get("items") or [] if i.get("rg") == rg), None)
    if item is None:
        raise ValueError("That release isn't on the list any more.")
    if item.get("upcoming"):
        raise ValueError("That release isn't out yet.")
    res = request_release(rg, mb, search, submit, user, log)
    if "tracks" in res:                          # MusicBrainz answered: the release remembers what happened
        follow.mark(rg, {"get": dict(res, at=int(clock()))}, digest)
    return res
