r"""Phase 3: artist tag writer (dry run by default). Writes ONLY these ID3v2.4 frames into the MP3s: Artist (TPE1, multi-valued), Album artist (TPE2),
Remixed by (TPE4, only for slowed / sped-up / remix / edit files whose editor is not the artist) and UPLOADER (TXXX, a copy of today's Artist, never overwritten).
Title, album, year, cover art and every other frame are left alone. Songs the system is not sure about keep the uploader as Artist.

Who gets written (decisions, in this order of priority): your answers in artist-web-review.tsv (column "correct artist (yours)"; several artists separated by ";", primary first;
"-" means leave the song alone; artist-corrections.tsv, the real artists typed in the 100-song check, wins over these) > web-lookup answers at verified or likely2 (artist-web.jsonl) > evidence tier verified (artist-evidence.jsonl; an evidence likely2 song is written only once a web answer at verified or likely2 exists for it).

Safety:
  * Dry run unless --apply. Nothing is written without --apply, and --apply refuses to run until you have signed off the 100-song check:
        python -m sonomill.tags.artist_tagger --approve "100-song check done, 96 of 100 right"       (creates artist-tagger-approved.json)
    Exception: a small test batch of at most 10 songs chosen with --only ID1,ID2,... (to confirm that Navidrome lists multi-valued artists as separate artists).
  * Before every file is changed its current values are appended to artist-tags-backup.jsonl (flushed to disk first). After the write the file is re-read and checked
    (frames as planned, other frames and the audio length unchanged); a failed check restores the file from the backup at once.
  * --rollback restores from that backup:  --rollback all | --rollback ID1,ID2 | --rollback --run RUNID
  * Every action goes to artist-tagger-log.jsonl (run id, song, old value, new value). Per-run cap (--limit, default 200). Unchanged files are not touched.
  * Refuses to apply while the YT Playlist Sync task is running or the genre tagger's lock is fresh (both write tags to the same files).
  * --apply also needs a copy of Navidrome's database:  --navidrome-db PATH   (or --no-db-backup to say you have decided to go without).
  * --selftest runs write -> verify -> rollback on COPIES of two songs in a temp folder and reports PASS or FAIL; it never touches the library.
usage: python -m sonomill.tags.artist_tagger                 dry run: summary + artist-tagger-plan.tsv
       python -m sonomill.tags.artist_tagger --selftest
       python -m sonomill.tags.artist_tagger --apply --only ID1,ID2,ID3 --no-db-backup      test batch
       python -m sonomill.tags.artist_tagger --apply --limit 200 --navidrome-db D:\path\navidrome.db
"""
import sonomill.tags  # noqa: F401,E402  (puts the app folder, where sonopaths lives, on the import path)
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import sys, os, re, io, csv, json, time, argparse, shutil, datetime, subprocess, importlib.util, atexit
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

ROOT = str(_sp.NAV)
LIB = str(_sp.LIB)
from sonomill.core import durable
P = lambda n: os.path.join(ROOT, n)
BACKUP, LOGF, PLAN, APPROVAL, LOCK = P("artist-tags-backup.jsonl"), P("artist-tagger-log.jsonl"), P("artist-tagger-plan.tsv"), P("artist-tagger-approved.json"), P("artist-tagger.lock")
REVIEW_TSV, EVID, WEB = P("artist-web-review.tsv"), P("artist-evidence.jsonl"), P("artist-web.jsonl")
KEYS = ("TPE1", "TPE2", "TPE4", "UPLOADER")
KEEP = ("TIT2", "TALB", "TDRC")
BAD = {"unknown", "unknownartist", "various", "variousartists", "va", "none", "n/a", "na"}

from sonomill.tags.artist_names import fold, same


# ----------------------------------------------------------------------------- decisions
def read_any(path):
    b = open(path, "rb").read()
    if b.startswith((b"\xff\xfe", b"\xfe\xff")): return b.decode("utf-16")
    try: return b.decode("utf-8-sig")
    except UnicodeDecodeError: return b.decode("cp1252")


CORRECTIONS = P("artist-corrections.tsv")


