#!/usr/bin/env python3
r"""songid.py - when are two titles the same song? Shared by ytlistens.py and discovery.py (20 Nov 2026).

The owner's rules (19 Nov 2026 idea list, docs/BACKLOG.md LST-04):
  * The same song under a different name or upload counts as already in the library; its plays go to that song.
  * A different VERSION is a different song: a slowed one heard on the browser while the library has only a sped-up
    one (or only the original) is not in the library and may go to Discovery.
  * When several library songs could take a play, one rule decides (see pick()).

An identity is (core words, version key):
  core words   title plus artist, Unicode-folded (the library uses 'math bold' letters), with noise words removed
               (official, video, lyrics, audio, visualizer, 4k, topic, vevo ...) and the version words below removed.
  version key  tempo family  : slowed (slowed, ultra/super slowed) | sped (sped up, speed up) | nightcore | none
               structure tags: remix, edit, live, acoustic, instrumental, cover, hook (hook only, snippet), extended
               Effects (reverb, bass boosted, 8d) are recorded but do NOT split identity: "slowed + reverb" and
               "slowed" are the same version. PROPOSED DEFAULT, to be confirmed by the owner (LST-04 question a).
Two items are the same song when the version keys are equal and the core words cover each other: at least 80% of
each side's title words (weighted by rarity in the library, so 'love' counts less than 'blackhole') appear on the
other side, where artist words may fill in (the browser often puts the artist inside the title, or splits a title
into artist and title at a '|'). 55% to 80% is 'near': reported for review, never acted on.

Attribution when several library songs match the same play (pick()):
  1. the library file named by the play's YouTube video id (library files are named by their video id);
  2. otherwise the highest score;
  3. ties: the copy with the most plays (the version you keep coming back to), then the oldest file.
The other candidates are listed in the report as possible library duplicates. PROPOSED, owner question b.

Browser listens that are not songs (listen_kind()): 'clip' under 60 s, 'long' 10 min or more (a video mix or
long-form video, see PL-02), 'non_music' when the title or channel says episode, gameplay, reaction, trailer,
podcast, vlog, 'in real life', twixtor clips and the like. Only 'music' listens become song plays or candidates.

Read-only. CLI:
  python -m sonomill.tags.songid "<title>" ["<artist>"]      show how one title parses
  python -m sonomill.tags.songid --report                    dry run over the browser log, the Discovery state and the library;
                                               writes only digest\songid-report.md
  python -m sonomill.tags.songid --links                     which slowed, sped-up and nightcore songs are versions of which library
                                               original (version_links); writes only digest\version-links.tsv
"""
import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import sonomill.tags   # first: puts the app folder on the import path

HERE = sonomill.tags.app_folder()
REPORT = HERE / "digest" / "songid-report.md"
LINKS_TSV = HERE / "digest" / "version-links.tsv"
import sonopaths   # noqa: E402  (27 Nov 2026, REL-01: standard library only, no side effects)
from sonomill.core.durable import replace_retry  # noqa: E402
NDB = str(sonopaths.NDB)

MATCH, NEAR = 0.80, 0.55
CLIP_MS, LONG_MS = 60_000, 600_000

# Tempo words and 'remix' are unambiguous anywhere in a title. The other structure tags are ordinary words outside
# brackets ('Live Forever', 'Cover Me', 'Part of Me', 'Slow Dancing'), so they count only inside (...) [...] {...}.
TEMPO = [("nightcore", r"\bnightcore\b"),
         ("sped", r"\bsped\s*up\b|\bspeed\s*up\b|\bspedup\b|\bsped\b"),
         ("slowed", r"\bslowed\b|\bslowd\b|\bdaycore\b")]
STRUCT_ANY = {"remix": r"\bremix(?:ed)?\b|\brework\b|\bbootleg\b"}
STRUCT_BRACKET = {"edit": r"\bedit\b",
                  "live": r"\blive\b",
                  "acoustic": r"\bacoustic\b|\bunplugged\b",
                  "instrumental": r"\binstrumental\b|\bbeat only\b|\bkaraoke\b",
                  "cover": r"\bcover\b",
                  "hook": r"\bhook only\b|\bsnippet\b",
                  "extended": r"\bextended\b|\bpt\.?\s*\d+\b|\bpart\s*\d+\b"}
# Effects are their own song types (owner, 20 Nov 2026) and combine with tempo: slowed + 8d, bass boosted + slowed ...
FX = {"reverb": r"\breverb(?:ed)?\b", "bass": r"\bbass\s*boost(?:ed)?\b|\bbassboost(?:ed)?\b", "8d": r"\b8d\b"}
UNAMBIG = {"slowed", "slowd", "sped", "spedup", "nightcore", "daycore", "reverb", "reverbed", "boosted", "8d", "remix", "remixed"}
VERSION_WORDS = UNAMBIG | {"slow", "ultra", "super", "extra", "very", "speed", "up", "bass", "boost", "rework", "bootleg", "edit",
                           "live", "acoustic", "unplugged", "instrumental", "karaoke", "cover", "hook", "only", "snippet",
                           "extended", "pt", "part", "version", "ver", "vip", "mix"}
BRACKET = re.compile(r"[\(\[\{]([^\)\]\}]*)[\)\]\}]")
NOISE = {"official", "music", "video", "audio", "lyrics", "lyric", "visualizer", "visualiser", "hd", "hq", "4k", "mv", "topic",
         "vevo", "explicit", "remastered", "remaster", "original", "full", "song", "ft", "feat", "featuring", "prod", "by",
         "testo", "letra", "sub", "subs", "tiktok", "the", "a", "an", "and", "of", "mp3", "free", "download", "with",
         "amv", "phonk", "visual", "visuals", "lyricvideo", "clean"}
NON_MUSIC = re.compile(r"\bepisode\b|\bseason\s*\d|\bep\.?\s*\d+\b|\bgameplay\b|\bwalkthrough\b|\breaction\b|\btrailer\b|"
                       r"\bpodcast\b|\bvlog\b|in real life|\btutorial\b|full movie|\bhighlights\b|\btwixtor\b|"
                       r"\bunboxing\b|let'?s play|\binterview\b|\bnews\b|\bclips?\b")
