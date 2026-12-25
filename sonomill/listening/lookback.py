r"""lookback.py - each listener's own look back: their year, half year and month (roadmap 83, "Wrapped", 25 Dec 2026).

Two halves:

  keep()   runs inside the nightly digest (digest.py), for one listener. It saves their plays, with each song's title, artist,
           genres and length, in <their state folder>\lookback\plays.json. Navidrome forgets the plays of a song that is deleted, and
           a month that nobody saved is gone with them; what is kept here stays, so December still knows about March.
  look()   turns what is kept into one period's numbers. The listener page (sonoweb/lookbackweb.py) calls it when somebody opens
           the page, so a better calculation shows at once, for old months too.

Only the listener sees theirs: the file sits in their own state folder and the page takes the listener from the sign-in.

What the numbers mean:
  plays     Navidrome's own scrobbles plus matched browser listens, as in the digest. Talk (podcasts, essay videos) is left out
            and named apart. A long video mix counts in the time and the plays, but isn't ranked as a song or an artist.
  places    where the plays happened, once the listener added what they play outside Sonomill (elsewhere.py, roadmap 83c). Those plays
            aren't kept here: they are put in when the page is opened, so disconnecting a source takes them out of every period.
  minutes   each play counts the song's whole length
  since     a listener's history starts somewhere. A period that began before it says so, and nothing is compared with time
            that wasn't counted.
  new       a song's first play ever, counted only from NEW_AFTER_DAYS into the history: before that everything would be new
No model, no web request, standard library only.
  python -m sonomill.listening.lookback [2026 | 2026-H2 | 2026-12 | all]     this run's user (SONO_UID; else the owner)
"""
import sonomill.listening  # noqa: F401,E402  (puts the app folder on the import path)
import json
import re
import sys
import time
from bisect import bisect_left
from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import sonopaths as _sp
from sonomill.core.songkey import YOUTUBE_ID

FOLDER, FILE = "lookback", "plays.json"
KINDS = ("year", "half", "month")      # what a listener can switch off; all time comes with any of them
ALL = "all"                # everything kept, as one period: it has no end, so it is never "ready" and never a card on Home
DUP_S = 10 * 60            # the digest's rule: a browser play this close to a scrobble of the same song is that play
MIN_PLAYS = 20             # a period with fewer plays isn't offered: there is nothing to say about it
NEW_AFTER_DAYS = 30
STUCK_PLAYS = 3            # a new song "stuck" once it was played this often, on two days or more
AWAY_DAYS = 90             # a song is "back" after this long, as on the month card
LOOP_PLAYS = 4             # plays of one song on one day worth telling
SHIFT_PLAYS, SHIFT_SHARE, SHIFT_Z = 60, 0.05, 3.0      # a taste shift: plays on each side, share moved, and beyond chance
SHIFT_DAYS = 45            # a year or half year is split into its first and last third only when that many days were counted
NIGHT = range(0, 6)
YOUTUBE = "yt-"             # a cover that isn't Navidrome's: "yt-" and the YouTube video's id (sonoweb/lookbackweb.py cover)
PERIOD = re.compile(r"^(\d{4})(?:-(?:H([12])|(0[1-9]|1[0-2])))?$")


# ------------------------------------------------------------------------------------------------------------ keeping
def path(state):
    return Path(state) / FOLDER / FILE


def empty():
    return {"v": 1, "saved": 0, "songs": {}, "plays": []}


def read(state):
    """What is kept for one listener. Raises ValueError when the file is there but can't be read, so nobody writes over it."""
    f = path(state)
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return empty()
    except (OSError, ValueError) as e:
        raise ValueError("%s can't be read (%s)" % (f, type(e).__name__)) from e
    if not isinstance(d, dict) or not isinstance(d.get("plays"), list) or not isinstance(d.get("songs"), dict):
        raise ValueError("%s isn't a file of kept plays" % f)
    return d


def merge(kept, live):
    """Kept plays [[time, song]] plus tonight's, by time. Tonight's list wins: a play at the same second is the same play even when
    it now names another copy of the song, and a kept browser play is dropped once the scrobble of that listen came in."""
    seconds, near = {int(t) for t, _ in live}, defaultdict(list)
    for t, v in live:
        near[v].append(t)
    for ts in near.values():
        ts.sort()

    def counted(t, v):
        ts = near.get(v)
        if not ts:
            return False
        i = bisect_left(ts, t - DUP_S)
        return i < len(ts) and ts[i] <= t + DUP_S
    extra = [(t, v) for t, v in kept if int(t) not in seconds and not counted(t, v)]
    return sorted([(int(t), v) for t, v in live] + [(int(t), v) for t, v in extra])


