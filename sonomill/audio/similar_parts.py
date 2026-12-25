r"""Extra reasons for a similar song, beside its sound (roadmap 76 step 2, 24 Dec 2026). Genre is on.

Instant Mix orders the library by sound and tempo (similar_service.py). Each part here adds one more reason, and similar_score.py
measures every part on its own against today's order, on what was really played. A part goes into ON only after that score
says it helps.

24 Dec 2026, the first score on real listening (one library, 1,012 pairs of songs on 18 days): genre in its strong form brought the
songs really played next 1.7 points higher (57.2 before, 50 is chance), and the gain held on days it wasn't picked from. "kind" and
"voice" lowered the score, "together" gained 0.2, the others nothing that is sure.

Parts that lift songs, each in two strengths:
    genre     shares genres with the song you start from
    kind      slowed with slowed, sped-up and nightcore with their own, normal speed with normal speed
    voice     sung with sung, instrumental with instrumental
    together  this listener finished them in one sitting before (a skip right after counts against)
    skips     this listener skips it a lot lately: moved down
Parts that change which songs make the list:
    versions  one version of a song, and none of the song you start from
    no-mixes  no hour-long video mixes, loops or talk
    artist    at most 3 of 20 songs by one artist
    album     at most 2 of 20 songs from one album

A song about which nothing is known (no genre, no lyrics looked up) is neither lifted nor moved down.
"together" and "skips" need to know whose list it is. The score knows; Instant Mix doesn't yet, so ON can't hold them.
"""
import math
from functools import cached_property

import numpy as np

LIFTS = ("genre", "kind", "voice", "together", "skips")
LISTS = ("versions", "no-mixes", "artist", "album")
LISTENER = ("together", "skips")
SOME, MORE = 0.5, 1.5           # a lift's strength, in units of how much the sound scores of a library differ (1 standard deviation)
ON = (("genre", MORE),)         # what Instant Mix uses: (part, strength) pairs; () = sound and tempo alone
MOST = {"artist": 0.15, "album": 0.10}
NOT_AN_ALBUM = 40               # a folder or playlist name used as the album holds more songs than this


class Genres:
    """Which songs share genres. rows: the vector rows that count (a library, or everything); genres_of: {song key: [genre]}."""

    def __init__(self, keys, rows, genres_of):
        from sonomill.mixes import calibrate
        self.rows = np.asarray(rows, dtype=int)
        labels = {r: calibrate.labels(genres_of.get(keys[r])) for r in self.rows.tolist()}
        every = {g: i for i, g in enumerate(sorted(set().union(*labels.values())))} if labels else {}
        self.has = np.zeros((len(keys), len(every)), dtype=np.float32)
        for r, gs in labels.items():
            self.has[r, [every[g] for g in gs]] = 1
        self.how_many = self.has.sum(1)

    def like(self, seed):
        """Per vector row, 0 to 1: how much of its genres it has in common with the song in row `seed`. None when that has none."""
        if not self.how_many[seed]:
            return None
        both = self.has @ self.has[seed]
        out = both / np.maximum(1, self.how_many + self.how_many[seed] - both)
        known = self.rows[(self.how_many[self.rows] > 0) & (self.rows != seed)]
        out[self.how_many == 0] = out[known].mean() if len(known) else 0
        return out


