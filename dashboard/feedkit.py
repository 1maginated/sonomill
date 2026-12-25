r"""feedkit.py (UI redesign, Phase 4): small helpers for the optional feed() function of a panel (plan 12.4, 13.2).
Standard library only. Read-only: it never writes any file and never starts a process of its own (the caller's code may).

Why it exists: feedlib calls feed() every 15 s while a browser is watching and gives it 2 s. Some panels need slow things
(docker, PowerShell, HTTP to Immich or the laptop). Those run in a background thread through bg(), and feed() returns the last
finished answer at once (stale-while-revalidate), so a slow source can never make the whole feed late.
"""
import ctypes, hashlib, os, re, shutil, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sonomill.ops import sysstat
from ctypes import wintypes as wt

_lock = threading.Lock()
_cache = {}


# ---------- caches ----------
def bg(key, fn, ttl, wait=1.2):
    """Return the newest finished result of fn(), refreshed in a background thread when older than ttl seconds.
    The very first call waits up to `wait` seconds for an answer (None if it is not ready). A failing fn keeps the old value."""
    now = time.time()
    with _lock:
        e = _cache.setdefault(key, {"v": None, "t": 0.0, "busy": False, "ev": None})
        start = (now - e["t"]) >= ttl and not e["busy"]
        if start:
            e["busy"] = True
            e["ev"] = threading.Event()
    if start:
        def run(entry=e):
            ok = False
            try:
                v = fn()
                with _lock:
                    entry["v"], entry["t"] = v, time.time()
                ok = True
            except Exception:
                pass
            finally:
                with _lock:
                    if not ok:
                        entry["t"] = time.time() - max(0.0, ttl - 10)     # try again in about 10 s
                    entry["busy"] = False
                    entry["ev"].set()
        threading.Thread(target=run, daemon=True).start()
    with _lock:
        ev, first = e["ev"], e["v"] is None
    if first and ev is not None:
        ev.wait(wait)
    return e["v"]


def expire(key):
    """Something bg() keeps has just changed: the next call looks again. Until that look ends it still gives the old answer."""
    with _lock:
        if key in _cache:
            _cache[key]["t"] = 0.0


def sync(key, fn, ttl):
    """Cheap sources: compute in the caller's thread at most every ttl seconds; on an error the previous value is kept."""
    now = time.time()
    with _lock:
        e = _cache.setdefault(key, {"v": None, "t": 0.0})
        fresh = now - e["t"] < ttl and e["v"] is not None
    if fresh:
        return e["v"]
    try:
        v = fn()
        with _lock:
            e["v"], e["t"] = v, time.time()
        return v
    except Exception:
        with _lock:
            e["t"] = time.time() - max(0.0, ttl - 5)
        return e["v"]


# ---------- alerts, tasks ----------
def norm_key(pid, text):
    """A key that survives a changing number in the text ("3 covers failed" and "4 covers failed" are the same condition)."""
    return "%s:%s" % (pid, hashlib.sha1(re.sub(r"\d+(?:[.,]\d+)?", "#", str(text)).encode("utf-8", "replace")).hexdigest()[:8])


def alerts_from(pid, res, link=None, rename=None):
    """Alerts of a normal get() result with stable keys. rename: [(substring, key)] gives a fixed key to matching texts."""
    out = []
    for a in (res or {}).get("alerts") or []:
        if isinstance(a, str):
            a = {"level": "warn", "text": a}
        text = str(a.get("text", "")).strip()
        if not text:
            continue
        key = a.get("key")
        for sub, k in rename or []:
            if not key and sub in text:
                key = k
        out.append({"key": key or norm_key(pid, text), "level": a.get("level") if a.get("level") in ("info", "ok", "warn", "bad") else "warn",
                    "text": text, "link": a.get("link") or link})
    return out


def find_stat(res, label):
    """The stat item with this label in the first stats block that has it (None if absent). Read-only look into a get() result."""
    for b in (res or {}).get("blocks") or []:
        if b.get("type") == "stats":
            for i in b.get("items") or []:
                if i.get("label") == label:
                    return i
    return None


