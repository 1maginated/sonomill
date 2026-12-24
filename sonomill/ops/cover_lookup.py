r"""cover_lookup.py - "Find a cover" on Library > File check (roadmap 48f step 3b part 3, 20 Dec 2026).

A song on the "No cover" list has no picture in the file and none in its folder. Find a cover looks for the cover of
the record the song came out on, the way beets' fetchart and MusicBrainz Picard do: the song's own Title and Artist
tags go to MusicBrainz (extsources.mb_match, the strict match the source downloads already use: title and artist agree
after folding, length within 7 s, score 90+), and the release it names is looked up on the Cover Art Archive
(front-500, then the release group's front). Nothing in the library changes during the look; the picture found is
kept as a candidate, square and JPEG, and the page shows it.

"Use this cover" asks first, then writes the picture into the song file (MP3, FLAC and M4A; Ogg and Opus files are
left alone, as they are everywhere else in Sonomill). Songs Sonomill didn't add need Library > Overview's switch
"Write tags into songs Sonomill didn't add" (sonomill/tags/ownership.py), as for every write into the person's files.
Each write is recorded, and Undo takes the picture out again while the file still carries exactly the picture written.

    key_of(item_key)              the candidate's file stem for a song key (a hash, never the key itself)
    look(key, rel, lib, digest)   the look itself (MusicBrainz, then the Cover Art Archive). -> the saved state
    state(digest, key)            {"status": looking | found | none | error, "why", "source", "release_title", "px"}
    states(digest)                every saved state, by song key
    preview(digest, key, side)    a small JPEG of a found candidate, for the page (data URI), or ""
    use(key, rel, lib, digest)    writes the found candidate into the file. -> the record (with its run id)
    undo(run, lib, digest)        takes that picture out again
    recent(digest, limit)         the latest writes, newest first (a batch is one row)

Many at once (roadmap 48h, 22 Dec 2026), for a library someone brings along with whole albums missing their art:

    look_many(items, ...)         look() for a list of songs. The songs of one album in one folder share the first cover found
                                  for that album, so an album takes one look and all its songs get the same picture
    use_many(items, ...)          use() for every song with a found candidate, recorded as one batch
    undo(batch, ...)              takes out every picture of a batch that is still the one written

Files: <digest>\cover-candidates\<hash>.json and .jpg (the hash is key_of(key)), and applied.json (the writes, for
Undo). Standard library, plus Pillow for the square JPEG and mutagen for the write, as elsewhere.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import time
from pathlib import Path

import sonomill.tags  # noqa: F401  (puts the app folder on the import path)
from sonomill.core.durable import replace_retry

FOLDER = "cover-candidates"
APPLIED = "applied.json"
WRITABLE = (".mp3", ".flac", ".m4a")
MIN_PX = 300                    # a smaller picture isn't worth putting in (extsources.SMALL_COVER is the same idea)
KEEP_APPLIED = 50               # writes kept for Undo; a batch counts as one
LOOK_AGAIN_S = 30 * 86400       # a look that found nothing isn't repeated by Find covers for a month
CAA = "https://coverartarchive.org"


def _ext():
    from sonomill.fetch import extsources
    return extsources


def _formats():
    from sonomill.tags import formats
    return formats


def folder(digest) -> Path:
    return Path(digest) / FOLDER


def key_of(key) -> str:
    return hashlib.sha1(str(key).encode("utf-8")).hexdigest()[:20]


def _files(digest, key):
    h = key_of(key)
    f = folder(digest)
    return f / (h + ".json"), f / (h + ".jpg")


def _write_json(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    replace_retry(tmp, path)


def _read_json(path: Path, default):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    return d if isinstance(d, type(default)) else default


def can_write(rel) -> bool:
    return Path(str(rel or "")).suffix.lower() in WRITABLE


def song_path(lib, rel):
    """The song's real path inside the library folder, or None when rel would leave it."""
    from sonomill.core import safepath
    p = safepath.inside(lib, str(rel or "").replace("\\", "/"))
    return Path(p) if p and Path(p).is_file() else None


def state(digest, key) -> dict:
    j, _ = _files(digest, key)
    d = _read_json(j, {})
    return d if d.get("key") == key else {}


def states(digest) -> dict:
    out = {}
    try:
        names = sorted(os.listdir(folder(digest)))
    except OSError:
        return out
    for n in names:
        if n.endswith(".json") and n != APPLIED:
            d = _read_json(folder(digest) / n, {})
            if isinstance(d.get("key"), str) and d.get("status"):
                out[d["key"]] = {k: d.get(k) for k in ("status", "why", "source", "release_title", "px", "at", "sha1")}
    return out


