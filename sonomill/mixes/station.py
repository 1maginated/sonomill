r"""The station: which song comes next in the browser player (roadmap 79d, 30 Dec 2026). Pure: it reads and writes nothing.

    songs = Songs.of(snapshot, library id)                  what is known about the songs of one library
    taste = History(songs, plays, events).at(now)           what this listener is used to, as of now
    more(songs, taste, session, queue, 5, rng, ...)         {"picks": [...], "ask": [...]}

Hard rules, for every way of picking. Never: a song in `blocked` (Not for me), a video mix, a song that rests. A song rests for
half of its usual gap between plays, 20 hours to 14 days, and so do its other versions. One version of a song in a session, an
artist not again within 8 songs and at most twice in 20, an album not within 15. When fewer than 20 songs are left the album rule
gives way first, then the artist rule. One skip changes little; after three in a row the station changes direction, after six it
stops guessing and offers starting points.

Then one of these rules puts the songs in an order, and one of the first 20 is drawn:

    near     like the song finished last (the same likeness as Instant Mix)
    often    most played in 90 days
    recent   played last
    random   any
    recipe   closer to something finished in this session than to anything skipped, and wanted right now: played often, and
             rested long enough. Every fifth pick then comes from a plain picker, so that the two can be compared in use.

Which one is used isn't a matter of taste: station_score.py replays the listener's own plays, and the recipe is used only for a
listener where it beats every simple rule. Until that score has run the station uses "near".

pools=True first decides between familiar songs (finished 3 times or more, not worn off) and less played ones, by the listener's
share, and orders the songs inside that pool.

Every pick carries the chance it had, so that a later replay can be fair, and a reason that is true, or None.
"""
import sonomill.mixes  # noqa: F401  (puts the app folder on the import path)
from collections import Counter

import numpy as np

from sonomill.audio import similar_parts
from sonomill.listening import skipdata

RULES = ("near", "often", "recent", "random", "recipe")
DEFAULT = ("near", True)            # (rule, pools) until a listener's own plays have been scored
SHARES = {"favourites": 0.9, "balanced": 0.75, "explore": 0.4}

DAY = 86400
FINISHED = 0.8                      # of the song's length
FAMILIAR = 3                        # finished this often
REST_MIN, REST_MAX, REST_NEW, REST_SKIPPED = 20, 14 * 24, 72, 7 * 24            # hours
WORN_TIMES, WORN_MIN = 3, 30 * 24   # not played for 3 times its usual gap, and at least 30 days
NEW_LISTENER = 30                   # different songs finished; below it nothing is familiar yet
ARTIST_GAP, ARTIST_MOST, ARTIST_WINDOW, ALBUM_GAP = 8, 2, 20, 15
FEW = 20                            # fewer songs left than this: a rule gives way
DRAW, HEAT = 20, 0.1                # one of the first 20, chance by exp(score / HEAT)
START, START_LATER, STEP_BACK, MORE = 0.8, 0.4, 0.85, 1.2       # what a finished song counts as a guide
GUIDES, AWAY, MORE_FOR = 8, 10, 10
SKIP = (0.9, 0.7, 0.4)              # a skip before 10 s, before 30 s, before half of the song; a later one says nothing
TURN, STOP = 3, 6                   # skips in a row
STEP_EVERY, PLAIN_EVERY = 8, 5
GROUPS = 12                         # the biggest genres a step to another taste can go to
TEMPO = 0.1
KEPT_LIKES = 500, 8_000_000         # likenesses kept in memory: this many, or for a very big library about 64 MB of them


