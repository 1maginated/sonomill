r"""metrics_history.py (26 Oct 2026): once a minute, append one line of server numbers to C:\navidrome\digest\metrics-history.jsonl.
Runs as a daemon thread inside the dashboard (server.py starts it) so no scheduled task is needed. It is the ONLY thing the dashboard writes,
and it writes only that one file. Cheap on purpose: no PowerShell, no docker, no model calls; a failed probe is stored as null and never raises.
Kept: the last 14 days (about 20,000 lines, 4 MB). Standard library only.
Row: {"t": unix s, "cpu": %, "ram_pct": %, "c_free_gb": n, "d_free_gb": n, "nav_ms": n, "immich_ms": n, "immich_jobs": active+waiting, "laptop": "on"|"off", "laptop_ms": n}
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[1]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[1]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import ctypes, json, os, shutil, socket, sys, threading, time, urllib.request
from ctypes import wintypes as wt

PATH = str(_sp.NAV / r"digest\metrics-history.jsonl")
KEEP_LINES = 14 * 24 * 60
INTERVAL = 60
try:
    from common import LAPTOP_IP as LAPTOP   # 21 Nov 2026: from sonopaths (review item 3)
except Exception:
    LAPTOP = "127.0.0.1"
_prev = [None]


class _FT(ctypes.Structure):
    _fields_ = [("lo", wt.DWORD), ("hi", wt.DWORD)]


class _MEM(ctypes.Structure):
    _fields_ = [("len", wt.DWORD), ("load", wt.DWORD), ("tphys", ctypes.c_ulonglong), ("aphys", ctypes.c_ulonglong),
                ("tpage", ctypes.c_ulonglong), ("apage", ctypes.c_ulonglong), ("tvirt", ctypes.c_ulonglong),
                ("avirt", ctypes.c_ulonglong), ("aext", ctypes.c_ulonglong)]


def _times():
    i, k, u = _FT(), _FT(), _FT()
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u))
    v = lambda x: (x.hi << 32) | x.lo
    return v(i), v(k) + v(u)


def cpu_pct():
    """CPU load since the previous call (None on the first call)."""
    cur = _times()
    p, _prev[0] = _prev[0], cur
    if not p or cur[1] <= p[1]:
        return None
    return round(100.0 * (1 - (cur[0] - p[0]) / (cur[1] - p[1])), 1)


def ram_pct():
    m = _MEM(); m.len = ctypes.sizeof(_MEM)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return round(100.0 * (1 - m.aphys / m.tphys), 1) if m.tphys else None


def _free(drv):
    try:
        return round(shutil.disk_usage(drv).free / 1e9, 1)
    except OSError:
        return None


def _http_ms(url, headers=None, timeout=4):
    t0 = time.time()
    try:
        rq = urllib.request.Request(url, headers=headers or {})
        with urllib.request.urlopen(rq, timeout=timeout) as r:
            body = r.read()
        return round((time.time() - t0) * 1000), body
    except Exception:
        return None, None


def _tcp_ms(host, port, timeout=1.5):
    t0 = time.time()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return round((time.time() - t0) * 1000, 1)
    except OSError:
        return None


def _laptop_on():
    try:
        if str(_sp.NAV) not in sys.path:
            sys.path.append(str(_sp.NAV))
        import laptop_switch as LS
        return bool(LS.enabled())
    except Exception:
        return True


def _immich_jobs():
    try:
        with open(str(_sp.NAV / r"immich.key"), encoding="utf-8") as f:
            key = f.read().strip()
        ms, body = _http_ms("http://127.0.0.1:2283/api/jobs", {"x-api-key": key}, 6)
        if body is None:
            return None
        n = 0
        for q in json.loads(body).values():
            jc = q.get("jobCounts", {}) if isinstance(q, dict) else {}
            n += int(jc.get("active", 0) or 0) + int(jc.get("waiting", 0) or 0)
        return n
    except Exception:
        return None


def sample():
    row = {"t": int(time.time()), "cpu": None, "ram_pct": None, "c_free_gb": None, "d_free_gb": None,
           "nav_ms": None, "immich_ms": None, "immich_jobs": None, "laptop": "off", "laptop_ms": None}
    for k, fn in (("cpu", cpu_pct), ("ram_pct", ram_pct), ("c_free_gb", lambda: _free("C:\\")), ("d_free_gb", lambda: _free("D:\\"))):
        try:
            row[k] = fn()
        except Exception:
            pass
    row["nav_ms"] = _http_ms("http://127.0.0.1:4533/ping")[0]
    row["immich_ms"] = _http_ms("http://127.0.0.1:2283/api/server/ping")[0]
    row["immich_jobs"] = _immich_jobs()
    if _laptop_on():          # switched off: not one connection to the laptop
        row["laptop"] = "on"
        row["laptop_ms"] = _tcp_ms(LAPTOP, 8188)
    return row


def _trim():
    try:
        if not os.path.exists(PATH) or os.path.getsize(PATH) < 4_500_000:
            return
        with open(PATH, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
        if len(lines) <= KEEP_LINES:
            return
        tmp = PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.writelines(lines[-KEEP_LINES:])
        os.replace(tmp, PATH)
    except Exception:
        pass


def append_once():
    row = sample()
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    with open(PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    return row


def loop():
    cpu_pct()                 # prime the CPU counter
    time.sleep(5)
    n = 0
    while True:
        t0 = time.time()
        try:
            append_once()
            n += 1
            if n % 360 == 1:
                _trim()
        except Exception:
            pass
        time.sleep(max(5, INTERVAL - (time.time() - t0)))


def start():
    threading.Thread(target=loop, name="metrics-history", daemon=True).start()


if __name__ == "__main__":
    cpu_pct(); time.sleep(2)
    for _ in range(3):
        print(json.dumps(sample())); time.sleep(2)
