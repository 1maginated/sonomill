r"""genre-api-apply.py: adds API-derived specific genres (MusicBrainz / Last.fm, from genre-api-proposals.tsv) to the Genre frame (TCON) of MP3s.
Only the genre frame changes; it keeps the current genres and ADDS the new ones. Title, artist, album, year, cover art and every other frame are left alone.

Steps: drops 18 reviewed-out songs (wrong artist match), fixes capitalisation (R&B, Hip Hop), keeps an added genre only if at least 3 songs get it -> genre-api-final.tsv.

Safety (same pattern as artist-tagger.py):
  * Dry run unless --apply. --apply needs a copy of Navidrome's database: --navidrome-db PATH (or --no-db-backup).
  * A song is skipped if its genres in the file differ from the proposal's "current" (something else changed them since).
  * Before each file is changed its old genres go to genre-api-tags-backup.jsonl (flushed to disk). After the write the file is re-read: genres as planned, other frames and audio length unchanged; a failed check restores the file at once.
  * --rollback all | ID1,ID2 | --run RUNID   restores from the backup.   --selftest does write -> verify -> rollback on COPIES of two songs.
  * Refuses to run while the YT Playlist Sync task is running or the genre tagger's lock is fresh. Every action is logged to genre-api-apply-log.jsonl. Per-run cap --limit (default 200).
usage: python -m sonomill.tags.genre_api_apply                       dry run: summary + genre-api-final.tsv
       python -m sonomill.tags.genre_api_apply --selftest
       python -m sonomill.tags.genre_api_apply --apply --only ID1,ID2 --no-db-backup      test batch
       python -m sonomill.tags.genre_api_apply --apply --limit 200 --navidrome-db PATH
"""
import sonomill.tags  # noqa: F401,E402  (puts the app folder, where sonopaths lives, on the import path)
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import sys, os, re, csv, json, time, argparse, shutil, datetime, subprocess, collections, tempfile
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

ROOT, LIB = str(_sp.NAV), str(_sp.LIB)
from sonomill.core import durable
P = lambda n: os.path.join(ROOT, n)
PROPOSALS, FINAL, BACKUP, LOGF, LOCK = P("genre-api-proposals.tsv"), P("genre-api-final.tsv"), P("genre-api-tags-backup.jsonl"), P("genre-api-apply-log.jsonl"), P("genre-api-apply.lock")
MIN_SONGS = 3
EXCLUDE = {a.casefold() for a in ("Imogen Heap", "Jack Harlow", "Quandale Dingle", "LSD", "Cartoon", "Destroy Lonely", "MC Virgins", "Baby Tate",
                                  "Steve Lacy", "Weedmane", "Neovaii", "Shady", "Hollis", "Roar", "КАТЯ ЛЕЛЬ")}
SAME_FRAMES = ("TIT2", "TPE1", "TPE2", "TALB", "TDRC")


def pretty(g):
    out = []
    for w in g.replace(" and ", " & ").split(" "):
        lw = w.lower()
        out.append("R&B" if lw == "r&b" else lw if lw in ("of", "&") else "-".join(p.capitalize() for p in w.split("-")))
    return " ".join(out)


