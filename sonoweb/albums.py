r"""Request any album in Find (roadmap 40b, 21 Dec 2026).

Find's "Albums" asks MusicBrainz for albums and EPs that match the words (release-group search, through extsources'
machine-wide 1.1 s gate and cache), and leaves out the ones the listener already has (Navidrome's own album search, as them).
A listener asks for an album; it waits in the request queue like a song (sonoweb/reqqueue.submit_album), counts as their one
album or top 10 request of the day, and an admin approves it under Listeners > Requests. Once approved, the queue's worker
reads its track list and files each song as the listener's request (sonomill/ops/release_get.request_release, the same path
as Library > Following's Get it), so the songs arrive one at a time in their Requested playlist.

29 Dec 2026: each album opens to show its songs, and a listener can ask for only some of them. tracks() is the same list
the worker reads later, so what they tick is what is looked for.

    search(q)               -> [{"source": "mb", "ext_id": rg id, "title", "artist", "year", "kind"}]
    fold_here(rows, have)   -> (to get, already here)
    tracks(rg)              -> [{"id": recording id, "title", "artist", "duration"}]
    owned(tracks, songs)    -> the ids of the ones the listener's library already has
"""
import re

TYPES = ("Album", "EP")
SKIP_SECONDARY = ("Compilation", "Live", "Remix", "DJ-mix", "Mixtape/Street", "Interview", "Spokenword", "Audiobook")
MBID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def _mb_default(path, params, max_age=None):
    from sonomill.ops import follow
    return follow._mb_default(path, params, max_age=max_age)


def _credit(ac):
    from sonomill.ops import release_get
    return release_get._credit(ac)


class NoAnswer(RuntimeError):
    """MusicBrainz didn't answer (busy, rate limited, offline). Never the same as "no album like that"."""


def search(q, mb=None, n=10):
    """MusicBrainz albums and EPs for the words, best match first. NoAnswer when MusicBrainz doesn't answer."""
    q = " ".join(str(q or "").split())[:120]
    if not q:
        return []
    mb = mb or _mb_default
    ans = mb("release-group", {"query": q.replace('"', ""), "limit": 25})
    if not isinstance(ans, dict) or ans.get("_error"):
        raise NoAnswer("The album search didn't answer just now. Try again in a minute.")
    out, seen = [], set()
    for rg in ans.get("release-groups") or []:
        rid = str(rg.get("id") or "")
        if not MBID_RE.match(rid) or rg.get("primary-type") not in TYPES:
            continue
        if any(t in SKIP_SECONDARY for t in rg.get("secondary-types") or []):
            continue
        title, artist = str(rg.get("title") or ""), _credit(rg.get("artist-credit"))
        key = (fold(artist), fold(title))
        if not title or key in seen:
            continue
        seen.add(key)
        out.append({"source": "mb", "ext_id": rid, "title": title, "artist": artist,
                    "year": str(rg.get("first-release-date") or "")[:4], "kind": rg.get("primary-type") or "Album",
                    "score": int(rg.get("score") or 0)})
        if len(out) >= n:
            break
    return out


def tracks(rg, mb=None):
    """The album's songs in order; [] when MusicBrainz has no track list yet. NoAnswer when it doesn't answer."""
    from sonomill.ops import follow, release_get
    rows = release_get.release_tracks(rg, mb or follow._mb_soon)
    if rows is None:
        raise NoAnswer("The song list didn't load just now. Try again in a minute.")
    return rows


def owned(rows, songs):
    """Ids of the tracks `songs` (catalog.load) already holds: the same title without its brackets, the track's first
    artist named on the song, and a length within 10 s."""
    by_title, out = {}, set()
    for s in songs:
        by_title.setdefault(_base(s.get("title")), []).append(s)
    for t in rows:
        title, artist = _base(t["title"]), fold(re.split(r"\s+(?:feat\.?|ft\.?|featuring|&|x|with)\s+|,", t.get("artist") or "", flags=re.I)[0])
        for s in by_title.get(title, []) if title else []:
            if artist and artist not in fold("%s %s" % (s.get("artist"), s.get("title"))):
                continue
            if t.get("duration") and s.get("duration") and abs(float(t["duration"]) - float(s["duration"])) > 10:
                continue
            out.add(t["id"])
            break
    return out


def fold(s):
    from sonomill.ops import follow
    return follow.fold(s)


def _base(t):
    """A title without its last bracket: "Song (Remastered)" and "Song" are one."""
    return fold(re.sub(r"\s*[\(\[][^\)\]]*[\)\]]\s*$", "", t or "")) or fold(t)


def server_albums(sub, q, n=20):
    """[(artist, album, how many songs)] the listener already has, from Navidrome's search as them."""
    res = sub.search(q, songs=0, artists=0, albums=n)
    return [(a.get("artist") or "", a.get("name") or a.get("title") or "", a.get("songCount") or 0) for a in res.get("album") or []]


def fold_here(rows, have):
    """(to get, already here): an album is here when the listener has one with the same artist and title (a "Deluxe
    Edition" or "(Remastered)" on either side still counts)."""
    mine = {(fold(h[0]), _base(h[1])): h for h in have}
    get, here = [], []
    for r in rows:
        h = mine.get((fold(r["artist"]), _base(r["title"])))
        if h:                                        # how many of its songs they have: often only some (29 Dec 2026)
            here.append(dict(r, songs=int(h[2] or 0)) if len(h) > 2 else r)
        else:
            get.append(r)
    return get, here
