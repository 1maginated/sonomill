r"""Name the songs inside a video mix by their sound (roadmap 48i step 4, 22 Dec 2026). Read-only on the songs.

A long YouTube mix is one file with many songs. Where its chapters name them, sonomill/listening/mixsongs.py matches the names
to your library. This is for the rest: a chapter that is only called "Track 3" or "Intro", and a mix with no chapters at all, which
is cut at its silences. Each such part is listened to like a whole song in soundid.py: Chromaprint's fpcalc makes a fingerprint
of its first two minutes and AcoustID says which recording that is.

    digest\mix-found.json   {"at", "problem", "items": {song key: {"title", "stamp", "parts": [{"start", "end", "at", and either
                             "title", "artist", "recording", "score" or "none"}]}}}

mixsongs.py reads that file, so a song found here counts like a named chapter: for the listener's taste, and for Discovery when
the song isn't in the library.

What it can't name: a song a DJ cut short, sped up or blended into the next one. AcoustID only knows whole recordings, and a
part has to be within 7 seconds of the recording's length. A mix whose songs run into each other has no silences to cut at.

What it needs: fpcalc and the two AcoustID keys, as Library > Recognise does, and ffmpeg. What leaves the server: each part's
fingerprint and length, sent to AcoustID. A part is asked about once, and again after 90 days when it wasn't known.

    python -m sonomill.tags.mixid scan [--limit 200]    look up to N parts up, write the file
    python -m sonomill.tags.mixid show                  print what was found
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import sonomill.tags  # noqa: F401  (puts the app folder on the import path)
from sonomill.tags import soundid

MIN_PART, MAX_PART = 60, 900     # seconds: shorter is a jingle or an intro, longer isn't one song
MIN_SILENCE, NOISE_DB = 1.0, -45
LISTEN_S = 120                   # as much as soundid gives fpcalc
AGAIN_S = 90 * 86400
DEFAULT_LIMIT = 200
NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NO_FFMPEG = "ffmpeg couldn't be started, so no mix was listened to."


def found_path(digest):
    return Path(digest) / "mix-found.json"


def load(digest):
    try:
        d = json.loads(found_path(digest).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and isinstance(d.get("items"), dict) else {}
    except (OSError, ValueError):
        return {}


def _ffmpeg():
    from sonomill.audio import mix_detect
    return str(mix_detect.FFMPEG)


def between_silences(path, seconds, run=subprocess.run):
    """[(start, end)] of the sounding parts of a file, cut at every silence of a second or more. FileNotFoundError without ffmpeg."""
    try:
        p = run([_ffmpeg(), "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af",
                 "silencedetect=noise=%ddB:d=%s" % (NOISE_DB, MIN_SILENCE), "-f", "null", "-"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900, creationflags=NO_WIN)
    except subprocess.TimeoutExpired:
        return []
    cuts, begin = [], None
    for kind, at in re.findall(r"silence_(start|end):\s*(-?[\d.]+)", p.stderr or ""):
        if kind == "start":
            begin = max(0.0, float(at))
        elif begin is not None:
            cuts.append((begin, float(at)))
            begin = None
    if begin is not None:                                # silent to the end
        cuts.append((begin, float(seconds)))
    out, at = [], 0.0
    for a, b in cuts + [(float(seconds), float(seconds))]:
        if a > at:
            out.append((round(at, 1), round(a, 1)))
        at = max(at, b)
    return out


def unnamed_parts(item, path, run=subprocess.run):
    """[(start, end)] of a mix that no chapter names and that are as long as a song."""
    from sonomill.listening import mixsongs
    marks = sorted((float(r[0]), str(r[1] or "")) for r in item.get("chapters") or [])
    if marks:
        ends = [m[0] for m in marks[1:]] + [float(item.get("seconds") or 0)]
        parts = [(m[0], e) for m, e in zip(marks, ends) if not mixsongs.clean_title(m[1])]
    else:
        parts = between_silences(path, item.get("seconds") or 0, run=run)
        if len(parts) < 2:                               # no silence to cut at: the whole file isn't one song
            parts = []
    return [(a, b) for a, b in parts if MIN_PART <= b - a <= MAX_PART]


def part_fingerprint(path, start, length, exe, run=subprocess.run):
    """The fingerprint of one part of a file, or None. ffmpeg writes the part as a small WAV that fpcalc reads."""
    fd, tmp = tempfile.mkstemp(prefix="sonomill-mix-", suffix=".wav")
    os.close(fd)
    try:
        r = run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-ss", "%.2f" % start, "-t", "%.2f" % min(length, LISTEN_S),
                 "-i", str(path), "-vn", "-ac", "1", "-ar", "11025", "-f", "wav", tmp],
                capture_output=True, stdin=subprocess.DEVNULL, timeout=120, creationflags=NO_WIN)
        got = soundid.fingerprint(tmp, exe, run=run) if r.returncode == 0 else None
        return got[1] if got else None
    except subprocess.TimeoutExpired:
        return None
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def _file(lib, item):
    p = Path(lib) / str(item.get("path") or "")
    return p if item.get("path") and p.is_file() else None


def scan(lib, digest, limit=DEFAULT_LIMIT, items=None, exe=None, key=None, run=subprocess.run, post=None, sleep=time.sleep, now=None,
         log=print):
    """Look up to `limit` unnamed parts of the video mixes up and write digest/mix-found.json. -> that file's content."""
    from sonomill.listening import mixsongs
    from sonomill.core import durable
    now = int(now or time.time())
    items = mixsongs.mixes(Path(digest) / "mix-chapters.json") if items is None else items
    old = load(digest).get("items") or {}
    out = {"at": now, "problem": "", "items": {k: v for k, v in old.items() if k in items}}
    exe = exe if exe is not None else soundid.fpcalc_path()
    key = key if key is not None else soundid.api_key()
    out["problem"] = soundid.NO_HELPER if not exe else soundid.NO_KEY if not key else ""
    asked, last = 0, 0.0

    def save():
        Path(digest).mkdir(parents=True, exist_ok=True)
        durable.atomic_write_json(str(found_path(digest)), out)

    for k, item in sorted(items.items()):
        if out["problem"] or asked >= limit:
            break
        path = _file(lib, item)
        if path is None:
            continue
        stamp = "%s:%d" % (soundid._stamp(path), len(item.get("chapters") or []))
        rec = out["items"].get(k)
        try:
            if not rec or rec.get("stamp") != stamp:
                rec = {"title": item.get("title") or "", "stamp": stamp,
                       "parts": [{"start": a, "end": b} for a, b in unnamed_parts(item, path, run=run)]}
                out["items"][k] = rec
            for part in rec["parts"]:
                if part.get("title") or (part.get("at") and now - part["at"] < AGAIN_S):
                    continue
                if asked >= limit:
                    break
                asked += 1
                length = part["end"] - part["start"]
                fp = part_fingerprint(path, part["start"], length, exe, run=run)
                if not fp:
                    part.update(at=now, none="no_fingerprint")
                    continue
                sleep(max(0.0, last + soundid.GAP_S - time.monotonic()))
                last = time.monotonic()
                try:
                    hit = soundid.best(soundid.lookup(length, fp, key, post=post), length)
                except soundid.KeyRefused as e:
                    out["problem"] = str(e) if str(e) == soundid.NO_USER_KEY else "AcoustID refused the key: %s" % e
                    break
                except Exception as e:
                    log("  %s at %d s: lookup failed (%s), tried again next time" % (rec["title"] or k, part["start"], type(e).__name__))
                    continue
                part.pop("none", None)
                part.update({"at": now, "none": "no_match"} if not hit else
                            {"at": now, **{f: hit[f] for f in ("title", "artist", "recording", "score")}})
        except FileNotFoundError:
            out["problem"] = NO_FFMPEG
            out["items"].pop(k, None)
        if rec:
            log("%s: %d of %d parts named" % (rec["title"] or k, sum(1 for p in rec["parts"] if p.get("title")), len(rec["parts"])))
            save()
    save()
    return out