# Talk (podcasts, interviews, essay videos): the talk-like subset of NON_MUSIC plus essay, explained, lecture, documentary.
# Gameplay, trailer, reaction, clips and AMV edits are NOT talk (docs/designs/talk-vs-music.md, eng review Q3/D4).
# talkclass.py and discovery.py both call is_talk_title(); do not keep a second list.
TALK_WORDS = re.compile(r"\bpodcasts?\b|\binterviews?\b|\bepisodes?\b|\bep\.?\s*\d+\b|\bvlogs?\b|\bnews\b|"
                        r"\bessays?\b|\bexplained\b|\blectures?\b|\bdocumentar(?:y|ies)\b", re.I)
VID = re.compile(r"(?:[?&]v=|youtu\.be/|/shorts/|/embed/)([A-Za-z0-9_-]{11})")


# Letters drawn as small capitals ("ᴠɪꜱɪᴏɴ (ꜱʟᴏᴡᴇᴅ)"), which Unicode doesn't fold to plain ones the way it does "𝔤𝔢𝔞𝔰𝔰".
_SMALL_CAPS = str.maketrans("ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘꞯǫʀꜱᴛᴜᴠᴡʏᴢ", "abcdefghijklmnopqqrstuvwyz")
# Cyrillic letters that look like Latin ones: "HAIХ" with a Cyrillic last letter is HAIX. Only inside a word that has both.
_LOOKALIKE = str.maketrans("авекмнорстухіјѕ", "abekmhopctyxijs")
_TWO_ALPHABETS = re.compile(r"[a-z]+[\u0400-\u04ff]|[\u0400-\u04ff]+[a-z]")


def fold(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).casefold()
    s = unicodedata.normalize("NFC", s)                    # Korean: the letters of a syllable back into one
    s = s.replace("_", " ").replace("×", " x ").translate(_SMALL_CAPS)
    if not s.isascii():
        s = _WORD.sub(lambda m: m.group().translate(_LOOKALIKE) if _TWO_ALPHABETS.search(m.group()) else m.group(), s)
    return re.sub(r"\b(?:ultra|super|extra|very)\s+(slowed|sped)", r"\1", s)   # degree words are not a new version


# 24 Dec 2026 (roadmap 90): letters and digits of any script. Until then only Latin, Japanese, Chinese and Korean counted, so
# "geass - губам" had no title left and two uploads of it were two songs, while two different Russian songs by one artist
# could be the same. The vowel signs that Hindi, Thai and others write as marks belong to the word they stand in.
_MARKS = "".join(ch for ch in map(chr, range(0x0300, 0x1d00)) if unicodedata.category(ch)[0] == "M")
_WORD = re.compile(r"(?:[^\W_]|[%s])+" % _MARKS)


def words(s):
    return _WORD.findall(s)


def version(text):
    """(tempo, frozenset(structure tags), frozenset(effects)) of a folded text."""
    inside = " ".join(BRACKET.findall(text))
    tempo = next((name for name, rx in TEMPO if re.search(rx, text)), "none")
    struct = {k for k, rx in STRUCT_ANY.items() if re.search(rx, text)}
    struct |= {k for k, rx in STRUCT_BRACKET.items() if re.search(rx, inside)}
    fx = frozenset(k for k, rx in FX.items() if re.search(rx, text))
    return tempo, frozenset(struct), fx


# 23 Nov 2026 (Discovery v2, eng review R1): one artist/title splitter for every Discovery source (YouTube Mix rows, Takeout,
# browser listens). Moved here from takeout_candidates.split_artist and made bracket-aware: a " - " inside (...) [...] {...}
# 【】 『』 「」 never splits, so "MONTAGEM FEARLESS (Ultra Slowed) X ISAGI YOICHI (Blue Lock manga - anime edit)" keeps its
# whole name instead of becoming artist "... (Blue Lock manga" and title "anime edit)" (digest\discovery\plan-2026-48.tsv).
TITLE_JUNK = re.compile(r"\s*[\(\[\{【『「][^\)\]\}】』」]*(official|music video|lyric|audio|visuali[sz]er|mv)[^\)\]\}】』」]*[\)\]\}】』」]", re.I)
_OPEN, _CLOSE = "([{【『「", ")]}】』」"


def _top_dash(text):
    """Index of the first ' - ' outside brackets, or -1."""
    depth = 0
    for i, ch in enumerate(text):
        if ch in _OPEN:
            depth += 1
        elif ch in _CLOSE:
            depth = max(0, depth - 1)
        elif depth == 0 and text.startswith(" - ", i):
            return i
    return -1


# 23 Nov 2026 (owner: "two broken songs"): "​🎧 Addiction - Slowed + Reverb | Night Vibes" became artist "​🎧 Addiction",
# title "Slowed + Reverb" (Discovery Trial/bR0dAK8ibTQ.mp3). Invisible characters are dropped, and a side that is only version words
# ("Slowed + Reverb", "Super Slowed", "sped up") is a version tag, not a title, so that dash does not split.
_INVISIBLE = re.compile("[​-‏⁠﻿]")
# 11 Dec 2026 (code scanning alert 13): the one-regex test ("^[\s\W_]*(?:(?:word|...)[\s\W_]*)+$") could backtrack for a very
# long time on a long title that almost matches. Same answers now from a split into letter runs and a short word-break check.
_VERSION_WORDS = frozenset(("ultra", "super", "extra", "very", "perfectly", "slowed", "sped", "speed", "up", "reverb", "reverbed",
                            "nightcore", "daycore", "bass", "boosted", "8d", "tiktok", "version", "lofi", "x", "and", "to",
                            "perfection"))
_LONGEST_VERSION_WORD = max(len(w) for w in _VERSION_WORDS)
_RUNS = re.compile(r"[^\W_]+")


def _glued_version_words(run):
    """True when run (letters and digits only) is one or more version words written together, e.g. 'slowedreverb'."""
    ok = [True] + [False] * len(run)
    for i in range(1, len(run) + 1):
        ok[i] = any(ok[j] and run[j:i] in _VERSION_WORDS for j in range(max(0, i - _LONGEST_VERSION_WORD), i))
    return ok[-1]


