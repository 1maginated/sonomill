r"""covers-apply.py: puts the finished outpainted covers (D:\Music\covers\out\<id>.png) into the MP3s as the one embedded cover picture.
Same safety pattern as genre-api-apply.py and artist-tagger.py:
  * Dry run unless --apply. --apply needs a copy of Navidrome's database (--navidrome-db PATH, copied to covers-apply-navidrome-db-<run>.db) or --no-db-backup.
  * Skips: covers the manifest classes as square, ids in covers-leave-as-is.txt, files not found in the library, covers already applied.
  * Before a file changes, its old cover picture is saved to D:\Music\covers\backup\<id>.<ext> and logged to covers-apply-backup.jsonl (flushed to disk).
  * After the write the file is re-read and checked: every frame except the picture is unchanged (title, artist, album, genre, ReplayGain, UPLOADER, ...),
    exactly one picture frame holds the new bytes, audio length unchanged. A failed check restores the old picture at once.
  * Refuses to run while the YT Playlist Sync task runs or any other pipeline lock is fresh; refuses to start after --deadline (default 02:45) so the 03:00 Drive copy sees each file once.
  * --limit caps a run (default 200). --only ID1,ID2. --rollback [all|ID1,ID2] [--run RUNID]. --selftest writes, verifies and rolls back on temp copies of two songs.
Writes nothing to the library in dry run or selftest.  Actions are logged to covers-apply-log.jsonl."""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[0]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[0]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import sys, os, io, json, time, shutil, argparse, datetime, subprocess, tempfile, glob
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass
ROOT, LIB, COV = str(_sp.NAV), str(_sp.LIB), str(_sp.COVERS)
sys.path.insert(0, ROOT)
import durable
P = lambda n: os.path.join(ROOT, n)
OUT, JPG, BAK = os.path.join(COV, "out"), os.path.join(COV, "apply-jpg"), os.path.join(COV, "backup")
MANIFEST, LEAVE = os.path.join(COV, "covers-manifest.jsonl"), P("covers-leave-as-is.txt")
BACKUP, LOGF, LOCK = P("covers-apply-backup.jsonl"), P("covers-apply-log.jsonl"), P("covers-apply.lock")
QUALITY, DESC = 92, "Album cover"
ROUTING = os.path.join(COV, "redo", "routing.json")   # written by covers-route.py (27 Oct): the 121 held-back covers and their planned new picture
SRC = {}                                               # id -> source png; filled only in --routed mode (default source is out\<id>.png)


def routing():
    try: return json.load(open(ROUTING, encoding="utf-8"))
    except (OSError, ValueError): return {}


def log(rec):
    rec["ts"] = datetime.datetime.now().isoformat(timespec="seconds"); durable.append_line(LOGF, json.dumps(rec, ensure_ascii=False))


def index_library(lib):
    idx = {}
    for dp, _, fs in os.walk(lib):
        for f in fs:
            if f.lower().endswith(".mp3"): idx[os.path.splitext(f)[0]] = os.path.join(dp, f)
    return idx


def leave_ids():
    s = set()
    if os.path.exists(LEAVE):
        for l in open(LEAVE, encoding="utf-8"):
            l = l.split("#")[0].strip()
            if l: s.add(l)
    return s


def square_ids():
    s = set()
    if os.path.exists(MANIFEST):
        for l in open(MANIFEST, encoding="utf-8"):
            if l.strip():
                r = json.loads(l)
                if r.get("cls") == "square": s.add(r["id"])
    return s


def make_jpeg(i):
    """1024x1024 JPEG of the finished cover, cached in apply-jpg."""
    from PIL import Image
    jdir = JPG + "-routed" if i in SRC else JPG
    os.makedirs(jdir, exist_ok=True); dst = os.path.join(jdir, i + ".jpg"); src = SRC.get(i) or os.path.join(OUT, i + ".png")
    if os.path.exists(dst) and os.path.getmtime(dst) >= os.path.getmtime(src): return dst
    im = Image.open(src).convert("RGB")
    if im.size != (1024, 1024): im = im.resize((1024, 1024), Image.LANCZOS)
    im.save(dst, "JPEG", quality=QUALITY, optimize=True); return dst


def read_state(path):
    from mutagen.id3 import ID3
    from mutagen.mp3 import MP3
    t = ID3(path)
    others = {k: v.pprint() for k, v in t.items() if not k.startswith("APIC")}
    pics = [(f.type, f.mime, f.desc, bytes(f.data)) for f in t.getall("APIC")]
    return {"others": others, "pics": pics, "len": MP3(path).info.length}


