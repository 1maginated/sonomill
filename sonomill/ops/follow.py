r"""follow.py - follow an artist, hear about their new releases (roadmap 53 step 1, 18 Dec 2026).

The admin follows an artist by name; Sonomill finds them on MusicBrainz (the free, open music database) and keeps the
artist's MusicBrainz id, so two artists with one name don't mix. A check looks at each followed artist's albums, EPs
and singles and lists the ones that came out since the artist was followed and that Sonomill hasn't listed before. The
list is digest\new-releases.json. Step 2 (19 Dec): the dashboard's Library > Following page (panels/follow_artists.py)
follows by name, shows the list with Clear, and the nightly run calls `check`. Step 3 (21 Dec, release_get.py) requests
the songs of the release the admin picks, and step 4 adds "fill in the whole discography".

Nothing in this file downloads or changes the library. MusicBrainz asks for one request a second per server: every call goes
through extsources' shared gate. Answers are kept a day, not the usual 30, so news shows up.

Live recordings, compilations, remixes, DJ mixes and demos are left out by default (they swamp the list for most
artists); the follow's "types" can add them back.

  python -m sonomill.ops.follow find NAME           MusicBrainz artists with that name, best first
  python -m sonomill.ops.follow add NAME [--id MBID] [--since YYYY-MM-DD]
  python -m sonomill.ops.follow list                who is followed
  python -m sonomill.ops.follow remove NAME|MBID
  python -m sonomill.ops.follow check               look for new releases now
  python -m sonomill.ops.follow get RELEASE-GROUP    request a listed release's songs (step 3, sonomill/ops/release_get.py)
  python -m sonomill.ops.follow auto NAME|MBID on|off   get this artist's new releases by themselves (step 4, off by default)

Step 4 (21 Dec 2026): a follow can say "get new releases by themselves" ("auto": true; off by default). After each
check, release_get.auto_get() gets those artists' releases that are out and not in the library yet, through Lidarr when
"Get albums with Lidarr" is on and through the request queue otherwise, a few per run so the nightly step stays short.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sonomill.core import durable  # noqa: E402

PRIMARY = ("Album", "EP", "Single")
SKIP_SECONDARY = ("Live", "Compilation", "Remix", "DJ-mix", "Demo", "Mixtape/Street", "Interview", "Spokenword",
                  "Audiobook", "Audio drama", "Field recording", "Soundtrack")
DAY = 86400
MAX_PAGES = 5            # 500 release groups is past any real artist's own albums, EPs and singles
KEEP_SEEN = 2000
MBID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def _digest():
    import sonopaths
    return Path(sonopaths.DIGEST)


def _lib():
    import sonopaths
    return Path(sonopaths.LIB)


def follows_path(digest=None) -> Path:
    return Path(digest or _digest()) / "follows.json"


def report_path(digest=None) -> Path:
    return Path(digest or _digest()) / "new-releases.json"


class NoAnswer(RuntimeError):
    """MusicBrainz didn't answer (busy, rate limited, offline). Never the same as "no such artist" (roadmap 70)."""


BUSY = "MusicBrainz didn't answer just now. It limits how often it can be asked, so try again in a minute."


def _asked(ans) -> dict:
    """A MusicBrainz answer, or NoAnswer when the look-up itself failed."""
    if not isinstance(ans, dict) or ans.get("_error"):
        raise NoAnswer(BUSY)
    return ans


def _mb_default(path, params, max_age=None):
    from sonomill.fetch import extsources
    return extsources.mb_get(path, params, extsources.settings(), max_age=max_age)


def _mb_soon(path, params, max_age=None):
    """For somebody waiting at the page (22 Dec 2026): the same three tries with shorter waits between them. Find took 14
    seconds on the owner's server while MusicBrainz was busy, 9 of them only waiting."""
    from sonomill.fetch import extsources
    return extsources.mb_get(path, params, extsources.settings(), max_age=max_age, waits=extsources.MB_WAITS_SOON)