def _answers_from(path, out):
    if not os.path.exists(path): return
    rows = list(csv.reader(io.StringIO(read_any(path)), delimiter="\t"))
    if not rows or "id" not in rows[0] or "correct artist (yours)" not in rows[0]: return
    ii, ai = rows[0].index("id"), rows[0].index("correct artist (yours)")
    for c in rows[1:]:
        if len(c) > ai and c[ai].strip(): out[c[ii].strip()] = c[ai].strip()


def load_answers():
    out = {}
    _answers_from(REVIEW_TSV, out)
    _answers_from(CORRECTIONS, out)       # real artists typed in the 100-song check win over the review sheet
    return out


def jl(path):
    d = {}
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            try: j = json.loads(line); d[j["id"]] = j
            except ValueError: pass
    return d


def dedupe(names):
    out = []
    for n in names:
        n = (n or "").strip()
        if n and not any(fold(n) == fold(o) for o in out): out.append(n)
    return out


def decisions():
    ev, web, ans = jl(EVID), jl(WEB), load_answers()
    dec = {}
    for i, r in ev.items():
        if r["tier"] == "verified" and r.get("primary"):        # evidence likely2 is held back until the web lookup answers it (decided 19 Oct)
            dec[i] = dict(artists=dedupe([r["primary"]] + list(r.get("featured") or [])), editor=r.get("editor") or "", mod=bool(r.get("versions")),
                          tier="evidence:" + r["tier"], title=r["title"], uploader=r["uploader"])
    for i, r in web.items():
        g = r["g"]
        if r.get("tier_v2") in ("verified", "likely2") and g.get("accepted") and g.get("primary"):
            try: pj = json.loads(r.get("raw") or "{}")
            except ValueError: pj = {}
            dec[i] = dict(artists=dedupe(g.get("artists") or [g["primary"]]), editor=pj.get("remixer") or "", mod=(pj.get("version") or "original") not in ("original", ""),
                          tier="web:" + r["tier_v2"], title=r["title"], uploader=r["uploader"])
    skipped_answers = 0
    for i, a in ans.items():
        if a.strip().lower() in ("-", "skip", "keep"): dec.pop(i, None); skipped_answers += 1; continue
        rm = re.search(r"\s*@remix\s+(.+)$", a, re.I); remix = rm.group(1).strip() if rm else ""   # "Artist; Artist @remix Editor"
        if rm: a = a[:rm.start()]
        names = dedupe(re.split(r"\s*[;|]\s*", a))
        if not names: continue
        base = dec.get(i)
        if not base:
            r = web.get(i); e = ev.get(i); pj = {}
            if r:
                try: pj = json.loads(r.get("raw") or "{}")
                except ValueError: pj = {}
            base = dict(editor=(pj.get("remixer") or (e or {}).get("editor") or ""),
                        mod=((pj.get("version") or "original") not in ("original", "")) or bool((e or {}).get("versions")),
                        title=(r or e or {}).get("title", ""), uploader=(r or e or {}).get("uploader", ""))
        dec[i] = dict(base, artists=names, tier="review", **({"editor": remix, "mod": True} if remix else {}))
    return dec, skipped_answers


def sane(d):
    a = d["artists"]
    if not a: return "no artist"
    for n in a:
        if fold(n) in BAD or len(n) > 100 or "http" in n.lower(): return "implausible name: " + n[:30]
    if d.get("title") and fold(a[0]) == fold(d["title"]) and not same(d.get("uploader", ""), a[0]): return "artist equals the song title"
    return None


# ----------------------------------------------------------------------------- file tags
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
    return {"TPE1": lst("TPE1"), "TPE2": lst("TPE2"), "TPE4": lst("TPE4"), "UPLOADER": lst("TXXX:UPLOADER"), "SONOMILL_UPLOADER": lst("TXXX:SONOMILL_UPLOADER"), "TIT2": lst("TIT2"), "TALB": lst("TALB"), "TDRC": lst("TDRC")}


def audio_len(path):
    from mutagen.mp3 import MP3
    return MP3(path).info.length


