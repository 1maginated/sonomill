#!/usr/bin/env python3
r"""sng02-apply.py - writes the clean song titles planned by sng02-preview.py (SNG-02, 27 Nov 2026; docs/designs/song-metadata.md).
Owner OK 27 Nov 2026: write the clean titles, keep each original YouTube title in a hidden frame, albums only when MusicBrainz confirms
them (albums are NOT written by this script yet).

Writes ONLY two frames of each MP3:
  TIT2 (Title)            = title_new from digest\sng02-plan.tsv, tiers A, B and D only (tier C waits for the owner's picks)
  TXXX:YT_TITLE           = the title the file had before the first change; written once, never overwritten
Artist, Album artist, Album, Year, cover art and the audio are left alone and checked after the write.

Safety, the albums-apply.py pattern:
  * a row is written only while the file's Title still equals the plan's title_now (else "changed since the plan")
  * before every file is changed its frames are appended (fsynced) to sng02-tags-backup.jsonl
  * after the write the file is re-read: Title as planned, YT_TITLE present, other frames, cover count and audio length unchanged;
    else it is restored at once; three failures in a row stop the run
  * refuses while the YT Playlist Sync task runs or a tagger lock is fresh
  * a consistent copy of Navidrome's database is taken before any run that is not a test batch

  python sng02-apply.py                             plan only (nothing written)
  python sng02-apply.py --apply --only ID1,ID2      test batch (at most 10, by video id)
  python sng02-apply.py --apply --yes [--limit N]   everything in tiers A, B, D
  python sng02-apply.py --rollback --run RUNID      undo one run   (or --rollback all --yes)
"""
import argparse, csv, datetime, json, os, subprocess, sys, time
from collections import Counter

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import durable                                                    # noqa: E402
import sonopaths                                                  # noqa: E402

P = lambda n: os.path.join(HERE, n)
PLAN_TSV = P(r"digest\sng02-plan.tsv")
BACKUP, LOGF, LOCK = P("sng02-tags-backup.jsonl"), P("sng02-apply-log.jsonl"), P("sng02-apply.lock")
WRITE_TIERS = ("A", "B", "D")
KEYS = ("TIT2", "TALB", "TPE1", "TPE2", "TDRC")
YT_DESC = "YT_TITLE"


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def append(path, rec):
    durable.append_line(path, json.dumps(rec, ensure_ascii=False))


def index_library(lib):
    idx = {}
    for dp, _, fs in os.walk(lib):
        for f in fs:
            if f.lower().endswith(".mp3"):
                idx.setdefault(os.path.splitext(f)[0], os.path.join(dp, f))
    return idx


def read_frames(path):
    from mutagen.id3 import ID3, ID3NoHeaderError
    try:
        t = ID3(path)
    except ID3NoHeaderError:
        t = None
    d = {k: ([str(x) for x in t[k].text] if t is not None and k in t else None) for k in KEYS}
    yt = t.getall("TXXX:" + YT_DESC) if t is not None else []
    d["YT_TITLE"] = [str(x) for x in yt[0].text] if yt else None
    d["APIC"] = len(t.getall("APIC")) if t is not None else 0
    return d


def audio_len(path):
    from mutagen.mp3 import MP3
    return MP3(path).info.length


def set_title(path, title, yt_title=None, drop_yt=False):
    """Title = `title`. yt_title: add TXXX:YT_TITLE when the file has none. drop_yt: remove it (rollback of a first change)."""
    from mutagen.id3 import ID3, ID3NoHeaderError, TIT2, TXXX
    try:
        t = ID3(path)
    except ID3NoHeaderError:
        t = ID3()
    t.delall("TIT2")
    if title is not None:
        t.add(TIT2(encoding=3, text=[title]))
    if drop_yt:
        t.delall("TXXX:" + YT_DESC)
    elif yt_title is not None and not t.getall("TXXX:" + YT_DESC):
        t.add(TXXX(encoding=3, desc=YT_DESC, text=[yt_title]))
    t.save(path, v2_version=4)


