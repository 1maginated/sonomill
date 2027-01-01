r"""Home's rows on a page that plays music (roadmap 79e, 31 Dec 2026).

GET  /api/home/rows    {"rows": [{"id", "title", "kind", "items"}], "hidden": [row ids], "loading": true while the station still reads the library}
POST /api/home/rows    {"played": "<list id>"}   a playlist, or "artist/<id>" or "album/<id>", was started: Jump back in and Your top mixes
                       {"hidden": [row ids]}     the rows this listener doesn't want on Home

Everything comes from what the listener owns and played, asked as themselves (shelf.py), and the picks from the station's own way of
picking (sonomill/mixes/station.py). Playlists and mixes are named by their id only: the page has them from /api/home already, and
draws Made for you and Your playlists from there. A row with fewer than LEAST things isn't sent, so Home has no empty rows.

What is picked stays the same for the whole day, so Home doesn't change between two looks: the station's picks are written down, and
the others are drawn with the day as their dice. A picked row that couldn't be filled yet is tried again after TRY_AGAIN.
"""
import json
import math
import time
import zlib
from collections import Counter

import numpy as np

from . import mydash, playweb, shelf, stationweb

LEAST, MOST = 4, 12                 # things in a row
TODAY, TASTES = 20, 5               # songs recommended for a day, and how many of the listener's tastes they start from
DAY = 86400
RECENT, LATELY = 21 * DAY, 30 * DAY
AWAY = 60 * DAY                     # not heard for this long is a while
OFTEN = 5                           # plays that count as liking a song that has no heart
LONG = 15 * 60                      # longer than this is a mix in one file, not a song for a row
JUMP = 8
STATIONS, TOGETHER, FEW = 6, 4, 3   # station cards, artists on one, and cards the row needs
KEEP_LISTS = 120 * DAY
TRY_AGAIN = 3600
IDS = ("jump", "today", "made", "radar", "like1", "stations", "lately", "new", "artists", "again", "albums", "like2", "yours", "top")

SCHEMA = """
create table if not exists home_picks (nd_user text primary key, day text, at real, rows text);
create table if not exists home_lists (nd_user text, list text, at real);
create index if not exists home_lists_when on home_lists (nd_user, at);
"""


def connect():
    con = stationweb.connect()
    con.executescript(SCHEMA)
    return con


def _dice(user, day, row):
    """The same numbers for one listener, one day and one row."""
    return np.random.default_rng(zlib.crc32(f"{user['id']} {day} {row}".encode()))


def _luck(k, i):
    """One thing's own throw for the day, 0 to 1: it stays where it is when something else leaves the row."""
    return zlib.crc32(f"{k.user['id']} {k.day} {i}".encode()) / 2 ** 32


# ------------------------------------------------------------------------------------------------ what the listener played
def _heard(user, now, con):
    """[(when, song id)] of the last weeks, newest first: what Navidrome counted from every app, and what this page's player played
    just now, which Navidrome counts later or not at all."""
    from sonomill.core import ndread
    out = [(p["started"], p["song"]) for p in playweb.plays(user["id"], now - LATELY, con) if p["listened"] >= 30 or p["reason"] == "finished"]
    try:
        nd = ndread.connect(row_factory=None)
    except Exception:                                   # noqa: BLE001  without Navidrome's own file the shelf still knows the last plays
        return sorted(out, reverse=True)
    try:
        out += [(float(t), str(i)) for t, i in nd.execute("select submission_time, media_file_id from scrobbles where user_id = ? and submission_time > ?",
                                                          (user["id"], int(now - LATELY)))]
    except Exception:                                   # noqa: BLE001  Navidrome before 0.58 has no such table
        pass
    finally:
        nd.close()
    return sorted(out, reverse=True)


class Known:
    """What the rows are made from: the listener's songs, and what they played lately. Songs marked Not for me aren't in it."""

    def __init__(self, user, songs, heard, now, no=()):
        self.user, self.now, self.day = user, now, time.strftime("%Y-%m-%d", time.localtime(now))
        self.shelf, self.no = songs, set(no)
        self.songs = {i: s for i, s in songs.songs.items() if i not in self.no and s.duration <= LONG}
        self.heard = [(t, self.songs[i]) for t, i in heard if i in self.songs]
        self.last = {}
        for t, s in self.heard:
            self.last.setdefault(s.id, t)

    def last_of(self, s):
        """When they last heard it, 0 = Navidrome doesn't say."""
        return max(self.last.get(s.id, 0), shelf._when(s.played) if s.played else 0)


def _song(s, note=""):
    return dict(s.row(), note=note)


def _liked(s):
    return s.loved or s.plays >= OFTEN