def keep(state, plays, S, ids=None, talk=(), mix=(), now=None):
    """Save one listener's plays. plays: [(time, song key)], S: the digest's songs, ids: {key: Navidrome's id} for the covers.
    A song that has left the library keeps what was last known about it. -> how many plays are kept."""
    old = read(state)
    ids = ids or {}
    merged = merge([(p[0], p[1]) for p in old["plays"]], [(t, v) for t, v in plays if v in S])
    songs = {}
    for v in {v for _, v in merged}:
        s = S.get(v)
        if s is None:
            songs[v] = dict(old["songs"].get(v) or {"title": v}, gone=True)
            continue
        row = {"title": s.get("title") or v, "artist": s.get("artist") or "", "seconds": int(s.get("duration") or 0),
               "genres": list(s.get("genres") or [])}
        if ids.get(v):
            row["id"] = ids[v]
        if v in talk or v in mix:
            row["kind"] = "talk" if v in talk else "mix"
        songs[v] = row
    from sonomill.core.durable import atomic_write_text
    f = path(state)
    f.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(str(f), json.dumps({"v": 1, "saved": int(now or time.time()), "songs": songs, "plays": [list(p) for p in merged]},
                                    ensure_ascii=False, separators=(",", ":")))
    return len(merged)


def wanted(state):
    """The kinds of look back one listener wants (You > Preferences). All of them until they choose; [] = none."""
    try:
        p = json.loads((Path(state) / "listener-prefs.json").read_text(encoding="utf-8-sig")).get("lookback")
    except (OSError, ValueError, AttributeError):
        p = None
    return [k for k in KINDS if k in p] if isinstance(p, list) else list(KINDS)


def nightly(state, plays, S, nd2vid, now):
    """The digest's step: keep tonight's plays, unless the admin or the listener switched the look back off. -> a line for the log."""
    from sonoweb import settings
    if not settings.dash()["lookback"]:
        return "off on this server"
    if not wanted(state):
        return "switched off by the listener"
    from sonomill.mixes import video_mixes
    n = keep(state, plays, S, {v: i for i, v in nd2vid.items()}, video_mixes.talk_stems(), video_mixes.mix_stems(), now)
    return "%d plays kept" % n


# ------------------------------------------------------------------------------------------------------------ periods
def span(pid):
    """'2026', '2026-H2' or '2026-12' -> (kind, first day, last day); None for anything else."""
    m = PERIOD.match(str(pid or ""))
    if not m:
        return None
    y, half, month = int(m.group(1)), m.group(2), m.group(3)
    if not 1970 <= y <= 9998:
        return None
    if half:
        return ("half", date(y, 1, 1), date(y, 6, 30)) if half == "1" else ("half", date(y, 7, 1), date(y, 12, 31))
    if month:
        return "month", date(y, int(month), 1), date(y, int(month), monthrange(y, int(month))[1])
    return "year", date(y, 1, 1), date(y, 12, 31)


def name(kind, d):
    return str(d.year) if kind == "year" else "%d-H%d" % (d.year, 1 if d.month < 7 else 2) if kind == "half" else d.strftime("%Y-%m")