def write_checked(path, title, before):
    len0 = audio_len(path)
    yt = before["YT_TITLE"][0] if before["YT_TITLE"] else (before["TIT2"][0] if before["TIT2"] else None)
    try:
        set_title(path, title, yt_title=yt)
        nowf = read_frames(path)
        bad = [] if nowf["TIT2"] == [title] else ["TIT2"]
        if yt is not None and nowf["YT_TITLE"] != [yt]:
            bad.append("YT_TITLE")
        bad += [k for k in KEYS if k != "TIT2" and nowf[k] != before[k]]
        if nowf["APIC"] != before["APIC"]:
            bad.append("cover art count")
        if abs(audio_len(path) - len0) > 0.05:
            bad.append("audio length")
        if not bad:
            return True, "ok"
    except Exception as e:
        bad = ["error: %s" % str(e)[:100]]
    try:
        set_title(path, before["TIT2"][0] if before["TIT2"] else None, drop_yt=before["YT_TITLE"] is None)
    except Exception as e:
        bad.append("RESTORE FAILED: %s" % str(e)[:80])
    return False, "verify failed (" + ", ".join(bad) + "), restored"


def pipeline_busy():
    try:
        s = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-ScheduledTask -TaskName 'YT Playlist Sync').State"],
                           capture_output=True, text=True, timeout=30).stdout.strip()
        if s == "Running":
            return "the YT Playlist Sync task is running"
    except Exception:
        return "could not check the YT Playlist Sync task"
    for d in (HERE, str(sonopaths.MUSIC)):
        for name in ("genre-tagger.lock", "artist-tagger.lock", "album-apply.lock"):
            p = os.path.join(d, name)
            if os.path.exists(p) and time.time() - os.path.getmtime(p) < 20 * 60:
                return "a tagger's lock is fresh (" + p + ")"
    return None


def take_lock():
    holder = durable.take_lock(LOCK, "python", max_age_h=3)
    if holder:
        print("Another sng02-apply run is active (PID %d)." % holder)
        sys.exit(2)


def build_plan(lib):
    idx = index_library(lib)
    rows = list(csv.DictReader(open(PLAN_TSV, encoding="utf-8", newline=""), delimiter="\t"))
    plan, skips = [], Counter()
    for r in rows:
        tier = r["tier"]
        if tier not in WRITE_TIERS:
            skips["tier %s not written" % tier] += 1
            continue
        new = (r["title_new"] or "").strip()
        if not new or new == r["title_now"]:
            skips["no change"] += 1
            continue
        path = idx.get(r["stem"])
        if not path:
            skips["file not found"] += 1
            continue
        try:
            before = read_frames(path)
        except Exception:
            skips["unreadable tags"] += 1
            continue
        cur = (before["TIT2"] or [""])[0]
        if cur == new:
            skips["already set"] += 1
            continue
        if " ".join(cur.split()) != " ".join((r["title_now"] or "").split()):
            skips["changed since the plan"] += 1
            continue
        plan.append({"id": r["stem"], "path": path, "tier": tier, "target": new, "before": before})
    return plan, skips


def cmd_plan(a):
    plan, skips = build_plan(a.music_dir)
    print("Would write Title on %d files: %s" % (len(plan), dict(Counter(p["tier"] for p in plan))))
    print("Skipped:", dict(skips))
    for t in WRITE_TIERS:
        for p in [x for x in plan if x["tier"] == t][:3]:
            print("  %s %-11s %r -> %r" % (t, p["id"], (p["before"]["TIT2"] or [None])[0], p["target"]))
    return 0