def set_picture(path, data, mime="image/jpeg", ptype=3, desc=DESC):
    from mutagen.id3 import ID3, ID3NoHeaderError, APIC
    try: t = ID3(path)
    except ID3NoHeaderError: t = ID3()
    t.delall("APIC"); t.add(APIC(encoding=3, mime=mime, type=ptype, desc=desc, data=data)); t.save(path, v2_version=4)


def restore_pictures(path, pics):
    from mutagen.id3 import ID3, APIC
    t = ID3(path); t.delall("APIC")
    for ty, mi, de, da in pics: t.add(APIC(encoding=3, mime=mi, type=ty, desc=de, data=da))
    t.save(path, v2_version=4)


def change_one(path, data):
    """write + verify; restores the old pictures and returns (False, why) on a failed check."""
    before = read_state(path); set_picture(path, data); after = read_state(path)
    bad = []
    if before["others"] != after["others"]: bad.append("other frames: " + ",".join(sorted(k for k in set(before["others"]) | set(after["others"]) if before["others"].get(k) != after["others"].get(k))))
    if len(after["pics"]) != 1 or after["pics"][0][3] != data: bad.append("picture")
    if abs(before["len"] - after["len"]) > 0.05: bad.append("length")
    if bad:
        restore_pictures(path, before["pics"]); return False, "check failed: " + "; ".join(bad) + " (restored)"
    return True, "ok"


def pipeline_busy():
    try:
        s = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-ScheduledTask -TaskName 'YT Playlist Sync').State"], capture_output=True, text=True, timeout=30).stdout.strip()
        if s == "Running": return "the YT Playlist Sync task is running"
    except Exception: return "could not check the YT Playlist Sync task"
    for p in glob.glob(os.path.join(ROOT, "*.lock")) + glob.glob(str(_sp.MUSIC / r"*.lock")):
        if os.path.abspath(p) == os.path.abspath(LOCK): continue
        if time.time() - os.path.getmtime(p) < 20 * 60: return "a pipeline lock is fresh (%s)" % p
    return None


def candidates(idx, only=None, routed=False):
    """Default: everything in out\\ EXCEPT ids in routing.json (their out\\ picture is the old, flawed one; they only go through --routed).
    routed=True: only ids in routing.json that have a finished new picture (crop ready or an outpaint file), taken from the routing 'new' path."""
    skip_sq, skip_leave = square_ids(), leave_ids(); done = set(); rt = routing()
    if os.path.exists(LOGF):
        for l in open(LOGF, encoding="utf-8"):
            if l.strip():
                r = json.loads(l)
                if r.get("event") == "write": done.add(r["id"])
                elif r.get("event") == "rollback": done.discard(r["id"])
    todo, why = [], {"square": 0, "leave_as_is": 0, "no_mp3": 0, "already_applied": 0}
    if routed:
        why.update({"pending_new_cover": 0})
        for i in sorted(rt):
            new = rt[i].get("new")
            if only and i not in only: continue
            if not new or not os.path.exists(new): why["pending_new_cover"] += 1
            elif i in skip_sq: why["square"] += 1
            elif i in skip_leave: why["leave_as_is"] += 1
            elif i not in idx: why["no_mp3"] += 1
            elif i in done: why["already_applied"] += 1
            else: SRC[i] = new; todo.append(i)
        return todo, why
    why["held_for_routing"] = 0
    for f in sorted(glob.glob(os.path.join(OUT, "*.png"))):
        i = os.path.splitext(os.path.basename(f))[0]
        if only and i not in only: continue
        if i in rt: why["held_for_routing"] += 1
        elif i in skip_sq: why["square"] += 1
        elif i in skip_leave: why["leave_as_is"] += 1
        elif i not in idx: why["no_mp3"] += 1
        elif i in done: why["already_applied"] += 1
        else: todo.append(i)
    return todo, why


