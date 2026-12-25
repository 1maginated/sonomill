r"""better_copy.py - put a better copy of a song in its place, history kept (roadmap 55 step 2, 22 Dec 2026).

Library > Health names the better copy of a "Same song in two files" item (library_health.best_of). "Use the better
copy" does this for every other file of the item:

  1. makes a new file from the better copy, outside the library:
       * a song Sonomill added (an .mp3 in its own folders) stays an MP3 under its own name, since its lists, covers and
         listener libraries all go by that name: an MP3 is copied, anything else becomes a 320 kbps MP3
       * any other song takes the better copy's format: a lossy file is copied, a lossless one is copied (FLAC) or
         turned into FLAC without loss (ALAC, WAV, AIFF)
  2. gives it all of the old file's tags and its cover (sonomill/tags/copytags.py)
  3. pins the old file's song key to the new name when the extension changes (songkey.pin), so Sonomill's plays, tags,
     mixes and collections follow
  4. moves the old file to <music>\duplicates-quarantine\<run>\ and puts the new one in its place
  5. points playlist files in the library that name the old path at the new one (sonomill/ops/list_paths.py)
  6. brings the listeners' own libraries and shared collections that hold the song along, right away
     (accounts/library.py follow); without this they kept the old file until the next library sync

The better copy itself is never moved or changed, so an album stays whole. Navidrome keeps the song's plays, stars,
ratings and playlist places: the same path, or a file that went missing and a new one with the same tags, which its
scanner treats as a move (checked on Navidrome 0.65 with MP3 to FLAC and back, 22 Dec 2026).

Each swap writes the same kind of record as health_fix (digest\health-fixes\<run>.json, "kind": "better"), so Recent
fixes lists it and Undo works: the new file goes to the quarantine and the old one comes back. The health scan leaves
out a pair that was already swapped (swapped_pairs). sonomill/ops/better_night.py does the same by itself at night, when the
owner switched that on.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

from sonomill.core import durable
from sonomill.core import songkey
from sonomill.ops import health_fix as HF
from sonomill.ops import library_health as LH
from sonomill.ops import list_paths
from sonomill.tags import copytags, formats, ownership

KIND = "better"
UNDONE = "better-copies-undone.json"
CONVERT_TIMEOUT_S = 900
LENGTH_SLACK_S = 1.0          # the new file against the better copy it was made from
NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def stays_mp3(rel) -> bool:
    """A song Sonomill added and kept as <key>.mp3."""
    return ownership.is_sonomills(rel) and Path(rel).suffix.lower() == ".mp3"


def target_ext(rel, better) -> str:
    """The extension the song at rel gets when `better` takes its place. Raises ValueError with a sentence."""
    if stays_mp3(rel):
        return ".mp3"
    if LH.quality(better)["lossless"]:
        return ".flac"
    ext = Path(better).suffix.lower()
    if not formats.kind(better):
        raise ValueError("Sonomill can't put a %s file in a song's place yet." % ext.lstrip(".").upper())
    return ext


def _same_key_files(rel, lib) -> list:
    """rel, and the same Sonomill song in its other store (_store and the main folder can both hold <key>.mp3)."""
    out = [rel]
    if stays_mp3(rel):
        import sonopaths
        name = rel.replace("\\", "/").rsplit("/", 1)[-1]
        for folder in (str(sonopaths.MAIN_NAME), "_store"):
            other = folder + "/" + name
            if other.lower() != rel.lower() and (Path(lib) / other).is_file():
                out.append(other)
    return out


def plan(item, lib) -> dict:
    """{"better": rel, "label": its quality, "swaps": [{"old", "new", "label"}]} for a same_song item with a better
    copy. Raises ValueError (a sentence for the page) when it can't be done."""
    lib = Path(lib)
    if not isinstance(item, dict) or item.get("kind") != "same_song" or not item.get("better"):
        raise ValueError("This item has no copy that is clearly better.")
    top = item["better"]
    src = HF._inside(lib, top)
    if src is None or not src.is_file():
        raise ValueError("The better copy is no longer at %s. Scan again." % top)
    q = LH.quality(src)
    swaps = []
    for rel in item.get("paths") or []:
        if rel == top:
            continue
        old = HF._inside(lib, rel)
        if old is None or not old.is_file():
            raise ValueError("%s is no longer in the library. Scan again." % rel)
        if LH.better(q, LH.quality(old)) != 1:
            raise ValueError("%s is no longer clearly better than %s. Scan again." % (top, rel))
        if abs(formats.length(old) - formats.length(src)) > LH.LENGTH_TOLERANCE_S:
            raise ValueError("%s and %s are no longer the same length. Scan again." % (top, rel))
        if not formats.kind(old):
            raise ValueError("Sonomill can't read the tags of %s yet, so its history can't move." % rel)
        ext = target_ext(rel, src)
        for r in _same_key_files(rel, lib):
            new = r if Path(r).suffix.lower() == ext else str(Path(r).with_suffix(ext)).replace("\\", "/")
            if new != r and HF._inside(lib, new).exists():
                raise ValueError("%s is already there, so the better copy can't take the place of %s." % (new, r))
            swaps.append({"old": r, "new": new})
    if not swaps:
        raise ValueError("This item has no other copy to replace.")
    for s in swaps:
        s["label"] = "MP3, 320 kbps" if stays_mp3(s["old"]) and src.suffix.lower() != ".mp3" else \
            ("FLAC, lossless" if q["lossless"] else q["label"])
    return {"better": top, "label": q["label"], "swaps": swaps}


