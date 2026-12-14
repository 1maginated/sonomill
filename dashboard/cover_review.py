"""cover_review.py: approve / skip page for the new outpainted covers (30 Oct 2026).
Only records the owner's decisions in D:\\Music\\covers\\review-decisions.json and writes the approved ids to
review-approved-ids.txt (one per line) and review-approved-only.txt (comma list for covers-apply.py "--only=...").
Writing the approved covers into the mp3 files is done ONLY by apply_start() (the page's 'Apply approved' button, added 30 Oct 2026 at the owner's request),
which runs covers-apply.py --apply: old picture saved first, copy of navidrome.db, every write verified, undo with apply_undo().
Called from server.py (routes /review and /api/review/*). Standard library plus Pillow and mutagen when present."""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[1]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[1]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import safepath as _safe  # 11 Dec 2026 (code scanning alerts 26-31): every path built from an id goes through safepath.inside
import io, json, os, re, subprocess, sys, threading, time
from datetime import datetime

COVERS = str(_sp.COVERS)
OUT = COVERS + r"\out"
LIB = str(_sp.MAIN_DIR)
LIB2 = str(_sp.LIB / r"Discovery Trial")   # 15 Nov 2026: songs added by the discovery engine live here, not in FULL PLAYLIST V2


def _mp3(v):
    """Path of <id>.mp3 in the main library folder, else in Discovery Trial (covers-apply.py already searches the whole library)."""
    p = _safe.inside(LIB, f"{v}.mp3")
    return p if p and os.path.exists(p) else _safe.inside(LIB2, f"{v}.mp3")
IDS = COVERS + r"\sheets\new-ids.txt"
DEC = COVERS + r"\review-decisions.json"
CACHE = COVERS + r"\review-cache"
_LOCK = threading.Lock()
_META = {}
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,20}$")


RUNLOG = COVERS + r"\run-log.jsonl"
FIRST_BATCH_END = "2026-10-30T07:47"      # when sheets\new-ids.txt (the first 200) was written; later 'done' events are the newer runs
_IDS_CACHE = {"key": None, "ids": []}


def _ids():
    """The first 200 from new-ids.txt, then every cover the runner finished after that (run-log.jsonl 'done' events, oldest first)
    whose out\\<id>.png exists. Cached until new-ids.txt or run-log.jsonl changes."""
    try:
        key = (os.path.getmtime(IDS), os.path.getmtime(RUNLOG))
    except OSError:
        key = None
    if key is not None and _IDS_CACHE["key"] == key:
        return list(_IDS_CACHE["ids"])
    try:
        base = [l.strip() for l in open(IDS, encoding="utf-8").read().splitlines() if _ID_RE.match(l.strip())]
    except OSError:
        base = []
    seen = set(base); extra = []
    try:   # 15 Nov 2026: the v7 pilot writes to v7pilot\\out, so its 'done' events must not list the OLD live cover of the same id here
        seen |= {x.strip() for x in open(COVERS + r"\v7pilot\ids.txt", encoding="utf-8").read().replace(",", "\n").splitlines() if x.strip()}
    except OSError:
        pass
    try:
        with open(RUNLOG, encoding="utf-8", errors="replace") as f:
            for l in f:
                if '"done"' not in l:
                    continue
                try:
                    r = json.loads(l)
                except ValueError:
                    continue
                i = r.get("id")
                if (r.get("event") == "done" and (r.get("ts") or "") >= FIRST_BATCH_END and isinstance(i, str)
                        and i not in seen and _ID_RE.match(i) and os.path.exists(_safe.inside(OUT, f"{i}.png") or "")):
                    seen.add(i); extra.append(i)
    except OSError:
        pass
    ids = base + extra
    if key is not None:
        _IDS_CACHE["key"] = key; _IDS_CACHE["ids"] = ids
    return list(ids)


