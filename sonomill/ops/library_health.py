r"""library_health.py - the library health report (roadmap 48f step 1, 18 Dec 2026). READ ONLY.

One list of what needs a look in the library, each item once, with the fix Sonomill suggests:

  copies     the same audio in two or more files under different keys (byte-identical audio; for MP3 the ID3 tags
             at the start and end are left out, so two copies with different tags still match). Sonomill's own
             layout keeps one song under one key in more than one folder (_store and the main folder): those are
             one song, never listed.
  same_song  two files that songid.py calls the same song (same core words, same version: slowed, sped up, remix,
             live... and lengths within 3 s), but with different audio. Never fixed by itself: listen first.
             Roadmap 55 step 1 (21 Dec 2026): each file's quality is listed ("FLAC, lossless", "MP3, 128 kbps"), and
             when one copy is clearly better (lossless against lossy, or a lossy bitrate at least half again higher
             and 64 kbps more) the item names it as "better" and says so, so a quality upgrade is easy to spot.
             Step 2 (22 Dec 2026): "Use the better copy" puts it in the other one's place with its history
             (sonomill/ops/better_copy.py); a pair swapped that way is no longer listed.
  broken     a file mutagen can't read or that has no length, and every song replaygain-scan.py marked silent or
             unreadable (digest's replaygain-bad.json), with its reason.
  no_cover   no picture in the file and no cover image (cover.jpg, folder.jpg, ...) in its folder.
  no_genre   no Genre tag.

Scope: the songs songkey.songs_for_vectors() lists (Sonomill's own folders first, then every other song in the
library, one path per key; _trials, _quarantine, Discovery Trial and _playlists are left out). Tag checks (cover,
genre, length) run only on the formats sonomill/tags/formats.py reads; other audio is still checked for copies.

Writes only digest\library-health.json and digest\library-health.md. Items listed in
digest\library-health-ignore.json ({"ids": [...]}) are left out of the counts and listed under "ignored_items", so
Library > Health (step 2, dashboard/panels/library_health.py) can show them and take them back.
Fixes (keep one copy, re-download, make a cover, tag the genre) come in step 3 and each asks first.

  python -m sonomill.ops.library_health            scan and write the report
  python -m sonomill.ops.library_health --print    also print the summary
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sonomill.core import songkey  # noqa: E402
from sonomill.tags import formats, ownership  # noqa: E402
from sonomill.core.durable import replace_retry  # noqa: E402

KINDS = ("copies", "same_song", "broken", "no_cover", "no_genre")
SIDECARS = ("cover.jpg", "cover.jpeg", "cover.png", "cover.webp", "folder.jpg", "folder.jpeg", "folder.png",
            "folder.webp", "front.jpg", "front.png", "albumart.jpg", "album.jpg")
LENGTH_TOLERANCE_S = 3.0
FIX = {
    "copies": "Keep one copy and move the others to the quarantine folder.",
    "same_song": "Listen to both and keep the one you want; nothing is changed for you.",
    "same_song_better": "One copy sounds better on paper. Listen to both; if it's the same recording, Use the better "
                        "copy puts it in the other one's place and keeps the plays, likes and playlists.",
    "redownload": "Download it again from YouTube; the song stays as it is until a good copy is in.",
    "replace": "Replace the file with a good copy.",
    "make_cover": "Find a cover on the Cover Art Archive, or let the cover step make one.",
    "find_cover": "Find a cover on the Cover Art Archive, or add a cover image to the file or its folder.",
    "tag_genre": "The genre tagger can fill it in.",
    "tag_genre_off": "The genre tagger can fill it in once Library > Overview lets Sonomill write into songs it didn't add.",
}


LOSSLESS = {".flac", ".wav", ".aiff", ".aif", ".alac"}
NAMES = {".mp3": "MP3", ".flac": "FLAC", ".ogg": "Ogg Vorbis", ".oga": "Ogg", ".opus": "Opus", ".m4a": "AAC",
         ".mp4": "AAC", ".aac": "AAC", ".wav": "WAV", ".aiff": "AIFF", ".aif": "AIFF", ".wma": "WMA", ".webm": "WebM"}


def quality(path, reader=None) -> dict:
    """{"fmt", "lossless", "kbps" (None when unknown), "label"} of one audio file (roadmap 55 step 1). An .m4a that
    holds Apple Lossless counts as lossless. reader: mutagen.File or a stand-in."""
    ext = Path(path).suffix.lower()
    q = {"fmt": NAMES.get(ext, ext.lstrip(".").upper() or "?"), "lossless": ext in LOSSLESS, "kbps": None}
    try:
        if reader is None:
            from mutagen import File as reader
        info = getattr(reader(str(path)), "info", None)
    except Exception:
        info = None
    if info is not None:
        br = int(getattr(info, "bitrate", 0) or 0)
        q["kbps"] = round(br / 1000) if br else None
        codec = str(getattr(info, "codec", "") or "").lower()
        if ext in (".m4a", ".mp4") and codec == "alac":
            q.update(fmt="ALAC", lossless=True)
    q["label"] = "%s, %s" % (q["fmt"], "lossless" if q["lossless"] else ("%d kbps" % q["kbps"] if q["kbps"] else "bitrate unknown"))
    return q


def better(a, b) -> int:
    """1 when quality a is clearly better than b, -1 when b is, 0 when neither is clearly better."""
    if a["lossless"] != b["lossless"]:
        return 1 if a["lossless"] else -1
    if a["lossless"] or not a["kbps"] or not b["kbps"]:
        return 0
    hi, lo = max(a["kbps"], b["kbps"]), min(a["kbps"], b["kbps"])
    if hi >= lo * 1.5 and hi - lo >= 64:
        return 1 if a["kbps"] > b["kbps"] else -1
    return 0


def best_of(quals) -> str | None:
    """The path whose quality is clearly better than every other one's, or None."""
    for path, q in quals.items():
        if all(better(q, o) == 1 for op, o in quals.items() if op != path):
            return path
    return None


