#!/usr/bin/env python3
"""ReplayGain scanner for the Navidrome library (EBU R128 via ffmpeg), so every song plays at about the same loudness.

Measure-only by default: results go to a cache file, no music file is touched.
  --sample N     measure N random songs (seeded), then print the report
  --all          measure every song not yet in the cache (resumable)
  --report       print the loudness spread from the cache
  --apply        write REPLAYGAIN_TRACK_GAIN / _PEAK tags from the cache
  --rollback     restore tag values saved by the last --apply runs
  --nightly      scheduled pass: --all, then repair-bad-audio.py (when installed), then --apply
Needs ffmpeg. Folders come from config.json (sonopaths): the library, the AI folder for the cache.
"""
import argparse, json, os, random, re, shutil, statistics, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import sonomill.audio  # noqa: F401,E402  (puts the app folder on the import path)
import sonopaths  # noqa: E402
from sonomill.core.durable import replace_retry  # noqa: E402

NAV = Path(sonopaths.NAV)
LIB = Path(sonopaths.LIB)
CACHE = Path(sonopaths.AI) / "replaygain-cache.json"
BACKUP = NAV / "replaygain-backup.jsonl"
LOCKS = [NAV / "genre-tagger.lock", NAV / "lyrics-sync.lock"]
TARGET = -18.0          # ReplayGain 2.0 reference level, LUFS
TARGET_GYM = -10.0      # Gym songs are meant to be loud: higher target, still evened out
RESULTS = NAV / "genre-results.jsonl"
BAD = NAV / "replaygain-bad.json"   # silent or unreadable songs; repair-bad-audio.py works from this
REPAIR = "sonomill.audio.repair_bad_audio"
KEYS = ("REPLAYGAIN_TRACK_GAIN", "REPLAYGAIN_TRACK_PEAK")
IS_WIN = os.name == "nt"
FFMPEG = shutil.which("ffmpeg") or (next(iter(Path(os.environ.get("LOCALAPPDATA", "")).glob(
    "Microsoft/WinGet/Packages/*FFmpeg*/**/bin/ffmpeg.exe")), "ffmpeg") if IS_WIN else "ffmpeg")


def song_files():
    """Every song whose tags Sonomill writes: MP3, FLAC, Ogg, Opus, M4A, MP4 (roadmap 48a, 18 Dec 2026). Hidden folders
    and macOS "._" companion files are skipped."""
    from sonomill.tags import formats
    out = []
    for p in LIB.rglob("*"):
        if p.suffix.lower() not in formats.EXTS:
            continue
        try:
            parts = p.relative_to(LIB).parts
        except ValueError:
            parts = p.parts
        if any(x.startswith(".") for x in parts) or not p.is_file():
            continue
        out.append(p)
    return sorted(out)


def key(path):
    """The song's id in the cache: an MP3's file name as before, songkey's key for other formats."""
    from sonomill.core import songkey
    return songkey.of(path)


def repairable(path):
    """True when repair-bad-audio can fetch a fresh copy: a YouTube download Sonomill made (<YouTube id>.mp3)."""
    from sonomill.core import songkey
    return Path(path).suffix.lower() == ".mp3" and bool(songkey.YOUTUBE_ID.match(Path(path).stem))


def _load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=0), encoding="utf-8")
    replace_retry(tmp, path)


def load_cache():
    return _load(CACHE)


def save_cache(c):
    _save(CACHE, c)


def load_bad():
    return _load(BAD)


def save_bad(b):
    _save(BAD, b)


def _low_priority():
    """Run ffmpeg below normal priority: a Windows creation flag, or nice on Linux and macOS (where creationflags must be 0)."""
    if IS_WIN:
        return {"creationflags": 0x00004000}
    return {"preexec_fn": lambda: os.nice(10)}


def measure(path):
    return measure_ex(path)[0]


def parse_summary(err):
    """The ebur128 summary of ffmpeg's stderr -> (result, reason)."""
    tail = err[err.rfind("Summary:"):] if "Summary:" in err else ""
    i = re.search(r"I:\s+(-?[\d.]+) LUFS", tail)
    lra = re.search(r"LRA:\s+([\d.]+) LU", tail)
    pk = re.search(r"Peak:\s+(-?[\d.]+) dBFS", tail)
    if not (i and pk):
        return None, ("silent" if "-inf" in tail else "unreadable")
    return {"lufs": float(i.group(1)), "lra": float(lra.group(1)) if lra else None,
            "tp_db": float(pk.group(1)), "at": int(time.time())}, ""