def _load():
    try:
        d = json.load(open(DEC, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d):
    os.makedirs(COVERS, exist_ok=True)
    if os.path.exists(DEC):
        try:
            with open(DEC, "rb") as a, open(COVERS + r"\review-decisions.prev.json", "wb") as b:
                b.write(a.read())
        except OSError:
            pass
    tmp = DEC + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, DEC)
    ok = [i for i in _ids() if (d.get(i) or {}).get("d") == "approve"]
    with open(COVERS + r"\review-approved-ids.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(ok))
    with open(COVERS + r"\review-approved-only.txt", "w", encoding="utf-8") as f:
        f.write(",".join(ok))


def _meta(v):
    if v in _META:
        return _META[v]
    m = {"title": "", "artist": "", "backend": ""}
    try:
        from mutagen.id3 import ID3
        t = ID3(_mp3(v))
        m["title"] = str(t.get("TIT2") or ""); m["artist"] = str(t.get("TPE1") or "")
    except Exception:
        pass
    try:
        m["backend"] = str(json.load(open(_safe.inside(OUT, f"{v}.json") or "", encoding="utf-8")).get("backend") or "")
    except Exception:
        pass
    _META[v] = m
    return m


SCORES = COVERS + r"\checker-scores.json"
_SC = {"mt": None, "d": {}, "kick": 0.0}


def _scores():
    """covers_checker_score.py output: id -> {p, bucket}. Cached until the file changes."""
    try:
        mt = os.path.getmtime(SCORES)
    except OSError:
        return {}
    if _SC["mt"] != mt:
        try:
            _SC["d"] = json.load(open(SCORES, encoding="utf-8")); _SC["mt"] = mt
        except (OSError, ValueError):
            return _SC["d"]
    return _SC["d"]


def _kick_scorer(ids, sc):
    """Starts covers_checker_score.py in the background (no window) when some covers have no score yet; at most once a minute."""
    if time.time() - _SC["kick"] < 60 or not os.path.exists(COVERS + r"\checker-model.pkl"):
        return
    if not any(i not in sc for i in ids):
        return
    _SC["kick"] = time.time()
    try:
        lg = open(str(_sp.NAV / r"covers_checker.log"), "a", encoding="utf-8")
        subprocess.Popen([sys.executable, str(_sp.NAV / r"covers_checker_score.py")], stdout=lg, stderr=subprocess.STDOUT,
                         creationflags=(0x08000000 if os.name == "nt" else 0), cwd=str(_sp.NAV))
    except Exception:
        pass


def listing():
    d = _load(); ids = _ids(); items = []; done = _applied(); sc = _scores(); _kick_scorer(ids, sc)
    for i, v in enumerate(ids):
        m = _meta(v)
        items.append({"id": v, "n": i + 1, "title": m["title"], "artist": m["artist"], "backend": m["backend"],
                      "d": (d.get(v) or {}).get("d") or "", "applied": v in done,
                      "bucket": (sc.get(v) or {}).get("bucket") or "", "risk": int(round(100 * (sc.get(v) or {}).get("p", -0.01)))})
    c = {"approve": 0, "skip": 0}
    for it in items:
        if it["d"] in c:
            c[it["d"]] += 1
    return {"items": items, "approved": c["approve"], "skipped": c["skip"], "total": len(items),
            "undecided": len(items) - c["approve"] - c["skip"]}


def set_decision(v, dec):
    """dec: 'approve', 'skip' or '' (clear). Returns (ok, message)."""
    if v not in set(_ids()):
        return False, "unknown cover id"
    if dec not in ("approve", "skip", ""):
        return False, "decision must be approve, skip or empty"
    with _LOCK:
        d = _load()
        if dec:
            d[v] = {"d": dec, "t": datetime.now().isoformat(timespec="seconds")}
        else:
            d.pop(v, None)
        _save(d)
    return True, "ok"


def image(v, which):
    """JPEG bytes (max 640 px) of the new cover ('new') or the picture now in the mp3 ('cur'); None when missing."""
    if v not in set(_ids()) or which not in ("new", "cur"):
        return None
    try:
        from PIL import Image
    except Exception:
        return None
    os.makedirs(CACHE, exist_ok=True)
    src = _safe.inside(OUT, f"{v}.png") if which == "new" else _mp3(v)
    cp = _safe.inside(CACHE, f"{v}-{which}.jpg")
    if not src or not cp:
        return None
    try:
        st = os.path.getmtime(src)
    except OSError:
        return None
    try:
        if os.path.exists(cp) and os.path.getmtime(cp) >= st:
            return open(cp, "rb").read()
    except OSError:
        pass
    try:
        if which == "new":
            im = Image.open(src)
        else:
            from mutagen.id3 import ID3
            t = ID3(src).getall("APIC")
            im = Image.open(io.BytesIO(t[0].data)) if t else Image.new("RGB", (400, 400), (60, 0, 0))
        im = im.convert("RGB"); im.thumbnail((640, 640))
        buf = io.BytesIO(); im.save(buf, "JPEG", quality=86); data = buf.getvalue()
        with open(cp, "wb") as f:
            f.write(data)
        return data
    except Exception:
        return None


# ---- apply / undo (30 Oct 2026): the page's button runs covers-apply.py, the existing safe writer -----------------------------
APPLY_PY = str(_sp.NAV / r"covers-apply.py")
NAV_DB = str(_sp.NDB)
APPLY_LOG = str(_sp.NAV / r"covers-apply-log.jsonl")
STATE = COVERS + r"\review-apply-state.json"
ALOG = COVERS + r"\review-apply.log"
DRY = False          # tests only: True runs covers-apply.py without --apply
_RUN = {"p": None}


def _applied():
    """ids whose cover was written by covers-apply.py and not rolled back since (read from its log)."""
    s = set()
    try:
        for l in open(APPLY_LOG, encoding="utf-8"):
            try:
                r = json.loads(l)
            except ValueError:
                continue
            if r.get("event") == "write":
                s.add(r.get("id"))
            elif r.get("event") == "rollback":
                s.discard(r.get("id"))
    except OSError:
        pass
    return s


def _state():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _put(d):
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, STATE)


