r"""Songs, artists and albums in Library on the listener page (roadmap 79, 30 Dec 2026).

GET /api/library/songs     ?sort=new|name|artist|plays&from=0   {"total", "songs": [a page of them]}
                           &all=1                       for the player: up to CHUNK songs from there on, with only what a queue needs
GET /api/library/artists   ?sort=name|songs|plays&from=0        {"total", "artists": [{"id", "name", "songs", "cover"}]}
GET /api/library/albums    ?sort=new|name|artist&from=0         {"total", "albums": [{"id", "name", "artist", "songs", "cover", "year"}]}
GET /api/library/artist    ?id=                                 the artist with their songs, most played first, and their albums
GET /api/library/album     ?id=                                 the album with its songs in the album's order

Everything comes from one walk through the listener's songs, asked as themselves, so Navidrome decides what they may see. Its search
with an empty query gives all songs in one fixed order, but it can't sort them by title or date, and its list of artists leaves out
whoever is only a guest on a song. So the songs are kept in memory for a while (a shelf) and sorted here; artists and albums are made
from the same songs, so the numbers always agree. A shelf is read again after Navidrome scanned the library, or after LASTS.
Further pages of a list come from the shelf they started on, so rows don't move while somebody scrolls. But every CHECK seconds
Navidrome is asked which of its libraries the listener may open (31 Dec 2026), and a shelf made with others is never shown again.
"""
import re
import threading
import time
import unicodedata
from datetime import datetime

from . import ndclient, photos

ID = re.compile(r"[A-Za-z0-9_-]{1,80}")
PAGE = 100                          # rows in one answer
CHUNK = 1000                        # songs in one question to Navidrome
MAX_SONGS = 100_000
CHECK, LASTS = 60, 600              # seconds before Navidrome is asked whether something changed, and before a shelf is read again anyway
REFUSED = (40, 41, 44, 50)          # Subsonic's "wrong login" and "not allowed": an answer, not an outage
SHELVES = 12                        # listeners kept at once; the one that was used longest ago goes first
SORTS = {"songs": ("new", "name", "artist", "plays"), "artists": ("name", "songs", "plays"), "albums": ("new", "name", "artist")}

_LOCK = threading.Lock()
_SHELVES, _READING = {}, {}         # {navidrome user id: Shelf}, {navidrome user id: the lock of whoever reads theirs}


def _text(v):
    """A name as a listener should read it: "" for "[Unknown Album]" and "[Unknown Artist]", Navidrome's names for a missing tag."""
    v = str(v or "")
    return "" if v in ("[Unknown Album]", "[Unknown Artist]") else v


def _when(iso):
    """Seconds since 1970 of one of Navidrome's times, which come in its own time zone and with nanoseconds; 0 for none."""
    try:
        return datetime.fromisoformat(re.sub(r"(\.\d{6})\d+", r"\1", iso).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _order(name):
    """For putting names in order: case and accents don't count, nor does a sign in front ("...And so on" stands under A)."""
    flat = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c)).casefold()
    return re.sub(r"^[^\w]+", "", flat) or flat


def cover(s):
    """The song's picture. A disc's own picture has a colon in its id, which /api/cover doesn't take: the album's stands in for it."""
    c, album = str(s.get("coverArt") or ""), str(s.get("albumId") or "")
    return c if ID.fullmatch(c) else "al-" + album if c and ID.fullmatch(album) else None


def people(s):
    """[{"id", "name"}] of everyone who made the song. Servers older than OpenSubsonic know one only."""
    refs = [a for a in s.get("artists") or [] if isinstance(a, dict)] or [{"id": s.get("artistId"), "name": s.get("artist")}]
    out = {str(a["id"]): {"id": str(a["id"]), "name": _text(a.get("name"))} for a in refs if ID.fullmatch(str(a.get("id") or "")) and _text(a.get("name"))}
    return list(out.values())


def album_id(s):
    """The album a song belongs to, or None for a song without one: those all stand in one nameless album in Navidrome."""
    return str(s["albumId"]) if _text(s.get("album")) and ID.fullmatch(str(s.get("albumId") or "")) else None


class Song:
    __slots__ = ("id", "title", "artist", "people", "album", "album_id", "by", "duration", "cover", "loved", "played", "added", "at", "plays", "year", "place")

    def __init__(self, s):
        self.id, self.title, self.artist = str(s["id"]), str(s.get("title") or ""), _text(s.get("artist"))
        self.people, self.album, self.album_id = people(s), _text(s.get("album")), album_id(s)
        self.by = _text(s.get("displayAlbumArtist")) or self.artist
        self.duration, self.cover, self.loved = int(s.get("duration") or 0), cover(s), bool(s.get("starred"))
        self.played, self.added, self.plays = s.get("played") or None, str(s.get("created") or ""), int(s.get("playCount") or 0)
        self.at = _when(self.added)
        self.year, self.place = int(s.get("year") or 0), (int(s.get("discNumber") or 0), int(s.get("track") or 0))

    def row(self):
        return {k: getattr(self, k) for k in ("id", "title", "artist", "people", "album", "album_id", "duration", "cover", "loved", "played", "added")}


