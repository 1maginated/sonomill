"""samesong.py - is a song found online one the library has already? (1 Jan 2027, for Find, pasted links, Release Radar and the
nightly new songs, by way of sonoweb/catalog.find_local.)

songid.py answers the same question for plays. It weighs every word by how rare it is, because a play has no length to go by. Here
both lengths are known as a rule, so the words can be read more simply, and a file named "Artist - Title (feat. Someone) [Official
Video]" still counts as the plain title. Everything about versions is songid's: a live, slowed, sped-up, remixed or cover version is
another song (docs/SONG_IDENTITY.md), whichever side it stands on.

same() needs all of these:
  title    the same words once the artist, "feat." and "prod." notes, and endings such as "Official Video" are left out. Notes in
           brackets may differ; a longer title ("Love", "Love Story") may not. Spaces and punctuation don't count.
  version  the same kind: songid.version(), what EXTRA adds, and the part number ("Pt. 2").
  artist   one name of either side stands on the other, in its artist or in its title.
Lengths are the caller's. Reads and writes nothing.
"""
import re
import unicodedata
from functools import lru_cache

from sonomill.tags import songid
from sonomill.tags.songid import BRACKET, words

# Further kinds of version, which songid leaves alone because they would change whose play counts for what.
EXTRA = re.compile(r"\b(demo|a\s?cappella|acapella|piano|orchestral|stripped|interlude|reprise|intro|outro|commentary|skit)\b")
_VERSION = [rx for _n, rx in songid.TEMPO] + list(songid.STRUCT_ANY.values()) + list(songid.FX.values())
_OUTSIDE = re.compile("|".join(_VERSION))
_NOTE = re.compile("|".join(_VERSION + list(songid.STRUCT_BRACKET.values()) + [EXTRA.pattern, r"\b(?:remaster(?:ed)?|version|mix)\b"]))
# What uploaders write behind a title. Only at its end: "Video Games" and "Audio" are titles.
_ENDINGS = {"official", "video", "audio", "lyrics", "lyric", "visualizer", "visualiser", "visual", "visuals", "lyricvideo", "hd", "hq",
            "4k", "mv", "amv", "topic", "vevo", "explicit", "remaster", "remastered", "tiktok"}
_JOINERS = {"and", "n", "x", "to", "perfection", "version"}            # left over from "slowed to perfection", "slowed n reverb"
_CREDIT = re.compile(r"\s(?:feat|ft|featuring|prod)\b.*$")
_PART = re.compile(r"\b(?:pt|part)\b\.?\s*(\d{1,2}|i{1,3}|iv|vi{0,3})\b")
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8}
_SPLIT = re.compile(r"(\s+[-\u2013\u2014/]+\s+|\s*\|+\s*)")
_SQUARE = str.maketrans("【】〔〕", "[][]")


def _glue(ws):
    return "".join(ws)


@lru_cache(20000)
def _fold(s):
    return songid.fold(s).replace("&", " and ")


def _raw(s):
    return " ".join(unicodedata.normalize("NFKC", str(s or "")).casefold().split())


@lru_cache(20000)
def _letters(artist, title):
    return _glue(words(_fold(artist + " " + title)))


@lru_cache(20000)
def _names(artist):
    """The names in an artist credit, written together ("arcticmonkeys"), without what a channel adds to them."""
    out = set()
    for n in songid.artist_names(re.sub(r"\s*-\s*Topic$", "", artist)) + [artist]:
        ws = words(_fold(n))
        while len(ws) > 1 and (ws[0] == "the" or ws[-1] in ("official", "vevo", "topic")):
            ws = ws[1:] if ws[0] == "the" else ws[:-1]
        g = _glue(ws)
        out.add(g[:-4] if len(g) > 6 and g.endswith("vevo") else g)
    return frozenset(out - {"", "the"})


def _ending(ws, more=()):
    """ws without the words uploaders put behind a title; one word always stays."""
    ws = list(ws)
    while len(ws) > 1 and (ws[-1] in _ENDINGS or ws[-1] in more or (ws[-1] == "music" and len(ws) > 2 and ws[-2] == "official")):
        ws.pop()
    return ws


def _without(ws, names):
    """Ways to read ws when it starts or ends with an artist's name ("odetari i'm a blackhole", "paranoia by kentenshi"): (title, name)."""
    for i in range(1, len(ws)):
        if _glue(ws[:i]) in names:
            yield ws[i:], ws[:i]
        if _glue(ws[i:]) in names:
            yield (ws[:i - 1] if i > 1 and ws[i - 1] == "by" else ws[:i]), ws[i:]


def _is_artist(part, names, credit):
    ws = words(part)
    return _glue(ws) in names or bool(_names(part) & names) or (len(ws) > 1 and set(ws) <= credit)