def is_version_only(text):
    """True for a name that is only version words ('Slowed + Reverb', 'Super Slowed', 'sped up'); a number such as '505' is not."""
    s = BRACKET.sub(" ", text or "").lower().replace("lo-fi", "lofi")
    runs = _RUNS.findall(s)
    return bool(runs) and all(_glued_version_words(r) for r in runs)


def split_title(title, channel=""):
    """(artist, title) for a YouTube video title and its channel.
    A '<name> - Topic' channel names the artist; otherwise the first ' - ' outside brackets splits artist from title;
    otherwise the channel (without a trailing VEVO) is the artist and the whole title is the title. Junk brackets
    (official video, lyrics, audio ...) and invisible characters are removed; version brackets such as (Ultra Slowed) stay in
    the title. A side that is only a bracket or only version words is a version tag, so that dash does not split."""
    t = _lead_symbols(_INVISIBLE.sub("", TITLE_JUNK.sub("", title or "")).strip())
    ch = _INVISIBLE.sub("", channel or "").strip()
    if ch.endswith("- Topic"):
        return ch[:-7].strip(), t
    uploader = re.sub(r"VEVO$", "", ch, flags=re.I).strip()
    i = _top_dash(t)
    if i > 0:
        a, b = t[:i].strip(), t[i + 3:].strip()
        # "MONTAGEM APOLLO - ( Extreme Slowed )": a side that is only a bracket is a version tag, not an artist or title
        if words(fold(BRACKET.sub(" ", a))) and words(fold(BRACKET.sub(" ", b))):
            b_main = b.split(" | ")[0]                     # "Slowed + Reverb | Night Vibes": the part after " | " is a series name
            if is_version_only(b_main):                    # "ms jackson - sped up" -> the uploader, "ms jackson (sped up)"
                return uploader, _with_version(a, b_main)
            if is_version_only(a):                         # "Nightcore - Empty" -> the uploader, "Empty (Nightcore)"
                return uploader, _with_version(b, a)
            return a, b
    return uploader, t


def _version_words(text):
    return " ".join(re.findall(r"[\w+&]+", BRACKET.sub(" ", text)))


def _with_version(song, tag):
    """'ms jackson' + 'sped up' -> 'ms jackson (sped up)'; brackets inside the tag ('(LA VIDA ES UN CARRUSEL FUNK)') follow it."""
    rest = " ".join(m.group(0) for m in BRACKET.finditer(tag))
    return " ".join(x for x in (song, "(%s)" % _version_words(tag), rest) if x).strip()


def _lead_symbols(text):
    """Drop leading emoji and pictographs ('🎧 Addiction', '🧡Bell-Montagem'); letters, digits, brackets and '#' stay."""
    i = 0
    while i < len(text) and (unicodedata.category(text[i]) in ("So", "Sk", "Cf") or text[i] == " "):
        i += 1
    return text[i:] or text


# 23 Nov 2026 (Discovery v2 verification): the library credits collabs as one string ("Mr. Kitty • The Neighbourhood",
# "The Neighbourhood • Mr.Kitty"), so a whole-string compare called Mr.Kitty a fresh artist. Split credits into names.
_CREDIT_SEP = re.compile(r"\s*(?:[•·,;&]|\s(?:x|X|×|vs\.?|feat\.?|ft\.?|featuring|with)\s)\s*")   # not '/' (AC/DC)


def artist_names(credit):
    """The separate names in an artist credit: 'A • B', 'A, B & C', 'A x B', 'A feat. B' -> ['A', 'B', ...].
    ' and ' is not a separator (band names such as 'Simon and Garfunkel'); brackets are dropped first."""
    c = BRACKET.sub(" ", credit or "")
    return [n.strip() for n in _CREDIT_SEP.split(c) if n and n.strip()]


def brackets_balanced(text):
    """False when a bracket opens without closing (or the reverse): the sign of a split made inside brackets."""
    depth = 0
    for ch in text or "":
        if ch in _OPEN:
            depth += 1
        elif ch in _CLOSE:
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def core(text):
    """Identity words: outside brackets drop noise and unambiguous version words; inside brackets drop every
    version word too (what is left in brackets is usually a remixer, a collaborator or a mashup partner)."""
    outside = BRACKET.sub(" ", text)
    inside = " ".join(BRACKET.findall(text))
    keep = [w for w in words(outside) if w not in NOISE and w not in UNAMBIG and w != "x"]
    keep += [w for w in words(inside) if w not in NOISE and w not in VERSION_WORDS and w != "x"]
    return keep


def parse(title, artist=""):
    """{'title': core title words, 'artist': artist words, 'tempo', 'struct', 'fx', 'key'} for one title."""
    t, a = fold(title), fold(artist)
    tempo, struct, fx = version(t + " " + a)
    tw, aw = core(t), core(a)
    if not tw:                    # the browser split 'artist | slowed': the real title sits in the artist field
        tw, aw = aw, []
    return {"title": tw, "artist": aw, "tempo": tempo, "struct": struct, "fx": fx, "key": (tempo, struct, fx)}


