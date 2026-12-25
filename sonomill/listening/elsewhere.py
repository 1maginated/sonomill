r"""elsewhere.py - what one listener plays outside Sonomill, kept in one place (roadmap 83c, 25 Dec 2026).

Plan: docs/designs/plays-elsewhere-83c.md. A listener adds a source themselves, on the You page (sonoweb/static/taste.js):

  spotify        Spotify's own download of their data, which their browser reads. Older plays, once.
  listenbrainz   their public ListenBrainz profile, read a few times a day. Spotify's plays arrive there when they link the two, and so
                 do those of any app that reports to ListenBrainz.
  youtube        their YouTube history from Google Takeout, which their browser reads.
  (browser)      what Web Scrobbler already sends here (listen_receiver.py); nothing is kept twice, it is read from its own file.

Each source has one file in the listener's own taste folder, plays-<source>.json: {"v": 1, "songs": [[artist, title, seconds]],
"plays": [[time it began, song, place]], "back": null}. An artist, a title, a length and a time are all that is kept. Disconnecting the
source deletes the file, and what counted from it is gone everywhere.

Three readers, so a play is known everywhere once it is here:
  combine()   the look back and its story (sonoweb/lookbackweb.py): Sonomill's own kept plays plus these
  week()      Your week on Home (sonoweb/mydash.py)
  counts(), recent()   the taste behind the mixes and Discovery (taste_sources.py)

One listen is counted once. Sonomill's own plays come first, then the sources in the order of ORDER; a play of the same song that began
within DUP_S of one already counted is that listen, and each counted play can stand for one other of every source, so a song played four
times in a row on Spotify is still four plays. The same song means the same words and the same version: a slowed upload isn't the original.
Standard library only, no web request.
"""
import sonomill.listening  # noqa: F401,E402  (puts the app folder on the import path)
import re
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from functools import lru_cache

import sonopaths as _sp

from sonomill.listening import taste_sources as TS

ORDER = ("spotify", "listenbrainz", "youtube")      # which one's own word counts first: the service's own list before a copy of it
DUP_S = 10 * 60                                     # the look back's and the digest's rule
SAME_S = 2                                          # two reports with the same start are one listen, whatever they call the song
MIN_S = 30                                          # what Spotify itself counts as a play
KEEP_YEARS = 2                                      # this year and the two before it
MAX_PLAYS = 150_000                                 # the newest ones, in one source
MAX_SECONDS = 4 * 3600
QUIET_DAYS, QUIET_PLAYS = 14, 20                    # a link that brought plays and then none for this long has most likely ended
LIBRARY_S = 3600
PLACES = {"spotify": "Spotify", "youtube": "YouTube", "apple": "Apple Music", "deezer": "Deezer", "soundcloud": "SoundCloud",
          "tidal": "Tidal", "bandcamp": "Bandcamp", "other": "Other apps", "sonomill": "Sonomill"}
_HOSTS = (("spotify", "spotify"), ("youtu", "youtube"), ("apple", "apple"), ("deezer", "deezer"), ("soundcloud", "soundcloud"),
          ("tidal", "tidal"), ("bandcamp", "bandcamp"))


def place_of(*names):
    """A service's domain or name, as a listen reports it -> one of PLACES."""
    for name in names:
        s = str(name or "").lower()[:200]
        for part, place in _HOSTS:
            if part in s:
                return place
    return "other"


# ------------------------------------------------------------------------------------------------------------ one song, one name
_FEAT = re.compile(r" ?[(\[](?:feat|ft|featuring|with)\b[^)\]]{0,200}[)\]]| (?:feat|ft|featuring)\b.{0,200}$", re.I)
_YEAR = r"(?:\d{4} )?(?:digital(?:ly)? )?remaster(?:ed)?(?: \d{4})?(?: version)?"
_REMASTER = re.compile(r" ?[(\[]%s[)\]]| - %s$" % (_YEAR, _YEAR), re.I)