class Facts:
    """What the parts know about the songs of one library, as arrays that match the vector rows of a snapshot."""

    def __init__(self, snap, rows, genres=None, voices=None, mixes=()):
        """rows: {vector row: navidrome id} of the library. genres: {song key: [genre]}; voices: {song key: True (sung) or False
        (instrumental)}; mixes: song keys that are video mixes, loops or talk."""
        from sonomill.tags import songid
        n = len(snap.keys)
        self.keys, self.pos, self.rows = snap.keys, snap.pos, np.array(sorted(rows), dtype=int)
        self.kinds, self.voices = np.zeros(n, dtype=int), np.full(n, -1)
        self.artists, self.albums = np.full(n, -1), np.full(n, -1)
        self.mixes = np.zeros(n, dtype=bool)
        names, albums, self._songs = {}, {}, []
        for r in self.rows.tolist():
            nid, key = rows[r], snap.keys[r]
            _key, _lib, album, artist, title, by = snap.songs[nid]
            said = songid.parse(title, by)
            self.kinds[r] = {"none": 0, "slowed": 1}.get(said["tempo"], 2)
            sung = False if "instrumental" in said["struct"] else (voices or {}).get(key)
            self.voices[r] = -1 if sung is None else int(sung)
            if artist and by and by.strip("[]") != "unknown artist":
                self.artists[r] = names.setdefault(artist, len(names))
            if album:
                self.albums[r] = albums.setdefault(album, len(albums))
            self.mixes[r] = key in mixes
            self._songs.append((nid, title, by, key, 0, r))
        for a, count in zip(*np.unique(self.albums, return_counts=True)):
            if count > NOT_AN_ALBUM:
                self.albums[self.albums == a] = -1
        self.genres = Genres(snap.keys, self.rows, genres or {})

    @cached_property
    def versions(self):
        """Per vector row, one number for all versions of a song. Slow on a big library, so only worked out when a part asks."""
        from sonomill.tags import songid
        out = np.full(len(self.keys), -1)
        for key, (_words, _plays, members) in songid.families(songid.Library(self._songs)).items():
            out[self.pos[key]] = self.pos[min(members)]
        return out

    def known(self):
        """How many songs a part can say something about."""
        r = self.rows
        return {"songs": len(r), "genre": int((self.genres.how_many[r] > 0).sum()), "voice": int((self.voices[r] >= 0).sum()),
                "slowed or sped up": int((self.kinds[r] > 0).sum())}

    # ---- lifts: one number per vector row, about -1 to 1
    def like(self, part, seed, habits=None):
        """How much each song has in common with the song in vector row `seed`, or None when the part has nothing to say."""
        if part == "genre":
            return self.genres.like(seed)
        if part == "kind":
            return (self.kinds == self.kinds[seed]).astype(float)
        if part == "voice":
            if self.voices[seed] < 0:
                return None
            return np.where(self.voices < 0, 0.5, self.voices == self.voices[seed])
        net = (habits or {}).get(part) or {}            # {song key: number}; "together" has one for each song you start from
        net = net.get(self.keys[seed]) if part == "together" else net
        if not net:
            return None
        out, sign = np.zeros(len(self.kinds)), -1 if part == "skips" else 1
        for key, x in net.items():
            if key in self.pos:
                out[self.pos[key]] = sign * x / (1 + abs(x))
        return out

    def lift(self, sound, seeds, parts, habits=None):
        """The sound scores with the lifts in `parts` added."""
        unit, out = float(sound[self.rows].std()), sound
        for part, strength in parts:
            found = [x for x in (self.like(part, s, habits) for s in seeds) if x is not None] if part in LIFTS else ()
            if found:
                out = out + strength * unit * np.mean(found, axis=0)
        return out

    # ---- lists: which songs make the first n
    def arrange(self, order, seeds, n, parts, own=False):
        """`order` (vector rows, best first) with the songs a part holds back moved behind the others. Nothing is dropped, so a small
        library still fills the list. own=True: a mix of one artist, whose own songs stay."""
        names, order = {p for p, _s in parts}, np.asarray(order, dtype=int)
        back = np.zeros(len(order), dtype=bool)
        if "versions" in names and len(order):
            family = self.versions[order]
            _f, first = np.unique(family, return_index=True)
            later = np.ones(len(order), dtype=bool)
            later[first] = False
            theirs = np.zeros(len(order), dtype=bool) if own else np.isin(family, self.versions[list(seeds)])
            back |= (family >= 0) & (later | theirs)
        if "no-mixes" in names and not self.mixes[list(seeds)].any():
            back |= self.mixes[order]
        order = np.concatenate([order[~back], order[back]]).tolist()
        groups = [(g, max(1, math.ceil(n * MOST[p]))) for p, g in (("artist", self.artists), ("album", self.albums)) if p in names]
        if not groups:
            return order
        free = {(i, int(g[s])) for i, (g, _most) in enumerate(groups) for s in seeds} if own else ()
        used, first, held = {}, [], []
        for at, r in enumerate(order):
            if len(first) >= n:
                return first + held + order[at:]
            mine = [(i, int(g[r])) for i, (g, _most) in enumerate(groups) if g[r] >= 0 and (i, int(g[r])) not in free]
            if any(used.get(m, 0) >= groups[m[0]][1] for m in mine):
                held.append(r)
                continue
            for m in mine:
                used[m] = used.get(m, 0) + 1
            first.append(r)
        return first + held


class Use:
    """The parts to use for one request: which songs it starts from (vector rows), and whose habits."""

    def __init__(self, facts, parts, seeds, habits=None, own=False):
        self.facts, self.parts, self.seeds, self.habits, self.own = facts, parts, list(seeds), habits, own

    def lift(self, sound):
        return self.facts.lift(sound, self.seeds, self.parts, self.habits)

    def arrange(self, order, n):
        return self.facts.arrange(order, self.seeds, n, self.parts, self.own)


# ------------------------------------------------------------------------------------------------ this server
def known_genres(keys):
    """{song key: [genre]}, from the files' Genre field, or what the genre tagger found (the same two places Radio reads)."""
    import sonopaths
    from sonomill.discovery import similar
    from sonomill.mixes import calibrate
    tags, found = calibrate.library_genres(sonopaths.MUSIC / "daily-mixes-cache.json"), similar.read_jsonl(similar.RESULTS)
    return {k: tags.get(k) or (found.get(k) or {}).get("genres") or [] for k in keys}


def known_voices():
    """{song key: sung?} for the songs whose lyrics are there (True), or that were found to have no words (False)."""
    from sonomill.core import songkey
    from sonomill.discovery import similar
    from sonomill.lyrics import marks, transcribe
    out = dict.fromkeys(transcribe.wordless(), False)
    out.update({k: True for k, p in songkey.songs_for_vectors(similar.LIBDIR).items() if marks.sidecars(p)})
    return out


def load(snap, parts=None):
    """facts_of(library id, its rows) for a snapshot: the Facts of one library, from what this server knows about its songs.
    parts: read only what these need, since Instant Mix loads again every 15 minutes; None = everything."""
    from sonomill.mixes import video_mixes
    want = lambda name: parts is None or name in {p for p, _s in parts}  # noqa: E731
    known, made = dict(genres=known_genres(snap.keys) if want("genre") else None, voices=known_voices() if want("voice") else None,
                       mixes=video_mixes.stems() if want("no-mixes") else ()), {}

    def facts_of(lib, rows):
        if lib not in made:
            made[lib] = Facts(snap, rows, **known)
        return made[lib]
    return facts_of