class Plays:
    """What is kept, ready to count: rows of (day, hour, time, song key) for music, oldest first. The nightly run comes a few hours into
    a day, so only whole days count: `through` is the last of them, and a period is done once its last day is among them."""

    def __init__(self, kept, tz=None):
        tz = tz or _sp.TZ
        self.songs, self.saved = kept["songs"], int(kept.get("saved") or 0)
        self.through = datetime.fromtimestamp(self.saved, tz).date() - timedelta(days=1)
        self.where = kept.get("where") or {}                         # (time, song key) of a play that wasn't in a music app -> where
        self.rows, self.talk, self.first, self._videos = [], [], {}, None
        for t, v in kept["plays"]:
            at = datetime.fromtimestamp(t, tz)
            if at.date() > self.through:
                continue
            if self.kind(v) == "talk":
                self.talk.append((at.date(), v))
                continue
            self.rows.append((at.date(), at.hour, t, v))
            self.first.setdefault(v, at.date())
        self.days = [r[0] for r in self.rows]
        self.start = self.days[0] if self.days else None

    def span(self, pid):
        """span() of a period, and of all time: from the first day counted to the last one. None for anything else."""
        if pid == ALL:
            return (ALL, self.start, self.through) if self.start else None
        return span(pid)

    def kind(self, v):
        return (self.songs.get(v) or {}).get("kind")

    def between(self, a, b):
        return self.rows[bisect_left(self.days, a):bisect_left(self.days, b + timedelta(days=1))]

    def tagged(self, keys):
        """The plays whose genre Sonomill can know: a song that isn't in the library has none, and mustn't make every share smaller."""
        return [v for v in keys if not (self.songs.get(v) or {}).get("away")]

    def minutes(self, keys):
        return int(round(sum((self.songs.get(v) or {}).get("seconds") or 0 for v in keys) / 60.0))

    def artist(self, v):
        return (self.songs.get(v) or {}).get("artist") or ""

    def cover(self, v):
        """Navidrome's id of the song's cover. A song that isn't in the library has none there, but often a YouTube video whose picture
        it can have: the one it was played from in a browser, or the one it was downloaded from before it left. Else None."""
        s = self.songs.get(v) or {}
        if s.get("id") and not s.get("gone"):
            return s["id"]
        video = s.get("video") or (v if s.get("gone") and YOUTUBE_ID.match(v) else None)
        return YOUTUBE + video if video else None

    def video_covers(self):
        """The YouTube ids that cover() can name: the only pictures this listener's page may ask for."""
        if self._videos is None:
            self._videos = {c[len(YOUTUBE):] for c in map(self.cover, self.songs) if c and c.startswith(YOUTUBE)}
        return self._videos

    def song(self, v, **more):
        s, cover = self.songs.get(v) or {}, self.cover(v)
        out = {"title": s.get("title") or v, "artist": s.get("artist") or ""}
        if cover:
            out["cover"] = cover
        return dict(out, **more)


def periods(P, kinds=KINDS):
    """[{id, kind, done, plays}] of every period with enough plays, newest first; the year before its halves and months, all time last."""
    count, out = Counter(), []
    for d in P.days:
        for k in kinds:
            count[name(k, d)] += 1
    for pid, n in count.items():
        kind, _, b = span(pid)
        if n >= MIN_PLAYS:
            out.append({"id": pid, "kind": kind, "done": b <= P.through, "plays": n})
    out.sort(key=lambda p: (span(p["id"])[2], KINDS[::-1].index(p["kind"])), reverse=True)
    if kinds and len(P.rows) >= MIN_PLAYS:
        out.append({"id": ALL, "kind": ALL, "done": False, "plays": len(P.rows)})
    return out


def news(P, today, kinds=KINDS, seen=()):
    """The one look back worth a card on Home now, or None: a period that just ended (a month for 10 days, a half year for 14, a
    year for all of January), else the year so far in December. seen: what the listener opened or put away."""
    show = {"year": 31, "half": 14, "month": 10}
    have = periods(P, kinds)
    for kind in KINDS:
        for p in have:
            if p["kind"] == kind and p["done"] and p["id"] not in seen and (today - span(p["id"])[2]).days <= show[kind]:
                return p
    if today.month == 12:
        return next((p for p in have if p["id"] == str(today.year) and p["id"] + "~" not in seen), None)
    return None


# ------------------------------------------------------------------------------------------------------------ one period
def _best(counter):
    """The top of a Counter as (value, count), names in order on a tie; None when it is empty."""
    top = sorted(counter.items(), key=lambda kv: (-kv[1], str(kv[0])))
    return top[0] if top else None


def _ranked(counter, n):
    return sorted(counter.items(), key=lambda kv: (-kv[1], str(kv[0])))[:n]


def _genres(P, keys):
    c = Counter()
    for v in keys:
        for g in (P.songs.get(v) or {}).get("genres") or []:
            c[g] += 1
    return c


def _moved(a, na, b, nb):
    """How far a share moved from a of na to b of nb, when it is more than chance would do; else 0."""
    pa, pb, p = a / na, b / nb, (a + b) / (na + nb)
    if abs(pb - pa) < SHIFT_SHARE or p in (0, 1):
        return 0
    return pb - pa if abs(pb - pa) / (p * (1 - p) * (1 / na + 1 / nb)) ** .5 >= SHIFT_Z else 0


