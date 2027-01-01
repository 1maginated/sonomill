#!/usr/bin/env python3
r"""ytlistens.py - laptop YouTube plays (digest\youtube-listens.jsonl, written by listen_receiver.py) -> library matches + a discovery list.

Read-only on Navidrome (works on a COPY of navidrome.db). Writes only digest\yt-discovery-candidates.tsv (and nothing else).

Matching, in order: (1) the video id in the play's link equals a library file name (library files are named by YouTube id), (2) since
20 Nov 2026, songid.py says it is the same song as a library song (same words, same version: slowed, sped up, remix ... are kept
apart). Clips under 60 s, videos of 10 min or more and non-music videos are dropped. Anything else is 'unmatched'.
Chapters (30 Nov 2026): Web Scrobbler scrobbles each chapter of a mix video as its own song, with the mix's link and the chapter's
length (or none). A video whose listens carry two or more different songs is a chaptered video (chapter_videos()); its listens are
matched by chapter title, never by the mix's id or its 10-minute length, and each unmatched chapter is its own Discovery candidate.
Video mixes played in Navidrome (22 Dec 2026, roadmap 48i step 3): the chapters heard whose song isn't in the library (mixsongs.py)
join the candidates here, by the same rule (3 plays or 2 days); the file's "from" column says "mix" for a song heard only that way.
The pre-20-Nov matcher is kept as match_legacy() and is used automatically if songid.py cannot load.

  plays(now=None)   [(unix time, song id)] of matched plays, shaped like gapplays.plays() (song id = file stem). [] on any problem.
  candidates()      unmatched songs played at least MIN_PLAYS times, or on at least MIN_DAYS different days; rank by
                    play count, distinct days, then most recent play to emphasize direct repeat signals.
Switch off for the recommender: environment variable YT_PLAYS=0.
  python -m sonomill.listening.ytlistens [--data FILE] [--no-write]
"""
import sonomill.listening  # noqa: F401,E402  (puts the app folder on the import path)
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import argparse, json, os, re, shutil, sqlite3, sys, tempfile, unicodedata
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = sonomill.listening.app_folder()
DATA = HERE / "digest" / "youtube-listens.jsonl"
PLAYING = HERE / "digest" / "browser-nowplaying.json"   # 15 Dec 2026 (roadmap 43): listen_receiver.py's "playing now" pings
from sonomill.core import users as _users   # multi-user slice 3: candidates are per user; the owner's path is unchanged
OUT = _users.state_dir() / "yt-discovery-candidates.tsv"
NDB = str(_sp.NDB)
ENABLED = os.environ.get("YT_PLAYS", "1") != "0"
MIN_PLAYS, MIN_DAYS = 3, 2
TT = _sp.TZ                  # 10 Dec 2026: config "timezone" (was a fixed UTC-4)
NOISE = re.compile(r"\b(official|music video|mv|lyric video|lyrics|audio|video|hd|4k|visualizer|topic)\b")
VID = re.compile(r"(?:[?&]v=|youtu\.be/|/shorts/|/embed/)([A-Za-z0-9_-]{11})")


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").lower()
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[\(\[\{][^\)\]\}]*[\)\]\}]", " ", s)
    s = NOISE.sub(" ", s)
    return " ".join(re.sub(r"[^a-z0-9\u3040-\u30ff\u4e00-\u9fff]+", " ", s).split())


def stem(path):
    return str(path).replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0]


def read_listens(path=DATA, uid=None):
    """Browser listens, oldest first. uid (users.py): only that user's rows; a row without a "user" field is the
    owner's (everything written before multi-user slice 4). uid None = every row (song-level readers such as songid)."""
    keep = None
    if uid is not None:
        from sonomill.core import users
        keep = users.feed_filter(uid, by="uid")
    rows = []
    p = Path(path)
    if not p.exists():
        return rows
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            r = json.loads(line)
            if r.get("title") and isinstance(r.get("listened_at"), int) and (keep is None or keep(r)):
                rows.append(r)
        except ValueError:
            pass
    return sorted(rows, key=lambda r: r["listened_at"])


_NEWEST = {}             # (file, uid) -> (the file's size and change time, the newest listen)