@lru_cache(maxsize=60_000)
def ident(artist, title):
    """The words that make two reports the same song: first artist, title, version. '' when there is nothing to go by."""
    from sonomill.tags import songid
    t = " ".join(str(title or "")[:300].split())
    t = _REMASTER.sub("", _FEAT.sub("", t)) or t
    names = songid.artist_names(" ".join(str(artist or "")[:300].split())) or [""]
    p = songid.parse(t)
    who, what = songid.words(songid.fold(names[0])), p["title"] or songid.words(songid.fold(t))
    if not who or not what:
        return ""
    tempo, struct, fx = p["key"]
    return "%s|%s|%s" % (" ".join(who), " ".join(what), " ".join([tempo, *sorted(struct), *sorted(fx)]))


# ------------------------------------------------------------------------------------------------------------ the files
def path(uid, source):
    if source not in ORDER:
        raise TS.TasteError(400, "Unknown source.")
    return TS.folder(uid) / ("plays-%s.json" % source)


def since(now):
    """The first moment that is kept."""
    return int(datetime(datetime.fromtimestamp(now, _sp.TZ).year - KEEP_YEARS, 1, 1, tzinfo=_sp.TZ).timestamp())


def empty():
    return {"v": 1, "songs": [], "plays": [], "back": None}


def read(uid, source):
    d = TS._read(path(uid, source), {})
    return d if isinstance(d.get("songs"), list) and isinstance(d.get("plays"), list) else empty()


def rows(uid, source):
    """[(time it began, artist, title, seconds, place)] of one source, oldest first."""
    d = read(uid, source)
    own = source if source in PLACES else "other"
    return [(p[0], *d["songs"][p[1]], p[2] if len(p) > 2 else own) for p in d["plays"]]


def _number(v, top):
    try:
        v = int(v)
    except (TypeError, ValueError, OverflowError):
        return 0
    return v if 0 < v <= top else 0


def clean(new, now):
    """Rows as they came, checked: [(time, artist, title, seconds, place)]. Anything without a name, or outside the kept years, goes."""
    first, out = since(now), []
    for t, artist, title, seconds, place in new:
        t, artist, title = _number(t, int(now) + 86400), " ".join(str(artist or "")[:200].split()), " ".join(str(title or "")[:200].split())
        if t >= first and ident(artist, title):
            out.append((t, artist, title, _number(seconds, MAX_SECONDS), place if place in PLACES else "other"))
    return out


def add(uid, source, new, now=None, back=None):
    """Put plays into one source's file. What is there already isn't added again, so the same download can be given twice, and a read may
    overlap the last one. -> how many plays the source has now."""
    now = now or time.time()
    first = since(now)
    pool = Pool()
    pool.add([r for r in rows(uid, source) if r[0] >= first], same=False)
    pool.add(clean(new, now))
    kept = sorted(pool.rows)[-MAX_PLAYS:]
    songs, at, own = [], {}, source if source in PLACES else "other"
    plays = []
    for t, artist, title, seconds, place in kept:
        k = (artist, title)
        if k not in at:
            at[k] = len(songs)
            songs.append([artist, title, 0])
        # the longest time it played: a song that was skipped once doesn't make it shorter
        songs[at[k]][2] = max(songs[at[k]][2], seconds)
        plays.append([t, at[k]] if place == own else [t, at[k], place])
    TS._write(path(uid, source), {"v": 1, "songs": songs, "plays": plays, "back": back}, indent=None)
    return len(plays)


def forget(uid, source):
    if source in ORDER:
        path(uid, source).unlink(missing_ok=True)


# ------------------------------------------------------------------------------------------------------------ one listen, one play
class Pool:
    """Plays that count, added source by source."""

    def __init__(self):
        self.rows, self.by, self.seconds = [], {}, set()

    def add(self, new, key=lambda r: ident(r[1], r[2]), same=True):
        """Add one source's rows (time first). A row is left out when it is a play that is already here: the same song within DUP_S,
        each play here standing for one of them, or (same) any song that began at the same moment. -> the rows that were added."""
        groups, out = defaultdict(list), []
        for r in new:
            if same and not self.seconds.isdisjoint(range(int(r[0]) - SAME_S, int(r[0]) + SAME_S + 1)):
                continue
            groups[key(r)].append(r)
        for k, group in groups.items():
            have, i, fresh = self.by.get(k, []), 0, []
            for r in sorted(group, key=lambda r: r[0]):      # both in order, so repeats pair up one to one
                while i < len(have) and have[i] < r[0] - DUP_S:
                    i += 1
                if i < len(have) and have[i] <= r[0] + DUP_S:
                    i += 1
                else:
                    fresh.append(r)
            self.by[k] = sorted(have + [r[0] for r in fresh])
            out += fresh
        self.rows += out
        self.seconds.update(int(r[0]) for r in out)
        return out


