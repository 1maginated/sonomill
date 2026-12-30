r"""Release Radar (25 Dec 2026, roadmap 82): each listener's playlist of new songs by the artists they play.

Off until the admin switches it on (Settings > Mixes and Discovery, or its step in Get started). Then every night, for each
listener who didn't switch their own off under You > Preferences:

  1. Their artists: the ones they play most (the taste profile, else Navidrome's plays), with at least two songs heard.
  2. Who each artist is. Two artists can share a name, so the name alone never decides: Sonomill asks YouTube Music who made a
     song the listener already has. When that gives nothing, an artist with the same name counts only if one of their songs is
     in the listener's library too. An artist nobody can tell apart is left out and named on the page.
  3. Their new songs: releases that came out in the last few weeks, read from the artist's page on YouTube Music. When an
     artist isn't found there, Deezer is asked (deezer.py), then MusicBrainz, as Library > Following does
     (sonomill/ops/follow.py, roadmap 53). Their songs are then looked up on YouTube.
     The day of an album isn't the day of its songs, so each song is checked by itself: when it came to YouTube, and the
     year in its recording code where Deezer has one. An old song on a new album is left out, and so is one nobody can date.
     From an album only a few songs; live, karaoke and instrumental versions and songs the listener has are left out.
  4. The songs go through the request queue (kind "radar"), so the server's hourly limit, storage cap, blocked words and "is it
     here already" hold. They land in the playlist "Release Radar", newest first. They get no heart and use up none of the
     person's requests.
  5. A song stays for radar_weeks. After that a song with a heart, with two plays, or in a playlist the listener made stays in
     their library and moves to "New for you". Any other leaves the list; when nobody else has it, its file goes to
     radar-removed in the music folder and is deleted from there 30 days later.

Limits (dashboard\config.json "requests", Settings > Mixes and Discovery): radar_enabled, radar_songs, radar_weeks, radar_per_night,
radar_per_release, radar_storage_gb.

Files: digest\release-radar.json (what each artist released; shared, no names of listeners) and listener-radar.json in each
listener's own state folder. The page changes only listener-prefs.json, this job only its own two, so neither loses the other's.

Time: a look-up takes seconds, and a night has 7 minutes for all of them (25 Dec 2026: the first try on a real server spent
them all on finding out who 12 artists are, and read nothing). So an artist is read right after they are found, artists known
from before come first, and what is left goes on the next night. A dry run takes longer, changes no songs or playlists, and
keeps only what it looked up (who an artist is, their new releases), so the next run goes on from there.

    python -m sonoweb.radar [--dry-run] [--uid u2] [--minutes 15]
"""
import argparse, json, os, re, shutil, sys, time
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

if __package__ in (None, ""):              # run as a script (run-digest.ps1): python C:\navidrome\sonoweb\radar.py
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sonoweb import catalog, deezer, reqqueue, settings as S, songsearch  # noqa: E402
from sonomill.core import durable  # noqa: E402

FILE = "release-radar.json"
LIST = "Release Radar"
KIND = "radar"
MAX_ARTISTS = 40           # per listener, the most played first
MIN_SONGS = 2              # songs by an artist somebody has played before the artist counts as one of theirs
CHECK_EVERY = 20 * 3600    # an artist several people play is read once a night
RETRY_UNKNOWN = 14 * 86400
READS_PER_ARTIST = 4       # new releases opened per artist and night
FULL_AGE = 7 * 86400       # with a full list, only a song that has been there this long makes room for a newer one
KEEP_PLAYS = 2
REMOVED_DAYS = 30
BUDGET_S = 420             # nothing is asked after this; the artists left come first the next night
DRY_BUDGET_S = 900         # a dry run: somebody waits for it, and it should show real songs
KNOWN_SHARE = 0.6          # of that time for artists known from before, while there are artists still to be found
MB_GIVE_UP = 2             # MusicBrainz isn't asked any more tonight after this many calls in a row without an answer ...
MB_BUSY = 6                # ... or this many it refused at once because it is busy: those are over in seconds, and the next may work
DZ_GIVE_UP = 2             # the same for Deezer
YT_BARE = 5                # YouTube Music isn't asked any more tonight after this many artists in a row whose page shows no releases
LATE_DAYS = 10             # a release whose songs still aren't on YouTube after this many days isn't looked for any more
MORE = 3                   # songs of one release looked at beyond radar_per_release, when the first ones turn out to be old
YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
NOT_ARTISTS = {"", "various artists", "unknown artist", "unknown", "va"}
_TAIL = r"(?:[\(\[][^\)\]]*\b(?:%s)\b[^\)\]]*[\)\]]|\s[-\u2013]\s[^-\u2013]*\b(?:%s)\b[^-\u2013]*$)"
_SKIP = "live|karaoke|instrumental|a ?cappella|acapella|commentary|demo"
_TEMPO = r"slowed|sped[ -]up|speed up|nightcore|super slowed|reverb"
SKIP_RE = re.compile(_TAIL % (_SKIP, _SKIP), re.I)
TEMPO_RE = re.compile(r"\b(?:%s)\b" % _TEMPO, re.I)


_clock = time.time         # replaced in tests


def _fold(s):
    from sonomill.tags import artist_names
    return artist_names.fold(s)


def base(title):
    """A title without what stands in brackets or after a dash as a version note, so "Song (Sped Up)" and "Song" are one."""
    t = re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", title or "")
    t = re.sub(r"\s[-\u2013]\s[^-\u2013]*\b(?:%s|%s|remix|edit|version|mix)\b.*$" % (_SKIP, _TEMPO), " ", t, flags=re.I)
    return _fold(t) or _fold(title)