def _broken_fix(key, path) -> str:
    """The fix "redownload" for a song Sonomill downloaded from YouTube (<YouTube id>.mp3), which the repair pass can
    fetch again by its id (sonomill/ops/redownload.py); "replace" for everything else, SoundCloud and Bandcamp too."""
    return "redownload" if bool(songkey.YOUTUBE_ID.match(str(key))) and Path(path).suffix.lower() == ".mp3" else "replace"


def _paths():
    import sonopaths
    return Path(sonopaths.LIB), Path(sonopaths.MAIN_DIR), Path(sonopaths.DIGEST), Path(sonopaths.NAV)


def audio_span(path):
    """(start, end) of the audio bytes in the file. For MP3 the ID3v2 tag at the start and an ID3v1 tag at the end are
    left out, so two copies of a song with different tags have the same span length. Reads only those few bytes."""
    p = Path(path)
    size = p.stat().st_size
    start, end = 0, size
    if p.suffix.lower() == ".mp3":
        with open(p, "rb") as f:
            head = f.read(10)
            if len(head) == 10 and head[:3] == b"ID3":
                start = 10 + ((head[6] << 21) | (head[7] << 14) | (head[8] << 7) | head[9]) + (10 if head[5] & 0x10 else 0)
            if size - start >= 128:
                f.seek(size - 128)
                if f.read(3) == b"TAG":
                    end = size - 128
    return min(start, end), end


def audio_digest(path, span=None, chunk=1 << 20):
    """Hash of the audio bytes (see audio_span)."""
    start, end = span or audio_span(path)
    h = hashlib.blake2b(digest_size=16)
    with open(path, "rb") as f:
        f.seek(start)
        left = end - start
        while left > 0:
            b = f.read(min(chunk, left))
            if not b:
                break
            h.update(b)
            left -= len(b)
    return h.hexdigest()


def _rel(p, lib):
    try:
        return Path(p).relative_to(lib).as_posix()
    except ValueError:
        return Path(p).as_posix()


def _folder_has_cover(folder, cache):
    if folder not in cache:
        try:
            names = {n.lower() for n in os.listdir(folder)}
        except OSError:
            names = set()
        cache[folder] = any(s in names for s in SIDECARS)
    return cache[folder]