# ------------------------------------------------------------------------------------------------------------ the listener's choices
def on(uid):
    """False when the listener doesn't want these plays in their week and look back (the taste has its own setting, the level)."""
    return TS.load(uid).get("stats", True)


def sources(uid, cfg=None):
    """The connected sources that hold plays and that the admin allows, the most trusted first."""
    have = TS.load(uid)["sources"]
    return [s for s in ORDER if s in have and TS.allowed(s, cfg) and path(uid, s).is_file()]


def stamp(uid, cfg=None):
    """Changes when any of the files does, or the listener's or the admin's switches."""
    out = [on(uid)]
    for s in sources(uid, cfg):
        try:
            st = path(uid, s).stat()
            out.append((s, st.st_size, st.st_mtime_ns))
        except OSError:
            continue
    return tuple(out)


def browser(uid, after, before=None):
    """What Web Scrobbler sent from this listener's browser: music only, as rows. A chapter of a long mix is its own song."""
    from sonomill.listening import ytlistens
    from sonomill.tags import songid
    all_, out = ytlistens.read_listens(ytlistens.DATA, uid), []
    chapters = ytlistens.chapter_videos(all_)
    for r in all_:
        t = r["listened_at"]
        if t < after or (before is not None and t >= before):
            continue
        ms = r.get("duration_ms")
        if songid.video_id(r.get("origin_url")) in chapters and (ms or 0) >= songid.LONG_MS:
            ms = None                                # the whole video's length, not the chapter's
        if songid.listen_kind(dict(r, duration_ms=ms))[0] != "music" or not ident(r.get("artist"), r["title"]):
            continue
        out.append((t, r["artist"], r["title"], _number((ms or 0) / 1000, MAX_SECONDS), place_of(r.get("music_service"), r.get("origin_url"))))
    return out


def videos(uid, after):
    """{ident: YouTube video id} of the songs in browser(), for their picture: the video each was played from most. A chapter of a long
    mix is left out, since that video's picture is the mix's."""
    from sonomill.listening import ytlistens
    from sonomill.tags import songid
    all_, seen = ytlistens.read_listens(ytlistens.DATA, uid), defaultdict(Counter)
    chapters = ytlistens.chapter_videos(all_)
    for r in all_:
        vid = songid.video_id(r.get("origin_url")) if r["listened_at"] >= after else None
        if vid and vid not in chapters:
            seen[ident(r.get("artist"), r["title"])][vid] += 1
    return {k: c.most_common(1)[0][0] for k, c in seen.items() if k}


# ------------------------------------------------------------------------------------------------------------ the library's songs
_LOCK = threading.Lock()
_LIBRARY = {}                    # uid -> (when, {ident: song}, {song key: ident})
_LIBRARY_MAX = 8


def library(uid, now=None):
    """({ident: (song key, Navidrome's id, title, artist, seconds)}, {song key: ident}) of the listener's own library, read again once an
    hour. Empty, and asked again next time, when Navidrome's database can't be read."""
    now = now or time.time()
    with _LOCK:
        hit = _LIBRARY.get(uid)
    if hit and 0 <= now - hit[0] < LIBRARY_S:
        return hit[1], hit[2]
    from sonomill.core import ndread, songkey
    from sonomill.tags import songid
    try:
        con = ndread.connect(row_factory=None, wait=False)
        try:
            lib, args = ndread.lib_sql("", uid, con)
            songs = con.execute("select id, path, title, artist, duration from media_file where missing = 0 and%s order by created_at, path"
                                % lib, args).fetchall()
        finally:
            con.close()
    except Exception:
        return {}, {}
    by, of = {}, {}
    for nid, p, title, artist, seconds in songs:
        v = songkey.of(p)
        a, t = songid.split_title(title or "", artist or "")      # an untagged upload keeps "Artist - Song" as its title
        for k in dict.fromkeys((ident(a, t), ident(artist, title))):
            if k:
                by.setdefault(k, (v, nid, title or v, artist or "", int(seconds or 0)))
                of.setdefault(v, k)
    with _LOCK:
        while len(_LIBRARY) >= _LIBRARY_MAX and uid not in _LIBRARY:
            _LIBRARY.pop(next(iter(_LIBRARY)))
        _LIBRARY[uid] = (now, by, of)
    return by, of