def newest_listen(uid=None, path=None):
    """The newest browser listen of one account, or None. The file is read again only when it has changed (22 Dec 2026,
    roadmap 69: Home read every listen there ever was on each load)."""
    path = Path(path or DATA)
    try:
        st = path.stat()
    except OSError:
        return None
    key, stamp = (str(path), uid), (st.st_size, st.st_mtime_ns)
    hit = _NEWEST.get(key)
    if not hit or hit[0] != stamp:
        rows = read_listens(path, uid)
        hit = _NEWEST[key] = (stamp, rows[-1] if rows else None)
    return dict(hit[1]) if hit[1] else None


def now_playing(uid=None, path=PLAYING):
    """The song an account's browser started last (Web Scrobbler's "playing now" ping, kept by listen_receiver.py):
    {title, artist, duration_ms, music_service, origin_url, at} or None. uid None = the owner. Not a play: the listen
    itself still arrives later in youtube-listens.jsonl."""
    try:
        from sonomill.core import users
        uid = uid or users.OWNER_UID
    except Exception:
        uid = uid or "u1"
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    r = d.get(uid) if isinstance(d, dict) else None
    if not isinstance(r, dict) or not r.get("title") or not isinstance(r.get("at"), (int, float)):
        return None
    return r


def library(db=NDB, uid=None):
    from sonomill.core import ndread   # 26 Nov 2026 (OPS-08): ndread's shared snapshot of `db` instead of an own copy
    con = ndread.connect(src=db, row_factory=None)
    try:
        # 21 Nov 2026 (listener isolation): only this user's own library (uid None = users.current())
        lib, lib_args = ndread.lib_sql("", uid, con)
        songs = con.execute("select id, title, artist, path from media_file where missing = 0 and" + lib, lib_args).fetchall()
    finally:
        con.close()
    by_vid, by_title = {}, defaultdict(list)
    for nid, title, artist, path in songs:
        v = stem(path)
        by_vid[v] = (nid, v)
        by_title[norm(title)].append((nid, v, norm(artist)))
    return by_vid, by_title


def _song_words(r):
    """The words of one listen's artist and title together, so 'A - B' split two ways is still one song."""
    return frozenset(norm("%s %s" % (r.get("artist") or "", r.get("title") or "")).split())


def chapter_videos(rows):
    """{video id} of chaptered videos: listens with one video id but two or more different songs (artist + title words).
    Web Scrobbler sends every chapter of a mix with the mix's link; one song uploaded once never gives two word sets
    (bracketed and noise words such as 'Official Video' are ignored, and so is where the 'artist - title' split fell)."""
    seen = defaultdict(set)
    for r in rows:
        m = VID.search(r.get("origin_url") or "")
        w = _song_words(r)
        if m and w:
            seen[m.group(1)].add(w)
    return {v for v, ws in seen.items() if len(ws) >= 2}


def _names_another(r, item):
    """A listen with a long library video's link that shares no word with its title or artist: one chapter of it, also when it is the
    only chapter heard so far (1 Jan 2027: it counted as a play of the whole mix)."""
    mine = _song_words(r)
    its = frozenset(norm("%s %s" % (item.get("rawartist") or "", item.get("raw") or "")).split())
    return bool(mine and its) and not mine & its