def mark_looking(key, rel, digest, clock=time.time) -> None:
    j, _ = _files(digest, key)
    _write_json(j, {"key": key, "rel": rel, "status": "looking", "at": int(clock())})


def _save(digest, key, rel, doc, jpeg=None, clock=time.time) -> dict:
    j, img = _files(digest, key)
    if jpeg:
        img.parent.mkdir(parents=True, exist_ok=True)
        tmp = img.with_name(img.name + ".tmp")
        tmp.write_bytes(jpeg)
        replace_retry(tmp, img)
        doc["sha1"] = hashlib.sha1(jpeg).hexdigest()
    else:
        try:
            img.unlink()
        except OSError:
            pass
    doc.update(key=key, rel=rel, at=int(clock()))
    _write_json(j, doc)
    return doc


def _tags(path: Path):
    fm = _formats()
    try:
        t = fm.read(path)
    except Exception:
        t = {}
    return (t.get("title") or "").strip(), (t.get("artist") or "").strip(), fm.length(path)


def _caa_urls(match):
    rel, grp = match.get("release"), match.get("release_group")
    urls = []
    if rel:
        urls += ["%s/release/%s/front-500" % (CAA, rel), "%s/release/%s/front" % (CAA, rel)]
    if grp:
        urls += ["%s/release-group/%s/front-500" % (CAA, grp)]
    return urls


def look(key, rel, lib, digest, cfg=None, clock=time.time) -> dict:
    """Look the song up and keep what was found. Reads the song's tags only; the library is not changed. -> the saved
    state: found (with px, release_title), none (with why) or error (MusicBrainz or the Cover Art Archive didn't answer)."""
    ext = _ext()
    path = song_path(lib, rel)
    if path is None:
        return _save(digest, key, rel, {"status": "none", "why": "The file is no longer in the library."}, clock=clock)
    title, artist, seconds = _tags(path)
    if not title or not artist:
        return _save(digest, key, rel, {"status": "none", "why": "The song has no Title or Artist tag to look up."},
                     clock=clock)
    cfg = cfg if cfg is not None else ext.settings()
    m = ext.mb_match(title, artist, seconds or None, cfg)
    if m.get("status") == "error":
        return _save(digest, key, rel, {"status": "error", "why": "MusicBrainz didn't answer. Try again later."},
                     clock=clock)
    if m.get("status") != "matched":
        return _save(digest, key, rel, {"status": "none", "why": "MusicBrainz has no release that matches %s by %s "
                                        "closely enough." % (title, artist)}, clock=clock)
    tried, failed = 0, 0
    for url in _caa_urls(m):
        tried += 1
        try:
            data = ext._http_bytes(url)
        except Exception as e:
            # 404 = no picture there; anything else counts as the archive not answering
            if getattr(e, "code", None) != 404:
                failed += 1
            continue
        try:
            jpeg, px = ext.square_jpeg(data)
        except Exception:
            continue
        if px < MIN_PX:
            continue
        return _save(digest, key, rel, {"status": "found", "source": "Cover Art Archive", "url": url, "px": px,
                                        "release": m.get("release"), "release_group": m.get("release_group"),
                                        "release_title": m.get("release_title") or ""}, jpeg, clock=clock)
    if tried and failed == tried:
        return _save(digest, key, rel, {"status": "error", "why": "The Cover Art Archive didn't answer. Try again later."},
                     clock=clock)
    return _save(digest, key, rel, {"status": "none", "why": "%s is on MusicBrainz, but the Cover Art Archive has no "
                                    "picture for it." % (m.get("release_title") or "The release")}, clock=clock)


def _album_of(path: Path, rel):
    """(folder, album tag) for a song that names its album, else None: only those songs share a cover."""
    try:
        album = (_formats().read_names(path).get("album") or "").strip()
    except Exception:
        album = ""
    return (str(Path(str(rel).replace("\\", "/")).parent).lower(), album.lower()) if album else None


def _same_title(a, b) -> bool:
    fold = lambda s: "".join(ch for ch in str(s or "").lower() if ch.isalnum())   # noqa: E731
    return bool(fold(a)) and fold(a) == fold(b)