class Shelf:
    """One listener's songs, with the artists and albums they make up. `state` is what Navidrome said of its last scan, `may` the
    libraries the listener could open then; `checked` and `asked` are when each was last compared."""

    def __init__(self, songs, state, now, may=None):
        self.songs = {s.id: s for s in songs}
        self.state, self.may, self.read, self.checked, self.asked, self.used = state, may, now, now, now, now
        self.artists, self.albums, self._sorted = {}, {}, {}
        for s in self.songs.values():
            for p in s.people:
                self.artists.setdefault(p["id"], {"id": p["id"], "name": p["name"], "all": []})["all"].append(s)
            if s.album_id:
                self.albums.setdefault(s.album_id, {"id": s.album_id, "name": s.album, "all": []})["all"].append(s)
        for a in self.artists.values():
            best = max((s for s in a["all"] if s.cover), key=lambda s: (s.plays, s.at), default=None)
            a.update(songs=len(a["all"]), plays=sum(s.plays for s in a["all"]), cover=best.cover if best else None)
        for a in self.albums.values():
            a["all"].sort(key=lambda s: (s.place, _order(s.title)))
            who = {s.by for s in a["all"]}
            by = a["all"][0].by if len(who) == 1 else ""
            a.update(songs=len(a["all"]), artist=by if len(who) == 1 else "Various artists", year=max(s.year for s in a["all"]) or None,
                     cover=next((s.cover for s in a["all"] if s.cover), None), at=max(s.at for s in a["all"]))
            # 1 Jan 2027: songs that were never on an album get the album "Singles", one for each artist (tags/albums_apply.py), so a
            # page of albums said "Singles" over and over. Only the name shown here changes; the files keep their tag.
            if a["name"].strip().casefold() == "singles" and by:
                a["name"] = "Singles by " + by

    def sorted(self, what, how):
        if (what, how) not in self._sorted:
            self._sorted[(what, how)] = sorted({"songs": self.songs, "artists": self.artists, "albums": self.albums}[what].values(), key=ORDER[what][how])
        return self._sorted[(what, how)]


ORDER = {
    "songs": {"new": lambda s: (-s.at, _order(s.title), s.id), "name": lambda s: (_order(s.title), _order(s.artist), s.id),
              "artist": lambda s: (not s.artist, _order(s.artist), _order(s.title), s.id), "plays": lambda s: (-s.plays, _order(s.title), s.id)},
    "artists": {"name": lambda a: (_order(a["name"]), a["id"]), "songs": lambda a: (-a["songs"], _order(a["name"]), a["id"]),
                "plays": lambda a: (-a["plays"], _order(a["name"]), a["id"])},
    "albums": {"new": lambda a: (-a["at"], _order(a["name"]), a["id"]), "name": lambda a: (_order(a["name"]), a["id"]),
               "artist": lambda a: (_order(a["artist"]), _order(a["name"]), a["id"])},
}
ROW = {"artists": ("id", "name", "songs", "cover"), "albums": ("id", "name", "artist", "songs", "cover", "year")}


# ------------------------------------------------------------------------------------------------ reading it
def _folders(user):
    """Which of Navidrome's libraries to read, or [] for all that the listener may see. A Navidrome admin may see everyone's, and the
    same song once for each of them, so for an admin it is their own library and the shared collections they are in."""
    if not user.get("is_admin"):
        return []
    from sonomill.accounts import shared
    from sonomill.core import ndread
    con = ndread.connect(row_factory=None)
    try:
        own = [i for i in ndread.library_ids(user["uid"], con) if i != -1]
        return own and own + [i for i in shared.wanted_ids(user["uid"], {p: i for i, p in con.execute("select id, path from library")}) if i not in own]
    finally:
        con.close()


def _state(sub):
    """What changes when Navidrome's library does, or None when it doesn't say."""
    try:
        d = sub.call("getScanStatus.view").get("scanStatus") or {}
        return (d.get("lastScan"), d.get("count")) if d.get("lastScan") else None
    except ndclient.NDError:
        return None


def _may(sub):
    """The ids of Navidrome's libraries this listener may open now, or None when it isn't answering."""
    try:
        return sorted(str(f.get("id")) for f in (sub.call("getMusicFolders.view").get("musicFolders") or {}).get("musicFolder") or [])
    except ndclient.NDError as e:
        if e.code in REFUSED:
            raise
        return None


def _walk(user, sub):
    folders, songs, at = _folders(user), [], 0
    more = {"musicFolderId": folders} if folders else {}
    while at < MAX_SONGS:
        got = (sub.call("search3.view", query='""', songCount=CHUNK, songOffset=at, artistCount=0, albumCount=0, **more).get("searchResult3") or {}).get("song") or []
        songs += [Song(s) for s in got if ID.fullmatch(str(s.get("id") or ""))]
        at += len(got)
        if len(got) < CHUNK:
            break
    return songs