def build_final():
    rows = list(csv.DictReader(open(PROPOSALS, encoding="utf-8"), delimiter="\t"))
    dropped, kept = [], []
    for r in rows:
        if r["artist"].casefold() in EXCLUDE: dropped.append(r)
        else: kept.append(r)
    cnt = collections.Counter(pretty(g) for r in kept for g in r["added"].split(", ") if g)
    final, rare = [], set()
    for r in kept:
        cur = [g.strip() for g in r["current_genres"].split(",") if g.strip()]
        add = []
        for g in (pretty(x) for x in r["added"].split(", ") if x):
            if cnt[g] >= MIN_SONGS: add.append(g)
            else: rare.add(g)
        if add: final.append([r["id"], r["artist"], r["title"], ", ".join(cur), ", ".join(cur + add), ", ".join(add)])
    with open(FINAL, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t"); w.writerow(["id", "artist", "title", "current_genres", "proposed_genres", "added"]); w.writerows(final)
    new_names = sorted({g for r in final for g in r[5].split(", ")})
    print("proposals read: %d | dropped as reviewed-out: %d songs (%s)" % (len(rows), len(dropped), ", ".join(sorted({r['artist'] for r in dropped}))))
    print("genre names dropped for having fewer than %d songs: %d | final songs: %d | distinct new genre names: %d" % (MIN_SONGS, len(rare), len(final), len(new_names)))
    print("new genre names: " + ", ".join(new_names))
    return final


def index_library(lib):
    idx = {}
    for dp, _, fs in os.walk(lib):
        for f in fs:
            if f.lower().endswith(".mp3"): idx[os.path.splitext(f)[0]] = os.path.join(dp, f)
    return idx


def read_state(path):
    from mutagen.id3 import ID3
    from mutagen.mp3 import MP3
    t = ID3(path)
    st = {k: [str(x) for x in t[k].text] if k in t else None for k in SAME_FRAMES}
    st["TCON"] = [str(x) for x in t["TCON"].text] if "TCON" in t else []
    st["APIC"] = len(t.getall("APIC"))
    st["len"] = MP3(path).info.length
    return st


def write_genres(path, genres):
    from mutagen.id3 import ID3, ID3NoHeaderError, TCON
    try: t = ID3(path)
    except ID3NoHeaderError: t = ID3()
    t.delall("TCON")
    if genres: t.add(TCON(encoding=3, text=list(genres)))
    t.save(path, v2_version=4)


def log(rec):
    rec["ts"] = datetime.datetime.now().isoformat(timespec="seconds"); durable.append_line(LOGF, json.dumps(rec, ensure_ascii=False))


def backup(run, i, path, old):
    with open(BACKUP, "a", encoding="utf-8") as f:
        f.write(json.dumps({"run": run, "id": i, "path": path, "old": old}, ensure_ascii=False) + "\n"); f.flush(); os.fsync(f.fileno())


def change_one(path, old, new):
    """write + verify; restores and returns (False, why) on a failed check."""
    before = read_state(path)
    write_genres(path, new)
    after = read_state(path)
    bad = [k for k in SAME_FRAMES + ("APIC",) if before[k] != after[k]]
    if after["TCON"] != list(new): bad.append("TCON")
    if abs(before["len"] - after["len"]) > 0.05: bad.append("length")
    if bad:
        write_genres(path, old); return False, "check failed: " + ",".join(bad) + " (restored)"
    return True, "ok"


def pipeline_busy():
    try:
        s = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-ScheduledTask -TaskName 'YT Playlist Sync').State"], capture_output=True, text=True, timeout=30).stdout.strip()
        if s == "Running": return "the YT Playlist Sync task is running"
    except Exception: return "could not check the YT Playlist Sync task"
    for d in (ROOT, str(_sp.MUSIC)):
        p = os.path.join(d, "genre-tagger.lock")
        if os.path.exists(p) and time.time() - os.path.getmtime(p) < 20 * 60: return "the genre tagger's lock is fresh (" + p + ")"
    return None


