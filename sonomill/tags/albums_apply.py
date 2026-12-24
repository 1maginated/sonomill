#!/usr/bin/env python3
r"""albums-apply.py - applies the album-tag cleanup from digest\album-dryrun.tsv (16 Nov 2026, owner said "apply the whole thing").

Writes ONLY the Album frame (TALB) of each MP3. Artist, Album artist, Title, Year and cover art are left alone and checked after the write.
  A, B  -> Album = proposed_album (verified release / genuine single keeps its own album)
  L, C  -> Album = "Singles"      (grouped under each song's own artist)
  S and unclassified rows are NOT touched (they need the owner's eyes).
Safety, same pattern as artist-tagger.py:
  * before every file is changed its current frames are appended (fsynced) to album-tags-backup.jsonl
  * after the write the file is re-read: Album as planned, other frames and audio length unchanged, else restored at once
  * refuses while the YT Playlist Sync task runs or the genre tagger lock is fresh
  * a consistent copy of Navidrome's database is taken before a full run
  python -m sonomill.tags.albums_apply                       plan only (nothing written)
  python -m sonomill.tags.albums_apply --apply --only ID1,ID2   test batch (max 10)
  python -m sonomill.tags.albums_apply --apply --yes            everything
  python -m sonomill.tags.albums_apply --rollback --run RUNID   undo one run   (or --rollback all --yes)
  python -m sonomill.tags.albums_apply --plan digest\singles-plan-edits.tsv   use another plan file in the same columns (20 Nov 2026, singles-multi-rename)
"""
import sonomill.tags  # noqa: F401,E402  (puts the app folder, where sonopaths lives, on the import path)
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import sys, os, csv, json, time, argparse, datetime, subprocess
from collections import Counter
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

ROOT, LIB, NDB = str(_sp.NAV), str(_sp.LIB), str(_sp.NDB)
from sonomill.core import durable
P = lambda n: os.path.join(ROOT, n)
PLAN_TSV = P(r"digest\album-dryrun.tsv")
BACKUP, LOGF, LOCK = P("album-tags-backup.jsonl"), P("album-apply-log.jsonl"), P("album-apply.lock")
SINGLES = "Singles"
KEYS = ("TALB", "TPE1", "TPE2", "TIT2", "TDRC")


def now(): return datetime.datetime.now().isoformat(timespec="seconds")
def append(path, rec): durable.append_line(path, json.dumps(rec, ensure_ascii=False))


def index_library(lib):
    idx = {}
    for dp, _, fs in os.walk(lib):
        for f in fs:
            if f.lower().endswith(".mp3"): idx[os.path.splitext(f)[0]] = os.path.join(dp, f)
    return idx


def read_frames(path):
    from mutagen.id3 import ID3, ID3NoHeaderError
    try: t = ID3(path)
    except ID3NoHeaderError: t = None
    def lst(k): return [str(x) for x in t[k].text] if t is not None and k in t else None
    d = {k: lst(k) for k in KEYS}
    d["APIC"] = len(t.getall("APIC")) if t is not None else 0
    return d


def audio_len(path):
    from mutagen.mp3 import MP3
    return MP3(path).info.length


def set_album(path, album):
    from mutagen.id3 import ID3, ID3NoHeaderError, TALB
    try: t = ID3(path)
    except ID3NoHeaderError: t = ID3()
    t.delall("TALB")
    if album is not None: t.add(TALB(encoding=3, text=[album]))
    t.save(path, v2_version=4)          # other frames (cover art etc.) are kept


def write_checked(path, album, before):
    len0 = audio_len(path)
    try:
        set_album(path, album)
        nowf = read_frames(path)
        bad = [] if nowf["TALB"] == [album] else ["TALB"]
        bad += [k for k in KEYS if k != "TALB" and nowf[k] != before[k]]
        if nowf["APIC"] != before["APIC"]: bad.append("cover art count")
        if abs(audio_len(path) - len0) > 0.05: bad.append("audio length")
        if not bad: return True, "ok"
    except Exception as e:
        bad = ["error: %s" % str(e)[:100]]
    try: set_album(path, before["TALB"][0] if before["TALB"] else None)
    except Exception as e: bad.append("RESTORE FAILED: %s" % str(e)[:80])
    return False, "verify failed (" + ", ".join(bad) + "), restored"


def pipeline_busy():
    try:
        s = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-ScheduledTask -TaskName 'YT Playlist Sync').State"], capture_output=True, text=True, timeout=30).stdout.strip()
        if s == "Running": return "the YT Playlist Sync task is running"
    except Exception: return "could not check the YT Playlist Sync task"
    for d in (ROOT, str(_sp.MUSIC)):
        p = os.path.join(d, "genre-tagger.lock")
        if os.path.exists(p) and time.time() - os.path.getmtime(p) < 20 * 60: return "the genre tagger's lock is fresh (" + p + ")"
    return None


def take_lock():
    holder = durable.take_lock(LOCK, "python", max_age_h=3)
    if holder: print("Another albums-apply run is active (PID %d)." % holder); sys.exit(2)