def cmd_apply(a):
    only = [x.strip() for x in a.only.split(",") if x.strip()] if a.only else []
    test_batch = bool(only) and len(only) <= 10
    if not test_batch and not a.yes:
        print("Refused: a full run needs --yes (or use --only ID1,ID2 for a test batch of at most 10).")
        return 3
    busy = pipeline_busy()
    if busy:
        print("Refused: " + busy + ". Try again in a few minutes.")
        return 4
    take_lock()
    plan, skips = build_plan(a.music_dir)
    if only:
        plan = [p for p in plan if p["id"] in only]
    if a.limit:
        plan = plan[:a.limit]
    if not plan:
        print("Nothing to write.", dict(skips))
        return 0
    run = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    if not test_batch:
        import dbsnap
        dst = os.path.join(HERE, "agent-backups", "navidrome-db", "sng02-apply-navidrome-db-%s.db" % run)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        how = dbsnap.snapshot(str(sonopaths.NDB), dst)
        print("Copied the Navidrome database to " + dst + " (" + str(how) + ")")
    print("Run %s: writing %d files%s" % (run, len(plan), " (test batch)" if test_batch else ""), flush=True)
    append(LOGF, {"run": run, "event": "start", "files": len(plan), "test_batch": test_batch, "ts": now()})
    ok = fail = consecutive = 0
    for n, p in enumerate(plan, 1):
        append(BACKUP, {"run": run, "id": p["id"], "path": p["path"], "before": p["before"], "ts": now()})
        good, msg = write_checked(p["path"], p["target"], p["before"])
        append(LOGF, {"run": run, "event": "write" if good else "failed", "id": p["id"], "tier": p["tier"],
                      "old": p["before"]["TIT2"], "new": [p["target"]], "msg": msg})
        if good:
            ok += 1
            consecutive = 0
        else:
            fail += 1
            consecutive += 1
            print("FAILED %s: %s" % (p["id"], msg), flush=True)
        if n % 200 == 0 or n == len(plan):
            print("[%d/%d] ok %d failed %d" % (n, len(plan), ok, fail), flush=True)
        if consecutive >= 3:
            print("Three failures in a row, stopping.")
            break
    append(LOGF, {"run": run, "event": "end", "ok": ok, "failed": fail, "ts": now()})
    print("Done: %d written, %d failed. Undo with:  python sng02-apply.py --rollback --run %s" % (ok, fail, run))
    return 0 if not fail else 5


def cmd_rollback(a):
    busy = pipeline_busy()
    if busy:
        print("Refused: " + busy + ".")
        return 4
    take_lock()
    if not os.path.exists(BACKUP):
        print("No backup file yet; nothing to roll back.")
        return 0
    first = {}
    for line in open(BACKUP, encoding="utf-8"):
        try:
            j = json.loads(line)
        except ValueError:
            continue
        if a.run and j["run"] != a.run:
            continue
        first.setdefault(j["id"], j)                      # the FIRST backup of a song is its state before that run
    ids = None if a.rollback in ("all", "") else {x.strip() for x in a.rollback.split(",") if x.strip()}
    todo = [j for i, j in first.items() if ids is None or i in ids]
    if not a.run and ids is None and not a.yes:
        print("%d songs would get their original Title back. Add --yes to do it." % len(todo))
        return 0
    run = "rollback-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    n = 0
    for j in todo:
        if not os.path.exists(j["path"]):
            print("missing: " + j["path"])
            continue
        try:
            old = j["before"]["TIT2"]
            set_title(j["path"], old[0] if old else None, drop_yt=j["before"].get("YT_TITLE") is None)
            n += 1
            append(LOGF, {"run": run, "event": "rollback", "id": j["id"], "restored": old})
        except Exception as e:
            print("failed %s: %s" % (j["id"], str(e)[:100]))
    print("Restored %d songs. Navidrome picks them up at its next scan (every 2 min)." % n)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--music-dir", default=str(sonopaths.LIB))
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--rollback", nargs="?", const="all", default=None)
    ap.add_argument("--run", default="")
    a = ap.parse_args(argv)
    if a.rollback is not None:
        return cmd_rollback(a)
    return cmd_apply(a) if a.apply else cmd_plan(a)


if __name__ == "__main__":
    sys.exit(main())
