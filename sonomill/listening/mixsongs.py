#!/usr/bin/env python3
r"""mixsongs.py - the songs inside a chaptered video mix, so a mix you play counts toward them (roadmap 48i step 3, 22 Dec 2026).

A compilation video is one file with many songs. Navidrome scrobbles the file, so until now an hour of a mix said nothing
about the songs in it. mix-detect saves each chaptered file's chapters (digest\mix-chapters.json); here each chapter's
title is matched to a song in the listener's library, with the same rules as a browser listen (songid.py: same words and same
version; a chapter that names no song, such as "Intro" or "Track 3", matches nothing).

  plays(now, uid)       [(unix time, song key)]: the library songs one listener heard inside the mixes they played. Read by
                        taste.py, recommend.py, radio.py and freshness.py next to their other plays.
  candidates(now, uid)  chapters they heard whose song is NOT in their library, as listen rows for ytlistens.candidates(), so
                        Discovery can offer the song on its own. Only chapters that name both an artist and a title.

A part no chapter names can be recognised by its sound (sonomill/tags/mixid.py, step 4); those count the same way.

Which files: video mixes only (mixlist.video_mix_stems()), so talk never counts: a podcast with chapters, or a file marked as
talk in Library > Talk, is left out, and a Talk tab "song" answer doesn't make a chaptered file a mix.

How much of a mix was heard: the exact stop point when the Sonomill Bridge plugin sent one, else the time until the listener
started something else, else the whole mix (a scrobble counts as a finished play for any song). A chapter counts once half of it, or
4 minutes, was heard, the same rule players use for a song. A play Navidrome counted is always at least that much of the mix.

Read-only on Navidrome and the songs. Writes nothing.
  python -m sonomill.listening.mixsongs     what each mix's chapters match in your library
"""
import sonomill.listening  # noqa: F401,E402  (puts the app folder on the import path)
import json
import re
import sys
import time
from bisect import bisect_right

HERE = sonomill.listening.app_folder()
CHAPTERS = HERE / "digest" / "mix-chapters.json"         # written by mix-detect
GAP_S = 20.0                                             # a stretch this long between two recognised parts is a part without a name
HEARD_SHARE, HEARD_S = 0.5, 240.0                        # a chapter counts from half its length or 4 minutes, whichever is less
DUP_S = 10 * 60                                          # a browser play this close to a scrobble of the same mix is that play
LEAD = re.compile(r"^\s*(?:[\[(]?\d{1,2}(?::\d{2}){1,2}[\])]?\s*[-\u2013\u2014|:]?\s*|#?\d{1,3}\s*[.)](?!\d)\s*|#\d{1,3}\s+|\d{1,3}\s*[-\u2013\u2014:|]\s+)")
TAIL = re.compile(r"\s*[-\u2013\u2014|]?\s*[\[(]?\d{1,2}(?::\d{2}){1,2}[\])]?\s*$")
DASH = re.compile(r"\s+[\u2013\u2014~]\s+")
VAGUE = re.compile(r"(?:untitled\s+)?(?:chapter|track|song|part|section|mix|segment|drop|hour|side)?\s*[#.]?\s*(?:\d+|[ivx]+|[a-d])?|"
                   r"(?:the\s+)?(?:intro|introduction|outro|interlude|start|beginning|opening|end|ending|the end|credits|break|"
                   r"skit|transition|ads?|sponsors?|subscribe|unknown|unreleased|untitled|bonus|tracklist|id|tba)(?:\s*[#.]?\s*\d*)", re.I)


def load(path=None):
    """{key: {"title", "artist", "seconds", "chapters": [[start, title], ...]}} of every file with chapters; {} on any problem."""
    try:
        items = json.loads((path or CHAPTERS).read_text(encoding="utf-8")).get("items")
        return {k: v for k, v in items.items() if isinstance(v, dict) and isinstance(v.get("chapters"), list)}
    except (OSError, ValueError, AttributeError):
        return {}


def mixes(path=None):
    """load() without the files that aren't video mixes: talk comes first, so a talk file with chapters is never here."""
    items = load(path)
    if not items:
        return {}
    try:
        from sonomill.mixes import video_mixes as mixlist
        keep = mixlist.video_mix_stems()
    except Exception:
        return {}
    found = heard_names(path)
    return {k: dict(v, found=found.get(k) or []) for k, v in items.items() if k in keep}