def _load_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def scan(lib, main_dir, bad=None, ignore=(), songid=None, clock=time.time, reader=None, swapped=()) -> dict:
    """The report as a dict: {"at", "files", "counts", "ignored", "items": [...], "ignored_items": [...]}. bad is replaygain-bad.json's dict;
    ignore a collection of item ids; songid the songid module (None: imported, and same_song skipped if that fails);
    reader mutagen.File or a stand-in for the same_song items' quality (roadmap 55 step 1); swapped the
    {(song, better copy)} paths in lower case that better_copy.py already swapped (step 2)."""
    lib = Path(lib)
    songs = songkey.songs_for_vectors(main_dir, root=str(lib))
    may_write = ownership.writable_filter(lib)
    items = []

    # copies: group by the length of the audio bytes first (a few bytes read per file), hash only lengths shared
    by_size = defaultdict(list)
    for key, p in songs.items():
        try:
            span = audio_span(p)
        except OSError:
            continue
        if span[1] > span[0]:
            by_size[span[1] - span[0]].append((key, p, span))
    by_hash = defaultdict(list)
    for group in by_size.values():
        if len({k for k, _p, _s in group}) < 2:
            continue
        for key, p, span in group:
            try:
                by_hash[audio_digest(p, span)].append((key, p))
            except OSError:
                continue
    copy_of = {}
    for h, group in by_hash.items():
        keys = sorted({k for k, _ in group})
        if len(keys) < 2:
            continue
        paths = sorted({_rel(p, lib) for _, p in group})
        items.append({"kind": "copies", "id": "copies:" + h, "keys": keys, "paths": paths,
                      "detail": "%d files with the same audio" % len(paths), "fix": "copies", "fix_text": FIX["copies"]})
        for k in keys:
            copy_of[k] = h

    # per-file checks
    bad = bad or {}
    tagged, cover_cache = [], {}
    for key, p in songs.items():
        rel = _rel(p, lib)
        if key in bad:
            entry = bad[key] if isinstance(bad[key], dict) else {}
            fix = _broken_fix(key, p)
            items.append({"kind": "broken", "id": "broken:" + key, "keys": [key], "paths": [rel],
                          "detail": str(entry.get("reason") or "marked bad by the ReplayGain scan"),
                          "status": entry.get("status", ""), "fix": fix, "fix_text": FIX[fix]})
            continue
        if not formats.supported(p):
            continue
        seconds = formats.length(p)
        if seconds <= 0:
            fix = _broken_fix(key, p)
            items.append({"kind": "broken", "id": "broken:" + key, "keys": [key], "paths": [rel],
                          "detail": "can't be read, or has no length", "fix": fix, "fix_text": FIX[fix]})
            continue
        try:
            tags = formats.read(p)
        except Exception:
            tags = dict(formats.EMPTY)
        tagged.append((key, rel, tags, seconds))
        if not formats.has_cover(p) and not _folder_has_cover(str(Path(p).parent), cover_cache):
            fix = "make_cover" if ownership.is_sonomills(rel) else "find_cover"
            items.append({"kind": "no_cover", "id": "no_cover:" + key, "keys": [key], "paths": [rel],
                          "detail": "no picture in the file or its folder", "fix": fix, "fix_text": FIX[fix]})
        if not tags.get("genre"):
            fix = "tag_genre" if may_write(p) else "tag_genre_off"
            items.append({"kind": "no_genre", "id": "no_genre:" + key, "keys": [key], "paths": [rel],
                          "detail": "no Genre tag", "fix": fix, "fix_text": FIX[fix]})

    # same song, different audio (songid's rules; copies already listed are left out)
    if songid is None:
        try:
            from sonomill.tags import songid  # noqa: PLW0127
        except Exception:
            songid = None
    if songid is not None and tagged:
        rows = [(key, t.get("title") or Path(rel).stem, t.get("artist") or "", key, 0, i, secs)
                for i, (key, rel, t, secs) in enumerate(tagged)]
        L = songid.Library(rows)
        rel_of = {key: rel for key, rel, _t, _s in tagged}
        seen = set()
        for q in L.items:
            if q["id"] in seen or not q["title"]:
                continue
            group = [q]
            for s, p in L.candidates(q, near=songid.MATCH):
                if p is q or p["id"] in seen or p["key"] != q["key"]:
                    continue
                if abs((p["dur"] or 0) - (q["dur"] or 0)) > LENGTH_TOLERANCE_S:
                    continue
                if copy_of.get(p["id"]) and copy_of.get(p["id"]) == copy_of.get(q["id"]):
                    continue
                group.append(p)
            if len(group) < 2:
                continue
            seen.update(x["id"] for x in group)
            if swapped:                          # step 2: a song made from another one in this group needs no look
                here = {rel_of[x["id"]].lower() for x in group}
                group = [x for x in group if not any(a == rel_of[x["id"]].lower() and b in here for a, b in swapped)]
                if len(group) < 2:
                    continue
            keys = sorted(x["id"] for x in group)
            paths = sorted(rel_of[k] for k in keys)
            quals = {rel: quality(lib / rel, reader) for rel in paths}           # roadmap 55 step 1
            top = best_of(quals)
            it = {"kind": "same_song", "id": "same_song:" + "+".join(keys), "keys": keys, "paths": paths,
                  "detail": "%s: %d files" % (group[0]["raw"] or keys[0], len(keys)),
                  "quality": {rel: q["label"] for rel, q in quals.items()},
                  "fix": "same_song", "fix_text": FIX["same_song_better" if top else "same_song"]}
            if top:
                it["better"] = top
                it["detail"] += "; the %s copy is the better one (%s)" % (quals[top]["fmt"], quals[top]["label"].split(", ", 1)[-1])
            items.append(it)

    ignore = set(ignore or ())
    kept = [it for it in items if it["id"] not in ignore]
    order = {k: i for i, k in enumerate(KINDS)}
    kept.sort(key=lambda it: (order[it["kind"]], it["paths"][0].lower()))
    counts = {k: sum(1 for it in kept if it["kind"] == k) for k in KINDS}
    return {"at": int(clock()), "checks": CHECKS, "files": len(songs), "counts": counts, "ignored": len(items) - len(kept), "items": kept,
            "ignored_items": [it for it in items if it["id"] in ignore]}