class Library:
    """Index of library songs: rows of (song id, title, artist, video id or file stem, plays, added order)."""

    def __init__(self, rows):
        self.items = []
        df = Counter()
        tiers, measured = load_tiers(), load_measured()
        for row in rows:
            sid, title, artist, stem, plays, order = row[:6]
            dur = float(row[6]) if len(row) > 6 and row[6] else 0.0
            p = parse(title, artist)
            p.update(id=sid, stem=stem, plays=int(plays or 0), order=order, raw=title, rawartist=artist, dur=dur,
                     speed=measured.get(sid) or (tiers.get(stem) or {}).get("speed"))
            p["all"] = set(p["title"]) | set(p["artist"])
            self.items.append(p)
            df.update(p["all"])
        n = max(1, len(self.items))
        self.idf = defaultdict(lambda: math.log(1 + n))
        for w, d in df.items():
            self.idf[w] = math.log(1 + n / (1 + d))
        self.by_stem = {p["stem"]: p for p in self.items}
        self.by_word = defaultdict(list)
        for p in self.items:
            for w in p["all"]:
                self.by_word[w].append(p)

    def _w(self, ws):
        return sum(self.idf[w] for w in ws)

    def score(self, q, p):
        """min(how much of q's title p explains, how much of p's title q explains); artist words may fill in."""
        qt, pt, qa, pa = set(q["title"]), set(p["title"]), set(q["artist"]), set(p["artist"])
        qall = qt | qa
        if not qt or not pt:
            return 0.0
        a = self._w(qt & p["all"]) / max(1e-9, self._w(qt))
        b = self._w(pt & qall) / max(1e-9, self._w(pt))
        s = min(a, b)
        # Artist agreement: the artist words of one side appear somewhere on the other. Without it, a match that rests
        # on a single title word ('Monster' by YOASOBI vs 'monster.' by fwsatoru) is only 'near'.
        agree = (qa and (qa & p["all"])) or (pa and (pa & qall))
        if not agree and (qa and pa):
            s *= 0.7
        elif not agree and len(qt & p["all"]) < 2:
            s = min(s, MATCH - 0.01)
        return s

    def candidates(self, q, near=NEAR):
        """[(score, item)] of library songs that share a word with q, best first, score >= near."""
        pool = {id(p): p for w in set(q["title"]) | set(q["artist"]) for p in self.by_word.get(w, [])}
        out = [(self.score(q, p), p) for p in pool.values()]
        return sorted([x for x in out if x[0] >= near], key=lambda x: (-x[0], -x[1]["plays"], x[1]["order"]))

    def match(self, title, artist="", video_id=None, duration=None):
        """-> {'how': 'id' | 'same' | 'ambiguous' | 'version' | 'near' | 'none', 'item', 'score', 'others', 'q'}.
        'version' means the same core words exist in the library but only as another version (owner rule: a
        different song). Only 'id', 'same' and 'ambiguous' (resolved by pick()) credit a library song."""
        q = parse(title, artist)
        if video_id and video_id in self.by_stem:
            return {"how": "id", "item": self.by_stem[video_id], "score": 1.0, "others": [], "q": q}
        cands = self.candidates(q)
        q["dur"] = float(duration or 0)
        same = [(s, p) for s, p in cands if s >= MATCH and p["key"] == q["key"] and same_tempo(q, p)]
        if same:
            best = pick(same)
            return {"how": "same" if len(same) == 1 else "ambiguous", "item": best[1], "score": best[0],
                    "others": [p for s, p in same if p is not best[1]], "q": q}
        other = [(s, p) for s, p in cands if s >= MATCH]
        if other:
            return {"how": "version", "item": other[0][1], "score": other[0][0], "others": [p for s, p in other[1:]], "q": q}
        if cands:
            return {"how": "near", "item": cands[0][1], "score": cands[0][0], "others": [], "q": q}
        return {"how": "none", "item": None, "score": 0.0, "others": [], "q": q}


# ------------------------------------------------------------------------------------------ tempo tiers
# Uploaders' "slowed", "super slowed" and "ultra slowed" mean different amounts to different people (owner, 20 Nov
# 2026), so the label only names the family. The tier comes from the measured speed factor:
#     speed = length of the original / length of this version     (0.80 = played at 80% speed)
# measured against an original in the library when there is one, else the length Deezer or iTunes gives the original (digest\song-tiers.json,
# built by --tiers). Matching then compares speeds, or plain durations when no speed is known, never the labels.
TIERS_FILE = HERE / "digest" / "song-tiers.json"
TIER_LFM_CACHE = HERE / "digest" / "song-tiers-search-cache.json"
SPEED_TOL = 0.05                  # two versions within 5 points of speed are the same tier of the same song
LENGTH_TAGS = {"hook", "extended", "edit"}   # these change the length, so durations say nothing about tempo
# Fixed bands, approved by the owner on 20 Nov 2026: the audio measurement of 45 pairs (digest\speed-tiers.md) showed no natural
# gaps (slowed 0.70 to 0.94 with the labels overlapping completely), so the tiers are these fixed cuts, not learned ones.
MEASURED_FILE = HERE / "digest" / "speed-tiers.jsonl"   # speed-tiers.py: audio-measured speeds, preferred over length estimates
TIER_BANDS = {"slowed": [(0.97, "normal speed"), (0.86, "slowed, light"), (0.76, "slowed, heavy"), (0.0, "slowed, extreme")],
              "sped": [(1.15, "sped, heavy"), (1.03, "sped, light"), (0.0, "normal speed")],
              "nightcore": [(1.15, "nightcore, heavy"), (1.03, "nightcore, light"), (0.0, "normal speed")]}
_tiers_cache = {}


def load_tiers(path=TIERS_FILE):
    if str(path) in _tiers_cache:
        return _tiers_cache[str(path)]
    try:
        t = json.loads(Path(path).read_text(encoding="utf-8")).get("songs", {})
    except (OSError, ValueError):
        t = {}
    _tiers_cache[str(path)] = t
    return t


def load_measured(path=MEASURED_FILE):
    """{Navidrome media id: speed} from speed-tiers.py's confident audio measurements (match True, score >= 0.45,
    margin >= 0.10, mode resample or tempo: "pitch" means the speed did not change); empty on any problem.
    These win over the length-based estimates in song-tiers.json."""
    key = "m:" + str(path)
    if key in _tiers_cache:
        return _tiers_cache[key]
    out = {}
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if (r.get("match") and float(r.get("score") or 0) >= 0.45 and float(r.get("margin") or 0) >= 0.10 and r.get("factor")
                    and r.get("mode", "resample") in ("resample", "tempo")):
                out[r["edit_id"]] = float(r["factor"])
    except OSError:
        pass
    _tiers_cache[key] = out
    return out


def tempo_tier(family, speed):
    """Tier name for a tempo family and a measured speed factor ('' when unknown)."""
    if not speed or family not in TIER_BANDS:
        return ""
    for floor, name in TIER_BANDS[family]:
        if speed >= floor:
            return name
    return ""