def _spread(songs, n, per=2):
    """The first n, with at most `per` by one artist."""
    count, out = Counter(), []
    for s in songs:
        who = s.people[0]["id"] if s.people else s.id
        if count[who] < per:
            count[who] += 1
            out.append(s)
            if len(out) == n:
                break
    return out


# ------------------------------------------------------------------------------------------------ rows from the listener's own library
def _place(k, kind, i, at=0):
    """An artist or album as a thing in a row, or None when it is gone."""
    x = (k.shelf.artists if kind == "artist" else k.shelf.albums).get(i)
    return x and {"type": kind, "id": i, "name": x["name"], "artist": x.get("artist") or "", "cover": shelf.face(x) if kind == "artist" else x["cover"], "songs": x["songs"], "at": at}


def jump(k, lists):
    """Where they were: the playlists and mixes, artists and albums they played last, newest first."""
    found = {}
    for at, i in lists:
        kind, _, rest = i.partition("/")
        thing = _place(k, kind, rest, at) if rest and kind in ("artist", "album") else None if rest else {"type": "list", "id": i, "at": at}
        if thing:
            found.setdefault((thing["type"], thing["id"]), thing)
    recent = [(t, s) for t, s in k.heard if k.now - t < RECENT]
    whole = Counter(s.album_id for _t, s in {s.id: (t, s) for t, s in recent}.values() if s.album_id)
    for t, s in recent:
        if s.album_id and whole[s.album_id] >= 3:       # they were in the album, not only at one song of it
            thing = _place(k, "album", s.album_id, t)
        elif s.people:
            thing = _place(k, "artist", s.people[0]["id"], t)
        else:
            thing = None
        if thing:
            found.setdefault((thing["type"], thing["id"]), thing)
    # twice what is shown: a playlist here may be gone by now, and only the page can tell
    things = sorted(found.values(), key=lambda x: -x["at"])
    return things[:JUMP * 2]


def lately(k):
    seen, out = set(), []
    for _t, s in k.heard:
        if s.id not in seen:
            seen.add(s.id)
            out.append(_song(s))
    return out[:MOST]


def artists(k):
    """The artists of the last weeks, most played first."""
    count = Counter(p["id"] for _t, s in k.heard for p in s.people)
    return [x for x in (_place(k, "artist", i) for i, _n in count.most_common(MOST)) if x]


def again(k):
    """Songs they liked and haven't heard for a while."""
    now = k.now
    pool = [(s, k.last_of(s)) for s in k.songs.values() if _liked(s)]
    pool = [(s, t) for s, t in pool if t and now - t > AWAY]
    order = sorted(pool, key=lambda x: -(math.log(2 + x[0].plays) + 2 * x[0].loved) * _luck(k, x[0].id))
    when = {s.id: t for s, t in order}
    this = time.localtime(now).tm_year
    return [_song(s, "Last played in " + time.strftime("%B" if time.localtime(when[s.id]).tm_year == this else "%B %Y", time.localtime(when[s.id])))
            for s in _spread([s for s, _t in order], MOST)]


def albums(k):
    """Albums with songs they liked."""
    count = Counter(s.album_id for s in k.songs.values() if s.album_id and _liked(s))
    pool = [(n, a) for a, n in count.items() if k.shelf.albums[a]["songs"] >= 3]
    pool.sort(key=lambda x: -x[0] * (0.5 + _luck(k, x[1])))
    return [dict(_place(k, "album", a), note=f"You like {n} of {k.shelf.albums[a]['songs']} songs") for n, a in pool[:MOST]]


def new(k):
    fresh = sorted((s for s in k.songs.values() if k.now - s.at < LATELY), key=shelf.ORDER["songs"]["new"])
    return [_song(s) for s in fresh[:MOST * 2]]


# ------------------------------------------------------------------------------------------------ rows the station's picking makes
class Picks:
    """The station's songs (by key) beside the shelf's (by id)."""

    def __init__(self, k, songs, taste, nid, rule):
        self.k, self.songs, self.taste, self.nid, self.rule = k, songs, taste, nid, rule
        self.blocked = [key for key in songs.keys if nid.get(key) not in k.songs]
        self.used = set()                               # a song stands in one of the picked rows only
        self.free = np.array([key not in set(self.blocked) for key in songs.keys], dtype=bool) & ~songs.video

    def shown(self, key):
        return self.k.songs.get(self.nid.get(key))