def match(rows, lib=None, idlib=None, chapters=None, uid=None):
    """20 Nov 2026 (docs/BACKLOG.md LST-03/LST-04): (1) the video id names a library file; (2) otherwise songid.py
    decides whether the listen is the same song as a library song, versions kept apart (a slowed upload is not the
    original). Clips under 60 s, videos of 10 min or more and non-music videos are dropped: neither a play nor a
    Discovery candidate. Falls back to match_legacy() if songid.py cannot load.
    30 Nov 2026 (chapters): a listen of a chaptered video (chapter_videos(); chapters= overrides) is matched by its chapter
    title, so a chapter of a mix file in the library is a play of that song, not of the whole mix. The mix's own 10-minute
    length is ignored for chapters. A chaptered video whose library file is a single song (under 10 min) keeps the old id match.
    uid: whose library the songs are looked up in (None = this run's user)."""
    by_vid, by_title = lib or library(uid=uid)
    try:
        from sonomill.tags import songid
        sl = idlib or songid.Library(songid.load_library(uid=uid))
    except Exception:
        return match_legacy(rows, (by_vid, by_title))
    chapters = chapter_videos(rows) if chapters is None else chapters
    mixes = {p["stem"]: p for p in sl.items if p.get("dur", 0) * 1000 >= songid.LONG_MS}   # library files of 10 min or more
    matched, unmatched = [], []
    for r in rows:
        vid = songid.video_id(r.get("origin_url"))
        hit = by_vid.get(vid) if vid else None
        chapter = bool(vid) and (vid in chapters or vid in mixes and _names_another(r, mixes[vid]))
        if hit and not (chapter and vid in mixes):
            matched.append((r["listened_at"], hit[1], "id"))
            continue
        q = r
        if chapter and (r.get("duration_ms") or 0) >= songid.LONG_MS:
            q = dict(r, duration_ms=None)      # the whole video's length, not the chapter's: says nothing about the song
        if songid.listen_kind(q)[0] != "music":
            continue
        m = sl.match(r["title"], r.get("artist") or "", None if chapter else vid, (q.get("duration_ms") or 0) / 1000.0)
        if m["how"] in ("same", "ambiguous"):
            matched.append((r["listened_at"], m["item"]["stem"], "title"))
        else:
            unmatched.append(r)
    return matched, unmatched


def match_legacy(rows, lib=None):
    """The matcher before 20 Nov 2026: video id, then an exact normalised title with agreeing artists."""
    by_vid, by_title = lib or library()
    matched, unmatched = [], []
    for r in rows:
        m = VID.search(r.get("origin_url") or "")
        hit = by_vid.get(m.group(1)) if m else None
        if hit:
            matched.append((r["listened_at"], hit[1], "id"))
            continue
        t, a = norm(r["title"]), norm(r.get("artist"))
        cands = [c for c in by_title.get(t, []) if a and (a in c[2] or c[2] in a)] if t else []
        if len({c[1] for c in cands}) == 1:
            matched.append((r["listened_at"], cands[0][1], "title"))
        else:
            unmatched.append(r)
    return matched, unmatched


def plays(now=None, data=DATA, uid=None):
    """[(time, song id)] of one user's matched browser listens (users.py uid; None = the owner)."""
    if not ENABLED:
        return []
    try:
        now = now if now is not None else datetime.now(timezone.utc).timestamp()
        from sonomill.core import users
        uid = uid or users.current()
        m, _u = match(read_listens(data, uid=uid), uid=uid)   # chapters: worked out from all of this user's listens
        # The receiver deduplicates identical ListenBrainz submissions, but normalize again here:
        # title fallback and repeated imports can otherwise count one listen twice for a song.
        out, seen = [], set()
        for t, vid, _how in m:
            key = (t, vid)
            if t <= now and key not in seen:
                seen.add(key)
                out.append((t, vid))
        return out
    except Exception:
        return []


def unmatched_plays(now=None, data=DATA, uid=None):
    """[(time, video id)] of one user's browser listens to songs that aren't in the library (24 Dec 2026, roadmap 79a: Discovery
    may start from them). A song inside a longer video has no video of its own and is left out. [] on any problem."""
    if not ENABLED:
        return []
    try:
        now = now if now is not None else datetime.now(timezone.utc).timestamp()
        from sonomill.core import users
        uid = uid or users.current()
        rows = read_listens(data, uid=uid)
        chapters = chapter_videos(rows)
        out = set()
        for r in match(rows, chapters=chapters, uid=uid)[1]:
            m = VID.search(r.get("origin_url") or "")
            if m and m.group(1) not in chapters and r["listened_at"] <= now:
                out.add((r["listened_at"], m.group(1)))
        return sorted(out)
    except Exception:
        return []