def fold(s) -> str:
    """Lower case, accents and punctuation gone, "&" read as "and", so "Beyoncé" finds "beyonce" and "AC/DC" "ac dc"."""
    s = unicodedata.normalize("NFKD", str(s or "")).replace("&", " and ")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return " ".join(re.findall(r"\w+", s))


def _today(clock):
    return time.strftime("%Y-%m-%d", time.gmtime(clock()))


# -------------------------------------------------------------------------------------------------------- the list
def load(digest=None) -> dict:
    try:
        d = json.loads(follows_path(digest).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    arts = [a for a in (d.get("artists") or []) if isinstance(a, dict) and MBID_RE.match(str(a.get("id") or ""))]
    return {"artists": arts}


def save(data, digest=None):
    durable.atomic_write_json(str(follows_path(digest)), {"artists": data["artists"]})


def find(name, mb=_mb_soon, limit=5) -> list:
    """MusicBrainz artists called name, best match first: [{id, name, score, about}]. "about" is MusicBrainz's own note
    that tells namesakes apart (country, type, "UK rapper"). Other names an artist goes by count too, and when nobody has
    the name as typed, close spellings are tried. [] only when MusicBrainz answered and has nobody; NoAnswer when it
    didn't answer (22 Dec 2026, roadmap 70: a failed look-up used to read as "no artist called Kendrick Lamar")."""
    name = (name or "").strip()
    if not name:
        return []
    q = re.sub(r'["\\\\]', " ", name).strip()
    found = _asked(mb("artist", {"query": 'artist:"%s" OR alias:"%s"' % (q, q), "limit": limit})).get("artists") if q else []
    words = fold(name).split()
    if not found and words:
        found = _asked(mb("artist", {"query": " AND ".join(w + ("~" if len(w) > 3 else "") for w in words), "limit": limit})).get("artists")
    out = []
    for a in found or []:
        if not MBID_RE.match(str(a.get("id") or "")):
            continue
        bits = [a.get("disambiguation"), a.get("type"), a.get("country")]
        out.append({"id": a["id"], "name": a.get("name") or "", "score": int(a.get("score") or 0),
                    "about": ", ".join(b for b in bits if b)})
    out.sort(key=lambda a: (-(fold(a["name"]) == fold(name)), -a["score"]))
    return out


def add(name="", mbid="", since="", digest=None, mb=_mb_default, clock=time.time) -> dict:
    """Follow an artist. With an id, that artist; else the one MusicBrainz artist whose name matches. Two or more
    namesakes -> ValueError listing them, so the caller picks by id. since: releases out on or after this day count as
    new (default today, so the back catalogue isn't news)."""
    data = load(digest)
    since = since or _today(clock)
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", since):
        raise ValueError("since must look like 2026-12-18")
    if mbid:
        if not MBID_RE.match(mbid):
            raise ValueError("that isn't a MusicBrainz artist id")
        if not name:
            got = _asked(mb("artist/" + mbid, {}))
            name = got.get("name") or ""
            if not name:
                raise ValueError("MusicBrainz doesn't know that artist id")
        pick = {"id": mbid, "name": name, "about": ""}
    else:
        hits = [h for h in find(name, mb) if fold(h["name"]) == fold(name)]
        if not hits:
            raise ValueError("MusicBrainz has no artist called %s" % name)
        if len(hits) > 1:
            raise ValueError("more than one artist is called %s: %s" % (
                name, "; ".join("%s (%s) id %s" % (h["name"], h["about"] or "no note", h["id"]) for h in hits)))
        pick = hits[0]
    for a in data["artists"]:
        if a["id"] == pick["id"]:
            return a
    entry = {"id": pick["id"], "name": pick["name"], "about": pick.get("about", ""), "since": since,
             "added": _today(clock), "types": list(PRIMARY), "seen": []}
    data["artists"].append(entry)
    save(data, digest)
    return entry


def set_auto(key, on, digest=None) -> dict | None:
    """Step 4: "get new releases by themselves" for one followed artist (by id or name). -> the artist, or None when
    not followed. Off by default; turning it on gets only releases from the follow's own "since" day on, never the
    back catalogue."""
    data = load(digest)
    k = fold(key)
    hit = next((a for a in data["artists"] if a["id"] == key or fold(a["name"]) == k), None)
    if hit is None:
        return None
    if bool(on):
        hit["auto"] = True
    else:
        hit.pop("auto", None)
    save(data, digest)
    return hit


def remove(key, digest=None) -> bool:
    data = load(digest)
    k = fold(key)
    keep = [a for a in data["artists"] if a["id"] != key and fold(a["name"]) != k]
    if len(keep) == len(data["artists"]):
        return False
    data["artists"] = keep
    save(data, digest)
    return True


# ------------------------------------------------------------------------------------------------------- the check
def release_groups(mbid, mb=_mb_default) -> list | None:
    """Every release group MusicBrainz lists for the artist (their own, not ones they only feature on), or None when
    MusicBrainz didn't answer."""
    out, offset = [], 0
    for _ in range(MAX_PAGES):
        ans = mb("release-group", {"artist": mbid, "limit": 100, "offset": offset}, max_age=DAY)
        if not ans or ans.get("_error"):
            return None if not out else out
        page = ans.get("release-groups") or []
        out.extend(page)
        offset += len(page)
        if not page or offset >= int(ans.get("release-group-count") or 0):
            break
    return out


def _wanted(rg, types) -> bool:
    if rg.get("primary-type") not in types:
        return False
    return not any(t in SKIP_SECONDARY and t not in types for t in (rg.get("secondary-types") or []))


def _albums_on_disk(lib) -> dict:
    """{folded artist folder: {folded album folder}} two levels down the library, the albumartist/album layout."""
    out = {}
    try:
        for a in Path(lib).iterdir():
            if a.is_dir() and not a.name.startswith(("_", ".")):
                out.setdefault(fold(a.name), set()).update(fold(b.name) for b in a.iterdir() if b.is_dir())
    except OSError:
        pass
    return out


def _have(disk, artist, title) -> bool:
    t = fold(title)
    return bool(t) and any(t == alb or alb.startswith(t + " ") for alb in disk.get(fold(artist), ()))


def check(digest=None, lib=None, mb=_mb_default, clock=time.time) -> dict:
    """Look at every followed artist; new = out on or after their "since" day, not listed before. Writes the report and
    marks the new ones seen. -> the report {at, checked, failed, items}; items stay on it until the admin clears them
    (step 2), newest first."""
    data = load(digest)
    if not data["artists"]:                       # the nightly step: no one followed, so no library scan and no writes
        rep = load_report(digest)
        return {"at": rep.get("at"), "checked": 0, "failed": [], "items": list(rep.get("items") or [])}
    lib = lib or _lib()
    disk = _albums_on_disk(lib)
    old = load_report(digest)
    items = list(old.get("items") or [])
    known = {i.get("rg") for i in items}
    failed = []
    for a in data["artists"]:
        rgs = release_groups(a["id"], mb)
        if rgs is None:
            failed.append(a["name"])
            continue
        seen = set(a.get("seen") or [])
        types = a.get("types") or list(PRIMARY)
        for rg in rgs:
            rid = rg.get("id")
            date = rg.get("first-release-date") or ""
            if not rid or rid in seen or not date:       # no date yet: look again next time
                continue
            if date > _today(lambda: clock() + 400 * DAY):  # a placeholder date years out: look again later
                continue
            seen.add(rid)
            if not _wanted(rg, types) or date < a["since"] or rid in known:
                continue
            items.append({"rg": rid, "artist": a["name"], "artist_id": a["id"], "title": rg.get("title") or "",
                          "type": rg.get("primary-type"), "date": date, "found": _today(clock),
                          "have": _have(disk, a["name"], rg.get("title")),
                          "upcoming": date > _today(clock)})
            known.add(rid)
        a["seen"] = sorted(seen)[-KEEP_SEEN:] if len(seen) > KEEP_SEEN else sorted(seen)
    for i in items:
        i["upcoming"] = (i.get("date") or "") > _today(clock)
    items.sort(key=lambda i: (i.get("date") or "", i.get("artist") or ""), reverse=True)
    report = {"at": int(clock()), "checked": len(data["artists"]) - len(failed), "failed": failed, "items": items}
    save(data, digest)
    durable.atomic_write_json(str(report_path(digest)), report)
    return report


def clear(rg_ids=None, digest=None) -> int:
    """Take releases off the new-release list (step 2, the dashboard's Clear and Clear all): the given release-group ids,
    or every one when rg_ids is None. They stay marked seen, so a later check never lists them again. -> how many went."""
    rep = load_report(digest)
    items = list(rep.get("items") or [])
    if not items:
        return 0
    drop = None if rg_ids is None else {str(r) for r in rg_ids}
    keep = [] if drop is None else [i for i in items if i.get("rg") not in drop]
    gone = len(items) - len(keep)
    if gone:
        rep["items"] = keep
        durable.atomic_write_json(str(report_path(digest)), rep)
    return gone


def mark(rg, fields, digest=None) -> bool:
    """Note something on one listed release (roadmap 54 step 2: {"lidarr": {"at", "msg"}} once it was sent to Lidarr).
    The note stays through later checks, which keep the items they find. -> False when the release isn't listed."""
    rep = load_report(digest)
    items = list(rep.get("items") or [])
    hit = next((i for i in items if i.get("rg") == rg), None)
    if hit is None:
        return False
    hit.update(fields)
    rep["items"] = items
    durable.atomic_write_json(str(report_path(digest)), rep)
    return True


def load_report(digest=None) -> dict:
    try:
        d = json.loads(report_path(digest).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


# ------------------------------------------------------------------------------------------------------------ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m sonomill.ops.follow", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("find")
    f.add_argument("name")
    a = sub.add_parser("add")
    a.add_argument("name", nargs="?", default="")
    a.add_argument("--id", default="")
    a.add_argument("--since", default="")
    sub.add_parser("list")
    r = sub.add_parser("remove")
    r.add_argument("key")
    sub.add_parser("check")
    g = sub.add_parser("get")
    g.add_argument("rg")
    g.add_argument("--songs", default="", help="only these MusicBrainz recording ids, with commas between")
    au = sub.add_parser("auto")
    au.add_argument("key")
    au.add_argument("value", choices=("on", "off"))
    ns = ap.parse_args(argv)
    try:
        if ns.cmd == "find":
            for h in find(ns.name):
                print("%-40s %-38s %s" % (h["name"], h["id"], h["about"]))
        elif ns.cmd == "add":
            e = add(ns.name, ns.id, ns.since)
            print("Following %s (new releases from %s)." % (e["name"], e["since"]))
        elif ns.cmd == "list":
            for e in load()["artists"]:
                print("%-40s since %s  %s" % (e["name"], e["since"], e["id"]))
        elif ns.cmd == "remove":
            print("Stopped following." if remove(ns.key) else "Not following that artist.")
            return 0
        elif ns.cmd == "check":
            rep = check()
            new = [i for i in rep["items"] if i.get("found") == _today(time.time)]
            print("%d artists checked, %d new today." % (rep["checked"], len(new)))
            for i in new:
                print("  %s - %s (%s, %s)%s" % (i["artist"], i["title"], i["type"], i["date"],
                                                " - already in the library" if i["have"] else ""))
            if rep["failed"]:
                print("MusicBrainz didn't answer for: " + ", ".join(rep["failed"]))
            from sonomill.ops import release_get           # step 4: releases of artists set to "by themselves"
            for line in release_get.auto_get():
                print("  " + line)
        elif ns.cmd == "auto":
            a = set_auto(ns.key, ns.value == "on")
            if a is None:
                print("Not following that artist.", file=sys.stderr)
                return 1
            print("%s: new releases %s." % (a["name"], "arrive by themselves" if a.get("auto") else "wait for Get it"))
        elif ns.cmd == "get":
            from sonomill.ops import release_get
            res = release_get.get(ns.rg, only=[s for s in ns.songs.split(",") if s] or None)
            print(res["msg"])
            return 0 if res.get("ok") else 1
    except (ValueError, NoAnswer) as e:
        print(str(e), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
