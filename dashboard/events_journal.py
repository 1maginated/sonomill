r"""events_journal.py (UI redesign, Phase 6, plan 9.3 and D10): the alert history behind the Events page.
Standard library only. Once a minute a daemon thread asks every panel that has the cheap feed() function for its warn/bad alerts,
compares the set of alert keys with the previous minute and appends one line per change to C:\navidrome\digest\events.jsonl:
    {"t": unix s, "key": str, "level": "warn"|"bad", "text": str, "source": panel id, "state": "open"|"clear"}
Service availability (Navidrome, Immich, laptop reachable) is derived from the last two rows of metrics-history.jsonl.
This file is the ONLY thing this module writes (plan X9). Kept: 90 days, trimmed at 6 MB (owner's answer to Q12). One writer: the thread started by start().
The reader (events()) also merges read-only adapters over files that already exist: cover runner events, camera clips,
boot-check, git sync problems. Adapter rows are never written to the journal.
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[1]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[1]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import json, os, re, threading, time, traceback

PATH = os.environ.get("DASH_EVENTS_PATH", str(_sp.NAV / "digest/events.jsonl"))
HISTORY = os.environ.get("DASH_HISTORY_PATH", str(_sp.NAV / "digest/metrics-history.jsonl"))
LOGS_JSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs.json")
KEEP_S = 90 * 86400
MAX_BYTES = 6_000_000           # hard ceiling (plan X9, raised from 2 MB by the owner's Q12 answer); a write that would pass it trims first
TRIM_TO = 4_500_000
INTERVAL = int(os.environ.get("DASH_JOURNAL_PERIOD", "60"))
TRACKED = ("warn", "bad")

_lock = threading.Lock()
_open = {}                      # key -> the open row, replayed from the file at start
_cfg = {"log": lambda m: None, "loaded": False}
_stat = {"steps": 0, "written": 0, "last_t": 0.0, "last_err": None}


def configure(log=None):
    if log:
        _cfg["log"] = log


# ---------- file ----------
def _read_lines(path, tail=None):
    """Parsed JSON objects of a .jsonl file (bad lines skipped). tail: read only the last `tail` bytes."""
    out = []
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            if tail and size > tail:
                f.seek(size - tail)
                f.readline()
            data = f.read()
    except OSError:
        return out
    for ln in data.decode("utf-8", "replace").splitlines():
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if isinstance(d, dict):
            out.append(d)
    return out


def _append(rows):
    if not rows:
        return
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    blob = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    try:
        cur = os.path.getsize(PATH)
    except OSError:
        cur = 0
    if cur + len(blob.encode("utf-8")) > MAX_BYTES:
        _trim(extra=len(blob.encode("utf-8")))
    with open(PATH, "a", encoding="utf-8") as f:
        f.write(blob)


def _trim(extra=0):
    """Drop rows older than 90 days, then the oldest rows until the file (plus `extra` bytes about to be added) is under TRIM_TO."""
    try:
        with open(PATH, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except OSError:
        return
    cutoff = time.time() - KEEP_S
    keep = []
    for ln in lines:
        try:
            if json.loads(ln).get("t", 0) >= cutoff:
                keep.append(ln)
        except ValueError:
            pass
    total = sum(len(l.encode("utf-8")) for l in keep) + extra
    while keep and total > TRIM_TO:
        total -= len(keep.pop(0).encode("utf-8"))
    tmp = PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.writelines(keep)
    os.replace(tmp, PATH)


def _replay():
    """Rebuild the open set from the file (a restart must not reopen what is still open, nor forget what cleared meanwhile)."""
    _open.clear()
    for r in _read_lines(PATH):
        k = r.get("key")
        if not k:
            continue
        if r.get("state") == "open":
            _open[k] = r
        elif r.get("state") == "clear":
            _open.pop(k, None)
    _cfg["loaded"] = True


# ---------- the diff ----------
def step(current, now=None, keep_sources=()):
    """current: {key: {level, text, source}} for this minute. Writes one row per opened or cleared key; returns the rows.
    keep_sources: panels whose feed() failed this minute; their open keys stay open instead of clearing and reopening."""
    now = int(now if now is not None else time.time())
    with _lock:
        if not _cfg["loaded"]:
            _replay()
        rows = []
        for k, a in current.items():
            if k not in _open and a.get("level") in TRACKED:
                r = {"t": now, "key": k, "level": a["level"], "text": str(a.get("text", ""))[:300], "source": a.get("source", ""), "state": "open"}
                rows.append(r)
                _open[k] = r
        for k in list(_open):
            if k not in current and _open[k].get("source") not in keep_sources:
                o = _open.pop(k)
                rows.append({"t": now, "key": k, "level": o.get("level", "warn"), "text": o.get("text", ""), "source": o.get("source", ""), "state": "clear"})
        _append(rows)
        _stat.update(steps=_stat["steps"] + 1, written=_stat["written"] + len(rows), last_t=time.time())
        return rows


def _service_conditions():
    """Navidrome / Immich / laptop down, from the last two sampler rows (both must agree, so one slow ping is not an outage)."""
    rows = _read_lines(HISTORY, tail=6000)[-2:]
    out = {}
    if not rows:
        return out
    def down(field):
        return all(r.get(field) is None for r in rows)
    if down("nav_ms"):
        out["svc:navidrome"] = {"level": "bad", "text": "Navidrome stopped answering (sampler)", "source": "sampler"}
    if down("immich_ms"):
        out["svc:immich"] = {"level": "bad", "text": "Immich stopped answering (sampler)", "source": "sampler"}
    if all(r.get("laptop") == "on" for r in rows) and down("laptop_ms"):          # switched off is not an outage
        out["svc:laptop"] = {"level": "warn", "text": "Laptop is on but not reachable (sampler)", "source": "sampler"}
    return out


def collect():
    """({key: alert}, set of panel ids whose feed() failed). Panels without feed() are not asked (plan 9.3)."""
    import feedlib
    cur, failed = {}, set()
    for p in feedlib._cfg["load"]():
        pid, mod = p["id"], p["mod"]
        if p["err"]:
            cur["panel-error:" + pid] = {"level": "bad", "text": "Dashboard panel '%s' failed to load" % pid, "source": pid}
            continue
        if mod is None or not callable(getattr(mod, "feed", None)):
            continue
        f, err = feedlib._call_feed(mod)
        if err:
            failed.add(pid)
            continue
        for a in (f.get("alerts") or []):
            n = feedlib._alert(pid, a)
            if n and n["level"] in TRACKED and (n["key"] not in cur or n["level"] == "bad"):
                cur[n["key"]] = {"level": n["level"], "text": n["text"], "source": pid}
    cur.update(_service_conditions())
    return cur, failed


def run_once():
    try:
        cur, failed = collect()
        return step(cur, keep_sources=failed)
    except Exception:
        _stat["last_err"] = traceback.format_exc().strip().splitlines()[-1]
        _cfg["log"]("events journal: " + _stat["last_err"])
        return []


def _loop():
    time.sleep(20)                                  # let the panels and the sampler produce a first answer
    n = 0
    while True:
        t0 = time.time()
        run_once()
        n += 1
        if n % 360 == 1:
            try:
                with _lock:
                    _trim()
            except Exception:
                pass
        time.sleep(max(5, INTERVAL - (time.time() - t0)))


def start():
    threading.Thread(target=_loop, name="events-journal", daemon=True).start()


def status():
    return dict(_stat, open=len(_open))


# ---------- adapters (read only) ----------
def _ts(s):
    try:
        return time.mktime(time.strptime(str(s)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S"))
    except (ValueError, OverflowError):
        return None


def _row(t, key, level, text, source):
    return {"t": int(t), "key": key, "level": level, "text": text, "source": source, "state": "event"}


_RUN_LEVEL = {"failed": ("bad", "failed"), "comfyui_not_ready": ("warn", "ComfyUI did not start"), "finished": ("info", "run finished"),
              "stopping": ("info", "stopping"), "holding_for_quiet_hours": ("info", "holding for quiet hours")}


def _adapt_covers(since):
    try:
        import common
        path = str(common.COVERS / "run-log.jsonl")
    except Exception:
        return []
    out = []
    for d in _read_lines(path, tail=400_000):
        lv = _RUN_LEVEL.get(d.get("event"))
        t = _ts(d.get("ts"))
        if not lv or t is None or t < since:
            continue
        who = d.get("who") if d.get("who") not in (None, "-") else "runner"
        why = str(d.get("why") or "").strip()
        out.append(_row(t, "covers:%s:%s:%d" % (who, d["event"], t), lv[0], "Cover runner (%s): %s%s" % (who, lv[1], " - " + why if why else ""), "covers"))
    return out


def _adapt_camera(since):
    try:
        import camwatch
        path = os.path.join(camwatch.get().clip_dir, "events.jsonl")
    except Exception:
        return []
    out = []
    for d in _read_lines(path, tail=200_000):
        t = _ts(d.get("time"))
        if t is None or t < since:
            continue
        out.append(_row(t, "camera:%s" % d.get("id"), "info", "Camera motion clip, %s s, peak %s%%" % (d.get("seconds"), d.get("peak_pct")), "camera"))
    return out


def _tail_text(path, nbytes=200_000):
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            if size > nbytes:
                f.seek(size - nbytes)
                f.readline()
            return f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []


def _adapt_boot(since):
    out = []
    for ln in _tail_text(str(_sp.NAV / "digest/boot-check.log")):
        m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) done: (.*)$", ln)
        t = _ts(m.group(1)) if m else None
        if not m or t is None or t < since:
            continue
        ok = "ok=True" in m.group(2)
        out.append(_row(t, "boot:%d" % t, "info" if ok else "bad", "Boot check " + ("passed" if ok else "found a problem") + ": " + m.group(2)[:160], "bootcheck"))
    return out


GIT_BAD = ("ABORTED", "FAILED", "busy", "not on main", "not a git repo")


def _adapt_git(since):
    out = []
    for ln in _tail_text(str(_sp.NAV / r"git-autosync.log")):
        m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (.*)$", ln)
        t = _ts(m.group(1)) if m else None
        if not m or t is None or t < since or not any(w in m.group(2) for w in GIT_BAD):
            continue
        out.append(_row(t, "git:%d" % t, "bad" if ("ABORTED" in ln or "FAILED" in ln) else "warn", "Git sync: " + m.group(2)[:200], "gitsync"))
    return out


ADAPTERS = {"covers": _adapt_covers, "camera": _adapt_camera, "bootcheck": _adapt_boot, "gitsync": _adapt_git}


# ---------- reader (GET /api/events) ----------
def events(since=None, source=None, level=None, limit=500, offset=0):
    """Newest first. since: unix s (default 24 h ago). source/level: exact filters. Also returns the keys that are open right now with their open time."""
    now = time.time()
    since = float(since) if since not in (None, "") else now - 86400
    since = max(since, now - KEEP_S)
    limit = max(1, min(int(limit or 500), 1000))
    offset = max(0, int(offset or 0))
    rows = [r for r in _read_lines(PATH) if r.get("t", 0) >= since]
    adapters = {}
    for name, fn in ADAPTERS.items():
        try:
            got = fn(since)
            adapters[name] = len(got)
            rows.extend(got)
        except Exception:
            adapters[name] = None                               # a broken adapter never breaks the page
    if source:
        rows = [r for r in rows if r.get("source") == source]
    if level:
        rows = [r for r in rows if r.get("level") == level]
    rows.sort(key=lambda r: -r.get("t", 0))
    with _lock:
        if not _cfg["loaded"]:
            _replay()
        opened = {k: r.get("t") for k, r in _open.items()}
    page = rows[offset:offset + limit]
    next_offset = offset + len(page)
    return {"rows": page, "total": len(rows), "offset": offset, "next_offset": next_offset,
            "has_more": next_offset < len(rows), "open": opened, "adapters": adapters,
            "sources": sorted({r.get("source") for r in rows if r.get("source")}), "since": int(since), "journal": status()}


def open_times():
    """{key: unix s it was opened} for everything open right now (the journal time behind the Live tab's 'since')."""
    with _lock:
        if not _cfg["loaded"]:
            _replay()
        return {k: r.get("t") for k, r in _open.items()}


def recent(n=20):
    """Last n journal rows (not adapters), newest first: the `journal` part of /api/feed."""
    return list(reversed(_read_lines(PATH, tail=80_000)[-n:]))


# ---------- log registry (GET /api/logs) ----------
def logs(readable):
    """logs.json entries with size and age. readable(path) -> bool says whether /api/text may serve the file (decided by server.py)."""
    try:
        with open(LOGS_JSON, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {}
    out = []
    for e in cfg.get("logs", []) if isinstance(cfg, dict) else []:
        p = e.get("path")
        if p:
            import sonopaths   # 30 Nov 2026: C:\\navidrome-style paths map onto this install
            p = sonopaths.local_path(p)
        if not p or not e.get("id"):
            continue
        try:
            st = os.stat(p)
            size, mtime, exists = st.st_size, st.st_mtime, True
        except OSError:
            size, mtime, exists = None, None, False
        out.append({"id": e["id"], "label": e.get("label", e["id"]), "scope": e.get("scope", "Project"), "path": p,
                    "exists": exists, "size": size, "mtime": mtime, "readable": bool(exists and readable(p))})
    return {"logs": out, "scopes": cfg.get("scopes", ["Navidrome", "Immich", "Server", "Project"]) if isinstance(cfg, dict) else [],
            "empty_scopes": cfg.get("empty_scopes", {}) if isinstance(cfg, dict) else {}}