def candidates(unmatched, chapters=None):
    """Discovery candidates from unmatched listens. chapters: {video id} of chaptered videos (chapter_videos() of all
    listens; None = worked out from `unmatched`). 30 Nov 2026: each chapter of such a video is its own candidate, with
    no link (the link is the whole mix), so discovery.py searches for the song by name."""
    chapters = chapter_videos(unmatched) if chapters is None else chapters
    g = defaultdict(lambda: {"n": 0, "days": set(), "first": 0, "last": 0, "url": "", "artist": "", "title": ""})
    for r in unmatched:
        url = r.get("origin_url") or ""
        m = VID.search(url)
        # A video can arrive with slightly different title/artist strings across listens.
        # Keep that one YouTube identity in one candidate row; use text only when no id exists.
        chapter = bool(m) and m.group(1) in chapters
        if chapter:
            url = ""
        k = ("video", m.group(1)) if m and not chapter else ("text", norm(r.get("artist")), norm(r["title"]))
        if chapter:
            k = ("chapter", m.group(1), _song_words(r))
        if not m:   # 20 Nov 2026: one row per song identity (same words and version), not per spelling
            try:
                from sonomill.tags import songid
                q = songid.parse(r["title"], r.get("artist") or "")
                if q["title"]:
                    k = ("song", tuple(sorted(set(q["title"]) | set(q["artist"]))), q["key"])
            except Exception:
                pass
        e = g[k]
        e["n"] += 1
        e["mix"] = e.get("mix", True) and bool(r.get("mix"))
        e["days"].add(datetime.fromtimestamp(r["listened_at"], TT).date())
        e["first"] = min(e["first"] or r["listened_at"], r["listened_at"])
        e["last"] = max(e["last"], r["listened_at"])
        e["url"] = e["url"] or url
        e["artist"], e["title"] = e["artist"] or r.get("artist") or "", e["title"] or r["title"]
    out = [e for e in g.values() if e["n"] >= MIN_PLAYS or len(e["days"]) >= MIN_DAYS]
    # 23 Nov 2026 (Discovery v2, eng review R5): Web Scrobbler splits a video title at its first " - ", even inside brackets,
    # which gave artist "MONTAGEM FEARLESS (Ultra Slowed) X ISAGI YOICHI (Blue Lock manga" and title "anime edit)". When
    # either half has an unbalanced bracket, join the halves again and split with songid.split_title (no channel here, so
    # the artist may come back empty; discovery.py then takes it from the video's channel). Balanced rows are unchanged.
    # Play matching (match()) is not touched.
    try:
        from sonomill.tags import songid
        for e in out:
            if e["artist"] and not (songid.brackets_balanced(e["artist"]) and songid.brackets_balanced(e["title"])):
                e["artist"], e["title"] = songid.split_title(e["artist"] + " - " + e["title"], "")
    except Exception:
        pass
    return sorted(out, key=lambda e: (-e["n"], -len(e["days"]), -e["last"]))


def write_tsv(cands, path=OUT):
    d = lambda t: datetime.fromtimestamp(t, TT).strftime("%Y-%m-%d")
    lines = ["artist\ttitle\tplays\tdays\tfirst\tlast\turl\tfrom"] + [
        "%s\t%s\t%d\t%d\t%s\t%s\t%s\t%s" % (e["artist"].replace("\t", " "), e["title"].replace("\t", " "), e["n"], len(e["days"]), d(e["first"]), d(e["last"]), e["url"],
                                                "mix" if e.get("mix") else "browser")
        for e in cands]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(DATA))
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    rows = read_listens(a.data, uid=_users.current())   # this run's user only (multi-user slice 3)
    try:
        from sonomill.listening import mixsongs
        inside = mixsongs.candidates(uid=_users.current())
    except Exception:
        inside = []
    if not rows and not inside:
        print("ytlistens: no plays recorded yet (%s)" % a.data)
        if not a.no_write and Path(a.out).exists():      # 1 Jan 2027: the songs found before don't stay when the listens are gone
            write_tsv([], a.out)
        return 0
    ch = chapter_videos(rows)
    m, u = match(rows, chapters=ch)
    c = candidates(u + inside, ch)
    print("ytlistens: %d plays; %d matched to library songs (%d by video id, %d by title); %d unmatched; %d songs heard in mixes that aren't in the library; %d discovery candidates" % (
        len(rows), len(m), sum(1 for x in m if x[2] == "id"), sum(1 for x in m if x[2] == "title"), len(u), len(inside), len(c)))
    for e in c[:10]:
        print("  %dx over %d day(s): %s - %s" % (e["n"], len(e["days"]), e["artist"], e["title"]))
    if not a.no_write:
        write_tsv(c, a.out)
        print("written", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