def wanted(frames, d):
    w = {"TPE1": d["artists"], "TPE2": [d["artists"][0]]}
    if d.get("editor") and d.get("mod") and not same(d["editor"], d["artists"][0]): w["TPE4"] = [d["editor"]]
    # 9 Dec 2026: a download tagclean.py split keeps its channel in SONOMILL_UPLOADER; that, not the split Artist, is the uploader
    up = frames.get("SONOMILL_UPLOADER") or frames["TPE1"]
    if frames["UPLOADER"] is None and up: w["UPLOADER"] = ["; ".join(up)]
    return {k: v for k, v in w.items() if frames[k] != v}


def set_frames(path, values):
    """values: key -> list of strings, or None to delete that frame."""
    from mutagen.id3 import ID3, ID3NoHeaderError, TPE1, TPE2, TPE4, TXXX
    try: t = ID3(path)
    except ID3NoHeaderError: t = ID3()
    for k, v in values.items():
        frame = "TXXX:UPLOADER" if k == "UPLOADER" else k
        t.delall(frame)
        if v is None: continue
        if k == "UPLOADER": t.add(TXXX(encoding=3, desc="UPLOADER", text=list(v)))
        else: t.add({"TPE1": TPE1, "TPE2": TPE2, "TPE4": TPE4}[k](encoding=3, text=list(v)))
    t.save(path, v2_version=4)          # other frames (cover art etc.) are kept


def write_checked(path, want, before):
    """Writes, re-reads and verifies. Returns (ok, message); on a failed check the file is restored from `before`."""
    len0 = audio_len(path)
    try:
        set_frames(path, want)
        now = read_frames(path)
        bad = [k for k in want if now[k] != want[k]]
        bad += [k for k in KEYS + KEEP if k not in want and now[k] != before[k]]
        if abs(audio_len(path) - len0) > 0.05: bad.append("audio length")
        if not bad: return True, "ok"
    except Exception as e:
        bad = ["error: %s" % str(e)[:100]]
    try: set_frames(path, {k: before[k] for k in KEYS})
    except Exception as e: bad.append("RESTORE FAILED: %s" % str(e)[:80])
    return False, "verify failed (" + ", ".join(bad) + "), restored"


# ----------------------------------------------------------------------------- logs, lock, gates
def append(path, rec):
    durable.append_line(path, json.dumps(rec, ensure_ascii=False))          # fsynced; repairs a torn last line left by a power cut


def take_lock():
    holder = durable.take_lock(LOCK, "python", max_age_h=2)                  # PID + start time: a reused PID after a restart is not a live run
    if holder: print("Another artist-tagger run is active (PID %d)." % holder); sys.exit(2)


def recover_interrupted():
    """If the last run died mid-write (power cut, kill, crash), the song it was on has a BACKUP record but no 'write'/'failed' log record.
    Its tags may be half-written: if the file no longer opens as MP3 with readable tags, restore the original frames from the backup. Safe to repeat."""
    try:
        if not os.path.exists(BACKUP) or not os.path.exists(LOGF): return
        logged, lastrun = set(), None
        for line in open(LOGF, encoding="utf-8", errors="replace"):
            try: j = json.loads(line)
            except ValueError: continue
            if j.get("event") in ("write", "failed", "recovered") and j.get("id"): logged.add((j.get("run"), j["id"]))
        pend = []
        for line in open(BACKUP, encoding="utf-8", errors="replace"):
            try: j = json.loads(line)
            except ValueError: continue
            if (j.get("run"), j["id"]) not in logged: pend.append(j)
        for j in pend[-5:]:                                                  # a crash interrupts at most the one in-flight song; look at the last few to be safe
            p = j["path"]
            if not os.path.exists(p): continue
            try: audio_len(p); read_frames(p); good = True
            except Exception: good = False
            if not good:
                try: set_frames(p, {k: j["before"][k] for k in KEYS}); msg = "restored original tags after an interrupted write"
                except Exception as e: msg = "RESTORE FAILED: %s" % str(e)[:80]
                print("artist-tagger: " + j["id"] + ": " + msg)
                append(LOGF, {"run": j.get("run"), "event": "recovered", "id": j["id"], "msg": msg})
            else:
                append(LOGF, {"run": j.get("run"), "event": "recovered", "id": j["id"], "msg": "file readable after interruption; the next run re-checks its frames"})
    except Exception as e:
        print("artist-tagger: crash recovery check skipped: " + str(e)[:100])