def today(p):
    """TODAY songs, from TASTES of the listener's tastes in turn, so one loud taste doesn't fill the row. -> [[song id, note]]"""
    from sonomill.mixes import station
    rng, queue, out = _dice(p.k.user, p.k.day, "today"), [], []
    starts = station.starts(p.songs, p.taste, TASTES, rng, p.blocked)
    for turn in range(TODAY if starts else 0):
        got = station.more(p.songs, p.taste, [], queue, len(queue) + 1, rng, [starts[turn % len(starts)]], p.blocked, "balanced", p.rule, trial=False)["picks"]
        if not got:
            break
        key = got[0]["id"]
        queue.append(key)
        out.append([p.nid[key], _why(p, got[0]["why"], key)])
    p.used.update(i for i, _note in out)
    return out


def _why(p, why, key):
    like = p.shown((why or {}).get("song")) if (why or {}).get("kind") == "like" else None
    if like and like.title != p.shown(key).title:
        return "Like " + like.title
    last = float(p.taste.last[p.songs.pos[key]])
    return stationweb.why(None if (why or {}).get("kind") in ("like", "other") else why, "", last if np.isfinite(last) else None, p.k.now)


def _sounds(p, keys):
    """How like these songs every song is, 0 to about 1 for each of them, on average."""
    out = np.zeros(len(p.songs.keys))
    for key in keys:
        like = p.songs.like(p.songs.pos[key])
        out += like / (like.max() or 1)
    return out / max(1, len(keys))


def like(p, n=2):
    """"More like <artist>" for n of the artists played most lately, another pair every day: songs by others that sound like theirs."""
    k = p.k
    rng, count = _dice(k.user, k.day, "like"), Counter(s.people[0]["id"] for _t, s in k.heard if s.people)
    top = [i for i, c in count.most_common(8) if c >= 3]
    rng.shuffle(top)
    where, out = {i: key for key, i in p.nid.items()}, []
    for a in top:
        artist = k.shelf.artists[a]
        own = sorted((s for s in artist["all"] if where.get(s.id) in p.songs.pos), key=lambda s: -s.plays)[:3]
        if not own:
            continue
        score = _sounds(p, [where[s.id] for s in own]) * p.free
        score[[i for i, key in enumerate(p.songs.keys) if p.nid[key] in p.used or p.taste.resting[i]]] = 0
        near = [p.shown(p.songs.keys[i]) for i in np.argsort(-score, kind="stable")[:80] if score[i] > 0]
        near = _spread([s for s in near if s and a not in {x["id"] for x in s.people}], MOST * 2)
        pick = sorted(rng.permutation(len(near))[:MOST].tolist())
        row = [near[i] for i in pick]
        if len(row) < LEAST:
            continue
        p.used.update(s.id for s in row)
        out.append((artist["name"], [[s.id, ""] for s in row]))
        if len(out) == n:
            break
    return out


def stations(p):
    """Stations of three or four artists who go together: one they play a lot, and the ones that sound closest to it. -> [[artist id]]"""
    k = p.k
    rng, where = _dice(k.user, k.day, "stations"), {i: key for key, i in p.nid.items()}
    plays, lately_ = Counter(), Counter(s.people[0]["id"] for _t, s in k.heard if s.people)
    best = {}
    for s in k.songs.values():
        if s.people and where.get(s.id) in p.songs.pos:
            a = s.people[0]["id"]
            plays[a] += s.plays
            best.setdefault(a, []).append(s)
    pool = [a for a in best if len(best[a]) >= 2 and (plays[a] or lately_[a])]
    pool = sorted(pool, key=lambda a: -(lately_[a] * 4 + plays[a]))[:48]
    if len(pool) < 3:
        return []
    rep = {a: max(best[a], key=lambda s: s.plays) for a in pool}
    at = {a: [p.songs.pos[where[s.id]] for s in best[a]] for a in pool}
    left, out = list(pool), []
    while len(left) >= 3 and len(out) < STATIONS:
        head = left.pop(0)
        score = _sounds(p, [where[rep[head].id]])
        close = sorted(left, key=lambda a: -float(np.mean(score[at[a]])) * (0.9 + 0.2 * rng.random()))[:TOGETHER - 1]
        if not float(np.mean(score[at[close[0]]])):
            continue                                    # nothing is known about how it sounds
        left = [a for a in left if a not in close]
        group = [head, *close]
        out.append(group)
    return out