def same_tempo(q, p):
    """Are two items of the same tempo family also the same tier? Measured speeds first, then plain durations
    (two uploads of one version have about the same length). Unknown on either side: compatible."""
    if q["tempo"] == "none":
        return True
    sq, sp = q.get("speed"), p.get("speed")
    if sq and sp:
        return abs(sq - sp) <= SPEED_TOL
    if q["struct"] & LENGTH_TAGS or p["struct"] & LENGTH_TAGS:
        return True
    dq, dp = q.get("dur") or 0, p.get("dur") or 0
    if dq > 30 and dp > 30:
        return abs(dq / dp - 1) <= max(SPEED_TOL, 8.0 / max(dq, dp))   # allow about 8 s of intro or outro
    return True


def _external_length(lib, p, cache, clock):
    """(length in s, source) of the ORIGINAL of a library version from a title-word search on Deezer, then iTunes.
    A result counts only when it is a plain original (no tempo, structure or effect tag) whose words cover the
    song both ways (score >= MATCH). Only the title words are sent. Results are cached by query."""
    found = external_original(lib, p, cache, clock)
    return (found["dur"], found["src"]) if found else (0.0, "")


def external_original(lib, p, cache, clock, preview=False):
    """The ORIGINAL of a library version found by a title-word search, as {"dur", "src", "preview", "ref", "title",
    "artist"}, or None. With preview=True only results that carry a 30-second preview clip count, and the clip's
    address is returned for speed-tiers.py --previews to measure against (11 Dec 2026). Preview results are cached
    under their own keys, because the older cache entries keep no clip address."""
    import time, urllib.parse, urllib.request
    raw = unicodedata.normalize("NFKC", p.get("raw") or "")
    main = BRACKET.sub(" ", raw)
    main = re.split(r"\s[|/]{1,2}\s|\s·\s", main)[0]
    if " - " in main:
        left, right = main.split(" - ", 1)
        main = right if set(core(fold(left))) & (set(p["artist"]) | set(p["title"])) and right.strip() else left
    tw = core(fold(main))[:5]
    aw = [w for w in p["artist"] if w not in tw][:1]
    q = " ".join(tw + aw)
    if not tw:
        return None
    for name, url, rows in (
            ("deezer", "https://api.deezer.com/search?" + urllib.parse.urlencode({"q": q, "limit": 15}),
             lambda d: [(x.get("title", ""), (x.get("artist") or {}).get("name", ""), x.get("duration") or 0,
                         x.get("preview") or "", str(x.get("id") or "")) for x in d.get("data") or []]),
            ("itunes", "https://itunes.apple.com/search?" + urllib.parse.urlencode({"term": q, "entity": "song", "limit": 15}),
             lambda d: [(x.get("trackName", ""), x.get("artistName", ""), (x.get("trackTimeMillis") or 0) / 1000.0,
                         x.get("previewUrl") or "", str(x.get("trackId") or "")) for x in d.get("results") or []])):
        ck = name + ("|preview|" if preview else "|") + q
        if ck not in cache:
            time.sleep(max(0, clock["last"] + 0.6 - time.time()))
            clock["last"] = time.time()
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (library tool)"}), timeout=10) as r:
                    cache[ck] = rows(json.load(r))
            except Exception:
                continue                  # not cached: tried again next run
        best = (0.0, None)
        for row in cache.get(ck) or []:
            title, artist, dur = row[:3]
            clip, ref = (list(row[3:5]) + ["", ""])[:2]
            rp = parse(title, artist)
            if rp["tempo"] != "none" or rp["struct"] or rp["fx"] or not dur or (preview and not preview_ok(clip)):
                continue
            rt, ra = set(rp["title"]), set(rp["artist"])
            if not rt:
                continue
            covered = lib._w(rt & p["all"]) / max(1e-9, lib._w(rt))          # the original's title words are all in ours
            main_cov = lib._w(set(tw) & (rt | ra)) / max(1e-9, lib._w(set(tw)))  # and our main title is in the original
            artist_ok = bool(ra & p["all"]) or bool(set(p["artist"]) & (rt | ra))
            sc = min(covered, main_cov)
            if artist_ok and sc >= MATCH and sc > best[0]:
                best = (sc, {"dur": float(dur), "src": name, "preview": clip if preview else "", "ref": ref,
                             "title": title, "artist": artist})
        if best[1]:
            return best[1]
    return None


PREVIEW_HOSTS = (".dzcdn.net", ".itunes.apple.com", ".mzstatic.com")


def preview_ok(url):
    """Only an https preview clip on Deezer's or Apple's own media hosts is fetched."""
    import urllib.parse
    try:
        u = urllib.parse.urlsplit(url or "")
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    return u.scheme == "https" and not u.username and u.port in (None, 443) and host.endswith(PREVIEW_HOSTS)