# What a scan can put on an item. One more with every new kind of fix that only a fresh scan offers, so File check can say
# that an older report needs a new scan (22 Dec 2026, live test of beta 43). 2: a better copy, to swap in (roadmap 55).
CHECKS = 2
TITLES = {"copies": "Copies of the same audio", "same_song": "Same song in two files", "broken": "Broken files",
          "no_cover": "No cover", "no_genre": "No genre"}


def markdown(rep, limit=200) -> str:
    out = ["# Library health, %s" % time.strftime("%Y-%m-%d %H:%M", time.localtime(rep["at"])), "",
           "%d songs checked. %s. Ignored: %d." % (rep["files"], ", ".join(
               "%s %d" % (TITLES[k].lower(), rep["counts"][k]) for k in KINDS), rep["ignored"]), "",
           "Read only: nothing in the library, its tags or Navidrome was changed.", ""]
    for k in KINDS:
        part = [it for it in rep["items"] if it["kind"] == k]
        if not part:
            continue
        out += ["## %s (%d)" % (TITLES[k], len(part)), ""]
        for it in part[:limit]:
            out.append("- %s: %s. %s" % (" + ".join(it["paths"]), it["detail"], it["fix_text"]))
        if len(part) > limit:
            out.append("- and %d more in library-health.json" % (len(part) - limit))
        out.append("")
    return "\n".join(out)


def save(rep, digest) -> str:
    """Write the report (library-health.json and .md). -> the .md text."""
    digest = Path(digest)
    digest.mkdir(parents=True, exist_ok=True)
    tmp = digest / "library-health.json.tmp"
    tmp.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    replace_retry(tmp, digest / "library-health.json")
    md = markdown(rep)
    (digest / "library-health.md").write_text(md, encoding="utf-8")
    return md


def run() -> tuple:
    """Scan this server's library and save the report. -> (report, .md text)"""
    lib, main_dir, digest, nav = _paths()
    bad = _load_json(nav / "replaygain-bad.json", {})
    ignore = _load_json(digest / "library-health-ignore.json", {}).get("ids", [])
    from sonomill.ops import better_copy
    rep = scan(lib, main_dir, bad=bad if isinstance(bad, dict) else {}, ignore=ignore,
               swapped=better_copy.swapped_pairs(digest))
    return rep, save(rep, digest)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--print", action="store_true", help="print the summary too")
    a = ap.parse_args(argv)
    _rep, md = run()
    if a.print:
        print("\n".join(md.splitlines()[:3]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
