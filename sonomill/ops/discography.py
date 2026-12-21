r"""discography.py - fill in a followed artist's albums (roadmap 53 step 4b, 21 Dec 2026).

Library > Following follows an artist from today on: only releases from that day count as new (follow.py). This fills in
what came before, on the admin's word: "Fill in the discography" counts the artist's studio albums on MusicBrainz (the
same rule as follow.py: primary type Album, no live, compilation, remix, DJ mix, demo or soundtrack releases; EPs and
singles left out, the roadmap's "albums only"), says how many seem to be in the library already, and asks before it gets
the rest. Then, in the background, each album goes to Lidarr when "Get albums with Lidarr" is on, or through the request
queue otherwise (release_get.request_release: MusicBrainz track list, each song found on YouTube Music, filed as the
owner's request), so it arrives one song at a time inside the server's request and storage limits.

What was got is kept in digest\discography.json ({artist id: {"name", "at", "albums": {rg: {...}}}}), so a second fill
skips the albums already requested and only tries the ones where nothing turned up. At most MAX_ALBUMS a fill, oldest
first; the count says when more are left for a second press.

    python -m sonomill.ops.discography count MBID     how many albums, how many in the library, none fetched
    python -m sonomill.ops.discography get MBID       get the albums not in the library yet (the page asks first)
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import durable  # noqa: E402
from sonomill.ops import follow, release_get  # noqa: E402

TYPES = ("Album",)
MAX_ALBUMS = 40


def state_path(digest=None) -> Path:
    return Path(digest or follow._digest()) / "discography.json"


def load_state(digest=None) -> dict:
    import json
    try:
        d = json.loads(state_path(digest).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def lidarr_send():
    """A function that sends one album to Lidarr, when "Get albums with Lidarr" is on; else None."""
    from sonomill.ops import lidarr
    if not lidarr.switch_on():
        return None
    return lambda rg: lidarr.Lidarr().request_album(rg)


def _followed(mbid, digest):
    a = next((a for a in follow.load(digest)["artists"] if a["id"] == mbid), None)
    if a is None:
        raise ValueError("Follow the artist first.")
    return a


def albums(mbid, mb=follow._mb_default, clock=time.time) -> list | None:
    """The artist's own studio albums that are out, oldest first: [{rg, title, date}]. None when MusicBrainz didn't answer."""
    rgs = follow.release_groups(mbid, mb)
    if rgs is None:
        return None
    today = follow._today(clock)
    out = [{"rg": rg["id"], "title": rg.get("title") or "", "date": rg.get("first-release-date") or ""}
           for rg in rgs if rg.get("id") and follow._wanted(rg, TYPES)
           and (rg.get("first-release-date") or "") and rg["first-release-date"] <= today]
    out.sort(key=lambda a: (a["date"], a["title"].lower()))
    return out


def _got(entry) -> bool:
    return bool(entry and (entry.get("requested") or entry.get("lidarr")))


def plan(mbid, digest=None, lib=None, mb=follow._mb_default, clock=time.time) -> dict:
    """What a fill would do, fetching nothing: {"name", "albums": [{rg, title, date, have, got}], "count", "have", "got",
    "todo", "more"}. ValueError when the artist isn't followed or MusicBrainz didn't answer."""
    a = _followed(mbid, digest)
    found = albums(mbid, mb, clock)
    if found is None:
        raise ValueError("MusicBrainz didn't answer. Try again in a minute.")
    disk = follow._albums_on_disk(lib or follow._lib())
    done = (load_state(digest).get(mbid) or {}).get("albums") or {}
    for al in found:
        al["have"] = follow._have(disk, a["name"], al["title"])
        al["got"] = _got(done.get(al["rg"]))
    todo = [al for al in found if not al["have"] and not al["got"]]
    return {"name": a["name"], "albums": found, "count": len(found), "have": sum(al["have"] for al in found),
            "got": sum(al["got"] for al in found), "todo": min(len(todo), MAX_ALBUMS),
            "more": max(0, len(todo) - MAX_ALBUMS)}


def sentence(p, lidarr_on=False) -> str:
    """The count the page shows before anything is fetched, as one question."""
    n = p["count"]
    head = "MusicBrainz lists %d studio album%s by %s" % (n, "" if n == 1 else "s", p["name"])
    bits = []
    if p["have"]:
        bits.append("%d seem%s to be in your library" % (p["have"], "s" if p["have"] == 1 else ""))
    if p["got"]:
        bits.append("%d %s requested before" % (p["got"], "was" if p["got"] == 1 else "were"))
    head += (" (" + ", ".join(bits) + ")") if bits else ""
    t = p["todo"]
    where = ("Lidarr wants each one and searches for it now." if lidarr_on else
             "Their songs go to the request queue and arrive one at a time, inside the server's request and storage limits.")
    more = " %d more are left for a second fill after these." % p["more"] if p["more"] else ""
    return "%s. Get the other %d album%s? %s%s" % (head, t, "" if t == 1 else "s", where, more)


def fill(mbid, digest=None, lib=None, mb=follow._mb_default, search=None, submit=None, user=None, lidarr=False,
         clock=time.time, log=print) -> dict:
    """Get the albums plan() counts as to do. lidarr: a function rg -> message, None for the request queue, or False
    (the default) to read the switch. -> {"albums", "requested", "songs", "missed": [titles], "msg"}."""
    p = plan(mbid, digest, lib, mb, clock)
    send = lidarr_send() if lidarr is False else lidarr
    todo = [al for al in p["albums"] if not al["have"] and not al["got"]][:MAX_ALBUMS]
    st = load_state(digest)
    entry = st.setdefault(mbid, {"name": p["name"], "albums": {}})
    entry["name"], entry["at"] = p["name"], int(clock())
    got = songs = 0
    missed = []
    for al in todo:
        name = "%s (%s)" % (al["title"], al["date"][:4])
        if send:
            try:
                msg = str(send(al["rg"]) or "Sent to Lidarr.")
            except Exception as e:                   # Lidarr down: the rest wait for another fill
                log("Lidarr didn't take %s (%s). Stopped; fill again later." % (name, str(e)[:120] or type(e).__name__))
                break
            entry["albums"][al["rg"]] = {"title": al["title"], "at": int(clock()), "lidarr": msg[:300]}
            got += 1
            log("to Lidarr: %s" % name)
        else:
            res = release_get.request_release(al["rg"], mb, search, submit, user, log)
            if "tracks" not in res:                  # MusicBrainz stopped answering: stop here, nothing lost
                log("MusicBrainz didn't answer for %s. Stopped; fill again later." % name)
                break
            entry["albums"][al["rg"]] = {"title": al["title"], "at": int(clock()), "tracks": res["tracks"],
                                         "requested": res["requested"]}
            if res["requested"]:
                got += 1
                songs += res["requested"]
            else:
                missed.append(al["title"])
            log("%s: %s" % (name, res["msg"]))
        durable.atomic_write_json(str(state_path(digest)), st)   # after each album, so a stop keeps what was done
    durable.atomic_write_json(str(state_path(digest)), st)
    if send:
        msg = "%d of %d album%s sent to Lidarr." % (got, len(todo), "" if len(todo) == 1 else "s")
    else:
        msg = "%d of %d album%s requested (%d songs)." % (got, len(todo), "" if len(todo) == 1 else "s", songs)
        if missed:
            msg += " Nothing found yet for: %s." % (", ".join(missed[:5]) + (" and more" if len(missed) > 5 else ""))
    return {"albums": len(todo), "requested": got, "songs": songs, "missed": missed[:20], "msg": msg}


def summary(digest=None) -> dict:
    """{artist id: {"at", "albums": albums got}} for the page."""
    out = {}
    for mbid, e in load_state(digest).items():
        if isinstance(e, dict):
            out[mbid] = {"at": e.get("at"), "albums": sum(_got(v) for v in (e.get("albums") or {}).values()
                                                          if isinstance(v, dict))}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m sonomill.ops.discography", description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=("count", "get"))
    ap.add_argument("mbid")
    ns = ap.parse_args(argv)
    if not follow.MBID_RE.match(ns.mbid):
        print("That isn't a MusicBrainz artist id.", file=sys.stderr)
        return 2
    try:
        if ns.cmd == "count":
            print(sentence(plan(ns.mbid)))
        else:
            print(fill(ns.mbid)["msg"])
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
