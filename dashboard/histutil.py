r"""histutil.py (UI redesign, Phase 1): read digest\metrics-history.jsonl and return down-sampled series.
Read-only. The sampler (metrics_history.py) keeps 14 days at one row a minute; nothing here writes.
series(names, "24h"|"7d"|"14d") -> {"range", "bucket_s", "labels": [unix t], "series": {name: [value|None]}}
"""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[1]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[1]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import json, time
from pathlib import Path

PATH = Path(str(_sp.NAV / r"digest\metrics-history.jsonl"))
RANGES = {"24h": 86400, "7d": 7 * 86400, "14d": 14 * 86400}
NAMES = ("cpu", "ram_pct", "c_free_gb", "d_free_gb", "nav_ms", "immich_ms", "immich_jobs", "laptop", "laptop_ms")
MAX_POINTS = 300
_cache = {}


def _num(name, v):
    if name == "laptop":
        return 1.0 if v == "on" else (0.0 if v == "off" else None)
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _rows(since):
    out = []
    try:
        with open(PATH, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                t = r.get("t")
                if isinstance(t, (int, float)) and t >= since:
                    out.append(r)
    except OSError:
        pass
    return out


def series(names, rng="24h"):
    rng = rng if rng in RANGES else "24h"
    names = [n for n in names if n in NAMES] or ["cpu"]
    key = (tuple(names), rng)
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < 30:
        return hit[1]
    now = time.time()
    span = RANGES[rng]
    rows = _rows(now - span)
    bucket = max(60, -(-span // MAX_POINTS))          # ceiling division, never finer than the 1-minute sampler
    n = int(span // bucket)
    start = now - span
    sums = {nm: [0.0] * n for nm in names}
    cnts = {nm: [0] * n for nm in names}
    for r in rows:
        i = min(n - 1, int((r["t"] - start) // bucket))
        if i < 0:
            continue
        for nm in names:
            v = _num(nm, r.get(nm))
            if v is not None:
                sums[nm][i] += v
                cnts[nm][i] += 1
    res = {"range": rng, "bucket_s": int(bucket), "rows": len(rows),
           "labels": [int(start + i * bucket) for i in range(n)],
           "series": {nm: [round(sums[nm][i] / cnts[nm][i], 2) if cnts[nm][i] else None for i in range(n)] for nm in names}}
    _cache[key] = (time.time(), res)
    return res