def _good(shelf, now, keep=False):
    return shelf is not None and now - (shelf.asked if keep else shelf.checked) < CHECK


def _drop(me):
    with _LOCK:
        _SHELVES.pop(me, None)


def _fresh(user, kept, keep, now, ApiError):
    """The shelf to show after asking Navidrome: `kept` when it still holds, else one that is read now."""
    sub, me = ndclient.Subsonic(user), user["id"]
    try:
        may = _may(sub)
        if kept and may is not None and may != kept.may:
            _drop(me)                                   # another set of libraries: not one more page from the old one
            kept = None
        if kept and keep:                               # only the access counts here: a scan waits until the list is opened again
            kept.asked = now                            # also during an outage, or every page would wait for the time-out
            return kept
        state = _state(sub)
        if kept and now - kept.read < LASTS and state == kept.state:
            kept.checked = kept.asked = now
            return kept
        new = Shelf(_walk(user, sub), state, now, may)
    except ndclient.NDError as e:
        if e.code in REFUSED:
            _drop(me)
            raise ApiError(401, "Please sign in again.") from None
        if kept:                                        # an outage: what was read before is better than nothing
            return kept
        raise ApiError(503, "The music server isn't answering. Try again in a minute.") from None
    with _LOCK:
        _SHELVES[me] = new
        for old in sorted(_SHELVES, key=lambda k: _SHELVES[k].used)[:-SHELVES]:
            _SHELVES.pop(old)
            _READING.pop(old, None)
    return new


def shelf_of(user, ApiError, keep=False, now=None):
    """The listener's shelf. keep: the next page of something, so what is there stays, or its rows would move while they scroll."""
    now = time.time() if now is None else now
    me = user["id"]
    with _LOCK:
        kept, reading = _SHELVES.get(me), _READING.setdefault(me, threading.Lock())
    if not _good(kept, now, keep):
        with reading:                                   # two questions at once read the library once
            with _LOCK:
                kept = _SHELVES.get(me)
            if not _good(kept, now, keep):
                kept = _fresh(user, kept, keep, now, ApiError)
    kept.used = now
    return kept


def loved(user, song, on):
    """A heart given or taken on this page: the shelf shows it at once. One from another app is there when the shelf is read again."""
    with _LOCK:
        kept = _SHELVES.get(user.get("id"))
    if kept and song in kept.songs:
        kept.songs[song].loved = bool(on)


# ------------------------------------------------------------------------------------------------ the answers
def rows(user, what, how, at, ApiError, brief=False):
    if how not in SORTS[what]:
        how = SORTS[what][0]
    try:
        at = max(0, int(at or 0))
    except ValueError:
        raise ApiError(400, "Unknown page.") from None
    found = shelf_of(user, ApiError, keep=at > 0).sorted(what, how)
    if brief:
        return {"total": len(found), what: [{k: getattr(s, k) for k in ("id", "title", "artist", "duration", "cover")} for s in found[at:at + CHUNK]]}
    part = found[at:at + PAGE]
    return {"total": len(found), what: [s.row() for s in part] if what == "songs" else [_small(what, a) for a in part]}


def _small(what, a):
    return dict({k: a[k] for k in ROW[what]}, **({"cover": face(a)} if what == "artists" else {}))


def face(a):
    """The picture an artist is shown with everywhere on the page: their photo, or the cover of their most played song."""
    return photos.cover(a["name"], a["id"]) or a["cover"]


def artist(user, aid, ApiError):
    shelf = shelf_of(user, ApiError)
    a = shelf.artists.get(aid)
    if not a:
        raise ApiError(404, "There are no songs by them in your library.")
    songs = sorted(a["all"], key=ORDER["songs"]["plays"])
    albums = sorted((shelf.albums[i] for i in {s.album_id for s in songs if s.album_id}), key=lambda b: (-(b["year"] or 0), ORDER["albums"]["name"](b)))
    return dict(_small("artists", a), songs=[s.row() for s in songs], albums=[_small("albums", b) for b in albums])


def album(user, bid, ApiError):
    shelf = shelf_of(user, ApiError)
    b = shelf.albums.get(bid)
    if not b:
        raise ApiError(404, "That album isn't in your library.")
    by = next((p["id"] for s in b["all"] for p in s.people if p["name"] == b["artist"]), None)      # nobody's page for "Various artists"
    return dict(_small("albums", b), artist_id=by, songs=[dict(s.row(), track=s.place[1] or None) for s in b["all"]])


def route_get(user, path, one, ApiError):
    what = path.rsplit("/", 1)[1]
    if what in SORTS:
        return rows(user, what, one("sort"), one("from"), ApiError, brief=what == "songs" and one("all") == "1")
    if what in ("artist", "album"):
        if not ID.fullmatch(one("id")):
            raise ApiError(400, "Pick an artist." if what == "artist" else "Pick an album.")
        return (artist if what == "artist" else album)(user, one("id"), ApiError)
    raise ApiError(404, "Not found.")