def _ffmpeg() -> str:
    from sonomill.audio import replaygain_scan as rg
    exe = shutil.which(str(rg.FFMPEG)) or (str(rg.FFMPEG) if Path(str(rg.FFMPEG)).exists() else "")
    if not exe:
        raise ValueError("ffmpeg isn't installed, so the better copy can't be converted.")
    return exe


def convert(src, dst) -> None:
    """dst (.mp3 at 320 kbps, or .flac) from src's audio alone."""
    codec = ["-c:a", "libmp3lame", "-b:a", "320k", "-ac", "2"] if Path(dst).suffix.lower() == ".mp3" else ["-c:a", "flac"]
    r = subprocess.run([_ffmpeg(), "-nostdin", "-hide_banner", "-v", "error", "-y", "-i", str(src), "-map", "0:a:0",
                        "-map_metadata", "-1", "-map_chapters", "-1"] + codec + [str(dst)],
                       capture_output=True, text=True, errors="replace", timeout=CONVERT_TIMEOUT_S, creationflags=NO_WIN)
    if r.returncode != 0:
        raise ValueError("The better copy couldn't be converted (%s)." % ((r.stderr or "").strip()[-160:] or "ffmpeg failed"))


def make(src, old, dst, converter=convert) -> None:
    """The new file at dst: src's audio in dst's format, old's tags and pictures."""
    if Path(src).suffix.lower() == Path(dst).suffix.lower():
        shutil.copyfile(str(src), str(dst))
    else:
        converter(src, dst)
    copytags.copy_all(old, dst)
    want, got = formats.length(src), formats.length(dst)
    if got <= 0 or abs(want - got) > LENGTH_SLACK_S:
        raise ValueError("The new file didn't come out right (%.1f s instead of %.1f s), so nothing was changed." % (got, want))


def _forget_loudness(keys) -> None:
    """The next nightly ReplayGain pass measures these songs again. Best effort: a miss only leaves the old gain."""
    try:
        from sonomill.audio import replaygain_scan as rg
        cache = rg.load_cache()
        if [cache.pop(k) for k in keys if k in cache]:
            rg.save_cache(cache)
    except Exception:
        pass


def _busy() -> bool:
    try:
        from sonomill.audio import replaygain_scan as rg
        return bool(rg.busy())
    except Exception:
        return False