def look_many(items, lib, digest, step=None, stop=None, cfg=None, clock=time.time, look_one=None) -> dict:
    """look() for [(key, rel)], skipping what is already found and what was looked up in vain lately. When the release found has
    the album's own name, the album's other songs in the same folder get that cover without a look of their own.
    step(done, found) after each song; stop() -> True ends it early. -> {"looked", "found", "shared", "none", "errors"}"""
    look_one = look_one or look
    out = {"looked": 0, "found": 0, "shared": 0, "none": 0, "errors": 0}
    albums = {}
    for n, (key, rel) in enumerate(items):
        if stop and stop():
            break
        st = state(digest, key)
        path = song_path(lib, rel)
        album = _album_of(path, rel) if path else None
        if st.get("status") == "found" and candidate(digest, key)[1]:
            pass
        elif album in albums:
            donor, jpeg = albums[album]
            st = _save(digest, key, rel, {k: donor.get(k) for k in ("status", "source", "url", "px", "release", "release_group",
                                                                    "release_title")}, jpeg, clock=clock)
            out["shared"] += 1
        elif st.get("status") == "none" and clock() - float(st.get("at") or 0) < LOOK_AGAIN_S:
            out["none"] += 1
        else:
            st = look_one(key, rel, lib, digest, cfg=cfg, clock=clock)
            out["looked"] += 1
            out["none"] += st.get("status") == "none"
            out["errors"] += st.get("status") == "error"
        if st.get("status") == "found":
            out["found"] += 1
            if album and album not in albums and _same_title(st.get("release_title"), album[1]):
                donor, jpeg = candidate(digest, key)
                if jpeg:
                    albums[album] = (donor, jpeg)
        if step:
            step(n + 1, out["found"])
    return out


def candidate(digest, key):
    """(state, jpeg bytes) of a found candidate, or (state, None)."""
    st = state(digest, key)
    if st.get("status") != "found":
        return st, None
    _, img = _files(digest, key)
    try:
        data = img.read_bytes()
    except OSError:
        return st, None
    if hashlib.sha1(data).hexdigest() != st.get("sha1"):
        return st, None
    return st, data


def preview(digest, key, side=160) -> str:
    _st, data = candidate(digest, key)
    if not data:
        return ""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data)).convert("RGB")
        im.thumbnail((side, side))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=80)
        data = out.getvalue()
    except Exception:
        pass
    return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")


# ------------------------------------------------------------------------------------------------ write and undo
def _picture(path: Path):
    """The bytes of the file's front picture, or None."""
    ext = path.suffix.lower()
    import mutagen
    if ext == ".mp3":
        from mutagen.id3 import ID3, ID3NoHeaderError
        try:
            pics = ID3(str(path)).getall("APIC")
        except ID3NoHeaderError:
            return None
        return bytes(pics[0].data) if pics else None
    f = mutagen.File(str(path))
    if f is None:
        return None
    if ext == ".flac":
        return bytes(f.pictures[0].data) if f.pictures else None
    if ext == ".m4a":
        covr = (f.tags or {}).get("covr") or []
        return bytes(covr[0]) if covr else None
    return None


def _remove_picture(path: Path) -> None:
    ext = path.suffix.lower()
    import mutagen
    if ext == ".mp3":
        from mutagen.id3 import ID3
        t = ID3(str(path))
        t.delall("APIC")
        t.save(str(path), v2_version=4)
        return
    f = mutagen.File(str(path))
    if ext == ".flac":
        f.clear_pictures()
    elif ext == ".m4a" and f.tags is not None and "covr" in f.tags:
        del f.tags["covr"]
    f.save()


def applied(digest) -> list:
    d = _read_json(folder(digest) / APPLIED, {})
    runs = d.get("runs") if isinstance(d.get("runs"), list) else []
    return [r for r in runs if isinstance(r, dict) and r.get("run")]


def _groups(runs) -> dict:
    """{batch id or run id: [records]}, in the order written."""
    out = {}
    for r in runs:
        out.setdefault(r.get("batch") or r["run"], []).append(r)
    return out


def recent(digest, limit=10) -> list:
    out = []
    for gid, rows in _groups(applied(digest)).items():
        first = rows[0]
        row = {k: first.get(k) for k in ("run", "key", "rel", "release_title", "at", "undone")}
        if first.get("batch"):
            row.update(run=gid, songs=len(rows), undone=all(r.get("undone") for r in rows))
        out.append(row)
    return sorted(out, key=lambda r: r.get("at") or 0, reverse=True)[:limit]