def report(digest, items=None):
    """What Library > Recognise shows: {"mixes", "ready", "at", "problem", "parts", "named", "items": [{"title",
    "songs": [...]}]}. ready = the mixes whose file is known, which the nightly mix-detect writes down since 22 Dec 2026."""
    from sonomill.listening import mixsongs
    items = mixsongs.mixes(Path(digest) / "mix-chapters.json") if items is None else items
    d = load(digest)
    out = {"mixes": len(items), "ready": sum(1 for i in items.values() if i.get("path")), "at": d.get("at"), "problem": d.get("problem") or "", "parts": 0, "named": 0, "items": []}
    for k, rec in (d.get("items") or {}).items():
        if k not in items:
            continue
        songs = [{f: p[f] for f in ("start", "artist", "title")} for p in rec.get("parts") or [] if p.get("title")]
        out["parts"] += len(rec.get("parts") or [])
        out["named"] += len(songs)
        if songs:
            out["items"].append({"title": rec.get("title") or k, "songs": songs})
    out["items"].sort(key=lambda i: i["title"].lower())
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("scan", "show"))
    ap.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    lib, digest = soundid._paths()
    if a.what == "scan":
        scan(lib, digest, limit=max(1, a.limit))
    r = report(digest)
    for i in r["items"]:
        print(i["title"])
        for s in i["songs"]:
            print("  %3d:%02d  %s - %s" % (s["start"] // 60, s["start"] % 60, s["artist"], s["title"]))
    print("%d of %d unnamed parts named, in %d mixes.%s" % (r["named"], r["parts"], r["mixes"], " " + r["problem"] if r["problem"] else ""))
    return 1 if r["problem"] else 0


if __name__ == "__main__":
    sys.exit(main())