def selftest(final, idx):
    tmp = tempfile.mkdtemp(prefix="genre-api-selftest-"); ok = True; n = 0
    for r in final:
        if r[0] not in idx: continue
        dst = os.path.join(tmp, r[0] + ".mp3"); shutil.copy2(idx[r[0]], dst)
        old = read_state(dst)["TCON"]; new = [g.strip() for g in r[4].split(",")]
        good, msg = change_one(dst, old, new); write_genres(dst, old); back = read_state(dst)["TCON"] == old
        print("selftest %s: write/verify %s, rollback %s" % (r[0], "PASS" if good else "FAIL " + msg, "PASS" if back else "FAIL")); ok = ok and good and back; n += 1
        if n == 2: break
    shutil.rmtree(tmp, ignore_errors=True); print("SELFTEST " + ("PASS" if ok and n else "FAIL")); return 0 if ok and n else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true"); ap.add_argument("--limit", type=int, default=200); ap.add_argument("--only", default="")
    ap.add_argument("--rollback", nargs="?", const="all", default=None); ap.add_argument("--run", default="")
    ap.add_argument("--navidrome-db", default=""); ap.add_argument("--no-db-backup", action="store_true"); ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    final = build_final(); idx = index_library(LIB); run = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    if a.selftest: return selftest(final, idx)
    if a.rollback is not None:
        recs = [json.loads(l) for l in open(BACKUP, encoding="utf-8") if l.strip()] if os.path.exists(BACKUP) else []
        want = {x for x in a.rollback.split(",")} if a.rollback != "all" else None
        first = {}
        for r in recs:
            if (want is None or r["id"] in want) and (not a.run or r["run"] == a.run): first.setdefault(r["id"], r)
        for i, r in first.items():
            if os.path.exists(r["path"]): write_genres(r["path"], r["old"]); log({"run": run, "event": "rollback", "id": i, "genres": r["old"]})
        print("rolled back %d songs" % len(first)); return 0
    if not a.apply:
        print("DRY RUN: nothing written. First 10 changes:")
        for r in final[:10]: print("  %s | %s -> %s" % (r[1], r[3], r[4]))
        missing = sum(1 for r in final if r[0] not in idx); print("songs not found in library: %d" % missing); return 0
    if not a.navidrome_db and not a.no_db_backup: print("Refused: give a copy of Navidrome's database with --navidrome-db PATH (or --no-db-backup)."); return 3
    busy = pipeline_busy()
    if busy: print("Refused: " + busy); return 2
    holder = durable.take_lock(LOCK, "python", max_age_h=2)
    if holder: print("Another run is active (PID %d)." % holder); return 2
    if a.navidrome_db:
        dst = P("genre-api-navidrome-db-%s.db" % run)
        from sonomill.core import dbsnap
        dbsnap.snapshot(a.navidrome_db, dst)  # audit: dbsnap
        print("Copied the Navidrome database to " + dst)
    only = set(a.only.split(",")) if a.only else None; done = skipped = failed = 0
    from sonomill.tags import ownership   # roadmap 48c (18 Dec 2026): the switch covers genre API writes too
    may_write = ownership.writable_filter(LIB)
    log({"run": run, "event": "start", "only": sorted(only) if only else None, "limit": a.limit})
    for r in final:
        if only and r[0] not in only: continue
        if done >= a.limit: break
        path = idx.get(r[0])
        if not path: skipped += 1; log({"run": run, "event": "skip", "id": r[0], "msg": "file not found"}); continue
        if not may_write(path): skipped += 1; log({"run": run, "event": "skip", "id": r[0], "msg": "song Sonomill didn't add (Library > Overview switch is off)"}); continue
        old = read_state(path)["TCON"]; cur = [g.strip() for g in r[3].split(",") if g.strip()]   # 20 Nov 2026: "" used to give [''] and skip every genre-less song
        oldset = {g.casefold() for g in old}
        add = [g.strip() for g in r[5].split(",") if g.strip() and g.strip().casefold() not in oldset]
        if not add: skipped += 1; continue
        if not {g.casefold() for g in cur} <= oldset: skipped += 1; log({"run": run, "event": "skip", "id": r[0], "msg": "proposal's current genres are not all in the file", "file": old}); continue
        new = old + add   # keeps whatever the file has now (styles such as Slowed + Reverb, Gym) and adds the new genres
        backup(run, r[0], path, old)
        good, msg = change_one(path, old, new)
        log({"run": run, "event": "write" if good else "failed", "id": r[0], "old": old, "new": new, "msg": msg}); done += good; failed += (not good)
    print("run %s: written %d, skipped %d, failed %d" % (run, done, skipped, failed)); return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