def use(key, rel, lib, digest, write=None, has_cover=None, clock=time.time, batch=None) -> dict:
    """Write the found candidate into the song. Raises ValueError with a sentence for the page when it can't.
    The ownership switch is the panel's check (it asks the person); this checks the file itself."""
    if not can_write(rel):
        raise ValueError("Sonomill can put a picture into MP3, FLAC and M4A files. Add one to this file by hand.")
    path = song_path(lib, rel)
    if path is None:
        raise ValueError("The file is no longer in the library. Scan again.")
    st, data = candidate(digest, key)
    if not data:
        raise ValueError("There's no cover found for this song yet. Find a cover first.")
    has_cover = has_cover or _formats().has_cover
    if has_cover(path):
        raise ValueError("This song has a picture now, so it was left as it is. Scan again to update the list.")
    (write or _ext().embed_cover)(str(path), data)
    run = "cover-%s-%s" % (time.strftime("%Y%m%d-%H%M%S", time.localtime(clock())), key_of(key)[:6])
    rec = {"run": run, "key": key, "rel": rel, "sha1": st.get("sha1"), "release_title": st.get("release_title") or "",
           "at": int(clock())}
    if batch:
        rec["batch"] = batch
    groups = _groups([r for r in applied(digest) if r.get("run") != run] + [rec])
    _write_json(folder(digest) / APPLIED, {"runs": [r for g in list(groups)[-KEEP_APPLIED:] for r in groups[g]]})
    _save(digest, key, rel, dict(st, status="used", run=run), data, clock=clock)
    return rec


def use_many(items, lib, digest, step=None, clock=time.time, use_one=None) -> dict:
    """use() for every (key, rel) with a found candidate, as one batch. A song that can't take it is skipped with its reason.
    -> {"batch", "used": [key], "skipped": [(rel, why)]}"""
    batch = "covers-" + time.strftime("%Y%m%d-%H%M%S", time.localtime(clock()))
    out = {"batch": batch, "used": [], "skipped": []}
    for n, (key, rel) in enumerate(items):
        try:
            (use_one or use)(key, rel, lib, digest, clock=clock, batch=batch)
            out["used"].append(key)
        except Exception as e:
            out["skipped"].append((rel, str(e) if isinstance(e, ValueError) else type(e).__name__))
        if step:
            step(n + 1, len(out["used"]))
    return out


def undo(run, lib, digest, read=None, remove=None, clock=time.time) -> dict:
    """Take the picture written by `run` out of the file, if the file still carries exactly that picture. A batch id does that for
    each of its songs. -> {"ok", "run", "rel"}, and for a batch {"ok", "run", "songs", "left"}."""
    runs = applied(digest)
    batch = [r for r in runs if r.get("batch") == run]
    if batch:
        todo, left = [r for r in batch if not r.get("undone")], 0
        if not todo:
            raise ValueError("Those covers were already taken out.")
        for r in todo:
            try:
                undo(r["run"], lib, digest, read=read, remove=remove, clock=clock)
            except Exception:                          # changed or gone since: that one stays as it is
                left += 1
        return {"ok": True, "run": run, "songs": len(todo) - left, "left": left}
    rec = next((r for r in runs if r.get("run") == run), None)
    if not rec:
        raise ValueError("That cover isn't on record.")
    if rec.get("undone"):
        raise ValueError("That cover was already taken out.")
    path = song_path(lib, rec.get("rel"))
    if path is None:
        raise ValueError("The file is no longer in the library, so there's nothing to undo.")
    pic = (read or _picture)(path)
    if not pic or hashlib.sha1(pic).hexdigest() != rec.get("sha1"):
        raise ValueError("The song's picture has changed since, so it was left as it is.")
    (remove or _remove_picture)(path)
    rec["undone"] = int(clock())
    _write_json(folder(digest) / APPLIED, {"runs": runs})
    st = state(digest, rec["key"])
    if st.get("status") == "used":
        st["status"] = "found"
        st.pop("run", None)
        _write_json(_files(digest, rec["key"])[0], st)
    return {"ok": True, "run": run, "rel": rec.get("rel")}


def main(argv=None) -> int:
    """python -m sonomill.ops.cover_lookup <library-relative path>  (looks one song up and prints what it found)"""
    import argparse
    import sonopaths
    ap = argparse.ArgumentParser(description=main.__doc__)
    ap.add_argument("rel")
    a = ap.parse_args(argv)
    key = Path(a.rel).stem
    print(json.dumps(look(key, a.rel, sonopaths.LIB, sonopaths.DIGEST), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