def selftest(idx):
    tmp = tempfile.mkdtemp(prefix="covers-apply-selftest-"); ok = True; n = 0
    todo, _ = candidates(idx)
    for i in (todo or [os.path.splitext(os.path.basename(f))[0] for f in glob.glob(os.path.join(OUT, "*.png")) if os.path.splitext(os.path.basename(f))[0] in idx]):
        dst = os.path.join(tmp, i + ".mp3"); shutil.copy2(idx[i], dst)
        data = open(make_jpeg(i), "rb").read(); old = read_state(dst)["pics"]
        good, msg = change_one(dst, data); restore_pictures(dst, old); back = read_state(dst)["pics"] == old
        print("selftest %s: write/verify %s, rollback %s, new cover %d KB (old %d KB)" % (i, "PASS" if good else "FAIL " + msg, "PASS" if back else "FAIL", len(data) // 1024, sum(len(p[3]) for p in old) // 1024))
        ok = ok and good and back; n += 1
        if n == 2: break
    shutil.rmtree(tmp, ignore_errors=True); print("SELFTEST " + ("PASS" if ok and n else "FAIL")); return 0 if ok and n else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true"); ap.add_argument("--limit", type=int, default=200); ap.add_argument("--only", default="")
    ap.add_argument("--rollback", nargs="?", const="all", default=None); ap.add_argument("--run", default="")
    ap.add_argument("--navidrome-db", default=""); ap.add_argument("--no-db-backup", action="store_true"); ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--routed", action="store_true", help="apply the planned new covers of the 121 held-back songs from redo\\routing.json (crops and finished outpaints); needs the owner's OK on the route-N.jpg sheets")
    ap.add_argument("--deadline", default="02:45", help="do not start or continue after this clock time (HH:MM); 'none' turns it off")
    a = ap.parse_args(); idx = index_library(LIB); run = datetime.datetime.now().strftime("%Y%m%d-%H%M%S"); only = set(a.only.split(",")) if a.only else None
    if a.selftest: return selftest(idx)
    if a.rollback is not None:
        recs = [json.loads(l) for l in open(BACKUP, encoding="utf-8") if l.strip()] if os.path.exists(BACKUP) else []
        want = set(a.rollback.split(",")) if a.rollback != "all" else None; first = {}
        for r in recs:
            if (want is None or r["id"] in want) and (not a.run or r["run"] == a.run): first.setdefault(r["id"], r)
        n = 0
        for i, r in first.items():
            p = idx.get(i) or r["path"]
            if not os.path.exists(p): continue
            pics = [(x["type"], x["mime"], x["desc"], open(x["file"], "rb").read()) for x in r["old"]]
            restore_pictures(p, pics)   # 20 Nov 2026: also when pics is empty, so a song that had no cover loses the applied one (was: "if pics:")
            log({"run": run, "event": "rollback", "id": i}); n += 1
        print("rolled back %d songs" % n); return 0
    todo, why = candidates(idx, only, a.routed)
    if not a.apply:
        print("DRY RUN: nothing written. To apply now: %d | skipped: %s" % (len(todo), ", ".join("%s %d" % kv for kv in why.items())))
        for i in todo[:10]: print("  %s -> %s" % (i, idx[i]))
        return 0
    if not a.navidrome_db and not a.no_db_backup: print("Refused: give a copy of Navidrome's database with --navidrome-db PATH (or --no-db-backup)."); return 3
    if a.deadline != "none":
        h, m = map(int, a.deadline.split(":")); now = datetime.datetime.now()
        if now.hour * 60 + now.minute >= h * 60 + m and now.hour < 5: print("Refused: past the deadline %s (the 03:00 Drive copy and quiet hours)." % a.deadline); return 4
    busy = pipeline_busy()
    if busy: print("Refused: " + busy); return 2
    holder = durable.take_lock(LOCK, "python", max_age_h=2)
    if holder: print("Another run is active (PID %d)." % holder); return 2
    if a.navidrome_db:
        dst = P("covers-apply-navidrome-db-%s.db" % run)
        import dbsnap
        dbsnap.snapshot(a.navidrome_db, dst)  # audit: dbsnap
        print("Copied the Navidrome database to " + dst)
    os.makedirs(BAK, exist_ok=True); done = failed = 0
    log({"run": run, "event": "start", "only": sorted(only) if only else None, "limit": a.limit, "candidates": len(todo)})
    for i in todo:
        if done >= a.limit: break
        if a.deadline != "none":
            h, m = map(int, a.deadline.split(":")); now = datetime.datetime.now()
            if now.hour * 60 + now.minute >= h * 60 + m and now.hour < 5: print("Stopped at the deadline."); break
        path = idx[i]; data = open(make_jpeg(i), "rb").read(); old = read_state(path)["pics"]; files = []
        for k, (ty, mi, de, da) in enumerate(old):
            fn = os.path.join(BAK, "%s.%d.%s" % (i, k, "png" if "png" in mi else "jpg")); open(fn, "wb").write(da); files.append({"type": int(ty), "mime": mi, "desc": de, "file": fn})
        with open(BACKUP, "a", encoding="utf-8") as f:
            f.write(json.dumps({"run": run, "id": i, "path": path, "old": files}, ensure_ascii=False) + "\n"); f.flush(); os.fsync(f.fileno())
        good, msg = change_one(path, data)
        log({"run": run, "event": "write" if good else "failed", "id": i, "msg": msg, "bytes": len(data)}); done += good; failed += (not good)
    print("run %s: written %d, failed %d, candidates %d" % (run, done, failed, len(todo))); return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
