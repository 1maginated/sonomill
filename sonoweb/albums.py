r"""Request any album in Find (roadmap 40b, 21 Dec 2026).

Find's "Albums" asks MusicBrainz for albums and EPs that match the words (release-group search, through extsources'
machine-wide 1.1 s gate and cache), and leaves out the ones the listener already has (Navidrome's own album search, as them).
A listener asks for an album; it waits in the request queue like a song (sonoweb/reqqueue.submit_album), counts as their one
album or top 10 request of the day, and an admin approves it under Listeners > Requests. Once approved, the queue's worker
reads its track list and files each song as the listener's request (sonomill/ops/release_get.request_release, the same path
as Library > Following's Get it), so the songs arrive one at a time in their Requested playlist.

    search(q)        -> [{"source": "mb", "ext_id": rg id, "title", "artist", "year", "kind"}]
    fold(rows, have) -> (to get, already here)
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


def fold(s):
    from sonomill.ops import follow
    return follow.fold(s)


def server_albums(sub, q, n=20):
    """[(artist, album)] the listener already has, from Navidrome's search as them."""
    res = sub.search(q, songs=0, artists=0, albums=n)
    return [(a.get("artist") or "", a.get("name") or a.get("title") or "") for a in res.get("album") or []]


def fold_here(rows, have):
    """(to get, already here): an album is here when the listener has one with the same artist and title (a "Deluxe
    Edition" or "(Remastered)" on either side still counts)."""
    def base(t):
        return fold(re.sub(r"\s*[\(\[][^\)\]]*[\)\]]\s*$", "", t or ""))
    mine = {(fold(a), base(t)) for a, t in have}
    get, here = [], []
    for r in rows:
        (here if (fold(r["artist"]), base(r["title"])) in mine else get).append(r)
    return get, here