def build_tiers(lib, budget_s=None, new_only=False, verbose=True, measured=None):
    """Measure the speed factor of every slowed, sped-up and nightcore library song and write digest\\song-tiers.json.
    An audio measurement from speed-tiers.py (load_measured(), by media id) wins over a length estimate and is stored
    here by file stem too, because tempo_tags.py reads this file to write the tier into the Genre field (11 Dec 2026).
    Sends only title words to the Deezer and iTunes search APIs, cached in digest\\song-tiers-search-cache.json.
    Songs with no length from a library original or a search stay unmeasured: their tier is unknown, and matching
    then falls back to comparing durations directly (same_tempo)."""
    import time, urllib.parse, urllib.request
    old = load_tiers(TIERS_FILE) if new_only else {}
    measured = load_measured() if measured is None else measured
    out, stats = dict(old), Counter()
    try:
        cache = json.loads(TIER_LFM_CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    originals = [p for p in lib.items if p["tempo"] == "none" and not p["struct"] and not p["fx"] and p["dur"] > 30]
    t0, dirty, clock = time.time(), 0, {"last": 0.0}
    for p in lib.items:
        if p["tempo"] == "none" or p["struct"] & LENGTH_TAGS or p["dur"] <= 30:
            continue
        audio = measured.get(p["id"])
        audio = audio if audio and 0.5 <= audio <= 1.6 else None
        if new_only and p["stem"] in old and not (audio and old[p["stem"]].get("src") != "audio"):
            continue                      # a song estimated from lengths still takes a later audio measurement
        if budget_s and time.time() - t0 > budget_s and not audio:
            stats["out of time"] += 1
            continue
        orig, src = 0.0, ""
        if audio:
            tier = tempo_tier(p["tempo"], audio)
            stats[tier] += 1
            stats["audio"] += 1
            out[p["stem"]] = {"speed": round(audio, 3), "tier": tier, "family": p["tempo"], "dur": round(p["dur"], 1),
                              "orig_dur": None, "src": "audio", "title": (p.get("raw") or "")[:90]}
            continue
        best = max(((lib.score(p, o), o) for o in originals if set(o["title"]) & set(p["title"])), default=(0, None), key=lambda x: x[0])
        if best[0] >= MATCH:
            orig, src = best[1]["dur"], "library:" + best[1]["stem"]
        else:
            orig, src = _external_length(lib, p, cache, clock)
            dirty += 1
            if dirty % 25 == 0:
                TIER_LFM_CACHE.write_text(json.dumps(cache), encoding="utf-8")
        speed = orig / p["dur"] if orig else None
        if speed and not 0.5 <= speed <= 1.6:
            stats["implausible"] += 1
            speed = None
        if not speed:
            stats["no original length"] += 1
            continue
        tier = tempo_tier(p["tempo"], speed)
        stats[tier] += 1
        out[p["stem"]] = {"speed": round(speed, 3), "tier": tier, "family": p["tempo"], "dur": round(p["dur"], 1),
                          "orig_dur": round(orig, 1), "src": src, "title": (p.get("raw") or "")[:90]}
    TIER_LFM_CACHE.parent.mkdir(parents=True, exist_ok=True)
    TIER_LFM_CACHE.write_text(json.dumps(cache), encoding="utf-8")
    body = {"built": time.strftime("%Y-%m-%d %H:%M"), "rule": "speed = original length / version length; bands in songid.TIER_BANDS",
            "summary": dict(stats), "songs": out}
    tmp = TIERS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(body, ensure_ascii=False, indent=0), encoding="utf-8")
    replace_retry(tmp, TIERS_FILE)
    _tiers_cache.pop(str(TIERS_FILE), None)
    if verbose:
        print("tiers:", dict(stats), "| measured songs in file:", len(out))
    return stats


_family_cache = {}
TEMPO_VERSIONS = ("slowed", "sped", "nightcore")


def family_key(p):
    """A song's family: its core words without the version (slowed, remix, reverb ... all fall in one family)."""
    return tuple(sorted(set(p["title"]) | set(p["artist"])))


def _channel_names(lib):
    """Artist word sets that only ever appear on tempo versions in the library: an uploader channel such as 'Night
    Vibes' or 'slowedwave', not an artist, since an artist has at least one plain song."""
    seen, plain = set(), set()
    for p in lib.items:
        if p["artist"]:
            k = frozenset(p["artist"])
            seen.add(k)
            if p["tempo"] == "none":
                plain.add(k)
    return seen - plain


def _lengths_fit(q, p):
    """False when both lengths are known and contradict the tempo word: a slowed copy more than 3% shorter than the
    original, or a sped-up or nightcore copy more than 3% longer."""
    if not (q.get("dur") and p.get("dur")):
        return True
    r = p["dur"] / q["dur"]                         # speed factor: below 1 for a slowed copy
    return r <= 1.03 if q["tempo"] == "slowed" else r >= 0.97


def version_links(lib):
    """{version stem: original stem} for each slowed, sped-up or nightcore library song whose original is in the library
    (11 Dec 2026, the owner's tier proposal part 3). The original is the song with the same words (songid score of at
    least MATCH; artist words may fill in, so 'Arctic Monkeys - Do I Wanna Know (ultra slowed)' by an uploader still
    links), no tempo word, the same structure tags (a slowed remix links to the remix, not the plain song) and no effect
    the version lacks. Several candidates: pick() (highest score, most plays, oldest file).
    A version whose only artist is an uploader channel (a name with no plain song in the library, _channel_names) fails
    the score's artist rule, so it links by title instead: exactly the same title words, one artist among the matching
    originals (two different 'Monster's stay apart), and lengths that fit the tempo word when both are known.
    Pure: reads nothing but lib."""
    out = {}
    channels = None
    for q in lib.items:
        if q["tempo"] not in TEMPO_VERSIONS or not q["title"]:
            continue

        def fits(p):
            return (p["tempo"] == "none" and p["struct"] == q["struct"] and p["fx"] <= q["fx"]
                    and p["stem"] != q["stem"])

        cands = [(s, p) for s, p in lib.candidates(q, near=MATCH) if fits(p)]
        if cands:
            out[q["stem"]] = pick(cands)[1]["stem"]
            continue
        if not q["artist"]:
            continue
        channels = _channel_names(lib) if channels is None else channels
        if frozenset(q["artist"]) not in channels:
            continue
        qt = set(q["title"])
        same = [p for w in qt for p in lib.by_word.get(w, [])]
        same = {p["stem"]: p for p in same if set(p["title"]) == qt and fits(p) and _lengths_fit(q, p)}
        if same and len({frozenset(p["artist"]) for p in same.values()}) == 1:
            out[q["stem"]] = pick([(1.0, p) for p in same.values()])[1]["stem"]
    return out