def pipeline_busy(skip_task=False):
    try:
        s = "" if skip_task else subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-ScheduledTask -TaskName 'YT Playlist Sync').State"], capture_output=True, text=True, timeout=30).stdout.strip()
        if s == "Running": return "the YT Playlist Sync task is running"
    except Exception: return "could not check the YT Playlist Sync task"
    for d in (ROOT, str(_sp.MUSIC)):
        p = os.path.join(d, "genre-tagger.lock")
        if os.path.exists(p) and time.time() - os.path.getmtime(p) < 20 * 60: return "the genre tagger's lock is fresh (" + p + ")"
    return None


def approved():
    try: return bool(json.load(open(APPROVAL, encoding="utf-8")).get("approved"))
    except Exception: return False


# ----------------------------------------------------------------------------- plan
def build_plan(lib, tiers=None, new_only=False):
    dec, skipped_answers = decisions()
    idx = index_library(lib)
    from sonomill.tags import ownership   # roadmap 48c (18 Dec 2026): the switch covers the artist writer too
    may_write = ownership.writable_filter(lib)
    plan, skips = [], {}
    order = {"review": 0, "evidence:verified": 1, "web:verified": 2, "evidence:likely2": 3, "web:likely2": 4}
    for i, d in sorted(dec.items(), key=lambda kv: (order.get(kv[1]["tier"], 9), kv[0])):
        if tiers and d["tier"] not in tiers: skips.setdefault("tier not selected", []).append(i); continue
        why = sane(d)
        if why: skips.setdefault(why.split(":")[0], []).append(i); continue
        path = idx.get(i)
        if not path: skips.setdefault("file not in library", []).append(i); continue
        if not may_write(path): skips.setdefault("song Sonomill didn't add (Library > Overview switch is off)", []).append(i); continue
        try: fr = read_frames(path)
        except Exception as e: skips.setdefault("unreadable file", []).append(i); continue
        if new_only and fr["UPLOADER"] is not None and d["tier"] != "review":
            skips.setdefault("already processed (new-only)", []).append(i); continue
        w = wanted(fr, d)
        if not w: skips.setdefault("already as planned", []).append(i); continue
        plan.append(dict(id=i, path=path, d=d, before=fr, want=w))
    return plan, skips, len(dec), skipped_answers


def TIERS(a):
    t = {x.strip() for x in a.tiers.split(",") if x.strip()}
    tf = a.tiers_file
    if tf and os.path.exists(tf):
        for line in read_any(tf).splitlines():
            t |= {x for x in re.split(r"[,\s]+", line.split("#")[0]) if x}
    if t or tf: t.add("review")    # your own answers and the 100-song-check corrections are always written; a missing or empty --tiers-file means review only, never "all tiers"
    return t or None


def show(v): return "(none)" if v is None else " ; ".join(v)


def cmd_plan(a):
    plan, skips, n_dec, sk_ans = build_plan(a.music_dir, TIERS(a), a.new_only)
    by = {}
    for p in plan: by[p["d"]["tier"]] = by.get(p["d"]["tier"], 0) + 1
    print("Decisions: %d songs (verified/likely2 from the evidence and the web lookup, plus your review answers; %d review answers say leave alone)" % (n_dec, sk_ans))
    print("Would change %d files: %s" % (len(plan), ", ".join("%s %d" % (k, v) for k, v in sorted(by.items())) or "-"))
    for k, v in sorted(skips.items()): print("  not written (%s): %d" % (k, len(v)))
    with open(PLAN, "w", encoding="utf-8", newline="") as f:
        f.write("\t".join(["id", "decision", "title", "uploader", "Artist now", "Artist new", "Album artist new", "Remixed by new", "UPLOADER new"]) + "\n")
        for p in plan:
            w, d = p["want"], p["d"]
            f.write("\t".join(str(x).replace("\t", " ") for x in [p["id"], d["tier"], d.get("title", ""), d.get("uploader", ""), show(p["before"]["TPE1"]), show(w.get("TPE1")) if "TPE1" in w else "(unchanged)",
                                                             show(w.get("TPE2")) if "TPE2" in w else "(unchanged)", show(w.get("TPE4")) if "TPE4" in w else "", show(w.get("UPLOADER")) if "UPLOADER" in w else ""]) + "\n")
    print("Full plan: " + PLAN)
    print("\nFirst examples (Artist now -> Artist new | Album artist | Remixed by):")
    for p in plan[:12]:
        w = p["want"]; print("  %-11s %-18s %s -> %s | %s | %s" % (p["id"], p["d"]["tier"], show(p["before"]["TPE1"])[:28], show(w.get("TPE1", p["before"]["TPE1"]))[:34], show(w.get("TPE2"))[:22] if "TPE2" in w else "same", show(w.get("TPE4")) if "TPE4" in w else "-"))
    return plan