def pending():
    d = _load(); done = _applied()
    return [i for i in _ids() if (d.get(i) or {}).get("d") == "approve" and i not in done]


def apply_status():
    p = _RUN["p"]; running = bool(p and p.poll() is None); st = _state()
    if st.get("state") == "running" and not running:
        st = dict(st, state="unknown", result="The last run was interrupted or the dashboard restarted; see review-apply.log in D:\\Music\\covers.")
    return {"running": running, "pending": len(pending()), "last": st}


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _watch(p, out, kind, ids, run, started):
    rc = p.wait()
    try:
        out.close()
    except Exception:
        pass
    try:
        txt = open(ALOG, encoding="utf-8", errors="replace").read()
    except OSError:
        txt = ""
    lines = [l.strip() for l in txt.splitlines() if l.strip()]
    st = {"state": "done", "kind": kind, "started": started, "finished": _now(), "count": len(ids), "rc": rc, "run": run, "ids": ids}
    m = re.search(r"run (\S+): written (\d+), failed (\d+), candidates (\d+)", txt)
    if kind == "apply" and m:
        st.update(run=m.group(1), written=int(m.group(2)), failed=int(m.group(3)))
        st["result"] = "Applied %d of %d approved covers (%d failed, %d skipped by the writer)." % (
            st["written"], len(ids), st["failed"], max(0, len(ids) - st["written"] - st["failed"]))
    elif kind == "undo":
        m2 = re.search(r"rolled back (\d+) songs", txt)
        st["result"] = ("Undone: old pictures put back on %s songs." % m2.group(1)) if m2 else "Undo did not finish: " + (lines[-1] if lines else "no output")
    elif any(l.startswith("DRY RUN") for l in lines):
        st["result"] = "Dry run only: " + next(l for l in lines if l.startswith("DRY RUN"))[:200]
    else:
        st["result"] = "Not applied: " + next((l for l in lines if l.startswith(("Refused", "Another run", "Stopped"))), lines[-1] if lines else "no output")[:240]
    _put(st)


def _launch(cmd, kind, ids, run=""):
    out = open(ALOG, "w", encoding="utf-8")
    p = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, creationflags=(0x08000000 if os.name == "nt" else 0), cwd=str(_sp.NAV))
    _RUN["p"] = p; started = _now()
    _put({"state": "running", "kind": kind, "started": started, "count": len(ids), "run": run})
    threading.Thread(target=_watch, args=(p, out, kind, ids, run, started), daemon=True).start()


def apply_start():
    """Writes every approved, not yet applied cover into its mp3 (covers-apply.py --apply). Returns (ok, message)."""
    with _LOCK:
        p = _RUN["p"]
        if p and p.poll() is None:
            return False, "a run is already going"
        ids = pending()
        if not ids:
            return False, "no approved cover is waiting"
        if not DRY and not os.path.exists(NAV_DB):
            return False, "Navidrome's database was not found at " + NAV_DB
        ids = ids[:300]   # audit: keep --only under the Windows 8191-char command-line limit; the rest go in the next run
        cmd = [sys.executable, APPLY_PY] + ([] if DRY else ["--apply", "--navidrome-db", NAV_DB]) + ["--only=" + ",".join(ids), "--limit", str(len(ids))]
        _launch(cmd, "apply", ids)
    return True, "started %d" % len(ids)


def apply_undo():
    """Puts the old pictures back for the last apply run (covers-apply.py --rollback --run <run>)."""
    with _LOCK:
        p = _RUN["p"]
        if p and p.poll() is None:
            return False, "a run is already going"
        st = _state()
        if st.get("kind") != "apply" or not st.get("run") or not st.get("written"):
            return False, "there is no finished apply run to undo"
        _launch([sys.executable, APPLY_PY, "--rollback", "--run", st["run"]], "undo", st.get("ids") or [], st["run"])
    return True, "started"