def heard_names(path=None):
    """{key: [[start, end, artist, title]]} of the parts sonomill/tags/mixid.py named by their sound (digest/mix-found.json)."""
    try:
        items = json.loads((path or CHAPTERS).with_name("mix-found.json").read_text(encoding="utf-8"))["items"]
        return {k: [[float(p["start"]), float(p["end"]), p["artist"], p["title"]] for p in v["parts"] if p.get("title")]
                for k, v in items.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def clean_title(raw):
    """A chapter's title without its number, its time stamp and long dashes; "" when it names no song ("Intro", "Track 3")."""
    t = re.sub(r"[<>]", " ", str(raw or "")).strip()
    for _ in range(2):                                   # "01. 00:00 Artist - Song"
        t = LEAD.sub("", t, count=1)
    t = DASH.sub(" - ", TAIL.sub("", t)).strip(" -|\u2013\u2014\t")
    parts = [re.sub(r"[^\w#. ]+", " ", x).strip() for x in t.split(" - ")]        # "ID - ID" names nothing on either side
    return "" if all(VAGUE.fullmatch(x) for x in parts) else t


def segments(item):
    """[(start, end, artist, title)] of a mix's chapters that name a song."""
    from sonomill.tags import songid
    total = float(item.get("seconds") or 0)
    marks = []
    for row in item["chapters"]:
        try:
            marks.append((float(row[0]), str(row[1] or "")))
        except (TypeError, ValueError, IndexError):
            continue
    marks.sort(key=lambda m: m[0])
    out = []
    for i, (start, raw) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else max(total, start)
        title = clean_title(raw)
        if not title or end <= start or not 0 <= start:
            continue
        artist, name = songid.split_title(title, "")
        if not name or songid.listen_kind({"title": name, "artist": artist, "duration_ms": (end - start) * 1000})[0] != "music":
            continue
        out.append((start, end, artist, name))
    # and the parts recognised by their sound, where no chapter names a song
    out += [tuple(f) for f in item.get("found") or [] if not any(s < f[1] and f[0] < e for s, e, _a, _t in out)]
    return sorted(out)


def parts(item):
    """[(start, artist, title)] of every part of a chaptered file, for showing where they are (the player's progress bar): unlike
    segments(), a part whose name says no song ("Intro", "Track 3") stays, under the name its sound gave it or its own. A mix without
    chapters has the parts that were recognised, and what lies between them without a name. [] with fewer than two."""
    total, found = float(item.get("seconds") or 0), sorted(tuple(f) for f in item.get("found") or [])
    marks = {}
    for row in item["chapters"]:
        try:
            start = float(row[0])
            if 0 <= start < (total or start + 1):
                marks.setdefault(start, re.sub(r"[<>\s]+", " ", str(row[1] or "")).strip())
        except (TypeError, ValueError, IndexError):
            continue
    starts, out = sorted(marks), []
    if not starts:
        at = 0.0
        for start, end, artist, title in found:
            if start - at > GAP_S:
                out.append((at, "", ""))
            out.append((start if out else 0.0, artist, title))
            at = end
        if found and total - at > GAP_S:
            out.append((at, "", ""))
        return out if len(out) > 1 else []
    for start, end in zip(starts, starts[1:] + [max(total, starts[-1])]):
        title = clean_title(marks[start])
        named = None if title else max(((min(e, end) - max(s, start), a, t) for s, e, a, t in found if min(e, end) > max(s, start)), default=None)
        out.append((start,) + (named[1:] if named else ("", title or TAIL.sub("", LEAD.sub("", marks[start])).strip() or marks[start])))
    return out if len(out) > 1 else []


_parts = {}                                              # the two files as read last: {"stamp", "items", "found"}


def parts_of(key, path=None):
    """parts() of one song key, from the files mix-detect and mixid write. Talk with chapters counts here too: only its bar changes."""
    path = path or CHAPTERS
    stamp = [(p, p.stat().st_mtime_ns if p.exists() else 0) for p in (path, path.with_name("mix-found.json"))]
    if _parts.get("stamp") != stamp:
        _parts.update(stamp=stamp, items=load(path), found=heard_names(path))
    item = _parts["items"].get(key)
    return parts(dict(item, found=_parts["found"].get(key))) if item else []


def match_chapter(lib, artist, title, mix_artist="", skip=()):
    """The library song a chapter names (its songid row), or None. A chapter with a title alone is tried by itself, then with the mix's
    own artist, which names it in a full-album video. The chapter's length isn't used: a DJ cuts songs short."""
    tries = [artist] if artist or not mix_artist else ["", mix_artist]
    for a in tries:
        m = lib.match(title, a)
        if m["how"] in ("same", "ambiguous") and m["item"]["stem"] not in skip:
            return m["item"]
    return None


def heard_seconds(begin, length, now, stop=None, following=None):
    """How far into a mix the listener got: the player's own stop point, else until they started something else, else all of it.
    Never less than half of it or 4 minutes, which is what a scrobble takes."""
    least = min(length * HEARD_SHARE, HEARD_S)
    if stop is not None:
        return max(least, min(length, stop))
    left = [x - begin for x in (following, now) if x is not None and x > begin]
    return max(least, min([length] + left))


def heard_chapters(segs, heard):
    """The segments heard: half of the chapter or 4 minutes of it, whichever comes first."""
    return [s for s in segs if heard >= s[0] + min((s[1] - s[0]) * HEARD_SHARE, HEARD_S)]


# ------------------------------------------------------------------------------------------------ one listener's evidence
def _evidence(uid, wanted, now):
    """-> ([(begin, key, heard seconds)] of one listener's plays of the wanted mixes, oldest first)."""
    from sonomill.core import ndread
    from sonomill.core import songkey
    from sonomill.core import users
    con = ndread.connect(row_factory=None)
    try:
        scr = con.execute("select s.submission_time, m.path, m.title, m.id, m.artist from scrobbles s join media_file m on m.id = s.media_file_id "
                          "where s.user_id = ? order by s.submission_time", (ndread.user_id(uid, con),)).fetchall()
    finally:
        con.close()
    times, plays, titles, ids = [], [], {}, {}         # times: (when, song, the moment after which it is another song than the mix)
    for t, path, title, mid, artist in scr:
        key = songkey.of(path)
        times.append((float(t), key, 60))
        if key in wanted:
            plays.append((float(t), key))
            titles[key], ids[mid] = (title or "", artist or ""), key
    plays += _browser_plays(uid, wanted, plays)
    if not plays:
        return []
    starts, stops = [], []
    try:
        from sonomill.listening import skipdata
        keep = users.feed_filter(uid)
        for r in skipdata.read_starts():
            if keep(r):
                key = _named(r, titles)
                if key is False:
                    continue
                times.append((float(r["t"]), key, 2))      # a start has its own time; a scrobble may come up to a minute late
                if key:
                    starts.append((float(r["t"]), key))
        stops = _stops(keep, ids)
    except Exception:
        pass
    times.sort(key=lambda x: x[0])
    out = []
    for t, key in sorted(plays):
        if t > now:
            continue
        length = float(wanted[key].get("seconds") or 0)
        # A player may scrobble when a song starts or once enough of it played: the start it reported, if any, is the true start.
        begin = max((s for s, k in starts if k == key and t - max(length, HEARD_S) <= s <= t + 15), default=t)
        i = bisect_right(times, t, key=lambda x: x[0])
        following = next((x for x, k, after in times[i:] if k != key and x > t + after), None)
        until = min(begin + length + 6 * 3600, following + 60 if following else now + 1)     # room for pauses
        stop = next((p for x, k, p in stops if k == key and t - 5 <= x <= until), None)
        out.append((begin, key, heard_seconds(begin, length, now, stop, following)))
    return out


def _named(row, titles):
    """The mix a start row names, by its title and, when several mixes have that title, its artist. titles: {key: (title, artist)}.
    None: another song. False: one of several mixes, and the row doesn't say which."""
    keys = [k for k, (t, _a) in titles.items() if t and t == row["title"]]
    if len(keys) < 2:
        return keys[0] if keys else None
    keys = [k for k in keys if titles[k][1] == (row.get("artist") or "")]
    return keys[0] if len(keys) == 1 else False


def _names_chapter(r, item):
    """The listen carries the name of one of the mix's chapters (Web Scrobbler sends each chapter as a song)."""
    from sonomill.listening import ytlistens
    mine = set(ytlistens.norm(r.get("title")).split())
    return bool(mine) and any(mine <= set(ytlistens.norm(str(c[1] or "")).split()) for c in item.get("chapters") or [])


def _browser_plays(uid, wanted, server):
    """Browser listens of a mix as one song (no chapter names in them): [(time, key)]. A listen that names a chapter is already a
    play of that song in ytlistens, and one next to a scrobble of the same mix is that same play."""
    try:
        from sonomill.listening import ytlistens
        from sonomill.tags import songid
        if not ytlistens.ENABLED:
            return []
        rows = ytlistens.read_listens(uid=uid)
        chaptered = ytlistens.chapter_videos(rows)
        out = []
        for r in rows:
            vid = songid.video_id(r.get("origin_url"))
            t = float(r["listened_at"])
            if vid in wanted and vid not in chaptered and not _names_chapter(r, wanted[vid]) and not any(k == vid and abs(t - x) <= DUP_S for x, k in server):
                out.append((t, vid))
        return out
    except Exception:
        return []


def _stops(keep, ids):
    """[(time, key, seconds played)] where the plugin saw one of these mixes end, oldest first. ids: {Navidrome id: key}."""
    from sonomill.listening import skipdata, taste
    out = []
    for r in skipdata.read_events(taste.PLAYBACK_EVENTS):
        e = r.get("ended") or {}
        key = ids.get(str(e.get("navidrome_id") or ""))
        try:
            if key and keep(r) and e.get("position_ms") is not None:
                out.append((float(r.get("received") or 0), key, float(e["position_ms"]) / 1000.0))
        except (ValueError, TypeError):
            continue
    return sorted(out)


_cache = {}


def _heard(now=None, uid=None):
    """-> (matched [(time, song key)], unmatched [listen rows]) of the chapters one listener heard. Kept for the life of the process
    (one nightly step asks several times); ([], []) on any problem."""
    from sonomill.core import users
    uid = uid or users.current()
    now = float(now if now is not None else time.time())
    if uid in _cache and abs(_cache[uid][0] - now) < 600:
        return _cache[uid][1]
    res = ([], [])
    try:
        wanted = mixes()
        plays = _evidence(uid, wanted, now) if wanted else []
        if plays:
            from sonomill.mixes import video_mixes as mixlist
            from sonomill.tags import songid
            lib = songid.Library(songid.load_library(uid=uid))
            skip = mixlist.stems()
            segs = {k: [(s, e, a, t, match_chapter(lib, a, t, wanted[k].get("artist") or "", skip)) for s, e, a, t in segments(wanted[k])]
                    for k in {k for _b, k, _h in plays}}
            for begin, key, heard in plays:
                for s, e, artist, title, item in heard_chapters(segs[key], heard):
                    if begin + s > now:
                        continue
                    if item:
                        res[0].append((begin + s, item["stem"]))
                    elif artist:
                        res[1].append({"listened_at": int(begin + s), "artist": artist, "title": title, "origin_url": "",
                                       "duration_ms": None, "mix": key})
            res = (sorted(set(res[0])), sorted(res[1], key=lambda r: r["listened_at"]))
    except Exception:
        res = ([], [])
    _cache[uid] = (now, res)
    return res


def plays(now=None, uid=None):
    """[(time, song key)] of the library songs a listener (uid; None = this run's user) heard inside video mixes."""
    return list(_heard(now, uid)[0])


def candidates(now=None, uid=None):
    """Listen rows (the ytlistens.read_listens shape, plus "mix") of the chapters heard whose song isn't in the listener's library."""
    return [dict(r) for r in _heard(now, uid)[1]]


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    found = mixes()
    if not found:
        print("mixsongs: no video mix with chapters yet (mix-detect fills %s each night)" % CHAPTERS)
        return 0
    from sonomill.mixes import video_mixes as mixlist
    from sonomill.tags import songid
    lib, skip = songid.Library(songid.load_library()), mixlist.stems()
    for key, item in sorted(found.items(), key=lambda kv: kv[1].get("title") or ""):
        segs = segments(item)
        print("%s (%d chapters, %d name a song)" % (item.get("title") or key, len(item["chapters"]), len(segs)))
        for start, _end, artist, title in segs:
            m = match_chapter(lib, artist, title, item.get("artist") or "", skip)
            print("  %3d:%02d  %s  ->  %s" % (start // 60, start % 60, " - ".join(x for x in (artist, title) if x),
                                               "%s - %s" % (m["rawartist"], m["raw"]) if m else "not in your library"))
    p, c = _heard()
    print("Songs heard inside mixes so far: %d plays of songs in your library, %d of songs that aren't" % (len(p), len(c)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
