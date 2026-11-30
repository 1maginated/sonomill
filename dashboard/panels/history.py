"""History panel: trends from digest/metrics-history.jsonl (written once a minute by metrics_history.py). Read-only."""
import sys as _sys
from pathlib import Path as _P
if str(_P(__file__).resolve().parents[2]) not in _sys.path:
    _sys.path.append(str(_P(__file__).resolve().parents[2]))
import sonopaths as _sp  # release prep 30 Nov 2026: folders come from config
import json
import os
import time
import common as c

ID = "history"
TITLE = "History"
ORDER = 7
TTL = 60
# UI placement (UI redesign phase 3): where the new app at /next shows this panel
PAGE, TAB, SLOT, ICON = "server", "performance", "main", "activity"

PATH = str(_sp.NAV / r"digest\metrics-history.jsonl")
HOURS = 24
BUCKETS = 48          # 30-minute buckets
_cache = {"ts": 0.0, "rows": []}


def _rows():
    now = time.time()
    if now - _cache["ts"] < 30:
        return _cache["rows"]
    rows = []
    try:
        size = os.path.getsize(PATH)
        with open(PATH, "rb") as f:
            if size > 600_000:                     # 24 h is about 1,440 lines (~300 KB); read only the tail
                f.seek(size - 600_000)
                f.readline()
            lines = f.read().decode("utf-8", "replace").splitlines()
        cut = now - HOURS * 3600
        for ln in lines:
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if isinstance(r, dict) and r.get("t", 0) >= cut:
                rows.append(r)
    except OSError:
        pass
    _cache.update(ts=now, rows=rows)
    return rows


def _series(rows, key, agg="avg"):
    """Return (values, labels) over BUCKETS equal time slices ending now; empty slices are 0."""
    end = time.time()
    span = HOURS * 3600 / BUCKETS
    start = end - HOURS * 3600
    acc = [[] for _ in range(BUCKETS)]
    for r in rows:
        v = r.get(key)
        if v is None:
            continue
        i = min(BUCKETS - 1, max(0, int((r["t"] - start) // span)))
        acc[i].append(v)
    vals = []
    for a in acc:
        if not a:
            vals.append(0)
        elif agg == "max":
            vals.append(round(max(a), 1))
        else:
            vals.append(round(sum(a) / len(a), 1))
    labels = [time.strftime("%a %H:%M", time.localtime(start + i * span)) for i in range(BUCKETS)]
    return vals, labels


def _pct_on(rows):
    laps = [r for r in rows if r.get("laptop") in ("on", "off")]
    if not laps:
        return None
    return 100.0 * sum(1 for r in laps if r["laptop"] == "on" and r.get("laptop_ms") is not None) / len(laps)


def get():
    rows = _rows()
    if len(rows) < 3:
        return {"status": "info", "summary": "collecting data",
                "blocks": [{"type": "text", "text": "The sampler writes one line a minute. Charts appear after a few minutes of data."}]}
    last = rows[-1]
    age = int(time.time() - last["t"])
    alerts, status = [], "ok"
    if age > 300:
        status = "warn"
        alerts.append({"level": "warn", "text": f"History sampler silent for {age // 60} min"})

    blocks = [{"type": "stats", "items": [
        c.stat("Samples", str(len(rows)), sub=f"last {age}s ago"),
        c.stat("CPU now", "n/a" if last.get("cpu") is None else f"{last['cpu']:.0f}%"),
        c.stat("RAM now", "n/a" if last.get("ram_pct") is None else f"{last['ram_pct']:.0f}%"),
        c.stat("Laptop up", "n/a" if _pct_on(rows) is None else f"{_pct_on(rows):.0f}%", sub="of samples, 24 h"),
    ]}]
    for key, title, agg in (("cpu", "CPU % (30 min average)", "avg"), ("ram_pct", "RAM % (30 min average)", "avg"),
                            ("nav_ms", "Navidrome response ms (30 min max)", "max"),
                            ("immich_jobs", "Immich jobs active+waiting (30 min max)", "max"),
                            ("d_free_gb", "D: free GB (30 min average)", "avg")):
        vals, labels = _series(rows, key, agg)
        if any(vals):
            blocks.append({"type": "spark", "title": title, "values": vals, "labels": labels, "legacy": True})   # the new app draws the line blocks below
    # UI redesign phase 5: the new app draws lines with a 24 h, 7 d and 14 d range from /api/history (histutil). This panel owns the server
    # series; Navidrome latency and Immich queue depth are drawn by the navidrome and immich panels (plan 10.1, rule D6).
    rng = ["24h", "7d", "14d"]
    blocks.append({"type": "line", "title": "CPU and RAM", "source": {"history": ["cpu", "ram_pct"], "ranges": rng}, "names": {"cpu": "CPU", "ram_pct": "RAM"}, "unit": "%"})
    blocks.append({"type": "line", "title": "Free disk space", "source": {"history": ["c_free_gb", "d_free_gb"], "ranges": rng},
                   "names": {"c_free_gb": "C: free", "d_free_gb": "D: free"}, "unit": " GB"})
    return {"status": status, "summary": f"{len(rows)} samples in the last {HOURS} h", "alerts": alerts, "blocks": blocks}