def _put(new_file, old_abs, old_to, new_abs, move) -> None:
    """The old file out, then the new one in; the old one comes back when the second step fails."""
    old_to.parent.mkdir(parents=True, exist_ok=True)
    move(str(old_abs), str(old_to))
    try:
        move(str(new_file), str(new_abs))
    except OSError:
        move(str(old_to), str(old_abs))
        raise


def swap(item, lib, music, digest, move=durable.move_into_place, converter=convert, clock=time.time, busy=_busy,
         night=None) -> dict:
    """Put the better copy in the place of the item's other files. -> {"ok", "swapped", "run", "message"}. Every new file
    is made before the first one moves, and a move that fails puts back what already moved. Raises ValueError with a
    sentence for the page. night: the name of the nightly run that does this by itself (better_night.py), kept on the record."""
    lib, music, digest = Path(lib), Path(music), Path(digest)
    p = plan(item, lib)
    if busy():
        raise ValueError("A nightly job is writing tags right now. Try again in a while.")
    src = HF._inside(lib, p["better"])
    run, record_file = HF.new_run(digest, clock)
    root = music / HF.QUAR_NAME / run
    staging = root / ".new"
    staging.mkdir(parents=True, exist_ok=True)
    try:
        if shutil.disk_usage(str(music)).free < src.stat().st_size * (len(p["swaps"]) + 1) + (200 << 20):
            raise ValueError("There isn't enough free disk space for the new copy.")
        for i, s in enumerate(p["swaps"]):
            s["file"] = staging / ("%d%s" % (i, Path(s["new"]).suffix.lower()))
            try:
                make(src, HF._inside(lib, s["old"]), s["file"], converter)
            except (OSError, subprocess.SubprocessError) as e:
                raise ValueError("The new copy couldn't be made (%s), so nothing was changed." % (getattr(e, "strerror", None) or type(e).__name__))
        record = {"run": run, "at": int(clock()), "kind": KIND, "item": item.get("id"), "kept": p["better"],
                  "status": "done", "swaps": [], "moves": []}
        if night:
            record.update(night=night, title=item.get("title") or "", artist=item.get("artist") or "")
        done, keys = [], []
        try:
            for s in p["swaps"]:
                old_abs, new_abs = HF._inside(lib, s["old"]), HF._inside(lib, s["new"])
                keys.append(songkey.of(s["old"], str(lib)))
                if s["new"] != s["old"]:
                    songkey.pin({s["old"]: s["new"]}, str(lib))
                try:
                    _put(s["file"], old_abs, root / s["old"], new_abs, move)
                except OSError:
                    if s["new"] != s["old"]:
                        songkey.pin({s["new"]: s["old"]}, str(lib))
                    raise
                done.append(s)
        except OSError as e:
            for s in reversed(done):
                _back(s["old"], s["new"], root / s["old"], lib, staging, move)
            raise ValueError("A file couldn't be moved (%s), so nothing was changed." % (e.strerror or e))
        record["swaps"] = [{"old": s["old"], "new": s["new"], "to": str(root / s["old"]), "label": s["label"]} for s in done]
        HF._write(record_file, record)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        _remove_empty(root)
    HF._trim(digest)
    moved = {s["old"]: s["new"] for s in p["swaps"]}
    list_paths.repoint(lib, moved)
    list_paths.mirrors_follow(lib, moved)
    _forget_loudness(keys)
    first = p["swaps"][0]
    msg = "%s is now %s, with its plays, likes and playlists kept. Undo puts the old file back." % (first["old"], first["label"])
    return {"ok": True, "swapped": len(done), "run": run, "message": msg}


def _remove_empty(root) -> None:
    """Nothing moved: leave no empty folder behind. rmdir only ever removes an empty folder."""
    root = Path(root)
    for d in sorted((x for x in root.rglob("*") if x.is_dir()), key=lambda x: -len(x.parts)) + [root, root.parent]:
        try:
            d.rmdir()
        except OSError:
            pass