def _shifts(P, early, late, ea, la):
    """Genres and artists that took more or less of the listening in `late` than in `early` (two lists of song keys)."""
    ne, nl = len(early), len(late)
    if min(ne, nl) < SHIFT_PLAYS:
        return None
    rows = []
    te, tl = P.tagged(early), P.tagged(late)
    for what, a, b, ne, nl in (
            ("genre", _genres(P, te), _genres(P, tl), len(te), len(tl)),
            ("artist", Counter(filter(None, map(P.artist, early))), Counter(filter(None, map(P.artist, late))), ne, nl)):
        if min(ne, nl) < SHIFT_PLAYS:
            continue
        for k in set(a) | set(b):
            d = _moved(a[k], ne, b[k], nl)
            if d:
                rows.append({"what": what, "name": k, "before": round(a[k] / ne, 3), "after": round(b[k] / nl, 3), "d": d})
    rows.sort(key=lambda r: (-abs(r["d"]), r["name"]))
    out = {"early": [str(x) for x in ea], "late": [str(x) for x in la]}
    for key, up in (("more", True), ("less", False)):
        out[key] = [{k: r[k] for k in ("what", "name", "before", "after")} for r in rows if (r["d"] > 0) is up][:4]
    return out if out["more"] or out["less"] else None


def _streak(days):
    best = end = None
    run, prev = 0, None
    for d in sorted(days):
        run = run + 1 if prev and (d - prev).days == 1 else 1
        prev = d
        if best is None or run > best:
            best, end = run, d
    return {"days": best, "from": str(end - timedelta(days=best - 1)), "to": str(end)} if best and best > 1 else None


def _moments(P, rows, a):
    """Single things to remember: the first song, the fullest day, the longest run of days, a song on repeat, the longest way back."""
    out = {}
    d, _, _, v = rows[0]
    out["first"] = P.song(v, day=str(d))
    by_day = defaultdict(list)
    for d, _, _, v in rows:
        by_day[d].append(v)
    d = max(by_day, key=lambda d: (len(by_day[d]), -d.toordinal()))
    out["busiest"] = {"day": str(d), "plays": len(by_day[d]), "minutes": P.minutes(by_day[d])}
    out["streak"] = _streak(by_day)
    songs = [(d, v) for d, _, _, v in rows if P.kind(v) != "mix"]
    top = _best(Counter(songs))
    if top and top[1] >= LOOP_PLAYS:
        out["loop"] = P.song(top[0][1], day=str(top[0][0]), plays=top[1])
    last, best = {}, None
    for d, _, _, v in P.rows:
        if d > rows[-1][0]:
            break
        if d >= a and v in last and (d - last[v]).days >= AWAY_DAYS and P.kind(v) != "mix" and (best is None or (d - last[v]).days > best[0]):
            best = ((d - last[v]).days, v, d)
        last[v] = d
    if best:
        out["back"] = P.song(best[1], day=str(best[2]), away=best[0])
    return out


def _parts(P, rows, a, b, kind="month"):
    """Each month of a year or half year, or each year of all time: how much was played, and the artist, song and genre that led it."""
    out, m = [], a
    by = defaultdict(list)
    for d, _, _, v in rows:
        by[name(kind, d)].append(v)
    while m <= b:
        keys = by.get(name(kind, m)) or []
        songs = [v for v in keys if P.kind(v) != "mix"]
        art, song = _best(Counter(filter(None, map(P.artist, songs)))), _best(Counter(songs))
        genre = _best(_genres(P, keys))
        out.append({"id": name(kind, m), "plays": len(keys), "minutes": P.minutes(keys), "artist": art[0] if art else None,
                    "song": P.song(song[0], plays=song[1]) if song else None,
                    "genre": {"name": genre[0], "share": round(genre[1] / len(P.tagged(keys)), 3)} if genre else None})
        m = span(name(kind, m))[2] + timedelta(days=1)
    return out