def read(title, names, credit=frozenset()):
    """What a title says. names: the artists known from both sides, to tell "Artist - Title" from "Title - Live"; credit: every word of
    their credits, for a name written in two scripts ("Kenshi Yonezu 米津玄師").
    -> {"titles": the ways to write it, "version", "numbers" and "by" (whose remix or cover) of its notes, "rest": words beside it}"""
    text = " ".join(_fold(title).translate(_SQUARE).split())
    part = _PART.search(text)
    if part and words(BRACKET.sub(" ", _PART.sub(" ", text))):
        text, part = _PART.sub(" ", text), _ROMAN.get(part.group(1)) or int(part.group(1))
    else:
        part = 0
    notes, out = BRACKET.findall(text), BRACKET.sub(" ", text)
    if not words(out):                                                    # the whole title stands in brackets
        notes, out = [], re.sub(r"[\(\)\[\]\{\}]", " ", text)
    out = re.sub("[「」『』]", " - ", out)                                   # YOASOBI「夜に駆ける」
    parts, sep = [], ""
    for i, p in enumerate(_SPLIT.split(out)):
        if i % 2:
            sep = p.strip() or sep
        elif words(p):
            parts.append((p, sep))
    artists = [p for p, _s in parts if _is_artist(p, names, credit)]
    mine = [(p, s) for p, s in parts if p not in artists] or parts[-1:]
    artists = [p for p in artists if p not in [m[0] for m in mine]]
    plain = [(p, s) for p, s in mine if not songid.is_version_only(p)] or mine[:1]          # "Nightcore - Empty"
    notes += [p for p, _s in mine if p not in [q[0] for q in plain]]
    main = [plain[0][0]] if plain else []
    for p, s in plain[1:]:
        (notes if s.startswith("|") or _NOTE.search(p) or not set(words(p)) - _ENDINGS - {"music"} else main).append(p)
    credits = []
    for i, p in enumerate(main):
        m = _CREDIT.search(p)
        if m and words(p[:m.start()]):
            main[i], credits = p[:m.start()], credits + [m.group()]
    body = " ".join(main)
    bare = words(_OUTSIDE.sub(" ", body))
    ws = _ending(bare, _JOINERS) if bare and _OUTSIDE.search(body) else _ending(words(body))
    full = _ending(words(text))
    # "夜に駆ける (Racing into the Night)": a note in the other alphabet is the title once more
    again = [words(n) for n in notes if body.isascii() != n.isascii() and not _NOTE.search(n) and not _CREDIT.match(" " + n.strip())
             and set(words(n)) - _ENDINGS - {"music"}]
    found = [*_without(ws, names), *_without(full, names)]
    titles = {_glue(w) for w in [ws, full, *again, *(t for t, _n in found)]} - {""}
    inside = " ".join("(%s)" % n for n in notes)
    tempo, struct, fx = songid.version(" ".join([body, *credits, inside]))
    left = [w for n in notes if not _CREDIT.match(" " + n.strip()) for w in words(n)]
    by = {w for n in notes if re.search(r"\b(?:remix(?:ed)?|rework|bootleg|cover)\b", n) for w in words(n)}
    return {"titles": titles or {_raw(title)},
            "version": (tempo, struct, fx, frozenset(re.sub(r"\s", "", m) for m in EXTRA.findall(inside)), part),
            "numbers": {w for w in left if w.isdecimal() and not (len(w) == 4 and w[:2] in ("19", "20"))},
            "by": by - songid.VERSION_WORDS - songid.NOISE,
            "rest": " | ".join([*artists, *credits, *notes, *(" ".join(n) for _t, n in found)])}


def _names_meet(a, b, artist_b, rest_b):
    """Does a name of a stand on the other side: as one of its names, or as words of its credit or of what stands beside its title?"""
    if a & b:
        return True
    ws = words(_fold(artist_b)) + ["|"] + words(_fold(rest_b))
    return any(_glue(ws[i:j]) in a for i in range(len(ws)) for j in range(i + 1, min(len(ws), i + 6) + 1))


def same(artist, title, other_artist, other_title):
    """True when two (artist, title) pairs name the same version of the same song. Without an artist for the first, the title decides."""
    artist, title, other_artist, other_title = (str(x or "")[:500].strip() for x in (artist, title, other_artist, other_title))
    if not title or not other_title:
        return False
    mine, theirs = _names(artist), _names(other_artist)
    if mine and not any(n in _letters(other_artist, other_title) for n in mine) and not any(n in _letters(artist, title) for n in theirs):
        return False                                                       # quick: no name of either side anywhere on the other
    credit = frozenset(words(_fold(artist)) + words(_fold(other_artist)))
    a, b = read(title, mine | theirs, credit), read(other_title, mine | theirs, credit)
    if not a["titles"] & b["titles"] or a["version"] != b["version"]:
        return False
    for k in ("numbers", "by"):                                            # both name one, and not the same: "(No. 1)", "(No. 2)"
        if a[k] and b[k] and not a[k] & b[k]:
            return False
    if not artist:
        return True
    if not mine:                                                           # a name without a letter in it, such as "!!!"
        return _raw(artist) in _raw(other_artist + " " + other_title)
    return _names_meet(mine, theirs, other_artist, b["rest"]) or _names_meet(theirs, mine, artist, a["rest"])