# ------------------------------------------------------------------------------------------------------------ for the look back
def combine(uid, kept, now=None, cfg=None):
    """The look back's kept plays with the ones from elsewhere put in: {"songs", "plays", "saved", "where": {(time, song): place}}. A song
    that is in the library keeps its key there, so its plays add up; another one gets a key of its own and is marked "away". `kept` comes
    back as it is when nothing was added."""
    now = now or time.time()
    if not on(uid):
        return kept
    have, first = sources(uid, cfg), since(now)
    heard = browser(uid, first)
    if not have and not heard:
        return kept
    # 25 Dec 2026: before the first night nothing is kept, and the plays from elsewhere stood there alone. The owner's year began on the
    # day their browser was connected, without a word about the music app. Until that night its plays are read from Navidrome.
    own_app = [] if kept.get("saved") else _scrobbles(uid, first) or []
    by, of = library(uid, now)
    songs, plays, where = dict(kept["songs"]), [tuple(p) for p in kept["plays"]], {}
    names = {v: of.get(v) or ident(s.get("artist"), s.get("title")) or v for v, s in songs.items()}
    pool = Pool()
    pool.add([(t, v) for t, v in plays], key=lambda r: names.get(r[1], r[1]), same=False)
    own = {}
    for t, v in plays:
        own.setdefault(int(t), v)
    for r in heard:                                  # a browser play the digest matched to a library song: only its place is news
        if r[0] in own:
            where[(r[0], own[r[0]])] = r[4]
    mine = {names[v]: v for v in sorted(songs, key=lambda v: not songs[v].get("gone"))}      # one still in the library wins
    lengths, added, video = {}, [], videos(uid, first) if heard else {}
    for new in [own_app, heard] + [rows(uid, s) for s in have]:
        added += pool.add(new)
    usual = _usual([s.get("seconds") for s in songs.values()] + [r[3] for r in added])
    for t, artist, title, seconds, place in added:
        k = ident(artist, title)
        lib = by.get(k)
        v = mine.get(k) or (lib[0] if lib else "~" + k)
        if v not in songs:
            songs[v] = {"title": lib[2], "artist": lib[3], "seconds": lib[4], "genres": [], "id": lib[1], "away": True} if lib else \
                {"title": title, "artist": artist, "seconds": 0, "genres": [], "away": True}
            if not lib and video.get(k):
                songs[v]["video"] = video[k]
        if v[0] == "~":
            lengths[v] = max(lengths.get(v, 0), seconds)
        plays.append((t, v))
        where[(t, v)] = place
    for v, n in lengths.items():
        songs[v]["seconds"] = n or usual
    newest = max([kept.get("saved") or 0] + ([] if kept.get("saved") else [_read_at(uid, s) for s in have]))
    return {"v": 1, "saved": int(newest or now), "songs": songs, "plays": sorted(plays), "where": where}


def _read_at(uid, source):
    return (TS.load(uid)["sources"].get(source) or {}).get("updated_at") or 0


