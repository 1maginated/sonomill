r"""How Discovery chooses new songs (roadmap 79a, 24 Dec 2026). Design: docs/designs/browser-player-79.md.

The parts of the weekly plan that decide which new song goes in, on their own so that the plan (engine.plan_week), the
replay check (replay_check.py) and the listening test (79b) all use the same ones:

  spread_seeds   seed songs from every main taste, not only the most played one
  mix_points     what a seed's YouTube Mix says about a song: a high place, and several Mixes agreeing, come first
  by_sound       how a song sounds is a small bonus, or a veto when it is like none of the listener's tastes
  Filter         what isn't new: in the library, on trial or cooling down, or heard before in the browser or a connected
                 service; and one version of a song a week

Nothing here reads YouTube, downloads or writes.
"""
import datetime, os, re

LISTEN_SHARE = 0.5       # at most this part of a week for songs already replayed in the browser; the rest is for new ones
TASTE_SHARE = 0.05       # a taste with this part of the recent plays always gets a seed
PLACE_K = 10.0           # place 1 in a Mix counts 1, place 11 half of it
SOUND_BONUS = 0.25       # the best-sounding candidate's points grow by this part, the worst-sounding one's by nothing
SOUND_VETO = 0.0         # vectors are centred on the library, so 0 is "no more like it than any song": below that for every taste
# "agreement" adds up the places over all seeds. "mix" goes by the best place in one Mix, YouTube's own order: for when the
# replay check finds that adding up doesn't beat it.
RANK = os.environ.get("DISCOVERY_RANK", "agreement")

YT_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_BAR = re.compile(r"\s*[|\uff5c\u2502]+\s*|\s+//+\s+")


# ------------------------------------------------------------------------------------------------- seeds
def spread_seeds(weighted, group, n):
    """At most n of [(song id, weight)], taken from every taste. group: {song id: taste}; songs without one count as one
    taste together. First one song from each taste with TASTE_SHARE of the weight, biggest taste first; then each place goes
    to the taste that has the most weight per seed so far. With no tastes known it is the n heaviest, as before."""
    pools, total = {}, {}
    for sid, w in sorted(weighted, key=lambda x: -x[1]):
        if w > 0:
            g = group.get(sid)
            pools.setdefault(g, []).append((sid, w))
            total[g] = total.get(g, 0.0) + w
    everything = sum(total.values())
    out, taken = [], dict.fromkeys(pools, 0)

    def take(g):
        out.append(pools[g][taken[g]])
        taken[g] += 1

    order = sorted(pools, key=lambda g: -total[g])
    for g in order:
        if len(out) < n and total[g] >= TASTE_SHARE * everything:
            take(g)
    while len(out) < n:
        left = [g for g in order if taken[g] < len(pools[g])]
        if not left:
            break
        take(max(left, key=lambda g: total[g] / (taken[g] + 1)))
    return out


# ------------------------------------------------------------------------------------------------- ranking
def mix_points(places, weights):
    """({seed: points}, total) for one song. places: {seed: its place in that seed's Mix, from 0}. A seed's weight counts by
    its square root, so the most played song's Mix doesn't outvote all the others."""
    top = max(weights.values(), default=0) or 1.0
    if RANK == "mix":
        pts = {s: PLACE_K / (PLACE_K + p) for s, p in places.items()}
        return pts, max(pts.values(), default=0.0)
    pts = {s: (max(0.0, weights.get(s, 0.0)) / top) ** 0.5 * PLACE_K / (PLACE_K + p) for s, p in places.items()}
    return pts, sum(pts.values())