def build_plan(lib):
    idx = index_library(lib)
    from sonomill.tags import ownership   # roadmap 48c (18 Dec 2026): the switch covers album writes too
    may_write = ownership.writable_filter(lib)
    rows = list(csv.DictReader(open(PLAN_TSV, encoding="utf-8"), delimiter="\t"))
    plan, skips = [], Counter()
    for r in rows:
        o = (r["outcome"] or "").strip()
        if o in ("A", "B"): target = (r["proposed_album"] or "").strip()
        elif o in ("L", "C"): target = SINGLES
        else: skips["not applied: %s" % (o or "unclassified")] += 1; continue
        if not target: skips["empty target"] += 1; continue
        path = idx.get(r["vid"])
        if not path: skips["file not found"] += 1; continue
        if not may_write(path): skips["song Sonomill didn't add (Library > Overview switch is off)"] += 1; continue
        try: before = read_frames(path)
        except Exception as e: skips["unreadable tags"] += 1; continue
        if before["TALB"] == [target]: skips["already set"] += 1; continue
        plan.append({"id": r["id"], "path": path, "outcome": o, "target": target, "before": before, "artist": r["artist"]})
    return plan, skips


def cmd_plan(a):
    plan, skips = build_plan(a.music_dir)
    print("Would write Album on %d files: %s" % (len(plan), dict(Counter(p["outcome"] for p in plan))))
    print("Skipped:", dict(skips))
    for o in "ABLC":
        for p in [x for x in plan if x["outcome"] == o][:3]:
            print("  %s %-10s %-22s %r -> %r" % (o, p["id"][:10], p["artist"][:22], (p["before"]["TALB"] or [None])[0], p["target"]))
    noalb = sum(1 for p in plan if not p["before"]["TPE2"])
    print("Files without an Album-artist frame in the plan: %d" % noalb)
    return 0


def cmd_apply(a):
    only = [x.strip() for x in a.only.split(",") if x.strip()] if a.only else []
    test_batch = bool(only) and len(only) <= 10
    if not test_batch and not a.yes:
        print("Refused: a full run needs --yes (or use --only ID1,ID2 for a test batch of at most 10)."); return 3
    busy = pipeline_busy()
    if busy: print("Refused: " + busy + ". Try again in a few minutes."); return 4
    take_lock()
    plan, skips = build_plan(a.music_dir)
    if only: plan = [p for p in plan if p["id"] in only]
    if a.limit: plan = plan[:a.limit]
    if not plan: print("Nothing to write.", dict(skips)); return 0
    run = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    if not test_batch:
        from sonomill.core import dbsnap
        dst = P("album-apply-navidrome-db-%s.db" % run); how = dbsnap.snapshot(NDB, dst); print("Copied the Navidrome database to " + dst + " (" + how + ")")
    print("Run %s: writing %d files%s" % (run, len(plan), " (test batch)" if test_batch else ""), flush=True)
    append(LOGF, {"run": run, "event": "start", "files": len(plan), "test_batch": test_batch, "ts": now()})
    ok = fail = consecutive = 0
    for n, p in enumerate(plan, 1):
        append(BACKUP, {"run": run, "id": p["id"], "path": p["path"], "before": p["before"], "ts": now()})
        good, msg = write_checked(p["path"], p["target"], p["before"])
        append(LOGF, {"run": run, "event": "write" if good else "failed", "id": p["id"], "outcome": p["outcome"], "old": p["before"]["TALB"], "new": [p["target"]], "msg": msg})
        if good: ok += 1; consecutive = 0
        else: fail += 1; consecutive += 1; print("FAILED %s: %s" % (p["id"], msg), flush=True)
        if n % 200 == 0 or n == len(plan): print("[%d/%d] ok %d failed %d" % (n, len(plan), ok, fail), flush=True)
        if consecutive >= 3: print("Three failures in a row, stopping."); break
    append(LOGF, {"run": run, "event": "end", "ok": ok, "failed": fail, "ts": now()})
    print("Done: %d written, %d failed. Undo with:  python -m sonomill.tags.albums_apply --rollback --run %s" % (ok, fail, run))
    return 0 if not fail else 5


def cmd_rollback(a):
    busy = pipeline_busy()
    if busy: print("Refused: " + busy + "."); return 4
    take_lock()
    if not os.path.exists(BACKUP): print("No backup file yet; nothing to roll back."); return 0
    latest = {}
    for line in open(BACKUP, encoding="utf-8"):
        try: j = json.loads(line)
        except ValueError: continue
        if a.run and j["run"] != a.run: continue
        latest.setdefault(j["id"], j)                    # the FIRST backup of a song is its original state
    ids = None if a.rollback in ("all", "") else {x.strip() for x in a.rollback.split(",") if x.strip()}
    todo = [j for i, j in latest.items() if ids is None or i in ids]
    if not a.run and ids is None and not a.yes: print("%d songs would be restored to their original Album. Add --yes to do it." % len(todo)); return 0
    run = "rollback-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S"); n = 0
    for j in todo:
        if not os.path.exists(j["path"]): print("missing: " + j["path"]); continue
        try:
            old = j["before"]["TALB"]; set_album(j["path"], old[0] if old else None); n += 1
            append(LOGF, {"run": run, "event": "rollback", "id": j["id"], "restored": old})
        except Exception as e: print("failed %s: %s" % (j["id"], str(e)[:100]))
    print("Restored %d songs. Let Navidrome rescan." % n); return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--music-dir", default=LIB)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--rollback", nargs="?", const="all", default=None)
    ap.add_argument("--run", default="")
    ap.add_argument("--plan", default="", help="plan TSV to use instead of digest\\album-dryrun.tsv (columns id, vid, outcome, proposed_album, artist)")
    a = ap.parse_args()
    global PLAN_TSV
    if a.plan:
        if not os.path.exists(a.plan): print("Plan file not found: " + a.plan); return 2
        PLAN_TSV = a.plan
    if a.rollback is not None: return cmd_rollback(a)
    return cmd_apply(a) if a.apply else cmd_plan(a)


if __name__ == "__main__":
    sys.exit(main())