def _back(old, new, held, lib, aside, move) -> None:
    """One song back as it was: the new file moves aside, the old one takes its place, the key goes with it."""
    old_abs, new_abs = HF._inside(lib, old), HF._inside(lib, new)
    parked = None
    if new_abs.is_file():
        parked = Path(aside) / new
        parked.parent.mkdir(parents=True, exist_ok=True)
        move(str(new_abs), str(parked))
    try:
        old_abs.parent.mkdir(parents=True, exist_ok=True)
        move(str(held), str(old_abs))
    except OSError:
        if parked is not None:
            move(str(parked), str(new_abs))
        raise
    try:
        os.utime(str(old_abs))          # Navidrome reads a file at a path it knows again only when its time is newer
    except OSError:
        pass
    if new != old:
        songkey.pin({new: old}, str(lib))


def undo(rec, record_file, lib, move=durable.move_into_place) -> dict:
    """Undo a swap from its record (health_fix.undo calls this). The new files wait in the run's quarantine folder
    under "replaced"; nothing is deleted."""
    lib = Path(lib)
    back, skipped, left, keys, moved = 0, [], [], [], {}
    for s in rec.get("swaps") or []:
        old, new, held = s.get("old"), s.get("new"), Path(s.get("to") or "")
        old_abs, new_abs = HF._inside(lib, old), HF._inside(lib, new)
        if old_abs is None or new_abs is None:
            continue
        if not held.is_file():
            skipped.append({"path": old, "why": "no longer in the quarantine"})
            continue
        if new != old and old_abs.exists():
            skipped.append({"path": old, "why": "another file is in its place"})
            left.append(s)
            continue
        root = held
        for _ in Path(old).parts:
            root = root.parent
        try:
            _back(old, new, held, lib, root / "replaced", move)
        except OSError as e:
            skipped.append({"path": old, "why": "couldn't be moved (%s)" % (e.strerror or e)})
            left.append(s)
            continue
        keys.append(songkey.of(old, str(lib)))
        moved[new] = old
        back += 1
    try:
        remember_undone(Path(record_file).parent.parent, [(o, rec.get("kept")) for o in moved.values()])
    except OSError:
        pass                            # the files are back; at worst the nightly run offers this pair once more
    rec["status"] = "done" if left else "undone"
    if left:
        rec["swaps"] = left
    rec["undone_at"] = int(time.time())
    HF._write(record_file, rec)
    list_paths.repoint(lib, moved)
    list_paths.mirrors_follow(lib, moved)
    _forget_loudness(keys)
    msg = "Put the old %s back." % ("file" if back == 1 else "files") if back else "Nothing was put back."
    if skipped:
        msg += " Left as they are: " + "; ".join("%s (%s)" % (x["path"], x["why"]) for x in skipped) + "."
    return {"ok": back > 0, "moved": back, "skipped": skipped, "message": msg}


def undone_pairs(digest) -> set:
    """{(library path in lower case of a song, of the better copy)} somebody put back: the nightly run leaves those alone."""
    import json
    try:
        d = json.loads((Path(digest) / UNDONE).read_text(encoding="utf-8"))
        return {(str(a).lower(), str(b).lower()) for a, b in d["pairs"]}
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def remember_undone(digest, pairs) -> None:
    """Kept in a file of its own, since health_fix drops old undone records."""
    new = undone_pairs(digest) | {(str(a).lower(), str(b).lower()) for a, b in pairs if a and b}
    HF._write(Path(digest) / UNDONE, {"pairs": sorted(new)})


def swapped_pairs(digest) -> set:
    """{(library path in lower case of the song, of the better copy it came from)} for every swap still in place."""
    import json
    out = set()
    for f in HF.runs_dir(digest).glob("*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and d.get("kind") == KIND and d.get("status") == "done":
            for s in d.get("swaps") or []:
                out.add((str(s.get("new")).lower(), str(d.get("kept")).lower()))
    return out