def _new(P, rows, a, b):
    """Songs heard for the first time ever, and how many of them stuck. None while the history is too young to tell."""
    since = max(a, P.start + timedelta(days=NEW_AFTER_DAYS))
    if since > b:
        return None
    keys = {v for d, _, _, v in rows if P.first[v] >= since and P.kind(v) != "mix"}
    plays, days = Counter(v for *_, v in rows if v in keys), defaultdict(set)
    for d, _, _, v in rows:
        days[v].add(d)
    counted = sum(1 for d, *_ in rows if d >= since)
    return {"since": str(since) if since > a else None, "songs": len(keys),
            "stuck": sum(1 for v, n in plays.items() if n >= STUCK_PLAYS and len(days[v]) > 1),
            "share": round(sum(plays.values()) / counted, 3) if counted else 0,
            "top": [P.song(v, plays=n, day=str(P.first[v])) for v, n in _ranked(plays, 5) if n > 1]}


def _places(P, rows):
    """[{place, plays, minutes}] of where the plays happened, most first; None when they were all in the listener's music apps."""
    at = defaultdict(list)
    for *_, t, v in rows:
        at[P.where.get((t, v), "sonomill")].append(v)
    if not at.keys() - {"sonomill"}:
        return None
    from sonomill.listening.elsewhere import PLACES
    return [{"place": PLACES[p], "id": p, "plays": len(vs), "minutes": P.minutes(vs)}
            for p, vs in sorted(at.items(), key=lambda x: (-len(x[1]), x[0]))]