class Songs:
    """The songs of one library as arrays; a song is its place in `keys` here."""

    def __init__(self, keys, mat=None, row=None, artists=(), albums=(), families=(), genres=None, bpm=None, videos=()):
        """mat[row[i]] is song i's sound, row[i] = -1 without one. artists, albums, families: a number per song, -1 = not known."""
        self.keys, n = list(keys), len(keys)
        self.pos = {k: i for i, k in enumerate(self.keys)}
        ints = lambda v: np.asarray(v, dtype=int) if len(v) else np.full(n, -1)  # noqa: E731
        self.mat = np.zeros((0, 1), dtype=np.float32) if mat is None else mat
        self.row = ints(() if mat is None else range(n) if row is None else row)
        self.artists, self.albums, self.families = ints(artists), ints(albums).copy(), ints(families).copy()
        for a, count in zip(*np.unique(self.albums, return_counts=True)):
            if count > similar_parts.NOT_AN_ALBUM:
                self.albums[self.albums == a] = -1
        alone = self.families < 0
        self.families[alone] = np.flatnonzero(alone) + self.families.max(initial=0) + 1
        self.bpm = np.array([float((bpm or {}).get(k) or 0) for k in self.keys])
        self.video = np.array([k in set(videos) for k in self.keys], dtype=bool)
        self.genres = similar_parts.Genres(self.keys, range(n), genres or {})
        self.group_names, self.group = self._groups(genres or {})
        self._like = {}

    @classmethod
    def of(cls, snap, lib, videos=()):
        """From similar_service's snapshot: every song of one Navidrome library, also those without sound data."""
        from sonomill.tags import songid
        nids = {key: nid for (at, key), nid in snap.by_key.items() if at == lib}
        keys, number, artists, albums, items = sorted(nids), {}, [], [], []
        for i, k in enumerate(keys):
            _key, _lib, album, artist, title, by = snap.songs[nids[k]]
            real = artist and by and by.strip("[]") != "unknown artist"
            artists.append(number.setdefault(("artist", artist), len(number)) if real else -1)
            albums.append(number.setdefault(("album", album), len(number)) if album else -1)
            items.append((nids[k], title, by, k, 0, i))
        pos, families = {k: i for i, k in enumerate(keys)}, np.full(len(keys), -1)
        for key, (_words, _plays, members) in songid.families(songid.Library(items)).items():
            families[pos[key]] = pos[min(members)]
        return cls(keys, snap.mat, [snap.pos.get(k, -1) for k in keys], artists, albums, families,
                   {k: snap.genres[k] for k in keys if k in snap.genres}, snap.bpm, videos)

    def _groups(self, genres):
        """The library's biggest genres, and which of them each song belongs to (its most common one)."""
        from sonomill.mixes import calibrate
        labels = [calibrate.labels(genres.get(k)) for k in self.keys]
        count = Counter(g for gs in labels for g in gs)
        names = [g for g, _n in sorted(count.items(), key=lambda x: (-x[1], x[0]))[:GROUPS]]
        return names, np.array([next((n for n, g in enumerate(names) if g in gs), -1) for gs in labels], dtype=int)

    def like(self, i):
        """How much every song is like song i: Instant Mix's own likeness (sound, lifted by shared genres). Without sound data for
        song i, shared genres and the same artist; a song without it stands in the middle."""
        if i not in self._like:
            if len(self._like) >= max(GUIDES + AWAY, min(KEPT_LIKES[0], KEPT_LIKES[1] // len(self.keys))):
                self._like.clear()
            shared, has = self.genres.like(i), self.row >= 0
            if self.row[i] >= 0:
                out = np.zeros(len(self.keys))
                out[has] = self.mat[self.row[has]] @ self.mat[self.row[i]]
                strong = dict(similar_parts.ON).get("genre", 0)
                if shared is not None and strong:
                    out += strong * out[has].std() * shared
                out[~has] = np.median(out[has])
            else:
                out = 0.3 * ((self.artists == self.artists[i]) & (self.artists[i] >= 0)) + (0 if shared is None else 0.5 * shared)
            self._like[i] = np.maximum(out, 0)
        return self._like[i]


class History:
    """One listener's finished plays [(time, song key)] and judged starts (skipdata.events)."""

    def __init__(self, songs, plays, events=()):
        self.songs = songs
        known = sorted((float(t), songs.pos[k]) for t, k in plays if k in songs.pos)
        self.t, self.i = np.array([t for t, _i in known]), np.array([i for _t, i in known], dtype=int)
        seen, first = set(), []
        for t, i in known:
            first.append((i, int(t // DAY)) not in seen)
            seen.add((i, int(t // DAY)))
        self.new_day = np.array(first, dtype=bool)
        self.events = sorted((e for e in events if e["id"] in songs.pos and e["outcome"] in ("completed", "skipped")), key=lambda e: e["t"])

    def at(self, now, newness=None, stars=()):
        return Taste(self, now, newness, stars)


class Taste:
    """What the listener is used to at one moment, as arrays over the songs."""

    def __init__(self, history, now, newness=None, stars=()):
        songs, n = history.songs, len(history.songs.keys)
        cut = np.searchsorted(history.t, now)
        t, i, new_day = history.t[:cut], history.i[:cut], history.new_day[:cut]
        events = [e for e in history.events if e["t"] < now]
        self.count, days = np.bincount(i, minlength=n), np.bincount(i[new_day], minlength=n)
        self.lately = np.bincount(i[t >= now - 90 * DAY], minlength=n)
        last, first = np.full(n, -np.inf), np.full(n, np.inf)
        np.maximum.at(last, i, t)
        np.minimum.at(first, i, t)
        self.last = last
        hours = (now - last) / 3600
        gap = np.where(days > 1, (last - first) / 3600 / np.maximum(1, days - 1), 0)
        rest = np.where(days >= 3, np.clip(gap / 2, REST_MIN, REST_MAX), REST_NEW)

        family = np.full(songs.families.max(initial=0) + 1, -np.inf)
        np.maximum.at(family, songs.families, last)
        since = (now - family[songs.families]) / 3600               # any version of it
        quick = np.full(n, -np.inf)
        for e in events:
            if e["outcome"] == "skipped" and e.get("bin") in (0, 1):
                quick[songs.pos[e["id"]]] = e["t"]
        self.resting = (since < rest) | ((quick > last) & (now - quick < REST_SKIPPED * 3600))
        self.familiar = (self.count >= FAMILIAR) & (hours <= np.maximum(WORN_TIMES * gap, WORN_MIN))
        self.is_new = np.count_nonzero(self.count) < NEW_LISTENER

        habit = np.bincount(i, weights=np.maximum(1, (now - t) / 3600) ** -0.5, minlength=n)
        fresh = np.array([(newness or {}).get(k, 0.75) for k in songs.keys])
        if self.is_new:
            self.want = 0.5 + 0.3 * np.isin(np.arange(n), [songs.pos[s] for s in stars if s in songs.pos])
        else:
            self.want = np.where(self.familiar, middle_places(habit) * (1 - 0.5 ** (since / rest)), fresh)
        net = skipdata.net_dislikes(events, now) if skipdata.ENABLED else {}
        self.factor = np.array([max(skipdata.FACTOR_FLOOR, 0.5 ** net[k]) if k in net else 1.0 for k in songs.keys])
        self.gap_days = gap / 24

        self.group_done, self.group_skipped = np.zeros(len(songs.group_names)), np.zeros(len(songs.group_names))
        for e in events:
            g = songs.group[songs.pos[e["id"]]]
            if g >= 0:
                (self.group_done if e["outcome"] == "completed" else self.group_skipped)[g] += 0.5 ** ((now - e["t"]) / DAY / 14)


def middle_places(x):
    """0 to 1, 1 = the highest; equal numbers share the middle of their places."""
    _v, at, count = np.unique(x, return_inverse=True, return_counts=True)
    top = np.cumsum(count) - 1
    return ((top - (count - 1) / 2) / max(1, len(x) - 1))[at]


def finished(play):
    """Songs heard to the end, or nearly."""
    return play.get("end") == "finished" or 0 < FINISHED * (play.get("length") or 0) <= (play.get("listened") or 0)


def skip_weight(play):
    """How much a play says "not this": 0 when it was no skip at all (an error, a closed page, another song chosen) or a late one."""
    if play.get("end") not in ("next", "notforme") or finished(play):
        return 0
    s, half = play.get("listened") or 0, (play.get("length") or 240) / 2
    return SKIP[0] if s < 10 else SKIP[1] if s < 30 else SKIP[2] if s < half else 0


class Session:
    """What this sitting says so far. plays, oldest first: {"id": song key, "end": as in playweb.REASONS, "listened", "length", and
    "more": True after "More like this"}. start: the songs the listener started the station from."""

    def __init__(self, songs, plays, start=(), queue=()):
        self.heard = [songs.pos[p["id"]] for p in plays if p["id"] in songs.pos]
        self.recent = self.heard + [songs.pos[k] for k in queue if k in songs.pos]
        guides, away, left, self.streak, first = [], [], set(), 0, START
        for p in plays:
            i = songs.pos.get(p["id"])
            if i is None:
                continue
            if finished(p):
                self.streak = 0
                guides.append(i)
            elif skip_weight(p):
                self.streak += 1
                away.append((i, skip_weight(p)))
                if self.streak == TURN:
                    left = set(songs.group[guides[-GUIDES:]]) | {songs.group[j] for j, _w in away[-TURN:]}
                    guides, first = [], START_LATER
        self.finished_any = any(map(finished, plays))
        self.turned = self.streak >= TURN
        self.left = left if self.turned else set()                  # the groups to stay away from after a change of direction
        self.last = guides[-1] if guides else None
        self.start = [songs.pos[k] for k in start if k in songs.pos]
        self.away = away[-AWAY:]
        self.guides = [(i, first) for i in self.start] + [(i, STEP_BACK ** n) for n, i in enumerate(guides[::-1][:GUIDES])]
        self.guides += [(songs.pos[p["id"]], MORE) for p in plays[-MORE_FOR:] if p.get("more") and p["id"] in songs.pos]


def allowed(songs, taste, session, blocked=()):
    """Which songs may play now, as a mask."""
    ok = ~(songs.video | taste.resting)
    ok[[songs.pos[k] for k in blocked if k in songs.pos]] = False
    ok &= ~np.isin(songs.families, songs.families[session.recent])
    known = songs.artists[ok & (songs.artists >= 0)]
    gap = min(ARTIST_GAP, len(np.unique(known)) // 3)
    lately = Counter(a for a in songs.artists[session.recent[-(ARTIST_WINDOW - 1):]].tolist() if a >= 0)
    artists = [a for a, n in lately.items() if n >= ARTIST_MOST] if gap == ARTIST_GAP else []
    artists += [a for a in (songs.artists[session.recent[-gap:]].tolist() if gap else ()) if a >= 0]
    by_artist = ~np.isin(songs.artists, artists)
    by_album = ~np.isin(songs.albums, [a for a in songs.albums[session.recent[-ALBUM_GAP:]].tolist() if a >= 0])
    for rule in (ok & by_artist & by_album, ok & by_artist):
        if rule.sum() >= min(FEW, ok.sum()):
            return rule
    return ok


def _scaled(x):
    low, high = x.min(initial=np.inf), x.max(initial=-np.inf)
    return (x - low) / (high - low) if high > low else np.zeros(len(x))


def rate(songs, taste, session, pool, rule, rng=None):
    """A score for each song in `pool` (places of songs), higher = sooner."""
    if rule == "random":
        return np.zeros(len(pool)) if rng is None else rng.random(len(pool))
    if rule == "often":
        return taste.lately[pool].astype(float)
    if rule == "recent":
        return np.where(np.isfinite(taste.last[pool]), taste.last[pool], 0.0)
    if rule == "near":
        guides = [session.last] if session.last is not None else session.start
        return np.max([songs.like(i)[pool] for i in guides], axis=0) if guides else taste.lately[pool].astype(float)
    score = _scaled(taste.want[pool])
    if session.guides:
        near = np.max([w * songs.like(i)[pool] for i, w in session.guides], axis=0)
        if session.away:
            away = np.max([w * songs.like(i)[pool] for i, w in session.away], axis=0)
            fits = near >= away
            if fits.any():
                near = np.where(fits, near, near.min(initial=0) - 1)
                score = score + np.where(fits, 0, -3)               # behind every song that fits
            else:
                near, fits = near - away, np.ones(len(pool), dtype=bool)
        else:
            fits = np.ones(len(pool), dtype=bool)
        scaled = np.zeros(len(pool))
        scaled[fits] = _scaled(near[fits])
        score = score + scaled
    before = songs.bpm[session.recent[-1]] if session.recent else 0
    if before:
        from sonomill.audio import similar_service
        score = score + TEMPO * similar_service._tempo_fits(before, songs.bpm[pool])
    return np.where(score > 0, score * taste.factor[pool], score)


def order(songs, taste, session, ok, rule, pools, share=SHARES["balanced"]):
    """[place of each song in `ok`, 0 = first] as a whole order, for station_score.py. With pools the two are dealt out by share."""
    at = np.flatnonzero(ok)
    parts = [at]
    if pools and not taste.is_new:
        parts = [p for p in (at[taste.familiar[at]], at[~taste.familiar[at]]) if len(p)]
    if len(parts) == 1:
        place = (len(at) - 1) * (1 - middle_places(rate(songs, taste, session, at, rule)))
        return dict(zip(at.tolist(), place.tolist()))
    turn = np.zeros(len(at))
    where = {s: n for n, s in enumerate(at.tolist())}
    for part, part_share in zip(parts, (share, 1 - share)):
        turn[[where[s] for s in part.tolist()]] = ((len(part) - 1) * (1 - middle_places(rate(songs, taste, session, part, rule))) + 0.5) / part_share
    return dict(zip(at.tolist(), ((len(at) - 1) * (1 - middle_places(-turn))).tolist()))


def _draw(pool, score, rng, heat=HEAT):
    """(song, its chance): one of the best DRAW, better ones more often."""
    best = np.argsort(-(score + 1e-9 * rng.random(len(pool))))[:DRAW]
    x = np.exp((score[best] - score[best].max()) / heat)
    chance = x / x.sum()
    n = rng.choice(len(best), p=chance)
    return int(pool[best[n]]), float(chance[n])


def _pool(songs, taste, session, ok, share, pools):
    """The songs the next pick is made from, and what the pool is called."""
    at = np.flatnonzero(ok)
    familiar = at[taste.familiar[at]]
    if taste.is_new:
        if not session.finished_any and not session.start and len(session.recent) < 10:     # one genre after the other until something is finished
            other = at[~np.isin(songs.group[at], songs.group[session.recent])]
            return (other if len(other) else at), "all"
        return at, "all"
    if session.turned:
        other = familiar[~np.isin(songs.group[familiar], [g for g in session.left if g >= 0])]
        return (other if len(other) else familiar if len(familiar) else at), "familiar"
    if session.streak == TURN - 1 and len(familiar):
        return familiar, "familiar"
    if not pools:
        return at, "all"
    lately = session.recent[-7:]
    have = int(taste.familiar[lately].sum())
    first, second = (familiar, "familiar"), (at[~taste.familiar[at]], "less played")
    if have + 1 > share * (len(lately) + 1) + 0.5:
        first, second = second, first
    return first if len(first[0]) else second


def _step(songs, taste, session, ok, rng):
    """Songs of a taste not heard in this session, for one pick in eight. None when there is no such taste."""
    if session.streak or (len(session.recent) + 1) % STEP_EVERY or taste.is_new:
        return None
    heard, at = set(songs.group[session.recent].tolist()), np.flatnonzero(ok & taste.familiar)
    there = [g for g in np.unique(songs.group[at]).tolist() if g >= 0 and g not in heard]
    if not there:
        return None
    luck = [rng.beta(1 + taste.group_done[g], 1 + taste.group_skipped[g]) for g in there]
    return at[songs.group[at] == there[int(np.argmax(luck))]]


def _why(songs, taste, session, i, pool, rule):
    """The biggest true reason: like which song, how often it's played, or another taste."""
    if pool == "step":
        return {"kind": "other", "genre": songs.group_names[songs.group[i]]}
    guides = [(session.last, 1)] if rule == "near" and session.last is not None else session.guides
    guides = [(g, w) for g, w in guides if songs.families[g] != songs.families[i]]   # never itself or a version of it
    if rule in ("near", "recipe") and guides and songs.row[i] >= 0:
        sound, g = max((w * songs.like(g)[i], g) for g, w in guides)
        if sound >= 0.4:                                            # about as close as neighbours in a library get
            return {"kind": "like", "song": songs.keys[g], "finished": g not in session.start}
    if taste.familiar[i] and taste.gap_days[i] > 0:
        return {"kind": "habit", "days": round(float(taste.gap_days[i]), 1)}
    if taste.count[i] == 0:
        return {"kind": "unplayed"}
    return None


def starts(songs, taste, n, rng, blocked=()):
    """n songs to start from, each of another genre: the genres played most first, then the biggest."""
    at = np.flatnonzero(allowed(songs, taste, Session(songs, ()), blocked))
    weight = np.bincount(songs.group[at] + 1, weights=1 + 10.0 * taste.lately[at], minlength=len(songs.group_names) + 1)[1:]
    out = []
    for g in np.argsort(-weight, kind="stable").tolist():
        mine = at[(songs.group[at] == g) & ~np.isin(songs.families[at], songs.families[out])]      # never two versions of one song
        if len(mine) and len(out) < n:
            out.append(_draw(mine, _scaled(taste.want[mine]), rng)[0])
    rest = at[~np.isin(songs.families[at], songs.families[out])]
    while len(out) < n and len(rest):                               # no genres known, or few
        out.append(_draw(rest, _scaled(taste.want[rest]), rng)[0])
        rest = rest[songs.families[rest] != songs.families[out[-1]]]
    return [songs.keys[i] for i in out]


def more(songs, taste, plays, queue, n, rng, start=(), blocked=(), share="balanced", rule=DEFAULT, trial=True):
    """Fill the queue up to n songs. -> {"picks": [{"id", "chance", "pool", "by", "why"}], "ask": [song keys]}. "ask" holds starting
    points, and nothing is picked, when six songs in a row were skipped."""
    name, pools = rule
    queue, picks = list(queue), []
    if Session(songs, plays, start).streak >= STOP:
        return {"picks": [], "ask": starts(songs, taste, 4, rng, blocked)}
    while len(queue) < n:
        session = Session(songs, plays, start, queue)
        ok = allowed(songs, taste, session, blocked)
        if not ok.any():
            break
        step = _step(songs, taste, session, ok, rng)
        pool, label = (step, "step") if step is not None else _pool(songs, taste, session, ok, SHARES[share], pools or share != "balanced")
        by = name
        if name == "recipe" and trial and label != "step" and (len(session.recent) + 1) % PLAIN_EVERY == 0:
            by, chance = "plain", (taste.count[pool] + 1) / (taste.count[pool] + 1).sum()
            at = rng.choice(len(pool), p=chance)
            i, odds = int(pool[at]), float(chance[at])
        elif name == "random":
            i, odds = int(rng.choice(pool)), 1 / len(pool)
        else:
            score = rate(songs, taste, session, pool, name)
            i, odds = _draw(pool, score if name == "recipe" else _scaled(score), rng)
        picks.append({"id": songs.keys[i], "chance": round(odds, 5), "pool": label, "by": by, "why": _why(songs, taste, session, i, label, by)})
        queue.append(songs.keys[i])
    return {"picks": picks, "ask": []}