def families(lib, links=None):
    """{file stem: (family key, plays of the whole family, members)} for library songs whose family has 2 or more members.
    A family is the songs with the same core words (family_key) joined with every version linked to its original
    (version_links), so a version whose title holds the artist still joins its original. Pure."""
    links = version_links(lib) if links is None else links
    by_stem = {p["stem"]: p for p in lib.items}
    parent = {}

    def root(x):
        while parent.get(x, x) != x:
            parent[x] = parent.get(parent[x], parent[x])
            x = parent[x]
        return x

    def join(a, b):
        ra, rb = root(a), root(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    first = {}
    for p in lib.items:
        if p["title"]:
            k = family_key(p)
            if k in first:
                join(first[k], p["stem"])
            else:
                first[k] = p["stem"]
    for v, o in links.items():
        if v in by_stem and o in by_stem:
            join(v, o)
    groups = defaultdict(list)
    for p in lib.items:
        if p["title"]:
            groups[root(p["stem"])].append(p)
    out = {}
    for members in groups.values():
        if len(members) < 2:
            continue
        head = next((by_stem[links[m["stem"]]] for m in members if m["stem"] in links), None) or members[0]
        k, plays, stems = family_key(head), sum(m["plays"] for m in members), [m["stem"] for m in members]
        for m in members:
            out[m["stem"]] = (k, plays, stems)
    return out


def _family_data(uid=None):
    """(families, version links) for this user's library, read once per process and user. ({}, {}) on any problem."""
    key = uid or ""
    if key not in _family_cache:
        try:
            lib = Library(load_library(uid=uid))
            links = version_links(lib)
            _family_cache[key] = (families(lib, links), links)
        except Exception:
            _family_cache[key] = ({}, {})
    return _family_cache[key]


def family_map(uid=None):
    """{file stem: (family key, plays of the whole family, members)} for library songs whose family has 2 or more members.
    Used for taste signals (20 Nov 2026): a version you have played makes its family known, so the brain does not call the
    other versions 'never played', and Radio does not follow a song with another version of it. Since 11 Dec 2026 it also
    keeps the daily mixes, Radio and the recommendations to one version per song (one_per_family). Empty on any problem."""
    return _family_data(uid)[0]


def original_map(uid=None):
    """{version stem: original stem} (version_links) for this user's library. Empty on any problem."""
    return _family_data(uid)[1]


def one_per_family(items, fam, key=lambda x: x):
    """items with only the first member of each song family kept, in the same order. key(item) -> file stem; a stem that
    is a path ('FULL PLAYLIST V2/abc.mp3') is reduced to its file name. Songs outside fam always stay."""
    seen, out = set(), []
    for it in items:
        stem = str(key(it)).replace("\\", "/").rsplit("/", 1)[-1]
        if stem.lower().endswith(".mp3"):
            stem = stem[:-4]
        f = fam.get(stem)
        if f:
            fid = min(f[2]) if f[2] else f[0]
            if fid in seen:
                continue
            seen.add(fid)
        out.append(it)
    return out


def carry_likes(stars, links):
    """stars ({stem: value} or a set of stems) plus the original of every starred version that is not starred itself
    (11 Dec 2026: liking a slowed, sped-up or nightcore version also counts for its original). Same type as stars."""
    if isinstance(stars, dict):
        out = dict(stars)
        for v, val in stars.items():
            o = links.get(v)
            if o and o not in out:
                out[o] = val
        return out
    out = set(stars)
    out |= {links[v] for v in stars if v in links}
    return out


def pick(scored):
    """Attribution rule for several matches: highest score, then most plays, then the oldest file."""
    return sorted(scored, key=lambda x: (-round(x[0], 3), -x[1]["plays"], x[1]["order"]))[0]


def is_amv_edit(text):
    """True when a title has both 'amv' and 'edit' (owner rule, 20 Nov 2026): an anime video edit, not a library song."""
    t = fold(text)
    return bool(re.search(r"\bamv\b", t) and re.search(r"\bedit\b", t))


def listen_kind(row):
    """('music' | 'clip' | 'long' | 'non_music', reason) for one browser listen."""
    d = row.get("duration_ms")
    if isinstance(d, (int, float)) and d > 0:
        if d < CLIP_MS:
            return "clip", "%d s" % (d // 1000)
        if d >= LONG_MS:
            return "long", "%d min" % (d // 60000)
    text = fold("%s %s" % (row.get("title", ""), row.get("artist", "")))
    if is_amv_edit(text):            # owner, 20 Nov 2026: "edit" together with "amv" = an anime video edit, not music
        return "non_music", "amv edit"
    m = NON_MUSIC.search(text)
    if m:
        return "non_music", m.group(0)
    return "music", ""


def is_talk_title(text):
    """True when the text (title, artist, album) holds a talk word. Applied directly, not via listen_kind(), which says "long" first."""
    return bool(TALK_WORDS.search(fold(text or "")))


def video_id(url):
    m = VID.search(url or "")
    return m.group(1) if m else None


def load_library(db=NDB, uid=None):
    """Library from a dbsnap copy of navidrome.db: rows for Library() (plays from the annotation table).
    21 Nov 2026 (listener isolation): only the songs of this user's own library and only this user's plays (uid None =
    users.current()), so one listener's library or plays never shape another's song identity."""
    import shutil, sqlite3, tempfile
    tmp = Path(tempfile.mkdtemp(prefix="songid-"))
    try:
        from sonomill.core import ndread   # 21 Nov 2026: shared recent snapshot (review item 4)
        con = ndread.connect(src=db, row_factory=None)
        lib, lib_args = ndread.lib_sql("m", uid, con)
        rows = con.execute(
            "select m.id, m.title, m.artist, m.path, coalesce(a.plays, 0), m.created_at, m.duration from media_file m "
            "left join (select item_id, sum(play_count) as plays from annotation where item_type = 'media_file' "
            "and user_id = ? group by item_id) a on a.item_id = m.id where m.missing = 0 and" + lib,
            [ndread.user_id(uid, con)] + lib_args).fetchall()
        con.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    from sonomill.core import songkey   # 22 Dec 2026: the song key every other list uses (the same file name as before for an MP3)
    stem = songkey.of
    rows.sort(key=lambda r: (r[5] or "", r[3]))
    return [(sid, t or "", a or "", stem(p), n, i, d) for i, (sid, t, a, p, n, _c, d) in enumerate(rows)]


# ------------------------------------------------------------------------------------------------ report
def _short(p):
    return "%s | %s" % ((p.get("raw") or "")[:70], (p.get("rawartist") or "")[:30])


def report(lib):
    from sonomill.listening import ytlistens
    L = ["# Song identity dry run", "", "Written by `songid.py --report`. Read-only: nothing in Navidrome, the library, "
         "the browser log or the Discovery state was changed. Rules: see the docstring of `songid.py` and "
         "docs/BACKLOG.md LST-03 and LST-04.", ""]
    # 1. browser listens
    rows = ytlistens.read_listens()
    old_m, _old_u = ytlistens.match_legacy(rows) if hasattr(ytlistens, "match_legacy") else ytlistens.match(rows)
    kinds, hows = Counter(), Counter()
    changed, versions, ambiguous, near = [], [], [], []
    old_by_t = {(t, v) for t, v, _h in old_m}
    for r in rows:
        k, why = listen_kind(r)
        kinds[k] += 1
        if k != "music":
            continue
        m = lib.match(r["title"], r.get("artist", ""), video_id(r.get("origin_url")), (r.get("duration_ms") or 0) / 1000.0)
        hows[m["how"]] += 1
        label = "%s | %s" % (r["title"][:60], (r.get("artist") or "")[:28])
        if m["how"] in ("same", "ambiguous") and (r["listened_at"], m["item"]["stem"]) not in old_by_t:
            changed.append((label, _short(m["item"]), m["score"]))
        if m["how"] == "ambiguous":
            ambiguous.append((label, [_short(m["item"])] + [_short(p) for p in m["others"][:3]]))
        if m["how"] == "version":
            vk = lambda x: "%s/%s" % (x["tempo"], ",".join(sorted(x["struct"] | x["fx"])) or "-")
            versions.append((label, _short(m["item"]), vk(m["q"]), vk(m["item"]) + (" " + tempo_tier(m["item"]["tempo"], m["item"].get("speed")) if m["item"].get("speed") else "")))
        if m["how"] == "near":
            near.append((label, _short(m["item"]), m["score"]))
    L += ["## 1. Browser listens (%d)" % len(rows), "",
          "Kinds: " + ", ".join("%s %d" % kv for kv in kinds.most_common()) + ". Only `music` listens are matched.", "",
          "Music listens by outcome: " + ", ".join("%s %d" % kv for kv in hows.most_common()) + ".", "",
          "Old matcher (`ytlistens.match` before this change): %d matched (%d by video id)." % (len(old_m), sum(1 for x in old_m if x[2] == "id")), ""]
    def table(title, head, items):
        nonlocal L
        L += ["### " + title + " (%d)" % len(items), ""]
        if items:
            L += ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
            L += ["| " + " | ".join(str(x).replace("|", "/") if not isinstance(x, float) else "%.2f" % x for x in it) + " |" for it in items[:40]]
        L += [""]
    table("Newly credited to a library song", ["listen", "library song", "score"], changed)
    table("Same words, different version (stays unmatched: may go to Discovery)", ["listen", "library", "listen version", "library version"], versions)
    table("Several library songs match: picked the first by the attribution rule", ["listen", "picked, then the others"],
          [(a, " ;; ".join(b)) for a, b in ambiguous])
    table("Near matches (55-80%, not acted on)", ["listen", "closest library song", "score"], near)
    # 2. discovery trial songs
    st = HERE / "digest" / "discovery" / "state.json"
    trial = []
    try:
        tracks = (json.loads(st.read_text(encoding="utf-8")).get("tracks") or {})
    except (OSError, ValueError):
        tracks = {}
    for vid, t in tracks.items():
        m = lib.match(t.get("title", ""), t.get("artist", ""))
        own = m["item"] and m["item"]["stem"] == vid
        if m["how"] in ("same", "ambiguous", "version") and not own:
            others = [p for p in [m["item"]] + m["others"] if p["stem"] != vid]
            if others:
                trial.append(("%s - %s" % (t.get("artist", ""), t.get("title", ""))[:70], m["how"], _short(others[0])))
    table("Discovery songs that already exist in the library (same) or as another version", ["trial song", "outcome", "library song"], trial)
    # 3. library duplicate groups
    groups = defaultdict(list)
    for p in lib.items:
        if p["title"]:
            groups[(tuple(sorted(set(p["title"]) | set(p["artist"]))), p["key"])].append(p)
    dup = [g for g in groups.values() if len(g) > 1]
    table("Library songs that look like exact duplicates (same words and version)", ["copies"],
          [(" ;; ".join(_short(p) for p in g),) for g in sorted(dup, key=len, reverse=True)])
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(L) + "\n", encoding="utf-8")
    return {"listens": len(rows), "kinds": dict(kinds), "outcomes": dict(hows), "newly": len(changed), "versions": len(versions),
            "ambiguous": len(ambiguous), "near": len(near), "trial_overlap": len(trial), "dup_groups": len(dup), "old": len(old_m)}


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if argv and argv[0] == "--tiers":
        budget = None
        if "--budget" in argv:
            budget = float(argv[argv.index("--budget") + 1])
        build_tiers(Library(load_library()), budget_s=budget, new_only="--new-only" in argv)
        print("written", TIERS_FILE)
        return 0
    if argv and argv[0] == "--links":
        lib = Library(load_library())
        links = version_links(lib)
        by = lib.by_stem
        lines = ["version\tversion title\toriginal\toriginal title\ttier"]
        for v, o in sorted(links.items(), key=lambda kv: by[kv[0]]["raw"].lower()):
            tier = tempo_tier(by[v]["tempo"], by[v].get("speed")) if by[v].get("speed") else "not measured"
            lines.append("\t".join([v, by[v]["raw"].replace("\t", " "), o, by[o]["raw"].replace("\t", " "), tier]))
        LINKS_TSV.parent.mkdir(parents=True, exist_ok=True)
        LINKS_TSV.write_text("\n".join(lines) + "\n", encoding="utf-8")
        tempo_songs = sum(1 for x in lib.items if x["tempo"] in TEMPO_VERSIONS)
        print("%d of %d slowed, sped-up and nightcore songs are linked to an original in the library" % (len(links), tempo_songs))
        print("written", LINKS_TSV)
        return 0
    if argv and argv[0] == "--report":
        out = report(Library(load_library()))
        print(json.dumps(out, indent=1))
        print("written", REPORT)
        return 0
    if argv:
        p = parse(argv[0], argv[1] if len(argv) > 1 else "")
        print({k: (sorted(v) if isinstance(v, frozenset) else v) for k, v in p.items() if k != "key"})
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