def look(P, pid):
    """One period in numbers, or None when it isn't a period or has too few plays."""
    got = P.span(pid)
    if not got or not P.rows:
        return None
    kind, a, b = got
    rows = P.between(a, b)
    if len(rows) < MIN_PLAYS:
        return None
    end = min(b, P.through)                                          # the last day that was counted
    done = end == b and kind != ALL
    keys = [r[3] for r in rows]
    songs = [v for v in keys if P.kind(v) != "mix"]
    since = P.start if P.start > a else None
    out = {"id": pid, "kind": kind, "from": str(a), "to": str(b), "done": done, "counted_to": str(end), "since": str(since) if since else None,
           "plays": len(rows), "minutes": P.minutes(keys), "songs": len(set(songs)), "artists": len({P.artist(v) for v in songs} - {""}),
           "days": len({r[0] for r in rows})}
    # the period before, up to the same day when this one is still running
    before = []
    if kind != ALL:
        pa = span(name(kind, a - timedelta(days=1)))[1]
        pb = a - timedelta(days=1) if done else min(a - timedelta(days=1), pa + (end - a))
        before = P.between(pa, pb) if P.start <= pa else []
    out["before"] = {"id": name(kind, pa), "to": str(pb), "plays": len(before), "minutes": P.minutes(r[3] for r in before)} if before else None

    c = Counter(songs)
    out["top_songs"] = [P.song(v, plays=n) for v, n in _ranked(c, 25)]
    out["top10_share"] = round(sum(n for _, n in _ranked(c, 10)) / len(songs), 3) if songs else 0
    who, of, months = Counter(filter(None, map(P.artist, songs))), defaultdict(set), defaultdict(set)
    for d, _, _, v in rows:
        if P.kind(v) != "mix" and P.artist(v):
            of[P.artist(v)].add(v)
            months[P.artist(v)].add((d.year, d.month))
    out["top_artists"] = [{"artist": x, "plays": n, "songs": len(of[x])} for x, n in _ranked(who, 10)]
    active = len({(r[0].year, r[0].month) for r in rows})
    if active >= 3 and who:
        x = min(who, key=lambda x: (-len(months[x]), -who[x], x))
        if len(months[x]) >= 3:
            out["loyal"] = {"artist": x, "months": len(months[x]), "of": active, "plays": who[x]}
    tagged = P.tagged(keys)
    out["genres"] = [{"genre": g, "share": round(n / len(tagged), 3)} for g, n in _ranked(_genres(P, tagged), 6)]
    out["places"] = _places(P, rows)

    if kind == "month":
        by = Counter(r[0] for r in rows)
        out["by_day"] = [[str(a + timedelta(days=i)), by[a + timedelta(days=i)]] for i in range((b - a).days + 1)]
        out["shifts"] = _shifts(P, [r[3] for r in before], keys, (pa, pb), (a, end)) if before else None
    else:
        if kind == ALL and b.year > a.year:
            out["years"] = _parts(P, rows, a, b, "year")
        else:
            out["months"] = _parts(P, rows, a, b)
        f = since or a
        n, third = (end - f).days + 1, None
        if n >= SHIFT_DAYS:
            third = timedelta(days=n // 3 - 1)
        out["shifts"] = _shifts(P, [r[3] for r in P.between(f, f + third)], [r[3] for r in P.between(end - third, end)],
                                (f, f + third), (end - third, end)) if third else None

    grid = [[0] * 24 for _ in range(7)]
    for d, h, _, _ in rows:
        grid[d.weekday()][h] += 1
    out["grid"] = grid
    out["night_share"] = round(sum(r[h] for r in grid for h in NIGHT) / len(rows), 3)
    out["new"] = _new(P, rows, a, end) if kind != ALL else None          # over all time every song was new once
    out["moments"] = _moments(P, rows, a)
    mix = Counter(v for v in keys if P.kind(v) == "mix")
    if mix:
        v, n = _best(mix)
        out["mix"] = P.song(v, plays=n, all_minutes=P.minutes(mix.elements()))
    out["talk_minutes"] = P.minutes(v for d, v in P.talk if a <= d <= b)
    return out


def story(P, pid):
    """What only the click-through needs (lookbackweb.view): the minutes of each day, more about the most played song, covers of the most
    played artist's songs, and three songs to guess from when one of them is clearly ahead. For a month also a cover for each day, that of
    the song played most, and for all time the song it began with. None for a period without a look back."""
    got = P.span(pid)
    if not got or not P.rows:
        return None
    kind, a, b = got
    rows = P.between(a, b)
    songs = [(d, v) for d, _, _, v in rows if P.kind(v) != "mix"]
    if len(rows) < MIN_PLAYS or not songs:
        return None
    by = defaultdict(list)
    for d, _, _, v in rows:
        by[d].append(v)
    top = _ranked(Counter(v for _, v in songs), 3)
    v, days = top[0][0], sorted({d for d, x in songs if x == top[0][0]})
    who = _best(Counter(filter(None, (P.artist(x) for _, x in songs))))
    theirs = _ranked(Counter(x for _, x in songs if who and P.artist(x) == who[0]), 25)
    more = {}
    if kind == "month":
        day = defaultdict(Counter)
        for d, x in songs:
            c = P.song(x).get("cover")
            if c:
                day[d][c] += 1
        more["day_covers"] = [(_best(day[d]) or (None,))[0] for d in (a + timedelta(days=i) for i in range((b - a).days + 1))]
    elif kind == ALL:
        d, x = songs[0]
        more["first"] = P.song(x, day=str(d), plays=sum(1 for _, y in songs if y == x))
    return {**more, "minutes": [P.minutes(by.get(a + timedelta(days=i)) or []) for i in range((b - a).days + 1)],
            "song": P.song(v, plays=top[0][1], days=len(days), first=str(days[0])),
            "artist_covers": [c["cover"] for c in (P.song(x) for x, _ in theirs) if "cover" in c][:5],
            "guess": [P.song(x) for x, _ in top] if len(top) == 3 and top[0][1] > top[1][1] else None}


def covers(P, pid, n=5):
    """The covers of the period's most played songs, as Plays.cover() names them."""
    got = P.span(pid)
    c = Counter(r[3] for r in P.between(got[1], got[2]) if P.kind(r[3]) != "mix") if got else {}
    out = [P.song(v).get("cover") for v, _ in _ranked(c, 4 * n)]
    return [x for x in out if x][:n]


def song_ids(P, pid, n=50):
    """Navidrome's ids of the period's most played songs that are still in the library, most played first."""
    got = P.span(pid)
    if not got or not P.rows:
        return []
    c = Counter(r[3] for r in P.between(got[1], got[2]) if P.kind(r[3]) != "mix")
    ids = [P.songs[v].get("id") for v, _ in _ranked(c, len(c)) if v in P.songs and not P.songs[v].get("gone")]
    return list(dict.fromkeys(i for i in ids if i))[:n]


def main():
    from sonomill.core import users
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    P = Plays(read(users.state_dir()))
    if len(sys.argv) > 1:
        print(json.dumps(look(P, sys.argv[1]), ensure_ascii=False, indent=1))
        return 0
    print("%d plays kept, from %s" % (len(P.rows) + len(P.talk), P.start or "no day yet"))
    for p in periods(P):
        print("  %-8s %5d plays%s" % (p["id"], p["plays"], "" if p["done"] else "  so far"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