def _picks(k, con):
    """{row: [title, things]} for this day, or None while the station's songs are still being read."""
    from sonomill.mixes import station_score
    uid = k.user["uid"]
    row = con.execute("select * from home_picks where nd_user = ? and day = ?", (k.user["id"], k.day)).fetchone()
    kept = json.loads(row["rows"]) if row else {}
    if row and (len(kept) == 4 or k.now - row["at"] < TRY_AGAIN):
        return kept
    snap = stationweb.index().get()
    if snap is None:
        return kept or None
    with stationweb._LOCK:
        songs, lib = stationweb.songs_of(snap, uid)
        if songs.keys:
            past, loved = stationweb.history(songs, uid, lib, k.now)
            p = Picks(k, songs, past.at(k.now, stars=loved), {key: snap.by_key[(lib, key)] for key in songs.keys}, station_score.chosen(uid))
            if "today" in kept:
                p.used.update(i for i, _note in kept["today"][1])
            else:
                kept["today"] = ["Recommended today", today(p)]
            if "like2" not in kept:
                for n, (name, things) in enumerate(like(p), 1):
                    kept[f"like{n}"] = ["More like " + name, things]
            if "stations" not in kept:
                kept["stations"] = ["Stations for you", stations(p)]
    kept = {i: r for i, r in kept.items() if len(r[1]) >= (FEW if i == "stations" else LEAST)}
    with con:
        con.execute("insert or replace into home_picks (nd_user, day, at, rows) values (?, ?, ?, ?)", (k.user["id"], k.day, k.now, json.dumps(kept)))
    return kept


def _shown(k, i, things):
    """Written down in the morning, looked up now: what has left the library since, or got a Not for me, is out."""
    if i != "stations":
        return [_song(k.songs[s], note) for s, note in things if s in k.songs]
    groups = [[a for a in (_place(k, "artist", x) for x in group) if a] for group in things]
    return [{"type": "station", "artists": [{f: a[f] for f in ("id", "name", "cover")} for a in g]} for g in groups if len(g) >= 2]


# ------------------------------------------------------------------------------------------------ the answer
def hidden(uid):
    kept = (mydash._read_json(mydash._prefs_file(uid), {}) or {}).get("home_hidden")
    return [i for i in kept if i in IDS] if isinstance(kept, list) else []


def rows(user, ApiError, now=None):
    now = time.time() if now is None else now
    con = connect()
    try:
        lists = [(r["at"], r["list"]) for r in con.execute("select list, max(at) at from home_lists where nd_user = ? and at > ? group by list", (user["id"], now - KEEP_LISTS))]
        often = [r["list"] for r in con.execute("select list, count(*) n from home_lists where nd_user = ? and at > ? and list not like '%/%' group by list having n >= 2 "
                                                "order by n desc, max(at) desc limit ?", (user["id"], now - KEEP_LISTS, MOST))]
        no = [r["song"] for r in con.execute("select song from player_marks where nd_user = ? and kind = 'no'", (user["id"],))]
        k = Known(user, shelf.shelf_of(user, ApiError), _heard(user, now, con), now, no)
        picked = _picks(k, con)
    finally:
        con.close()
    made = {"jump": ("Jump back in", "places", jump(k, lists)), "lately": ("Played lately", "songs", lately(k)), "artists": ("Artists you play most", "artists", artists(k)),
            "again": ("Not heard for a while", "songs", again(k)), "albums": ("Albums with songs you like", "albums", albums(k)),
            "new": ("New in your library", "songs", new(k)), "top": ("Your top mixes", "lists", [{"type": "list", "id": i} for i in often]), 
            **{i: (title, "stations" if i == "stations" else "songs", _shown(k, i, things)) for i, (title, things) in (picked or {}).items()}}
    return {"rows": [{"id": i, "title": made[i][0], "kind": made[i][1], "items": made[i][2]} for i in IDS if i in made and len(made[i][2]) >= (FEW if i == "stations" else LEAST)],
            "hidden": hidden(user["uid"]), "loading": picked is None and not stationweb.index().status()["error"]}


def save(user, body, ApiError, now=None):
    if "hidden" in body:
        ids = body["hidden"]
        if not isinstance(ids, list) or any(i not in IDS for i in ids):
            raise ApiError(400, "Unknown row.")
        from sonomill.core import durable
        f = mydash._prefs_file(user["uid"])
        kept = mydash._read_json(f, {}) or {}
        kept["home_hidden"] = sorted(set(ids), key=IDS.index)
        f.parent.mkdir(parents=True, exist_ok=True)
        durable.atomic_write_json(f, kept)
        return {"hidden": kept["home_hidden"]}
    played = str(body.get("played") or "")
    kind, slash, rest = played.partition("/")
    if not shelf.ID.fullmatch(rest if slash else kind) or (slash and kind not in ("artist", "album")):
        raise ApiError(400, "Unknown list.")
    now = time.time() if now is None else now
    con = connect()
    try:
        with con:
            con.execute("insert into home_lists (nd_user, list, at) values (?, ?, ?)", (user["id"], played, now))
            con.execute("delete from home_lists where nd_user = ? and at < ?", (user["id"], now - KEEP_LISTS))
    finally:
        con.close()
    return {"ok": True}