def by_sound(rows, sound):
    """(rows best first, rows that sound like none of the tastes). rows: dicts with "vid" and "score" (mix_points' total),
    best first; sound: {vid: closeness to the closest taste}. A song that wasn't heard gets the middle bonus."""
    heard = sorted(sound.values())
    keep, veto = [], []
    for i, e in enumerate(rows):
        s = sound.get(e["vid"])
        if s is not None:
            e["sound"] = s
            if s < SOUND_VETO:
                veto.append(e)
                continue
        part = 0.5 if s is None or len(heard) < 2 else sum(1 for x in heard if x < s) / (len(heard) - 1)
        keep.append((-(e["score"] * (1 + SOUND_BONUS * part)), i, e))
    return [e for _p, _i, e in sorted(keep, key=lambda x: x[:2])], veto


# ------------------------------------------------------------------------------------------------- what isn't new
def norm(s):
    from sonomill.discovery import engine
    return engine.normalize_string(s or "")


def heard_before(uid, before=None):
    """({video ids}, [(artist, title)]) of songs this listener has already played in the browser or on a service they
    connected (Last.fm, ListenBrainz, an uploaded YouTube or Spotify history). before: only plays earlier than this time.
    A source that can't be read is left out."""
    ids, names = set(), []
    try:
        from sonomill.listening import ytlistens
        from sonomill.tags import songid
        rows = ytlistens.read_listens(uid=uid) if ytlistens.ENABLED else []
        chapters = ytlistens.chapter_videos(rows)
        for r in rows:
            if before is not None and r["listened_at"] >= before:
                continue
            vid = songid.video_id(r.get("origin_url"))
            if vid and vid not in chapters:
                ids.add(vid)
            elif vid:
                r = dict(r, duration_ms=None)             # one song inside a long video: that length isn't the song's
            if songid.listen_kind(r)[0] == "music":
                names.append((r.get("artist") or "", r["title"]))
    except Exception as e:
        print(f"Browser listens not used to tell what's new ({type(e).__name__}: {e})")
    try:
        from sonomill.listening import taste_sources
        names += taste_sources.heard_songs(uid, before)
    except Exception as e:
        print(f"Connected services not used to tell what's new ({type(e).__name__}: {e})")
    return ids, names