def measure_ex(path):
    """(result, reason). reason is "" on success, else silent, unreadable, timeout or error."""
    cmd = [str(FFMPEG), "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=300, **_low_priority())
    except subprocess.TimeoutExpired:
        return None, "timeout"
    except Exception:
        return None, "error"
    return parse_summary(r.stderr)


def load_gym():
    """Song ids whose latest genre verdict is Gym (none before genre-tagger.py has run)."""
    g = {}
    try:
        lines = RESULTS.read_text(encoding="utf-8").splitlines()
    except OSError:
        return set()
    for line in lines:
        try:
            r = json.loads(line)
            g[r["id"]] = bool(r.get("gym"))
        except Exception:
            pass
    return {k for k, v in g.items() if v}


def gain_for(m, gym=False):
    """Track gain in dB toward the target (Gym or not); a boost never pushes the true peak above 0 dBTP."""
    g = (TARGET_GYM if gym else TARGET) - m["lufs"]
    if g > 0:
        g = min(g, max(0.0, -m["tp_db"]))
    return round(g, 2)


def scan(paths, workers):
    cache = load_cache()
    bad = load_bad()
    todo = [p for p in paths if key(p) not in cache and key(p) not in bad]
    print(f"{len(paths)} songs selected, {len(todo)} to measure, {workers} workers", flush=True)
    done = failed = 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for p, (m, why) in zip(todo, ex.map(measure_ex, todo)):
            if m:
                cache[key(p)] = m
                done += 1
            else:
                failed += 1
                if why in ("silent", "unreadable"):   # timeouts are not marked: they are simply tried again tomorrow
                    # A song repair-bad-audio can't download again (someone's own FLAC, a SoundCloud file) is noted as
                    # "kept": it isn't measured again every night, and repair leaves it alone.
                    bad[key(p)] = {"reason": why, "at": int(time.time()), "tries": 0,
                                   "status": "pending" if repairable(p) else "kept"}
                print(f"  could not measure {p.name} ({why})", flush=True)
            if (done + failed) % 50 == 0:
                save_cache(cache)
                print(f"  {done + failed}/{len(todo)}  {time.time() - t0:.0f}s", flush=True)
    save_cache(cache)
    save_bad(bad)
    print(f"measured {done}, failed {failed}, {time.time() - t0:.0f}s")


def report(ids=None):
    cache = load_cache()
    rows = {k: v for k, v in cache.items() if ids is None or k in ids}
    if not rows:
        print("cache is empty")
        return
    L = sorted(v["lufs"] for v in rows.values())
    n = len(L)
    q = lambda f: L[min(n - 1, int(f * n))]
    gains = [gain_for(v) for v in rows.values()]
    print(f"\nSongs measured: {n}")
    print(f"Integrated loudness (LUFS): min {L[0]:.1f}  p5 {q(.05):.1f}  median {statistics.median(L):.1f}"
          f"  p95 {q(.95):.1f}  max {L[-1]:.1f}")
    print(f"Spread p5 to p95: {q(.95) - q(.05):.1f} LU   (target {TARGET:.0f} LUFS)")
    print(f"Gain to apply (dB): median {statistics.median(gains):+.1f}  range {min(gains):+.1f} to {max(gains):+.1f}")
    print(f"Songs needing a boost: {sum(g > 0 for g in gains)}   cut more than 6 dB: {sum(g < -6 for g in gains)}")
    print(f"True peak above 0 dBFS (clipped rips): {sum(v['tp_db'] > 0 for v in rows.values())}")
    print("\nLoudness histogram (2 LU buckets):")
    lo = int(L[0] // 2 * 2)
    for b in range(lo, int(L[-1]) + 2, 2):
        c = sum(b <= x < b + 2 for x in L)
        print(f"  {b:>4} to {b + 2:>4} | {'#' * max(1, round(c * 50 / n)) if c else ''} {c or ''}")


def busy():
    now = time.time()
    return [str(p) for p in LOCKS if p.exists() and now - p.stat().st_mtime < 1200]


def read_old(path):
    """{key: [values] or None} for both KEYS, in any format (sonomill/tags/formats.py)."""
    from sonomill.tags import formats
    return formats.read_replaygain(path)


def write_tags(path, values):
    from sonomill.tags import formats
    formats.write_replaygain(path, values)


def apply(limit, only, force):
    if busy() and not force:
        print("refusing: a pipeline step holds a lock:", busy(), "(wait for it, or use --force)")
        return 2
    cache = load_cache()
    gym = load_gym()
    from sonomill.tags import ownership   # roadmap 48c: songs Sonomill didn't add are written only when the switch is on
    may_write = ownership.writable_filter(LIB)
    files, alone = {}, 0
    for p in song_files():
        if may_write(p):
            files[key(p)] = p
        elif key(p) in cache:
            alone += 1
    if alone:
        print(ownership.note(alone))
    n = skipped = failed = 0
    with BACKUP.open("a", encoding="utf-8") as log:
        for sid, m in cache.items():
            if only and sid not in only:
                continue
            p = files.get(sid)
            if not p:
                continue
            want = {KEYS[0]: f"{gain_for(m, sid in gym):+.2f} dB", KEYS[1]: f"{10 ** (m['tp_db'] / 20):.6f}"}
            try:
                old = read_old(p)
                if all(old[k] == [want[k]] for k in KEYS):
                    skipped += 1
                    continue
                write_tags(p, {k: [want[k]] for k in KEYS})
                chk = read_old(p)
                if any(chk[k] != [want[k]] for k in KEYS):
                    raise RuntimeError("read-back mismatch")
                log.write(json.dumps({"id": sid, "old": old, "new": want, "t": int(time.time())}) + "\n")
                n += 1
            except Exception as e:
                failed += 1
                print(f"  FAILED {p.name}: {e}")
            if limit and n >= limit:
                break
    print(f"written {n}, already correct {skipped}, failed {failed}")
    return 1 if failed else 0


def rollback():
    if not BACKUP.exists():
        print("no backup log")
        return
    files = {key(p): p for p in song_files()}
    first = {}
    for line in BACKUP.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        first.setdefault(r["id"], r["old"])      # oldest values win
    for sid, old in first.items():
        p = files.get(sid)
        if not p:
            continue
        write_tags(p, {k: old.get(k) for k in KEYS})
    print(f"restored {len(first)} songs")


def repair_installed():
    """True when repair-bad-audio is part of this install. REPAIR is a module name since the audio jobs moved into
    sonomill/audio (cleanup stage 4); the nightly run used to call .exists() on it and stopped (17 Dec 2026 digest log)."""
    import importlib.util
    try:
        return importlib.util.find_spec(REPAIR) is not None
    except (ImportError, ValueError):
        return False


def nightly(workers):
    """Scheduled pass: measure new songs, re-download silent or unreadable ones (when repair-bad-audio.py is installed), then
    write the tags."""
    if not shutil.which(str(FFMPEG)) and not Path(str(FFMPEG)).exists():
        print("replaygain: ffmpeg not found, nothing measured (install ffmpeg; the Docker image has it)")
        return 0
    scan(song_files(), workers)
    if repair_installed():
        try:
            r = subprocess.run([sys.executable, "-m", REPAIR], cwd=str(sonomill.audio.app_folder()), capture_output=True, text=True, errors="replace", timeout=480)
            lines = [l for l in r.stdout.splitlines() if l.strip()]
            print(f"repair-bad-audio: exit {r.returncode}: " + " | ".join(lines[-3:]), flush=True)
        except Exception as e:
            print(f"repair-bad-audio: failed: {e}", flush=True)
    rc = 2
    for _ in range(4):
        rc = apply(0, set(), False)
        if rc != 2:
            break
        time.sleep(30)
    return rc


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sample", type=int)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--rollback", action="store_true")
    ap.add_argument("--nightly", action="store_true")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if a.sample:
        files = song_files()
        pick = random.Random(7).sample(files, min(a.sample, len(files)))
        scan(pick, a.workers)
        report({key(p) for p in pick})
    elif a.nightly:
        sys.exit(nightly(a.workers))
    elif a.all:
        scan(song_files(), a.workers)
        report()
    elif a.report:
        report()
    elif a.apply:
        sys.exit(apply(a.limit, set(a.only or []), a.force))
    elif a.rollback:
        rollback()
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