def cmd_apply(a):
    only = [x.strip() for x in a.only.split(",") if x.strip()] if a.only else []
    test_batch = bool(only) and len(only) <= 10
    if not test_batch and not approved():
        print("Refused: no sign-off yet. After the 100-song check run:  python -m sonomill.tags.artist_tagger --approve \"note\"   (or try a test batch with --only ID1,ID2,... , at most 10 songs)."); return 3
    if not test_batch and not a.navidrome_db and not a.no_db_backup:
        print("Refused: give a copy of Navidrome's database with --navidrome-db PATH (or --no-db-backup if you have decided to go without)."); return 3
    busy = pipeline_busy(a.from_pipeline)
    if busy:
        print(("Skipped (will retry next run): " if a.from_pipeline else "Refused: ") + busy + ". Try again in a few minutes."); return 0 if a.from_pipeline else 4
    take_lock()
    recover_interrupted()
    plan, skips, n_dec, _ = build_plan(a.music_dir, TIERS(a), a.new_only)
    if only: plan = [p for p in plan if p["id"] in only]
    plan = plan[:a.limit]
    if not plan: print("Nothing to write."); return 0
    run = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    if a.navidrome_db and not test_batch:
        from sonomill.core import dbsnap   # audit: consistent snapshot via the SQLite backup API instead of copying db, -wal and -shm separately
        dst = P("artist-tags-navidrome-db-%s.db" % run); how = dbsnap.snapshot(a.navidrome_db, dst); print("Copied the Navidrome database to " + dst + " (" + how + ")")
    print("Run %s: writing %d files%s" % (run, len(plan), " (test batch)" if test_batch else ""))
    append(LOGF, {"run": run, "event": "start", "files": len(plan), "test_batch": test_batch, "ts": datetime.datetime.now().isoformat(timespec="seconds")})
    ok = fail = consecutive = 0
    for n, p in enumerate(plan, 1):
        append(BACKUP, {"run": run, "id": p["id"], "path": p["path"], "before": p["before"], "ts": datetime.datetime.now().isoformat(timespec="seconds")})
        good, msg = write_checked(p["path"], p["want"], p["before"])
        append(LOGF, {"run": run, "event": "write" if good else "failed", "id": p["id"], "decision": p["d"]["tier"], "old": {k: p["before"][k] for k in p["want"]}, "new": p["want"], "msg": msg})
        if good: ok += 1; consecutive = 0
        else: fail += 1; consecutive += 1
        print("[%3d/%d] %-11s %-18s %s -> %s %s" % (n, len(plan), p["id"], p["d"]["tier"], show(p["before"]["TPE1"])[:26], show(p["want"].get("TPE1", p["before"]["TPE1"]))[:32], "" if good else "  FAILED: " + msg), flush=True)
        if consecutive >= 3: print("Three failures in a row, stopping."); break
    append(LOGF, {"run": run, "event": "end", "ok": ok, "failed": fail, "ts": datetime.datetime.now().isoformat(timespec="seconds")})
    print("Done: %d written, %d failed. Undo with:  python -m sonomill.tags.artist_tagger --rollback --run %s" % (ok, fail, run))
    print("Next: let Navidrome rescan, check the artist list and the play counts (207 plays on 114 songs on 17 Oct), and apply large batches before 3:00 AM so the nightly Drive copy sees one batch.")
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
        latest.setdefault(j["id"], j)                  # the FIRST backup of a song is its original state
    ids = None if a.rollback in ("all", "") else {x.strip() for x in a.rollback.split(",") if x.strip()}
    todo = [j for i, j in latest.items() if ids is None or i in ids]
    if not a.run and ids is None and not a.yes: print("%d songs would be restored to their original tags. Add --yes to do it." % len(todo)); return 0
    run = "rollback-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S"); n = 0
    for j in todo:
        if not os.path.exists(j["path"]): print("missing: " + j["path"]); continue
        try:
            set_frames(j["path"], {k: j["before"][k] for k in KEYS}); n += 1
            append(LOGF, {"run": run, "event": "rollback", "id": j["id"], "restored": {k: j["before"][k] for k in KEYS}})
        except Exception as e: print("failed %s: %s" % (j["id"], str(e)[:100]))
    print("Restored %d songs. Let Navidrome rescan." % n); return 0