def cell(x):
    return x.get("v") if isinstance(x, dict) else x


def to_int(s):
    try:
        return int(re.sub(r"[^\d-]", "", str(s)) or "0")
    except ValueError:
        return 0


def dur(sec):
    sec = max(0, int(sec))
    if sec < 90:
        return "%d s" % sec
    m = round(sec / 60)
    return "%d min" % m if m < 90 else "%d h %02d min" % (m // 60, m % 60) if m < 2880 else "%d d" % round(m / 1440)


STALE_S = 300          # a status file older than this while not final means the runner is not alive (the panels' own rule)
RECENT_DONE_S = 86400  # a finished run is listed as "recently finished" for a day


def run_state(final, age_s, working, waiting):
    """One rule for every run that keeps a status file with a heartbeat (covers, redo, inset). Returns running, waiting, stale, done or None.
    final: the run says it is finished; age_s: age of its status file; working: a machine is generating or a gate is open;
    waiting: covers still queued. Pure function, so it is testable with made-up numbers."""
    if age_s is None:
        return None
    if final:
        return "done" if age_s <= RECENT_DONE_S else None
    if age_s > STALE_S:
        return "stale"
    return "running" if (working or not waiting) else "waiting"


def task(tid, title, source, state, done=None, total=None, eta=None, detail=None, link=None, age=None, stale=None):
    """The task shape of plan 11.3. pct is derived (only when a total is known)."""
    pct = int(round(100.0 * done / total)) if (isinstance(done, (int, float)) and isinstance(total, (int, float)) and total > 0) else None
    return {"id": tid, "title": title, "source": source, "state": state, "done": done, "total": total, "pct": pct, "eta": eta,
            "detail": detail, "link": link, "stale": state == "stale" if stale is None else bool(stale), "age": None if age is None else int(age)}


# ---------- machine numbers through ctypes (no PowerShell, no process) ----------
class _FT(ctypes.Structure):
    _fields_ = [("lo", wt.DWORD), ("hi", wt.DWORD)]


class _MEM(ctypes.Structure):
    _fields_ = [("len", wt.DWORD), ("load", wt.DWORD), ("tphys", ctypes.c_ulonglong), ("aphys", ctypes.c_ulonglong),
                ("tpage", ctypes.c_ulonglong), ("apage", ctypes.c_ulonglong), ("tvirt", ctypes.c_ulonglong),
                ("avirt", ctypes.c_ulonglong), ("aext", ctypes.c_ulonglong)]


def _times():
    return sysstat.cpu_times()   # 30 Nov 2026 (packaging): Windows kernel32 or Linux /proc, see sysstat.py


_cpu = {"prev": None, "t": 0.0}


def cpu_pct():
    """CPU load in percent. Own counter (the sampler in metrics_history.py keeps its own, so the two never disturb each other).
    The first call, or a call after a long pause, takes a 0.3 s sample so it always returns a number."""
    cur, now = _times(), time.time()
    p = _cpu["prev"]
    if p is None or now - _cpu["t"] > 60:
        time.sleep(0.3)
        p, cur, now = cur, _times(), time.time()
    _cpu["prev"], _cpu["t"] = cur, now
    if cur[1] <= p[1]:
        return None
    return round(100.0 * (1 - (cur[0] - p[0]) / (cur[1] - p[1])), 1)


def ram():
    """(used percent, used GB, total GB) or None."""
    mm = sysstat.mem()
    if not mm:
        return None
    total, avail = mm
    used = total - avail
    return round(100.0 * used / total, 1), round(used / 2 ** 30, 2), round(total / 2 ** 30, 2)


def uptime_s():
    return sysstat.uptime_s()


def disk(letter):
    """{free_gb, total_gb, used_pct} of a drive letter, or None."""
    try:
        u = shutil.disk_usage(letter + ":\\" if len(letter) == 1 and letter.isalpha() else letter)   # a drive letter on Windows, a path elsewhere
        return {"free_gb": round(u.free / 1e9, 1), "total_gb": round(u.total / 1e9, 1), "used_pct": round(100.0 * u.used / u.total, 1) if u.total else None}
    except OSError:
        return None