# ------------------------------------------------------------------------------------------------------------- files
def _read(p):
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def shared_file():
    import sonopaths
    return Path(sonopaths.DIGEST) / FILE


def state_file(uid):
    from sonomill.core import users
    return Path(str(users.state_dir(uid))) / "listener-radar.json"


def choices(uid):
    """What the listener picked on the page: {"on", "songs", "muted": [artist names]}. On unless they switched it off."""
    from sonoweb import mydash
    p = _read(mydash._prefs_file(uid))
    cfg = S.requests()
    n = p.get("radar_songs")
    return {"on": p.get("radar") is not False, "muted": [str(a) for a in p.get("radar_muted") or []],
            "songs": min(100, max(5, n if isinstance(n, int) else cfg["radar_songs"]))}


# ----------------------------------------------------------------------------------------------------- 1. their artists
def _weights(uid, songs):
    """{song id: how much this listener plays it}: the taste profile (browser plays count there), else Navidrome's plays."""
    from sonomill.listening import taste
    prof = taste.profile(uid)
    if prof and prof.get("tracks"):
        return {sid: 0.3 * short + 0.7 * long_ for sid, (_c, short, long_) in prof["tracks"].items()}
    from sonomill.core import ndread
    con = ndread.connect()
    try:
        plays = ndread.plays(con, uid, time.time() - 180 * 86400)
    finally:
        con.close()
    sid = {s["nd_id"]: s["sid"] for s in songs}
    out = defaultdict(float)
    for _t, mid in plays:
        if mid in sid:
            out[sid[mid]] += 1.0
    return dict(out)


def artists(songs, weights, limit=MAX_ARTISTS):
    """[{"key", "name", "sids", "titles"}], most played first: sids are the songs they played most, titles the base titles of
    every song by the artist in their library, to tell namesakes apart, heard the names of the songs they played most."""
    by = {}
    for s in songs:
        k = _fold(s["artist"])
        if not k or s["artist"].strip().lower() in NOT_ARTISTS:
            continue
        a = by.setdefault(k, {"key": k, "name": s["artist"], "w": 0.0, "heard": [], "titles": set()})
        a["titles"].add(base(s["title"]))
        w = float(weights.get(s["sid"]) or 0)
        if w > 0:
            a["w"] += w
            a["heard"].append((w, s["sid"], s["title"]))
    out = [a for a in by.values() if len(a["heard"]) >= MIN_SONGS]
    out.sort(key=lambda a: (-a["w"], a["name"]))
    return [{"key": a["key"], "name": a["name"], "titles": a["titles"],
             "sids": [sid for _w, sid, _t in sorted(a["heard"], reverse=True) if YT_ID.match(sid)][:3],
             "heard": [t for _w, _sid, t in sorted(a["heard"], reverse=True)][:3]} for a in out[:limit]]


# ---------------------------------------------------------------------------------------------------- 2. who they are
def identify(artist, yt, mb, dz=None):
    """"yt:<channel>", "dz:<id>" or "mb:<id>" for this artist, or None when nobody can say which one it is. Raises when one of
    them couldn't be asked and the others don't know, so a bad night isn't remembered as "not found"."""
    broke, answered, page = [], False, False
    for name, ask, service in (("YouTube Music", _identify_yt, yt), ("Deezer", _identify_dz, dz), ("MusicBrainz", _identify_mb, mb)):
        if service is None:
            continue
        try:
            got = ask(artist, service)
            if got:
                return got
            answered = True
        except Exception as e:                       # noqa: BLE001  YouTube Music's pages change; the next one is asked
            broke.append("%s: %s" % (name, type(e).__name__))
            page = page or (ask is _identify_yt and isinstance(e, LookupError))
    # YouTube Music answered with a page that isn't an artist's: that is no bad night, so what the others say counts
    if broke and not (page and answered and len(broke) == 1):
        raise RuntimeError("couldn't be looked up (%s)" % ", ".join(broke))
    return None


def _has_releases(page):
    return any((page.get(k) or {}).get("results") for k in ("singles", "albums"))


def _identify_yt(artist, yt):
    tried = failed = 0
    for vid in artist["sids"]:
        tried += 1
        try:
            tracks = (yt.get_watch_playlist(videoId=vid, limit=1) or {}).get("tracks") or []
        except Exception:                            # noqa: BLE001  one song that is gone says nothing about the artist
            failed += 1
            continue
        for a in (tracks[0].get("artists") or []) if tracks and tracks[0].get("videoId") == vid else []:
            if a.get("id") and _fold(a.get("name")) == artist["key"]:
                try:
                    if _has_releases(yt.get_artist(a["id"]) or {}):
                        return "yt:" + a["id"]
                except Exception:                    # noqa: BLE001  an ordinary channel, not an artist's page
                    pass
    unread, looked = None, 0
    for h in (yt.search(artist["name"], filter="artists", limit=3) or [])[:3]:
        if not h.get("browseId") or _fold(h.get("artist")) != artist["key"]:
            continue
        try:
            page = yt.get_artist(h["browseId"]) or {}
        except LookupError as e:                     # not an artist's page: ytmusicapi misses the parts it looks for
            unread = e
            continue
        if not _has_releases(page):
            continue
        looked += 1
        names = [r.get("title") for k in ("songs", "singles", "albums") for r in (page.get(k) or {}).get("results") or []]
        if any(base(n) in artist["titles"] for n in names if n):
            _shown(yt, True)
            return "yt:" + h["browseId"]
    if looked or unread:
        _shown(yt, bool(looked))
    if unread:
        raise unread
    if tried and failed == tried:
        raise RuntimeError("YouTube Music didn't answer")
    return None


def _shown(yt, releases):
    if isinstance(yt, _Net):
        yt.shown(releases)


