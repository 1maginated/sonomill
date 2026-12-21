r"""library_health.py - the library health report (roadmap 48f step 1, 18 Dec 2026). READ ONLY.

One list of what needs a look in the library, each item once, with the fix Sonomill suggests:

  copies     the same audio in two or more files under different keys (byte-identical audio; for MP3 the ID3 tags
             at the start and end are left out, so two copies with different tags still match). Sonomill's own
             layout keeps one song under one key in more than one folder (_store and the main folder): those are
             one song, never listed.
  same_song  two files that songid.py calls the same song (same core words, same version: slowed, sped up, remix,
             live... and lengths within 3 s), but with different audio. Never fixed by itself: listen first.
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

import songkey  # noqa: E402
from sonomill.tags import formats, ownership  # noqa: E402

KINDS = ("copies", "same_song", "broken", "no_cover", "no_genre")
SIDECARS = ("cover.jpg", "cover.jpeg", "cover.png", "cover.webp", "folder.jpg", "folder.jpeg", "folder.png",
            "folder.webp", "front.jpg", "front.png", "albumart.jpg", "album.jpg")
LENGTH_TOLERANCE_S = 3.0
FIX = {
    "copies": "Keep one copy and move the others to the quarantine folder.",
    "same_song": "Listen to both and keep the one you want; nothing is changed for you.",
    "redownload": "Download it again from YouTube; the song stays as it is until a good copy is in.",
    "replace": "Replace the file with a good copy.",
    "make_cover": "Find a cover on the Cover Art Archive, or let the cover step make one.",
    "find_cover": "Find a cover on the Cover Art Archive, or add a cover image to the file or its folder.",
    "tag_genre": "The genre tagger can fill it in.",
    "tag_genre_off": "The genre tagger can fill it in once Library > Tagging lets Sonomill write into songs it didn't add.",
}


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


def scan(lib, main_dir, bad=None, ignore=(), songid=None, clock=time.time) -> dict:
    """The report as a dict: {"at", "files", "counts", "ignored", "items": [...], "ignored_items": [...]}. bad is replaygain-bad.json's dict;
    ignore a collection of item ids; songid the songid module (None: imported, and same_song skipped if that fails)."""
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
            import songid as songid  # noqa: PLW0127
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
            keys = sorted(x["id"] for x in group)
            seen.update(keys)
            items.append({"kind": "same_song", "id": "same_song:" + "+".join(keys), "keys": keys,
                          "paths": sorted(rel_of[k] for k in keys),
                          "detail": "%s: %d files" % (group[0]["raw"] or keys[0], len(keys)),
                          "fix": "same_song", "fix_text": FIX["same_song"]})

    ignore = set(ignore or ())
    kept = [it for it in items if it["id"] not in ignore]
    order = {k: i for i, k in enumerate(KINDS)}
    kept.sort(key=lambda it: (order[it["kind"]], it["paths"][0].lower()))
    counts = {k: sum(1 for it in kept if it["kind"] == k) for k in KINDS}
    return {"at": int(clock()), "files": len(songs), "counts": counts, "ignored": len(items) - len(kept), "items": kept,
            "ignored_items": [it for it in items if it["id"] in ignore]}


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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--print", action="store_true", help="print the summary too")
    a = ap.parse_args(argv)
    lib, main_dir, digest, nav = _paths()
    bad = _load_json(nav / "replaygain-bad.json", {})
    ignore = _load_json(digest / "library-health-ignore.json", {}).get("ids", [])
    rep = scan(lib, main_dir, bad=bad if isinstance(bad, dict) else {}, ignore=ignore)
    digest.mkdir(parents=True, exist_ok=True)
    tmp = digest / "library-health.json.tmp"
    tmp.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, digest / "library-health.json")
    md = markdown(rep)
    (digest / "library-health.md").write_text(md, encoding="utf-8")
    if a.print:
        print("\n".join(md.splitlines()[:3]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