def _usual(seconds):
    """The middle length of the listener's songs, for one whose length nobody reported (YouTube's download)."""
    have = sorted(s for s in seconds if s)
    return have[len(have) // 2] if have else 200


# ------------------------------------------------------------------------------------------------------------ for Home
def week(uid, now=None, cfg=None):
    """The last 7 x 24 hours and the 7 before, everything together: {"last7", "prev7", "places": [[name, plays]], "days": [[day, plays]] for
    14 days, "quiet": as in about()}. None when the listener has nothing from elsewhere, so Home stays as it was."""
    now = now or time.time()
    if not on(uid):
        return None
    after = now - 15 * 86400
    have = sources(uid, cfg)
    others = [browser(uid, after)] + [[r for r in rows(uid, s) if r[0] >= after] for s in have]
    if not have and not others[0]:
        return None
    own = _scrobbles(uid, after)
    if own is None:
        return None
    pool = Pool()
    pool.add(own, same=False)
    for new in others:
        pool.add(new)
    last, prev, by_day = Counter(), 0, Counter()
    for t, *_, place in pool.rows:
        if t > now:
            continue
        by_day[datetime.fromtimestamp(t, _sp.TZ).date()] += 1
        if t > now - 7 * 86400:
            last[place] += 1
        elif t > now - 14 * 86400:
            prev += 1
    today = datetime.fromtimestamp(now, _sp.TZ).date()
    return {"last7": sum(last.values()), "prev7": prev, "places": [[PLACES[p], n] for p, n in sorted(last.items(), key=lambda x: (-x[1], x[0]))],
            "days": [[str(d), by_day[d]] for d in (today - timedelta(days=i) for i in range(13, -1, -1))],
            "quiet": about(uid, "listenbrainz", now)["quiet"] if "listenbrainz" in have else None}


def _scrobbles(uid, after):
    """This listener's plays in their music apps, as rows; None when Navidrome's database can't be read."""
    from sonomill.core import ndread
    try:
        con = ndread.connect(row_factory=None, wait=False)
        try:
            got = con.execute("select s.submission_time, m.artist, m.title, m.duration from scrobbles s join media_file m on m.id = "
                              "s.media_file_id where s.user_id = ? and s.submission_time > ?", (ndread.user_id(uid, con), after)).fetchall()
        finally:
            con.close()
    except Exception:
        return None
    return [(float(t), a or "", n or "", int(d or 0), "sonomill") for t, a, n, d in got]


# ------------------------------------------------------------------------------------------------------------ for the taste
def counts(uid, source, after):
    """[{artist, title, count, last, place}] of one source since a time, most played first; None when it keeps no plays here."""
    if source not in ORDER or not path(uid, source).is_file():
        return None
    out = {}
    for t, artist, title, _, place in rows(uid, source):
        if t < after:
            continue
        o = out.setdefault(ident(artist, title), {"artist": artist, "title": title, "count": 0, "last": 0, "place": place})
        o["count"] += 1
        if t >= o["last"]:
            o["last"], o["place"] = t, place
    return sorted(out.values(), key=lambda x: (-x["count"], -x["last"]))


def recent(uid, source, after):
    """[{artist, title, uts, place}] of one source since a time; None when it keeps no plays here."""
    if source not in ORDER or not path(uid, source).is_file():
        return None
    return [{"artist": a, "title": n, "uts": t, "place": p} for t, a, n, _, p in rows(uid, source) if t >= after]


# ------------------------------------------------------------------------------------------------------------ for the You page
def about(uid, source, now=None):
    """{"plays", "first", "last", "places": [[name, plays]], "quiet": when Spotify's plays stopped coming, or None, "more": older plays are
    still being read}: counts and days, never the songs."""
    if source not in ORDER or not path(uid, source).is_file():
        return None
    d = read(uid, source)
    own = source if source in PLACES else "other"
    n, newest = Counter(), {}
    for p in d["plays"]:
        place = p[2] if len(p) > 2 else own
        n[place] += 1
        newest[place] = max(newest.get(place, 0), p[0])
    quiet = None
    if source == "listenbrainz" and n["spotify"] >= QUIET_PLAYS and (now or time.time()) - newest["spotify"] > QUIET_DAYS * 86400:
        quiet = newest["spotify"]
    return {"plays": len(d["plays"]), "first": d["plays"][0][0] if d["plays"] else None, "last": d["plays"][-1][0] if d["plays"] else None,
            "places": [[PLACES[p], k] for p, k in n.most_common()], "quiet": quiet, "more": d.get("back") is not None}