def _identify_dz(artist, dz):
    aid = deezer.find(artist, dz)
    return "dz:%d" % aid if aid else None


def _identify_mb(artist, mb):
    from sonomill.ops import follow
    for h in [x for x in follow.find(artist["name"], mb) if _fold(x["name"]) == artist["key"]][:3]:
        groups = follow.release_groups(h["id"], mb)
        if groups is None:
            raise RuntimeError(follow.BUSY)
        if any(base(g.get("title")) in artist["titles"] for g in groups):
            return "mb:" + h["id"]
    return None


# ------------------------------------------------------------------------------------------------- 3. their new songs
def _published(yt, vid):
    """The day a song came out on YouTube, "2026-12-18", or ""."""
    d = (((yt.get_song(vid) or {}).get("microformat") or {}).get("microformatDataRenderer") or {}).get("publishDate") or ""
    return d[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", d) else ""


def video_day(vid):
    """The same from YouTube itself (yt-dlp), for where YouTube Music doesn't say. "" when it can't be read."""
    try:
        d = str(songsearch._ytdlp_json(["--no-playlist", "--ignore-no-formats-error", "--",
                                        "https://www.youtube.com/watch?v=" + vid]).get("upload_date") or "")
    except Exception:                                # noqa: BLE001  too slow, not to be had: nobody knows
        return ""
    return "%s-%s-%s" % (d[:4], d[4:6], d[6:]) if re.match(r"^\d{8}$", d) else ""


def is_new(day, made, since, released):
    """Is a song on a release of that day (released) new itself? day: when its video came out, or "". made: the year in its
    recording code, or 0. None when nobody can tell. Last year's code is fine on a video that is new: a song is often recorded
    in one year and comes out in the next."""
    year = int(released[:4])
    if (day and day < since) or (made and made < year - 1):
        return False
    return True if day or made >= year or (made and released[5:7] == "01") else None


def _track(t, artist):
    names = ", ".join(a.get("name") or "" for a in t.get("artists") or [] if a.get("name")) or artist
    return {"vid": t["videoId"], "title": t.get("title") or "", "artist": names, "duration": int(t.get("duration_seconds") or 0)}


def read_yt(aid, name, known, yt, today, since, per=3):
    """(new releases, release ids to remember) from one artist's YouTube Music page. known: ids read before, None the first
    time. A release with a day in the future is left for later. since and today are days ("2026-12-18")."""
    page = yt.get_artist(aid) or {}
    first, known = known is None, set(known or ())
    out, seen, opened = [], set(), 0
    for kind in ("singles", "albums"):
        for r in (page.get(kind) or {}).get("results") or []:
            rid = r.get("browseId")
            if not rid or rid in known:
                continue
            year = str(r.get("year") or "")
            if year.isdigit() and year < since[:4]:   # not "another year": in late December next year's songs are on the page
                seen.add(rid)
                continue
            if opened >= READS_PER_ARTIST:           # newest first on the page: the first time the rest is the back catalogue
                if first:
                    seen.add(rid)
                continue
            opened += 1
            album = yt.get_album(rid) or {}
            tracks = [_track(t, name) for t in album.get("tracks") or [] if t.get("videoId") and t.get("isAvailable") is not False]
            if not tracks:
                continue
            tracks, days = pick(tracks, per + MORE), {}
            for t in tracks:                         # each song's own day: an album can open with a single from two years ago
                days[t["vid"]] = _published(yt, t["vid"])
                if days[t["vid"]] > today or sum(d >= since for d in days.values()) >= per:
                    break
            if any(d > today for d in days.values()):
                continue                             # not out yet, or only its singles are: read again once it is
            seen.add(rid)
            fresh = [t for t in tracks if days.get(t["vid"], "") >= since]
            day = max([days[t["vid"]] for t in fresh], default="")
            if not any(days.values()) and not first:
                fresh, day = tracks[:per], today     # new on the page since the last look, with no day on it
            if not fresh:
                continue
            # an old record that reached YouTube last week isn't new: its own year has to be the day's, or the year before
            y = str(album.get("year") or year)
            if y.isdigit() and int(day[:4]) - int(y) > (1 if day[5:7] == "01" else 0):
                continue
            out.append({"id": rid, "title": album.get("title") or r.get("title") or "", "date": day,
                        "type": album.get("type") or r.get("type") or kind[:-1].title(), "tracks": fresh})
    return out, seen


def _on_youtube(rid, title, day, kind, tracks, per, search, video, today, since, name):
    """(the release with its new songs as they are on YouTube or None, is it done with?). The songs of a release from Deezer or
    MusicBrainz are looked up by name, artist and length, and the artist's whole name has to be there. Songs older than the
    release are left out (is_new; video(id) is the day of a video). With none on YouTube yet, or none anybody can date, it is
    looked up again the next night, for LATE_DAYS after it came out."""
    from sonomill.ops import playlist_sync, release_get
    found, unsure, theirs = [], 0, set(playlist_sync.words(name)) - {"the", "and"}

    def by_them(q, n):
        return [c for c in search(q, n) or [] if theirs <= set(playlist_sync.words("%s %s" % (c.get("artist") or "", c.get("title") or "")))]
    may = [t for t in tracks if is_new("", t.get("made") or 0, since, day) is not False]       # the code costs no look-up
    for t in pick(may, per + MORE):
        c = release_get.best(t, by_them)
        new = is_new(video(c["ext_id"]), t.get("made") or 0, since, day) if c else None
        if new:
            found.append({"vid": c["ext_id"], "title": t["title"], "artist": t["artist"], "duration": t["duration"]})
        unsure += new is None                        # not on YouTube yet, or nobody knows how old it is
        if len(found) + unsure >= per:
            break
    if found:
        return {"id": rid, "title": title, "date": day, "type": kind, "tracks": found}, True
    return None, not unsure or day < (date.fromisoformat(today) - timedelta(days=LATE_DAYS)).isoformat()


def read_dz(aid, name, known, dz, search, video, today, since, per):
    """(new releases, release ids to remember) of an artist on Deezer. known: ids read before."""
    known, out, seen = set(known or ()), [], set()
    for r in [r for r in deezer.released(aid, since, today, dz) if str(r["id"]) not in known][:READS_PER_ARTIST]:
        rel, done = _on_youtube(str(r["id"]), str(r.get("title") or ""), r["release_date"], str(r.get("record_type") or "").title(),
                                deezer.songs(r["id"], dz), per, search, video, today, since, name)
        if done:
            seen.add(str(r["id"]))
        if rel:
            out.append(rel)
    return out, seen


def read_mb(aid, name, known, mb, search, video, today, since, per):
    """The same from MusicBrainz, for an artist neither YouTube Music nor Deezer shows."""
    from sonomill.ops import follow, release_get
    groups = follow.release_groups(aid, mb)
    if groups is None:
        raise RuntimeError(follow.BUSY)
    known, out, seen, opened = set(known or ()), [], set(), 0
    groups = sorted(groups, key=lambda g: g.get("first-release-date") or "", reverse=True)
    for g in groups:
        day = g.get("first-release-date") or ""
        if g.get("id") in known or len(day) != 10 or not since <= day <= today or not follow._wanted(g, list(follow.PRIMARY)):
            continue
        if opened >= READS_PER_ARTIST:
            break
        opened += 1
        tracks = release_get.release_tracks(g["id"], mb)
        if tracks is None:                           # no answer about this one: the next night
            continue
        rel, done = _on_youtube(g["id"], g.get("title") or "", day, g.get("primary-type") or "", tracks, per, search, video, today, since, name)
        if done:
            seen.add(g["id"])
        if rel:
            out.append(rel)
    return out, seen


def pick(tracks, per, tempo="mixed"):
    """The songs to take from one release: at most `per`, one version of each song, none that is live, karaoke, instrumental
    or shorter than a minute. tempo "none": no slowed or sped-up versions either."""
    out, had = [], set()
    plain = {base(t["title"]) for t in tracks if not TEMPO_RE.search(t["title"])}
    for t in tracks:
        b, slow = base(t["title"]), TEMPO_RE.search(t["title"])
        if b in had or SKIP_RE.search(t["title"]) or 0 < t["duration"] < 60 or (slow and (tempo == "none" or b in plain)):
            continue
        had.add(b)
        out.append(t)
        if len(out) >= per:
            break
    return out


class OutOfTime(RuntimeError):
    """The night's time is over. Says nothing about the artist."""


class _Net:
    """YouTube Music, Deezer and MusicBrainz for one run: nothing is asked once the time is over, an artist's page is fetched
    once, and a service that doesn't answer stops being asked, since each of its calls can wait up to a minute and a half.
    A service that can't help tonight reads as None, and identify() leaves it out."""

    def __init__(self, yt, mb, dz, deadline, log=print, day=video_day):
        self._yt, self._mb, self._dz, self.deadline, self._pages, self.log = yt, mb, dz, deadline, {}, log
        self._day, self._days = day, {}
        self._silent = self._busy = self._dz_silent = self._bare = 0

    def _due(self):
        if _clock() > self.deadline:
            raise OutOfTime("out of time")

    def in_time(self, call):
        def ask(*a, **k):
            self._due()
            return call(*a, **k)
        return ask

    def __getattr__(self, name):                     # get_watch_playlist, search, get_album, get_song
        def ask(*a, **k):
            if self._yt is None:
                self._yt = songsearch._ytmusic()
            return getattr(self._yt, name)(*a, **k)
        return self.in_time(ask)

    def get_artist(self, cid):
        if cid not in self._pages:
            self._pages[cid] = self.__getattr__("get_artist")(cid)
        return self._pages[cid]

    def day(self, vid):
        """The day a video came out, "" when nobody says: YouTube Music in a second where it helps, else YouTube in a few."""
        if vid not in self._days:
            d = ""
            if self.music():
                try:
                    d = _published(self, vid)
                except OutOfTime:
                    raise
                except Exception:                    # noqa: BLE001  YouTube is asked instead
                    pass
            self._due()
            self._days[vid] = d or self._day(vid)
        return self._days[vid]

    def shown(self, releases):
        """Did the pages YouTube Music found for an artist show releases? Where it isn't offered they are ordinary channel pages
        with playlists only (28 Dec 2026, the owner's server), so several artists in a row without any say that asking on is no use."""
        if self._bare >= YT_BARE:
            return
        self._bare = 0 if releases else self._bare + 1
        if self._bare >= YT_BARE:
            self.log("radar: YouTube Music shows no artist's releases here (it isn't offered in every country), so it isn't asked "
                     "any more in this run; Deezer and MusicBrainz are")

    def music(self):
        return self if self._bare < YT_BARE else None

    def deezer(self):
        return self.dz if self._dz_silent < DZ_GIVE_UP else None

    def dz(self, path, **q):
        self._due()
        if self._dz_silent >= DZ_GIVE_UP:
            raise deezer.NoAnswer("gave up tonight")
        try:
            ans = self._dz(path, **q)
        except Exception:
            self._dz_silent += 1
            if self._dz_silent == DZ_GIVE_UP:
                self.log("radar: Deezer doesn't answer, so it isn't asked any more in this run")
            raise
        self._dz_silent = 0
        return ans

    def mb(self, path, params, **k):
        self._due()
        if self._silent >= MB_GIVE_UP or self._busy >= MB_BUSY:
            return {"_error": "gave up tonight"}
        ans = self._mb(path, params, **k)
        lost = not isinstance(ans, dict) or (ans.get("_error") and not ans.get("_missing"))
        busy = bool(lost and isinstance(ans, dict) and ans.get("_busy"))
        self._silent = self._silent + 1 if lost and not busy else 0
        self._busy = self._busy + 1 if busy else 0
        if self._silent == MB_GIVE_UP or self._busy == MB_BUSY:
            self.log("radar: MusicBrainz %s, so it isn't asked any more in this run" % ("is too busy" if busy else "doesn't answer"))
        return ans


def read(aid, name, shared, net, search, cfg, now):
    """Read one artist's new releases into shared["artists"]. -> how many are new. Raises when the page can't be read."""
    today = date.fromtimestamp(now).isoformat()
    keep_from = (date.fromtimestamp(now) - timedelta(weeks=cfg["radar_weeks"])).isoformat()
    rec, (src, plain) = shared["artists"].get(aid), aid.split(":", 1)
    if src == "yt":
        new, seen = read_yt(plain, name, rec and rec.get("seen"), net, today, keep_from, cfg["radar_per_release"])
    elif src == "dz":
        new, seen = read_dz(plain, name, rec and rec.get("seen"), net.dz, search, net.day, today, keep_from, cfg["radar_per_release"])
    else:
        new, seen = read_mb(plain, name, rec and rec.get("seen"), net.mb, search, net.day, today, keep_from, cfg["radar_per_release"])
    rec = rec or {"seen": [], "releases": []}
    rec.update(name=name, at=now, dated=1, seen=(rec["seen"] + sorted(seen))[-600:],
               releases=[r for r in rec["releases"] if r["date"] >= keep_from] + new)
    shared["artists"][aid] = rec
    return len(new)


def undated(shared):
    """Releases read before 30 Dec 2026 went by the album's day alone: they are read again, song by song."""
    for rec in (shared.get("artists") or {}).values():
        if not rec.get("dated"):
            ids = {r["id"] for r in rec.get("releases") or []}
            rec.update(dated=1, releases=[], seen=[s for s in rec.get("seen") or [] if s not in ids], at=0 if ids else rec.get("at") or 0)
    return shared


FOUND = {"yt": "YouTube Music", "dz": "Deezer", "mb": "MusicBrainz"}


def look_up(wanted, new, shared, states, ids, net, search, cfg, now, log, dry=False):
    """Read the releases of the artists known from before (wanted: {id: name}), find out who the new ones are ([(uid, artist)],
    in the order to try them) and read those right away: an artist found and not read brings nobody a song."""
    arts, start = shared.setdefault("artists", {}), _clock()
    share = start + KNOWN_SHARE * (net.deadline - start)

    def last(aid):
        return float((arts.get(aid) or {}).get("at") or 0)

    def ours(aid, name):                             # -> False when the page couldn't be read
        t = _clock()
        try:
            n = read(aid, name, shared, net, search, cfg, now)
        except Exception as e:                       # noqa: BLE001  this artist's turn comes again; the others go on
            if _clock() > net.deadline:
                return True
            log("radar: couldn't read an artist's page (%s)" % type(e).__name__)
            return False
        if dry:
            log("  %s: %d new release(s) (%.0f s)" % (name, n, _clock() - t))
        return True
    due = sorted((a for a in wanted if now - last(a) >= CHECK_EVERY), key=last)
    new, bad, lost, total = list(new), 0, 0, len(wanted)
    while (due or new) and _clock() <= net.deadline:
        if due and not (new and _clock() > share):
            aid = due.pop(0)
            bad += not ours(aid, wanted[aid])
            continue
        (uid, a), t = new[0], _clock()
        who, tried = states[uid]["who"], states[uid].setdefault("tried", {})
        try:
            aid = identify(a, net.music(), net.mb, net.deezer())
        except Exception as e:                       # noqa: BLE001  no answer: asked again, behind the others
            if _clock() > net.deadline:
                break
            if dry:
                log("  %s: %s (%.0f s)" % (a["name"], e, _clock() - t))
            new.pop(0)
            tried[a["key"]], lost = now, lost + 1
            continue
        new.pop(0)
        tried.pop(a["key"], None)
        who[a["key"]] = {"id": aid, "at": now}
        if dry:
            log("  %s: %s (%.0f s)" % (a["name"], "found on " + FOUND[aid[:2]] if aid else "can't tell which artist this is", _clock() - t))
        if aid:
            ids[uid][a["key"]] = aid
            if aid not in wanted:
                wanted[aid], total = a["name"], total + 1
                if now - last(aid) >= CHECK_EVERY:
                    bad += not ours(aid, a["name"])
    for aid in [a for a, r in arts.items() if now - float(r.get("at") or 0) > 90 * 86400]:
        del arts[aid]
    if lost:
        log("radar: %d artist(s) couldn't be looked up; they are asked again later" % lost)
    if bad:
        log("radar: %d of %d artist(s) couldn't be read tonight" % (bad, total))
    if due or new:
        log("radar: out of time, %d artist(s) wait for the next %s" % (len(due) + len(new), "run" if dry else "night"))


def _keep_lookups(states, shared, now):
    """What a dry run looked up, put beside what the files hold now: a real run may have written them meanwhile."""
    have = _read(shared_file())
    arts = have.setdefault("artists", {})
    for aid, rec in shared.get("artists", {}).items():
        if float(rec.get("at") or 0) > float((arts.get(aid) or {}).get("at") or 0):
            arts[aid] = rec
    shared_file().parent.mkdir(parents=True, exist_ok=True)
    durable.atomic_write_json(str(shared_file()), have)
    for uid, st in states.items():
        fresh = {k: w for k, w in (st.get("who") or {}).items() if w["at"] == now}
        tried = {k: t for k, t in (st.get("tried") or {}).items() if t == now}
        if fresh or tried:
            f = state_file(uid)
            old = _read(f)
            old.setdefault("who", {}).update(fresh)
            old["tried"] = {k: t for k, t in dict(old.get("tried") or {}, **tried).items() if k not in fresh}
            f.parent.mkdir(parents=True, exist_ok=True)
            durable.atomic_write_json(str(f), old)


# ----------------------------------------------------------------------------------------------------- 4. the playlist
def candidates(ids, shared, state, muted, library, cfg, tempo, today):
    """New songs for one listener, newest first: from their artists' releases, not given before, not in their library."""
    since = (date.fromisoformat(today) - timedelta(weeks=cfg["radar_weeks"])).isoformat()
    had = set(state.get("songs") or {}) | set(state.get("past") or {})
    titles = {(s["by"], base(s["title"])) for s in (state.get("songs") or {}).values()}
    out = []
    for key, aid in ids.items():
        rec = (shared.get("artists") or {}).get(aid)
        if not rec or key in muted:
            continue
        for r in rec["releases"]:
            if not since <= r["date"] <= today:
                continue
            for t in pick(r["tracks"], cfg["radar_per_release"], tempo):
                k = (key, base(t["title"]))
                if t["vid"] in had or k in titles or any(s["sid"] == t["vid"] for s in library) \
                        or catalog.find_local(library, rec["name"], t["title"], t["duration"]):
                    continue
                titles.add(k)
                out.append(dict(t, by=key, name=rec["name"], album=r["title"], date=r["date"]))
    out.sort(key=lambda t: t["date"], reverse=True)
    return out


def held(uid, vids):
    """Which of these songs the listener wants to keep: with a heart, played twice, or in a playlist they made themselves.
    Raises when Navidrome's database can't be read, so nothing leaves on a guess."""
    from sonomill.core import ndread, users
    vids = set(vids)
    if not vids:
        return set()
    con = ndread.connect()
    try:
        where, args = ndread.lib_sql("m", uid, con, own_only=True)
        by = {}
        for mid, path in con.execute("select m.id, m.path from media_file m where" + where, args):
            v = Path(str(path).replace("\\", "/")).stem
            if v in vids:
                by[mid] = v
        me = ndread.user_id(uid, con)
        made = set(_read(Path(str(users.state_dir(uid))) / "brain-playlists.json").get("owned") or {})       # lists Sonomill made for them
        keep = {by[i] for i, n, star, _r in ndread.annotations(con, uid) if i in by and (star or (n or 0) >= KEEP_PLAYS)}
        for pid, name, mid in con.execute("select p.id, p.name, t.media_file_id from playlist p join playlist_tracks t on "
                                          "t.playlist_id = p.id where p.owner_id = ? and coalesce(p.path, '') = ''", (me,)):
            if mid in by and pid not in made and not str(name).startswith("["):
                keep.add(by[mid])
        return keep
    finally:
        con.close()


def _lists_with(vid):
    """Is this song in any playlist file on the server, apart from Release Radar and the daily mixes?"""
    import sonopaths
    lib = Path(sonopaths.LIB)
    for f in list(lib.glob("*.m3u*")) + list((lib / "_playlists").glob("*/*.m3u*")):
        if f.stem.startswith("Daily") or f.stem.endswith(LIST):
            continue
        if vid in f.read_text(encoding="utf-8-sig", errors="replace"):
            return True
    return False


def in_use(vid):
    """Does anything else on this server need the file? Unsure counts as yes."""
    import sonopaths
    from sonomill.fetch import sources
    try:
        if vid in sources.refs():
            return True
        ids = Path(sonopaths.MUSIC) / "playlist-ids.txt"       # the owner's main playlist as sync.ps1 last read it
        return (ids.exists() and vid in ids.read_text(encoding="utf-8", errors="replace")) or _lists_with(vid)
    except Exception:                                # noqa: BLE001
        return True


def removed_dir():
    import sonopaths
    return Path(sonopaths.MUSIC) / "radar-removed"


def _set_aside(path, uid):
    """Move a song nobody has any more, with its lyrics files, to radar-removed, and take it out of the listener's library."""
    import sonopaths
    from sonomill.accounts import library as mirror
    path, lib = Path(path), Path(sonopaths.LIB).resolve()
    for f in [path] + [path.with_suffix(x) for x in mirror.SIDECARS]:
        if not f.is_file():
            continue
        rel = f.resolve().relative_to(lib)           # a path outside the library raises: never touched
        dst = removed_dir() / f.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            dst.unlink()                             # the same song, set aside before
        shutil.move(str(f), str(dst))
        os.utime(dst)                                # its 30 days start now
        if uid != "u1":
            (Path(mirror.LISTENERS) / uid / "songs" / rel).unlink(missing_ok=True)


def purge(now, log=print):
    n = 0
    for f in removed_dir().glob("*") if removed_dir().is_dir() else ():
        if f.is_file() and now - f.stat().st_mtime > REMOVED_DAYS * 86400:
            f.unlink()
            n += 1
    if n:
        log("radar: deleted %d file(s) set aside more than %d days ago" % (n, REMOVED_DAYS))


def write_list(uid, songs):
    """The playlist file: every song that is here, newest release first. -> True when it changed."""
    f, entry = reqqueue.list_file(uid, KIND)
    rows = sorted((s for s in songs.values() if s.get("file") and Path(s["file"]).is_file()),
                  key=lambda s: (s["date"], s["added"]), reverse=True)
    if not rows and not f.exists():
        return False
    text = "\n".join(["#EXTM3U"] + [entry(s["file"]) for s in rows]) + "\n"
    if f.exists() and f.read_text(encoding="utf-8-sig") == text:
        return False
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    durable.replace_retry(tmp, f)
    return True


def settle(user, state, on, size, cfg, now, con, log, keeps=held):
    """Bring the listener's songs up to date with the queue, then decide about the ones whose time is over."""
    uid, songs = user["uid"], state.setdefault("songs", {})
    past = state.setdefault("past", {})
    for vid, s in list(songs.items()):
        row = con.execute("select r.id, r.state, r.file, w.kind from requests r left join wants w on w.request_id = r.id and "
                          "w.nd_user = ? where r.key = ?", (user["id"], "yt:" + vid)).fetchone()
        if row is None or row["kind"] is None or row["state"] in ("failed", "denied"):
            past[vid] = {"at": now, "why": "failed"}         # not to be had, or an admin said no
            del songs[vid]
        elif row["kind"] != KIND:                            # they asked for it themselves since: theirs for good
            past[vid] = {"at": now, "why": "kept"}
            del songs[vid]
        elif row["state"] == "ready":
            if not row["file"] or not Path(row["file"]).is_file():
                from sonomill.fetch import sources
                moved = next((d / (vid + ".mp3") for d in sources.STORES if (d / (vid + ".mp3")).is_file()), None)
                if moved is None:
                    continue                                 # its drive may be away; say nothing yet
                s["file"] = str(moved)
            else:
                s["file"] = row["file"]
            s.setdefault("here", now)
    here = sorted((v for v, s in songs.items() if s.get("here")), key=lambda v: (songs[v]["date"], songs[v]["here"]))
    done = [v for v in here if not on or now - songs[v]["here"] >= cfg["radar_weeks"] * 7 * 86400]
    waiting = state.pop("waiting", 0) if on else 0           # newer songs that found no room last night
    over = min(waiting, max(0, len(songs) - len(done) + waiting - size))
    done += [v for v in here if v not in done and now - songs[v]["here"] >= FULL_AGE][:over]
    if not done:
        return 0, 0
    try:
        stay = keeps(uid, done)
    except Exception as e:                                   # noqa: BLE001
        log("radar %s: nothing leaves tonight, Navidrome's plays couldn't be read (%s)" % (uid, type(e).__name__))
        return 0, 0
    kept = left = 0
    leaving = {}
    for vid in done:
        s = songs.pop(vid)
        past[vid] = {"at": now, "why": "kept" if vid in stay else "left"}
        if vid in stay:
            reqqueue.add_to_list(uid, "grow", s["file"])
            con.execute("update wants set kind = 'grow' where nd_user = ? and request_id in (select id from requests where key = ?)",
                        (user["id"], "yt:" + vid))
            kept += 1
        else:
            leaving[vid] = s
            left += 1
    con.commit()
    write_list(uid, songs)                                   # first out of the list, then the file
    for vid, s in leaving.items():
        rid = con.execute("select id from requests where key = ?", ("yt:" + vid,)).fetchone()[0]
        con.execute("delete from wants where request_id = ? and nd_user = ?", (rid, user["id"]))
        if not con.execute("select 1 from wants where request_id = ?", (rid,)).fetchone() and not in_use(vid):
            try:
                _set_aside(s["file"], uid)
                con.execute("update requests set state = 'denied', reason = 'Left Release Radar.', decided_by = 'radar', bytes = 0, "
                            "updated = ? where id = ?", (now, rid))
            except (OSError, ValueError) as e:
                log("radar %s: a song's file stays where it is (%s)" % (uid, type(e).__name__))
        con.commit()
    for v in [v for v, p in past.items() if now - p["at"] > 400 * 86400]:
        del past[v]
    return kept, left


def storage(con):
    return int(con.execute("select coalesce(sum(bytes), 0) from requests where state = 'ready' and id in (select request_id "
                           "from wants where kind = ?)", (KIND,)).fetchone()[0])


def _people(only=None):
    from sonomill.core import users
    for u in users.all():
        if only and u["uid"] != only:
            continue
        try:
            nd = users.nd_user_id(u["uid"])
            name = users.nd_user_name(u["uid"])
        except Exception:                                    # noqa: BLE001  not linked to a Navidrome login yet
            continue
        if nd and name:
            yield {"id": nd, "username": name, "uid": u["uid"], "is_admin": u["uid"] == users.OWNER_UID}


def run(dry=False, only=None, log=print, now=None, yt=None, mb=None, dz=None, search=None, people=None, budget=None, day=None):
    cfg = S.requests()
    if not (cfg["enabled"] and cfg["youtube_music"]):
        log("radar: song requests or YouTube Music are switched off, so nothing new is fetched")
        return 0
    from sonoweb import mydash
    from sonomill.ops import follow, playlist_sync
    now, search = now or time.time(), search or playlist_sync._ytm_search
    net = _Net(yt, mb or follow._mb_default, dz or deezer.ask, _clock() + (budget or (DRY_BUDGET_S if dry else BUDGET_S)), log, day or video_day)
    people = list(_people(only)) if people is None else people
    shared, states, on = undated(_read(shared_file())), {}, {}
    today = date.fromtimestamp(now).isoformat()
    con = reqqueue.connect()
    try:
        if not dry:
            purge(now, log)
        if not cfg["radar_enabled"] and not dry and not any(_read(state_file(u["uid"])).get("songs") for u in people):
            log("radar: switched off (Settings > Mixes and Discovery)")
            return 0
        wanted, ids, theirs, new = {}, {}, {}, []
        for user in people:                                  # first who wants what, so one artist is read once for everybody
            uid = user["uid"]
            state = states[uid] = _read(state_file(uid))
            c = choices(uid)
            on[uid] = bool((cfg["radar_enabled"] or dry) and c["on"])      # a dry run shows what switching it on would bring
            if not dry and (state.get("songs") or not on[uid]):
                kept, left = settle(user, state, on[uid], c["songs"], cfg, now, con, log)
                if kept or left:
                    log("radar %s: %d song(s) kept, %d left" % (uid, kept, left))
            if not on[uid]:
                state.pop("unknown", None)
                continue
            songs = catalog.load(uid, "own")
            try:
                mine = artists(songs, _weights(uid, songs))
            except Exception as e:                           # noqa: BLE001
                log("radar %s: couldn't read what they play (%s)" % (uid, type(e).__name__))
                continue
            muted, who = {_fold(m) for m in c["muted"]}, state.setdefault("who", {})
            theirs[uid] = mine = [a for a in mine if a["key"] not in muted]
            tried = state["tried"] = {k: t for k, t in (state.get("tried") or {}).items() if k in {a["key"] for a in mine}}
            ids[uid], ask = {}, []
            for a in mine:
                w = who.get(a["key"])
                if not w or (not w["id"] and now - w["at"] > RETRY_UNKNOWN):
                    ask.append(a)
                elif w["id"]:
                    ids[uid][a["key"]] = w["id"]
                    wanted.setdefault(w["id"], a["name"])
            ask.sort(key=lambda a: tried.get(a["key"], 0))   # else the most played first, as they come
            new += [(n, uid, a) for n, a in enumerate(ask)]
        new.sort(key=lambda x: x[0])                         # everybody's first artist, then everybody's second
        if wanted or new:
            look_up(wanted, [x[1:] for x in new], shared, states, ids, net, net.in_time(search), cfg, now, log, dry)
            if dry:
                _keep_lookups(states, shared, now)
            else:
                shared_file().parent.mkdir(parents=True, exist_ok=True)
                durable.atomic_write_json(str(shared_file()), shared)
        for uid, mine in theirs.items():
            who = states[uid]["who"]
            states[uid].update(unknown=[a["name"] for a in mine if a["key"] in who and not who[a["key"]]["id"]], artists=len(ids[uid]))
        room = cfg["radar_storage_gb"] * 1e9 - storage(con)
        for user in people:
            uid = user["uid"]
            if uid in ids:
                c, state = choices(uid), states[uid]
                new = candidates(ids[uid], shared, state, {_fold(m) for m in c["muted"]}, catalog.load(uid, "own"), cfg,
                                 mydash._tempo_prefs(uid)["tempo_in_mixes"], today)
                space = max(0, c["songs"] - len(state.get("songs") or {}))
                filed, refused = 0, ""
                for t in new[:min(space, cfg["radar_per_night"])]:
                    if room <= 0:
                        refused = "the storage for Release Radar is full"
                        break
                    if dry:
                        log("  would add %s - %s (%s)" % (t["artist"], t["title"], t["date"]))
                        filed += 1
                        continue
                    ok, res = reqqueue.submit(user, {"source": "ytm", "ext_id": t["vid"], "title": t["title"], "artist": t["artist"],
                                                     "url": "https://music.youtube.com/watch?v=" + t["vid"],
                                                     "duration": t["duration"]}, kind=KIND, now=now, con=con)
                    if not ok:
                        refused = res["message"]
                        continue
                    room -= 1e6 * max(1.0, t["duration"] / 60)          # about a megabyte a minute, until its size is known
                    state.setdefault("songs", {})[t["vid"]] = {k: t[k] for k in ("title", "artist", "album", "date", "by", "name")}
                    state["songs"][t["vid"]]["added"] = now
                    filed += 1
                state.update(at=now, waiting=max(0, len(new) - filed) if space < len(new) else 0)
                log("radar %s: %s %d new song(s) from %d artist(s)%s" % (uid, "would add" if dry else "added", filed, len(ids[uid]),
                                                                       "; " + refused if refused else ""))
            if not dry:
                state_file(uid).parent.mkdir(parents=True, exist_ok=True)
                durable.atomic_write_json(str(state_file(uid)), states[uid])
                if write_list(uid, states[uid].get("songs") or {}):
                    reqqueue.publish([uid], log=log)
    finally:
        con.close()
    return 0


# --------------------------------------------------------------------------------------------------------- for the page
def view(uid):
    """What the listener's card shows. Reads their own files only."""
    cfg, c, st = S.requests(), choices(uid), _read(state_file(uid))
    songs = sorted((st.get("songs") or {}).values(), key=lambda s: (s["date"], s["added"]), reverse=True)
    return {"allowed": bool(cfg["radar_enabled"] and cfg["enabled"] and cfg["youtube_music"]), "on": c["on"], "weeks": cfg["radar_weeks"],
            "ready": bool(st.get("at")), "artists": st.get("artists") or 0,
            "songs": [{"title": s["title"], "artist": s["artist"], "by": s["name"], "album": s["album"], "date": s["date"],
                       "here": bool(s.get("here"))} for s in songs],
            "unknown": (st.get("unknown") or [])[:20], "muted": c["muted"]}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m sonoweb.radar")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--uid")
    ap.add_argument("--minutes", type=float, help="how long to look artists up (7, a dry run 15)")
    a = ap.parse_args(argv)
    return run(dry=a.dry_run, only=a.uid, budget=a.minutes * 60 if a.minutes else None)


if __name__ == "__main__":
    sys.exit(main())