def cmd_selftest(a):
    src = index_library(a.music_dir)
    tmp = P("artist-tagger-selftest")
    shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
    ok_all = True
    picks = [i for i in sorted(src) if os.path.getsize(src[i]) < 12_000_000][:2]
    for i in picks:
        dst = os.path.join(tmp, i + ".mp3"); shutil.copy2(src[i], dst)
        before = read_frames(dst); len0 = audio_len(dst); size0 = os.path.getsize(dst)
        d = dict(artists=["Test Artist", "Guest Artist"], editor="Test Editor", mod=True)
        want = wanted(before, d)
        good, msg = write_checked(dst, want, before)
        now = read_frames(dst)
        multi = now["TPE1"] == ["Test Artist", "Guest Artist"] and now["TPE2"] == ["Test Artist"] and now["TPE4"] == ["Test Editor"] and (now["UPLOADER"] or [""])[0].startswith(("; ".join(before["TPE1"] or [])[:10]))
        set_frames(dst, {k: before[k] for k in KEYS})
        back = read_frames(dst); restored = back == before and abs(audio_len(dst) - len0) < 0.05
        print("%s: write+verify %s | frames as planned %s | rollback restores the original %s | size %d -> %d" % (i, "ok" if good else "FAILED " + msg, "yes" if multi else "NO", "yes" if restored else "NO", size0, os.path.getsize(dst)))
        ok_all = ok_all and good and multi and restored
    shutil.rmtree(tmp, ignore_errors=True)
    print("SELFTEST " + ("PASS" if ok_all and picks else "FAIL")); return 0 if ok_all and picks else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--music-dir", default=LIB)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=200)
    ap.add_argument("--only", default="")
    ap.add_argument("--tiers", default="", help="only these decision tiers, e.g. evidence:verified,web:verified (default: all)")
    ap.add_argument("--approve", default=None, metavar="NOTE")
    ap.add_argument("--rollback", nargs="?", const="all", default=None)
    ap.add_argument("--run", default="")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--navidrome-db", default="")
    ap.add_argument("--no-db-backup", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--new-only", action="store_true", help="only songs that have no UPLOADER frame yet (never processed), plus review answers")
    ap.add_argument("--from-pipeline", action="store_true", help="called from task-wrapper.ps1: do not refuse because the sync task is running")
    ap.add_argument("--tiers-file", default="", help="file with the allowed decision tiers (one or more per line, # comments); review is always allowed")
    a = ap.parse_args()
    if a.approve is not None:
        durable.atomic_write_json(APPROVAL, {"approved": True, "note": a.approve, "date": datetime.datetime.now().isoformat(timespec="seconds")}); print("Sign-off recorded in " + APPROVAL); return 0
    if a.selftest: return cmd_selftest(a)
    if a.rollback is not None: return cmd_rollback(a)
    if a.apply: return cmd_apply(a)
    cmd_plan(a); print("\nDry run: no file was changed. Add --apply to write (see the notes at the top of this script)."); return 0


if __name__ == "__main__":
    sys.exit(main())
