r"""sysstat.py (30 Nov 2026, packaging): CPU, memory and uptime numbers that work on Windows, Linux and inside Docker.

The dashboard and lmroom.py used to call ctypes.windll directly, which only exists on Windows. They now ask this module.
Windows: the same kernel32 calls as before. Linux/Docker: /proc. Anything else: psutil when installed, else None.
Standard library only (psutil is optional), no side effects on import.

    cpu_times()   -> (idle, total) counters; compare two calls for a load percent
    mem()         -> (total_bytes, available_bytes) or None
    uptime_s()    -> seconds since boot, or None
"""
import ctypes
import os

IS_WIN = os.name == "nt"


if IS_WIN:
    from ctypes import wintypes as _wt

    class _FT(ctypes.Structure):
        _fields_ = [("lo", _wt.DWORD), ("hi", _wt.DWORD)]

    class _MEM(ctypes.Structure):
        _fields_ = [("len", _wt.DWORD), ("load", _wt.DWORD), ("tphys", ctypes.c_ulonglong), ("aphys", ctypes.c_ulonglong),
                    ("tpage", ctypes.c_ulonglong), ("apage", ctypes.c_ulonglong), ("tvirt", ctypes.c_ulonglong),
                    ("avirt", ctypes.c_ulonglong), ("aext", ctypes.c_ulonglong)]


def cpu_times():
    """(idle, total) CPU time counters. Units differ per OS; only differences between two calls mean anything."""
    if IS_WIN:
        i, k, u = _FT(), _FT(), _FT()
        ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u))
        v = lambda x: (x.hi << 32) | x.lo
        return v(i), v(k) + v(u)          # kernel time already includes idle time on Windows
    try:
        with open("/proc/stat", encoding="ascii") as f:
            parts = f.readline().split()
        nums = [int(x) for x in parts[1:]]
        idle = nums[3] + (nums[4] if len(nums) > 4 else 0)   # idle + iowait
        return idle, sum(nums[:8])
    except (OSError, ValueError, IndexError):
        pass
    try:
        import psutil
        t = psutil.cpu_times()
        return t.idle, sum(t)
    except Exception:
        return 0, 0


def mem():
    """(total bytes, available bytes) or None."""
    if IS_WIN:
        m = _MEM()
        m.len = ctypes.sizeof(_MEM)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return (m.tphys, m.aphys) if m.tphys else None
    try:
        vals = {}
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                k, _, rest = line.partition(":")
                vals[k] = int(rest.split()[0]) * 1024
        total = vals.get("MemTotal")
        avail = vals.get("MemAvailable", vals.get("MemFree"))
        return (total, avail) if total else None
    except (OSError, ValueError, IndexError):
        pass
    try:
        import psutil
        v = psutil.virtual_memory()
        return v.total, v.available
    except Exception:
        return None


def uptime_s():
    if IS_WIN:
        k = ctypes.windll.kernel32
        k.GetTickCount64.restype = ctypes.c_ulonglong
        return int(k.GetTickCount64() // 1000)
    try:
        with open("/proc/uptime", encoding="ascii") as f:
            return int(float(f.read().split()[0]))
    except (OSError, ValueError, IndexError):
        pass
    try:
        import psutil, time
        return int(time.time() - psutil.boot_time())
    except Exception:
        return None


if __name__ == "__main__":
    print("cpu_times", cpu_times())
    print("mem", mem())
    print("uptime_s", uptime_s())