class Filter:
    """What isn't a new song for this listener. state: Discovery's own (tracks, cooldown); library: get_library_tracks()
    rows (artist, title, genre, path); heard: heard_before()'s answer."""

    def __init__(self, state, library, library_ids, now, heard=(frozenset(), ())):
        self.tracks, self.library_ids = state["tracks"], set(library_ids)
        self.heard_ids = set(heard[0])
        self.picked = []                                  # (video id, artist, title) chosen so far this week
        cooling = [c for c in state["cooldown"] if datetime.datetime.fromisoformat(c["until"]) > now]
        # 20 Nov 2026 (docs/BACKLOG.md LST-04): song identity from songid.py (versions kept apart). If songid.py cannot load,
        # exact names decide and every title is used as it comes.
        pair = lambda a, t: (norm(a), norm(t))
        self.exact = {pair(r[0], r[1]) for r in library} | {pair(t["artist"], t["title"]) for t in self.tracks.values()} \
            | {pair(c["artist"], c["title"]) for c in cooling}
        self.exact_heard = {pair(a, t) for a, t in heard[1]}
        self.songid = None
        try:
            from sonomill.tags import songid
            held = [(v, t.get("title", ""), t.get("artist", ""), v, 0, i) for i, (v, t) in enumerate(self.tracks.items())]
            held += [(c.get("video_id") or "cd%d" % i, c.get("title", ""), c.get("artist", ""), c.get("video_id") or "cd%d" % i, 0, 10_000 + i)
                     for i, c in enumerate(cooling)]
            self.lib, self.held = songid.Library(songid.load_library()), songid.Library(held)
            self.heard = songid.Library([("h%d" % i, t, a, "h%d" % i, 0, i) for i, (a, t) in enumerate(dict.fromkeys(heard[1]))])
            self.songid = songid
        except Exception as ex:
            print(f"songid unavailable ({ex}); using the exact-title library check only")

    def known_song(self, artist, title, heard=False):
        """"library", "held" (on trial or cooling down) or, when asked, "heard" for the same song, else ""."""
        if not self.songid:
            k = (norm(artist), norm(title))
            return "library" if k in self.exact else "heard" if heard and k in self.exact_heard else ""
        for name, idx in (("library", self.lib), ("held", self.held)) + ((("heard", self.heard),) if heard else ()):
            if idx.match(title, artist)["how"] in ("same", "ambiguous", "id"):
                return name
        return ""

    def known_video(self, vid):
        return not YT_ID.fullmatch(vid or "") or vid in self.library_ids or vid in self.tracks or any(vid == p[0] for p in self.picked)

    def split(self, title, channel):
        return self.songid.split_title(title, channel) if self.songid else (channel, title)

    def is_version(self, artist, title):
        """Another version (slowed, sped up ...) of a song in the library."""
        return bool(self.songid and self.lib.match(title, artist)["how"] == "version")

    def pick(self, vid, artist, title):
        self.picked.append((vid, artist or "", title or ""))

    def picked_already(self, artist, title):
        """The same song as one chosen this week, in any version: one is enough."""
        if not self.picked:
            return False
        if not self.songid:
            return (norm(artist), norm(title)) in {(norm(a), norm(t)) for _v, a, t in self.picked}
        rows = [(v, t, a, v, 0, i) for i, (v, a, t) in enumerate(self.picked)]
        return self.songid.Library(rows).match(title, artist)["how"] in ("same", "ambiguous", "id", "version")

    def _parts(self, *names):
        """The parts of names with bars in them that can be a song's own name: at least two words that say something.
        "Kiyotaka - Edit | MONTAGEM POLYCHROME (Super Slowed) | JUPITER 2011" -> three parts."""
        out = []
        for name in names:
            parts = [x for x in _BAR.split(name or "") if x]
            out += [x for x in parts if len(parts) > 1 and len(set(self.songid.core(self.songid.fold(x)))) > 1]
        return list(dict.fromkeys(out))

    def in_parts(self, artist, title, raw=""):
        """25 Dec 2026: a second upload can carry the song's name between bars, among names of the edit or the series, and then the
        whole title is nobody's match. Looks at each part on its own: "library" or "held" when it is the same song as one there,
        "picked" when it is one chosen this week, in any version (or a part of that one's title is this song), else ""."""
        if not self.songid:
            return ""
        parts, same = self._parts(artist, title, raw), ("same", "ambiguous", "id")
        for name, idx in (("library", self.lib), ("held", self.held)):
            if any(idx.match(x)["how"] in same for x in parts):
                return name
        if not self.picked:
            return ""
        row = lambda i, t, a: ("p%d" % i, t, a, "p%d" % i, 0, i)  # noqa: E731
        whole = self.songid.Library([row(i, t, a) for i, (_v, a, t) in enumerate(self.picked)])
        inside = self.songid.Library([row(i, x, "") for i, x in enumerate(x for _v, a, t in self.picked for x in self._parts(a, t))])
        any_version = same + ("version",)
        return "picked" if any(whole.match(x)["how"] in any_version for x in parts) or inside.match(title, artist)["how"] in any_version else ""

    def why_not(self, vid, artist, title, raw, dur):
        """Why a song from a YouTube Mix isn't a new song to offer, "" when it is. raw: the video's own title."""
        if dur is None:
            return "unknown duration (live or premiere)"
        if dur < 90 or dur > 600:
            return f"duration {int(dur)} s (90 to 600 s only)"
        if self.songid and self.songid.is_amv_edit(raw):
            return "AMV edit (owner rule: not music)"
        if self.known_video(vid):
            return "video already in your library, on trial or planned"
        if vid in self.heard_ids:
            return "you have played it before"
        known = self.known_song(artist, title, heard=True) or self.known_song("", raw, heard=True)
        if known == "heard":
            return "you have played it before"
        return "same song as one you have, on trial or cooling down" if known else ""
